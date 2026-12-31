"""Electronic signatures: what is signed and how a signature is shown.

The signature links to the SHA-256 of the record content at the moment of
signing (21 CFR 11.70). The content hash uses a canonical JSON form, so the
same content always gives the same hash, whatever the key order.
Every signed record and print-out shows the signer's printed name, the date
and time and the meaning (21 CFR 11.50).
"""

from __future__ import annotations

import datetime as dt
import decimal
import hashlib
import json
import uuid
from typing import Any, Mapping

MEANING_TEXT = {
    "authored": "Prepared by",
    "reviewed": "Reviewed by",
    "approved": "Approved by",
    "verified": "Verified by",
    "released": "Released by",
    "rejected": "Rejected by",
    "witnessed": "Witnessed by",
    "trained": "Read and understood by",
    "qualified": "Assessed and qualified by",
}

# Bookkeeping fields that change without the content changing.
NOT_CONTENT = frozenset({"row_version", "updated_at", "created_at", "tenant_id"})


def _default(value: Any) -> Any:
    if isinstance(value, (uuid.UUID, decimal.Decimal)):
        return str(value)
    if isinstance(value, dt.datetime):
        if value.tzinfo is None:
            raise ValueError("timestamps in signed content must carry a time zone")
        return value.astimezone(dt.timezone.utc).isoformat()
    if isinstance(value, dt.date):
        return value.isoformat()
    if isinstance(value, (set, frozenset)):
        return sorted(value)
    raise TypeError(f"cannot sign a value of type {type(value).__name__}")


def canonical_json(content: Mapping[str, Any]) -> str:
    body = {k: v for k, v in content.items() if k not in NOT_CONTENT}
    return json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=_default)


def content_hash(content: Mapping[str, Any]) -> str:
    return hashlib.sha256(canonical_json(content).encode("utf-8")).hexdigest()


def manifestation(*, meaning: str, signer_name: str, signer_username: str, signed_at: dt.datetime,
                  time_zone: str = "UTC", reason: str | None = None) -> str:
    """The line printed with the record, e.g.
    'Approved by Jane Doe (jdoe) on 2027-03-01 13:22 EAT (10:22 UTC) - Reason: ...'"""
    from zoneinfo import ZoneInfo

    utc = signed_at.astimezone(dt.timezone.utc)
    local = signed_at.astimezone(ZoneInfo(time_zone))
    when = f"{local:%Y-%m-%d %H:%M} {local.tzname()}"
    if time_zone != "UTC":
        when += f" ({utc:%H:%M} UTC)"
    text = f"{MEANING_TEXT[meaning]} {signer_name} ({signer_username}) on {when}"
    if reason:
        text += f" - Reason: {reason}"
    return text
