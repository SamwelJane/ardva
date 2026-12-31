"""Governance against a real PostgreSQL: computerised systems with periodic reviews, audit trail reviews and
ALCOA+ assessments approved by QA; the validation master plan; the AI register (GMP models fixed, reviewed
and validated before QA approves their use; drift alerts); file imports with their SHA-256, never twice;
and the KPIs these records now measure (KPI-02, 10, 11, 26, 53, 61, 62)."""

from __future__ import annotations

import datetime as dt

import pytest

from app.domain.errors import Conflict, Forbidden, Invalid
from app.kpi.engine import KpiEngine, Month
from app.services.analytics import AnalyticsService
from app.services.engineering import EngineeringService
from app.services.governance import PRINCIPLES, GovernanceService
from app.services.tasks import TaskService
from tests.pgutil import requires_pg
from tests.test_stream_c import SIG, act, create, get, world
from tests.test_training_library import person, switch_on

pytestmark = requires_pg
TODAY = dt.date.today()
NOW = dt.datetime.now(dt.timezone.utc)


@pytest.fixture(scope="module")
def w():
    x = world("ardva_govtest")
    switch_on(x, "engineering")
    assert switch_on(x, "analytics")["roles_added"] == 11
    x.gov = GovernanceService(x.auth, x.sig)
    x.eng = EngineeringService(x.auth, x.sig)
    x.an = AnalyticsService(x.auth, x.sig)
    x.lead, x.lead_id = person(x, "lead.one", "Validation Lead One", ["validation_lead"])
    x.qag, _ = person(x, "qag.one", "QA Governance One", ["qa_governance"])
    x.owner, _ = person(x, "owner.one", "Model Owner One", ["model_owner"])
    x.imp, _ = person(x, "imp.one", "Integration Operator One", ["integration_operator"])
    x.viewer, _ = person(x, "viewer.one", "Director One", ["dashboard_viewer"])
    x.micro, _ = person(x, "micro.one", "Microbiologist One", ["em_reviewer"])
    x.tasks = TaskService(None, None, [x.gov])
    with x.auth.request(x.viewer) as (db, _st):
        local = NOW.astimezone(KpiEngine().time_zone(db))
    x.month = str(Month(local.year, local.month))
    return x


def tasks(w, token):
    with w.auth.request(token) as (db, st):
        return w.tasks.for_user(db, st.principal)


def kpi(w, kid):
    with w.auth.request(w.viewer) as (db, st):
        return w.an.kpi(db, st.principal, kid, w.month)["value"]


def test_01_systems_reviews_and_alcoa(w):
    s = create(w, w.lead, w.gov, "systems", code="lims", name="Laboratory system", gamp_category=4, gxp=True, owner_id=w.lead_id,
               validated_on=TODAY - dt.timedelta(days=400), review_months=12, at_review_months=3)
    rec = get(w, w.gov, "systems", s["id"], w.lead)["record"]
    assert rec["number"] == "LIMS" and rec["review_overdue"]
    assert kpi(w, "KPI-02")["value"] == 0.0, "the one validated system's periodic review is overdue"
    with pytest.raises(Invalid):
        act(w, w.lead, w.gov, "systems", s["id"], "add_review", reviewed_on=TODAY, outcome="actions_needed",
            summary="Access review found leavers still active", change_ref=None)
    act(w, w.lead, w.gov, "systems", s["id"], "add_review", reviewed_on=TODAY, outcome="remains_validated",
        summary="Changes, incidents, access, backups and the audit trail reviewed", change_ref=None)
    rev = get(w, w.gov, "systems", s["id"], w.lead)["children"]["reviews"][0]
    with pytest.raises(Forbidden):
        act(w, w.lead, w.gov, "systems", s["id"], "approve_review", child_id=rev["id"], **SIG)
    act(w, w.qag, w.gov, "systems", s["id"], "approve_review", child_id=rev["id"], **SIG)
    assert get(w, w.gov, "systems", s["id"], w.lead)["record"]["next_review"] > TODAY + dt.timedelta(days=360), "a year from the review"
    assert kpi(w, "KPI-02")["value"] == 100.0
    # audit trail review due this month, done on time with an issue and its deviation
    act(w, w.lead, w.gov, "systems", s["id"], "plan_at_review", period_from=TODAY - dt.timedelta(days=90), period_to=TODAY - dt.timedelta(days=1),
        due_date=TODAY)
    at = get(w, w.gov, "systems", s["id"], w.lead)["children"]["at_reviews"][0]
    assert [x["number"] for x in tasks(w, w.lead)["at_reviews_due"]] == ["LIMS"]
    with pytest.raises(Invalid) as e:
        act(w, w.lead, w.gov, "systems", s["id"], "record_at_review", child_id=at["id"], outcome="issues_found",
            findings="A shared login on one bench", deviation_ref=None, **SIG)
    assert e.value.code == "deviation_needed"
    act(w, w.lead, w.gov, "systems", s["id"], "record_at_review", child_id=at["id"], outcome="issues_found",
        findings="A shared login on one bench", deviation_ref="DEV-2026-0060", **SIG)
    v10 = kpi(w, "KPI-10")
    assert (v10["numerator"], v10["denominator"]) == (1, 1)
    # ALCOA+
    scores = {k: "met" for k in PRINCIPLES}
    with pytest.raises(Invalid):
        act(w, w.lead, w.gov, "systems", s["id"], "add_alcoa", assessed_on=TODAY, scores={**scores, "contemporaneous": "partly"}, actions=None,
            next_due=TODAY + dt.timedelta(days=365))
    act(w, w.lead, w.gov, "systems", s["id"], "add_alcoa", assessed_on=TODAY, scores=scores, actions=None, next_due=TODAY + dt.timedelta(days=365))
    assert kpi(w, "KPI-11")["value"] == 0.0, "not yet approved"
    a = get(w, w.gov, "systems", s["id"], w.lead)["children"]["alcoa"][0]
    act(w, w.qag, w.gov, "systems", s["id"], "approve_alcoa", child_id=a["id"], **SIG)
    assert kpi(w, "KPI-11")["value"] == 100.0


def test_02_validation_master_plan(w):
    v = create(w, w.lead, w.gov, "vmp", code="VAL-TP01", title="Tablet press TP-01 qualification", kind="equipment", subject_ref="TP-01",
               planned_by_date=TODAY + dt.timedelta(days=30), revalidation_months=36)
    create(w, w.lead, w.gov, "vmp", code="VAL-LIMS", title="LIMS validation", kind="computer_system", subject_ref="LIMS",
           planned_by_date=TODAY + dt.timedelta(days=60), revalidation_months=None)
    with pytest.raises(Invalid):
        act(w, w.lead, w.gov, "vmp", v["id"], "status", status="validated", validated_on=TODAY, report_ref=None, reason="PQ approved")
    act(w, w.lead, w.gov, "vmp", v["id"], "status", status="validated", validated_on=TODAY, report_ref="PQR-TP-01", reason="PQ approved")
    k = kpi(w, "KPI-53")
    assert (k["numerator"], k["denominator"]) == (1, 2)


def test_03_ai_register(w):
    with pytest.raises(Invalid) as e:
        create(w, w.owner, w.gov, "models", code="OCR", version="1.0", name="Page reader", intended_use="Reads handwritten logbook pages",
               gmp_use=True, learning=True, human_review=True, generative=False, hosting="Ardva servers", metric="field accuracy",
               threshold=0.95, higher_is_better=True)
    assert e.value.code == "not_allowed_for_gmp"
    m = create(w, w.owner, w.gov, "models", code="OCR", version="1.0", name="Page reader", intended_use="Reads handwritten logbook pages",
               gmp_use=True, learning=False, human_review=True, generative=False, hosting="Ardva servers", metric="field accuracy",
               threshold=0.95, higher_is_better=True)
    with pytest.raises(Conflict):
        act(w, w.qag, w.gov, "models", m["id"], "approve", **SIG)
    act(w, w.owner, w.gov, "models", m["id"], "validation", validation_ref="VR-OCR-1.0", validated_on=TODAY)
    with pytest.raises(Forbidden):
        act(w, w.owner, w.gov, "models", m["id"], "approve", **SIG)
    act(w, w.qag, w.gov, "models", m["id"], "approve", **SIG)
    out = act(w, w.owner, w.gov, "models", m["id"], "record", period=TODAY, value=0.97, sample_size=400)
    assert out["within"] and out["alert"] == "none"
    assert kpi(w, "KPI-61")["value"] == 100.0 and kpi(w, "KPI-62")["value"] == 0
    with pytest.raises(Conflict):  # one result per month
        act(w, w.owner, w.gov, "models", m["id"], "record", period=TODAY, value=0.91, sample_size=400)
    m2 = create(w, w.owner, w.gov, "models", code="ALARM-TRIAGE", version="1", name="Alarm triage", intended_use="Ranks building alarms for review",
                gmp_use=False, learning=True, human_review=True, generative=False, hosting="Ardva servers", metric="precision",
                threshold=0.8, higher_is_better=True)
    act(w, w.qag, w.gov, "models", m2["id"], "approve", **SIG)
    out = act(w, w.owner, w.gov, "models", m2["id"], "record", period=TODAY, value=0.7, sample_size=120)
    assert not out["within"] and out["alert"] == "open"
    assert kpi(w, "KPI-62")["value"] == 1 and kpi(w, "KPI-61")["value"] == 50.0
    mon = get(w, w.gov, "models", m2["id"], w.owner)["children"]["monitoring"][0]
    with pytest.raises(Forbidden):
        act(w, w.owner, w.gov, "models", m2["id"], "close_alert", child_id=mon["id"], note="Retrained the reviewers")
    act(w, w.qag, w.gov, "models", m2["id"], "close_alert", child_id=mon["id"], note="Non-GMP use; thresholds reviewed with the owner")


def test_04_imports(w):
    create(w, w.micro, w.eng, "points", code="R1-T", name="Room 1 temperature", area="Room 1", grade="D", kind="temperature", unit="°C",
           direction="upper", alert_low=None, alert_high=24, action_low=None, action_high=25, frequency_days=1, asset_number=None)
    t1, t2 = (NOW - dt.timedelta(hours=3)).isoformat(), (NOW - dt.timedelta(hours=2)).isoformat()
    content = f"timestamp,point,value\n{t1},R1-T,26.1\n{t2},R1-T,24.5\n{t2},NOPE,20\nyesterday,R1-T,20\n"
    with pytest.raises(Forbidden):
        create(w, w.lead, w.gov, "imports", source="bms_alarms", file_name="alarms.csv", content=content)
    out = create(w, w.imp, w.gov, "imports", source="bms_alarms", file_name="alarms.csv", content=content)
    assert (out["rows_imported"], out["rows_rejected"]) == (2, 2) and len(out["sha256"]) == 64
    with pytest.raises(Conflict) as e:
        create(w, w.imp, w.gov, "imports", source="bms_alarms", file_name="alarms-again.csv", content=content)
    assert e.value.code == "already_imported"
    rej = get(w, w.gov, "imports", out["id"], w.imp)["children"]["rejected"]
    assert [r["line"] for r in rej] == [4, 5] and "No monitoring point" in rej[0]["reason"]
    assert kpi(w, "KPI-26")["value"] == 2 and kpi(w, "KPI-30")["value"] == 1, "imported alarms count like typed readings"
    with pytest.raises(Invalid):
        create(w, w.imp, w.gov, "imports", source="bms_alarms", file_name="bad.csv", content="when,where,what\n1,2,3\n")
    create(w, w.store, w.wh, "materials", code="TAB-FP", name="Tablets 500 mg, 30 (demo)", kind="finished", unit="packs", storage="",
           shelf_life_months=36, controlled=False, gtin=None)
    erp = "customer,order_ref,product_code,quantity\nPharmacy One (demo),PO-1,TAB-FP,40\nPharmacy Two (demo),PO-2,NOPE,10\n"
    out = create(w, w.imp, w.gov, "imports", source="erp_orders", file_name="orders.csv", content=erp)
    assert (out["rows_imported"], out["rows_rejected"]) == (1, 1)
    with w.auth.request(w.store) as (db, st):
        orders = w.wh.records(db, st.principal, "dispatches")
    assert [(o["customer"], o["order_ref"]) for o in orders] == [("Pharmacy One (demo)", "PO-1")]
