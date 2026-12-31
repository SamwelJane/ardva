"""Turns what a text reader (Tesseract) found on a scanned logbook page into
proposed rows for the logbook's columns.

The reader only proposes. A person transcribes every line and a second person
checks it against the image, so nothing here decides what is recorded. What it
does is save typing and point at the fields it was unsure of.

Input is Tesseract's TSV output (one word per row, with its position and a
confidence from 0 to 100). The page's printed header row, when found, gives the
left edge of each column; words are then placed in the column whose edge is to
their left. Without a header the words are taken in order, one per column.
"""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field
from typing import Any

# Header words that mark the column where the person who wrote the line signed.
WRITER_WORDS = {"sign", "signature", "initials", "initial", "done", "recorded", "by", "operator", "name"}
LOW_CONFIDENCE = 70.0


@dataclass
class Word:
    text: str
    left: int
    top: int
    conf: float


@dataclass
class Line:
    words: list[Word]

    @property
    def text(self) -> str:
        return " ".join(w.text for w in self.words)

    @property
    def top(self) -> int:
        return min(w.top for w in self.words)


@dataclass
class ProposedRow:
    line_no: int
    raw_text: str
    values: dict[str, Any] = field(default_factory=dict)
    confidence: dict[str, float] = field(default_factory=dict)
    raw: dict[str, str] = field(default_factory=dict)


def parse_tsv(tsv: str) -> list[Line]:
    """Words grouped into lines, top to bottom, left to right."""
    groups: dict[tuple[int, int, int, int], list[Word]] = {}
    for i, row in enumerate(tsv.splitlines()):
        parts = row.split("\t")
        if i == 0 or len(parts) < 12 or parts[0] != "5":
            continue
        text = parts[11].strip()
        if not text:
            continue
        try:
            key = (int(parts[1]), int(parts[2]), int(parts[3]), int(parts[4]))
            word = Word(text=text, left=int(parts[6]), top=int(parts[7]), conf=max(0.0, float(parts[10])))
        except ValueError:
            continue
        groups.setdefault(key, []).append(word)
    lines = [Line(sorted(ws, key=lambda w: w.left)) for ws in groups.values()]
    return sorted(lines, key=lambda line: line.top)


def mean_confidence(lines: list[Line]) -> float | None:
    confs = [w.conf for line in lines for w in line.words]
    return round(sum(confs) / len(confs), 2) if confs else None


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def _header_anchors(line: Line, columns: list[dict]) -> dict[str, int]:
    """Left edge of each column whose label starts in this line. The writer's
    column, if printed, is returned under the key '_written_by'."""
    anchors: dict[str, int] = {}
    words = [(_norm(w.text), w.left) for w in line.words]
    for col in columns:
        first = _norm(col["label"].split()[0]) if col["label"].split() else ""
        if not first:
            continue
        for text, left in words:
            if text and (text == first or (len(first) > 3 and text.startswith(first[:4]))):
                if left not in anchors.values():
                    anchors[col["key"]] = left
                    break
    for text, left in words:
        if text in WRITER_WORDS and left not in anchors.values() and (not anchors or left > max(anchors.values())):
            anchors["_written_by"] = left
            break
    return anchors


def _is_header(line: Line, columns: list[dict]) -> bool:
    found = len([k for k in _header_anchors(line, columns) if k != "_written_by"])
    return found >= max(2, (len(columns) + 1) // 2)


def parse_value(col: dict, raw: str, day_first: bool = True) -> Any:
    """The value of one column from what was read, or None when it cannot be
    understood (the person then types it from the image)."""
    s = raw.strip()
    kind = col["type"]
    if not s:
        return None
    if kind == "number":
        m = re.search(r"-?\d+(?:[.,]\d+)?", s.replace(" ", ""))
        if not m:
            return None
        value = float(m.group().replace(",", "."))
        return int(value) if value.is_integer() and "." not in m.group() and "," not in m.group() else value
    if kind == "date":
        m = re.search(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", s)
        if m:
            y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        else:
            m = re.search(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{2,4})", s)
            if not m:
                return None
            a, b, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
            d, mo = (a, b) if day_first else (b, a)
            y = y + 2000 if y < 100 else y
        try:
            return dt.date(y, mo, d).isoformat()
        except ValueError:
            return None
    if kind == "time":
        m = re.search(r"(\d{1,2})[:.h](\d{2})", s)
        if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
            return None
        return f"{int(m.group(1)):02d}:{m.group(2)}"
    if kind == "boolean":
        t = _norm(s)
        if t in ("yes", "y", "ok", "done", "pass", "true") or "✓" in s or "✔" in s:
            return True
        if t in ("no", "n", "false", "fail", "x"):
            return False
        return None
    if kind == "select":
        options = col.get("options", [])
        for o in options:
            if _norm(o) == _norm(s):
                return o
        starts = [o for o in options if _norm(o).startswith(_norm(s)[:3])] if len(_norm(s)) >= 3 else []
        return starts[0] if len(starts) == 1 else None
    if kind == "calc":
        return None
    return s[: int(col.get("max_length", 500))]


def propose_rows(lines: list[Line], columns: list[dict], day_first: bool = True) -> list[ProposedRow]:
    """Proposed values for every line under the header (or every line, when no
    header is found). Calculated columns are left out: the system works them out."""
    typed = [c for c in columns if c["type"] != "calc"]
    header_at = next((i for i, line in enumerate(lines) if _is_header(line, typed)), None)
    anchors = _header_anchors(lines[header_at], typed) if header_at is not None else {}
    body = lines[header_at + 1:] if header_at is not None else lines
    order = sorted(anchors.items(), key=lambda kv: kv[1])
    rows: list[ProposedRow] = []
    for line in body:
        if not re.search(r"[0-9A-Za-z]", line.text):
            continue
        cells: dict[str, list[Word]] = {}
        if order:
            for w in line.words:
                key = order[0][0]
                for k, left in order:
                    if w.left + 8 >= left:
                        key = k
                cells.setdefault(key, []).append(w)
        else:
            for col, w in zip(typed, line.words):
                cells[col["key"]] = [w]
        row = ProposedRow(line_no=len(rows) + 1, raw_text=line.text)
        for key, words in cells.items():
            raw = " ".join(w.text for w in words)
            conf = min(w.conf for w in words)
            if key == "_written_by":
                row.values[key], row.raw[key], row.confidence[key] = raw[:120], raw, conf
                continue
            col = next(c for c in typed if c["key"] == key)
            value = parse_value(col, raw, day_first)
            row.raw[key] = raw
            row.values[key] = value
            row.confidence[key] = conf if value is not None else 0.0
        if any(v is not None for v in row.values.values()):
            rows.append(row)
    for i, row in enumerate(rows, start=1):
        row.line_no = i
    return rows


def unsure(row: ProposedRow) -> list[str]:
    """Columns the person should look at most carefully."""
    return [k for k, c in row.confidence.items() if c < LOW_CONFIDENCE]
