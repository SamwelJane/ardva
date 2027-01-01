"""Operations commands.

  python -m app.cli create-staff --email ops@ardva.example --name "Full Name"
      Adds a platform staff member (asks for the password, prints the
      authenticator set-up link once). Uses ARDVA_PLATFORM_DATABASE_URL.

  python -m app.cli demo-history --tenant DEMO --user admin.demo
      Loads twelve months of labelled demo history into a demo company through the migration loader (the
      database refuses any company that is not a demo). Uses ARDVA_PLATFORM_DATABASE_URL to find the company
      and ARDVA_DATABASE_URL to load, in the named person's name.

  python -m app.cli training-accounts --tenant TRAIN --user admin.train
      In a demo (training) company: one account per standard role of the modules switched on, made in the named
      administrator's name, with temporary passwords printed once (changed at first sign-in).

  python -m app.cli init-database
      Before the migrations, on a managed database server (deploy/helm): the cluster roles, their passwords
      (ARDVA_APP_PASSWORD, ARDVA_PLATFORM_PASSWORD, ARDVA_REPORTING_PASSWORD) and the empty database. Uses
      ARDVA_MIGRATION_DATABASE_URL (the server's administrator; it need not be a superuser). Safe to repeat.

  python -m app.cli copy-files --from-dir /data/files
      Before changing an installation from a volume to an S3-compatible store: copies every file into the store the
      settings name (ARDVA_FILE_STORAGE=s3) and reads each one back. Safe to repeat; the volume is not changed.

  python -m app.cli ensure-partitions --months 3
      Creates the audit trail partitions ahead of time. Run monthly by the
      scheduler with ARDVA_MIGRATION_DATABASE_URL (the owner role).
"""

from __future__ import annotations

import argparse
import getpass
import os
import sys

from sqlalchemy import create_engine, text

from app.core.config import Settings
from app.security import passwords, totp
from app.security.tokens import SecretBox


def create_staff(args: argparse.Namespace) -> int:
    settings = Settings()
    box = SecretBox(settings.secret_box_key)
    password = getpass.getpass("Password for the staff member: ")
    problems = passwords.check_password_rules(password, min_length=14, username=args.email.split("@")[0],
                                              full_name=args.name)
    if problems:
        print("\n".join(p.message for p in problems), file=sys.stderr)
        return 1
    secret = totp.new_secret()
    engine = create_engine(settings.platform_database_url)
    with engine.begin() as conn:
        staff_id = conn.execute(text("INSERT INTO platform.staff (email, full_name, password_hash, role) "
                                     "VALUES (lower(:e), :n, :h, :r) RETURNING id"),
                                {"e": args.email, "n": args.name, "h": passwords.hash_password(password), "r": args.role}).scalar()
        conn.execute(text("UPDATE platform.staff SET mfa_secret_enc = :s, mfa_enabled = true WHERE id = :i"),
                     {"s": box.seal(secret, context=f"staff:{staff_id}"), "i": staff_id})
        conn.execute(text("INSERT INTO platform.platform_event (actor, action, target) "
                          "VALUES (:a, 'STAFF_CREATED', :t)"), {"a": f"CLI ({getpass.getuser()})", "t": args.email})
    print("Add this to the staff member's authenticator app (shown once):")
    print(totp.provisioning_uri(secret, account=args.email, issuer=f"{settings.issuer} platform"))
    return 0


def ensure_partitions(args: argparse.Namespace) -> int:
    url = os.environ["ARDVA_MIGRATION_DATABASE_URL"]
    with create_engine(url).begin() as conn:
        conn.execute(text("SET ROLE ardva_owner"))
        conn.execute(text("SELECT audit.ensure_partitions(:m)"), {"m": args.months})
    print(f"audit partitions ensured {args.months} months ahead")
    return 0


def demo_history(args: argparse.Namespace) -> int:
    from app.db.base import Context
    from app.db.sqlalchemy_db import SqlAlchemyTxFactory
    from app.demo import history

    settings = Settings()
    with create_engine(settings.platform_database_url).begin() as conn:
        row = conn.execute(text("SELECT id, is_demo FROM platform.tenant WHERE code = upper(:c)"), {"c": args.tenant}).first()
    if row is None or not row.is_demo:
        print("No demo company has this code.", file=sys.stderr)
        return 1
    tx = SqlAlchemyTxFactory(settings.database_url, pool_size=1)
    with tx(Context(tenant_id=row.id, actor=f"CLI ({getpass.getuser()})")) as db:
        user_id = db.scalar("migration_user", value=args.user)
    if user_id is None:
        print("No active person has this user name in the company.", file=sys.stderr)
        return 1
    with tx(Context(tenant_id=row.id, user_id=user_id)) as db:
        reports = history.load(db, user_id)
    for kind, rep in reports.items():
        print(f"{kind:13} {rep['loaded']:5} loaded, reconciled: {rep['reconciled']}")
    return 0


def training_accounts(args: argparse.Namespace) -> int:
    from app.db.base import Context
    from app.db.sqlalchemy_db import SqlAlchemyTxFactory
    from app.demo import sandbox
    from app.main import build_services

    settings = Settings()
    with create_engine(settings.platform_database_url).begin() as conn:
        row = conn.execute(text("SELECT id, is_demo FROM platform.tenant WHERE code = upper(:c)"), {"c": args.tenant}).first()
    if row is None or not row.is_demo:
        print("No demo company has this code.", file=sys.stderr)
        return 1
    tx = SqlAlchemyTxFactory(settings.database_url, pool_size=1)
    services = build_services(settings, tx, SqlAlchemyTxFactory(settings.platform_database_url, pool_size=1))
    with tx(Context(tenant_id=row.id, actor=f"CLI ({getpass.getuser()})")) as db:
        user_id = db.scalar("migration_user", value=args.user)
    if user_id is None:
        print("No active person has this user name in the company.", file=sys.stderr)
        return 1
    with tx(Context(tenant_id=row.id, user_id=user_id)) as db:
        admin = sandbox.principal_for(db, row.id, user_id)
        made = sandbox.training_accounts(db, services.users, admin)
    print("username,role,temporary_password")
    for m in made:
        print(f"{m['username']},{m['role']},{m['temporary_password']}")
    return 0


def init_database(args: argparse.Namespace) -> int:
    from psycopg import sql
    from sqlalchemy.engine import make_url

    from migrations.sqlfile import SQL_DIR

    url = make_url(os.environ["ARDVA_MIGRATION_DATABASE_URL"])
    passwords_for = {"ardva_app": "ARDVA_APP_PASSWORD", "ardva_worker": "ARDVA_APP_PASSWORD",
                     "ardva_platform": "ARDVA_PLATFORM_PASSWORD", "ardva_reporting": "ARDVA_REPORTING_PASSWORD"}
    engine = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with engine.connect() as conn:
        raw = conn.connection.driver_connection
        assert raw is not None
        with raw.cursor() as cur:
            for path in [SQL_DIR / "0001_roles.sql", *sorted(SQL_DIR.glob("cluster_*.sql"))]:
                cur.execute(path.read_text(encoding="utf-8"))
            # an administrator who is not a superuser must be a member of the owner role to work as it
            cur.execute("GRANT ardva_owner TO CURRENT_USER")
            for role, name in passwords_for.items():
                cur.execute(sql.SQL("ALTER ROLE {} PASSWORD {}").format(sql.Identifier(role), sql.Literal(os.environ[name])))
            if cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (url.database,)).fetchone() is None:
                cur.execute(sql.SQL("CREATE DATABASE {} OWNER ardva_owner").format(sql.Identifier(url.database or "ardva")))
    print("roles, passwords and database are in place")
    return 0


def copy_files(args: argparse.Namespace) -> int:
    from pathlib import Path

    from app.services.audit_files import make_storage

    settings = Settings()
    root = Path(args.from_dir)
    if settings.file_storage != "s3" or not root.is_dir():
        print("Set ARDVA_FILE_STORAGE=s3 with its bucket, and name the folder the files are in now.", file=sys.stderr)
        return 1
    settings.check()
    storage = make_storage(settings)
    copied = failed = 0
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.suffix == ".part":
            continue
        key, data = path.relative_to(root).as_posix(), path.read_bytes()
        storage.put(key, data)
        if storage.get(key) == data:
            copied += 1
        else:
            failed += 1
            print(f"differs after copying: {key}", file=sys.stderr)
    print(f"{copied} files copied and read back, {failed} failed")
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    staff = sub.add_parser("create-staff")
    staff.add_argument("--email", required=True)
    staff.add_argument("--name", required=True)
    staff.add_argument("--role", default="super_admin", choices=["super_admin", "operations", "templates", "support", "consultant"])
    staff.set_defaults(run=create_staff)
    trainees = sub.add_parser("training-accounts")
    trainees.add_argument("--tenant", required=True)
    trainees.add_argument("--user", required=True)
    trainees.set_defaults(run=training_accounts)
    demo = sub.add_parser("demo-history")
    demo.add_argument("--tenant", required=True)
    demo.add_argument("--user", required=True)
    demo.set_defaults(run=demo_history)
    first = sub.add_parser("init-database")
    first.set_defaults(run=init_database)
    files = sub.add_parser("copy-files")
    files.add_argument("--from-dir", required=True)
    files.set_defaults(run=copy_files)
    parts = sub.add_parser("ensure-partitions")
    parts.add_argument("--months", type=int, default=3)
    parts.set_defaults(run=ensure_partitions)
    args = parser.parse_args(argv)
    return args.run(args)


if __name__ == "__main__":
    sys.exit(main())
