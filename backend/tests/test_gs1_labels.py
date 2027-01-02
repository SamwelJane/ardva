"""Codes and labels without a database: GS1 rules, symbols read back by their kind, labels read at printer resolution, ZPL."""

from __future__ import annotations

import datetime as dt
import io
import re
import time

import pypdf
import pytest
from PIL import Image

from app.domain import gs1
from app.domain.errors import Invalid
from app.output import code_label as cl
from app.output import pdfa, symbols

GTIN = "09506000134352"
ALL = {"01": GTIN, "17": "271231", "10": "B-77", "21": "ABCDEFGH23"}
TODAY = dt.date(2027, 1, 1)


# ---- reading ---------------------------------------------------------------------------------------------------------------
def test_the_same_pack_read_in_every_way():
    line = gs1.element_string(ALL)
    assert line == "01095060001343521727123110B-77\x1d21ABCDEFGH23", "one separator: after the batch, none at the end"
    for text in (line, "]d2" + line, "]C1" + line, "\x1d" + line, "]Q3" + line, gs1.bracketed(ALL), gs1.digital_link("https://id.example", ALL),
                 "https://brand.example/shop/01/9506000134352/10/B-77/21/ABCDEFGH23?17=271231&linkType=all"):
        r = gs1.read(text)
        assert (r.kind, r.parts, r.problems) == ("gs1", ALL, []), text
        assert gs1.identity(r.parts) == f"(01){GTIN}(10)B-77(21)ABCDEFGH23"


def test_variable_length_fields_end_at_the_separator():
    r = gs1.read(f"01{GTIN}10B-77\x1d17271231")
    assert r.parts == {"01": GTIN, "10": "B-77", "17": "271231"}
    # Without its separator the batch runs on. That is what the code says; nothing is guessed.
    assert gs1.read(f"01{GTIN}10B-7721ABC").parts == {"01": GTIN, "10": "B-7721ABC"}


@pytest.mark.parametrize(("text", "says"), [
    ("0109506000134353", "check digit"), (f"01{GTIN}17271331", "not a date"), (f"01{GTIN}17271", "wrong length"), (f"01{GTIN}10{'X' * 21}", "wrong length"),
    (f"01{GTIN}9912", "does not know"), (f"(01){GTIN}(10)A(10)B", "twice"), (f"01{GTIN}10A B", "does not allow"), (f"https://x.example/01/{GTIN}/10", "ends in the middle")])
def test_a_wrong_code_is_said_to_be_wrong(text, says):
    assert any(says in p for p in gs1.read(text).problems), gs1.read(text)


def test_dates():
    assert gs1.read_date("271231", TODAY) == dt.date(2027, 12, 31)
    assert gs1.read_date("280200", TODAY) == dt.date(2028, 2, 29), "day 00 is the last of the month"
    assert gs1.read_date("780101", TODAY) == dt.date(1978, 1, 1) and gs1.read_date("770101", TODAY) == dt.date(2077, 1, 1)
    assert gs1.read_date("270230", TODAY) is None and gs1.read_date("27123", TODAY) is None


def test_other_codes():
    token = "0123456789ABCDEF"
    assert gs1.read(f"https://ardva.example/c/{token}").token == token == gs1.read(f"ads:{token.lower()}").token
    assert gs1.read("https://elsewhere.example/c/short").kind == "foreign" == gs1.read("http://elsewhere.example/").kind
    for text in ("9506000134352", "09506000134352"):
        r = gs1.read(text)
        assert r.parts == {"01": GTIN} and r.number == text
    assert gs1.read("012345678905").parts == {"01": "00012345678905"}, "UPC-A"
    assert gs1.read("9506000134353").kind == "number", "a wrong check digit is no retail number"
    assert (gs1.read(" lot-2026-00001 ").kind, gs1.read(" lot-2026-00001 ").number) == ("number", "LOT-2026-00001")
    assert gs1.read("\x00\x07").number == ""


@pytest.mark.parametrize("parts", [{"01": "123"}, {"01": GTIN, "10": "A(1)"}, {"01": GTIN, "10": "Ä"}, {"01": GTIN, "99": "1"}, {"01": GTIN, "10": "X" * 21}])
def test_what_gs1_does_not_allow_is_not_written(parts):
    with pytest.raises(Invalid):
        gs1.element_string(parts)


# ---- symbols ------------------------------------------------------------------------------------------------------------------
CASES = {"qr": "https://ardva.example/c/0123456789ABCDEF", "gs1_link": gs1.digital_link("https://ardva.example", ALL), "gs1_datamatrix": gs1.bracketed(ALL),
         "gs1_128": gs1.bracketed({"01": GTIN, "10": "B-77"}), "code128": "LOT-2026-00001", "ean13": "9506000134352", "itf14": GTIN}


@pytest.mark.parametrize("kind", symbols.KINDS)
def test_each_symbol_is_read_back_as_its_kind(kind):
    s = symbols.make(kind, CASES[kind])
    [(aim, text)] = symbols.decode(symbols.draw(s, 3))
    assert aim.startswith(symbols.KINDS[kind].aim)
    assert text.encode() == symbols.raw_of(kind, CASES[kind])
    again, first = gs1.read(text if kind != "gs1_128" else f"]C1{text}"), gs1.read(CASES[kind])
    assert (again.kind, again.parts, again.token, again.problems) == (first.kind, first.parts, first.token, [])


def test_a_gs1_datamatrix_is_not_a_datamatrix_with_such_text():
    real = symbols.draw(symbols.make("gs1_datamatrix", CASES["gs1_datamatrix"]), 4)
    assert symbols.decode(real)[0][0] == "]d2"
    assert not symbols.reads_as(symbols.draw(symbols.make("qr", gs1.element_string({"01": GTIN})), 4), "gs1_datamatrix", f"(01){GTIN}")


def test_what_cannot_be_written_is_refused():
    with pytest.raises(Invalid):
        symbols.make("ean13", "95060001343")
    with pytest.raises(Invalid):
        symbols.make("ean13", "9506000134353")


def test_svg_has_its_real_size():
    s = symbols.make("gs1_datamatrix", CASES["gs1_datamatrix"])
    out = symbols.svg(s, 0.38)
    assert f'width="{(s.width + 4) * 0.38:.3f}mm"' in out and "<script" not in out


# ---- labels ----------------------------------------------------------------------------------------------------------------------
ROWS = (("Product code", "PARA-500"), ("Batch", "B-77"), ("Expiry", "2027-12-31"), ("Storage", "Below 30 °C, away from light and damp, in the closed container"))


def content(kind="gs1_datamatrix", rows=ROWS, title="Paracetamol 500 mg tablets"):
    return cl.Content(title, "B-77" if kind != "code128" else "LOT-2026-00001", tuple(rows), symbols.make(kind, CASES[kind]), frozenset({"Batch", "Expiry"}))


@pytest.mark.parametrize("dpi", [203, 300, 600])
@pytest.mark.parametrize("kind", symbols.KINDS)
def test_the_code_is_read_from_the_finished_label(kind, dpi):
    d = cl.Design(100, 60, dpi, kind)
    im = cl.dots(d, content(kind), "Demo Company")  # raises when it cannot be read
    assert im.size == (round(100 * dpi / 25.4), round(60 * dpi / 25.4))
    assert set(im.tobytes()) == {0, 255}
    module = cl.plan(d, content(kind), "Demo Company", None).symbol[2]
    assert module >= symbols.KINDS[kind].least_mm - 0.005
    assert abs(module * dpi / 25.4 - round(module * dpi / 25.4)) < 1e-6, "whole dots"


def test_small_label_and_labels_that_are_too_small():
    assert cl.dots(cl.Design(50, 25, 300, "gs1_datamatrix"), content(rows=ROWS[1:3]))
    with pytest.raises(Invalid) as e:
        cl.dots(cl.Design(30, 20, 203, "gs1_128"), content("gs1_128"))
    assert e.value.code == "label_too_small"
    with pytest.raises(Invalid):
        cl.dots(cl.Design(60, 20, 203, "qr"), content("qr", ROWS * 4))


def test_a_batch_number_is_never_shortened():
    with pytest.raises(Invalid) as e:
        cl.dots(cl.Design(50, 30, 203, "gs1_datamatrix"), content(rows=(("Batch", "B" * 60),)))
    assert "does not fit" in e.value.message
    shown = " ".join(t.text for t in cl.plan(cl.Design(60, 30, 203, "gs1_datamatrix"), content(), "", None).texts)
    assert "B-77" in shown and "2027-12-31" in shown and "…" in shown


def unpack(z: str) -> Image.Image:
    """Reads the picture back out of the ZPL, by the rules of ^GFA."""
    total, _, wide, data = re.search(r"\^GFA,(\d+),(\d+),(\d+),(.*?)\^FS", z).groups()
    wide, rows, row, n = int(wide), [], "", 0
    for ch in data:
        if ch == ":":
            rows.append(rows[-1])
        elif ch in ",!":
            rows.append(row.ljust(wide * 2, "0" if ch == "," else "F"))
            row = ""
        elif "G" <= ch <= "Y":
            n += ord(ch) - ord("G") + 1
        elif "g" <= ch <= "z":
            n += (ord(ch) - ord("g") + 1) * 20
        else:
            row += ch * (n or 1)
            n = 0
            if len(row) == wide * 2:
                rows.append(row)
                row = ""
    assert len(rows) * wide == int(total)
    return Image.frombytes("1", (wide * 8, len(rows)), bytes.fromhex("".join(rows))).point(lambda v: 255 - v)


def test_zpl_holds_the_same_dots_and_can_be_read():
    im = cl.dots(cl.Design(100, 50, 203, "gs1_datamatrix"), content(), "Demo Company")
    z = cl.zpl(im, copies=3)
    assert z.startswith("^XA^PW799^LL400") and z.rstrip().endswith("^PQ3^XZ")
    back = unpack(z).convert("L").crop((0, 0, *im.size))
    assert back.tobytes() == im.tobytes()
    assert symbols.reads_as(back, "gs1_datamatrix", CASES["gs1_datamatrix"])


def test_pdf_pages_sheets_and_archive_format():
    d = cl.Design(60, 30, 203, "qr")
    roll = cl.pdf(d, [content("qr", ROWS[:3])] * 3, "Demo Company", copies=2)
    pages = pypdf.PdfReader(io.BytesIO(roll)).pages
    assert len(pages) == 6 and abs(float(pages[0].mediabox.width) - 60 * 72 / 25.4) < 0.1
    assert "B-77" in pages[0].extract_text() and pdfa.check(roll) == []
    assert cl.sheet_room(d) == (3, 8)
    assert len(pypdf.PdfReader(io.BytesIO(cl.pdf(d, [content("qr", ROWS[:3])] * 25, sheet=True))).pages) == 2
    with pytest.raises(Invalid):
        cl.pdf(cl.Design(205, 100), [content("qr")], sheet=True)


def test_five_hundred_labels_in_reasonable_time():
    d, start = cl.Design(100, 50, 203, "gs1_datamatrix"), time.monotonic()
    labels = [cl.Content("Paracetamol 500 mg", "B-77", ROWS[:3], symbols.make("gs1_datamatrix", gs1.bracketed({**ALL, "21": f"ABCDEFG{i:04}"}))) for i in range(500)]
    for x in labels:
        cl.dots(d, x, "Demo Company")
    assert len(pypdf.PdfReader(io.BytesIO(cl.pdf(d, labels, "Demo Company"))).pages) == 500
    took = time.monotonic() - start
    print(f"500 labels: {took:.1f} s")
    assert took < 60
