#!/usr/bin/env python3
"""Operational qualification run: executes every automated test suite, keeps the raw logs as evidence with their
SHA-256, and writes results.json (one outcome per test) for build_docs.py.

  PGHOST=... PGPORT=... PGUSER=... python3 validation/oq/run_oq.py --out validation/oq/run-<date> [--skip-e2e] [--with-dr]

Suites: database tests (db/tests/run.sh), backend tests (pytest, JUnit XML), browser tests (frontend/e2e, against
the built frontend), and with --with-dr the disaster recovery rehearsal. A suite that cannot start is recorded as
not executed, never as passed.
"""

from __future__ import annotations

import argparse
import datetime as dt
import getpass
import hashlib
import json
import os
import platform
import re
import socket
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def run(cmd: list[str], log: Path, cwd: Path, timeout: int, env: dict | None = None) -> int:
    with log.open("w") as f:
        try:
            return subprocess.run(cmd, cwd=cwd, stdout=f, stderr=subprocess.STDOUT, timeout=timeout,
                                  env={**os.environ, **(env or {})}).returncode
        except (OSError, subprocess.TimeoutExpired) as e:
            f.write(f"\nNOT EXECUTED: {e}\n")
            return -1


def checks_from_lines(prefix: str, text: str, suite_of_line) -> list[dict]:
    out, suite = [], None
    for line in text.splitlines():
        suite = suite_of_line(line) or suite
        m = re.match(r"^(PASS|FAIL) (.*?)( :: (.*))?$", line)
        if m and suite:
            out.append({"id": f"{prefix}:{suite}", "check": m[2], "outcome": "passed" if m[1] == "PASS" else "failed", "detail": m[4] or ""})
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--skip-e2e", action="store_true")
    ap.add_argument("--with-dr", action="store_true")
    a = ap.parse_args()
    out = Path(a.out).resolve()
    (out / "logs").mkdir(parents=True, exist_ok=True)
    results: list[dict] = []
    suites: dict[str, dict] = {}

    # database tests
    log = out / "logs" / "db-tests.log"
    code = run([str(ROOT / "db/tests/run.sh")], log, ROOT, 3600)
    text = log.read_text()
    db = checks_from_lines("db", text, lambda line: line[3:].strip() if line.startswith("== ") else None)
    results += db
    suites["database"] = {"exit": code, "checks": len(db), "log": "logs/db-tests.log"}

    # backend tests
    log, xml = out / "logs" / "backend-tests.log", out / "logs" / "backend-junit.xml"
    code = run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", f"--junitxml={xml}"], log, ROOT / "backend", 3600)
    count = 0
    if xml.exists():
        for case in ET.parse(xml).getroot().iter("testcase"):
            file = Path((case.get("classname") or "").replace(".", "/")).name
            name = case.get("name") or ""
            if not file:  # a module skipped at collection: the name is the module
                file, name = name.split(".")[-1], "collection"
            if case.find("skipped") is not None:
                outcome, detail = "not executed", (case.find("skipped").get("message") or "")[:200]
            elif case.find("failure") is not None or case.find("error") is not None:
                el = case.find("failure") if case.find("failure") is not None else case.find("error")
                outcome, detail = "failed", (el.get("message") or "")[:300]
            else:
                outcome, detail = "passed", ""
            results.append({"id": f"py:{file}::{name}", "check": name, "outcome": outcome, "detail": detail})
            count += 1
    suites["backend"] = {"exit": code, "checks": count, "log": "logs/backend-tests.log"}

    # browser tests
    if not a.skip_e2e:
        shots = out / "screens"
        shots.mkdir(exist_ok=True)
        total = 0
        for script in sorted((ROOT / "frontend/e2e").glob("test_*_ui.py")):
            log = out / "logs" / f"e2e-{script.stem}.log"
            code = run([sys.executable, str(script), str(shots)], log, ROOT / "frontend", 1200)
            got = checks_from_lines("e2e", log.read_text(), lambda line, s=script.stem: s)
            if not got:
                got = [{"id": f"e2e:{script.stem}", "check": "run", "outcome": "not executed", "detail": f"exit {code}"}]
            results += got
            total += len(got)
        suites["browser"] = {"checks": total, "screens": "screens/"}

    if a.with_dr:
        log = out / "logs" / "dr-rehearsal.log"
        code = run(["bash", str(ROOT / "deploy/dr/dr_rehearsal.sh")], log, ROOT, 1800)
        ok = "RESULT DR rehearsal passed" in log.read_text()
        results.append({"id": "tool:dr_rehearsal", "check": "backup, point-in-time restore, verification",
                        "outcome": "passed" if ok else "failed" if code >= 0 else "not executed", "detail": ""})

    evidence = {p.relative_to(out).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                for p in sorted(out.rglob("*")) if p.is_file() and p.name != "results.json"}
    commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip() or "not a git checkout"
    doc = {"run_at": dt.datetime.now(dt.timezone.utc).isoformat(), "run_by": getpass.getuser(), "host": socket.gethostname(),
           "platform": platform.platform(), "python": platform.python_version(), "commit": commit, "suites": suites,
           "results": results, "evidence_sha256": evidence}
    (out / "results.json").write_text(json.dumps(doc, indent=1))
    failed = sum(r["outcome"] == "failed" for r in results)
    print(f"{len(results)} checks: {sum(r['outcome'] == 'passed' for r in results)} passed, {failed} failed, "
          f"{sum(r['outcome'] == 'not executed' for r in results)} not executed -> {out / 'results.json'}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
