"""Change control, complaints, returns, recalls, suppliers, audits and the
management review, end to end against a real PostgreSQL."""

from __future__ import annotations

import base64
import datetime as dt
import os
from decimal import Decimal

import pytest

from app.core.config import Settings
from app.db.base import Context
from app.domain.errors import Conflict, Forbidden, Invalid
from app.security import passwords
from app.security.tokens import SecretBox
from app.services.admin import ModuleService, RoleService, SignatureService, UserService
from app.services.auth import AuthService
from app.services.common import Pending
from app.services.quality import QualityService
from app.services.quality_records import QualityRecordsService
from app.services.tasks import TaskService
from tests.pgutil import migrate, requires_pg
from tests.pgwire import WireTxFactory
from tests.test_services import make_tx
from tests.test_training_library import PW, first_sign_in, person, switch_on

pytestmark = requires_pg
DB = "ardva_qrecordstest"
NOW = dt.datetime.now(dt.timezone.utc)
TODAY = dt.date.today()
SIG = {"signature": {"password": PW, "code": None}}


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
    x.q = QualityService(x.auth, x.sig)
    x.r = QualityRecordsService(x.auth, x.sig)
    x.tasks = TaskService(x.q, x.r)
    x.users, x.roles = UserService(), RoleService()
    temp = passwords.temporary_password()
    with WireTxFactory(DB, "ardva_platform")(Context()) as db:
        x.tenant = db.sql("SELECT core.provision_tenant('ALPHA', 'Demo Company Alpha (test)', 'cloud', 'pharma', "
                          "'Africa/Nairobi', true, 'admin.alpha', 'Alpha Admin', 'a@alpha.test', $1, 'Test Staff') AS t",
                          passwords.hash_password(temp))[0]["t"]
    with WireTxFactory(DB, "postgres")(Context(tenant_id=x.tenant, actor="Test harness", reason="Set-up")) as db:
        db.sql("UPDATE core.tenant_setting SET mfa_required = false")
    x.admin = first_sign_in(x, "admin.alpha", temp)
    assert switch_on(x, "quality")["roles_added"] == 10
    x.prop, x.prop_id = person(x, "proposer.one", "Proposer One", ["change_proposer", "complaint_handler"])
    x.spec, x.spec_id = person(x, "specialist.one", "Specialist One", ["qa_specialist"])
    x.head, x.head_id = person(x, "head.one", "Head One", ["qa_decision_maker"])
    x.mgmt, x.mgmt_id = person(x, "site.head", "Site Head", ["senior_management"])
    x.owner, x.owner_id = person(x, "owner.one", "Owner One", ["auditee", "change_proposer"])
    return x


def act(w, token, kind, rid, action, **data):
    pending = Pending()
    with w.auth.request(token) as (db, st):
        if "row_version" not in data and "child_id" not in data:
            data["row_version"] = w.r.get(db, st.principal, kind, rid)["record"]["row_version"]
        out = w.r.act(db, st, kind, rid, action, data, pending)
    pending.raise_if_any()
    return out


def create(w, token, rtype, **data):
    with w.auth.request(token) as (db, st):
        return w.r.create(db, st.principal, rtype, data)


def get(w, kind, rid, token=None):
    with w.auth.request(token or w.spec) as (db, st):
        return w.r.get(db, st.principal, kind, rid)


def test_01_change_control(w):
    c = create(w, w.prop, "changes", title="Replace tablet press TP-1", description="Replace TP-1 with TP-2 on line 1",
               justification="TP-1 is at the end of its life", change_type="equipment", temporary_until=None, department_id=None)
    assert c["number"] == f"CC-{TODAY.year}-0001"
    with pytest.raises(Invalid):
        act(w, w.spec, "changes", c["id"], "assess", risk="high", impact_assessment="Needs qualification",
            regulatory_impact=True, validation_needed=None, training_needed=True)
    act(w, w.spec, "changes", c["id"], "assess", risk="high", impact_assessment="IQ/OQ/PQ and process validation needed",
        regulatory_impact=True, validation_needed=True, training_needed=True, documents_affected="SOP-0007")
    with w.auth.request(w.head) as (db, st):
        assert [x["number"] for x in w.tasks.for_user(db, st.principal)["changes_to_decide"]] == [c["number"]]
    with pytest.raises(Invalid):  # no plan yet
        act(w, w.head, "changes", c["id"], "decide", approve=True, **SIG)
    act(w, w.spec, "changes", c["id"], "add_action", description="Qualify TP-2 (IQ/OQ/PQ)", owner_id=w.owner_id,
        due_date=TODAY + dt.timedelta(days=30))
    action = get(w, "changes", c["id"])["children"]["actions"][0]
    with pytest.raises(Conflict):  # not approved yet
        act(w, w.owner, "changes", c["id"], "action_done", child_id=action["id"], note="Done", row_version=1)
    act(w, w.head, "changes", c["id"], "decide", approve=True, **SIG)
    act(w, w.owner, "changes", c["id"], "action_done", child_id=action["id"], note="Report QR-22 approved",
        row_version=action["row_version"])
    act(w, w.prop, "changes", c["id"], "implemented", implemented_note="Press installed and qualified, report QR-22")
    with pytest.raises(Forbidden):
        act(w, w.prop, "changes", c["id"], "close", review_text="Works fine", **SIG)
    act(w, w.head, "changes", c["id"], "close", review_text="Three batches within limits; no side effects", **SIG)
    got = get(w, "changes", c["id"], w.prop)
    assert got["record"]["status"] == "closed" and [s["meaning"] for s in got["signatures"]] == ["approved", "verified"]


def test_02_complaint_with_adverse_event(w):
    c = create(w, w.prop, "complaints", received_at=NOW - dt.timedelta(hours=3), channel="phone", complainant="Pharmacy One",
               contact=None, product="Product A 500 mg", batch="b1001", description="Patient reports a rash after the first dose",
               category="adverse_event", adverse_event=False)
    rec = get(w, "complaints", c["id"])["record"]
    assert rec["adverse_event"] is True and rec["batch"] == "B1001"
    out = act(w, w.spec, "complaints", c["id"], "triage", classification="critical", investigator_id=w.spec_id)
    assert out["due_date"] == TODAY + dt.timedelta(days=7)
    act(w, w.spec, "complaints", c["id"], "save", batch_record_reviewed=True, retained_sample_tested=True,
        finding="not_confirmed", root_cause="No defect in retained samples", conclusion="Likely patient sensitivity",
        pv_reference=None, deviation_number=None)
    with pytest.raises(Invalid) as e:
        act(w, w.spec, "complaints", c["id"], "submit")
    assert e.value.code == "pv_needed"
    rec = get(w, "complaints", c["id"])["record"]
    act(w, w.spec, "complaints", c["id"], "save", batch_record_reviewed=True, retained_sample_tested=True,
        finding="not_confirmed", root_cause=rec["root_cause"], conclusion=rec["conclusion"], pv_reference="PV-2026-014",
        deviation_number=None)
    act(w, w.spec, "complaints", c["id"], "submit")
    act(w, w.head, "complaints", c["id"], "close", response="Letter sent: no defect found in the batch",
        responded_on=TODAY, **SIG)
    assert get(w, "complaints", c["id"])["record"]["status"] == "closed"
    w.complaint = c


def test_03_returned_product(w):
    r = create(w, w.prop, "returns", customer="Wholesaler One", product="Product A", batch="B1001", quantity=Decimal("20"),
               unit="packs", reason="Over-supplied", complaint_number=w.complaint["number"], packaging_intact=True,
               storage_assured=False, received_at=NOW)
    with w.auth.request(w.spec) as (db, st):
        assert [x["number"] for x in w.tasks.for_user(db, st.principal)["returns_to_decide"]] == [r["number"]]
    with pytest.raises(Invalid) as e:
        act(w, w.spec, "returns", r["id"], "decide", disposition="return_to_stock", justification="Packs look fine", **SIG)
    assert e.value.code == "not_resaleable"
    act(w, w.spec, "returns", r["id"], "decide", disposition="destroy",
        justification="Storage at the wholesaler is not documented", **SIG)
    act(w, w.prop, "returns", r["id"], "complete", completed_note="Destroyed, certificate D-7")
    rec = get(w, "returns", r["id"])["record"]
    assert rec["status"] == "completed" and rec["complaint_number"] == w.complaint["number"]


def test_04_recall_with_reconciliation(w):
    r = create(w, w.spec, "recalls", product="Product A", batches=["B1001"], reason="Wrong strength on some labels",
               recall_class="II", recall_level="pharmacy", is_mock=False, complaint_id=None, deviation_id=None)
    with pytest.raises(Forbidden):  # the proposer has no right to decide
        act(w, w.spec, "recalls", r["id"], "decide", recall=True, decision_note="Recall", **SIG)
    with pytest.raises(Invalid):
        act(w, w.head, "recalls", r["id"], "decide", recall=True, decision_note="Recall all pharmacies", **SIG)
    act(w, w.head, "recalls", r["id"], "decide", recall=True, decision_note="Recall all pharmacies",
        authority_notified_at=NOW, authority_reference="Authority ref 12", **SIG)
    with pytest.raises(Invalid):
        act(w, w.spec, "recalls", r["id"], "add_contact", customer="Pharmacy Two", batch="B9999",
            quantity_supplied=Decimal("10"))
    act(w, w.spec, "recalls", r["id"], "add_contact", customer="Pharmacy One", batch="B1001", quantity_supplied=Decimal("100"))
    with pytest.raises(Conflict):
        act(w, w.head, "recalls", r["id"], "close", quantity_distributed=Decimal("100"), quantity_recovered=Decimal("90"),
            effectiveness="Ninety percent recovered", **SIG)
    contact = get(w, "recalls", r["id"])["children"]["contacts"][0]
    act(w, w.spec, "recalls", r["id"], "update_contact", child_id=contact["id"], notified=True,
        quantity_returned=Decimal("90"), note="Rest used before the recall", row_version=contact["row_version"])
    act(w, w.head, "recalls", r["id"], "close", quantity_distributed=Decimal("100"), quantity_recovered=Decimal("90"),
        effectiveness="Ninety percent recovered within ten days; rest dispensed before notice", **SIG)
    assert get(w, "recalls", r["id"])["record"]["status"] == "closed"


def test_05_supplier_needs_audit_and_findings_need_capa(w):
    s = create(w, w.spec, "suppliers", name="API Maker Ltd", kind="active_substance", address="Industrial Road",
               materials="Paracetamol API", risk="high")
    assert s["number"] == "SUP-0001"
    with pytest.raises(Conflict) as e:
        act(w, w.head, "suppliers", s["id"], "approve", conditional=False, qualification_basis="Questionnaire and CoA review",
            quality_agreement_on=TODAY, next_review=TODAY + dt.timedelta(days=730), **SIG)
    assert e.value.code == "audit_needed"
    a = create(w, w.spec, "audits", kind="supplier", title="API Maker audit", scope="GMP for API manufacture (ICH Q7)",
               department_id=None, supplier_id=s["id"], auditor="Specialist One", lead_auditor_id=None, planned_on=TODAY)
    act(w, w.spec, "audits", a["id"], "report", conducted_from=TODAY, conducted_to=TODAY,
        summary="Acceptable with one major finding")
    act(w, w.spec, "audits", a["id"], "add_finding", classification="major", requirement="ICH Q7 section 6.5",
        description="Cleaning records incomplete for two campaigns", owner_id=w.owner_id, due_date=TODAY + dt.timedelta(days=30))
    f = get(w, "audits", a["id"])["children"]["findings"][0]
    with w.auth.request(w.owner) as (db, st):
        assert [x["seq"] for x in w.tasks.for_user(db, st.principal)["findings_to_answer"]] == [1]
    act(w, w.owner, "audits", a["id"], "respond", child_id=f["id"], response="Supplier revised its cleaning log form",
        row_version=f["row_version"])
    f = get(w, "audits", a["id"])["children"]["findings"][0]
    with pytest.raises(Conflict) as e:
        act(w, w.spec, "audits", a["id"], "judge", child_id=f["id"], accept=True, close_note="Accepted",
            row_version=f["row_version"])
    assert e.value.code == "capa_needed"
    with w.auth.request(w.spec) as (db, st):
        w.q.create_capa(db, st.principal, deviation_id=None, source="audit", source_id=f["id"],
                        source_ref=f"{a['number']} finding 1", kind="corrective",
                        action="Check the supplier cleaning logs at the next three deliveries", owner_id=w.owner_id,
                        due_date=TODAY + dt.timedelta(days=30), effectiveness_criteria="Complete logs for three campaigns",
                        effectiveness_due=TODAY + dt.timedelta(days=120))
    act(w, w.spec, "audits", a["id"], "judge", child_id=f["id"], accept=True, close_note="Accepted with the CAPA",
        row_version=f["row_version"])
    with pytest.raises(Forbidden):
        act(w, w.spec, "audits", a["id"], "close", **SIG)
    act(w, w.head, "audits", a["id"], "close", **SIG)
    got = get(w, "audits", a["id"])
    assert got["record"]["status"] == "closed" and [c["number"] for c in got["capas"]] == [f"CAPA-{TODAY.year}-0001"]
    act(w, w.head, "suppliers", s["id"], "approve", conditional=False,
        qualification_basis="On-site audit and quality agreement in place", quality_agreement_on=TODAY,
        next_review=TODAY + dt.timedelta(days=730), **SIG)
    assert get(w, "suppliers", s["id"])["record"]["status"] == "approved"


def test_06_internal_auditors_are_independent(w):
    with w.auth.request(w.admin) as (db, st):
        from app.services.admin import OrgService
        dep = OrgService().create_department(db, st.principal, site_id=None, code="PRD", name="Production")
        u = w.users.list(db, st.principal)
        owner = next(x for x in u if x["id"] == w.owner_id)
        w.users.update(db, st.principal, w.owner_id, full_name=owner["full_name"], email=None, job_title=None,
                       department_id=dep["id"], row_version=owner["row_version"], reason="Moved to production")
    with pytest.raises(Exception, match="own department"):
        create(w, w.spec, "audits", kind="internal", title="Production self-inspection", scope="EU GMP Chapter 5",
               department_id=dep["id"], supplier_id=None, auditor="Owner One", lead_auditor_id=w.owner_id, planned_on=TODAY)


def test_07_management_review(w):
    r = create(w, w.spec, "reviews", period_from=TODAY - dt.timedelta(days=180), period_to=TODAY)
    rec = get(w, "reviews", r["id"])["record"]
    assert rec["inputs"]["complaints"]["adverse_events"] == 1 and rec["inputs"]["recalls"]["real"] == 1
    assert rec["inputs"]["suppliers"]["approved"] == 1 and rec["inputs"]["audits"]["major_findings"] == 1
    act(w, w.spec, "reviews", r["id"], "hold", held_on=TODAY, attendees="Site head, QA, production, QC",
        conclusions="The quality system is effective; supplier oversight to improve", decisions="Add supplier KPIs")
    with w.auth.request(w.mgmt) as (db, st):
        assert [x["number"] for x in w.tasks.for_user(db, st.principal)["reviews_to_approve"]] == [r["number"]]
    act(w, w.mgmt, "reviews", r["id"], "approve", **SIG)
    assert get(w, "reviews", r["id"])["record"]["status"] == "approved"
