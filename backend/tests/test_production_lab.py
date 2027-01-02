"""Production and the QC laboratory, the third part, against a real PostgreSQL through the API's own request models: orders and the
plan, weighing, in-process readings, corrections, reconciliation, yield, holds and review; receipt, assignment, calculated results,
instruments, reagents and corrections in the laboratory; what keeps a batch from being released; reports, prints and settings.
Every control is also tried by the wrong person, out of turn, or with the wrong record."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal as D

import pytest

from app.api.v1 import production_models as api
from app.db.base import Context
from app.domain.errors import DomainError, Forbidden
from app.services.common import Pending
from app.services.engineering import EngineeringService
from app.services.overview import OverviewService
from app.services.personnel import PersonnelService
from app.services.production_insight import CHOICES, REPORTS
from app.services.quality import QualityService
from app.services.tasks import TaskService
from tests.pgutil import requires_pg
from tests.pgwire import WireTxFactory
from tests.test_stream_c import SIG, create, world
from tests.test_stream_c import act as raw_act
from tests.test_training_library import person, switch_on

pytestmark = requires_pg
DB = "ardva_prodlabtest"
TODAY = dt.date.today()
NOW = dt.datetime.now(dt.timezone.utc)
LATER = TODAY + dt.timedelta(days=700)


@pytest.fixture(scope="module")
def w():
    x = world(DB)
    switch_on(x, "engineering")
    switch_on(x, "quality")
    x.eng, x.q = EngineeringService(x.auth, x.sig), QualityService(x.auth, x.sig)
    x.tasks = TaskService(None, None, [x.wh, x.pr])
    x.planner, x.planner_id = person(x, "planner.one", "Planner One", ["production_planner"])
    x.boss, _ = person(x, "boss.one", "Production Manager One", ["production_manager"])
    x.labboss, _ = person(x, "labboss.one", "QC Manager One", ["qc_manager"])
    x.op2, x.op2_id = person(x, "operator.two", "Operator Two", ["production_operator"])
    x.analyst2, x.analyst2_id = person(x, "analyst.two", "Analyst Two", ["qc_analyst"])
    x.quality, _ = person(x, "quality.one", "Quality One", ["qa_officer"])
    x.eplan, _ = person(x, "eplan.one", "Engineering Planner", ["engineering_planner"])
    x.tech, _ = person(x, "tech.one", "Technician One", ["maintenance_technician"])
    x.esup, _ = person(x, "esup.one", "Engineering Supervisor", ["engineering_supervisor"])
    return x


def new(w, token, kind, /, **data):
    with w.auth.request(token) as (db, st):
        return w.pr.create(db, st.principal, kind, api.CREATE[kind].model_validate(data).model_dump())


def get(w, kind, rid, token=None):
    with w.auth.request(token or w.boss) as (db, st):
        return w.pr.get(db, st.principal, kind, rid)


def act(w, token, kind, rid, action, /, **data):
    model, pending = api.STEPS[(kind, action)], Pending()
    if "row_version" in model.model_fields and "row_version" not in data:
        data["row_version"] = get(w, kind, rid)["record"]["row_version"]
    with w.auth.request(token) as (db, st):
        out = w.pr.act(db, st, kind, rid, action, model.model_validate(data).model_dump(), pending)
    pending.raise_if_any()
    return out


def ask(w, token, name, /, *args, **kw):
    with w.auth.request(token) as (db, st):
        return getattr(w.pr, name)(db, st.principal, *args, **kw)


def refused(code, fn, /, *args, **kw):
    with pytest.raises(DomainError) as e:
        fn(*args, **kw)
    assert e.value.code == code, f"{e.value.code}: {e.value}"


def todo(w, token):
    with w.auth.request(token) as (db, st):
        return w.tasks.for_user(db, st.principal)


def lot(w, material, qty, release=True):
    x = create(w, w.store, w.wh, "lots", material_code=material, supplier_name="API Maker Ltd", supplier_lot="S-1", received_qty=D(qty), expiry_date=LATER, location="Q-01")
    if release:
        s = new(w, w.analyst, "samples", spec_code=f"RM-{material}", source_kind="lot", source_ref=x["number"])
        act(w, w.analyst, "samples", s["id"], "enter_result", test_key="identity", text_value="Conforms")
        act(w, w.analyst, "samples", s["id"], "submit")
        act(w, w.reviewer, "samples", s["id"], "review", approve=True, **SIG)
        raw_act(w, w.qa, w.wh, "lots", x["id"], "release", note="Certificate reviewed", **SIG)
    return x


def spec(w, code, subject, tests, **more):
    s = new(w, w.reviewer, "specs", code=code, subject=subject, tests=tests, **more)
    act(w, w.qa, "specs", s["id"], "approve", **SIG)
    return s


def steps(w, batch_id):
    return get(w, "batches", batch_id)["children"]["steps"]


def record(w, token, batch_id, n, **data):
    s = steps(w, batch_id)[n - 1]
    return act(w, token, "batches", batch_id, "record_step", child_id=s["id"], row_version=s["row_version"], **data)


def approved_sample(w, batch_number, value=99.5):
    s = new(w, w.analyst, "samples", spec_code="FP-TAB", source_kind="batch", source_ref=batch_number)
    act(w, w.analyst, "samples", s["id"], "enter_result", test_key="assay", replicates=[value, value, value])
    act(w, w.analyst, "samples", s["id"], "submit")
    act(w, w.reviewer, "samples", s["id"], "review", approve=True, **SIG)
    return s


def deviation(w, title="Weight outside limits"):
    with w.auth.request(w.quality) as (db, st):
        return w.q.report(db, st.principal, title=title, description="Seen during compression of the batch", category="process", department_id=None, location=None, batches=[], occurred_at=NOW,
                          discovered_at=NOW, immediate_action="Machine stopped")["number"]


def test_01_masters_equipment_and_reagents(w):
    for code, name, kind, unit in (("API", "Active", "active_substance", "kg"), ("OTHER", "Another", "excipient", "kg")):
        create(w, w.store, w.wh, "materials", code=code, name=name, kind=kind, unit=unit, storage="", shelf_life_months=24, controlled=False)
        spec(w, f"RM-{code}", name, [{"name": "Identity", "expected": "Conforms"}], material_code=code)
    w.lots = [lot(w, "API", "30"), lot(w, "API", "50")]
    w.other = lot(w, "OTHER", "10", release=False)
    for number, name, kind, days in (("LINE-1", "Line one", "equipment", None), ("BAL-1", "Balance one", "instrument", 180), ("BAL-2", "Balance two", "instrument", 180)):
        x = create(w, w.eplan, w.eng, "assets", number=number, name=name, kind=kind, location="Room 1", gmp_critical=False, calibration_days=days)
        setattr(w, number.replace("-", "").lower(), x["id"])
    c = create(w, w.tech, w.eng, "calibrations", asset_number="BAL-1", points=[{"nominal": 100, "as_found": 100, "tolerance": 0.1}], standard_ref="Weights W-7", performed_on=TODAY, deviation_ref=None)
    raw_act(w, w.esup, w.eng, "calibrations", c["id"], "review", approve=True, review_note=None, **SIG)
    refused("bad_tests", new, w, w.reviewer, "specs", code="X1", subject="Trial", tests=[{"name": "Assay", "min": 1, "calc": "titration", "replicates": 2}])
    refused("bad_tests", new, w, w.reviewer, "specs", code="X1", subject="Trial", tests=[{"name": "Assay", "min": 1, "max_rsd": 2}])
    spec(w, "FP-TAB", "Tablets", [{"name": "Assay", "unit": "%", "min": 95, "max": 105, "decimals": 1, "replicates": 3, "max_rsd": 2}])
    spec(w, "FP-WET", "Tablets, water and titre", [{"name": "Water", "unit": "%", "max": 5, "decimals": 2, "calc": "loss_on_drying", "instrument": True}, {"name": "Look", "expected": "White"}])
    refused("bad_record", new, w, w.sup, "mbrs", code="TAB", product="Tablets", batch_size=1000, unit="packs", steps=[{"instruction": "Mix well", "kind": "check"}], spec_code="NONE")
    m = new(w, w.sup, "mbrs", code="TAB", product="Tablets 500 mg", batch_size=1000, unit="packs", yield_min_pct=95, yield_max_pct=102, spec_code="fp-tab",
            reconcile=[{"item": "Tablets", "unit": "packs", "limit_pct": 1}],
            steps=[{"instruction": "Dispense the active", "kind": "material", "material_code": "API", "qty": 100, "unit": "kg", "tolerance": 1, "stage": "Dispensing"},
                   {"instruction": "Compression force", "kind": "value", "unit": "kN", "min": 10, "max": 20, "stage": "Compression"},
                   {"instruction": "Tablet weight", "kind": "value", "unit": "mg", "min": 540, "max": 560, "readings": 2, "every_minutes": 30, "stage": "Compression"},
                   {"instruction": "Clean down", "kind": "check"}])
    act(w, w.qa, "mbrs", m["id"], "approve", **SIG)
    p = new(w, w.sup, "mbrs", code="TAB-PACK", product="Tablets 500 mg, packed", batch_size=1000, unit="packs", kind="packaging", steps=[{"instruction": "Pack the tablets", "kind": "check"}])
    act(w, w.qa, "mbrs", p["id"], "approve", **SIG)


def test_02_orders_are_approved_by_someone_else(w):
    with pytest.raises(Forbidden):
        new(w, w.op, "orders", mbr_code="TAB", quantity=1000, due_on=LATER)
    w.order = o = new(w, w.planner, "orders", mbr_code="tab", quantity=1000, due_on=LATER, priority="high", reference="SO-1")
    refused("order_not_approved", new, w, w.op, "batches", mbr_code="TAB", order_id=o["id"])
    with pytest.raises(Forbidden):
        act(w, w.planner, "orders", o["id"], "approve")
    assert [x["number"] for x in todo(w, w.boss)["orders_to_approve"]] == [o["number"]]
    act(w, w.boss, "orders", o["id"], "approve")
    act(w, w.planner, "orders", o["id"], "change", due_on=LATER + dt.timedelta(days=1), priority="urgent", reference="SO-1", reason="The customer asked")
    assert get(w, "orders", o["id"])["record"]["priority"] == "urgent"
    second = new(w, w.planner, "orders", mbr_code="TAB", quantity=5, due_on=LATER)
    act(w, w.planner, "orders", second["id"], "cancel", reason="Written by mistake")
    assert get(w, "orders", second["id"])["record"]["status"] == "cancelled"


def test_03_plan_scale_and_move(w):
    for token in (w.planner, w.labboss):  # who gives work to people can see their names
        with w.auth.request(token) as (db, st):
            assert "Operator Two" in [x["full_name"] for x in PersonnelService(w.auth, w.sig).directory(db, st.principal)]
    b = w.batch = new(w, w.op, "batches", mbr_code="TAB", planned_qty=500, order_id=w.order["id"], planned_start=TODAY, planned_end=TODAY + dt.timedelta(days=2), line_id=w.line1, assigned_to=w.op2_id)
    s = steps(w, b["id"])
    assert (s[0]["target_qty"], s[0]["min_value"], s[0]["max_value"]) == (50, D("49.5"), D("50.5")), "half the batch size needs half the material"
    other = new(w, w.planner, "batches", mbr_code="TAB", planned_qty=10)  # who plans production adds batches, and records nothing in them
    with pytest.raises(Forbidden):
        act(w, w.planner, "batches", other["id"], "clearance", clearance_note="Line empty and clean")
    out = act(w, w.planner, "batches", other["id"], "plan", planned_start=TODAY + dt.timedelta(days=1), planned_end=TODAY + dt.timedelta(days=1), line_id=w.line1)
    assert out["conflicts"] == [b["number"]]
    refused("bad_record", act, w, w.planner, "batches", other["id"], "plan", planned_start=TODAY + dt.timedelta(days=5), planned_end=TODAY + dt.timedelta(days=5), line_id=w.line1)  # no reason
    out = act(w, w.planner, "batches", other["id"], "plan", planned_start=TODAY + dt.timedelta(days=5), planned_end=TODAY + dt.timedelta(days=5), line_id=w.line1, reason="The line is busy")
    r = get(w, "batches", other["id"])["record"]
    assert out["conflicts"] == [] and r["moved"] == 1 and r["first_start"] == TODAY + dt.timedelta(days=1), "the first plan is kept"
    with pytest.raises(Forbidden):
        act(w, w.op, "batches", other["id"], "plan", planned_start=TODAY, planned_end=TODAY)
    got = ask(w, w.planner, "schedule", None, None)
    assert {x["number"] for x in got["batches"]} == {b["number"], other["number"]} and [x["number"] for x in got["lines"]] == ["LINE-1"]
    assert b["number"] in [x["number"] for x in todo(w, w.op2)["my_batches"]]
    w.spare = other


def test_04_weighing_readings_and_holds(w):
    b = w.batch["id"]
    act(w, w.op, "batches", b, "clearance", clearance_note="Line empty and clean")
    assert [x["number"] for x in todo(w, w.sup)["clearances_to_verify"]] == [w.batch["number"]]
    act(w, w.sup, "batches", b, "verify_clearance", **SIG)
    first = steps(w, b)[0]["id"]
    act(w, w.sup, "batches", b, "hold", reason="Air handling alarm")
    refused("batch_on_hold", act, w, w.op, "batches", b, "dispense", child_id=first, lot_number=w.lots[0]["number"], quantity=30)
    with pytest.raises(Forbidden):
        act(w, w.sup, "batches", b, "lift_hold", reason="Alarm checked")
    act(w, w.qa, "batches", b, "lift_hold", reason="Alarm checked, false")
    refused("bad_weight", act, w, w.op, "batches", b, "dispense", child_id=first, lot_number=w.lots[0]["number"], gross=1, tare=2)
    refused("equipment_not_fit", act, w, w.op, "batches", b, "dispense", child_id=first, lot_number=w.lots[0]["number"], gross=31, tare=1, asset_id=w.bal2)
    refused("bad_record", act, w, w.op, "batches", b, "dispense", child_id=first, lot_number=w.other["number"], quantity=5)  # another material
    act(w, w.op, "batches", b, "dispense", child_id=first, lot_number=w.lots[0]["number"], gross=31, tare=1, asset_id=w.bal1)
    with w.auth.request(w.store) as (db, st):
        assert w.wh.get(db, st.principal, "lots", w.lots[0]["id"])["record"]["balance"] == 0, "issued at once"
    refused("deviation_needed", record, w, w.op, b, 1, lot_number=w.lots[1]["number"], value=15)  # 45 of 50 kg
    record(w, w.op, b, 1, lot_number=w.lots[1]["number"], gross=21, tare=1, asset_id=w.bal1)
    got = get(w, "batches", b)
    assert got["children"]["steps"][0]["value"] == 50 and [d["quantity"] for d in got["children"]["dispensings"]] == [30, 20]
    act(w, w.sup, "batches", b, "verify_step", child_id=first, **SIG)
    record(w, w.op, b, 2, value=15)
    third = steps(w, b)[2]["id"]
    act(w, w.op, "batches", b, "reading", child_id=third, units=[550, 552], asset_id=w.bal1)
    refused("readings_missing", record, w, w.op, b, 3)
    refused("action_needed", act, w, w.op, "batches", b, "reading", child_id=third, units=[570, 572])
    act(w, w.op, "batches", b, "reading", child_id=third, units=[570, 572], action="Machine stopped and set again")
    refused("deviation_needed", record, w, w.op, b, 3)
    refused("deviation_unknown", record, w, w.op, b, 3, deviation_ref="DEV-1999-0001")
    w.dev = deviation(w)
    record(w, w.op, b, 3, deviation_ref=w.dev)
    assert steps(w, b)[2]["value"] == 561


def test_05_a_wrong_entry_is_corrected_by_two(w):
    b = w.batch["id"]
    s = steps(w, b)[1]
    act(w, w.op, "batches", b, "correct_step", child_id=s["id"], new_value=D("15.5"), reason="Read from the wrong line")
    record(w, w.op, b, 4, confirmed=True)
    refused("corrections_open", act, w, w.op, "batches", b, "complete", yield_qty=490)
    c = get(w, "batches", b)["children"]["corrections"][0]
    assert todo(w, w.sup)["step_corrections_open"]
    with pytest.raises(Forbidden):
        act(w, w.op, "batches", b, "decide_correction", child_id=c["id"], approve=True, **SIG)
    act(w, w.sup, "batches", b, "decide_correction", child_id=c["id"], approve=True, **SIG)
    s = steps(w, b)[1]
    assert (s["value"], s["original_value"]) == (D("15.5"), 15), "the original entry stays"


def test_06_reconciliation_yield_and_what_blocks_release(w):
    b = w.batch["id"]
    refused("reconciliation_open", act, w, w.op, "batches", b, "complete", yield_qty=490)
    refused("deviation_needed", act, w, w.op, "batches", b, "reconcile", item="Tablets", issued=500, used=480, sampled=5)
    act(w, w.op, "batches", b, "reconcile", item="tablets", issued=500, used=490, sampled=6, destroyed=2)
    r = next(x for x in get(w, "batches", b)["children"]["reconciliations"] if x["status"] == "recorded")
    assert r["difference"] == 2 and r["difference_pct"] == D("0.4")
    act(w, w.sup, "batches", b, "verify_reconciliation", child_id=r["id"], **SIG)
    refused("deviation_needed", act, w, w.op, "batches", b, "complete", yield_qty=400)
    act(w, w.op, "batches", b, "complete", yield_qty=490)
    rec = get(w, "batches", b)
    assert rec["record"]["yield_pct"] == 98 and rec["record"]["deviations"] == [w.dev]
    open_now = {c["code"] for c in rec["children"]["checks"] if not c["ok"]}
    assert open_now == {"deviations_open", "qc_needed"}
    refused("deviations_open", act, w, w.qa, "batches", b, "release", release=True, release_note="Reviewed", **SIG)
    act(w, w.boss, "batches", b, "review", review_note="Record complete, deviation named", **SIG)
    refused("record_locked", act, w, w.op, "batches", b, "correct_step", child_id=steps(w, b)[1]["id"], new_value=16, reason="Too late now")
    refused("batches_open", act, w, w.planner, "orders", w.order["id"], "close", note="Made")


def small_batch(w, **more):
    b = new(w, w.op, "batches", mbr_code="TAB", planned_qty=10, **more)
    act(w, w.op, "batches", b["id"], "clearance", clearance_note="Line empty and clean")
    act(w, w.sup, "batches", b["id"], "verify_clearance", **SIG)
    record(w, w.op, b["id"], 1, lot_number=w.lots[1]["number"], value=1)
    act(w, w.sup, "batches", b["id"], "verify_step", child_id=steps(w, b["id"])[0]["id"], **SIG)
    record(w, w.op, b["id"], 2, value=12)
    for _ in range(2):
        act(w, w.op, "batches", b["id"], "reading", child_id=steps(w, b["id"])[2]["id"], units=[550])
    record(w, w.op, b["id"], 3)
    record(w, w.op, b["id"], 4, confirmed=True)
    act(w, w.op, "batches", b["id"], "reconcile", item="Tablets", issued=10, used=10)
    r = get(w, "batches", b["id"])["children"]["reconciliations"][0]
    act(w, w.sup, "batches", b["id"], "verify_reconciliation", child_id=r["id"], **SIG)
    act(w, w.op, "batches", b["id"], "complete", yield_qty=10)
    return b


def test_07_release_waits_for_every_sample(w):
    b = w.good = small_batch(w)
    release = dict(release=True, release_note="Record reviewed", **SIG)
    wrong = new(w, w.analyst, "samples", spec_code="FP-WET", source_kind="batch", source_ref=b["number"])
    refused("qc_needed", act, w, w.qa, "batches", b["id"], "release", **release)
    approved_sample(w, b["number"])
    refused("qc_needed", act, w, w.qa, "batches", b["id"], "release", **release)  # the other sample is still in testing
    refused("instrument_needed", act, w, w.analyst, "samples", wrong["id"], "enter_result", test_key="water", inputs={"before": 10, "after": 9.8, "tare": 5})
    refused("equipment_not_fit", act, w, w.analyst, "samples", wrong["id"], "enter_result", test_key="water", inputs={"before": 10, "after": 9.8, "tare": 5}, asset_id=w.bal2)
    refused("inputs_missing", act, w, w.analyst, "samples", wrong["id"], "enter_result", test_key="water", inputs={"before": 10}, asset_id=w.bal1)
    out = act(w, w.analyst, "samples", wrong["id"], "enter_result", test_key="water", inputs={"before": 10, "after": 9.8, "tare": 5}, asset_id=w.bal1)
    assert out["within_spec"]
    r = get(w, "samples", wrong["id"])["children"]["results"][0]
    assert r["value"] == 4 and r["inputs"]["after"] == 9.8, "(10 - 9.8) / (10 - 5) x 100"
    act(w, w.analyst, "samples", wrong["id"], "enter_result", test_key="look", text_value="white")
    act(w, w.analyst, "samples", wrong["id"], "submit")
    act(w, w.reviewer, "samples", wrong["id"], "review", approve=True, **SIG)
    assert all(c["ok"] for c in get(w, "batches", b["id"])["children"]["checks"])
    act(w, w.qa, "batches", b["id"], "release", **release)
    assert get(w, "batches", b["id"])["record"]["status"] == "released"


def test_08_replicates_and_the_oos_that_opens(w):
    b = small_batch(w)
    s = new(w, w.analyst, "samples", spec_code="FP-TAB", source_kind="batch", source_ref=b["number"])
    refused("replicates_missing", act, w, w.analyst, "samples", s["id"], "enter_result", test_key="assay", value=99)
    out = act(w, w.analyst, "samples", s["id"], "enter_result", test_key="assay", replicates=[94, 94, 94.1])
    assert out["oos"] and not out["within_spec"]
    refused("oos_needed", act, w, w.analyst, "samples", s["id"], "correct_result", child_id=get(w, "samples", s["id"])["children"]["results"][0]["id"], replicates=[99, 99, 99], reason="Written down wrongly")
    codes = {c["code"] for c in get(w, "batches", b["id"])["children"]["checks"] if not c["ok"]}
    assert codes == {"qc_needed", "investigations_open"}
    act(w, w.qa, "batches", b["id"], "release", release=False, release_note="Assay fails", **SIG)
    assert get(w, "batches", b["id"])["record"]["status"] == "rejected", "a batch may be rejected at any time after completion"


def test_09_sample_receipt_assignment_correction_and_disposal(w):
    b = small_batch(w)
    s = new(w, w.analyst, "samples", spec_code="FP-TAB", source_kind="batch", source_ref=b["number"], quantity=20, unit="tablets", due_on=TODAY, sampling_point="Outlet", keep_until=LATER)
    act(w, w.analyst, "samples", s["id"], "receive", receipt_note="Sealed, right label")
    with pytest.raises(Forbidden):
        act(w, w.analyst, "samples", s["id"], "assign", assigned_to=w.analyst2_id)
    act(w, w.labboss, "samples", s["id"], "assign", assigned_to=w.analyst2_id, due_on=TODAY)
    assert s["number"] in [x["number"] for x in todo(w, w.analyst2)["my_tests"]]
    refused("assigned_elsewhere", act, w, w.analyst, "samples", s["id"], "enter_result", test_key="assay", replicates=[99, 99, 99])
    act(w, w.analyst2, "samples", s["id"], "enter_result", test_key="assay", replicates=[99, 99, 98])
    first = get(w, "samples", s["id"])["children"]["results"][0]
    act(w, w.analyst2, "samples", s["id"], "correct_result", child_id=first["id"], replicates=[99, 99, 99], reason="Third value read wrongly")
    refused("corrections_open", act, w, w.analyst2, "samples", s["id"], "submit")
    c = get(w, "samples", s["id"])["children"]["corrections"][0]
    act(w, w.reviewer, "samples", s["id"], "decide_correction", child_id=c["id"], approve=True, **SIG)
    got = get(w, "samples", s["id"])["children"]["results"]
    assert sorted(r["status"] for r in got) == ["invalidated", "valid"] and next(r for r in got if r["status"] == "valid")["entered_by_name"] == "Analyst Two"
    act(w, w.analyst2, "samples", s["id"], "submit")
    refused("not_reviewed", ask, w, w.analyst, "certificate", s["id"])
    act(w, w.reviewer, "samples", s["id"], "review", approve=True, **SIG)
    refused("still_retained", act, w, w.analyst, "samples", s["id"], "dispose", note="Waste")
    name, pdf = ask(w, w.analyst, "certificate", s["id"])
    assert pdf.startswith(b"%PDF") and name.startswith(s["number"])
    assert ask(w, w.analyst, "label", "samples", s["id"])[1].startswith(b"%PDF")
    w.bulk = b


def test_10_only_an_approved_reagent_in_date_is_used(w):
    refused("bad_record", new, w, w.analyst, "reagents", kind="reference_standard", name="Standard", source="Pharmacopoeia", received_on=TODAY, expiry_date=LATER)  # no potency
    g = new(w, w.analyst, "reagents", kind="reference_standard", name="Standard", source="Pharmacopoeia", source_lot="B7", received_on=TODAY, expiry_date=LATER, strength=99.8, strength_unit="%", open_days=30)
    b = small_batch(w)
    s = new(w, w.analyst, "samples", spec_code="FP-TAB", source_kind="batch", source_ref=b["number"])
    refused("reagent_not_ok", act, w, w.analyst, "samples", s["id"], "enter_result", test_key="assay", replicates=[99, 99, 99], reagents=[g["id"]])
    assert g["number"] in [x["number"] for x in todo(w, w.labboss)["reagents_to_approve"]]
    act(w, w.reviewer, "reagents", g["id"], "decide", approve=True, **SIG)
    act(w, w.analyst, "reagents", g["id"], "open")
    assert get(w, "reagents", g["id"])["record"]["use_by"] == TODAY + dt.timedelta(days=30)
    act(w, w.analyst, "samples", s["id"], "enter_result", test_key="assay", replicates=[99, 99, 99], reagents=[g["id"]])
    assert [r["number"] for r in get(w, "reagents", g["id"])["children"]["results"]] == [s["number"]]
    assert ask(w, w.analyst, "label", "reagents", g["id"])[1].startswith(b"%PDF")
    act(w, w.analyst, "reagents", g["id"], "finish", note="Used up")


def test_11_packaging_follows_the_bulk(w):
    refused("bulk_not_ready", new, w, w.op, "batches", mbr_code="TAB-PACK")
    refused("bulk_not_ready", new, w, w.op, "batches", mbr_code="TAB-PACK", source_batch_id=w.spare["id"])
    p = new(w, w.op, "batches", mbr_code="TAB-PACK", planned_qty=10, source_batch_id=w.bulk["id"])
    act(w, w.op, "batches", p["id"], "clearance", clearance_note="Line empty and clean")
    act(w, w.sup, "batches", p["id"], "verify_clearance", **SIG)
    record(w, w.op, p["id"], 1, confirmed=True)
    act(w, w.op, "batches", p["id"], "complete", yield_qty=10)
    assert "bulk_not_ready" in {c["code"] for c in get(w, "batches", p["id"])["children"]["checks"] if not c["ok"]}
    assert [x["number"] for x in get(w, "batches", w.bulk["id"])["children"]["packed"]] == [p["number"]]


def test_12_wrong_material_specification_is_refused(w):
    refused("wrong_specification", new, w, w.analyst, "samples", spec_code="RM-API", source_kind="lot", source_ref=w.other["number"])
    refused("bad_record", new, w, w.analyst, "samples", spec_code="FP-TAB", source_kind="batch", source_ref="B-NONE")


def test_13_switches_reports_and_figures(w):
    st = ask(w, w.boss, "settings")
    assert not st["require_production_review"]
    data = dict(row_version=st["row_version"], require_production_review=True, require_sample_receipt=True, require_result_instrument=True, reason="Company procedure")
    with pytest.raises(Forbidden):
        ask(w, w.op, "save_settings", data)
    ask(w, w.boss, "save_settings", data)
    b = small_batch(w)
    s = new(w, w.analyst, "samples", spec_code="FP-TAB", source_kind="batch", source_ref=b["number"])
    refused("not_received", act, w, w.analyst, "samples", s["id"], "enter_result", test_key="assay", replicates=[99, 99, 99])
    act(w, w.analyst, "samples", s["id"], "receive", receipt_note="Sealed, right label")
    refused("instrument_needed", act, w, w.analyst, "samples", s["id"], "enter_result", test_key="assay", replicates=[99, 99, 99])
    act(w, w.analyst, "samples", s["id"], "enter_result", test_key="assay", replicates=[99, 99, 99], asset_id=w.bal1)
    act(w, w.analyst, "samples", s["id"], "submit")
    act(w, w.reviewer, "samples", s["id"], "review", approve=True, **SIG)
    refused("review_needed", act, w, w.qa, "batches", b["id"], "release", release=True, release_note="Reviewed", **SIG)
    act(w, w.boss, "batches", b["id"], "review", review_note="Record complete", **SIG)
    act(w, w.qa, "batches", b["id"], "release", release=True, release_note="Reviewed", **SIG)
    ask(w, w.boss, "save_settings", {**data, "row_version": st["row_version"] + 1, "require_production_review": False, "require_sample_receipt": False, "require_result_instrument": False})
    counts = {}
    for code in REPORTS:
        counts[code] = len(ask(w, w.boss, "report", code, None, None)["rows"])
    assert all(counts[k] for k in ("batches", "plan", "yield", "materials", "limits", "reconciliation", "samples", "results", "investigations", "workload", "corrections")), counts
    refused("bad_period", ask, w, w.boss, "report", "batches", TODAY, TODAY - dt.timedelta(days=1))
    for name in CHOICES:
        ask(w, w.boss, "lookups", name)
    got = ask(w, w.boss, "overview")
    assert got["months"] and got["counts"] and got["set_up"] == {"mbrs": True, "specs": True, "engineering": True}
    assert {x["number"]: x["fit"] for x in ask(w, w.boss, "instruments")} == {"BAL-1": True, "BAL-2": False}
    assert ask(w, w.boss, "stability_schedule", None, None)["pulls"] == []
    with w.auth.request(w.boss) as (db, st):
        for words, kind in ((w.batch["number"], "batches"), (w.order["number"], "production_orders"), ("B7", "reagents")):
            assert kind in [x["kind"] for x in OverviewService().find(db, st.principal, words)], words


def test_14_prints_files_and_the_audit_trail(w):
    signed = [(s["meaning"], s["about"]) for s in get(w, "batches", w.batch["id"])["signatures"]]
    assert ("verified", None) in signed and ("verified", "step 1") in signed and ("verified", "correction of step 2") in signed and ("verified", "reconciliation of Tablets") in signed
    for b in (w.batch, w.good, w.spare):
        assert ask(w, w.boss, "batch_record", b["id"])[1].startswith(b"%PDF")
    with WireTxFactory(DB, "postgres")(Context(tenant_id=w.tenant, actor="Test harness", reason="Set-up")) as db:
        f = db.sql("INSERT INTO core.file_object (tenant_id, sha256, size_bytes, content_type, original_name, storage_key, created_by) SELECT tenant_id, repeat('f', 64), 10, 'image/png', 'chart.png', "
                   "'alpha/chart', id FROM core.app_user WHERE username = 'analyst.one' RETURNING id")[0]["id"]
    ask(w, w.op, "attach", "batches", w.batch["id"], f, "Printout of the press")
    refused("record_locked", ask, w, w.op, "attach", "batches", w.good["id"], f, "Too late for this")
    assert [x["title"] for x in get(w, "batches", w.batch["id"])["children"]["files"]] == ["Printout of the press"]


def test_15_tracing_shows_equipment_and_tests_to_who_may_read_them(w):
    everything, _ = person(w, "tracer.one", "Tracer One", ["production_manager", "engineering_planner", "warehouse_operator"])
    with w.auth.request(everything) as (db, st):
        t = w.wh.trace(db, st.principal, w.batch["number"])
        tested = w.wh.trace(db, st.principal, w.good["number"])
    used = {(e["number"], word.strip()) for e in t["equipment"] for word in e["used_for"].split(",")}
    assert ("BAL-1", "dispensing") in used and all(e["batch"] == w.batch["number"] and e["first_at"] <= e["last_at"] for e in t["equipment"]), t["equipment"]
    assert w.good["number"] in {s["source_ref"] for s in tested["samples"]} and not {"equipment", "tests"} & set(t["left_out"])
    with w.auth.request(w.store) as (db, st):
        t = w.wh.trace(db, st.principal, w.batch["number"])
    assert t["equipment"] == [] and t["samples"] == [] and {"equipment", "tests"} <= set(t["left_out"]), "not shown, and said so"
