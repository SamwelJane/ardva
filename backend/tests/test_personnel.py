"""Qualifications, the visitor log, training effectiveness with retraining, and
calculated logbook columns, end to end against a real PostgreSQL."""

from __future__ import annotations

import base64
import datetime as dt
import os

import pytest

from app.core.config import Settings
from app.db.base import Context
from app.domain.errors import Conflict, Forbidden, Invalid, SegregationOfDuties
from app.security import passwords
from app.security.tokens import SecretBox
from app.services.admin import ModuleService, RoleService, SignatureService, UserService
from app.services.auth import AuthService
from app.services.common import Pending
from app.services.documents import DocumentService
from app.services.logbooks import LogbookService
from app.services.personnel import HEALTH_QUESTIONS, PersonnelService, _add_months
from app.services.tasks import TaskService
from app.services.training import TrainingService
from tests.pgutil import migrate, requires_pg
from tests.pgwire import WireTxFactory
from tests.test_services import make_tx
from tests.test_training_library import PW, first_sign_in, make_effective, person, switch_on

pytestmark = requires_pg
DB = "ardva_personneltest"
NO = {k: False for k in HEALTH_QUESTIONS}


class W:
    pass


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
    x.people = PersonnelService(x.auth, x.sig)
    x.tasks = TaskService()
    x.docs.on_effective.append(x.training.on_version_effective)
    x.training.on_completed.append(x.people.schedule_check)
    x.users, x.roles = UserService(), RoleService()
    x.users.on_role_added.append(x.training.sync_user)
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
        x.roles.create(db, st.principal, code="operator", name="Production operator", description="",
                       permissions=["files.upload"])
    x.author, _ = person(x, "author.one", "Author One", ["doc_author", "logbook_designer"])
    x.reviewer, _ = person(x, "reviewer.one", "Reviewer One", ["doc_reviewer"])
    x.approver, _ = person(x, "approver.one", "Approver One", ["doc_approver", "logbook_approver", "logbook_user"])
    x.qa, _ = person(x, "qa.one", "QA One", ["doc_qa_release", "training_coordinator", "qualification_assessor",
                                             "training_supervisor"])
    x.reception, _ = person(x, "reception.one", "Reception One", ["reception"])
    x.operator, x.operator_id = person(x, "operator.one", "Operator One", ["operator"])
    return x


def test_01_months_are_added_to_the_end_of_the_month():
    assert _add_months(dt.date(2027, 1, 31), 1) == dt.date(2027, 2, 28)
    assert _add_months(dt.date(2028, 1, 31), 1) == dt.date(2028, 2, 29)
    assert _add_months(dt.date(2027, 11, 15), 12) == dt.date(2028, 11, 15)


def test_02_qualification_by_an_assessor_with_signature_and_requalification(w):
    with w.auth.request(w.qa) as (db, st):
        w.gown = w.people.create_type(db, st.principal, code="gown-b", name="Grade B gowning",
                                      description="Gowning for grade B with glove prints", valid_months=6, document_id=None)
    with pytest.raises(SegregationOfDuties):
        with w.auth.request(w.qa) as (db, st):
            w.people.grant(db, st, user_id=st.principal.user_id, type_id=w.gown, evidence="Self", password=PW,
                           code=None, pending=Pending())
    pending = Pending()
    with w.auth.request(w.qa) as (db, st):
        out = w.people.grant(db, st, user_id=w.operator_id, type_id=w.gown,
                             evidence="Observed gowning; glove prints 0 CFU; settle plate passed", password=PW, code=None,
                             pending=pending)
    pending.raise_if_any()
    assert out["valid_until"] == _add_months(dt.date.today(), 6)
    with w.auth.request(w.operator) as (db, st):
        mine = w.people.qualifications(db, st.principal, user_id=st.principal.user_id)
        assert w.people.is_qualified(db, st.principal.user_id, "GOWN-B")
    assert [(q["code"], q["assessor_name"]) for q in mine] == [("GOWN-B", "QA One")]

    pending = Pending()
    with w.auth.request(w.qa) as (db, st):
        w.people.grant(db, st, user_id=w.operator_id, type_id=w.gown, evidence="Six-monthly requalification passed",
                       password=PW, code=None, pending=pending)
    pending.raise_if_any()
    with w.auth.request(w.qa) as (db, st):
        history = w.people.qualifications(db, st.principal, user_id=w.operator_id, current_only=False)
    assert [q["status"] for q in history] == ["active", "superseded"]

    with w.auth.request(w.qa) as (db, st):
        active = next(q for q in history if q["status"] == "active")
        w.people.revoke(db, st.principal, active["id"], row_version=active["row_version"],
                        reason="Glove print failed during a routine check")
        assert not w.people.is_qualified(db, w.operator_id, "GOWN-B")


def test_03_expiring_qualifications_reach_the_person(w):
    pending = Pending()
    with w.auth.request(w.qa) as (db, st):
        w.people.grant(db, st, user_id=w.operator_id, type_id=w.gown, evidence="Requalified after the failed print",
                       password=PW, code=None, pending=pending)
    pending.raise_if_any()
    with WireTxFactory(DB, "postgres")(Context(tenant_id=w.tenant, actor="Test harness", reason="Time passes")) as db:
        db.sql("ALTER TABLE training.qualification DISABLE TRIGGER qualification_guard")
        db.sql("UPDATE training.qualification SET valid_until = current_date + 10 WHERE status = 'active'")
        db.sql("ALTER TABLE training.qualification ENABLE TRIGGER qualification_guard")
    with w.auth.request(w.operator) as (db, st):
        tasks = w.tasks.for_user(db, st.principal)
    assert [(q["code"], q["expiring"]) for q in tasks["qualifications_expiring"]] == [("GOWN-B", True)]


def test_04_visitor_log(w):
    with w.auth.request(w.admin) as (db, st):
        host = st.principal.user_id
    with w.auth.request(w.reception) as (db, st):
        with pytest.raises(Invalid) as e:
            w.people.sign_in_visitor(db, st.principal, visitor_name="Visitor One", organisation="Supplier Ltd",
                                     purpose="Supplier audit", host_id=host, areas="clean", badge_no="V-01",
                                     health_answers={**NO, "fever": True}, briefing_given=True)
        assert e.value.code == "health_refused"
        with pytest.raises(Invalid) as e:
            w.people.sign_in_visitor(db, st.principal, visitor_name="Visitor One", organisation="Supplier Ltd",
                                     purpose="Supplier audit", host_id=host, areas="gmp", badge_no="V-01",
                                     health_answers={"fever": False}, briefing_given=True)
        assert e.value.code == "health_incomplete"
        visit = w.people.sign_in_visitor(db, st.principal, visitor_name="Visitor One", organisation="Supplier Ltd",
                                         purpose="Supplier audit", host_id=host, areas="gmp", badge_no="V-01",
                                         health_answers=NO, briefing_given=True)
        office = w.people.sign_in_visitor(db, st.principal, visitor_name="Courier Two", organisation="Courier Co",
                                          purpose="Delivery", host_id=host, areas="office", badge_no=None,
                                          health_answers={**NO, "respiratory": True}, briefing_given=False)
        assert {v["visitor_name"] for v in w.tasks.for_user(db, st.principal)["visitors_on_site"]} == \
            {"Visitor One", "Courier Two"}
        w.people.sign_out_visitor(db, st.principal, visit["id"])
        with pytest.raises(Conflict):
            w.people.sign_out_visitor(db, st.principal, visit["id"])
        on_site = w.people.visits(db, st.principal, on_site=True)
        today = w.people.visits(db, st.principal, on_site=False)
    assert [v["visitor_name"] for v in on_site] == ["Courier Two"] and office["id"]
    assert len(today) == 2
    with pytest.raises(Forbidden):
        with w.auth.request(w.operator) as (db, st):
            w.people.visits(db, st.principal, on_site=True)


def test_05_effectiveness_check_and_retraining(w):
    with w.auth.request(w.author) as (db, st):
        made = w.docs.create(db, st.principal, title="Aseptic behaviour", doc_type="sop", department_id=None,
                             review_period_months=24, body="Move slowly. Never block first air.", change_summary="First issue",
                             file_id=None)
    make_effective(w, made["version_id"])
    with w.auth.request(w.admin) as (db, st):
        operator_role = next(r for r in w.roles.list(db, st.principal) if r["code"] == "operator")
    with w.auth.request(w.qa) as (db, st):
        c = w.training.create_curriculum(db, st.principal, code="ASEPTIC", name="Aseptic operators", description="",
                                         due_days=7, effectiveness_days=30)
        w.training.add_role(db, st.principal, c["id"], operator_role["id"])
        w.training.add_document(db, st.principal, c["id"], made["id"])
    with w.auth.request(w.operator) as (db, st):
        a = next(x for x in w.training.mine(db, st.principal) if x["number"] == made["number"])
    pending = Pending()
    with w.auth.request(w.operator) as (db, st):
        w.training.complete(db, st, a["id"], row_version=a["row_version"], answers={}, password=PW, code=None,
                            pending=pending)
    pending.raise_if_any()
    with w.auth.request(w.qa) as (db, st):
        checks = w.people.checks(db, st.principal)
        assert len(checks) == 1 and checks[0]["due_date"] == dt.date.today() + dt.timedelta(days=30)
        assert w.tasks.for_user(db, st.principal)["effectiveness_checks"] == [], "not due yet"
    check = checks[0]
    pending = Pending()
    with w.auth.request(w.qa) as (db, st):
        out = w.people.record_check(db, st, check["id"], effective=False,
                                    observation="Blocked first air twice during the media fill", row_version=check["row_version"],
                                    password=PW, code=None, pending=pending)
    pending.raise_if_any()
    assert out["status"] == "not_effective" and out["retraining_id"]
    with w.auth.request(w.operator) as (db, st):
        open_now = [x for x in w.training.mine(db, st.principal) if x["number"] == made["number"]]
    assert [(x["source"], x["status"]) for x in open_now] == [("retraining", "assigned")]


def test_06_calculated_columns_in_a_logbook(w):
    with w.auth.request(w.author) as (db, st):
        t = w.logs.import_from_library(db, st.principal, "1.1")
    pending = Pending()
    with w.auth.request(w.approver) as (db, st):
        tpl = next(x for x in w.logs.templates(db, st.principal) if x["id"] == t["id"])
        assert any(c["type"] == "calc" and c["key"] == "total_time" for c in tpl["columns"])
        w.logs.approve_template(db, st, t["id"], row_version=tpl["row_version"], comment=None, password=PW, code=None,
                                pending=pending)
    pending.raise_if_any()
    with w.auth.request(w.approver) as (db, st):
        lb = w.logs.open(db, st.principal, template_code="STD-1-1", title="Granulator 1", department_id=None,
                         location=None, header_values={"equipment_name_and_id": "GR-01", "location": "Room 104"})
        values = {"date": dt.date.today().isoformat(), "product_name": "Product A", "batch_no": "B001",
                  "start_time": "22:15", "end_time": "01:45"}
        entry = w.logs.add_entry(db, st.principal, lb["id"], values=values, comment=None)
        with pytest.raises(Invalid):
            w.logs.add_entry(db, st.principal, lb["id"], values={**values, "total_time": 5}, comment=None)
        stored = w.logs.get(db, st.principal, lb["id"])["entries"][0]
    assert entry["seq_no"] == 1 and stored["values"]["total_time"] == 210
