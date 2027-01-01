"""The content of a document laid out by a template: one entry per section, in the
template's order. The same reading of the text feeds the screen, the PDF and the
Word file, so a clause has the same number everywhere.

Marks at the start of a line: '+ ' a numbered clause (4.1), '++ ' a sub-clause
(4.1.1), '- ' a bullet, '## ' a sub-heading. **bold** inside a line."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from .company_config import Section, Template
from .errors import Invalid

AUTOMATIC = {"revision_history", "annexures", "signatures", "distribution"}  # filled from the records, not typed
TABLES = {"table": None, "abbreviations": ["Abbreviation", "Meaning"]}
MAX_TEXT, MAX_ROWS, MAX_CELL = 200_000, 500, 2_000


@dataclass
class Line:
    kind: str  # 'para', 'clause', 'sub', 'bullet', 'heading'
    text: str
    number: str = ""


@dataclass
class Part:
    number: str
    title: str
    kind: str
    lines: list[Line] = field(default_factory=list)
    columns: list[str] = field(default_factory=list)
    rows: list[list[str]] = field(default_factory=list)
    page_break_before: bool = False
    borders: str = "all"
    header_shade: bool = True
    guidance: str = ""


def _letter(n: int) -> str:
    out = ""
    while n:
        n, r = divmod(n - 1, 26)
        out = chr(65 + r) + out
    return out


def number_of(style: str, n: int) -> str:
    return {"decimal": f"{n}", "decimal_dot": f"{n}.0", "letter": _letter(n), "none": ""}[style]


def roman(n: int) -> str:
    out = ""
    for v, s in ((100, "C"), (90, "XC"), (50, "L"), (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")):
        while n >= v:
            out, n = out + s, n - v
    return out


def annexure_label(style: str, n: int) -> str:
    return "Annexure " + {"roman": roman(n), "letter": _letter(n), "number": str(n)}[style]


def lines_of(text: str, prefix: str) -> list[Line]:
    """The lines of a text, with the clause numbers worked out."""
    out: list[Line] = []
    a = b = 0
    dot = f"{prefix.removesuffix('.0')}." if prefix else ""
    for raw in (text or "").replace("\r\n", "\n").split("\n"):
        line = raw.strip()
        if not line:
            continue
        if line.startswith("++ "):
            a = a or 1
            b += 1
            out.append(Line("sub", line[3:].strip(), f"{dot}{a}.{b}"))
        elif line.startswith("+ "):
            a, b = a + 1, 0
            out.append(Line("clause", line[2:].strip(), f"{dot}{a}"))
        elif line.startswith("- "):
            out.append(Line("bullet", line[2:].strip()))
        elif line.startswith("## "):
            out.append(Line("heading", line[3:].strip()))
        else:
            out.append(Line("para", line))
    return out


def blank(template: Template) -> dict[str, Any]:
    """The content a new document starts with."""
    return {"sections": [_blank(s) for s in template.sections]}


def _blank(s: Section) -> dict[str, Any]:
    if s.kind in AUTOMATIC:
        return {"title": s.title}
    if s.kind in TABLES:
        return {"title": s.title, "rows": []}
    return {"title": s.title, "text": ""}


def clean(template: Template, content: dict[str, Any]) -> dict[str, Any]:
    """The content as it will be stored, or Invalid. Sections keep the order of the template; a company's own extra
    sections stand where the author put them, after the template section they follow."""
    given = content.get("sections")
    if not isinstance(given, list) or not all(isinstance(s, dict) and isinstance(s.get("title"), str) for s in given):
        raise Invalid("The content needs a list of sections, each with a title.", code="bad_content")
    known = {s.title.lower(): s for s in template.sections}
    seen: set[str] = set()
    out: list[dict[str, Any]] = []
    order: list[int] = []
    for s in given:
        title = " ".join(s["title"].split())
        key = title.lower()
        if not 2 <= len(title) <= 120:
            raise Invalid("A section title has 2 to 120 characters.", code="bad_content")
        if key in seen:
            raise Invalid(f"The section '{title}' appears twice.", code="bad_content")
        seen.add(key)
        rule = known.get(key)
        if rule is None and not template.extra_sections:
            raise Invalid(f"The template does not allow the extra section '{title}'.", code="bad_content", details={"section": title})
        if rule is not None:
            order.append(template.sections.index(rule))
        out.append(_section(rule.title if rule else title, rule, s))
    if order != sorted(order):
        raise Invalid("The sections of the template keep their order.", code="bad_content")
    lost = [s.title for s in template.sections if s.required and s.title.lower() not in seen]
    if lost:
        raise Invalid(f"The template requires the section '{lost[0]}'.", code="bad_content", details={"sections": lost})
    return {"sections": out}


def _section(title: str, rule: Section | None, s: dict[str, Any]) -> dict[str, Any]:
    kind = rule.kind if rule else "text"
    if kind in AUTOMATIC:
        return {"title": title}
    if kind in TABLES:
        width = len(columns_of(rule))
        rows = s.get("rows") or []
        if not isinstance(rows, list) or len(rows) > MAX_ROWS:
            raise Invalid(f"The table '{title}' has at most {MAX_ROWS} rows.", code="bad_content")
        kept = []
        for r in rows:
            if not isinstance(r, list) or len(r) > width or not all(isinstance(c, str) and len(c) <= MAX_CELL for c in r):
                raise Invalid(f"A row of the table '{title}' does not fit its columns.", code="bad_content", details={"section": title})
            if any(c.strip() for c in r):
                kept.append([c.strip() for c in r] + [""] * (width - len(r)))
        return {"title": title, "rows": kept}
    text = s.get("text") or ""
    if not isinstance(text, str) or len(text) > MAX_TEXT:
        raise Invalid(f"The text of '{title}' is too long.", code="bad_content")
    return {"title": title, "text": text.replace("\r\n", "\n").rstrip()}


def columns_of(rule: Section | None) -> list[str]:
    if rule is None:
        return []
    return (rule.table.columns if rule.table and rule.table.columns else None) or TABLES.get(rule.kind) or ["Item", "Details"]


def missing(template: Template, content: dict[str, Any]) -> list[str]:
    """Required sections nobody has written yet: a version is not submitted with them empty."""
    have = {s["title"].lower(): s for s in content.get("sections", [])}
    return [s.title for s in template.sections if s.required and s.kind not in AUTOMATIC
            and not ((have.get(s.title.lower()) or {}).get("text", "").strip() or (have.get(s.title.lower()) or {}).get("rows"))]


def parts(template: Template, content: dict[str, Any], automatic: dict[str, tuple[list[str], list[list[str]]]] | None = None) -> list[Part]:
    """The sections as they are printed. `automatic` gives columns and rows for the sections filled from the records."""
    known = {s.title.lower(): s for s in template.sections}
    out: list[Part] = []
    for i, s in enumerate(content.get("sections", []), 1):
        rule = known.get(s["title"].lower())
        n = number_of(template.numbering, i)
        part = Part(n, s["title"], rule.kind if rule else "text", page_break_before=bool(rule and rule.page_break_before), guidance=rule.guidance if rule else "")
        if part.kind in AUTOMATIC:
            part.columns, part.rows = (automatic or {}).get(part.kind, ([], []))
        elif part.kind in TABLES:
            part.columns, part.rows = columns_of(rule), s.get("rows", [])
            if rule and rule.table:
                part.borders, part.header_shade = rule.table.borders, rule.table.header_shade
                part.rows = part.rows or [[""] * len(part.columns)] * rule.table.rows
        else:
            part.lines = lines_of(s.get("text", ""), n)
        out.append(part)
    return out


def flatten(template: Template, content: dict[str, Any]) -> str:
    """The same content as plain text: what is searched, read on a phone and covered by older screens."""
    out: list[str] = []
    for p in parts(template, content):
        if p.kind in AUTOMATIC:
            continue
        out.append(f"# {p.number + ' ' if p.number else ''}{p.title}")
        for line in p.lines:
            lead = {"bullet": "- ", "heading": "## "}.get(line.kind, "")
            out.append(lead + (f"{line.number} " if line.number else "") + re.sub(r"\*\*(.+?)\*\*", r"\1", line.text))
            if line.kind in ("para", "clause", "sub"):
                out.append("")
        out += [" | ".join(r) for r in p.rows if any(r)]
        out.append("")
    return "\n".join(out).strip()


def compare(older: dict[str, Any] | None, newer: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Section by section: what was added, removed or rewritten between two versions."""
    a = {s["title"].lower(): s for s in (older or {}).get("sections", [])}
    b = {s["title"].lower(): s for s in (newer or {}).get("sections", [])}
    out = []
    for key in [*b, *(k for k in a if k not in b)]:
        x, y = a.get(key), b.get(key)
        state = "added" if x is None else "removed" if y is None else "same" if x == y else "changed"
        out.append({"title": (y or x or {})["title"], "state": state, "before": _plain(x), "after": _plain(y)})
    return out


def _plain(s: dict[str, Any] | None) -> list[str]:
    if s is None:
        return []
    return [x for x in s.get("text", "").split("\n") if x.strip()] + [" | ".join(r) for r in s.get("rows", [])]
