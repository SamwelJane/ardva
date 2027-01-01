"""What keeps a print from failing on ordinary records: text pasted from Word or typed in another script, and a field so
long that its table row is taller than a page.

PDF/A forbids a character that the embedded font cannot draw, so one such character would stop the whole print. It is
printed as its code, [U+4E2D]: the reader sees that something stands there and what it is. Nothing is left out in silence."""

from __future__ import annotations

import dataclasses
import re
import unicodedata
from typing import Any

from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Table

# Word writes its bullets, arrows and ticks with the private codes of the Symbol and Wingdings fonts.
OFFICE = {0xF0B7: "\u2022", 0xF0A7: "\u25AA", 0xF076: "\u2756", 0xF0D8: "\u27A2", 0xF0E0: "\u2192", 0xF0E8: "\u2794", 0xF0FC: "\u2713", 0xF0FB: "\u2717",
          0xF0A8: "\u25FB", 0xF06F: "\u25A1", 0xF0FE: "\u2611", 0xF0B0: "\u00B0", 0xF0B1: "\u00B1", 0xF0A3: "\u2264", 0xF0B3: "\u2265", 0xF06D: "\u03BC"}


def printable(text: str, glyphs: Any) -> str:
    """The text with only characters of the font. glyphs: the code points it can draw."""
    if all(ord(c) in glyphs for c in text):
        return text
    out = []
    for c in text:
        n = ord(c)
        if n in glyphs:
            out.append(c)
        elif n in OFFICE and ord(OFFICE[n]) in glyphs:
            out.append(OFFICE[n])
        elif unicodedata.category(c) == "Cc":  # tabs, and control characters that have no picture
            out.append(" ")
        else:
            out.append(f"[U+{n:04X}]")
    return "".join(out)


def for_word(x: Any) -> Any:
    """The same record without the control characters that a Word file cannot hold; every text in it is gone through."""
    if isinstance(x, str):
        return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]", " ", x)
    if isinstance(x, dict):
        return {k: for_word(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [for_word(v) for v in x]
    if dataclasses.is_dataclass(x) and not isinstance(x, type):
        return dataclasses.replace(x, **{f.name: for_word(getattr(x, f.name)) for f in dataclasses.fields(x)})
    return x


class SafeFont(TTFont):
    """Measures and draws the same replaced text, so lines still break where they should."""

    def _safe(self, text: str | bytes) -> str:
        return printable(text.decode("utf-8") if isinstance(text, bytes) else text, self.face.charToGlyph)

    def stringWidth(self, text, size, encoding="utf8"):  # noqa: N802 (reportlab API)
        return super().stringWidth(self._safe(text), size, encoding)

    def splitString(self, text, doc, encoding="utf-8"):  # noqa: N802
        return super().splitString(self._safe(text), doc, encoding)


class PageTable(Table):
    """A table whose rows stay whole, except one that is very tall: that row goes on over the next page."""
    TALL = 250  # points; a row below this is moved to the next page as before

    def split(self, availWidth, availHeight):  # noqa: N803
        self._calc(availWidth, availHeight)
        self.splitInRow = 24 if max(self._rowHeights, default=0) > self.TALL else 0
        return super().split(availWidth, availHeight)
