"""PDF and Word output (read back from the files), the print record, training
certificates, the 'waiting for you' tasks and the scheduled worker, against a
real PostgreSQL."""

from __future__ import annotations

import base64
import datetime as dt
import hashlib
import io
import os

import pytest

from app.core.config import Settings
from app.db.base import Context
from app.domain.errors import Conflict, Forbidden
from app.output import pdfa
from app.security import passwords
from app.security.tokens import SecretBox
from app.services.admin import ModuleService, RoleService, SignatureService, UserService
from app.services.audit_files import AuditService
from app.services.auth import AuthService
from app.services.common import Pending
from app.services.documents import DocumentService
from app.services.output import OutputService
from app.services.tasks import TaskService
from app.services.training import TrainingService
from app import worker
from tests.pgutil import migrate, requires_pg
from tests.pgwire import WireTxFactory
from tests.test_services import make_tx
from tests.test_training_library import PW, first_sign_in, person, step, switch_on

pypdf = pytest.importorskip("pypdf")
pytestmark = requires_pg
DB = "ardva_outputtest"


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
    x.training = TrainingService(x.auth, x.sig)
    x.docs.on_effective.append(x.training.on_version_effective)
    x.users, x.roles = UserService(), RoleService()
    x.users.on_role_added.append(x.training.sync_user)
    x.output, x.tasks, x.audit = OutputService(), TaskService(), AuditService()
    temp = passwords.temporary_password()
    with WireTxFactory(DB, "ardva_platform")(Context()) as db:
        x.tenant = db.sql("SELECT core.provision_tenant('ALPHA', 'Demo Company Alpha (test)', 'cloud', 'pharma', "
                          "'Africa/Nairobi', true, 'admin.alpha', 'Alpha Admin', 'a@alpha.test', $1, 'Test Staff') AS t",
                          passwords.hash_password(temp))[0]["t"]
    with WireTxFactory(DB, "postgres")(Context(tenant_id=x.tenant, actor="Test harness", reason="Set-up")) as db:
        db.sql("UPDATE core.tenant_setting SET mfa_required = false")
    x.admin = first_sign_in(x, "admin.alpha", temp)
    switch_on(x, "documents")
    switch_on(x, "training")
    with x.auth.request(x.admin) as (db, st):
        x.roles.create(db, st.principal, code="operator", name="Production operator", description="", permissions=["files.upload"])
    x.author, _ = person(x, "author.one", "Author One", ["doc_author"])
    x.reviewer, _ = person(x, "reviewer.one", "Reviewer One", ["doc_reviewer"])
    x.approver, _ = person(x, "approver.one", "Approver One", ["doc_approver"])
    x.qa, _ = person(x, "qa.one", "QA One", ["doc_qa_release", "doc_controller", "training_coordinator"])
    x.operator, x.operator_id = person(x, "operator.one", "Operator One", ["operator", "doc_reader"])
    return x


def text_of(pdf: bytes) -> list[str]:
    return [page.extract_text() for page in pypdf.PdfReader(io.BytesIO(pdf)).pages]


def test_01_tasks_follow_the_workflow(w):
    with w.auth.request(w.author) as (db, st):
        made = w.docs.create(db, st.principal, title="Line clearance", doc_type="sop", department_id=None,
                             review_period_months=24, body="# Purpose\nClear the line.\n- Remove all materials",
                             change_summary="First issue", file_id=None)
        w.doc, w.v1 = made["id"], made["version_id"]
        assert [t["number"] for t in w.tasks.for_user(db, st.principal)["drafts"]] == ["SOP-0001"]
    step(w, w.author, w.v1, "submit")
    with w.auth.request(w.reviewer) as (db, st):
        assert [t["status"] for t in w.tasks.for_user(db, st.principal)["documents_to_sign"]] == ["in_review"]
    with w.auth.request(w.approver) as (db, st):
        assert w.tasks.for_user(db, st.principal)["documents_to_sign"] == [], "not the approver's turn yet"
    step(w, w.reviewer, w.v1, "review")
    with w.auth.request(w.reviewer) as (db, st):
        assert w.tasks.for_user(db, st.principal)["documents_to_sign"] == []
    with w.auth.request(w.approver) as (db, st):
        assert len(w.tasks.for_user(db, st.principal)["documents_to_sign"]) == 1
    step(w, w.approver, w.v1, "approve")


def test_02_draft_pdf_and_word(w):
    with w.auth.request(w.author) as (db, st):
        name, pdf = w.output.version_pdf(db, st.principal, w.v1)
        with pytest.raises(Conflict):
            w.output.version_docx(db, st.principal, w.v1)
    pages = text_of(pdf)
    assert name.endswith("-draft.pdf") and "DRAFT - NOT FOR USE" in pages[0]
    assert "Demo Company Alpha (test)" in pages[0] and "SOP-0001" in pages[0] and "Page 1 of 1" in pages[0]
    assert "Prepared by" in pages[-1] and "Reviewed by" in pages[-1] and "Approved by" in pages[-1]
    with pytest.raises(Forbidden):
        with w.auth.request(w.operator) as (db, st):
            w.output.version_pdf(db, st.principal, w.v1)


def test_03_released_with_a_future_date_then_the_worker_activates_it(w):
    step(w, w.qa, w.v1, "release", effective_from=dt.date.today() + dt.timedelta(days=3))
    with WireTxFactory(DB, "postgres")(Context(tenant_id=w.tenant, actor="Test harness", reason="Date arrives")) as db:
        db.sql("UPDATE docs.document_version SET effective_from = current_date WHERE id = $1", str(w.v1))
    result = worker.run_once(w.worker_tx, w.docs)
    assert result == {"companies": 1, "activated": 1, "pages_read": 0, "kpi_saved": 0, "sent": 0, "failed": 0, "assigned": 0, "escalated": 0}
    assert worker.run_once(w.worker_tx, w.docs)["activated"] == 0, "the worker does each activation once"
    with w.auth.request(w.qa) as (db, st):
        detail = w.docs.get(db, st.principal, w.doc)
    assert detail["versions"][0]["status"] == "effective"
    with w.auth.request(w.admin) as (db, st):
        events = w.audit.search(db, st.principal, table_name="docs.document_version", record_id=str(w.v1))
    assert any(e["actor"] == "System (effective-date activation)" for e in events)


def test_04_controlled_and_uncontrolled_prints_are_recorded(w):
    with w.auth.request(w.admin) as (db, st):
        lay = w.output.get_layout(db, st.principal)
        w.output.update_layout(db, st.principal, display_name="Demo Company Alpha", address="Plot 1, Industrial Area",
                               footer_text="Form DOC-01 rev 1", row_version=lay["row_version"], reason="Company header")
    with w.auth.request(w.qa) as (db, st):
        copy = w.docs.issue_copy(db, st.principal, w.v1, holder="Packing line 2", location=None)
        _, controlled = w.output.version_pdf(db, st.principal, w.v1, copy_id=copy["id"])
    page = text_of(controlled)[0]
    assert "CONTROLLED COPY No. 1 - holder: Packing line 2" in page
    assert "Demo Company Alpha" in page and "Form DOC-01 rev 1" in page and "Effective" in page
    with w.auth.request(w.operator) as (db, st):
        name, plain = w.output.version_pdf(db, st.principal, w.v1)
        with pytest.raises(Forbidden):
            w.output.version_pdf(db, st.principal, w.v1, copy_id=copy["id"])
    assert "UNCONTROLLED WHEN PRINTED" in text_of(plain)[0] and name.endswith("-uncontrolled.pdf")
    with w.auth.request(w.admin) as (db, st):
        printed = w.audit.search(db, st.principal, action="DOCUMENT_PRINTED")
    kinds = sorted(e["changes"]["kind"] for e in printed)
    assert kinds == ["controlled", "draft", "uncontrolled"]
    assert {e["changes"]["format"] for e in printed} == {"PDF/A-2b"}
    recorded = {e["changes"]["sha256"] for e in printed}
    assert hashlib.sha256(controlled).hexdigest() in recorded and hashlib.sha256(plain).hexdigest() in recorded, \
        "the audit trail holds the checksum of every print, so a paper copy can be traced to its print"
    assert pdfa.check(controlled) == [] and pdfa.check(plain) == []


def test_05_training_certificate(w):
    with w.auth.request(w.admin) as (db, st):
        operator_role = next(r for r in w.roles.list(db, st.principal) if r["code"] == "operator")
    with w.auth.request(w.qa) as (db, st):
        c = w.training.create_curriculum(db, st.principal, code="PRD", name="Production", description="", due_days=7)
        w.training.add_role(db, st.principal, c["id"], operator_role["id"])
        assert w.training.add_document(db, st.principal, c["id"], w.doc) == 1
    with w.auth.request(w.operator) as (db, st):
        tasks = w.tasks.for_user(db, st.principal)
        assert [t["number"] for t in tasks["training"]] == ["SOP-0001"] and tasks["total"] == 1
        a = tasks["training"][0]
        with pytest.raises(Conflict):
            w.output.certificate(db, st.principal, a["id"])
    pending = Pending()
    with w.auth.request(w.operator) as (db, st):
        w.training.complete(db, st, a["id"], row_version=a["row_version"], answers={}, password=PW, code=None,
                            pending=pending)
    pending.raise_if_any()
    with w.auth.request(w.operator) as (db, st):
        name, pdf = w.output.certificate(db, st.principal, a["id"])
    text = text_of(pdf)[0]
    assert "Training record" in text and "Operator One (operator.one)" in text
    assert "Read and understood by Operator One (operator.one)" in text


def test_06_layout_change_needs_settings_permission(w):
    with pytest.raises(Forbidden):
        with w.auth.request(w.qa) as (db, st):
            lay = w.output.get_layout(db, st.principal)
            w.output.update_layout(db, st.principal, display_name="X Y", address="", footer_text="",
                                   row_version=lay["row_version"], reason="Try")
