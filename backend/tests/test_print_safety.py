"""A print or a download never fails on what people really enter: text from Word, other scripts, very long fields, and
files with any name."""

from __future__ import annotations

import datetime as dt
import io
from urllib.parse import unquote

import pytest
from pypdf import PdfReader

from app.api.download import disposition, file_response
from app.domain.logbook_layout import Layout as PageLayout
from app.output import pdfa
from app.output.logbook_page import Book, Row, filled_pages
from app.output.render import CopyStatus, Layout, version_docx, version_pdf

NOW = dt.datetime(2027, 1, 1, 8, tzinfo=dt.timezone.utc)
LAYOUT = Layout("Acme", "Address", "Footer", "Africa/Nairobi")


def words(data: bytes) -> str:
    return " ".join(" ".join(p.extract_text() for p in PdfReader(io.BytesIO(data)).pages).split())


def version(body="Text", title="Line clearance"):
    return {"number": "SOP-0001", "version_no": 1, "title": title, "body": body, "change_summary": "First", "effective_at": None}


def printed(body="Text", title="Line clearance", reason=None):
    sign = {"meaning": "authored", "signer_name": "Ann", "signer_username": "ann", "signed_at": NOW, "reason": reason}
    return version_pdf(layout=LAYOUT, version=version(body, title), signatures=[sign], status=CopyStatus("draft", "DRAFT - NOT FOR USE"), printed_by="Ann", printed_at=NOW)


@pytest.mark.parametrize("given,shown", [
    ("\uf0b7 Remove labels", "\u2022 Remove labels"),      # a Word bullet
    ("Lot \u4e2d ends", "Lot [U+4E2D] ends"),             # the font has no such character: its code, never nothing
    ("before\x07after", "before after"), ("one\x0btwo", "one two"),
    ("\u2264 5 \u00b0C \u00b5g", "\u2264 5 \u00b0C \u00b5g"),
])
def test_any_text_prints_as_pdfa_and_says_what_it_cannot_draw(given, shown):
    data = printed(given, title=f"T {given}")
    assert pdfa.check(data) == []
    assert words(data).count(shown) >= 2, "in the text and in the title"


def test_a_signature_comment_longer_than_a_page_is_printed_whole():
    data = printed(reason=" ".join(f"w{i}" for i in range(2500)))
    assert pdfa.check(data) == []
    got = words(data).split()
    assert all(f"w{i}" in got for i in range(2500))


def test_a_logbook_line_longer_than_a_page_goes_on_over_the_next():
    book = Book(title="Cleaning", layout=PageLayout(), columns=[{"key": "a", "label": "What", "type": "text"}, {"key": "b", "label": "Done", "type": "text"}],
                header=[], identities=[{}])
    long = " ".join(f"w{i}" for i in range(2500))
    data = filled_pages(book, [Row({"a": "short", "b": "x"}, "1"), Row({"a": long, "b": "y"}, "2", note="Corrected"), Row({"a": "after", "b": "z"}, "3")])
    got = words(data).split()
    assert pdfa.check(data) == [] and {"short", "after", "Corrected"} <= set(got)
    assert all(f"w{i}" in got for i in range(2500))
    pages = PdfReader(io.BytesIO(data)).pages
    height = float(pages[0].mediabox.height)
    low: list[float] = []
    for p in pages:
        p.extract_text(visitor_text=lambda text, _cm, tm, _f, _s: low.append(tm[5]) if text.strip() else None)
    assert min(low) > 0 and max(low) < height, "nothing is drawn outside the page"


def test_word_drafts_take_the_same_text():
    assert version_docx(layout=LAYOUT, version=version("a\x07b \uf0b7 \u4e2d\n# H\x0b"), exported_by="Ann", exported_at=NOW)[:2] == b"PK"


@pytest.mark.parametrize("name", ["plan.pdf", "Procédure né.pdf", "清洁记录.pdf", 'a"b;c\\d.pdf', "50% loss.pdf", "x\r\nSet-Cookie: a=b.pdf", ""])
def test_a_file_with_any_name_downloads(name):
    header = file_response(name, b"%PDF").headers["content-disposition"]
    assert header.isascii() and "\r" not in header and "\n" not in header and header.startswith('attachment; filename="')
    clean = name.replace("\r\n", "") or "file"
    full = unquote(header.split("filename*=UTF-8''")[1]) if "filename*" in header else header.split('"')[1]
    assert full == clean


def test_inline_files_say_so():
    assert disposition("a.pdf", inline=True) == 'inline; filename="a.pdf"'
