#!/usr/bin/env python3
"""Installation qualification (IQ): checks that a deployment matches the approved configuration, and writes the
IQ report (JSON and text) for the validation file.

  python3 iq_check.py --manifest approved-configuration.json --sql-dir ../../../db/sql --url https://ardva.site.local \\
                      --out iq-report --by "Name of the person running it"

Database checks use IQ_DATABASE_URL with psycopg when it is set (inside the application image, as install.sh
does), otherwise psql with the usual PG* environment (a DBA connection to the Ardva Solutions database).
Checks:
  * every SQL migration file shipped has the SHA-256 of the approved build, and none is missing or extra;
  * the database is at the approved migration (alembic head) and its role templates per module are as approved;
  * every company table the application can reach has forced row-level security;
  * WAL archiving is on and a segment is archived at least every 15 minutes (the RPO);
  * the web address answers over HTTPS with the security headers, and /health is ok;
  * the API documentation is not served (production).
Exit code 0 when every check passes.
"""

from __future__ import annotations

import argparse
import datetime as dt
import getpass
import hashlib
import json
import os
import socket
import ssl
import subprocess
import sys
import urllib.request
from pathlib import Path


def psql(sql: str) -> list[str]:
    url = os.environ.get("IQ_DATABASE_URL")
    if url:
        import psycopg  # in the application image

        with psycopg.connect(url.replace("postgresql+psycopg://", "postgresql://")) as conn:
            return ["|".join("" if v is None else str(v) for v in row) for row in conn.execute(sql).fetchall()]
    out = subprocess.run(["psql", "-X", "-At", "-v", "ON_ERROR_STOP=1", "-d", os.environ.get("PGDATABASE", "ardva"), "-c", sql],
                         capture_output=True, text=True, timeout=60, check=True)
    return [line for line in out.stdout.splitlines() if line]


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check_files(manifest: dict, sql_dir: Path) -> tuple[bool, str]:
    want = manifest["sql_files"]
    have = {p.name: sha(p) for p in sorted(sql_dir.glob("*.sql"))}
    wrong = [n for n, h in want.items() if have.get(n) != h]
    extra = sorted(set(have) - set(want))
    return not wrong and not extra, f"{len(have)} files; changed or missing: {wrong or 'none'}; extra: {extra or 'none'}"


def guarded(name: str, fn) -> tuple[str, bool, str]:
    try:
        ok, evidence = fn()
        return name, ok, evidence
    except Exception as e:  # noqa: BLE001 (any failure to check is a failed check, with its reason)
        detail = getattr(e, "stderr", "") or str(e)
        return name, False, f"could not check: {detail.strip()[:200]}"


def check_db(manifest: dict) -> list[tuple[str, bool, str]]:
    out = []

    def head():
        h = psql("SELECT version_num FROM alembic_version")
        return h == [manifest["alembic_head"]], f"database {h}, approved {manifest['alembic_head']}"
    out.append(guarded("Database at the approved migration", head))
    def roles():
        got = dict(line.split("|") for line in psql("SELECT module_code, count(*) FROM platform.role_template GROUP BY 1 ORDER BY 1"))
        return got == {k: str(v) for k, v in manifest["role_templates"].items()}, f"database {got}"
    out.append(guarded("Role templates per module as approved", roles))

    def rls():
        missing = psql("""SELECT n.nspname || '.' || c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                           JOIN pg_attribute a ON a.attrelid = c.oid AND a.attname = 'tenant_id'
                          WHERE c.relkind IN ('r', 'p') AND n.nspname <> 'platform' AND NOT (c.relrowsecurity AND c.relforcerowsecurity)
                            AND has_table_privilege('ardva_app', c.oid, 'SELECT')""")
        return not missing, f"without: {missing or 'none'}"
    out.append(guarded("Forced row-level security on every company table", rls))

    def wal():
        st = dict(line.split("|") for line in psql("SELECT name, setting FROM pg_settings WHERE name IN ('archive_mode', 'archive_timeout', 'wal_level')"))
        ok = st.get("archive_mode") == "on" and 0 < int(st.get("archive_timeout", "0")) <= 900 and st.get("wal_level") in ("replica", "logical")
        return ok, str(st)
    out.append(guarded("WAL archiving for point-in-time recovery (RPO 15 min)", wal))
    return out


def check_web(url: str) -> list[tuple[str, bool, str]]:
    out = []
    try:
        ctx = ssl.create_default_context()
        with urllib.request.urlopen(f"{url}/health", timeout=10, context=ctx) as r:  # noqa: S310 (the address being qualified)
            body, headers = r.read().decode(), r.headers
        out.append(("Web address answers over HTTPS and /health is ok", url.startswith("https://") and '"ok"' in body, body[:80]))
        need = {"Strict-Transport-Security", "X-Content-Type-Options", "X-Frame-Options", "Content-Security-Policy"}
        got = {h for h in need if headers.get(h)}
        out.append(("Security headers present", got == need, f"missing: {sorted(need - got) or 'none'}"))
        try:
            urllib.request.urlopen(f"{url}/api/docs", timeout=10, context=ctx)  # noqa: S310
            out.append(("API documentation not served in production", False, "/api/docs answered"))
        except urllib.error.HTTPError as e:
            out.append(("API documentation not served in production", e.code == 404, f"HTTP {e.code}"))
    except (urllib.error.URLError, socket.timeout, ssl.SSLError) as e:
        out.append(("Web address answers over HTTPS and /health is ok", False, str(e)[:200]))
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--sql-dir", required=True)
    ap.add_argument("--url", default="")
    ap.add_argument("--out", default="iq-report")
    ap.add_argument("--by", default=getpass.getuser())
    a = ap.parse_args()
    manifest = json.loads(Path(a.manifest).read_text())
    results = [("SQL migration files as approved", *check_files(manifest, Path(a.sql_dir)))]
    results += check_db(manifest)
    if a.url:
        results += check_web(a.url.rstrip("/"))
    passed = all(ok for _, ok, _ in results)
    report = {"system": "Ardva Solutions", "version": manifest["version"], "ran_at": dt.datetime.now(dt.timezone.utc).isoformat(), "ran_by": a.by,
              "host": socket.gethostname(), "manifest_sha256": sha(Path(a.manifest)), "passed": passed,
              "checks": [{"check": n, "passed": ok, "evidence": ev} for n, ok, ev in results]}
    Path(f"{a.out}.json").write_text(json.dumps(report, indent=2))
    lines = [f"IQ report - Ardva Solutions {manifest['version']} - {report['ran_at']} - run by {a.by} on {report['host']}", ""]
    lines += [f"[{'PASS' if ok else 'FAIL'}] {n}: {ev}" for n, ok, ev in results]
    lines += ["", f"RESULT {'all checks passed' if passed else 'some checks failed'}"]
    Path(f"{a.out}.txt").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
