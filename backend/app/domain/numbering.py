"""Record numbering patterns. Numbers are issued by core.issue_number in the
database (so they are never duplicated); this formatter shows a preview when a
company sets up a pattern, and is tested to match core.format_number."""

from __future__ import annotations

import datetime as dt
import re

from .errors import Invalid

_SEQ = re.compile(r"\{(?:SEQ(?::([1-9]))?|(N{1,9}))\}")
_ALLOWED = re.compile(r"^(?:[A-Za-z0-9/._-]|\{(?:YYYY|YY|MM|CO|SITE|DEPT|SEQ(?::[1-9])?|N{1,9})\})+$")
SCOPES = {"company": (), "site": ("{SITE}",), "department": ("{DEPT}",), "site_department": ("{SITE}", "{DEPT}")}


def validate_pattern(pattern: str, *, reset_yearly: bool = False, scope: str = "company") -> None:
    if not _ALLOWED.match(pattern):
        raise Invalid("Use letters, digits, / . _ - and the parts {CO}, {SITE}, {DEPT}, {YYYY}, {YY}, {MM} and {NNN} (or {SEQ:n}).",
                      code="bad_pattern")
    if len(_SEQ.findall(pattern)) != 1:
        raise Invalid("The pattern needs exactly one running number, written {NNN} or {SEQ:n}.", code="bad_pattern")
    if reset_yearly and "{YYYY}" not in pattern and "{YY}" not in pattern:
        raise Invalid("Numbers that start again each year need the year in the pattern, or the same number comes back.", code="bad_pattern")
    if scope not in SCOPES:
        raise Invalid("Count by company, site, department, or site and department.", code="bad_pattern")
    missing = [t for t in SCOPES[scope] if t not in pattern]
    if missing:
        raise Invalid(f"Counting by {scope.replace('_', ' and ')} needs {' and '.join(missing)} in the pattern.", code="bad_pattern")


def format_number(pattern: str, seq: int, at: dt.date, *, co: str = "", site: str = "", dept: str = "") -> str:
    m = _SEQ.search(pattern)
    if m is None:
        raise Invalid("The pattern needs a {SEQ} part.", code="bad_pattern")
    width = len(m.group(2)) if m.group(2) else int(m.group(1) or 1)
    out = _SEQ.sub("\0", pattern, count=1)
    for token, value in (("{YYYY}", f"{at.year:04d}"), ("{YY}", f"{at.year % 100:02d}"), ("{MM}", f"{at.month:02d}"),
                         ("{CO}", co), ("{SITE}", site), ("{DEPT}", dept)):
        out = out.replace(token, value)
    return out.replace("\0", str(seq).zfill(width))
