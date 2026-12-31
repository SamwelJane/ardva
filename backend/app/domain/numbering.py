"""Record numbering patterns. Numbers are issued by core.next_number in the
database (so they are never duplicated); this formatter shows a preview when a
company sets up a pattern, and is tested to match core.format_number."""

from __future__ import annotations

import datetime as dt
import re

from .errors import Invalid

_SEQ = re.compile(r"\{SEQ(?::(\d+))?\}")
_ALLOWED = re.compile(r"^(?:[A-Za-z0-9/._-]|\{YYYY\}|\{YY\}|\{MM\}|\{SEQ(?::\d)?\})+$")


def validate_pattern(pattern: str) -> None:
    if not _ALLOWED.match(pattern):
        raise Invalid("Use letters, digits, / . _ - and the parts {YYYY}, {YY}, {MM}, {SEQ} or {SEQ:n}.",
                      code="bad_pattern")
    if len(_SEQ.findall(pattern)) != 1:
        raise Invalid("The pattern needs exactly one {SEQ} part.", code="bad_pattern")


def format_number(pattern: str, seq: int, at: dt.date) -> str:
    out = pattern.replace("{YYYY}", f"{at.year:04d}").replace("{YY}", f"{at.year % 100:02d}")
    out = out.replace("{MM}", f"{at.month:02d}")
    m = _SEQ.search(out)
    if m is None:
        raise Invalid("The pattern needs a {SEQ} part.", code="bad_pattern")
    width = int(m.group(1) or 1)
    return _SEQ.sub(str(seq).zfill(width), out, count=1)
