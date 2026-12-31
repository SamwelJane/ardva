"""Facility and engineering end to end against a real PostgreSQL: assets and
whether they are fit for use; calibration out of tolerance with its deviation
and a second-person review; IQ, OQ and PQ in order, approved by QA;
preventive maintenance raised from a plan, done and verified, moving the plan
on; breakdowns, their causes and the reliability figures; and the tasks."""

from __future__ import annotations

import datetime as dt

import pytest

from app.domain.errors import Conflict, Forbidden, Invalid, SegregationOfDuties
from app.services.engineering import EngineeringService
from app.services.tasks import TaskService
from tests.pgutil import requires_pg
from tests.test_stream_c import SIG, act, create, get, world
from tests.test_training_library import person, switch_on

pytestmark = requires_pg
TODAY = dt.date.today()
NOW = dt.datetime.now(dt.timezone.utc)


@pytest.fixture(scope="module")
def w():
    x = world("ardva_engtest")
    assert switch_on(x, "engineering")["roles_added"] == 9
    x.eng = EngineeringService(x.auth, x.sig)
    x.tasks = TaskService(None, None, [x.eng])
    x.planner, _ = person(x, "planner.one", "Planner One", ["engineering_planner"])
    x.tech, _ = person(x, "tech.one", "Technician One", ["maintenance_technician"])
    x.tech2, _ = person(x, "tech.two", "Technician Two", ["maintenance_technician"])
    x.esup, _ = person(x, "esup.one", "Engineering Supervisor One", ["engineering_supervisor"])
    x.val, _ = person(x, "val.one", "Validation Engineer One", ["validation_engineer"])
    x.qae, _ = person(x, "qae.one", "QA Engineering One", ["qa_engineering"])
    x.user, _ = person(x, "user.one", "Equipment User One", ["equipment_user"])
    x.sampler, _ = person(x, "sampler.one", "Sampler One", ["em_sampler"])
    x.micro, _ = person(x, "micro.one", "Microbiologist One", ["em_reviewer"])
    x.cleaner, _ = person(x, "cleaner.one", "Cleaner One", ["cleaning_operator"])
    return x


def tasks(w, token):
    with w.auth.request(token) as (db, st):
        return w.tasks.for_user(db, st.principal)


def test_01_assets_and_calibration(w):
    with pytest.raises(Forbidden):
        create(w, w.tech, w.eng, "assets", number="BAL-01", name="Analytical balance", kind="instrument", location="QC lab",
               gmp_critical=True, calibration_days=180)
    bal = create(w, w.planner, w.eng, "assets", number="bal-01", name="Analytical balance", kind="instrument", location="QC lab",
                 gmp_critical=False, calibration_days=180)
    assert bal["number"] == "BAL-01"
    assert not get(w, w.eng, "assets", bal["id"], w.planner)["record"]["fit_for_use"], "never calibrated: not fit for use"
    assert [t["number"] for t in tasks(w, w.tech)["calibrations_due"]] == ["BAL-01"]
    pts = [{"point": "100 g", "nominal": 100, "as_found": 100.3, "as_left": 100.02, "tolerance": 0.1, "unit": "g"},
           {"point": "10 g", "nominal": 10, "as_found": 10.0, "tolerance": 0.05, "unit": "g"}]
    with pytest.raises(Invalid) as e:
        create(w, w.tech, w.eng, "calibrations", asset_number="BAL-01", points=pts, standard_ref="Weights W-7, certificate 2026-11",
               performed_on=TODAY, deviation_ref=None)
    assert e.value.code == "deviation_needed"
    c = create(w, w.tech, w.eng, "calibrations", asset_number="BAL-01", points=pts, standard_ref="Weights W-7, certificate 2026-11",
               performed_on=TODAY, deviation_ref="dev-2026-0040")
    assert c["result"] == "out_of_tolerance" and c["as_left_ok"]
    with pytest.raises(Forbidden):  # a technician does not review
        act(w, w.tech, w.eng, "calibrations", c["id"], "review", approve=True, review_note=None, **SIG)
    assert [x["number"] for x in tasks(w, w.esup)["calibrations_to_review"]] == [c["number"]]
    act(w, w.esup, w.eng, "calibrations", c["id"], "review", approve=True, review_note=None, **SIG)
    rec = get(w, w.eng, "assets", bal["id"], w.planner)["record"]
    assert rec["calibration_due"] == TODAY + dt.timedelta(days=180) and rec["fit_for_use"]
    bad = create(w, w.tech, w.eng, "calibrations", asset_number="BAL-01",
                 points=[{"nominal": 100, "as_found": 100.4, "tolerance": 0.1}], standard_ref="Weights W-7", performed_on=TODAY,
                 deviation_ref="DEV-2026-0041")
    with pytest.raises(Conflict) as e:
        act(w, w.esup, w.eng, "calibrations", bad["id"], "review", approve=True, review_note=None, **SIG)
    assert e.value.code == "as_left_out"
    act(w, w.esup, w.eng, "calibrations", bad["id"], "review", approve=False, review_note="Out of tolerance; balance taken out of use", **SIG)
    w.bal = bal


def test_02_qualification_in_order(w):
    tp = create(w, w.planner, w.eng, "assets", number="TP-01", name="Tablet press", kind="equipment", location="Compression 1",
                gmp_critical=True, calibration_days=None)
    w.tp = tp
    q = dict(protocol_ref="QP-TP-01", report_ref="QR-TP-01", deviations=[], valid_until=None,
             summary="Executed as written; all acceptance criteria met")
    with pytest.raises(Invalid):  # OQ before an approved IQ
        create(w, w.val, w.eng, "qualifications", asset_number="TP-01", stage="oq", executed_on=TODAY, outcome="pass", **q)
    iq = create(w, w.val, w.eng, "qualifications", asset_number="TP-01", stage="iq", executed_on=TODAY - dt.timedelta(days=30),
                outcome="pass", **q)
    with pytest.raises(Forbidden):
        act(w, w.val, w.eng, "qualifications", iq["id"], "decide", approve=True, approval_note=None, **SIG)
    act(w, w.qae, w.eng, "qualifications", iq["id"], "decide", approve=True, approval_note=None, **SIG)
    oq = create(w, w.val, w.eng, "qualifications", asset_number="TP-01", stage="oq", executed_on=TODAY - dt.timedelta(days=20),
                outcome="pass", **q)
    act(w, w.qae, w.eng, "qualifications", oq["id"], "decide", approve=True, approval_note=None, **SIG)
    with pytest.raises(Invalid):  # a PQ says how long it is valid
        create(w, w.val, w.eng, "qualifications", asset_number="TP-01", stage="pq", executed_on=TODAY, outcome="pass", **q)
    pq = create(w, w.val, w.eng, "qualifications", asset_number="TP-01", stage="pq", executed_on=TODAY - dt.timedelta(days=10),
                outcome="pass", **{**q, "valid_until": TODAY + dt.timedelta(days=365)})
    assert get(w, w.eng, "assets", tp["id"], w.planner)["record"]["qualification"] == "not_qualified"
    act(w, w.qae, w.eng, "qualifications", pq["id"], "decide", approve=True, approval_note=None, **SIG)
    rec = get(w, w.eng, "assets", tp["id"], w.planner)
    assert rec["record"]["qualification"] == "qualified" and rec["record"]["fit_for_use"]
    assert [x["stage"] for x in rec["children"]["qualifications"]] == ["pq", "oq", "iq"]
    assert tasks(w, w.val)["requalification_due"] == []


def test_03_preventive_maintenance(w):
    with pytest.raises(Forbidden):
        act(w, w.tech, w.eng, "assets", w.tp["id"], "add_plan", task="Lubricate and check punches", interval_days=30, next_due=TODAY)
    act(w, w.planner, w.eng, "assets", w.tp["id"], "add_plan", task="Lubricate and check punches", interval_days=30, next_due=TODAY)
    due = tasks(w, w.tech)["pm_due"]
    assert [x["asset_number"] for x in due] == ["TP-01"]
    wo = act(w, w.tech, w.eng, "assets", w.tp["id"], "raise_pm", child_id=due[0]["id"])
    with pytest.raises(Conflict):
        act(w, w.tech, w.eng, "assets", w.tp["id"], "raise_pm", child_id=due[0]["id"])
    assert tasks(w, w.tech)["pm_due"] == []
    with pytest.raises(Conflict):
        act(w, w.planner, w.eng, "work_orders", wo["id"], "cancel", reason="Not needed this month")
    act(w, w.tech, w.eng, "work_orders", wo["id"], "start")
    with pytest.raises(Invalid):
        act(w, w.tech, w.eng, "work_orders", wo["id"], "complete", work_done="Lubricated; punches in limits", parts_used=None,
            failure_cause=None, gmp_impact=None)
    act(w, w.tech, w.eng, "work_orders", wo["id"], "complete", work_done="Lubricated; punches within wear limits", parts_used="Grease G-2",
        failure_cause=None, gmp_impact=False)
    with pytest.raises(Forbidden):
        act(w, w.tech2, w.eng, "work_orders", wo["id"], "verify", verify_note=None, **SIG)
    both, _ = person(w, "techsup.one", "Technician Supervisor One", ["maintenance_technician", "engineering_supervisor"])
    w.both = both
    act(w, w.esup, w.eng, "work_orders", wo["id"], "verify", verify_note="Checked on the line", **SIG)
    plan = get(w, w.eng, "assets", w.tp["id"], w.planner)["children"]["plans"][0]
    assert plan["next_due"] == TODAY + dt.timedelta(days=30) and plan["open_work"] is None
    assert get(w, w.eng, "work_orders", wo["id"], w.planner)["signatures"][0]["meaning"] == "verified"


def test_04_breakdowns_and_reliability(w):
    with pytest.raises(Invalid):
        create(w, w.user, w.eng, "work_orders", asset_number="TP-01", kind="breakdown", description="Press stopped", priority="urgent",
               failed_at=None, change_ref=None)
    with pytest.raises(Invalid):
        create(w, w.user, w.eng, "work_orders", asset_number="TP-01", kind="modification", description="Fit a new feeder",
               priority="normal", failed_at=None, change_ref=None)
    b = create(w, w.user, w.eng, "work_orders", asset_number="TP-01", kind="breakdown", description="Press stopped with a feeder fault",
               priority="urgent", failed_at=NOW - dt.timedelta(hours=5), change_ref=None)
    assert not get(w, w.eng, "assets", w.tp["id"], w.planner)["record"]["fit_for_use"], "an open breakdown: not fit for use"
    assert b["number"] in [x["number"] for x in tasks(w, w.tech)["work_to_do"]]
    act(w, w.tech, w.eng, "work_orders", b["id"], "start")
    with pytest.raises(Invalid):
        act(w, w.tech, w.eng, "work_orders", b["id"], "complete", work_done="Replaced the feeder motor", parts_used=None,
            failure_cause=None, gmp_impact=False)
    act(w, w.tech, w.eng, "work_orders", b["id"], "complete", work_done="Replaced the feeder motor", parts_used="Motor M-11",
        failure_cause="Worn motor bearing", gmp_impact=False)
    with pytest.raises(Forbidden):  # the technician does not return or verify work
        act(w, w.tech, w.eng, "work_orders", b["id"], "return", verify_note="Do it again")
    act(w, w.esup, w.eng, "work_orders", b["id"], "return", verify_note="Guard not refitted")
    act(w, w.tech, w.eng, "work_orders", b["id"], "complete", work_done="Replaced the feeder motor; guard refitted", parts_used="Motor M-11",
        failure_cause="Worn motor bearing", gmp_impact=False)
    with pytest.raises(SegregationOfDuties):  # holding both roles does not let the technician verify their own work
        c = create(w, w.both, w.eng, "work_orders", asset_number="BAL-01", kind="corrective", description="Replace the draft shield",
                   priority="low", failed_at=None, change_ref=None)
        act(w, w.both, w.eng, "work_orders", c["id"], "start")
        act(w, w.both, w.eng, "work_orders", c["id"], "complete", work_done="Draft shield replaced", parts_used=None, failure_cause=None,
            gmp_impact=False)
        act(w, w.both, w.eng, "work_orders", c["id"], "verify", verify_note=None, **SIG)
    act(w, w.esup, w.eng, "work_orders", b["id"], "verify", verify_note=None, **SIG)
    got = get(w, w.eng, "work_orders", b["id"], w.planner)["record"]
    assert got["status"] == "verified" and 4.9 < float(got["downtime_hours"]) < 5.2
    assert get(w, w.eng, "assets", w.tp["id"], w.planner)["record"]["fit_for_use"]
    with w.auth.request(w.planner) as (db, st):
        rel = w.eng.reliability(db, st.principal, 12)
    tp = next(r for r in rel if r["number"] == "TP-01")
    assert tp["failures"] == 1 and tp["method"] == "means_only" and 0.999 < tp["availability"] < 1
    assert 4.9 < tp["mttr_hours"] < 5.2


def test_05_monitoring_and_excursions(w):
    with pytest.raises(Invalid):  # the upper action limit is needed
        create(w, w.micro, w.eng, "points", code="B1-SP-01", name="Settle plate at the needles", area="Room B1", grade="B", kind="viable",
               unit="CFU/4 h", direction="upper", alert_low=None, alert_high=3, action_low=None, action_high=None, frequency_days=1,
               asset_number=None)
    pt = create(w, w.micro, w.eng, "points", code="b1-sp-01", name="Settle plate at the needles", area="Room B1", grade="B", kind="viable",
                unit="CFU/4 h", direction="upper", alert_low=2, alert_high=3, action_low=None, action_high=5, frequency_days=1,
                asset_number=None)
    assert [x["number"] for x in tasks(w, w.sampler)["monitoring_due"]] == ["B1-SP-01"], "never sampled: due"
    for v in [0, 1, 0, 2, 1, 0, 1, 0]:
        out = act(w, w.sampler, w.eng, "points", pt["id"], "record", value=v, sampled_at=None, comment=None)
        assert out["level"] == "within"
    assert tasks(w, w.sampler)["monitoring_due"] == []
    out = act(w, w.sampler, w.eng, "points", pt["id"], "record", value=7, sampled_at=None, comment="Intervention at the needles")
    assert out["level"] == "action" and out["excursion"] == "open"
    got = get(w, w.eng, "points", pt["id"], w.micro)
    assert got["record"]["alert_low"] is None, "an upper-limit point keeps only its upper limits"
    trend = got["children"]["trend"][0]
    assert trend["n"] == 9 and trend["points"][-1]["rules"] == [1] and trend["action_high"] == 5
    res = got["children"]["results"][0]
    assert [x["number"] for x in tasks(w, w.micro)["excursions_to_assess"]] == ["B1-SP-01"]
    with pytest.raises(Invalid) as e:
        act(w, w.micro, w.eng, "points", pt["id"], "assess", child_id=res["id"], assessment="Operator intervention; isolate identified",
            deviation_ref=None)
    assert e.value.code == "deviation_needed"
    act(w, w.micro, w.eng, "points", pt["id"], "assess", child_id=res["id"], assessment="Operator intervention; isolate identified",
        deviation_ref="DEV-2026-0050")
    with pytest.raises(Forbidden):
        act(w, w.micro, w.eng, "points", pt["id"], "close", child_id=res["id"], **SIG)
    assert len(tasks(w, w.qae)["excursions_to_close"]) == 1
    act(w, w.qae, w.eng, "points", pt["id"], "close", child_id=res["id"], **SIG)
    assert get(w, w.eng, "points", pt["id"], w.micro)["children"]["results"][0]["excursion"] == "closed"


def test_06_cleaning_pest_control_and_waste(w):
    with pytest.raises(Invalid):
        create(w, w.cleaner, w.eng, "cleanings", asset_number="TP-01", cleaning_type="change_over", previous_product=None,
               sop_ref="SOP-ENG-010", agent=None, hold_hours=72)
    c = create(w, w.cleaner, w.eng, "cleanings", asset_number="TP-01", cleaning_type="change_over", previous_product="Product A (demo)",
               sop_ref="SOP-ENG-010", agent="Detergent D-1, then purified water", hold_hours=72)
    assert [x["number"] for x in tasks(w, w.esup)["cleanings_to_check"]] == [c["number"]]
    act(w, w.esup, w.eng, "cleanings", c["id"], "check", clean=True, check_note=None)
    rec = get(w, w.eng, "cleanings", c["id"], w.planner)["record"]
    assert rec["status"] == "checked" and not rec["expired"]
    assert get(w, w.eng, "assets", w.tp["id"], w.planner)["children"]["cleaning"][0]["clean"]
    with pytest.raises(Invalid):
        create(w, w.micro, w.eng, "stations", code="INT-01", location="Dispensary", kind="rodent_bait", zone="internal_gmp")
    st = create(w, w.micro, w.eng, "stations", code="EXT-01", location="Loading bay wall", kind="rodent_bait", zone="external")
    def pest(**data):  # "action" is also the step's name in act(), so call the service
        with w.auth.request(w.sampler) as (db, s):
            return w.eng.act(db, s, "stations", st["id"], "check", data, None)

    with pytest.raises(Invalid):
        pest(activity="high", count=3, action=None)
    pest(activity="high", count=3, action="Bait replaced; door seal reported")
    assert get(w, w.eng, "stations", st["id"], w.micro)["children"]["checks"][0]["activity"] == "high"
    ws = create(w, w.planner, w.eng, "waste", category="pharmaceutical", description="Rejected tablets (demo)", quantity=25, unit="kg",
                source_ref="LOT-2026-00009", location="Waste store")
    with pytest.raises(Invalid) as e:
        act(w, w.planner, w.eng, "waste", ws["id"], "hand_over", contractor="Licensed Waste One (demo)", consignment_note=None)
    assert e.value.code == "consignment_needed"
    act(w, w.planner, w.eng, "waste", ws["id"], "hand_over", contractor="Licensed Waste One (demo)", consignment_note="CN-7781")
    assert [x["number"] for x in tasks(w, w.planner)["waste_to_close"]] == [ws["number"]]
    with pytest.raises(Invalid):
        act(w, w.planner, w.eng, "waste", ws["id"], "close", certificate_ref=None)
    act(w, w.planner, w.eng, "waste", ws["id"], "close", certificate_ref="DC-2026-114")
    assert get(w, w.eng, "waste", ws["id"], w.planner)["record"]["status"] == "closed"
