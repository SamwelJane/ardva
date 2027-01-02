"""Status labels of a lot and of an asset: 100 x 70 mm, with the number as a QR code for scanners. The status is printed in words as well as in a
colour, with the time it was true, so a label that has been overtaken can be seen to be old."""

from __future__ import annotations

import datetime as dt
import io
from typing import Any
from zoneinfo import ZoneInfo

from reportlab.graphics.barcode.qrencoder import QRCode, QRErrorCorrectLevel
from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

from .pdfa import to_pdfa
from .render import FONT, FONT_BOLD, Layout, _register_fonts

TONE = {"released": "#1B6B3A", "quarantine": "#8A5300", "rejected": "#B42318", "blocked": "#B42318"}


def _fit(c: canvas.Canvas, text: str, font: str, size: float, width: float) -> str:
    while text and c.stringWidth(text, font, size) > width:
        text = text[:-2].rstrip() + "…" if len(text) > 2 else ""
    return text


def _qr(c: canvas.Canvas, text: str, x: float, y: float, size: float) -> None:
    code = QRCode(None, QRErrorCorrectLevel.M)
    code.addData(text)
    code.make()
    n = code.getModuleCount()
    step = size / n
    for row in range(n):
        for col in range(n):
            if code.isDark(row, col):
                c.rect(x + col * step, y + size - (row + 1) * step, step * 1.02, step * 1.02, stroke=0, fill=1)


def lot_label(layout: Layout, lot: dict[str, Any], *, printed_by: str, printed_at: dt.datetime) -> bytes:
    _register_fonts()
    w, h = 100 * mm, 70 * mm
    out = io.BytesIO()
    c = canvas.Canvas(out, pagesize=(w, h), initialFontName=FONT)
    c.setTitle(f"Label of {lot['number']}")
    c.setAuthor(layout.display_name)
    c.setCreator("Ardva Solutions")
    word = "expired" if lot["expired"] else "retest due" if lot["retest_due"] and lot["status"] == "released" else str(lot["status"])
    c.setFillColor(colors.HexColor("#B42318" if word == "expired" else "#8A5300" if word == "retest due" else TONE[str(lot["status"])]))
    c.rect(0, h - 15 * mm, w, 15 * mm, stroke=0, fill=1)
    c.setFillColor(colors.white)
    c.setFont(FONT_BOLD, 20)
    c.drawString(5 * mm, h - 10.5 * mm, word.upper())
    c.setFillColor(colors.black)
    c.setFont(FONT_BOLD, 12)
    c.drawString(5 * mm, h - 22 * mm, _fit(c, str(lot["material_name"]), FONT_BOLD, 12, 90 * mm))
    c.setFont(FONT, 8.5)
    rows = [("Code", lot["material_code"]), ("Lot", lot["number"]), ("Supplier lot", lot["supplier_lot"] or "-"), ("Expiry", lot["expiry_date"]),
            ("Retest", lot.get("retest_date") or "-"), ("Location", lot["location"]), ("Storage", lot.get("storage") or "-")]
    y = h - 29 * mm
    for label, value in rows:
        c.setFont(FONT, 8.5)
        c.drawString(5 * mm, y, label)
        c.setFont(FONT_BOLD, 8.5)
        c.drawString(27 * mm, y, _fit(c, str(value), FONT_BOLD, 8.5, 37 * mm))
        y -= 4.6 * mm
    if lot["controlled"]:
        c.setFont(FONT_BOLD, 8.5)
        c.drawString(5 * mm, 7.5 * mm, "CONTROLLED SUBSTANCE")
    _qr(c, str(lot["number"]), w - 34 * mm, 11 * mm, 30 * mm)
    local = printed_at.astimezone(ZoneInfo(layout.time_zone))
    c.setFont(FONT, 6.5)
    c.drawString(5 * mm, 3.5 * mm, _fit(c, f"{layout.display_name}. Status at {local:%Y-%m-%d %H:%M} {local.tzname()}, printed by {printed_by}. Check the system before use.", FONT, 6.5, 91 * mm))
    c.showPage()
    c.save()
    return to_pdfa(out.getvalue())


CONDITION = {"fit": ("FIT FOR USE", "#1B6B3A"), "attention": ("FIT FOR USE", "#1B6B3A"), "awaiting_release": ("AWAITING RELEASE", "#8A5300"), "under_maintenance": ("UNDER MAINTENANCE", "#8A5300"),
             "breakdown": ("BROKEN DOWN", "#B42318"), "out_of_service": ("OUT OF SERVICE", "#B42318"), "not_fit": ("NOT FIT FOR USE", "#B42318"), "retired": ("RETIRED", "#5B6470")}


def asset_label(layout: Layout, asset: dict[str, Any], *, printed_by: str, printed_at: dt.datetime) -> bytes:
    _register_fonts()
    w, h = 100 * mm, 70 * mm
    out = io.BytesIO()
    c = canvas.Canvas(out, pagesize=(w, h), initialFontName=FONT)
    c.setTitle(f"Label of {asset['number']}")
    c.setAuthor(layout.display_name)
    c.setCreator("Ardva Solutions")
    word, tone = CONDITION[str(asset["condition"])]
    c.setFillColor(colors.HexColor(tone))
    c.rect(0, h - 15 * mm, w, 15 * mm, stroke=0, fill=1)
    c.setFillColor(colors.white)
    c.setFont(FONT_BOLD, 20)
    c.drawString(5 * mm, h - 10.5 * mm, word)
    c.setFillColor(colors.black)
    c.setFont(FONT_BOLD, 14)
    c.drawString(5 * mm, h - 22 * mm, str(asset["number"]))
    c.setFont(FONT_BOLD, 10)
    c.drawString(5 * mm, h - 27.5 * mm, _fit(c, str(asset["name"]), FONT_BOLD, 10, 90 * mm))
    rows = [("Location", asset["location"]), ("Serial number", asset["serial_no"] or "-"), ("GMP-critical", "Yes" if asset["gmp_critical"] else "No"),
            ("Calibration due", asset["calibration_due"] or ("Not calibrated" if asset["calibration_days"] else "Not needed")),
            ("Qualification", str(asset["qualification"]).replace("_", " ")), ("Qualified until", asset["qualified_until"] or "-")]
    y = h - 34 * mm
    for label, value in rows:
        c.setFont(FONT, 8.5)
        c.drawString(5 * mm, y, label)
        c.setFont(FONT_BOLD, 8.5)
        c.drawString(31 * mm, y, _fit(c, str(value), FONT_BOLD, 8.5, 33 * mm))
        y -= 4.6 * mm
    _qr(c, str(asset["number"]), w - 34 * mm, 9 * mm, 30 * mm)
    local = printed_at.astimezone(ZoneInfo(layout.time_zone))
    c.setFont(FONT, 6.5)
    c.drawString(5 * mm, 3.5 * mm, _fit(c, f"{layout.display_name}. Status at {local:%Y-%m-%d %H:%M} {local.tzname()}, printed by {printed_by}. Check the system before use.", FONT, 6.5, 91 * mm))
    c.showPage()
    c.save()
    return to_pdfa(out.getvalue())


PLAIN_TONE = {"good": "#1B6B3A", "warn": "#8A5300", "bad": "#B42318", "neutral": "#1F3A5F"}


def plain_label(layout: Layout, *, head: str, tone: str, title: str, rows: list[tuple[str, Any]], code: str, printed_by: str, printed_at: dt.datetime) -> bytes:
    """A label of the same size for a sample, reagent or standard: its status in words, what it is, and its number as a QR code."""
    _register_fonts()
    w, h = 100 * mm, 70 * mm
    out = io.BytesIO()
    c = canvas.Canvas(out, pagesize=(w, h), initialFontName=FONT)
    c.setTitle(f"Label of {code}")
    c.setAuthor(layout.display_name)
    c.setCreator("Ardva Solutions")
    c.setFillColor(colors.HexColor(PLAIN_TONE[tone]))
    c.rect(0, h - 13 * mm, w, 13 * mm, stroke=0, fill=1)
    c.setFillColor(colors.white)
    c.setFont(FONT_BOLD, 17)
    c.drawString(5 * mm, h - 9 * mm, _fit(c, head.upper(), FONT_BOLD, 17, 90 * mm))
    c.setFillColor(colors.black)
    c.setFont(FONT_BOLD, 12)
    c.drawString(5 * mm, h - 20 * mm, _fit(c, title, FONT_BOLD, 12, 90 * mm))
    y = h - 27 * mm
    for label, value in rows:
        c.setFont(FONT, 8.5)
        c.drawString(5 * mm, y, label)
        c.setFont(FONT_BOLD, 8.5)
        c.drawString(25 * mm, y, _fit(c, str(value), FONT_BOLD, 8.5, 39 * mm))
        y -= 4.9 * mm
    _qr(c, code, w - 34 * mm, 11 * mm, 30 * mm)
    local = printed_at.astimezone(ZoneInfo(layout.time_zone))
    c.setFont(FONT, 6.5)
    c.drawString(5 * mm, 3.5 * mm, _fit(c, f"{layout.display_name}. Status at {local:%Y-%m-%d %H:%M} {local.tzname()}, printed by {printed_by}. Check the system before use.", FONT, 6.5, 91 * mm))
    c.showPage()
    c.save()
    return to_pdfa(out.getvalue())
