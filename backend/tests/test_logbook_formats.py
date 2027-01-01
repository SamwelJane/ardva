"""Printed logbook formats end to end: the format number from the governing procedure, blank and filled pages, scans that
are and are not the approved format, a company rename while a book is open, and paper to electronic keeping."""

from __future__ import annotations

import datetime as dt
import io

import pikepdf
import pytest
from PIL import Image, ImageDraw

from app.domain import logbook_layout as ll
from app.domain.errors import Conflict, Invalid
from app.domain.page_match import Expected, LayoutMatcher
from app.output.logbook_page import geometry
from app.services.audit_files import FileService, LocalStorage
from app.services.common import Pending
from app.services.configuration import ConfigurationService
from app.services.documents import DocumentService
from app.services.logbook_formats import LogbookFormatService
from app.services.logbooks import LogbookService
from app.services.paper import PaperPageService
from app.services.training import TrainingService
from tests.pgutil import requires_pg
from tests.test_stream_c import world
from tests.test_training_library import PW, make_effective, person, switch_on

SIG = {"password": PW, "code": None}
COLS = [{"key": "day", "label": "Date", "type": "date"}, {"key": "temp", "label": "Temperature", "type": "number", "unit": "°C", "min": 2, "max": 8},
        {"key": "remark", "label": "Remarks", "type": "text"}]
LAYOUT = {"orientation": "landscape", "signature_areas": [{"label": "Reviewed by supervisor"}]}


def tsv(*lines: str) -> str:
    rows = ["level\tpage\tblock\tpar\tline\tword\tleft\ttop\twidth\theight\tconf\ttext"]
    for n, line in enumerate(lines, 1):
        for i, word in enumerate(line.split(), 1):
            rows.append(f"5\t1\t1\t1\t{n}\t{i}\t{i * 90}\t{n * 30}\t80\t20\t92\t{word}")
    return "\n".join(rows)


def drawn(layout: dict, columns: list[dict], rows: int = 11) -> bytes:
    """A picture with the ruled table where the format has it, as a clean scan would show it."""
    g = geometry(ll.Layout.model_validate(layout), columns)[0]
    im = Image.new("L", (1600, 1130), 252)
    d = ImageDraw.Draw(im)
    for i in range(rows + 1):
        d.line((80, 320 + i * 58, 1520, 320 + i * 58), fill=20, width=2)
    for x in g["lines"]:
        d.line((80 + x * 1440, 280, 80 + x * 1440, 320 + rows * 58), fill=20, width=2)
    out = io.BytesIO()
    im.save(out, "PNG")
    return out.getvalue()


# ---- without a database ----------------------------------------------------------------------------------------
def test_layout_refuses_a_page_that_does_not_fit():
    with pytest.raises(Invalid) as e:
        ll.check({"rows": 40}, COLS, [])
    assert "do not fit" in e.value.message
    many = [{"key": f"c{i}", "label": f"Column {i}", "type": "text"} for i in range(24)]
    with pytest.raises(Invalid):
        ll.check({"size": "A4", "orientation": "portrait"}, many, [])
    two = ll.Layout.model_validate(ll.check({"size": "A3", "break_after": "c11"}, many, []))
    assert [len(p) for p in ll.sheets(two, many)] == [12, 12]
    with pytest.raises(Invalid):
        ll.check({"header_fields": ["logbook_no", "book_no"]}, COLS, [])


def test_page_check_tells_the_form_apart():
    lay = ll.check(LAYOUT, COLS, [])
    other_cols = [{"key": "a", "label": "Weight", "type": "number"}, {"key": "b", "label": "Balance", "type": "text"}, {"key": "c", "label": "Result", "type": "number"}, {"key": "d", "label": "Limit", "type": "number"}]
    want = Expected(geometry(ll.Layout.model_validate(lay), COLS), "Cold room log", "SOP-0001/F-1.2", "2", "WH/LOG/001/2027")
    from app.domain.page_reading import parse_tsv
    good = parse_tsv(tsv("Format SOP-0001/F-1.2 Revision 2", "Cold room log WH/L0G/001/2027", "Date Temperature Remarks"))
    m = LayoutMatcher()
    assert m.compare(drawn(lay, COLS), good, want).verdict == "match"  # O and 0 mixed up by the reader
    old = m.compare(drawn(lay, COLS), parse_tsv(tsv("Format SOP-0001/F-1.1 Revision 1", "Cold room log WH/LOG/001/2027", "Date Temperature Remarks")), want)
    assert old.verdict == "mismatch" and "revision 1" in old.detail["why"]
    assert m.compare(drawn(ll.check(LAYOUT, other_cols, []), other_cols), parse_tsv(tsv("Weighing record", "Weight Balance Result Limit")), want).verdict == "mismatch"
    assert m.compare(drawn(lay, COLS), parse_tsv(tsv("Cold room log", "Date Temperature Remarks")), want).verdict == "probable"
    blank = io.BytesIO()
    Image.new("L", (900, 900), 255).save(blank, "PNG")
    assert m.compare(blank.getvalue(), [], want).verdict == "unreadable"
    assert m.compare(b"not a picture", good, want).verdict == "unreadable"


# ---- with one ----------------------------------------------------------------------------------------------------
class Reader:
    engine = "stand-in reader"

    def __init__(self, *lines: str) -> None:
        self.text = tsv(*lines)

    def read(self, data: bytes, content_type: str) -> str:
        return self.text


@pytest.fixture(scope="module")
def w(tmp_path_factory):
    x = world("ardva_formatstest")
    switch_on(x, "documents")
    x.docs = DocumentService(x.auth, x.sig)
    x.training = TrainingService(x.auth, x.sig)
    x.lb = LogbookService(x.auth, x.sig)
    x.files = FileService(LocalStorage(str(tmp_path_factory.mktemp("files"))), 20_000_000)
    x.fmt = LogbookFormatService(x.auth, x.sig, x.files)
    x.paper = PaperPageService(x.auth, x.sig, x.files)
    x.conf = ConfigurationService(x.auth, x.sig)
    for name, roles in {"author": ["doc_author", "logbook_designer", "logbook_user", "logbook_transcriber"], "reviewer": ["doc_reviewer"], "approver": ["doc_approver", "logbook_approver"],
                        "qa": ["doc_qa_release", "logbook_verifier"], "crev": ["config_reviewer"], "chead": ["qa_head"]}.items():
        token, uid = person(x, f"{name}.lb", f"{name.title()} Lb", roles)
        setattr(x, name, token)
        setattr(x, name + "_id", uid)
    return x


def call(w, token, obj, method, *args, **kw):
    with w.auth.request(token) as (db, st):
        return getattr(obj, method)(db, st.principal, *args, **kw)


def signed(w, token, obj, method, *args, **kw):
    pending = Pending()
    with w.auth.request(token) as (db, st):
        out = getattr(obj, method)(db, st, *args, pending=pending, **kw)
    pending.raise_if_any()
    return out


def approve(w, template_id):
    with w.auth.request(w.approver) as (db, st):
        rv = db.one("get_template", template_id=template_id)["row_version"]
    signed(w, w.approver, w.lb, "approve_template", template_id, row_version=rv, comment=None, password=PW, code=None)


@requires_pg
def test_01_format_number_comes_from_the_procedure(w):
    d = call(w, w.author, w.docs, "create", title="Cold storage", doc_type="sop", department_id=None, review_period_months=24, body="# Objective\nCold", change_summary="First issue", file_id=None)
    w.sop, w.sop_version = d["id"], d["version_id"]
    t = call(w, w.author, w.lb, "create_template", code="COLD-1", name="Cold room log", purpose="Daily", columns=COLS, verify_all=False, layout=LAYOUT,
             instructions="Read at 08:00.", governing_document_id=w.sop, form_no="1")
    w.t1 = t["id"]
    with pytest.raises(Invalid):  # the procedure is not effective yet
        approve(w, t["id"])
    make_effective(w, w.sop_version)
    approve(w, t["id"])
    with w.auth.request(w.author) as (db, st):
        row = db.one("get_template", template_id=t["id"])
    assert row["format_no"] == f"{d['number']}/F-1.1" and row["governing_version"] == 1 and row["layout"]["rows"] > 5
    with pytest.raises(Exception):  # an approved format is locked
        call(w, w.author, w.lb, "update_template", t["id"], name="Cold room log", purpose="Daily", columns=COLS, verify_all=True, row_version=row["row_version"], reason="Try")


@requires_pg
def test_02_pages(w):
    pdf = call(w, w.author, w.fmt, "preview", {"columns": COLS, "header": [], "layout": LAYOUT, "name": "Cold room log", "instructions": ""})
    assert len(pikepdf.open(io.BytesIO(pdf)).pages) == 1
    b = call(w, w.author, w.lb, "open", template_code="COLD-1", title="Cold room 2", department_id=None, location="Store", keeping="paper")
    w.book = b["id"]
    name, pdf = call(w, w.author, w.fmt, "print_blank", w.book, first_page=1, last_page=3, replaces=None)
    assert len(pikepdf.open(io.BytesIO(pdf)).pages) == 4  # the instructions, then three pages
    with pytest.raises(Invalid):  # a gap
        call(w, w.author, w.fmt, "print_blank", w.book, first_page=6, last_page=7, replaces=None)
    with pytest.raises(Invalid):  # printed before, no reason
        call(w, w.author, w.fmt, "print_blank", w.book, first_page=2, last_page=2, replaces=None)
    call(w, w.author, w.fmt, "print_blank", w.book, first_page=2, last_page=2, replaces="Page 2 was wetted and is kept with the book")
    with pytest.raises(Invalid):  # the book is on paper
        call(w, w.author, w.lb, "add_entry", w.book, values={"day": "2027-01-02", "temp": 5, "remark": "x"}, comment=None)


def upload(w, page_no, data):
    with w.auth.request(w.author) as (db, st):
        return w.paper.upload(db, st, w.book, book_ref="", page_no=page_no, data=data, name=f"p{page_no}.png", content_type="image/png")["id"]


def read(w, reader):
    from app.db.base import Context
    with w.tx(Context(tenant_id=w.tenant, actor="System (page reader)")) as db:
        return w.paper.read_queued(db, w.files.storage, reader)


@requires_pg
def test_03_scans(w):
    with w.auth.request(w.author) as (db, st):
        t, b = db.one("get_template", template_id=w.t1), db.one("get_logbook", logbook_id=w.book)
    pic = drawn(t["layout"], COLS)
    good = upload(w, 1, pic)
    read(w, Reader(f"Format {t['format_no']} Revision 1", f"Cold room log {b['number']}", "Date Temperature Remarks"))
    wrong = upload(w, 2, pic)
    read(w, Reader("Format SOP-0077/F-3.4 Revision 4", "Balance log", "Weight Limit"))
    with w.auth.request(w.qa) as (db, st):
        assert w.paper.get(db, st.principal, good)["page"]["status"] == "read"
        queue = w.paper.set_aside(db, st.principal)
        assert [x["id"] for x in queue] == [wrong] and queue[0]["verdict"] == "mismatch"
        assert w.fmt.tasks(db, st.principal)["pages_set_aside"][0]["id"] == wrong
    with pytest.raises(Conflict):  # not open for typing
        call(w, w.author, w.paper, "transcribe", wrong, line_no=1, values={"day": "2027-01-02", "temp": 5}, written_by="JD", written_on=None, comment=None)
    with pytest.raises(Invalid):
        call(w, w.qa, w.paper, "decide_set_aside", wrong, action="move", note="Belongs elsewhere", row_version=2)
    call(w, w.qa, w.paper, "decide_set_aside", wrong, action="reject", note="This is a page of the balance log", row_version=2)
    again = upload(w, 2, pic)  # the right page takes the number
    read(w, Reader("Cold room log", "Date Temperature Remarks"))
    with w.auth.request(w.qa) as (db, st):
        assert w.paper.get(db, st.principal, again)["page"]["verdict"] == "probable"
    call(w, w.qa, w.paper, "decide_set_aside", again, action="accept", note="Compared with the format: smudged head, same form", row_version=2)
    for page, day in ((good, "2027-01-01"), (again, "2027-01-02")):
        call(w, w.author, w.paper, "transcribe", page, line_no=1, values={"day": day, "temp": 5}, written_by="JD", written_on=dt.date.fromisoformat(day), comment=None)
        with w.auth.request(w.author) as (db, st):
            rv = w.paper.get(db, st.principal, page)["page"]["row_version"]
            w.paper.hand_over(db, st.principal, page, row_version=rv)
        signed(w, w.qa, w.paper, "check", page, row_version=rv + 1, password=PW, code=None)


@requires_pg
def test_04_conversion(w):
    today = dt.date.today()
    data = {"paper_book_ref": "", "last_paper_page": 1, "last_paper_on": today, "reason": "Tablets are in the store", "evidence": "Both pages compared line by line"}
    c = call(w, w.author, w.fmt, "propose_conversion", w.book, data)
    with pytest.raises(Invalid):  # page 2 is already in the book
        signed(w, w.qa, w.fmt, "decide_conversion", c["id"], accept=True, note=None, signature=SIG)
    signed(w, w.qa, w.fmt, "decide_conversion", c["id"], accept=False, note="The last paper page is 2", signature=SIG)
    c = call(w, w.author, w.fmt, "propose_conversion", w.book, {**data, "last_paper_page": 2})
    with pytest.raises(Exception) as e:
        signed(w, w.author, w.fmt, "decide_conversion", c["id"], accept=True, note=None, signature=SIG)
    assert e.type.__name__ in ("Forbidden", "SegregationOfDuties")
    signed(w, w.qa, w.fmt, "decide_conversion", c["id"], accept=True, note=None, signature=SIG)
    call(w, w.author, w.lb, "add_entry", w.book, values={"day": today.isoformat(), "temp": 6, "remark": "first electronic line"}, comment=None)
    with pytest.raises(Invalid):
        upload(w, 3, b"x")
    assert call(w, w.author, w.fmt, "keeping", w.book)["conversions"][0]["first_electronic_page"] == 3


@requires_pg
def test_05_rename_while_the_book_is_open(w):
    content = {"legal_name": "Renamed Pharma PLC"}
    with w.auth.request(w.admin) as (db, st):
        c = w.conf.propose(db, st.principal, "company", "company", {"content": content, "reason": "Certificate", "impact": "All pages made from now on"})
    signed(w, w.admin, w.conf, "submit", c["id"], row_version=1, signature=SIG)
    signed(w, w.crev, w.conf, "decide", c["id"], accept=True, note=None, signature=SIG)
    signed(w, w.chead, w.conf, "decide", c["id"], accept=True, note=None, signature=SIG)
    call(w, w.chead, w.conf, "activate", c["id"], "Seen on the certificate")
    call(w, w.author, w.lb, "add_entry", w.book, values={"day": dt.date.today().isoformat(), "temp": 6, "remark": "after the rename"}, comment=None)
    with w.auth.request(w.author) as (db, st):
        assert [x["identity"]["company"]["legal_name"] for x in db.all("identity_periods", logbook_id=w.book)] == ["Renamed Pharma PLC"]
        assert db.one("get_logbook", logbook_id=w.book)["identity"]["company"]["legal_name"] == "Demo Company Alpha (test)"
    name, pdf = call(w, w.author, w.fmt, "print_book", w.book)
    assert len(pikepdf.open(io.BytesIO(pdf)).pages) == 3  # instructions, the lines before the rename, the line after it


@requires_pg
def test_06_a_new_version_of_the_procedure_asks_about_the_format(w):
    with w.auth.request(w.author) as (db, st):
        v = w.docs.new_version(db, st.principal, w.sop, change_summary="Two readings a day")
    make_effective(w, v["id"] if "id" in v else v["version_id"])
    rows = call(w, w.approver, w.fmt, "reviews", open_only=True)
    assert len(rows) == 1 and rows[0]["subject"] == str(w.t1) and rows[0]["version_no"] == 2
    call(w, w.approver, w.fmt, "decide_review", rows[0]["id"], status="revise", note="A second reading needs a column", row_version=1)
    with w.auth.request(w.author) as (db, st):
        assert db.one("get_template", template_id=w.t1)["format_no"].endswith("/F-1.1")  # nothing changed by itself
        n = w.lb.new_template_version(db, st.principal, w.t1)
    with pytest.raises(Conflict):
        call(w, w.author, w.lb, "new_template_version", w.t1)
    with pytest.raises(Invalid) as e:
        approve(w, n["id"])
    assert e.value.code == "change_reason_needed"
    call(w, w.author, w.lb, "update_template", n["id"], name="Cold room log", purpose="Daily", columns=COLS, verify_all=False, row_version=1, reason="Second reading a day")
    approve(w, n["id"])
    with w.auth.request(w.author) as (db, st):
        new = db.one("get_template", template_id=n["id"])
        assert new["format_no"].endswith("/F-1.2") and new["layout"]["signature_areas"] and new["governing_version"] == 2
        assert db.one("get_logbook", logbook_id=w.book)["format_no"].endswith("/F-1.1")  # the open book keeps its format


@requires_pg
def test_07_volumes(w):
    with w.auth.request(w.author) as (db, st):
        rv = db.one("get_logbook", logbook_id=w.book)["row_version"]
    with pytest.raises(Invalid):
        call(w, w.author, w.lb, "open", template_code="COLD-1", title="Cold room 2", department_id=None, location=None, continues_id=w.book)
    call(w, w.author, w.lb, "close", w.book, row_version=rv, reason="Book is full")
    b = call(w, w.author, w.lb, "open", template_code="COLD-1", title="Cold room 2", department_id=None, location=None, continues_id=w.book)
    with w.auth.request(w.author) as (db, st):
        assert db.one("get_logbook", logbook_id=b["id"])["book_no"] == 2


@requires_pg
def test_08_one_person_no_longer_changes_the_name_on_prints(w):
    """After an approved identity the old layout screen sets the footer only, and prints follow the identity."""
    from app.services.output import OutputService
    out = OutputService(w.files)
    with w.auth.request(w.admin) as (db, st):
        row = out.get_layout(db, st.principal)
        assert row["controlled"] and row["display_name"] == "Renamed Pharma PLC"
        with pytest.raises(Conflict):
            out.update_layout(db, st.principal, display_name="Another name", address=row["address"], footer_text="", row_version=row["row_version"], reason="Quick change")
    with w.auth.request(w.admin) as (db, st):
        out.update_layout(db, st.principal, display_name=row["display_name"], address=row["address"], footer_text="Form 7", row_version=row["row_version"], reason="Footer")
        now = out.layout(db)
        assert (now.display_name, now.footer_text) == ("Renamed Pharma PLC", "Form 7")
        # Issued before the company approved an identity: it prints as it did then.
        old = db.one("get_version", version_id=w.sop_version)
        assert "Demo Company Alpha" in repr(out.layout(db, old))
