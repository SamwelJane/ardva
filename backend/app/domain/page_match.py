"""Is a scanned page a page of the approved logbook format?

The answer is one of:
  match       the printed table and the printed identification agree with the format
  probable    most of it agrees; a person has to look
  mismatch    it is another form, another revision or another book
  unreadable  no table and hardly any text was found

It compares two things: where the column lines of the table stand (found in the
picture itself), and what is printed on the page (format number, revision, book
number, title, column heads, as the text reader read them). It never decides
what was written on the page, and anything but a match is set aside for a
person. The checker is replaceable: anything with `engine` and `compare` will do."""

from __future__ import annotations

import io
import re
from dataclasses import dataclass, field
from typing import Any, Protocol

from PIL import Image, ImageOps

from .page_reading import Line, mean_confidence

MATCH, PROBABLE = 80.0, 50.0
TOLERANCE = 0.012  # of the table's width


@dataclass(frozen=True)
class Expected:
    sheets: list[dict[str, Any]]   # from output.logbook_page.geometry
    title: str
    format_no: str
    revision: str
    logbook_no: str


@dataclass
class PageMatch:
    verdict: str
    score: float
    detail: dict[str, Any] = field(default_factory=dict)


class PageMatcher(Protocol):
    @property
    def engine(self) -> str: ...

    def compare(self, image: bytes, lines: list[Line], expected: Expected) -> PageMatch: ...


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


_ALIKE = str.maketrans({"o": "0", "l": "1", "i": "1", "s": "5", "b": "8", "z": "2"})


def _has_number(number: str, text: str) -> bool:
    """A printed number is on the page, allowing for the characters a reader mixes up (O and 0, l and 1)."""
    return bool(number) and _norm(number).translate(_ALIKE) in text.translate(_ALIKE)


def _peaks(values: list[int], level: int) -> list[int]:
    """The middle of each run of values at or above a level."""
    out, start = [], None
    for i, v in enumerate([*values, 0]):
        if v >= level and start is None:
            start = i
        elif v < level and start is not None:
            out.append((start + i - 1) // 2)
            start = None
    return out


def _dark(img: Image.Image) -> Image.Image:
    grey = ImageOps.autocontrast(img.convert("L"), cutoff=1)
    return grey.point(lambda p: 255 if p < 150 else 0)


def _straighten(img: Image.Image) -> tuple[Image.Image, float]:
    small = img.resize((700, max(1, img.height * 700 // img.width)), Image.Resampling.BOX)
    dark = _dark(small)

    def sharp(angle: float) -> float:
        rows = dark.rotate(angle, resample=Image.Resampling.BILINEAR).resize((1, dark.height), Image.Resampling.BOX).tobytes()
        return sum(v * v for v in rows)

    best = max((a / 4 for a in range(-16, 17)), key=lambda a: (sharp(a), -abs(a)))
    return (img if best == 0 else img.rotate(best, resample=Image.Resampling.BICUBIC, fillcolor=255)), best


def find_table(data: bytes) -> tuple[list[float], float] | None:
    """The column lines of the largest ruled table on the page, as parts of its width, and the angle the scan was
    turned back by. None when there is no ruled table."""
    img: Image.Image = Image.open(io.BytesIO(data))
    img = ImageOps.exif_transpose(img).convert("L")
    if img.width < 300 or img.height < 300:
        return None
    if img.width > 1800:
        img = img.resize((1800, img.height * 1800 // img.width), Image.Resampling.BOX)
    img, angle = _straighten(img)
    dark = _dark(img)
    rows = list(dark.resize((1, dark.height), Image.Resampling.BOX).tobytes())
    across = _peaks(rows, 110)  # a rule that covers near half of the page's width
    if len(across) < 4:
        return None
    # The table is the longest series of rules at an even distance (the lines of the page), from the last heading rule on.
    best: tuple[int, int] = (0, 0)
    for i in range(len(across) - 1):
        gap, j = across[i + 1] - across[i], i + 1
        while j + 1 < len(across) and gap > 8 and abs((across[j + 1] - across[j]) - gap) <= max(3, gap * 0.12):
            j += 1
        if j - i > best[1] - best[0]:
            best = (i, j)
    top, bottom = across[best[0]], across[best[1]]
    if bottom - top < 40:
        return None
    band = dark.crop((0, top + 2, dark.width, bottom - 2))
    cols = _peaks(list(band.resize((band.width, 1), Image.Resampling.BOX).tobytes()), 150)
    if len(cols) < 3:
        return None
    left, width = cols[0], cols[-1] - cols[0]
    if width < dark.width * 0.4:
        return None
    return [round((c - left) / width, 4) for c in cols], angle


def lines_agree(found: list[float], wanted: list[float]) -> float:
    """How well two sets of column lines agree, 0 to 1. A line too many counts like a line too few."""
    left = list(found)
    hit = 0
    for w in wanted:
        near = min(left, key=lambda f: abs(f - w), default=None)
        if near is not None and abs(near - w) <= TOLERANCE:
            hit += 1
            left.remove(near)
    return hit / max(len(wanted), len(found), 1)


class LayoutMatcher:
    """The built-in checker: Pillow for the picture, the text reader's words for the identification."""

    engine = "Ardva Solutions page check 1"

    def compare(self, image: bytes, lines: list[Line], expected: Expected) -> PageMatch:
        text = _norm(" ".join(line.text for line in lines))
        words = {_norm(w.text) for line in lines for w in line.words}
        try:
            table = find_table(image)
        except Exception as exc:  # a picture that cannot be opened is not a page
            return PageMatch("unreadable", 0, {"why": f"The picture could not be opened: {exc}"[:200]})
        if table is None and len(words) < 6:
            return PageMatch("unreadable", 0, {"why": "No table and hardly any text was found on the picture."})

        ruled, sheet = 0.0, 0
        for i, s in enumerate(expected.sheets):
            agree = lines_agree(table[0], s["lines"]) if table else 0.0
            if agree > ruled or i == 0:
                ruled, sheet = agree, i
        labels = expected.sheets[sheet]["labels"]
        parts = [w for label in labels for w in {_norm(x) for x in re.split(r"[^A-Za-z0-9]+", label)} if len(w) > 2]
        heads = sum(1 for w in parts if w in text) / len(parts) if parts else 1.0
        title_words = [w for w in (_norm(x) for x in expected.title.split()) if len(w) > 2]
        title = sum(1 for w in title_words if w in words or w in text) / len(title_words) if title_words else 1.0
        fmt = _norm(expected.format_no)
        has_format = _has_number(expected.format_no, text)
        book = _norm(expected.logbook_no)
        has_book = _has_number(expected.logbook_no, text)
        revision = re.search(r"revision(\d{1,3})", text)
        other_revision = bool(revision and expected.revision and int(revision.group(1)) != int(expected.revision))

        score = 45 * ruled + 20 * heads + 10 * title + 15 * (1.0 if has_format else 0.0) + 10 * (1.0 if has_book else 0.0)
        if not fmt:  # a format without a number: its share goes to the heads
            score += 15 * heads
        notes = []
        if other_revision and revision:
            notes.append(f"The page says revision {int(revision.group(1))}; the approved format is revision {expected.revision}.")
        if fmt and not has_format:
            notes.append("The format number was not found on the page.")
        if book and not has_book:
            notes.append("The logbook number was not found on the page.")
        if table is None:
            notes.append("No ruled table was found.")
        elif ruled < 0.9:
            notes.append(f"{round(ruled * 100)}% of the column lines stand where the format has them.")
        if heads < 0.6:
            notes.append(f"{round(heads * 100)}% of the column heads were read.")
        verdict = "match" if score >= MATCH and ruled >= 0.85 and (has_format or has_book) else "probable" if score >= PROBABLE else "mismatch"
        if other_revision:
            verdict = "mismatch"
        return PageMatch(verdict, round(score, 1), {
            "column_lines": round(ruled * 100), "column_heads": round(heads * 100), "title": round(title * 100), "format_no": has_format, "logbook_no": has_book,
            "sheet": sheet + 1, "turned": table[1] if table else None, "reading_confidence": mean_confidence(lines), "why": " ".join(notes)})
