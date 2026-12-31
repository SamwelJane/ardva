"""Paper logbook pages end to end against a real PostgreSQL: upload the scan,
the worker reads it, a transcriber types the lines, a second person returns
the page or signs it checked; paper and electronic entries in one logbook."""

from __future__ import annotations

import base64
import datetime as dt
import io
import os
import shutil
import tempfile

import pytest

from app import worker
from app.core.config import Settings
from app.db.base import Context
from app.domain.errors import Conflict, Invalid, SegregationOfDuties
from app.security import passwords
from app.security.tokens import SecretBox
from app.services.admin import ModuleService, RoleService, SignatureService, UserService
from app.services.audit_files import FileService, LocalStorage
from app.services.auth import AuthService
from app.services.common import Pending
from app.services.documents import DocumentService
from app.services.logbooks import LogbookService
from app.services.paper import PaperPageService
from app.services.tasks import TaskService
from tests.pgutil import migrate, requires_pg
from tests.pgwire import WireTxFactory
from tests.test_services import make_tx
from tests.test_training_library import PW, first_sign_in, person, switch_on

pytestmark = requires_pg
DB = "ardva_papertest"
COLUMNS = [{"key": "date", "label": "Date", "type": "date", "required": True},
           {"key": "start_time", "label": "Start time", "type": "time"},
           {"key": "end_time", "label": "End time", "type": "time"},
           {"key": "temp", "label": "Temperature", "type": "number", "unit": "°C", "min": 2, "max": 8},
           {"key": "total", "label": "Total", "type": "calc", "unit": "min",
            "calc": {"op": "duration", "from": "start_time", "to": "end_time"}}]


def page_image(rows) -> bytes:
    from PIL import Image, ImageDraw, ImageFont

    font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 28)
    im = Image.new("L", (1500, 120 + 70 * len(rows)), 255)
    d = ImageDraw.Draw(im)
    xs = (40, 300, 560, 820, 1100)
    for x, t in zip(xs, ("Date", "Start", "End", "Temperature", "Initials")):
        d.text((x, 40), t, font=font, fill=0)
    for r, row in enumerate(rows):
        for x, t in zip(xs, row):
            d.text((x, 120 + r * 70), t, font=font, fill=0)
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


class FakeReader:
    engine = "test reader 1.0"

    def __init__(self, tsv: str = "") -> None:
        self.tsv = tsv

    def read(self, data: bytes, content_type: str) -> str:
        return self.tsv


class W:
    pass


@pytest.fixture(scope="module")
def w():
    migrate(DB)
    x = W()
    settings = Settings(secret_box_key=base64.b64encode(os.urandom(32)).decode(),
                        badge_pepper=base64.b64encode(os.urandom(32)).decode())
    x.tx = make_tx("ardva_app", DB)
    x.worker_tx = WireTxFactory(DB, "ardva_worker")
    x.auth = AuthService(x.tx, SecretBox(settings.secret_box_key), settings)
    x.sig = SignatureService()
    x.modules = ModuleService(x.auth, x.sig)
    x.docs = DocumentService(x.auth, x.sig)
    x.logs = LogbookService(x.auth, x.sig)
    x.dir = tempfile.mkdtemp(prefix="ardva-files-")
    x.storage = LocalStorage(x.dir)
    x.files = FileService(x.storage, 10 * 1024 * 1024)
    x.paper = PaperPageService(x.auth, x.sig, x.files)
    x.tasks = TaskService()
    x.users, x.roles = UserService(), RoleService()
    temp = passwords.temporary_password()
    with WireTxFactory(DB, "ardva_platform")(Context()) as db:
        x.tenant = db.sql("SELECT core.provision_tenant('ALPHA', 'Demo Company Alpha (test)', 'cloud', 'pharma', "
                          "'Africa/Nairobi', true, 'admin.alpha', 'Alpha Admin', 'a@alpha.test', $1, 'Test Staff') AS t",
                          passwords.hash_password(temp))[0]["t"]
    with WireTxFactory(DB, "postgres")(Context(tenant_id=x.tenant, actor="Test harness", reason="Set-up")) as db:
        db.sql("UPDATE core.tenant_setting SET mfa_required = false")
    x.admin = first_sign_in(x, "admin.alpha", temp)
    switch_on(x, "documents")
    x.designer, _ = person(x, "designer.one", "Designer One", ["logbook_designer"])
    x.approver, _ = person(x, "approver.one", "Approver One", ["logbook_approver", "logbook_user"])
    x.scribe, x.scribe_id = person(x, "scribe.one", "Scribe One", ["logbook_transcriber", "logbook_verifier"])
    x.checker, _ = person(x, "checker.one", "Checker One", ["logbook_verifier"])
    with x.auth.request(x.designer) as (db, st):
        t = x.logs.create_template(db, st.principal, code="COLD", name="Cold room log", purpose="Daily readings",
                                   columns=COLUMNS, verify_all=False)
    pending = Pending()
    with x.auth.request(x.approver) as (db, st):
        x.logs.approve_template(db, st, t["id"], row_version=t["row_version"], comment=None, password=PW, code=None,
                                pending=pending)
    pending.raise_if_any()
    with x.auth.request(x.approver) as (db, st):
        x.lb = x.logs.open(db, st.principal, template_code="COLD", title="Cold room 1 (paper series 2026)",
                           department_id=None, location=None, header_values={})["id"]
    yield x
    shutil.rmtree(x.dir, ignore_errors=True)


def test_01_only_images_of_pages_are_taken(w):
    with w.auth.request(w.scribe) as (db, st):
        with pytest.raises(Invalid):
            w.paper.upload(db, st, w.lb, book_ref="Book 1", page_no=1, data=b"%PDF", name="p1.pdf",
                           content_type="application/pdf")


@pytest.mark.skipif(shutil.which("tesseract") is None, reason="Tesseract is not installed here")
def test_02_upload_and_the_worker_reads_the_page(w):
    image = page_image([("02/01/2026", "08:15", "10:45", "4.2", "JK"), ("03/01/2026", "22:15", "01:45", "9.1", "AM")])
    with w.auth.request(w.scribe) as (db, st):
        up = w.paper.upload(db, st, w.lb, book_ref="Book 1", page_no=1, data=image, name="book1-p1.png",
                            content_type="image/png")
    w.page = up["id"]
    from app.reading.tesseract import TesseractReader

    done = worker.run_once(w.worker_tx, w.docs, w.paper, w.storage, TesseractReader())
    assert done["pages_read"] == 1
    with w.auth.request(w.scribe) as (db, st):
        got = w.paper.get(db, st.principal, w.page)
        tasks = w.tasks.for_user(db, st.principal)
    assert got["page"]["status"] == "read" and got["page"]["read_engine"].startswith("tesseract")
    assert [line["proposed"] for line in got["lines"]] == [
        {"date": "2026-01-02", "start_time": "08:15", "end_time": "10:45", "temp": 4.2, "_written_by": "JK"},
        {"date": "2026-01-03", "start_time": "22:15", "end_time": "01:45", "temp": 9.1, "_written_by": "AM"}]
    assert [p["page_no"] for p in tasks["pages_to_transcribe"]] == [1]
    assert worker.run_once(w.worker_tx, w.docs, w.paper, w.storage, TesseractReader())["pages_read"] == 0


@pytest.mark.skipif(shutil.which("tesseract") is None, reason="Tesseract is not installed here")
def test_03_transcription_return_and_signed_check(w):
    with w.auth.request(w.scribe) as (db, st):
        first = w.paper.transcribe(db, st.principal, w.page, line_no=1, written_by="JK", written_on=dt.date(2026, 1, 2),
                                   comment=None, values={"date": "2026-01-02", "start_time": "08:15", "end_time": "10:45",
                                                         "temp": 4.2})
        with pytest.raises(Invalid):  # 9.1 is outside 2-8: the comment written on the page is copied
            w.paper.transcribe(db, st.principal, w.page, line_no=2, written_by="AM", written_on=dt.date(2026, 1, 3),
                               comment=None, values={"date": "2026-01-03", "start_time": "22:15", "end_time": "01:45",
                                                     "temp": 9.1})
    with w.auth.request(w.approver) as (db, st):  # an electronic entry between the paper lines
        w.logs.add_entry(db, st.principal, w.lb, values={"date": "2026-12-30", "temp": 5.0}, comment=None)
    with w.auth.request(w.scribe) as (db, st):
        page = w.paper.get(db, st.principal, w.page)["page"]
        w.paper.hand_over(db, st.principal, w.page, row_version=page["row_version"])
    with w.auth.request(w.checker) as (db, st):
        assert [p["page_no"] for p in w.tasks.for_user(db, st.principal)["pages_to_check"]] == [1]
        assert all(e["source"] == "electronic" for e in w.tasks.for_user(db, st.principal)["entries_to_verify"]), \
            "paper lines are checked with their page, not one by one"
        page = w.paper.get(db, st.principal, w.page)["page"]
        w.paper.return_page(db, st.principal, w.page, row_version=page["row_version"], reason="Line 2 is missing")
    with w.auth.request(w.scribe) as (db, st):
        back = w.paper.get(db, st.principal, w.page)
        assert back["page"]["returned_reason"] == "Line 2 is missing"
        w.paper.transcribe(db, st.principal, w.page, line_no=2, written_by="AM", written_on=dt.date(2026, 1, 3),
                           comment="Page says: door left open, QA told",
                           values={"date": "2026-01-03", "start_time": "22:15", "end_time": "01:45", "temp": 9.1})
        w.paper.hand_over(db, st.principal, w.page, row_version=back["page"]["row_version"])
    with pytest.raises(SegregationOfDuties):
        with w.auth.request(w.scribe) as (db, st):
            page = w.paper.get(db, st.principal, w.page)["page"]
            w.paper.check(db, st, w.page, row_version=page["row_version"], password=PW, code=None, pending=Pending())
    pending = Pending()
    with w.auth.request(w.checker) as (db, st):
        page = w.paper.get(db, st.principal, w.page)["page"]
        out = w.paper.check(db, st, w.page, row_version=page["row_version"], password=PW, code=None, pending=pending)
    pending.raise_if_any()
    assert out["entries_verified"] == 2
    with w.auth.request(w.checker) as (db, st):
        entries = w.logs.get(db, st.principal, w.lb)["entries"]
    assert [(e["seq_no"], e["source"], e["paper_line"], e["status"]) for e in entries] == [
        (1, "paper", 1, "verified"), (2, "electronic", None, "recorded"), (3, "paper", 2, "verified")]
    assert entries[2]["values"]["total"] == 210 and entries[2]["written_by"] == "AM" and entries[0]["page_no"] == 1
    assert first["status"] == "awaiting_verification"


@pytest.mark.skipif(shutil.which("tesseract") is None, reason="Tesseract is not installed here")
def test_04_a_mistake_found_later_is_corrected_and_verified_alone(w):
    with w.auth.request(w.scribe) as (db, st):
        entry = next(e for e in w.paper.get(db, st.principal, w.page)["entries"] if e["paper_line"] == 1)
        with pytest.raises(Conflict):  # the checked page takes no new lines
            w.paper.transcribe(db, st.principal, w.page, line_no=3, written_by="JK", written_on=None, comment=None,
                               values={"date": "2026-01-04"})
        fix = w.paper.transcribe(db, st.principal, w.page, line_no=1, written_by="JK", written_on=dt.date(2026, 1, 2),
                                 comment=None, corrects_id=entry["id"], correction_reason="The page says 4.7, not 4.2",
                                 values={"date": "2026-01-02", "start_time": "08:15", "end_time": "10:45", "temp": 4.7})
    pending = Pending()
    with w.auth.request(w.checker) as (db, st):
        waiting = w.tasks.for_user(db, st.principal)["entries_to_verify"]
        assert [e["seq_no"] for e in waiting] == [fix["seq_no"]]
        e = next(x for x in w.logs.get(db, st.principal, w.lb)["entries"] if x["seq_no"] == fix["seq_no"])
        w.logs.verify_entry(db, st, e["id"], row_version=e["row_version"], password=PW, code=None, pending=pending)
    pending.raise_if_any()


def test_05_a_reading_problem_is_recorded_and_never_blocks_the_page(w):
    with w.auth.request(w.scribe) as (db, st):
        up = w.paper.upload(db, st, w.lb, book_ref="Book 1", page_no=2, data=b"\x89PNG not really", name="p2.png",
                            content_type="image/png")
        bad = w.paper.upload(db, st, w.lb, book_ref="Book 1", page_no=3, data=b"\x89PNG page three", name="p3.png",
                             content_type="image/png")
        meta = db.one("get_file", file_id=w.paper.get(db, st.principal, bad["id"])["page"]["file_id"])
    w.storage.put(meta["storage_key"], b"tampered")  # the stored image no longer matches its checksum
    worker.run_once(w.worker_tx, w.docs, w.paper, w.storage, FakeReader("garbage"))
    with w.auth.request(w.scribe) as (db, st):
        p2 = w.paper.get(db, st.principal, up["id"])
        p3 = w.paper.get(db, st.principal, bad["id"])["page"]
        with pytest.raises(Invalid):
            w.paper.hand_over(db, st.principal, up["id"], row_version=p2["page"]["row_version"])
        w.paper.hand_over(db, st.principal, up["id"], row_version=p2["page"]["row_version"], blank=True)
    assert p2["page"]["status"] == "read" and p2["lines"] == [] and p2["page"]["read_error"] is None
    assert p3["status"] == "read" and "checksum" in p3["read_error"]
    with w.auth.request(w.approver) as (db, st):
        lb = w.logs.get(db, st.principal, w.lb)["logbook"]
        with pytest.raises(Conflict) as e:
            w.logs.close(db, st.principal, w.lb, row_version=lb["row_version"], reason="Series complete")
    assert e.value.code == "pages_open"
