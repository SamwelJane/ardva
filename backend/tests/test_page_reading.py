"""The page reader: Tesseract TSV to proposed rows, and a real read of a
generated page image when Tesseract is installed."""

from __future__ import annotations

import io
import shutil

import pytest

from app.domain.page_reading import mean_confidence, parse_tsv, parse_value, propose_rows, unsure

COLUMNS = [{"key": "date", "label": "Date", "type": "date"},
           {"key": "start_time", "label": "Start time", "type": "time"},
           {"key": "end_time", "label": "End time", "type": "time"},
           {"key": "temp", "label": "Temperature", "type": "number"},
           {"key": "clean", "label": "Cleaned", "type": "boolean"},
           {"key": "total", "label": "Total", "type": "calc", "calc": {"op": "duration", "from": "start_time", "to": "end_time"}}]
HEAD = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext"


def tsv(rows):
    out = [HEAD]
    for line_no, (top, words) in enumerate(rows, start=1):
        for i, (left, text, conf) in enumerate(words, start=1):
            out.append(f"5\t1\t1\t1\t{line_no}\t{i}\t{left}\t{top}\t50\t20\t{conf}\t{text}")
    return "\n".join(out)


PAGE = tsv([
    (40, [(40, "Date", 95), (300, "Start", 96), (560, "End", 96), (820, "Temperature", 93), (1080, "Cleaned", 94),
          (1300, "Initials", 90)]),
    (120, [(40, "02/01/2027", 96), (300, "08:15", 95), (560, "10.45", 91), (820, "4,2", 62), (1080, "yes", 90),
           (1300, "JK", 88)]),
    (190, [(40, "03/01/2027", 94), (300, "22:15", 95), (560, "01:45", 93), (820, "smudge", 20), (1080, "no", 92),
           (1300, "A.", 70), (1330, "M.", 71)]),
    (260, [(40, "----", 30)]),
])


def test_words_are_grouped_into_lines_top_to_bottom():
    lines = parse_tsv(PAGE)
    assert [line.text.split()[0] for line in lines] == ["Date", "02/01/2027", "03/01/2027", "----"]
    assert mean_confidence(lines) == pytest.approx(82.55, abs=0.01)


def test_header_places_words_in_columns_and_values_are_parsed():
    rows = propose_rows(parse_tsv(PAGE), COLUMNS)
    assert len(rows) == 2, "the header and the line without letters or digits are skipped"
    first, second = rows
    assert first.values == {"date": "2027-01-02", "start_time": "08:15", "end_time": "10:45", "temp": 4.2,
                            "clean": True, "_written_by": "JK"}
    assert "total" not in first.values, "calculated columns are left to the system"
    assert second.values["temp"] is None and second.confidence["temp"] == 0.0
    assert second.values["_written_by"] == "A. M." and second.values["clean"] is False
    assert set(unsure(first)) == {"temp"} and "temp" in unsure(second)


def test_without_a_header_words_are_taken_in_order():
    page = tsv([(100, [(10, "2027-01-05", 90), (200, "07:00", 90), (300, "07:30", 90), (400, "5", 90)])])
    rows = propose_rows(parse_tsv(page), COLUMNS)
    assert rows[0].values == {"date": "2027-01-05", "start_time": "07:00", "end_time": "07:30", "temp": 5}


@pytest.mark.parametrize("col,raw,expected", [
    ({"type": "date"}, "5.1.27", "2027-01-05"), ({"type": "date"}, "31/02/2027", None),
    ({"type": "time"}, "7h05", "07:05"), ({"type": "time"}, "25:00", None),
    ({"type": "number"}, "-0,5 °C", -0.5), ({"type": "number"}, "abc", None),
    ({"type": "boolean"}, "✓", True), ({"type": "select", "options": ["Pass", "Fail"]}, "pass", "Pass"),
    ({"type": "select", "options": ["Passed", "Failed"]}, "Fai", "Failed"), ({"type": "text"}, " B1001 ", "B1001"),
])
def test_values(col, raw, expected):
    assert parse_value(col, raw) == expected


def test_month_first_dates_when_the_company_writes_them_so():
    assert parse_value({"type": "date"}, "01/02/2027", day_first=False) == "2027-01-02"


@pytest.mark.skipif(shutil.which("tesseract") is None, reason="Tesseract is not installed here")
def test_a_generated_page_is_read_by_tesseract():
    from PIL import Image, ImageDraw, ImageFont

    from app.reading.tesseract import TesseractReader

    font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 28)
    im = Image.new("L", (1500, 400), 255)
    d = ImageDraw.Draw(im)
    for x, t in zip((40, 300, 560, 820, 1080, 1300), ("Date", "Start", "End", "Temperature", "Cleaned", "Initials")):
        d.text((x, 40), t, font=font, fill=0)
    for x, t in zip((40, 300, 560, 820, 1080, 1300), ("02/01/2027", "08:15", "10:45", "4.2", "yes", "JK")):
        d.text((x, 120), t, font=font, fill=0)
    buf = io.BytesIO()
    im.save(buf, "PNG")
    reader = TesseractReader()
    assert reader.engine.startswith("tesseract")
    rows = propose_rows(parse_tsv(reader.read(buf.getvalue(), "image/png")), COLUMNS)
    assert rows[0].values == {"date": "2027-01-02", "start_time": "08:15", "end_time": "10:45", "temp": 4.2,
                              "clean": True, "_written_by": "JK"}
    with pytest.raises(ValueError):
        reader.read(b"%PDF-1.7", "application/pdf")
