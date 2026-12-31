"""Runs SQL on a real PostgreSQL through psql, for the tests that cross-check
Python against the database. Set PGHOST/PGPORT/PGUSER to a server where the
user may create databases; the tests are skipped when none is reachable."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
APPLY = ROOT / "db" / "apply.sh"


def available() -> bool:
    if not shutil.which("psql"):
        return False
    try:
        subprocess.run(["psql", "-X", "-d", "postgres", "-tAc", "select 1"], check=True,
                       capture_output=True, timeout=10)
        return True
    except (subprocess.SubprocessError, OSError):
        return False


requires_pg = pytest.mark.skipif(not available(), reason="no PostgreSQL reachable through psql")


def migrate(db: str) -> None:
    """A fresh database with every migration. The files are applied once per version of db/sql, to a template that
    each test module's database is then copied from: the same schema, without applying 30 files every time."""
    digest = hashlib.sha256(b"".join(p.read_bytes() for p in sorted((ROOT / "db" / "sql").glob("*.sql")))).hexdigest()
    template = f"ardva_template_{digest[:12]}"
    if psql("postgres", f"SELECT count(*) FROM pg_database WHERE datname = '{template}'") == "0":
        subprocess.run([str(APPLY), f"{template}_new"], check=True, capture_output=True, timeout=300)
        psql("postgres", f'ALTER DATABASE "{template}_new" RENAME TO "{template}"')  # only a complete one gets the name
    psql("postgres", f'DROP DATABASE IF EXISTS "{db}" WITH (FORCE)')
    psql("postgres", f'CREATE DATABASE "{db}" TEMPLATE "{template}" OWNER ardva_owner')


def psql(db: str, sql: str) -> str:
    done = subprocess.run(["psql", "-X", "-q", "-v", "ON_ERROR_STOP=1", "-tA", "-d", db, "-f", "-"],
                          input=sql, text=True, capture_output=True, timeout=60)
    if done.returncode != 0:
        raise RuntimeError(done.stderr)
    return done.stdout.strip()


def psql_json(db: str, sql: str):
    out = psql(db, sql)
    lines = [line for line in out.splitlines() if line.strip()]
    return json.loads(lines[-1]) if lines else None


def quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"
