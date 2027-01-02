"""Identification labels: one layout, drawn either as PDF (office and label printers with a driver) or as dots at the
printer's own resolution (PNG, and ZPL for Zebra and compatible thermal printers).

These labels say what something is. They do not say whether it may be used: that changes, and a label does not. The status
labels of lots and assets (labels.py), with the status and the time it was true, stay as they are.

Every label is also drawn at the resolution of the printer and its code is read from that picture; one that cannot be read
is refused. That is a check of the print data. Paper, ribbon and print head are checked on the printed label."""

from __future__ import annotations

import io
import os
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Iterable

from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas

from app.domain.errors import Invalid, PrintFailed

from . import render, symbols
from .pdfa import to_pdfa

PT = 25.4 / 72  # millimetres in a point
SMALLEST = 5.0  # points; smaller is not read on a thermal label


@dataclass(frozen=True)
class Design:
    width: float = 100      # mm
    height: float = 50
    dpi: int = 203
    symbology: str = "qr"
    fields: tuple[str, ...] = ()
    show_company: bool = True
    show_logo: bool = False


@dataclass(frozen=True)
class Content:
    title: str
    number: str                            # the line under the code, for people
    rows: tuple[tuple[str, str], ...]      # label, value
    symbol: symbols.Symbol
    keep: frozenset[str] = frozenset()     # values that are never shortened


@dataclass(frozen=True)
class Text:
    x: float
    y: float      # of the base line, from the top
    size: float   # points
    bold: bool
    text: str


@dataclass(frozen=True)
class Plan:
    texts: tuple[Text, ...]
    symbol: tuple[float, float, float, float]  # x and y of the dark part, module size, bar height (mm)
    logo: tuple[float, float, float, float] | None


def _width(text: str, size: float, bold: bool) -> float:
    return stringWidth(text, render.FONT_BOLD if bold else render.FONT, size) * PT


def _fit(text: str, size: float, bold: bool, room: float, *, whole: bool) -> tuple[float, str]:
    """Smaller first, then shortened. What identifies something is never shortened: the label is refused instead."""
    while _width(text, size, bold) > room and size > SMALLEST:
        size = max(SMALLEST, size - 0.5)
    if _width(text, size, bold) > room:
        if whole:
            raise Invalid(f"“{text}” does not fit on this label. Use a larger label.", code="label_too_small")
        while text and _width(text + "…", size, bold) > room:
            text = text[:-1].rstrip()
        text += "…"
    return size, text


def _module(room: float, modules: int, dpi: int, least: float, most: float) -> float:
    """The largest module that fits and is a whole number of printer dots: anything else prints uneven bars."""
    dot = symbols.INCH / dpi
    dots = int(min(room / modules, most) / dot + 1e-6)
    if dots * dot < least - 0.005:
        raise Invalid(f"The code does not fit on this label: it needs {modules * least:.0f} mm and has {room:.0f} mm. Use a larger label or another kind of code.", code="label_too_small")
    return dots * dot


def plan(d: Design, c: Content, company: str, logo: Image.Image | None) -> Plan:
    render._register_fonts()
    s, rule = c.symbol, c.symbol.rule
    pad = 2.0 if d.height < 30 else 3.0
    size = min(11.0, max(6.0, d.height * 0.17))
    texts: list[Text] = []
    top, place = pad, None
    line = size * PT * 1.35
    if rule.linear:
        module = _module(d.width - 2, s.width + 2 * rule.quiet, d.dpi, rule.least_mm, 0.5)
        bar = max(8.0, min(20.0, d.height * 0.34))
        sym = ((d.width - s.width * module) / 2, d.height - pad - line * 0.9 - bar, module, bar)
        right, bottom = d.width - pad, sym[1] - 1
    else:
        under = line * 0.9
        room = min(d.height - 2 * pad + 2 - under, d.width * (0.5 if d.width > d.height * 1.2 else 0.9))
        module = _module(room, s.width + 2 * rule.quiet, d.dpi, rule.least_mm, 1.0)
        q = rule.quiet * module
        side = s.width * module
        sym = (d.width - max(pad, q) - side, (d.height - under - side) / 2, module, side)
        right, bottom = sym[0] - max(q, 1.5), d.height - pad
    if right - pad < 12:
        raise Invalid("There is no room for words beside the code. Use a wider label.", code="label_too_small")
    if logo is not None:
        h = min(7.0, d.height * 0.16)
        w = min(h * logo.width / logo.height, (right - pad) * 0.5)
        place = (pad, top, w, w * logo.height / logo.width)
        top += h + 1
    if company:
        z, t = _fit(company, size * 0.8, False, right - pad, whole=False)
        top += z * PT
        texts.append(Text(pad, top, z, False, t))
        top += z * PT * 0.4
    z, t = _fit(c.title, size * 1.25, True, right - pad, whole=False)
    top += z * PT * 1.05
    texts.append(Text(pad, top, z, True, t))
    top += z * PT * 0.45
    names = [k for k, _ in c.rows]
    column = min(max((_width(k, size * 0.85, False) for k in names), default=0) + 2, (right - pad) * 0.5)
    need = len(c.rows) * line
    step = line if need <= bottom - top else (bottom - top) / max(1, len(c.rows))
    if c.rows and step < SMALLEST * PT * 1.12:
        raise Invalid("There are more fields than fit on this label. Choose fewer, or a larger label.", code="label_too_small")
    row = min(size * 0.85, step / PT / 1.15)
    for k, v in c.rows:
        top += step
        base = top - (step - row * PT) * 0.5
        z, t = _fit(k, row, False, column - 1, whole=False)
        texts.append(Text(pad, base, z, False, t))
        z, t = _fit(v, row, True, right - pad - column, whole=k in c.keep)
        texts.append(Text(pad + column, base, z, True, t))
    if rule.linear:
        z, t = _fit(c.number, size * 0.85, False, d.width - 2 * pad, whole=True)
        texts.append(Text((d.width - _width(t, z, False)) / 2, d.height - pad, z, False, t))
    else:
        # GS1 lines are long and stand in the rows as well; a line under a 2D code is as wide as the code.
        room = sym[3] + 2 * min(rule.quiet * module, pad) - 0.5
        z, t = _fit(c.number, size * 0.8, False, room, whole=False)
        texts.append(Text(sym[0] + (sym[3] - _width(t, z, False)) / 2, sym[1] + sym[3] + max(rule.quiet * module, 1) + z * PT * 0.9, z, False, t))
    return Plan(tuple(texts), sym, place)


@lru_cache(maxsize=64)
def _font(size: float, bold: bool, dpi: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(os.path.join(render.FONT_DIR, "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"), max(6, round(size * dpi / 72)))


def dots(d: Design, c: Content, company: str = "", logo: Image.Image | None = None) -> Image.Image:
    """The label as the printer burns it: black and white dots at its resolution. Refused when its code cannot be read."""
    p, per = plan(d, c, company, logo), d.dpi / symbols.INCH
    im = Image.new("L", (round(d.width * per), round(d.height * per)), 255)
    draw = ImageDraw.Draw(im)
    for t in p.texts:
        draw.text((t.x * per, t.y * per), t.text, font=_font(t.size, t.bold, d.dpi), fill=0, anchor="ls")
    if logo is not None and p.logo:
        x, y, w, h = p.logo
        im.paste(logo.convert("L").resize((max(1, round(w * per)), max(1, round(h * per)))), (round(x * per), round(y * per)))
    x, y, module, tall = p.symbol
    n, left, up = round(module * per), round(x * per), round(y * per)
    high = round(tall * per) if c.symbol.rule.linear else n
    for j, row in enumerate(c.symbol.rows):
        for a, b in symbols.runs(row):
            draw.rectangle((left + a * n, up + j * n, left + b * n - 1, up + j * n + high - 1), fill=0)
    im = im.point(lambda v: 0 if v < 140 else 255)
    if not symbols.reads_as(im, c.symbol.kind, c.symbol.content):
        raise PrintFailed("The code on the finished label could not be read, so the label was not made. Use a larger label.", code="symbol_not_readable")
    return im


def _page(pdf: canvas.Canvas, d: Design, c: Content, company: str, logo: Image.Image | None, x0: float, y0: float) -> None:
    """x0 and y0: the top left corner of the label on the page, in mm from the bottom left."""
    p = plan(d, c, company, logo)
    for t in p.texts:
        pdf.setFont(render.FONT_BOLD if t.bold else render.FONT, t.size)
        pdf.drawString((x0 + t.x) * mm, (y0 - t.y) * mm, t.text)
    if logo is not None and p.logo:
        x, y, w, h = p.logo
        pdf.drawImage(ImageReader(logo.convert("RGB")), (x0 + x) * mm, (y0 - y - h) * mm, w * mm, h * mm)
    x, y, module, tall = p.symbol
    high = tall if c.symbol.rule.linear else module
    path = pdf.beginPath()
    for j, row in enumerate(c.symbol.rows):
        for a, b in symbols.runs(row):
            path.rect((x0 + x + a * module) * mm, (y0 - y - j * module - high) * mm, (b - a) * module * mm, high * mm)
    pdf.drawPath(path, stroke=0, fill=1)


def sheet_room(d: Design) -> tuple[int, int]:
    """How many labels fit on A4: across and down, with 10 mm at the edges and 2 mm between them."""
    w, h = A4[0] / mm, A4[1] / mm
    return int((w - 18) // (d.width + 2)), int((h - 18) // (d.height + 2))


def pdf(d: Design, labels: Iterable[Content], company: str = "", logo: Image.Image | None = None, *, title: str = "Labels", sheet: bool = False, copies: int = 1) -> bytes:
    """One label to a page of its own size, or several on A4 sheets with lines to cut along."""
    render._register_fonts()
    out = io.BytesIO()
    across, down = sheet_room(d) if sheet else (1, 1)
    if not across or not down:
        raise Invalid("The label is larger than an A4 page allows. Print it one to a page.", code="label_too_large")
    c = canvas.Canvas(out, pagesize=A4 if sheet else (d.width * mm, d.height * mm), initialFontName=render.FONT, pageCompression=1)
    c.setTitle(title)
    c.setAuthor(company or "Ardva Solutions")
    c.setCreator("Ardva Solutions")
    at = 0
    for label in (x for x in labels for _ in range(copies)):
        if at and at % (across * down) == 0:
            c.showPage()
        i = at % (across * down)
        if sheet:
            x, y = 10 + (i % across) * (d.width + 2), A4[1] / mm - 10 - (i // across) * (d.height + 2)
            c.setLineWidth(0.2)
            c.setStrokeGray(0.75)
            c.rect(x * mm, (y - d.height) * mm, d.width * mm, d.height * mm, stroke=1, fill=0)
        else:
            x, y = 0, d.height
        c.setFillGray(0)
        _page(c, d, label, company, logo, x, y)
        at += 1
    c.showPage()
    c.save()
    return to_pdfa(out.getvalue())


def png(im: Image.Image, dpi: int) -> bytes:
    out = io.BytesIO()
    im.convert("1").save(out, "PNG", dpi=(dpi, dpi))
    return out.getvalue()


# ---- ZPL: the whole label as a picture, so that the printer adds nothing of its own ------------------------------------------
def _count(n: int) -> str:
    """ZPL's repeat marks: g to z are 20 to 400, G to Y are 1 to 19."""
    out = "z" * (n // 400)
    n %= 400
    if n >= 20:
        out += chr(ord("g") + n // 20 - 1)
    return out + (chr(ord("G") + n % 20 - 1) if n % 20 else "")


def _row(hexes: str) -> str:
    end = ""
    for blank, mark in (("0", ","), ("F", "!")):
        cut = hexes.rstrip(blank)
        if len(cut) < len(hexes):
            hexes, end = cut, mark
            break
    out, i = "", 0
    while i < len(hexes):
        j = i
        while j < len(hexes) and hexes[j] == hexes[i]:
            j += 1
        out += (_count(j - i) if j - i > 2 else "") + (hexes[i] if j - i > 2 else hexes[i:j])
        i = j
    return out + end


def zpl(im: Image.Image, copies: int = 1) -> str:
    one = im.convert("1").point(lambda v: 255 - v)  # in ZPL a set dot is black
    wide = (im.width + 7) // 8
    data, rows, before = one.tobytes(), [], None
    for y in range(im.height):
        line = data[y * wide:(y + 1) * wide].hex().upper()
        rows.append(":" if line == before else _row(line))
        before = line
    total = wide * im.height
    return f"^XA^PW{im.width}^LL{im.height}^LH0,0^FO0,0^GFA,{total},{total},{wide},{''.join(rows)}^FS^PQ{copies}^XZ\n"


def sample_rows(rows: list[tuple[str, Any]]) -> tuple[tuple[str, str], ...]:
    return tuple((k, str(v)) for k, v in rows if v not in (None, ""))
