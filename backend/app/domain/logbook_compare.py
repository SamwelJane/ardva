"""What changed between two versions of a logbook format: columns, header fields, layout, words."""

from __future__ import annotations

from typing import Any

from app.domain.logbook_layout import Layout

WORDS = {"label": "name", "type": "kind of value", "unit": "unit", "min": "lower limit", "max": "upper limit", "required": "required", "critical": "checked by a second person",
         "options": "choices", "decimals": "decimals", "max_length": "length", "calc": "calculation"}


PLAIN = Layout().model_dump()


def said(field: str, v: Any) -> Any:
    """A value left open and the standard one are the same; a limit of 0 is not an open limit."""
    if v is None or v is False or v == "" or v == [] or (field == "max_length" and v == 500):
        return None
    return v


def _fields(before: list[dict], after: list[dict], what: str) -> list[dict]:
    old, new = {c["key"]: c for c in before}, {c["key"]: c for c in after}
    out = [{"what": what, "change": "removed", "name": c["label"], "detail": ""} for k, c in old.items() if k not in new]
    for k, c in new.items():
        if k not in old:
            out.append({"what": what, "change": "added", "name": c["label"], "detail": c.get("type", "")})
            continue
        o = old[k]
        for f, word in WORDS.items():
            a, b = said(f, o.get(f)), said(f, c.get(f))
            if a != b:
                out.append({"what": what, "change": "changed", "name": c["label"], "detail": f"{word}: {show(a)} → {show(b)}"})
    kept_old, kept_new = [k for k in old if k in new], [k for k in new if k in old]
    if kept_old != kept_new:
        out.append({"what": what, "change": "order", "name": "", "detail": " · ".join(new[k]["label"] for k in new)})
    return out


def show(v: Any) -> str:
    if v is None or v == "" or v == []:
        return "none"
    if isinstance(v, bool):
        return "yes" if v else "no"
    if isinstance(v, (list, tuple)):
        return ", ".join(show(x.get("label", x) if isinstance(x, dict) else x) for x in v)
    if isinstance(v, dict):
        return ", ".join(f"{k} {show(x)}" for k, x in v.items())
    return str(v)


def compare(before: dict, after: dict) -> list[dict]:
    out = []
    for k, word in (("name", "Title"), ("purpose", "Purpose"), ("instructions", "Instructions")):
        if (before.get(k) or "") != (after.get(k) or ""):
            out.append({"what": word, "change": "changed", "name": "", "detail": f"{show(before.get(k))} → {show(after.get(k))}"})
    out += _fields(before.get("header") or [], after.get("header") or [], "Header field")
    out += _fields(before.get("columns") or [], after.get("columns") or [], "Column")
    a, b = {**PLAIN, **(before.get("layout") or {})}, {**PLAIN, **(after.get("layout") or {})}
    for k in sorted(set(a) | set(b)):
        if a.get(k) != b.get(k):
            out.append({"what": "Layout", "change": "changed", "name": k.replace("_", " "), "detail": f"{show(a.get(k))} → {show(b.get(k))}"})
    return out
