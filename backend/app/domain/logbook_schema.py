"""Logbook templates: the column definitions and the checking of entry values.

A template is a list of columns. Each column has a key, a label and a type;
optional: required, critical (the entry needs a second person to verify it),
unit, decimals, min and max (the acceptance limits), options (for 'select'),
max_length (for 'text').

A value outside its limits is recorded as read, never refused: the entry is
flagged, needs a comment and always needs verification. Refusing an out-of-limit
reading would hide an excursion, which GMP forbids.
"""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

from .errors import Invalid

TYPES = ("text", "number", "date", "time", "select", "boolean", "calc")
CALC_OPS = ("duration", "difference", "sum", "average")
_KEY = re.compile(r"^[a-z][a-z0-9_]{0,29}$")
_ALLOWED = {"key", "label", "type", "required", "critical", "unit", "decimals", "min", "max", "options", "max_length",
            "calc"}


def _num(value: Any, where: str) -> Decimal:
    if isinstance(value, bool):
        raise Invalid(f"{where} must be a number.", code="bad_template")
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise Invalid(f"{where} must be a number.", code="bad_template") from None


def validate_columns(columns: Any) -> list[dict]:
    """Checks and normalises a template's columns; raises Invalid with every problem found."""
    if not isinstance(columns, list) or not 1 <= len(columns) <= 40:
        raise Invalid("A template has 1 to 40 columns.", code="bad_template")
    problems: list[str] = []
    out: list[dict] = []
    seen: set[str] = set()
    for i, col in enumerate(columns, start=1):
        where = f"Column {i}"
        if not isinstance(col, dict):
            problems.append(f"{where}: not a column definition.")
            continue
        extra = set(col) - _ALLOWED
        if extra:
            problems.append(f"{where}: unknown settings {', '.join(sorted(extra))}.")
        key = col.get("key", "")
        if not isinstance(key, str) or not _KEY.match(key):
            problems.append(f"{where}: the key must be lower case letters, digits or _, starting with a letter.")
        elif key in seen:
            problems.append(f"{where}: the key {key!r} is used twice.")
        seen.add(str(key))
        label = str(col.get("label", "")).strip()
        if len(label) < 2:
            problems.append(f"{where}: give the column a label.")
        kind = col.get("type")
        if kind not in TYPES:
            problems.append(f"{where}: the type must be one of {', '.join(TYPES)}.")
        clean = {"key": key, "label": label, "type": kind, "required": bool(col.get("required", False)),
                 "critical": bool(col.get("critical", False))}
        try:
            if kind == "calc":
                calc = col.get("calc")
                if not isinstance(calc, dict) or calc.get("op") not in CALC_OPS:
                    raise Invalid(f"{where}: a calculated column needs one of {', '.join(CALC_OPS)}.", code="bad_template")
                if calc["op"] in ("duration", "difference"):
                    first, second = ("from", "to") if calc["op"] == "duration" else ("a", "b")
                    if not all(isinstance(calc.get(k), str) for k in (first, second)):
                        raise Invalid(f"{where}: name the two columns to calculate from.", code="bad_template")
                    clean["calc"] = {"op": calc["op"], first: calc[first], second: calc[second]}
                else:
                    of = calc.get("of")
                    if not isinstance(of, list) or not 2 <= len(of) <= 10 or not all(isinstance(k, str) for k in of):
                        raise Invalid(f"{where}: name 2 to 10 columns to calculate from.", code="bad_template")
                    clean["calc"] = {"op": calc["op"], "of": list(of)}
                clean["required"] = False
                if "unit" in col:
                    clean["unit"] = str(col["unit"])[:12]
                if "decimals" in col:
                    clean["decimals"] = max(0, min(int(col["decimals"]), 6))
                for bound in ("min", "max"):
                    if col.get(bound) is not None:
                        clean[bound] = float(_num(col[bound], f"{where} {bound}"))
            elif kind == "number":
                if "unit" in col:
                    clean["unit"] = str(col["unit"])[:12]
                if "decimals" in col:
                    decimals = int(col["decimals"])
                    if not 0 <= decimals <= 6:
                        raise Invalid(f"{where}: decimals must be 0 to 6.", code="bad_template")
                    clean["decimals"] = decimals
                for bound in ("min", "max"):
                    if col.get(bound) is not None:
                        clean[bound] = float(_num(col[bound], f"{where} {bound}"))
                if "min" in clean and "max" in clean and clean["min"] > clean["max"]:
                    problems.append(f"{where}: the lower limit is above the upper limit.")
            elif kind == "select":
                options = col.get("options")
                if not isinstance(options, list) or not 2 <= len(options) <= 30 or \
                        len({str(o).strip() for o in options}) != len(options):
                    problems.append(f"{where}: a choice column needs 2 to 30 different options.")
                else:
                    clean["options"] = [str(o).strip() for o in options]
            elif kind == "text":
                clean["max_length"] = max(1, min(int(col.get("max_length", 500)), 2000))
        except Invalid as e:
            problems.append(e.message)
        out.append(clean)
    by_key = {c["key"]: c for c in out}
    for c in out:
        if c.get("type") != "calc" or "calc" not in c:
            continue
        calc = c["calc"]
        sources = [calc["from"], calc["to"]] if calc["op"] == "duration" else \
            [calc["a"], calc["b"]] if calc["op"] == "difference" else calc["of"]
        want = "time" if calc["op"] == "duration" else "number"
        for k in sources:
            if k not in by_key or by_key[k]["type"] != want:
                problems.append(f"{c['label']}: '{k}' must be a {want} column of this template.")
    if problems:
        raise Invalid("The template has problems.", code="bad_template", details={"problems": problems})
    return out


def _minutes(t: str) -> int:
    hh, mm = t.split(":")[:2]
    return int(hh) * 60 + int(mm)


def calculate(col: dict, values: dict[str, Any]) -> float | int | None:
    """The value of a calculated column, or None while an input is missing.
    A duration that ends before it starts is taken to run past midnight."""
    calc = col["calc"]
    op = calc["op"]
    if op == "duration":
        start, end = values.get(calc["from"]), values.get(calc["to"])
        if start is None or end is None:
            return None
        minutes = _minutes(end) - _minutes(start)
        return minutes + 1440 if minutes < 0 else minutes
    if op == "difference":
        a, b = values.get(calc["a"]), values.get(calc["b"])
        if a is None or b is None:
            return None
        result: float = a - b
    else:
        raw = [values.get(k) for k in calc["of"]]
        if any(v is None for v in raw):
            return None
        items = [float(v) for v in raw if v is not None]
        result = sum(items) if op == "sum" else sum(items) / len(items)
    decimals = col.get("decimals", 6)
    result = round(result, decimals)
    return int(result) if float(result).is_integer() else result


@dataclass(frozen=True)
class CheckedEntry:
    values: dict[str, Any]
    excursions: dict[str, str]
    needs_verification: bool


def check_values(columns: list[dict], values: Any, *, verify_all: bool, comment: str | None) -> CheckedEntry:
    if not isinstance(values, dict):
        raise Invalid("The entry values are missing.", code="bad_entry")
    known = {c["key"] for c in columns}
    unknown = sorted(set(values) - known)
    if unknown:
        raise Invalid("The entry has fields that are not in the template.", code="bad_entry",
                      details={"fields": unknown})
    problems: dict[str, str] = {}
    out: dict[str, Any] = {}
    excursions: dict[str, str] = {}
    critical_present = False
    typed_calc = sorted(c["key"] for c in columns if c["type"] == "calc" and values.get(c["key"]) not in (None, ""))
    if typed_calc:
        raise Invalid("Calculated columns are filled in by the system.", code="bad_entry",
                      details={"fields": {k: "Calculated by the system; do not type it." for k in typed_calc}})
    for col in columns:
        key, kind = col["key"], col["type"]
        if kind == "calc":
            continue
        raw = values.get(key)
        if raw is None or (isinstance(raw, str) and raw.strip() == ""):
            if col.get("required"):
                problems[key] = "Required."
            continue
        try:
            if kind == "number":
                number = _num(raw, col["label"])
                decimals = col.get("decimals")
                if decimals is not None and -number.as_tuple().exponent > decimals:  # type: ignore[operator]
                    raise Invalid(f"Use at most {decimals} decimals.")
                out[key] = float(number) if number % 1 else int(number)
                if col.get("min") is not None and float(number) < col["min"]:
                    excursions[key] = "below_limit"
                if col.get("max") is not None and float(number) > col["max"]:
                    excursions[key] = "above_limit"
            elif kind == "date":
                out[key] = dt.date.fromisoformat(str(raw)).isoformat()
            elif kind == "time":
                out[key] = dt.time.fromisoformat(str(raw)).strftime("%H:%M")
            elif kind == "boolean":
                if not isinstance(raw, bool):
                    raise Invalid("Choose yes or no.")
                out[key] = raw
            elif kind == "select":
                if str(raw) not in col["options"]:
                    raise Invalid("Choose one of the options.")
                out[key] = str(raw)
            else:
                text = str(raw).strip()
                if len(text) > col.get("max_length", 500):
                    raise Invalid(f"Use at most {col.get('max_length', 500)} characters.")
                out[key] = text
        except (Invalid, ValueError) as e:
            problems[key] = e.message if isinstance(e, Invalid) else "Not a valid value."
            continue
        if col.get("critical"):
            critical_present = True
    if not problems:
        for col in columns:
            if col["type"] != "calc":
                continue
            value = calculate(col, out)
            if value is None:
                continue
            out[col["key"]] = value
            if col.get("min") is not None and value < col["min"]:
                excursions[col["key"]] = "below_limit"
            if col.get("max") is not None and value > col["max"]:
                excursions[col["key"]] = "above_limit"
            if col.get("critical"):
                critical_present = True
    if excursions and not (comment and comment.strip()):
        for key in excursions:
            problems.setdefault(key, "Outside the limits: add a comment saying what was done.")
    if problems:
        raise Invalid("Check the highlighted fields.", code="bad_entry", details={"fields": problems})
    return CheckedEntry(out, excursions, bool(verify_all or critical_present or excursions))


def validate_header(header: Any) -> list[dict]:
    """Header fields are set once when a logbook is opened (equipment, location ...)."""
    if header is None:
        return []
    if not isinstance(header, list) or len(header) > 10:
        raise Invalid("A template has at most 10 header fields.", code="bad_template")
    out, seen, problems = [], set(), []
    for i, h in enumerate(header, start=1):
        key = h.get("key", "") if isinstance(h, dict) else ""
        label = str(h.get("label", "")).strip() if isinstance(h, dict) else ""
        if not _KEY.match(str(key)) or key in seen:
            problems.append(f"Header field {i}: the key is missing, badly formed or used twice.")
        if len(label) < 2:
            problems.append(f"Header field {i}: give it a label.")
        seen.add(key)
        out.append({"key": key, "label": label})
    if problems:
        raise Invalid("The template has problems.", code="bad_template", details={"problems": problems})
    return out


def check_header_values(header: list[dict], values: Any) -> dict[str, str]:
    values = values or {}
    if not isinstance(values, dict):
        raise Invalid("The header values are missing.", code="bad_header")
    unknown = sorted(set(values) - {h["key"] for h in header})
    problems = {k: "Not in the template." for k in unknown}
    out = {}
    for h in header:
        text = str(values.get(h["key"], "") or "").strip()
        if not text:
            problems[h["key"]] = "Required."
        elif len(text) > 120:
            problems[h["key"]] = "Use at most 120 characters."
        else:
            out[h["key"]] = text
    if problems:
        raise Invalid("Fill in the logbook header.", code="bad_header", details={"fields": problems})
    return out
