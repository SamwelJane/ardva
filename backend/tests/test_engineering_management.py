"""The third part of facility and engineering against a real PostgreSQL, through the API's own request models: areas, registered
standards, planning, permits, checklists, hours, impact assessments, tests against requirements, spare parts, cleaning plans, linked
documents, the overview, calendar, reports, scanning and labels. The controls are also tried by the wrong person and out of turn."""

from __future__ import annotations

import datetime as dt
import uuid

import pytest

from app.api.v1 import engineering as api
from app.domain import reliability
from app.domain.errors import Conflict, DomainError, Forbidden, Invalid, NotFound, SegregationOfDuties
from app.services.common import Pending
from app.services.eng_insight import REPORTS
from app.services.engineering import EngineeringService
from app.services.overview import OverviewService
from app.services.quality_records import QualityRecordsService
from app.services.tasks import TaskService
from app.services.warehouse import WarehouseService
from tests.pgutil import requires_pg
from tests.test_stream_c import SIG, world
from tests.test_training_library import person, switch_on

pytestmark = requires_pg
TODAY = dt.date.today()
NOW = dt.datetime.now(dt.timezone.utc)
DAY = dt.timedelta(days=1)


@pytest.fixture(scope="module")
def w():
    x = world("ardva_engmgmttest")
    assert switch_on(x, "engineering")["roles_added"] == 9
    x.eng, x.wh, x.q = EngineeringService(x.auth, x.sig), WarehouseService(x.auth, x.sig), QualityRecordsService(x.auth, x.sig)
    x.tasks = TaskService(None, None, [x.eng])
    x.planner, _ = person(x, "planner.one", "Planner One", ["engineering_planner"])
    x.tech, x.tech_id = person(x, "tech.one", "Technician One", ["maintenance_technician"])
    x.tech2, x.tech2_id = person(x, "tech.two", "Technician Two", ["maintenance_technician"])
    x.esup, x.esup_id = person(x, "esup.one", "Engineering Supervisor One", ["engineering_supervisor"])
    x.val, _ = person(x, "val.one", "Validation Engineer One", ["validation_engineer"])
    x.qae, _ = person(x, "qae.one", "QA Engineering One", ["qa_engineering"])
    x.user, _ = person(x, "user.one", "Equipment User One", ["equipment_user"])
    return x


def new(w, token, kind, /, **data):
    with w.auth.request(token) as (db, st):
        return w.eng.create(db, st.principal, kind, api.CREATE[kind].model_validate(data).model_dump())


def get(w, kind, rid, token=None):
    with w.auth.request(token or w.esup) as (db, st):
        return w.eng.get(db, st.principal, kind, rid)


def step(w, token, kind, rid, name, /, **data):
    model = api.STEPS[(kind, name)]
    if "row_version" in model.model_fields and "row_version" not in data:
        data["row_version"] = get(w, kind, rid)["record"]["row_version"]
    pending = Pending()
    with w.auth.request(token) as (db, st):
        out = w.eng.act(db, st, kind, rid, name, model.model_validate(data).model_dump(), pending)
    pending.raise_if_any()
    return out


def ask(w, token, name, /, *args):
    with w.auth.request(token) as (db, st):
        return getattr(w.eng, name)(db, st.principal, *args)


def tasks(w, token):
    with w.auth.request(token) as (db, st):
        return w.tasks.for_user(db, st.principal)


def condition(w, rid):
    r = get(w, "assets", rid)["record"]
    return r["condition"], r["blocks"]


def test_01_areas_and_asset_details(w):
    with pytest.raises(Forbidden):
        new(w, w.tech, "areas", code="S1", name="Main site", kind="site")
    site = new(w, w.planner, "areas", code="s1", name="Main site", kind="site")
    assert site["number"] == "S1"
    with pytest.raises(Invalid) as e:
        new(w, w.planner, "areas", code="R1", name="Compression 1", kind="room")
    assert e.value.code == "area_order"
    w.room = new(w, w.planner, "areas", code="R1", name="Compression 1", kind="room", parent_id=site["id"], grade="D")
    w.room2 = new(w, w.planner, "areas", code="R2", name="Compression 2", kind="room", parent_id=site["id"], grade="D")
    w.tp = new(w, w.planner, "assets", number="TP-01", name="Tablet press", kind="equipment", location="Compression 1", gmp_critical=True, area_id=w.room["id"])
    w.lc = new(w, w.planner, "assets", number="LC-01", name="Load cell", kind="instrument", location="Compression 1", gmp_critical=False, calibration_days=90)
    step(w, w.planner, "assets", w.lc["id"], "details", location="Compression 1", area_id=w.room["id"], parent_number="tp-01", owner_id=w.esup_id, intended_use="Measures the compression force",
         warranty_until=TODAY + 5 * DAY, reason="Details completed")
    with pytest.raises(DomainError):
        step(w, w.planner, "assets", w.tp["id"], "details", location="Compression 1", parent_number="LC-01", reason="Wrong way round")
    with pytest.raises(ValueError):  # a rating without a reason worth reading is refused by the request model
        step(w, w.planner, "assets", w.tp["id"], "rate", criticality="high", criticality_basis="hm")
    step(w, w.planner, "assets", w.tp["id"], "rate", criticality="high", criticality_basis="Direct product contact, no second press")
    got = get(w, "assets", w.tp["id"])
    assert got["record"]["area_path"] == "Main site / Compression 1" and got["record"]["criticality"] == "high"
    assert [c["number"] for c in got["children"]["components"]] == ["LC-01"]
    inside = get(w, "areas", w.room["id"])["children"]["assets"]
    assert [a["number"] for a in inside] == ["LC-01", "TP-01"]


def test_02_calibration_with_a_registered_standard(w):
    points = [{"nominal": 10, "as_found": 10.0, "tolerance": 0.1}]
    with pytest.raises(Invalid) as e:  # nothing named at all
        new(w, w.tech, "calibrations", asset_number="LC-01", points=points, performed_on=TODAY)
    assert "standard_ref" in e.value.details["fields"]
    s = new(w, w.planner, "standards", name="Reference load cell", measures="Force, 0 to 50 kN")
    assert get(w, "standards", s["id"])["record"]["status"] == "expired", "without a certificate it cannot be used"
    with pytest.raises(Invalid) as e:
        new(w, w.tech, "calibrations", asset_number="LC-01", points=points, performed_on=TODAY, standard_id=s["id"])
    assert e.value.code == "standard_expired"
    step(w, w.esup, "standards", s["id"], "add_certificate", certificate_no="NL-7", issued_by="National laboratory", traceable_to="SI units", calibrated_on=TODAY - 30 * DAY, valid_until=TODAY + 20 * DAY)
    assert [x["number"] for x in tasks(w, w.esup)["standards_expiring"]] == [s["number"]]
    with pytest.raises(Invalid) as e:  # the register is in use now, so writing a name by hand is not enough
        new(w, w.tech, "calibrations", asset_number="LC-01", points=points, performed_on=TODAY, standard_ref="My own weights")
    assert e.value.code == "standard_needed"
    with pytest.raises(Invalid):
        new(w, w.tech, "calibrations", asset_number="LC-01", points=points, performed_on=TODAY, provider_id=uuid.uuid4(), certificate_ref="X-1")
    c = new(w, w.tech, "calibrations", asset_number="LC-01", points=points, performed_on=TODAY - 2 * DAY, standard_id=s["id"])
    rec = get(w, "calibrations", c["id"])["record"]
    assert rec["standard_ref"].endswith("certificate NL-7") and rec["standard_number"] == s["number"]
    step(w, w.esup, "calibrations", c["id"], "review", approve=True, **SIG)
    assert condition(w, w.lc["id"])[1] == []
    assert [u["asset_number"] for u in get(w, "standards", s["id"])["children"]["used"]] == ["LC-01"]


def qualify(w, number, *stages):
    for stage, kw in stages:
        q = new(w, w.val, "qualifications", asset_number=number, stage=stage, protocol_ref="QP-1", report_ref="QR-1", executed_on=TODAY, outcome="pass", summary="All criteria were met", **kw)
        step(w, w.qae, "qualifications", q["id"], "decide", approve=True, **SIG)


def test_03_plan_permit_checklist_and_impact(w):
    qualify(w, "TP-01", ("iq", {}), ("oq", {}), ("pq", {"valid_until": TODAY + 300 * DAY}))
    assert condition(w, w.tp["id"]) == ("fit", [])
    step(w, w.planner, "assets", w.tp["id"], "add_plan", task="Quarterly service", interval_days=90, next_due=TODAY, checklist=["Guards in place", " ", 'Oil "A", level'], planned_hours=4, permit_needed=True)
    plan = get(w, "assets", w.tp["id"])["children"]["plans"][0]
    wo = step(w, w.planner, "assets", w.tp["id"], "raise_pm", child_id=plan["id"])
    wid = wo["id"]
    assert [x["number"] for x in tasks(w, w.planner)["work_to_plan"]] == [wo["number"]]
    with pytest.raises(Forbidden):
        step(w, w.tech, "work_orders", wid, "plan", assigned_to=w.tech_id, permit_needed=True)
    with pytest.raises(Invalid) as e:  # the supervisor's role does not carry out maintenance
        step(w, w.planner, "work_orders", wid, "plan", assigned_to=w.esup_id, permit_needed=True)
    assert "assigned_to" in e.value.details["fields"]
    step(w, w.planner, "work_orders", wid, "plan", assigned_to=w.tech_id, planned_on=TODAY, due_on=TODAY + DAY, planned_hours=4, permit_needed=True)
    assert tasks(w, w.tech2)["work_to_do"] == [] and len(tasks(w, w.tech)["work_to_do"]) == 1, "assigned work is one person's"
    with pytest.raises(Conflict) as e:
        step(w, w.tech2, "work_orders", wid, "start")
    assert e.value.code == "assigned_to_other"
    with pytest.raises(DomainError, match="needs a permit"):
        step(w, w.tech, "work_orders", wid, "start")
    base = dict(work_order_number=wo["number"].lower(), kind="isolation", hazards="Moving parts", precautions="Lock and tag", valid_from=NOW - dt.timedelta(hours=1))
    with pytest.raises(Invalid):
        new(w, w.tech, "permits", valid_to=NOW + 8 * DAY, isolations=[{"point": "Main switch", "method": "Locked off"}], **base)
    with pytest.raises(Invalid) as e:
        new(w, w.tech, "permits", valid_to=NOW + DAY, **base)
    assert "isolations" in e.value.details["fields"]
    permit = new(w, w.tech, "permits", valid_to=NOW + DAY, isolations=[{"point": "Main switch", "method": "Locked off", "lock": "L-7"}], **base)
    with pytest.raises(Forbidden):
        step(w, w.tech2, "permits", permit["id"], "issue", **SIG)
    assert [x["number"] for x in tasks(w, w.esup)["permits_to_issue"]] == [permit["number"]]
    step(w, w.esup, "permits", permit["id"], "issue", **SIG)
    step(w, w.tech, "work_orders", wid, "hold", reason="Waiting for the oil")
    assert get(w, "work_orders", wid)["record"]["on_hold"] and tasks(w, w.tech)["work_to_do"] == []
    step(w, w.tech, "work_orders", wid, "resume")
    step(w, w.tech, "work_orders", wid, "start")
    assert condition(w, w.tp["id"]) == ("under_maintenance", ["under_maintenance"])
    checks = get(w, "work_orders", wid)["children"]["checks"]
    assert [c["item"] for c in checks] == ["Guards in place", 'Oil "A", level']
    with pytest.raises(Invalid):
        step(w, w.tech, "work_orders", wid, "check", child_id=checks[1]["id"], result="not_ok")
    step(w, w.tech, "work_orders", wid, "check", child_id=checks[1]["id"], result="not_ok", remark="Topped up 0.2 l")
    done = dict(work_done="Serviced as planned; upper punches replaced", gmp_impact=True)
    with pytest.raises(DomainError, match="every item"):
        step(w, w.tech, "work_orders", wid, "complete", **done)
    assert step(w, w.tech, "work_orders", wid, "check_rest")["answered"] == 1
    step(w, w.tech, "work_orders", wid, "add_labour", worked_on=TODAY, hours="3.5")
    step(w, w.tech, "work_orders", wid, "add_labour", worked_on=TODAY, hours="1", outside="Fitter of the maker")
    with pytest.raises(DomainError, match="permit is closed"):
        step(w, w.tech, "work_orders", wid, "complete", **done)
    with pytest.raises(Invalid):
        step(w, w.esup, "permits", permit["id"], "close", all_clear=False, close_note="Locks removed")
    step(w, w.esup, "permits", permit["id"], "close", all_clear=True, close_note="Locks removed, area clean")
    step(w, w.tech, "work_orders", wid, "complete", **done)
    assert condition(w, w.tp["id"]) == ("awaiting_release", ["work_to_verify"])
    step(w, w.esup, "work_orders", wid, "verify", **SIG)
    got = get(w, "work_orders", wid)
    assert float(got["record"]["labour_hours"]) == 4.5 and got["record"]["impact_status"] == "open"
    assert condition(w, w.tp["id"]) == ("awaiting_release", ["impact_to_assess"]), "verified work that affects GMP is assessed first"
    iid = got["record"]["impact_id"]
    assert len(tasks(w, w.val)["impacts_to_assess"]) == 1
    with pytest.raises(Invalid) as e:
        step(w, w.val, "impacts", iid, "assess", assessment="Punches changed the force", conclusion="requalify", batches=["B-1"])
    assert "deviation_ref" in e.value.details["fields"]
    step(w, w.val, "impacts", iid, "assess", assessment="New punches change the compression force", conclusion="requalify")
    with pytest.raises(Forbidden):
        step(w, w.val, "impacts", iid, "close", **SIG)
    step(w, w.qae, "impacts", iid, "return", reason="Say which punches")
    step(w, w.val, "impacts", iid, "assess", assessment="Upper punches 1 to 16 changed; force to be shown again", conclusion="requalify")
    step(w, w.qae, "impacts", iid, "close", **SIG)
    assert condition(w, w.tp["id"]) == ("not_fit", ["requalification_needed"])
    qualify(w, "TP-01", ("requalification", {"valid_until": TODAY + 365 * DAY}))
    assert condition(w, w.tp["id"]) == ("fit", [])


def test_04_out_of_service_and_back(w):
    with pytest.raises(Forbidden):
        step(w, w.tech, "assets", w.tp["id"], "status", status="out_of_service", reason="Unusual noise")
    step(w, w.esup, "assets", w.tp["id"], "status", status="out_of_service", reason="Unusual noise")
    with pytest.raises(Forbidden):  # keeping the register does not release equipment
        step(w, w.planner, "assets", w.tp["id"], "status", status="active", reason="Sounds fine", **SIG)
    with pytest.raises(SegregationOfDuties):
        step(w, w.esup, "assets", w.tp["id"], "status", status="active", reason="Sounds fine", **SIG)
    with pytest.raises(DomainError):  # QA, but without a signature
        step(w, w.qae, "assets", w.tp["id"], "status", status="active", reason="Checked and in order")
    assert condition(w, w.tp["id"])[0] == "out_of_service"
    step(w, w.qae, "assets", w.tp["id"], "status", status="active", reason="Checked and in order", **SIG)
    got = get(w, "assets", w.tp["id"])
    assert got["record"]["condition"] == "fit" and got["signatures"][0]["meaning"] == "released"
    b = new(w, w.user, "work_orders", asset_number="TP-01", kind="breakdown", description="Press stopped", priority="urgent", failed_at=NOW)
    with pytest.raises(Forbidden):
        step(w, w.user, "work_orders", b["id"], "cancel", reason="Reported by mistake")
    step(w, w.esup, "work_orders", b["id"], "cancel", reason="It was the emergency stop, no fault")
    assert condition(w, w.tp["id"])[0] == "fit"


def test_05_requirements_and_tests(w):
    step(w, w.val, "assets", w.tp["id"], "add_requirement", ref="ur-1", text="Force between 5 and 50 kN", critical=True)
    with pytest.raises(Invalid):
        step(w, w.val, "assets", w.tp["id"], "add_requirement", ref="UR-1", text="Something else entirely")
    q = new(w, w.val, "qualifications", asset_number="TP-01", stage="requalification", protocol_ref="QP-2", report_ref="QR-2", executed_on=TODAY, outcome="pass", valid_until=TODAY + 365 * DAY,
            summary="Force range shown again")
    test = dict(title="Force range", criterion="5 to 50 kN", result="4.9 to 50.3 kN")
    with pytest.raises(Invalid):
        step(w, w.val, "qualifications", q["id"], "add_test", outcome="pass", requirement_ref="UR-9", **test)
    with pytest.raises(Invalid) as e:
        step(w, w.val, "qualifications", q["id"], "add_test", outcome="fail", requirement_ref="UR-1", **test)
    assert e.value.code == "deviation_needed"
    step(w, w.val, "qualifications", q["id"], "add_test", outcome="pass", requirement_ref="UR-1", evidence_ref="Print-out 12", **test)
    step(w, w.qae, "qualifications", q["id"], "decide", approve=True, **SIG)
    r = get(w, "assets", w.tp["id"])["children"]["requirements"][0]
    assert (r["ref"], r["outcome"], r["qualification_number"]) == ("UR-1", "pass", q["number"])
    with pytest.raises(DomainError):  # QA has decided
        step(w, w.val, "qualifications", q["id"], "add_test", outcome="pass", **test)


def test_06_cleaning_pest_waste_and_places(w):
    step(w, w.planner, "assets", w.tp["id"], "add_cleaning_plan", cleaning_type="routine", every_hours=24, starts_at=NOW - 3 * DAY, sop_ref="SOP-CLN-1", hold_hours=72)
    with pytest.raises(Conflict):
        step(w, w.planner, "assets", w.tp["id"], "add_cleaning_plan", cleaning_type="routine", every_hours=12, sop_ref="SOP-CLN-1", hold_hours=72)
    assert get(w, "assets", w.tp["id"])["record"]["warnings"] == ["cleaning_overdue"] and condition(w, w.tp["id"])[0] == "attention"
    missed = ask(w, w.esup, "report", "missed_cleaning", None, None)["rows"]
    assert missed[0]["number"] == "TP-01" and missed[0]["next"] is None and 47 < float(missed[0]["hours_late"]) < 49
    ws = new(w, w.planner, "waste", category="pharmaceutical", description="Rejected tablets", quantity=5, unit="kg", location="Waste store")
    with pytest.raises(Invalid):
        step(w, w.planner, "waste", ws["id"], "hand_over", contractor_id=uuid.uuid4(), consignment_note="CN-1")
    with pytest.raises(Invalid):
        step(w, w.planner, "waste", ws["id"], "hand_over", consignment_note="CN-1")


def test_07_spare_parts_come_from_the_warehouse(w):
    with w.auth.request(w.store) as (db, st):
        m = w.wh.create(db, st.principal, "materials", dict(code="PUNCH-8", name="Upper punch 8 mm", kind="other", unit="units", storage="", shelf_life_months=120, controlled=False))
    step(w, w.planner, "assets", w.tp["id"], "add_part", material_id=m["id"], quantity="16", note="One set")
    with pytest.raises(Conflict):
        step(w, w.planner, "assets", w.tp["id"], "add_part", material_id=m["id"], quantity="1")
    with w.auth.request(w.planner) as (db, st):
        sees_stock = any(g.permission == "stock.read" for g in st.principal.grants)
    parts = get(w, "assets", w.tp["id"], w.planner)["children"]["parts"]
    assert len(parts) == (1 if sees_stock else 0), "stock is shown to those who may read the warehouse"
    names = {r["code"] for r in ask(w, w.planner, "report_list")}
    assert ("parts" in names) == sees_stock


def test_08_overview_calendar_utilities_scan_label(w):
    o = ask(w, w.esup, "overview")
    c = o["counts"]
    assert (c["assets"], c["critical"], c["critical_not_fit"], c["cleaning_overdue"], c["standards"]) == (2, 1, 0, 1, 1) and len(o["months"]) == 12
    cal = ask(w, w.esup, "calendar", TODAY, TODAY + 120 * DAY)
    kinds = {i["kind"] for i in cal["items"]}
    assert {"calibration", "maintenance", "standard", "warranty"} <= kinds and [i["kind"] for i in cal["late"]] == ["cleaning"]
    with pytest.raises(Invalid):
        ask(w, w.esup, "calendar", TODAY, TODAY - DAY)
    assert ask(w, w.esup, "utilities") == {"utilities": [], "other_points": []}
    assert [f["kind"] for f in ask(w, w.esup, "scan", " tp-01 ")["found"]] == ["assets"]
    assert ask(w, w.esup, "scan", "NOPE-9")["found"] == []
    name, pdf = ask(w, w.esup, "label", w.tp["id"])
    assert name == "TP-01-label.pdf" and pdf.startswith(b"%PDF")
    with w.auth.request(w.esup) as (db, st):
        assert {r["kind"] for r in OverviewService().find(db, st.principal, "Compression")} == {"areas"}
    for code in REPORTS:
        if code != "parts":
            assert ask(w, w.esup, "report", code, None, None)["title"], code
    assert ask(w, w.esup, "report", "labour", None, None)["rows"][0]["person"] == "Fitter of the maker"
    with pytest.raises(NotFound):
        ask(w, w.esup, "report", "nothing", None, None)
    assert {r["value"] for r in ask(w, w.planner, "lookups", "technicians")} == {str(w.tech_id), str(w.tech2_id)}


def test_09_moving_a_qualified_asset(w):
    step(w, w.planner, "assets", w.tp["id"], "details", location="Compression 2", area_id=w.room2["id"], reason="Moved to the new room")
    assert condition(w, w.tp["id"]) == ("awaiting_release", ["impact_to_assess"])
    mine = new(w, w.val, "impacts", asset_number="LC-01", description="Dropped during cleaning", event_on=TODAY, blocks_use=True)
    assert condition(w, w.lc["id"])[1] == ["impact_to_assess"] and mine["number"].startswith("IMP-")


def test_10_reliability_range_by_hand():
    low, high = reliability.mtbf_range(5, 1000.0)  # chi-square tables: 21.03 (0.95; 12) and 3.940 (0.05; 10)
    assert low == pytest.approx(2000 / 21.03, rel=0.01) and high == pytest.approx(2000 / 3.940, rel=0.01)
    assert reliability.mtbf_range(0, 1000.0)[1] is None
    start = NOW - 400 * DAY
    events = [(start + d * DAY, start + d * DAY + dt.timedelta(hours=2)) for d in (60, 130, 180, 260, 330)]
    chance = reliability.chance_of_failure(events, start, NOW, 30)
    assert chance is not None and 0.5 < chance < 1, "70 days after the last of failures about 66 days apart"
    assert reliability.chance_of_failure(events[:4], start, NOW, 30) is None, "four breakdowns are too few to say anything"
