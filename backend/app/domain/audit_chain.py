"""Offline verification of an exported audit trail.

Recomputes the same hash as audit.hash_of in db/sql/0003, so an inspector can
check an export without access to the database. ``jsonb_text`` reproduces
PostgreSQL's text form of jsonb (keys ordered by length, then bytes;
', ' and ': ' separators), which is what the database hashes.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
from dataclasses import dataclass
from typing import Any, Iterable, Mapping

GENESIS = "0" * 64


def _json_string(value: str) -> str:
    out = ['"']
    for ch in value:
        code = ord(ch)
        if ch == '"':
            out.append('\\"')
        elif ch == "\\":
            out.append("\\\\")
        elif ch == "\b":
            out.append("\\b")
        elif ch == "\f":
            out.append("\\f")
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\r":
            out.append("\\r")
        elif ch == "\t":
            out.append("\\t")
        elif code < 0x20:
            out.append(f"\\u{code:04x}")
        else:
            out.append(ch)
    out.append('"')
    return "".join(out)


def jsonb_text(value: Any) -> str:
    if value is None:
        return "null"
    if value is True:
        return "true"
    if value is False:
        return "false"
    if isinstance(value, str):
        return _json_string(value)
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        text = repr(value)
        return text[:-2] if text.endswith(".0") else text
    if isinstance(value, list):
        return "[" + ", ".join(jsonb_text(v) for v in value) + "]"
    if isinstance(value, Mapping):
        keys = sorted(value.keys(), key=lambda k: (len(k.encode("utf-8")), k.encode("utf-8")))
        return "{" + ", ".join(f"{_json_string(k)}: {jsonb_text(value[k])}" for k in keys) + "}"
    raise TypeError(f"not a JSON value: {type(value).__name__}")


def timestamp_text(value: dt.datetime | str) -> str:
    if isinstance(value, str):
        value = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    return value.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def hash_of(*, prev_hash: str, tenant_id: str, occurred_at: dt.datetime | str, user_id: str | None,
            actor: str, action: str, table_name: str | None, record_id: str | None,
            changes: Any, reason: str | None, signature_id: str | None, changes_text: str | None = None) -> str:
    if changes_text is None:
        changes_text = "" if changes is None else jsonb_text(changes)
    parts = [prev_hash, str(tenant_id), timestamp_text(occurred_at), user_id or "", actor, action,
             table_name or "", record_id or "", changes_text, reason or "", signature_id or ""]
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class ChainResult:
    ok: bool
    checked: int
    first_bad_id: int | None


def verify(events: Iterable[Mapping[str, Any]], *, expected_head: str | None = None) -> ChainResult:
    """Events in id order, as exported (changes as a JSON object, or changes_text)."""
    prev = GENESIS
    checked = 0
    for e in events:
        checked += 1
        computed = hash_of(prev_hash=e["prev_hash"], tenant_id=e["tenant_id"], occurred_at=e["occurred_at"],
                           user_id=e.get("user_id"), actor=e["actor"], action=e["action"],
                           table_name=e.get("table_name"), record_id=e.get("record_id"),
                           changes=e.get("changes"), reason=e.get("reason"),
                           signature_id=e.get("signature_id"), changes_text=e.get("changes_text"))
        if e["prev_hash"] != prev or e["hash"] != computed:
            return ChainResult(False, checked, int(e["id"]))
        prev = e["hash"]
    if expected_head is not None and expected_head != prev:
        return ChainResult(False, checked, None)
    return ChainResult(True, checked, None)


def load_export(text: str) -> list[dict]:
    return json.loads(text)
