"""Stream C, second part, against a real PostgreSQL: the methods register; a
stability study from protocol to the out-of-trend record QA closes; process
out-of-trend from the Nelson rules over nine batches and the trend chart;
serial numbers commissioned, decommissioned, verified and shipped; and a recall
whose customer list comes from the shipments."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal

import pytest

from app.domain.errors import Conflict, Forbidden, Invalid, SegregationOfDuties
from app.services.common import Pending
from app.services.quality_records import QualityRecordsService
from tests.pgutil import requires_pg
from tests.test_stream_c import SIG, act, approved_spec, create, get, world
from tests.test_training_library import person, switch_on

pytestmark = requires_pg
TODAY = dt.date.today()
GTIN = "09506000134352"


@pytest.fixture(scope="module")
def w():
    x = world("ardva_streamc2test")
    assert switch_on(x, "quality")["roles_added"] == 10
    x.qr = QualityRecordsService(x.auth, x.sig)
    x.qspec, _ = person(x, "qspec.one", "QA Specialist One", ["qa_specialist"])
    x.qdec, _ = person(x, "qdec.one", "QA Decision One", ["qa_decision_maker"])
    return x


def tasks(w, token):
    with w.auth.request(token) as (db, st):
        return w.tasks.for_user(db, st.principal)


def test_01_methods_register(w):
    with pytest.raises(Invalid):  # a validated method gives its validation date
        create(w, w.reviewer, w.pr, "methods", code="HPLC-01", title="Assay by HPLC", technique="hplc", basis="validated",
               reference="VR-001", validated_on=None, review_due=TODAY + dt.timedelta(days=700))
    m = create(w, w.reviewer, w.pr, "methods", code="HPLC-01", title="Assay by HPLC", technique="hplc", basis="validated",
               reference="Validation report VR-001", validated_on=TODAY - dt.timedelta(days=20), review_due=TODAY + dt.timedelta(days=700))
    assert m["number"] == "HPLC-01 v1"
    with pytest.raises(Invalid) as e:  # a specification names a registered method only once it is approved
        create(w, w.reviewer, w.pr, "specs", code="SPEC-TAB", subject="Tablets 500 mg (demo)",
               tests=[{"name": "Assay", "unit": "%", "min": 95, "max": 105, "method": "HPLC-01"}])
    assert e.value.code == "method_not_approved"
    with pytest.raises(Forbidden):
        act(w, w.reviewer, w.pr, "methods", m["id"], "approve", **SIG)
    act(w, w.qa, w.pr, "methods", m["id"], "approve", **SIG)
    approved_spec(w, "SPEC-TAB", "Tablets 500 mg (demo)", [{"name": "Assay", "unit": "%", "min": 95, "max": 105, "method": "HPLC-01"}])
    got = get(w, w.pr, "methods", m["id"])
    assert got["record"]["status"] == "approved" and [s["number"] for s in got["children"]["specs"]] == ["SPEC-TAB v1"]
    assert got["signatures"][0]["meaning"] == "approved"


def test_02_stability_study_and_out_of_trend(w):
    with pytest.raises(Invalid):  # OOT limits need the initial point
        create(w, w.reviewer, w.pr, "studies", product="Tablets 500 mg (demo)", batch_ref="B2026-0001", spec_code="SPEC-TAB",
               study_type="long_term", condition="25C_60RH", condition_note=None, start_date=TODAY - dt.timedelta(days=100),
               timepoints=[3, 6], oot_limits={"assay": Decimal("2")})
    st = create(w, w.reviewer, w.pr, "studies", product="Tablets 500 mg (demo)", batch_ref="B2026-0001", spec_code="SPEC-TAB",
                study_type="long_term", condition="25C_60RH", condition_note=None, start_date=TODAY - dt.timedelta(days=100),
                timepoints=[6, 0, 3], oot_limits={"assay": Decimal("2")})
    both, _ = person(w, "qcqa.one", "QC and QA One", ["qc_reviewer", "qa_batch_release"])
    mine = create(w, both, w.pr, "studies", product="Tablets 500 mg (demo)", batch_ref="B2026-0002", spec_code="SPEC-TAB",
                  study_type="accelerated", condition="40C_75RH", condition_note=None, start_date=TODAY, timepoints=[0, 3, 6],
                  oot_limits={})
    with pytest.raises(SegregationOfDuties):  # holding both roles does not let the author approve
        act(w, both, w.pr, "studies", mine["id"], "approve", **SIG)
    act(w, w.qa, w.pr, "studies", st["id"], "approve", **SIG)
    pulls = get(w, w.pr, "studies", st["id"])["children"]["pulls"]
    assert [p["month"] for p in pulls] == [0, 3, 6]
    assert pulls[0]["overdue"] and not pulls[2]["overdue"], "month 0 and 3 are past due; month 6 is not"
    assert {t["month"] for t in tasks(w, w.analyst)["pulls_due"]} >= {0, 3}
    s0 = act(w, w.analyst, w.pr, "studies", st["id"], "pull", child_id=pulls[0]["id"])
    with pytest.raises(Conflict):
        act(w, w.analyst, w.pr, "studies", st["id"], "pull", child_id=pulls[0]["id"])
    act(w, w.analyst, w.pr, "samples", s0["sample_id"], "enter_result", test_key="assay", value=Decimal("100.4"))
    s3 = act(w, w.analyst, w.pr, "studies", st["id"], "pull", child_id=pulls[1]["id"])
    assert get(w, w.pr, "samples", s3["sample_id"])["record"]["source_ref"] == f"{st['number']} M3"
    out = act(w, w.analyst, w.pr, "samples", s3["sample_id"], "enter_result", test_key="assay", value=Decimal("97.6"))
    assert out["within_spec"] and out["oos"] is None and out["oot"].startswith("OOT-"), "within specification but out of trend"
    with w.auth.request(w.reviewer) as (db, s):
        oot = next(o for o in w.pr.records(db, s.principal, "oot") if o["number"] == out["oot"])
    assert oot["rule"] == "change_from_initial"
    assert [o["number"] for o in tasks(w, w.reviewer)["oot_to_assess"]] == [out["oot"]]
    def assess(**data):  # "action" is also the step's name in act(), so call the service
        with w.auth.request(w.reviewer) as (db, s):
            return w.pr.act(db, s, "oot", oot["id"], "assess", {"row_version": 1, "deviation_ref": None, **data}, Pending())

    with pytest.raises(Invalid) as e:
        assess(assessment="Degradation faster than expected", action="deviation")
    assert e.value.code == "deviation_needed"
    assess(assessment="Degradation trend; watch the 6-month point closely", action="monitor")
    with pytest.raises(Forbidden):  # QC does not close its own assessment
        act(w, w.reviewer, w.pr, "oot", oot["id"], "close", **SIG)
    act(w, w.qa, w.pr, "oot", oot["id"], "close", **SIG)
    got = get(w, w.pr, "oot", oot["id"])
    assert got["record"]["status"] == "closed" and "Changed by -2.8 from the initial 100.4" in got["record"]["detail"]
    with pytest.raises(Conflict) as e:
        act(w, w.reviewer, w.pr, "studies", st["id"], "complete", conclusion="Stable for the period tested")
    assert e.value.code == "pulls_open"
    results = get(w, w.pr, "studies", st["id"])["children"]["results"]
    assert [(r["month"], r["value"]) for r in results] == [(0, Decimal("100.4")), (3, Decimal("97.6"))]


def _batch(w, value):
    b = create(w, w.op, w.pr, "batches", mbr_code="TAB-W", planned_qty=None)
    act(w, w.op, w.pr, "batches", b["id"], "clearance", clearance_note="Line empty and clean, labels removed")
    act(w, w.sup, w.pr, "batches", b["id"], "verify_clearance", **SIG)
    step = get(w, w.pr, "batches", b["id"])["children"]["steps"][0]
    return act(w, w.op, w.pr, "batches", b["id"], "record_step", child_id=step["id"], row_version=step["row_version"],
               value=Decimal(str(value)))


def test_03_process_out_of_trend_and_trend_chart(w):
    # specification 6 to 18 N; the earlier batches give control limits 7.58 to 15.17 (worked in test_statistics)
    m = create(w, w.sup, w.pr, "mbrs", code="TAB-W", product="Tablets 500 mg (demo)", batch_size=Decimal("1000"), unit="packs",
               steps=[{"instruction": "Tablet hardness", "kind": "value", "unit": "N", "min": 6, "max": 18}])
    act(w, w.qa, w.pr, "mbrs", m["id"], "approve", **SIG)
    for v in [10, 12, 11, 13, 12, 11, 10, 12]:
        assert _batch(w, v)["oot"] is None, "no out-of-trend check before eight earlier batches"
    out = _batch(w, 16.5)
    assert out["oot"].startswith("OOT-"), "within specification but beyond the control limits"
    with w.auth.request(w.reviewer) as (db, s):
        oot = next(o for o in w.pr.records(db, s.principal, "oot") if o["number"] == out["oot"])
        got = w.pr.get(db, s.principal, "oot", oot["id"])["record"]
        assert got["rule"] == "nelson_1" and "centre 11.38" in got["detail"] and "7.576 to 15.17" in got["detail"]
        assert got["batch_number"].startswith("B") and got["source"] == "process"
        steps = w.pr.trend_steps(db, s.principal)
        assert {"code": "TAB-W", "seq": 1} == {k: next(x for x in steps if x["code"] == "TAB-W")[k] for k in ("code", "seq")}
        chart = w.pr.trend_chart(db, s.principal, "tab-w", 1)
    assert chart["n"] == 9 and chart["lsl"] == 6 and chart["usl"] == 18 and len(chart["points"]) == 9
    assert abs(chart["ucl"] - 15.174392) < 1e-6 and chart["points"][-1]["rules"] == [1], "the chart agrees with the OOT record"
    assert chart["cpk"] is not None and chart["points"][-1]["value"] == Decimal("16.5")
    with w.auth.request(w.op) as (db, s):
        with pytest.raises(Forbidden):  # the operator does not assess
            w.pr.act(db, s, "oot", oot["id"], "assess", {"row_version": 1, "assessment": "x" * 20, "action": "none"}, Pending())


def test_04_serial_numbers(w):
    with pytest.raises(Invalid):
        create(w, w.store, w.wh, "materials", code="TAB-FP", name="Tablets 500 mg, 30 (demo)", kind="finished", unit="packs",
               storage="", shelf_life_months=36, controlled=False, gtin="09506000134353")
    create(w, w.store, w.wh, "materials", code="TAB-FP", name="Tablets 500 mg, 30 (demo)", kind="finished", unit="packs",
           storage="", shelf_life_months=36, controlled=False, gtin=GTIN)
    lot = create(w, w.store, w.wh, "lots", material_code="TAB-FP", supplier_name="", supplier_lot="B2026-0001",
                 received_qty=Decimal("5"), expiry_date=TODAY + dt.timedelta(days=700), location="FG-01", delivery_note=None)
    with pytest.raises(Invalid):  # one serial per pack received
        act(w, w.store, w.wh, "lots", lot["id"], "commission", count=6)
    assert act(w, w.store, w.wh, "lots", lot["id"], "commission", count=4)["commissioned"] == 4
    with pytest.raises(Forbidden):
        act(w, w.qa, w.wh, "lots", lot["id"], "commission", count=1)
    serials = get(w, w.wh, "lots", lot["id"])["children"]["serials"]
    assert len(serials) == 4 and all(len(x["serial"]) == 12 and not set(x["serial"]) & set("01OI") for x in serials)
    act(w, w.store, w.wh, "lots", lot["id"], "decommission", serial=serials[0]["serial"], reason="Damaged pack")
    with w.auth.request(w.store) as (db, s):
        v = w.wh.verify(db, s.principal, GTIN, serials[0]["serial"].lower())
        assert v["verdict"] == "do_not_supply" and "decommissioned" in v["message"]
        assert w.wh.verify(db, s.principal, GTIN, "ZZZZZZZZZZZZ")["verdict"] == "unknown"
        waiting = w.wh.verify(db, s.principal, GTIN, serials[1]["serial"])
        assert waiting["verdict"] == "do_not_supply" and "is not released" in waiting["message"], "a lot in quarantine is not supplied"
        with pytest.raises(Invalid):
            w.wh.verify(db, s.principal, "09506000134353", serials[1]["serial"])
    qc = create(w, w.analyst, w.pr, "samples", spec_code="SPEC-TAB", source_kind="lot", source_ref=lot["number"], sampled_at=None)
    act(w, w.analyst, w.pr, "samples", qc["id"], "enter_result", test_key="assay", value=Decimal("100.1"))
    act(w, w.analyst, w.pr, "samples", qc["id"], "submit")
    act(w, w.reviewer, w.pr, "samples", qc["id"], "review", approve=True, review_note=None, **SIG)
    act(w, w.qa, w.wh, "lots", lot["id"], "release", note=None, **SIG)
    with w.auth.request(w.store) as (db, s):
        v = w.wh.verify(db, s.principal, GTIN, serials[1]["serial"])
        assert v["verdict"] == "ok" and "does not prove that the pack is genuine" in v["message"]
    d = create(w, w.store, w.wh, "dispatches", customer="Pharmacy One (demo)", order_ref="", material_code="TAB-FP",
               quantity=Decimal("4"))
    act(w, w.store, w.wh, "dispatches", d["id"], "pick")
    with pytest.raises(Conflict) as e:  # three commissioned packs for four picked
        act(w, w.store, w.wh, "dispatches", d["id"], "ship")
    assert e.value.code == "serials_missing"
    act(w, w.store, w.wh, "lots", lot["id"], "commission", count=1)
    act(w, w.store, w.wh, "dispatches", d["id"], "ship")
    shipped = get(w, w.wh, "dispatches", d["id"])["children"]["serials"]
    assert len(shipped) == 4 and serials[0]["serial"] not in {x["serial"] for x in shipped}
    w.fp_lot = lot


def test_05_recall_customers_from_shipments(w):
    with w.auth.request(w.qspec) as (db, s):
        r = w.qr.create(db, s.principal, "recalls", {"product": "Tablets 500 mg (demo)", "batches": ["B2026-0001"],
                                                     "reason": "Out-of-trend assay on stability, precaution", "recall_class": "III",
                                                     "recall_level": "pharmacy", "is_mock": True, "complaint_id": None,
                                                     "deviation_id": None})
    pending = Pending()
    with w.auth.request(w.qspec) as (db, s):
        out = w.qr.act(db, s, "recalls", r["id"], "fill_from_shipments", {}, pending)
        assert out == {"added": 1, "shipments": 1}
        again = w.qr.act(db, s, "recalls", r["id"], "fill_from_shipments", {}, pending)
        assert again["added"] == 0, "customers already listed are not added twice"
        contacts = w.qr.get(db, s.principal, "recalls", r["id"])["children"]["contacts"]
    assert [(c["customer"], c["batch"], c["quantity_supplied"]) for c in contacts] == [("Pharmacy One (demo)", "B2026-0001", Decimal("4"))]
