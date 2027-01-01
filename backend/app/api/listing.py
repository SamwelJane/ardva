"""Writes docs/api.md: every address of the API with what it takes and gives, from the routes themselves.

    python -m app.api.listing ../docs/api.md        (from backend/; no database is needed)
"""

from __future__ import annotations

import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

from fastapi import FastAPI

HEAD = """# API

Generated from the routes by `python -m app.api.listing ../docs/api.md` (from `backend/`). Do not edit it by hand.

- `/api/v1` is for the people of a company, `/platform/v1` for Ardva staff and `/api/ext/v1` for systems with a key. The three have
  separate sign-ins, and a session of one does not open another.
- A request that changes something carries the header `X-Ardva-Client: web`. Errors have one shape:
  `{"error": {"code", "message", "details"}}`.
- An `input` with `signature` is an electronic signature: the password, and the authenticator code where the company asks for it.
- An `input` with `row_version` is refused with 409 when somebody else changed the record in the meantime.
- On a development installation the full schema is at `/api/openapi.json`. In production it is switched off (SEC-005).
"""


def fields(spec: dict[str, Any], op: dict[str, Any]) -> str:
    body: dict[str, Any] = op.get("requestBody", {}).get("content", {})
    schema: dict[str, Any] = dict(next(iter(body.values()), {})).get("schema", {})
    if "$ref" in schema:
        schema = spec["components"]["schemas"][schema["$ref"].rsplit("/", 1)[1]]
    need = set(schema.get("required", []))
    names = [n if n in need else f"{n}?" for n in schema.get("properties", {})]
    query = [p["name"] + ("" if p.get("required") else "?") for p in op.get("parameters", []) if p["in"] == "query"]
    return ", ".join([*names, *(f"query {q}" for q in query)])


def listing(app: FastAPI) -> str:
    spec = app.openapi()
    groups: dict[str, list[str]] = defaultdict(list)
    for path, ops in sorted(spec["paths"].items()):
        for method, op in ops.items():
            groups[(op.get("tags") or ["other"])[0]].append(f"| `{method.upper()} {path}` | {fields(spec, op)} |")
    out = [HEAD, f"{sum(map(len, groups.values()))} operations.\n"]
    for tag in sorted(groups):
        out += [f"## {tag[0].upper()}{tag[1:]}\n", "| Operation | Input (`?` may be left out) |", "| --- | --- |", *groups[tag], ""]
    return "\n".join(out)


if __name__ == "__main__":
    from app.core.config import Settings
    from app.main import create_app
    target = Path(sys.argv[1] if len(sys.argv) > 1 else "../docs/api.md")
    target.write_text(listing(create_app(Settings(environment="development", secret_box_key="A" * 43 + "=", badge_pepper="A" * 43 + "="))), encoding="utf-8")
    print(f"written: {target}")
