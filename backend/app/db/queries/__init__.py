"""Named SQL queries, kept in .sql files so they can be reviewed as SQL and run
against a real database by tests/test_queries_run.py.

Blocks start with ``-- name: <query name>``; parameters are written ``:name``
(SQLAlchemy's bind syntax). Use CAST(x AS type) rather than ``x::type`` next to
a parameter, so the two never touch.
"""

from __future__ import annotations

import re
from pathlib import Path

HERE = Path(__file__).parent
_NAME = re.compile(r"^--\s*name:\s*([a-z_][a-z0-9_]*)\s*$", re.M)
# The same rule SQLAlchemy's text() uses to find bind parameters.
BIND = re.compile(r"(?<![:\w\\]):(\w+)(?!:)")


def load(directory: Path = HERE) -> dict[str, str]:
    queries: dict[str, str] = {}
    for path in sorted(directory.glob("*.sql")):
        text = path.read_text(encoding="utf-8")
        marks = list(_NAME.finditer(text))
        for i, mark in enumerate(marks):
            end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
            body = text[mark.end():end].strip()
            body = "\n".join(line for line in body.splitlines() if not line.lstrip().startswith("--")).strip()
            name = mark.group(1)
            if name in queries:
                raise ValueError(f"query {name!r} is defined twice")
            queries[name] = body
    return queries


def params_of(sql: str) -> list[str]:
    seen: list[str] = []
    for m in BIND.finditer(sql):
        if m.group(1) not in seen:
            seen.append(m.group(1))
    return seen


SQL: dict[str, str] = load()
