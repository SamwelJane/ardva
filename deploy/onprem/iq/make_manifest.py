#!/usr/bin/env python3
"""Writes approved-configuration.json for a build: the SHA-256 of every SQL migration, the Alembic head, and the
role templates per module read from a reference database migrated from this build (PG* environment).

  python3 make_manifest.py --version 1.3.0 --sql-dir ../../../db/sql --versions ../../../backend/migrations/versions > approved-configuration.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", required=True)
    ap.add_argument("--sql-dir", required=True)
    ap.add_argument("--versions", required=True)
    a = ap.parse_args()
    files = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(Path(a.sql_dir).glob("*.sql"))}
    revs, downs = set(), set()
    for p in Path(a.versions).glob("*.py"):
        text = p.read_text()
        if m := re.search(r'^revision = "([^"]+)"', text, re.M):
            revs.add(m.group(1))
        if m := re.search(r'^down_revision = "([^"]+)"', text, re.M):
            downs.add(m.group(1))
    heads = sorted(revs - downs)
    if len(heads) != 1:
        print(f"expected one Alembic head, found {heads}", file=sys.stderr)
        return 1
    out = subprocess.run(["psql", "-X", "-At", "-c", "SELECT module_code, count(*) FROM platform.role_template GROUP BY 1 ORDER BY 1"],
                         capture_output=True, text=True, check=True).stdout
    roles = {k: int(v) for k, v in (line.split("|") for line in out.splitlines() if line)}
    print(json.dumps({"version": a.version, "alembic_head": heads[0], "sql_files": files, "role_templates": roles}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
