"""A controlled document drawn from its template: the PDF and the Word file come
from the same page model, so both show the same header, sections, numbers and
signatures.

Known limits of the two outputs, by design: Word breaks lines and pages with its
own fonts, so page numbers can differ from the PDF; the diagonal draft mark is a
header line in Word; annexures that are uploaded files are listed, and printed
from their own file."""

from __future__ import annotations

import datetime as dt
import io
import os
import re
from dataclasses import dataclass, field
from typing import Any, Sequence
from xml.sax.saxutils import escape
from zoneinfo import ZoneInfo

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.pdfmetrics import registerFontFamily
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas as pdfcanvas
from reportlab.platypus import CondPageBreak, Image, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.domain.company_config import HEADER_FIELDS, Mark, Template
from app.domain.document_content import Line, Part
from app.domain.signatures import MEANING_TEXT

from .pdfa import to_pdfa
from .render import FONT_DIR, _register_fonts

INK, GREY, SHADE, RULE = colors.HexColor("#111827"), colors.HexColor("#4B5563"), colors.HexColor("#EEF1F5"), colors.HexColor("#6B7280")
SIZE = {"A3": (297, 420), "A4": (210, 297), "A5": (148, 210), "Letter": (215.9, 279.4)}
BULLET = {"disc": "\u2022", "dash": "\u2013", "square": "\u25AA"}


@dataclass
class Sign:
    label: str
    name: str = ""
    when: str = ""
    role: str = ""


@dataclass
class Annex:
    label: str
    title: str
    lines: list[Line] = field(default_factory=list)
    note: str = ""


@dataclass
class Doc:
    template: Template
    values: dict[str, str]              # by header field
    parts: Sequence[Part]
    signs: Sequence[Sign] = ()
    annexes: Sequence[Annex] = ()
    electronic: Sequence[Sequence[str]] = ()  # meaning, name, date, comment
    logo: bytes | None = None
    mark: Mark | None = None
    mark_text: str = ""                 # what follows the words of the mark: copy number, holder, date
    watermark: str = ""
    printed: str = ""
    show_guidance: bool = False


def stamp(at: dt.datetime, zone: str) -> str:
    local = at.astimezone(ZoneInfo(zone))
    return f"{local:%d %b %Y %H:%M} {local.tzname()}"


def sign_rows(electronic: Sequence[dict], zone: str) -> list[list[str]]:
    return [[MEANING_TEXT.get(s["meaning"], s["meaning"]), f"{s['signer_name']} ({s['signer_username']})", stamp(s["signed_at"], zone), s.get("reason") or ""] for s in electronic]


def _fonts(family: str) -> tuple[str, str]:
    _register_fonts()
    if family == "sans":
        return "Body", "Body-Bold"
    if "Serif" not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont("Serif", os.path.join(FONT_DIR, "DejaVuSerif.ttf")))
        pdfmetrics.registerFont(TTFont("Serif-Bold", os.path.join(FONT_DIR, "DejaVuSerif-Bold.ttf")))
        registerFontFamily("Serif", normal="Serif", bold="Serif-Bold", italic="Serif", boldItalic="Serif-Bold")
    return "Serif", "Serif-Bold"


def rich(text: str) -> str:
    return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", escape(text or ""))


def header_cells(t: Template, values: dict[str, str]) -> list[tuple[str, str, str]]:
    return [(f, t.header.labels.get(f) or (t.edition_label if f == "edition" else HEADER_FIELDS[f]), values.get(f, "")) for f in t.header.fields]


class _Styles:
    def __init__(self, t: Template) -> None:
        self.font, self.bold = _fonts(t.font.family)
        s, ls = t.font.size, t.font.line_spacing
        self.body = ParagraphStyle("body", fontName=self.font, fontSize=s, leading=s * ls, textColor=INK, spaceAfter=s * 0.35)
        self.head = ParagraphStyle("head", parent=self.body, fontName=self.bold, fontSize=t.font.heading_size, leading=t.font.heading_size * 1.25, spaceBefore=s * 0.9, spaceAfter=s * 0.4)
        self.sub = ParagraphStyle("sub", parent=self.body, fontName=self.bold, spaceBefore=s * 0.4)
        self.small = ParagraphStyle("small", parent=self.body, fontSize=max(7, s - 2), leading=max(7, s - 2) * 1.25, spaceAfter=0)
        self.label = ParagraphStyle("label", parent=self.small, textColor=GREY)
        self.value = ParagraphStyle("value", parent=self.small, fontName=self.bold)
        self.centre = ParagraphStyle("centre", parent=self.body, alignment=TA_CENTER)
        self.company = ParagraphStyle("company", parent=self.body, fontName=self.bold, fontSize=s + 1.5, leading=(s + 1.5) * 1.2, spaceAfter=0)


def _header(doc: Doc, st: _Styles, width: float, page: str) -> Table:
    """The box at the top of every page: logo and company, the title, then the other fields."""
    t = doc.template
    cells = {f: (label, value) for f, label, value in header_cells(t, doc.values)}
    cells["page"] = (cells["page"][0], page)
    rows: list[list[Any]] = []
    spans: list[tuple] = []
    per = t.header.per_row
    top = []
    if "company" in cells:
        top.append(Paragraph(escape(cells["company"][1]), st.company))
    for f in ("site", "address"):
        if f in cells and cells[f][1]:
            top.append(Paragraph(escape(cells[f][1]), st.small))
    logo: Any = ""
    if doc.logo and t.header.logo != "none":
        reader = ImageReader(io.BytesIO(doc.logo))
        w, h = reader.getSize()
        k = min(28 * mm / w, 14 * mm / h)
        logo = Image(io.BytesIO(doc.logo), w * k, h * k)
    has_logo = bool(logo)
    cols = [width / per] * per
    if top or has_logo:
        inner = Table([[logo, top] if t.header.logo != "right" else [top, logo]] if has_logo else [[top]],
                      colWidths=([32 * mm, width - 32 * mm - 6] if t.header.logo != "right" else [width - 32 * mm - 6, 32 * mm]) if has_logo else [width - 6])
        inner.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 2), ("RIGHTPADDING", (0, 0), (-1, -1), 2),
                                   ("TOPPADDING", (0, 0), (-1, -1), 1), ("BOTTOMPADDING", (0, 0), (-1, -1), 1), ("FONTNAME", (0, 0), (-1, -1), st.font)]))
        spans.append(("SPAN", (0, len(rows)), (-1, len(rows))))
        rows.append([inner] + [""] * (per - 1))

    def cell(f: str) -> list:
        return [Paragraph(f"<font color='#4B5563'>{escape(cells[f][0])}:</font> <b>{escape(cells[f][1])}</b>", st.small)]

    plain = [f for f in t.header.fields if f not in ("company", "site", "address", "title")]
    title_at = [f for f in t.header.fields if f != "company"].index("title")
    title_row = [[Paragraph(f"<font color='#4B5563'>{escape(cells['title'][0])}:</font> <b>{escape(cells['title'][1])}</b>", st.body)]] + [""] * (per - 1)
    if title_at == 0:
        spans.append(("SPAN", (0, len(rows)), (-1, len(rows))))
        rows.append(title_row)
    for i in range(0, len(plain), per):
        group = [cell(f) for f in plain[i:i + per]]
        if len(group) < per:
            spans.append(("SPAN", (len(group) - 1, len(rows)), (-1, len(rows))))
        rows.append(group + [""] * (per - len(group)))
    if title_at != 0:
        spans.append(("SPAN", (0, len(rows)), (-1, len(rows))))
        rows.append(title_row)
    out = Table(rows, colWidths=cols)
    out.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.6, RULE), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("FONTNAME", (0, 0), (-1, -1), st.font),
                             ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4), ("TOPPADDING", (0, 0), (-1, -1), 2.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5), *spans]))
    return out


class _Canvas(pdfcanvas.Canvas):
    """Draws the header, footer and marks when the number of pages is known."""

    def __init__(self, *a: Any, model: Doc, styles: _Styles, box: tuple[float, float, float, float], page: tuple[float, float], head_h: float, **k: Any) -> None:
        super().__init__(*a, **k)
        self._pages: list[dict] = []
        self._m, self._s, self._box, self._size, self._head_h = model, styles, box, page, head_h

    def showPage(self) -> None:  # noqa: N802
        self._pages.append(dict(self.__dict__))
        self._startPage()

    def save(self) -> None:
        total = len(self._pages)
        for state in self._pages:
            self.__dict__.update(state)
            self._frame(total)
            super().showPage()
        super().save()

    def _frame(self, total: int) -> None:
        m, st, (left, top, right, bottom), (w, h) = self._m, self._s, self._box, self._size
        self.saveState()
        page = f"{self._pageNumber} of {total}"
        head = _header(m, st, w - left - right, page)
        _, hh = head.wrapOn(self, w - left - right, h)
        head.drawOn(self, left, h - top - hh)
        y = bottom
        self.setStrokeColor(RULE)
        self.setLineWidth(0.6)
        self.line(left, y + 11 * mm, w - right, y + 11 * mm)
        f = m.template.footer
        at = y + 7.4 * mm
        left_bits = [x for x in ((f.text if "text" in f.fields else ""), (f"{m.values.get('number', '')} {m.template.edition_label} {m.values.get('edition', '')}" if "number" in f.fields else "")) if x]
        self.setFillColor(INK)
        self.setFont(st.font, 7.5)
        if left_bits:
            self.drawString(left, at, "  \u00b7  ".join(left_bits)[:150])
        if "page" in f.fields:
            self.drawRightString(w - right, at, f"Page {page}")
        # Who printed it and when is always on the page: a print without it cannot be traced.
        self.drawString(left, y + 0.6 * mm, m.printed[:170])
        self._mark(w, h, left, top, right, bottom)
        if m.watermark:
            self.setFillColor(colors.Color(0.8, 0.1, 0.1, alpha=0.10))
            size = 60.0
            while self.stringWidth(m.watermark, st.bold, size) > (w * w + h * h) ** 0.5 * 0.72:
                size -= 2
            self.setFont(st.bold, size)
            self.translate(w / 2, h / 2)
            self.rotate(45 if h > w else 32)
            self.drawCentredString(0, -size / 3, m.watermark)
        self.restoreState()

    def _mark(self, w: float, h: float, left: float, top: float, right: float, bottom: float) -> None:
        k = self._m.mark
        if k is None:
            return
        text = f"{k.words}{'  ' + self._m.mark_text if self._m.mark_text else ''}"
        colour, size, bold = colors.HexColor(k.colour), 8.5, self._s.bold
        self.setFont(bold, size)
        self.setFillColor(colour)
        self.setStrokeColor(colour)
        self.setLineWidth(1)
        if k.position == "centre":
            self.saveState()
            self.setFillColor(colors.Color(colour.red, colour.green, colour.blue, alpha=0.16))
            self.setFont(bold, 46)
            self.translate(w / 2, h / 2)
            self.rotate(45 if h > w else 32)
            self.drawCentredString(0, 0, k.words)
            self.restoreState()
            self.setFont(bold, size)
        tw = self.stringWidth(text, bold, size)
        low = k.position in ("lower_left", "lower_right", "centre")
        x = w - right - tw - 6 if k.position.endswith("right") else left
        # Upper marks stand above the header, lower marks between the footer lines.
        y = bottom + 3.4 * mm if low else h - max(top - 1.2 * mm, 5.2 * mm)
        if low:
            self.drawString(left if k.position != "lower_right" else w - right - tw, y, text)
        else:
            self.roundRect(x, y - 2.4, tw + 6, size + 3.2, 2)
            self.drawString(x + 3, y, text)


def _text_table(columns: Sequence[str], rows: Sequence[Sequence[str]], width: float, st: _Styles, *, borders: str = "all", shade: bool = True,
                widths: Sequence[float] | None = None) -> Table:
    n = max(len(columns), max((len(r) for r in rows), default=1), 1)
    if widths is None and not columns and n == 2:  # a list of fields and their values
        widths = [width * 0.3, width * 0.7]
    if widths is None:  # by the longest text, between limits, so a short column does not take a long one's room
        size = [min(60, max([len(str(columns[i])) if i < len(columns) else 1] + [len(str(r[i])) for r in rows if i < len(r)] + [6])) for i in range(n)]
        widths = [width * s / sum(size) for s in size]
    data = [[Paragraph(f"<b>{escape(str(c))}</b>", st.small) for c in columns]] if columns else []
    data += [[Paragraph(rich(str(c)) or "&nbsp;", st.small) for c in list(r) + [""] * (n - len(r))] for r in rows]
    table = Table(data, colWidths=list(widths), repeatRows=1 if columns else 0)
    style: list[tuple] = [("VALIGN", (0, 0), (-1, -1), "TOP"), ("FONTNAME", (0, 0), (-1, -1), st.font), ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                          ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]
    if borders == "all":
        style.append(("GRID", (0, 0), (-1, -1), 0.5, RULE))
    elif borders == "horizontal":
        style += [("LINEBELOW", (0, 0), (-1, -1), 0.4, RULE), ("LINEABOVE", (0, 0), (-1, 0), 0.4, RULE)]
    if columns and shade:
        style.append(("BACKGROUND", (0, 0), (-1, 0), SHADE))
    table.setStyle(TableStyle(style))
    return table


def _line_flow(line: Line, st: _Styles, t: Template) -> Paragraph:
    s = t.font.size
    if line.kind == "heading":
        return Paragraph(rich(line.text), st.sub)
    if line.kind == "bullet":
        return Paragraph(rich(line.text), ParagraphStyle("b", parent=st.body, leftIndent=s * 1.8, bulletIndent=s * 0.6, bulletFontName=st.font, bulletFontSize=s), bulletText=BULLET[t.bullets])
    if line.kind in ("clause", "sub"):
        ind = s * (3.0 if line.kind == "clause" else 6.6)
        return Paragraph(rich(line.text), ParagraphStyle(line.kind, parent=st.body, leftIndent=ind, bulletIndent=0 if line.kind == "clause" else s * 3.0, bulletFontName=st.font, bulletFontSize=s), bulletText=line.number)
    return Paragraph(rich(line.text), st.body)


def _sign_table(doc: Doc, st: _Styles, width: float) -> Table:
    rows = [[s.label, s.name or "", s.role, s.when or ""] for s in doc.signs]
    out = _text_table(["", "Name", "Position", "Signed electronically"], rows, width, st, widths=[width * x for x in (0.2, 0.28, 0.24, 0.28)])
    return out


def document_pdf(doc: Doc) -> bytes:
    t = doc.template
    st = _Styles(t)
    w, h = SIZE[t.page.size]
    if t.page.orientation == "landscape":
        w, h = h, w
    w, h = w * mm, h * mm
    left, right, top, bottom = t.page.left * mm, t.page.right * mm, t.page.top * mm, t.page.bottom * mm
    width = w - left - right
    probe = pdfcanvas.Canvas(io.BytesIO(), pagesize=(w, h), initialFontName=st.font)
    _, head_h = _header(doc, st, width, "000 of 000").wrapOn(probe, width, h)
    buffer = io.BytesIO()
    frame = SimpleDocTemplate(buffer, pagesize=(w, h), leftMargin=left - 6, rightMargin=right - 6, topMargin=top + head_h + 1 * mm, bottomMargin=bottom + 12 * mm,
                              title=f"{doc.values.get('number', '')} {doc.values.get('title', '')}".strip(), author=doc.values.get("company", ""), subject=doc.mark.words if doc.mark else doc.watermark,
                              creator="Ad Solutions", initialFontName=st.font)
    story: list[Any] = []
    if t.signatures_at == "first_page" and doc.signs:
        story += [_sign_table(doc, st, width), Spacer(1, t.font.size)]
    for p in doc.parts:
        if p.page_break_before and story:
            story.append(PageBreak())
        story.append(CondPageBreak(22 * mm))
        if p.title:
            story.append(Paragraph(f"{escape(p.number)}{'&nbsp;&nbsp;' if p.number else ''}{escape(p.title)}", st.head))
        elif story:
            story.append(Spacer(1, t.font.size * 0.6))
        if doc.show_guidance and p.guidance:
            story.append(Paragraph(f"<font color='#1D4ED8'>{escape(p.guidance)}</font>", st.small))
        story += [_line_flow(x, st, t) for x in p.lines]
        if p.kind == "signatures" and doc.signs:
            story.append(_sign_table(doc, st, width))
        elif p.columns or p.rows:
            story.append(_text_table(p.columns, p.rows or [["Not applicable"] + [""] * (len(p.columns) - 1)], width, st, borders=p.borders, shade=p.header_shade))
        elif not p.lines:
            story.append(Paragraph("Not applicable." if not doc.show_guidance else "&nbsp;", st.body))
    if t.signatures_at == "end" and doc.signs and not any(p.kind == "signatures" for p in doc.parts):
        story += [Spacer(1, t.font.size), CondPageBreak(40 * mm), _sign_table(doc, st, width)]
    if doc.electronic:
        story += [Spacer(1, t.font.size), CondPageBreak(30 * mm), Paragraph("Record of electronic signatures", st.sub),
                  _text_table(["Meaning", "Signed by", "Date and time", "Comment"], doc.electronic, width, st, widths=[width * x for x in (0.18, 0.3, 0.24, 0.28)])]
    if t.end_line:
        story += [Spacer(1, t.font.size), Paragraph(escape(t.end_line), st.centre)]
    for a in doc.annexes:
        if a.lines or a.note:
            story += [PageBreak(), Paragraph(f"{escape(a.label)}: {escape(a.title)}", st.head)]
            if a.note:
                story.append(Paragraph(escape(a.note), st.body))
            story += [_line_flow(x, st, t) for x in a.lines]
    frame.build(story, canvasmaker=lambda *a, **k: _Canvas(*a, model=doc, styles=st, box=(left, top, right, bottom), page=(w, h), head_h=head_h, **k))
    return to_pdfa(buffer.getvalue())


# ---- Word ---------------------------------------------------------------------------------------------------
WORD_FONT = {"sans": "Arial", "serif": "Times New Roman"}


def _field(run: Any, code: str) -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    for kind, text in (("begin", None), (None, code), ("end", None)):
        if kind:
            el = OxmlElement("w:fldChar")
            el.set(qn("w:fldCharType"), kind)
        else:
            el = OxmlElement("w:instrText")
            el.set(qn("xml:space"), "preserve")
            el.text = text
        run._r.append(el)


def _runs(par: Any, text: str, size: float | None = None, bold: bool = False) -> None:
    from docx.shared import Pt

    for i, bit in enumerate(re.split(r"\*\*(.+?)\*\*", text or "")):
        if bit:
            r = par.add_run(bit)
            r.bold = bold or bool(i % 2)
            if size:
                r.font.size = Pt(size)


def _word_table(where: Any, columns: Sequence[str], rows: Sequence[Sequence[str]], size: float, width: Any, borders: str = "all", shade: bool = True) -> Any:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    n = max(len(columns), max((len(r) for r in rows), default=1), 1)
    data = ([list(columns)] if columns else []) + [list(r) for r in rows]
    table = where.add_table(rows=0, cols=n) if not hasattr(where, "is_linked_to_previous") else where.add_table(0, n, width)
    if borders != "none":
        table.style = "Table Grid"
    for i, r in enumerate(data):
        cells = table.add_row().cells
        for j in range(n):
            par = cells[j].paragraphs[0]
            par.paragraph_format.space_after = 0
            _runs(par, str(r[j]) if j < len(r) else "", size, bold=bool(columns) and i == 0)
            if columns and i == 0 and shade:
                shd = OxmlElement("w:shd")
                shd.set(qn("w:val"), "clear")
                shd.set(qn("w:fill"), "EEF1F5")
                cells[j]._tc.get_or_add_tcPr().append(shd)
        if columns and i == 0:  # the heads repeat on every page
            el = OxmlElement("w:tblHeader")
            el.set(qn("w:val"), "true")
            table.rows[0]._tr.get_or_add_trPr().append(el)
    return table


def document_docx(doc: Doc) -> bytes:
    """The same page model as a Word file. It is never a controlled copy: its header says what it is."""
    from docx import Document
    from docx.enum.section import WD_ORIENT
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml.ns import qn
    from docx.shared import Mm, Pt, RGBColor

    t, d = doc.template, Document()
    fam, s = WORD_FONT[t.font.family], t.font.size
    for name, size, bold in (("Normal", s, None), ("Heading 1", t.font.heading_size, True), ("Heading 2", s, True)):
        style = d.styles[name]
        style.font.name, style.font.size = fam, Pt(size)
        style.element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), fam)
        style.font.color.rgb = RGBColor(0x11, 0x18, 0x27)
        if bold is not None:
            style.font.bold = bold
    d.styles["Normal"].paragraph_format.space_after = Pt(s * 0.35)
    d.styles["Normal"].paragraph_format.line_spacing = t.font.line_spacing
    sec = d.sections[0]
    w, h = SIZE[t.page.size]
    if t.page.orientation == "landscape":
        w, h = h, w
        sec.orientation = WD_ORIENT.LANDSCAPE
    sec.page_width, sec.page_height = Mm(w), Mm(h)
    sec.left_margin, sec.right_margin, sec.top_margin, sec.bottom_margin = Mm(t.page.left), Mm(t.page.right), Mm(t.page.top), Mm(t.page.bottom)
    sec.header_distance, sec.footer_distance = Mm(max(5, t.page.top - 5)), Mm(max(5, t.page.bottom - 5))
    width = Mm(w - t.page.left - t.page.right)
    small = max(7, s - 2)

    head = sec.header
    status = head.paragraphs[0]
    status.alignment = WD_ALIGN_PARAGRAPH.CENTER
    words = " ".join(x for x in (doc.watermark or (doc.mark.words if doc.mark else ""), doc.mark_text) if x)
    _runs(status, words, small, bold=True)
    for r in status.runs:
        r.font.color.rgb = RGBColor(0xB4, 0x23, 0x18)
    per = t.header.per_row
    cells = header_cells(t, doc.values)
    values = {f: (label, v) for f, label, v in cells}
    if "company" in values or doc.logo:
        top = head.add_table(1, 2 if doc.logo and t.header.logo != "none" else 1, width)
        top.style = "Table Grid"
        row = top.rows[0].cells
        text_cell = row[0]
        if doc.logo and t.header.logo != "none":
            logo_cell, text_cell = (row[0], row[1]) if t.header.logo == "left" else (row[1], row[0])
            logo_cell.paragraphs[0].add_run().add_picture(io.BytesIO(doc.logo), height=Mm(12))
            top.autofit = False
            logo_cell.width, text_cell.width = Mm(32), Mm(w - t.page.left - t.page.right - 32)
        _runs(text_cell.paragraphs[0], values.get("company", ("", ""))[1], s + 1, bold=True)
        for f in ("site", "address"):
            if f in values and values[f][1]:
                _runs(text_cell.add_paragraph(), values[f][1], small)
    plain = [(f, label, v) for f, label, v in cells if f not in ("company", "site", "address")]
    grid = head.add_table(0, per, width)
    grid.style = "Table Grid"
    line: list = []

    def flush() -> None:
        if line:
            row_cells = grid.add_row().cells
            if len(line) < per:
                row_cells[len(line) - 1].merge(row_cells[-1])
            for c, (f, label, v) in zip(row_cells, line, strict=False):
                par = c.paragraphs[0]
                par.paragraph_format.space_after = 0
                _runs(par, f"{label}: ", small)
                if f == "page":
                    r = par.add_run()
                    r.font.size = Pt(small)
                    _field(r, "PAGE")
                    _runs(par, " of ", small)
                    r = par.add_run()
                    r.font.size = Pt(small)
                    _field(r, "NUMPAGES")
                else:
                    _runs(par, v, small, bold=True)
            line.clear()

    for item in plain:
        if item[0] == "title":
            flush()
            line.append(item)
            flush()
            continue
        line.append(item)
        if len(line) == per:
            flush()
    flush()
    foot = sec.footer.paragraphs[0]
    if t.footer.text and "text" in t.footer.fields:
        _runs(foot, t.footer.text + "    ", small)
    _runs(foot, doc.printed, small)

    def add_line(x: Line) -> None:
        if x.kind == "heading":
            d.add_heading(x.text, level=2)
            return
        par = d.add_paragraph()
        if x.kind == "bullet":
            par.paragraph_format.left_indent, par.paragraph_format.first_line_indent = Pt(s * 1.8), Pt(-s * 1.2)
            _runs(par, f"{BULLET[t.bullets]}\t{x.text}")
            par.paragraph_format.tab_stops.add_tab_stop(Pt(s * 1.8))
        elif x.kind in ("clause", "sub"):
            ind = s * (3.0 if x.kind == "clause" else 6.6)
            par.paragraph_format.left_indent, par.paragraph_format.first_line_indent = Pt(ind), Pt(-s * (3.0 if x.kind == "clause" else 3.6))
            par.paragraph_format.tab_stops.add_tab_stop(Pt(ind))
            _runs(par, f"{x.number}\t{x.text}")
        else:
            _runs(par, x.text)

    def signs() -> None:
        _word_table(d, ["", "Name", "Position", "Signed electronically"], [[x.label, x.name, x.role, x.when] for x in doc.signs], small, width)
        d.add_paragraph()

    if t.signatures_at == "first_page" and doc.signs:
        signs()
    for p in doc.parts:
        if p.page_break_before:
            d.add_page_break()
        if p.title:
            d.add_heading(f"{p.number}  {p.title}" if p.number else p.title, level=1)
        for x in p.lines:
            add_line(x)
        if p.kind == "signatures" and doc.signs:
            signs()
        elif p.columns or p.rows:
            _word_table(d, p.columns, p.rows or [["Not applicable"] + [""] * (len(p.columns) - 1)], small, width, p.borders, p.header_shade)
        elif not p.lines:
            d.add_paragraph("Not applicable." if not doc.show_guidance else p.guidance)
    if t.signatures_at == "end" and doc.signs and not any(p.kind == "signatures" for p in doc.parts):
        d.add_paragraph()
        signs()
    if t.end_line:
        d.add_paragraph(t.end_line).alignment = WD_ALIGN_PARAGRAPH.CENTER
    for a in doc.annexes:
        if a.lines or a.note:
            d.add_page_break()
            d.add_heading(f"{a.label}: {a.title}", level=1)
            if a.note:
                d.add_paragraph(a.note)
            for x in a.lines:
                add_line(x)
    d.core_properties.title = f"{doc.values.get('number', '')} {doc.values.get('title', '')}".strip()
    d.core_properties.author = doc.values.get("company", "")
    out = io.BytesIO()
    d.save(out)
    return out.getvalue()
