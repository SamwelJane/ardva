"""Logbook pages as PDF: blank numbered pages for a paper book, the print of an
electronic book, and the preview while a format is designed. All three come
from the same drawing code, so what is approved is what is printed.

The page carries, at the top: logo, company, site address and department on the
left; the controlled format number and its revision on the right; the title;
then the header fields. The column table repeats its heads on every page."""

from __future__ import annotations

import io
from dataclasses import dataclass, field, replace
from typing import Any, Sequence
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas as pdfcanvas
from reportlab.platypus import Paragraph

from app.domain.logbook_layout import HEADER_FIELDS, ROW_NO_MM, SIGN_MM, SIZES, Layout, column_widths, sheets

from .pdfa import to_pdfa
from .render import FONT, FONT_BOLD, _register_fonts

INK, GREY, SHADE = colors.HexColor("#1B2430"), colors.HexColor("#6B7280"), colors.HexColor("#EEF1F5")
SIGN_LABEL = {"entered_by": "Done by (sign, date)", "verified_by": "Checked by (sign, date)"}


@dataclass
class Row:
    cells: dict[str, str]
    number: str = ""
    entered: str = ""
    verified: str = ""
    note: str = ""
    struck: bool = False
    identity: int = 0  # which of the book's identities was in force when the line was written


@dataclass
class Book:
    title: str
    layout: Layout
    columns: list[dict]
    header: list[dict]
    identities: Sequence[dict]
    values: dict[str, str] = field(default_factory=dict)
    format_no: str = ""
    revision: str = ""
    effective: str = ""
    instructions: str = ""
    logo: bytes | None = None
    mark: str = ""          # one line at the foot: controlled print, preview, draft
    watermark: str = ""
    printed: str = ""


def column_head(c: dict) -> str:
    limits = ""
    if c.get("min") is not None and c.get("max") is not None:
        limits = f"{c['min']:g}–{c['max']:g}"
    elif c.get("min") is not None:
        limits = f"≥ {c['min']:g}"
    elif c.get("max") is not None:
        limits = f"≤ {c['max']:g}"
    tail = " ".join(x for x in (limits, c.get("unit", "")) if x)
    return f"{c['label']} ({tail})" if tail else c["label"]


def company_lines(identity: dict) -> list[str]:
    co, site, dep = identity.get("company") or {}, identity.get("site") or {}, identity.get("department") or {}
    name = (co.get("trading_name") if co.get("print_name") == "trading" else "") or co.get("legal_name") or ""
    address = site.get("address") or co.get("registered_address") or ""
    return [name, " ".join(address.split()), " · ".join(x for x in (site.get("name"), dep.get("name")) if x)]


class _Draw:
    def __init__(self, book: Book) -> None:
        _register_fonts()
        self.b, self.lay = book, book.layout
        w, h = SIZES[self.lay.size]
        self.w, self.h = (h, w) if self.lay.orientation == "landscape" else (w, h)
        self.buffer = io.BytesIO()
        self.c = pdfcanvas.Canvas(self.buffer, pagesize=(self.w * mm, self.h * mm), initialFontName=FONT)
        self.c.setTitle(f"{book.format_no} {book.title}".strip())
        self.c.setAuthor(company_lines(book.identities[0])[0])
        self.c.setCreator("Ardva Solutions")
        self.parts = sheets(self.lay, book.columns)
        fs = self.lay.font_size
        self.cell = ParagraphStyle("cell", fontName=FONT, fontSize=fs, leading=fs * 1.2, textColor=INK)
        self.head = ParagraphStyle("head", parent=self.cell, fontName=FONT_BOLD, fontSize=max(6.5, fs - 0.5), leading=max(6.5, fs - 0.5) * 1.18)
        self.small = ParagraphStyle("small", parent=self.cell, fontSize=max(6, fs - 1.5), leading=max(6, fs - 1.5) * 1.2)

    # y is measured in mm from the top of the page
    def _text(self, x: float, y: float, text: str, size: float = 8, bold: bool = False, right: bool = False, colour=INK, room: float | None = None) -> None:
        font = FONT_BOLD if bold else FONT
        if room is not None:
            while len(text) > 3 and self.c.stringWidth(text, font, size) > room * mm:
                size -= 0.25
                if size < 5.5:
                    text = text[:-2].rstrip("…") + "…"
        self.c.setFont(font, size)
        self.c.setFillColor(colour)
        (self.c.drawRightString if right else self.c.drawString)(x * mm, (self.h - y) * mm, text)

    def _box(self, x: float, y: float, w: float, h: float, fill=None) -> None:
        self.c.setStrokeColor(INK)
        self.c.setLineWidth(0.6)
        if fill is not None:
            self.c.setFillColor(fill)
        self.c.rect(x * mm, (self.h - y - h) * mm, w * mm, h * mm, stroke=1, fill=1 if fill is not None else 0)

    def _para(self, text: str, style: ParagraphStyle, x: float, y: float, w: float, h: float) -> None:
        p = Paragraph(text, style)
        p.wrapOn(self.c, (w - 1.6) * mm, 1000 * mm)
        p.drawOn(self.c, (x + 0.8) * mm, (self.h - y - 0.6) * mm - p.height)

    def height(self, text: str, style: ParagraphStyle, w: float) -> float:
        p = Paragraph(text, style)
        return p.wrapOn(self.c, (w - 1.6) * mm, 1000 * mm)[1] / mm + 1.4

    def heads(self, part: list[dict], last: bool) -> tuple[list[tuple[str, str]], list[float]]:
        cols = [("_no", "No."), *((c["key"], column_head(c)) for c in part)]
        widths = [ROW_NO_MM, *column_widths(self.lay, part, last_sheet=last)]
        if last:
            for k in SIGN_MM:
                if getattr(self.lay, k):
                    cols.append((k, SIGN_LABEL[k]))
                    widths.append(SIGN_MM[k])
        return cols, widths

    def top(self, identity: dict, page: str, sheet: str) -> float:
        """Draws the page head; returns where the table starts."""
        m, y, x = self.lay.margin, self.lay.margin, self.lay.margin
        wide = self.w - 2 * m
        self._box(m, y, wide, 20)
        if self.lay.show_logo and self.b.logo:
            try:
                img = ImageReader(io.BytesIO(self.b.logo))
                iw, ih = img.getSize()
                s = min(26 / iw, 16 / ih)
                self.c.drawImage(img, (m + 2) * mm, (self.h - y - 10 - ih * s / 2) * mm, iw * s * mm, ih * s * mm, mask="auto")
                x = m + 4 + iw * s
            except Exception:  # an unreadable picture does not stop a page; the name is still there
                x = m
        right = m + wide - 58
        lines = company_lines(identity)
        self._text(x + 2, y + 6, lines[0], 11, True, room=right - x - 4)
        self._text(x + 2, y + 11, lines[1], 7.5, colour=GREY, room=right - x - 4)
        self._text(x + 2, y + 16, lines[2], 8, room=right - x - 4)
        self.c.line(right * mm, (self.h - y) * mm, right * mm, (self.h - y - 20) * mm)
        self._text(right + 2, y + 5, "Format no.", 6.5, colour=GREY)
        self._text(right + 2, y + 10, self.b.format_no or "—", 9.5, True, room=54)
        self._text(right + 2, y + 15.5, f"Revision {self.b.revision}" + (f"   Effective {self.b.effective}" if self.b.effective else ""), 7.5, room=54)
        y += 20
        self._box(m, y, wide, 9, SHADE)
        self._text(m + 2, y + 6.2, self.b.title, 11.5, True, room=wide - 4)
        y += 9
        labels = {**HEADER_FIELDS, **{h["key"]: h["label"] for h in self.b.header}}
        values = {**self.b.values, "page_no": page}
        per, cw = self.lay.per_row, wide / self.lay.per_row
        fields = self.lay.header_fields
        for i, k in enumerate(fields):
            r, col = divmod(i, per)
            fx = m + col * cw
            last_in_row = i == len(fields) - 1
            fw = cw * (per - col) if last_in_row else cw
            self._box(fx, y + r * 5.4, fw, 5.4)
            self._text(fx + 1, y + r * 5.4 + 3.8, labels[k] + ":", 7, colour=GREY)
            off = self.c.stringWidth(labels[k] + ": ", FONT, 7) / mm + 2
            self._text(fx + off, y + r * 5.4 + 3.9, values.get(k, ""), 8, True, room=fw - off - 1)
        y += 5.4 * ((len(fields) + per - 1) // per)
        if sheet:
            self._text(m + wide, y + 3.2, sheet, 7, right=True, colour=GREY)
        return y + 4

    def foot(self) -> None:
        m = self.lay.margin
        y = self.h - m
        if self.lay.signature_areas:
            n = len(self.lay.signature_areas)
            cw = (self.w - 2 * m) / n
            for i, a in enumerate(self.lay.signature_areas):
                self._box(m + i * cw, y - 21, cw, 13)
                self._text(m + i * cw + 1, y - 17.6, a.label, 7, colour=GREY)
                self._text(m + i * cw + 1, y - 9.4, "Name, signature and date", 6, colour=GREY)
        self._text(m, y - 3.6, self.b.mark, 7.5, True, room=(self.w - 2 * m) * 0.62)
        self._text(self.w - m, y - 3.6, self.lay.footer_text, 7, right=True, colour=GREY, room=(self.w - 2 * m) * 0.36)
        self._text(m, y - 0.2, self.b.printed, 6.5, colour=GREY, room=self.w - 2 * m)
        if self.b.watermark:
            self.c.saveState()
            self.c.setFillColor(colors.Color(0.7, 0.1, 0.1, alpha=0.10))
            self.c.translate(self.w / 2 * mm, self.h / 2 * mm)
            self.c.rotate(32)
            self.c.setFont(FONT_BOLD, 54)
            self.c.drawCentredString(0, 0, self.b.watermark)
            self.c.restoreState()

    def table_head(self, y: float, cols: list[tuple[str, str]], widths: list[float]) -> float:
        h = max(7.0, *(self.height(escape(t), self.head, w) for (_, t), w in zip(cols, widths)))
        x = self.lay.margin
        for (_, t), w in zip(cols, widths):
            self._box(x, y, w, h, SHADE)
            self._para(escape(t), self.head, x, y, w, h)
            x += w
        return y + h

    def bottom(self) -> float:
        return self.h - self.lay.margin - (22 if self.lay.signature_areas else 8)

    def instructions(self) -> None:
        if not (self.lay.print_instructions and self.b.instructions.strip()):
            return
        y = self.top(self.b.identities[0], "", "Instructions")
        for para in self.b.instructions.splitlines():
            if not para.strip():
                y += 2
                continue
            w = self.w - 2 * self.lay.margin
            h = self.height(escape(para), self.cell, w)
            if y + h > self.bottom():
                self.foot()
                self.c.showPage()
                y = self.top(self.b.identities[0], "", "Instructions (continued)")
            self._para(escape(para), self.cell, self.lay.margin, y, w, h)
            y += h + 0.5
        self.foot()
        self.c.showPage()

    def blank(self, first: int, last: int) -> None:
        for page in range(first, last + 1):
            for i, part in enumerate(self.parts):
                end = i == len(self.parts) - 1
                y = self.top(self.b.identities[-1], str(page), f"Sheet {i + 1} of {len(self.parts)}" if len(self.parts) > 1 else "")
                cols, widths = self.heads(part, end)
                y = self.table_head(y, cols, widths)
                for n in range(self.lay.rows):
                    if y + self.lay.row_height > self.bottom():
                        break
                    x = self.lay.margin
                    for (k, _), w in zip(cols, widths):
                        self._box(x, y, w, self.lay.row_height)
                        if k == "_no":
                            self._text(x + 1.5, y + self.lay.row_height / 2 + 1, str(n + 1), 7, colour=GREY)
                        x += w
                    y += self.lay.row_height
                self.foot()
                self.c.showPage()

    def _start(self, text: str, style: ParagraphStyle, w: float, room: float) -> int:
        """How much of the text fits in a cell of this height; it ends after a word where it can."""
        low, high = 1, len(text)
        while low < high:
            mid = (low + high + 1) // 2
            low, high = (mid, high) if self.height(escape(text[:mid]), style, w) <= room else (low, mid - 1)
        space = text.rfind(" ", 0, low + 1)
        return space if low < len(text) and space > 0 else low

    def _whole(self, r: Row, heads: list[tuple[list[tuple[str, str]], list[float]]], full: float) -> list[Row]:
        """The line as it is, or, when it is taller than a page, in pieces: the next page goes on with the same number."""
        head = max(max(7.0, *(self.height(escape(t), self.head, w) for (_, t), w in zip(cols, widths))) for cols, widths in heads)
        fields = (len(self.lay.header_fields) + self.lay.per_row - 1) // self.lay.per_row
        room = self.bottom() - (self.lay.margin + 29 + 5.4 * fields + 4) - head - (self.height(escape(r.note), self.small, full) if r.note else 0)
        size = {c: w for cols, widths in heads for (c, _), w in zip(cols, widths) if c in r.cells}
        if room < 10 or all(self.height(escape(r.cells[c]), self.cell, w) <= room for c, w in size.items()):
            return [r]
        out: list[Row] = []
        left = {c: r.cells[c] for c in size}
        while any(left.values()):
            cut = {c: self._start(t, self.cell, size[c], room) if t else 0 for c, t in left.items()}
            first = not out
            out.append(replace(r, cells={c: t[:cut[c]] for c, t in left.items()}, note="", number=r.number if first else f"{r.number} …",
                               entered=r.entered if first else "", verified=r.verified if first else ""))
            left = {c: t[cut[c]:].lstrip() for c, t in left.items()}
        out[-1].note = r.note
        return out

    def filled(self, rows: Sequence[Row]) -> int:
        """The lines of an electronic book. A page ends when it is full, or when the identity of the company changed."""
        def text(r: Row, k: str) -> str:
            raw = {"_no": r.number, "entered_by": r.entered, "verified_by": r.verified}.get(k, r.cells.get(k, ""))
            t = escape(raw)
            return f"<strike>{t}</strike>" if r.struck and t and k != "_no" else t

        def note(r: Row) -> str:
            return escape(r.note)

        heads = [self.heads(p, i == len(self.parts) - 1) for i, p in enumerate(self.parts)]
        full = sum(heads[0][1])
        rows = [piece for r in rows for piece in self._whole(r, heads, full)]
        page, at = 0, 0
        while at < len(rows) or page == 0:
            page += 1
            ident = rows[at].identity if at < len(rows) else 0
            start = at
            for i, (cols, widths) in enumerate(heads):
                y = self.top(self.b.identities[ident], str(page), f"Sheet {i + 1} of {len(heads)}" if len(heads) > 1 else "")
                y = self.table_head(y, cols, widths)
                k = start
                while k < len(rows) and rows[k].identity == ident and (i == 0 or k < at):
                    r = rows[k]
                    line = max(self.lay.row_height, *(self.height(text(r, c), self.small if c in SIGN_MM else self.cell, w)
                                                      for cs, ws in heads for (c, _), w in zip(cs, ws)))
                    extra = self.height(note(r), self.small, full) if r.note else 0
                    if y + line + extra > self.bottom() and k > start:
                        break
                    x = self.lay.margin
                    for (c, _), w in zip(cols, widths):
                        self._box(x, y, w, line)
                        self._para(text(r, c), self.small if c in SIGN_MM else self.cell, x, y, w, line)
                        x += w
                    y += line
                    if r.note:
                        self._box(self.lay.margin, y, sum(widths), extra)
                        if i == 0:
                            self._para(note(r), self.small, self.lay.margin, y, sum(widths), extra)
                        y += extra
                    k += 1
                if i == 0:
                    at = k
                if not rows:
                    self._text(self.lay.margin + 2, y + 6, "No entries.", 8, colour=GREY)
                self.foot()
                self.c.showPage()
        return page

    def done(self) -> bytes:
        self.c.save()
        return to_pdfa(self.buffer.getvalue())


def blank_pages(book: Book, first: int, last: int, *, with_instructions: bool = True) -> bytes:
    d = _Draw(book)
    if with_instructions:
        d.instructions()
    d.blank(first, last)
    return d.done()


def filled_pages(book: Book, rows: Sequence[Row]) -> bytes:
    d = _Draw(book)
    d.instructions()
    d.filled(rows)
    return d.done()


def geometry(layout: Layout, columns: list[dict]) -> list[dict[str, Any]]:
    """Where the column lines stand, as parts of the table's width, and the words printed in the heads: what a scan is
    compared with."""
    out = []
    parts = sheets(layout, columns)
    for i, part in enumerate(parts):
        widths = [ROW_NO_MM, *column_widths(layout, part, last_sheet=i == len(parts) - 1)]
        if i == len(parts) - 1:
            widths += [SIGN_MM[k] for k in SIGN_MM if getattr(layout, k)]
        total, at, lines = sum(widths), 0.0, [0.0]
        for w in widths:
            at += w
            lines.append(round(at / total, 4))
        out.append({"lines": lines, "labels": [column_head(c) for c in part], "row": layout.row_height / total, "rows": layout.rows})
    return out
