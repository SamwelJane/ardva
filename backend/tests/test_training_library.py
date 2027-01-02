"""Training from SOPs and the standard logbook library, end to end against a
real PostgreSQL: curricula, assignments when a version becomes effective or a
role is added, the assessment, the read-and-understood signature, the matrix,
and importing a library logbook with its header fields."""

from __future__ import annotations

import base64
import datetime as dt
import os

import pytest

from app.core.config import Settings
from app.db.base import Context
from app.domain.errors import Conflict, Invalid, SignatureFailed
from app.security import passwords
from app.security.tokens import SecretBox
from app.services.admin import ModuleService, RoleService, SignatureService, UserService
from app.services.auth import AuthService
from app.services.common import Pending, RequestMeta
from app.services.documents import DocumentService
from app.services.logbooks import LogbookService
from app.services.training import TrainingService
from tests.pgutil import migrate, requires_pg
from tests.pgwire import WireTxFactory
from tests.test_services import make_tx

pytestmark = requires_pg
DB = "ardva_trainingtest"
META = RequestMeta(ip="10.0.0.7", user_agent="pytest")
PW = "granite-meadow-falcon-58"


class W:
    pass


def first_sign_in(x, username, temporary, company="ALPHA"):
    result = x.auth.sign_in(company, username, temporary, META)
    pending = Pending()
    with x.auth.request(result.token, stages=("change_password",)) as (db, st):
        x.auth.change_password(db, st, temporary, PW, pending)
    pending.raise_if_any()
    return result.token


def person(x, username, full_name, role_codes):
    with x.auth.request(x.admin) as (db, st):
        roles = {r["code"]: r["id"] for r in x.roles.list(db, st.principal)}
        made = x.users.create(db, st.principal, username=username, full_name=full_name, email=None, job_title=None,
                              department_id=None, role_ids=[roles[c] for c in role_codes])
    return first_sign_in(x, username, made["temporary_password"]), made["id"]


def switch_on(x, code):
    pending = Pending()
    with x.auth.request(x.admin) as (db, st):
        m = next(m for m in x.modules.list(db, st.principal) if m["code"] == code)
        out = x.modules.set(db, st, code, enabled=True, row_version=m["row_version"], reason=f"{code} validated",
                            password=PW, totp_code=None, pending=pending)
    pending.raise_if_any()
    return out


def step(x, token, version_id, action, effective_from=None):
    pending = Pending()
    with x.auth.request(token) as (db, st):
        v = x.docs.version(db, st.principal, version_id)
        x.docs.transition(db, st, version_id, action, row_version=v["row_version"], comment=None, password=PW,
                          code=None, effective_from=effective_from, pending=pending)
    pending.raise_if_any()


def make_effective(x, version_id):
    step(x, x.author, version_id, "submit")
    step(x, x.reviewer, version_id, "review")
    step(x, x.approver, version_id, "approve")
    step(x, x.qa, version_id, "release")


@pytest.fixture(scope="module")
def w():
    migrate(DB)
    x = W()
    settings = Settings(secret_box_key=base64.b64encode(os.urandom(32)).decode(),
                        badge_pepper=base64.b64encode(os.urandom(32)).decode())
    x.tx = make_tx("ardva_app", DB)
    x.auth = AuthService(x.tx, SecretBox(settings.secret_box_key), settings)
    x.sig = SignatureService()
    x.modules = ModuleService(x.auth, x.sig)
    x.docs = DocumentService(x.auth, x.sig)
    x.logs = LogbookService(x.auth, x.sig)
    x.training = TrainingService(x.auth, x.sig)
    x.users, x.roles = UserService(), RoleService()
    x.docs.on_effective.append(x.training.on_version_effective)
    x.users.on_role_added.append(x.training.sync_user)
    temp = passwords.temporary_password()
    with WireTxFactory(DB, "ardva_platform")(Context()) as db:
        x.tenant = db.sql("SELECT core.provision_tenant('ALPHA', 'Demo Company Alpha (test)', 'cloud', 'pharma', "
                          "'Africa/Nairobi', true, 'admin.alpha', 'Alpha Admin', 'a@alpha.test', $1, 'Test Staff') AS t",
                          passwords.hash_password(temp))[0]["t"]
    with WireTxFactory(DB, "postgres")(Context(tenant_id=x.tenant, actor="Test harness", reason="Set-up")) as db:
        db.sql("UPDATE core.tenant_setting SET mfa_required = false")
    x.admin = first_sign_in(x, "admin.alpha", temp)
    return x


def test_01_modules_and_people(w):
    switch_on(w, "documents")
    assert switch_on(w, "training")["roles_added"] == 8
    with w.auth.request(w.admin) as (db, st):
        w.roles.create(db, st.principal, code="operator", name="Production operator", description="",
                       permissions=["files.upload"])
    w.author, _ = person(w, "author.one", "Author One", ["doc_author", "assessment_author", "logbook_designer"])
    w.reviewer, _ = person(w, "reviewer.one", "Reviewer One", ["doc_reviewer"])
    w.approver, _ = person(w, "approver.one", "Approver One", ["doc_approver", "logbook_approver", "logbook_user"])
    w.qa, _ = person(w, "qa.one", "QA One", ["doc_qa_release"])
    w.coord, _ = person(w, "coord.one", "Coordinator One", ["training_coordinator"])
    w.operator, w.operator_id = person(w, "operator.one", "Operator One", ["operator"])


def test_02_assessment_written_with_the_draft(w):
    with w.auth.request(w.author) as (db, st):
        made = w.docs.create(db, st.principal, title="Gowning for grade C areas", doc_type="sop", department_id=None,
                             review_period_months=24, body="1. Wash hands. 2. Put on the coverall.",
                             change_summary="First issue", file_id=None)
        w.doc, w.v1 = made["id"], made["version_id"]
        with pytest.raises(Invalid):
            w.training.add_question(db, st.principal, w.v1, text="When do you wash hands?", options=["First", "First"],
                                    correct=0)
        w.q1 = w.training.add_question(db, st.principal, w.v1, text="What do you do first?",
                                       options=["Put on the coverall", "Wash hands", "Enter the room"], correct=1)
        w.q2 = w.training.add_question(db, st.principal, w.v1, text="Which area is this SOP for?",
                                       options=["Grade A", "Grade C", "Office"], correct=1)
    make_effective(w, w.v1)
    with w.auth.request(w.operator) as (db, st):
        assert w.training.mine(db, st.principal) == [], "nobody is assigned before a curriculum links them"


def test_03_curriculum_assigns_the_effective_version(w):
    with w.auth.request(w.admin) as (db, st):
        operator_role = next(r for r in w.roles.list(db, st.principal) if r["code"] == "operator")
    with w.auth.request(w.coord) as (db, st):
        c = w.training.create_curriculum(db, st.principal, code="prd-ops", name="Production operators",
                                         description="Grade C production", due_days=10)
        w.curriculum = c["id"]
        assert w.training.add_role(db, st.principal, w.curriculum, operator_role["id"]) == 0
        assert w.training.add_document(db, st.principal, w.curriculum, w.doc) == 1
    with w.auth.request(w.operator) as (db, st):
        mine = w.training.mine(db, st.principal)
    assert len(mine) == 1 and mine[0]["number"] == "SOP-0001" and mine[0]["questions"] == 2
    assert mine[0]["due_date"] == dt.date.today() + dt.timedelta(days=10)
    w.assignment = mine[0]


def test_04_assessment_then_read_and_understood(w):
    with w.auth.request(w.operator) as (db, st):
        opened = w.training.open(db, st.principal, w.assignment["id"])
    assert all("correct" not in q for q in opened["questions"]), "the answers are never sent to the trainee"
    right = {str(w.q1): 1, str(w.q2): 1}
    pending = Pending()
    with w.auth.request(w.operator) as (db, st):
        w.training.complete(db, st, w.assignment["id"], row_version=w.assignment["row_version"],
                            answers={str(w.q1): 0, str(w.q2): 1}, password=PW, code=None, pending=pending)
    assert isinstance(pending.error, Invalid) and pending.error.code == "assessment_failed"
    assert pending.error.details["score"] == 50.0
    with pytest.raises(SignatureFailed):
        pending = Pending()
        with w.auth.request(w.operator) as (db, st):
            w.training.complete(db, st, w.assignment["id"], row_version=w.assignment["row_version"], answers=right,
                                password="wrong", code=None, pending=pending)
        pending.raise_if_any()
    pending = Pending()
    with w.auth.request(w.operator) as (db, st):
        out = w.training.complete(db, st, w.assignment["id"], row_version=w.assignment["row_version"], answers=right,
                                  password=PW, code=None, pending=pending)
    pending.raise_if_any()
    assert out["score"] == 100.0 and out["signature"]["signer_name"] == "Operator One"
    with w.auth.request(w.operator) as (db, st):
        done = w.training.mine(db, st.principal, include_done=True)
    assert done[0]["status"] == "completed"


def test_05_new_version_retrains_and_new_holders_are_assigned(w):
    with w.auth.request(w.author) as (db, st):
        w.v2 = w.docs.new_version(db, st.principal, w.doc, change_summary="Face mask added")["id"]
    make_effective(w, w.v2)
    with w.auth.request(w.operator) as (db, st):
        mine = w.training.mine(db, st.principal)
    assert [(m["version_no"], m["questions"]) for m in mine] == [(2, 0)]
    pending = Pending()
    with w.auth.request(w.operator) as (db, st):
        w.training.complete(db, st, mine[0]["id"], row_version=mine[0]["row_version"], answers={}, password=PW,
                            code=None, pending=pending)
    pending.raise_if_any()

    new_token, _ = person(w, "operator.two", "Operator Two", ["operator"])
    with w.auth.request(new_token) as (db, st):
        assigned = w.training.mine(db, st.principal)
    assert [(a["number"], a["version_no"]) for a in assigned] == [("SOP-0001", 2)], "only the effective version"


def test_06_matrix_manual_assignment_and_cancel(w):
    with w.auth.request(w.coord) as (db, st):
        matrix = w.training.matrix(db, st.principal)
        with pytest.raises(Conflict):
            w.training.assign_manual(db, st.principal, user_id=w.operator_id, document_id=w.doc,
                                     due_date=dt.date.today() + dt.timedelta(days=3))
    rows = {(r["full_name"], r["version_no"]): r["status"] for r in matrix}
    assert rows == {("Operator One", 2): "completed", ("Operator Two", 2): "assigned"}
    with w.auth.request(w.operator) as (db, st):
        two = [m for m in w.training.mine(db, st.principal, include_done=True)]
    assert {(m["version_no"], m["status"]) for m in two} == {(1, "completed"), (2, "completed")}, \
        "the record of training on version 1 is kept"


# ---- standard logbook library ------------------------------------------------
def test_07_library_import_with_header(w):
    with w.auth.request(w.author) as (db, st):
        lib = w.logs.library(db, st.principal)
        assert len(lib["logbooks"]) == 120 and len(lib["categories"]) == 11
        made = w.logs.import_from_library(db, st.principal, "1.1")
        with pytest.raises(Conflict):
            w.logs.import_from_library(db, st.principal, "1.1")
    pending = Pending()
    with w.auth.request(w.approver) as (db, st):
        t = next(t for t in w.logs.templates(db, st.principal) if t["id"] == made["id"])
        assert t["code"] == "STD-1-1" and [h["label"] for h in t["header"]] == ["Equipment name and ID", "Location"]
        w.logs.approve_template(db, st, made["id"], row_version=t["row_version"], comment=None, password=PW, code=None,
                                pending=pending)
    pending.raise_if_any()
    with pytest.raises(Invalid) as e:
        with w.auth.request(w.approver) as (db, st):
            w.logs.open(db, st.principal, template_code="STD-1-1", title="Granulator 1", department_id=None,
                         location=None, header_values={"location": "Room 104"})
    assert e.value.details["fields"] == {"equipment_name_and_id": "Required."}
    with w.auth.request(w.approver) as (db, st):
        lb = w.logs.open(db, st.principal, template_code="STD-1-1", title="Granulator 1", department_id=None,
                         location=None, header_values={"equipment_name_and_id": "GR-01", "location": "Room 104"})
        got = w.logs.get(db, st.principal, lb["id"])["logbook"]
    assert got["header_values"] == {"equipment_name_and_id": "GR-01", "location": "Room 104"}
    assert len(got["header"]) == 2
