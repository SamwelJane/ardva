"""The KPI engine against a real PostgreSQL: the catalogue and dashboards as agreed; figures worked out from
records created in this test and checked by hand; every figure opening exactly the records it counts; all
63 KPIs answering for a month; signed target changes; and month-end values saved once and never changed."""

from __future__ import annotations

import datetime as dt

import pytest

from app.db.base import DbError
from app.domain.errors import Forbidden, Invalid
from app.kpi.catalogue import CATALOGUE, DASHBOARDS
from app.kpi.engine import KpiEngine, Month
from app.services.analytics import AnalyticsService
from app.services.common import Pending
from app.services.engineering import EngineeringService
from tests.pgutil import requires_pg
from tests.test_services import make_tx
from tests.test_stream_c import SIG, act, create, world
from tests.test_training_library import person, switch_on

pytestmark = requires_pg
NOW = dt.datetime.now(dt.timezone.utc)


@pytest.fixture(scope="module")
def w():
    x = world("ardva_kpitest")
    switch_on(x, "engineering")
    switch_on(x, "analytics")
    x.eng = EngineeringService(x.auth, x.sig)
    x.an = AnalyticsService(x.auth, x.sig)
    x.planner, _ = person(x, "planner.one", "Planner One", ["engineering_planner"])
    x.tech, _ = person(x, "tech.one", "Technician One", ["maintenance_technician"])
    x.esup, _ = person(x, "esup.one", "Engineering Supervisor One", ["engineering_supervisor"])
    x.micro, _ = person(x, "micro.one", "Microbiologist One", ["em_reviewer"])
    x.sampler, _ = person(x, "sampler.one", "Sampler One", ["em_sampler"])
    x.viewer, _ = person(x, "viewer.one", "Director One", ["dashboard_viewer"])
    x.head, _ = person(x, "head.qa", "Head of QA One", ["kpi_owner"])
    with x.auth.request(x.viewer) as (db, _st):
        tz = KpiEngine().time_zone(db)
    local = NOW.astimezone(tz)
    x.month = Month(local.year, local.month)  # the current, partial month: the records below are made now
    x.month_start = x.month.bounds(tz)[0]
    return x


def value(w, kpi_id, token=None):
    with w.auth.request(token or w.viewer) as (db, st):
        return w.an.kpi(db, st.principal, kpi_id, str(w.month))["value"]


def test_01_catalogue_and_dashboards(w):
    assert len(CATALOGUE) == 63 and [k for k in CATALOGUE][:2] == ["KPI-01", "KPI-02"]
    assert len(DASHBOARDS) == 10
    assert CATALOGUE["KPI-19"].target_kind == "min" and CATALOGUE["KPI-19"].target_value == 90
    assert CATALOGUE["KPI-08"].target_kind == "falling" and CATALOGUE["KPI-48"].target_value == 7
    with w.auth.request(w.viewer) as (db, st):
        cat = w.an.catalogue(db, st.principal, str(w.month))
    assert len(cat["kpis"]) == 63 and len(cat["dashboards"]) == 10
    not_yet = {k["id"] for k in cat["kpis"] if k["not_measured"]}
    assert not_yet == {"KPI-28", "KPI-35", "KPI-47"}, "inspections, labour hours and a line status board are not kept yet"
    with w.auth.request(w.planner) as (db, st):
        with pytest.raises(Forbidden):  # the dashboards need the analytics role
            w.an.catalogue(db, st.principal, None)


def test_02_engineering_figures_by_hand(w):
    for n in ("TP-01", "TP-02"):
        create(w, w.planner, w.eng, "assets", number=n, name="Tablet press", kind="equipment", location="Compression",
               gmp_critical=True, calibration_days=90)
    create(w, w.planner, w.eng, "assets", number="FAN-01", name="Fan", kind="equipment", location="Office", gmp_critical=False,
           calibration_days=None)
    c = create(w, w.tech, w.eng, "calibrations", asset_number="TP-01", points=[{"nominal": 10, "as_found": 10.0, "tolerance": 0.5}],
               standard_ref="Gauge G-1 certificate", performed_on=dt.date.today(), deviation_ref=None)
    act(w, w.esup, w.eng, "calibrations", c["id"], "review", approve=True, review_note=None, **SIG)
    # KPI-15: one of the two GMP-critical calibrated presses is in calibration -> 1 of 2 = 50%
    v = value(w, "KPI-15")
    assert (v["value"], v["numerator"], v["denominator"], v["state"]) == (50.0, 1, 2, "not_met")
    assert sorted(r["ref"] for r in v["records"]) == ["TP-01", "TP-02"] and sum(r["in_num"] for r in v["records"]) == 1
    # work orders: three requested, one urgent, one done -> KPI-31 1 of 3, KPI-34 1 of 3, KPI-32 backlog 2 (month position)
    now = dt.datetime.now(dt.timezone.utc)  # not NOW: in a slow run that is many minutes ago
    month_hours = (now - w.month_start).total_seconds() / 3600
    b = create(w, w.planner, w.eng, "work_orders", asset_number="TP-01", kind="breakdown", description="Feeder stopped",
               priority="urgent", failed_at=now - dt.timedelta(hours=4), change_ref=None)
    for d in ("Replace the guard", "Check the belt"):
        create(w, w.planner, w.eng, "work_orders", asset_number="TP-02", kind="corrective", description=d, priority="normal",
               failed_at=None, change_ref=None)
    act(w, w.tech, w.eng, "work_orders", b["id"], "start")
    act(w, w.tech, w.eng, "work_orders", b["id"], "complete", work_done="Replaced the feeder motor", parts_used=None,
        failure_cause="Worn bearing", gmp_impact=False)
    act(w, w.esup, w.eng, "work_orders", b["id"], "verify", verify_note=None, **SIG)
    assert (value(w, "KPI-31")["numerator"], value(w, "KPI-31")["denominator"]) == (1, 3)
    assert value(w, "KPI-34")["value"] == pytest.approx(33.3)
    assert value(w, "KPI-32")["value"] == 2 and len(value(w, "KPI-32")["records"]) == 2
    # KPI-22: the breakdown ended this month after about 4 hours; KPI-33 MTTR is the same single repair
    d22 = value(w, "KPI-22")
    assert 3.9 < d22["value"] < 4.2 and d22["records"][0]["ref"] == b["number"]
    assert value(w, "KPI-33")["value"] == d22["value"]
    # KPI-17: two presses for the hours of the month so far, less the breakdown hours that fall in this month (about 4,
    # fewer in the first hours of a month). The percentage itself depends on the day of the month the test runs.
    v17 = value(w, "KPI-17")
    required, available = v17["denominator"], v17["numerator"]
    assert required == pytest.approx(2 * month_hours, abs=0.5)
    assert required - available == pytest.approx(min(4, month_hours), abs=0.3)
    assert v17["value"] == pytest.approx(100 * available / required, abs=10 / required + 0.01), "the parts are rounded to 0.1 h"


def test_03_monitoring_alarms(w):
    pt = create(w, w.micro, w.eng, "points", code="R1-T", name="Room 1 temperature", area="Room 1", grade="D", kind="temperature",
                unit="°C", direction="upper", alert_low=None, alert_high=24, action_low=None, action_high=25, frequency_days=1,
                asset_number=None)
    for v in (21, 24.5, 26):
        act(w, w.sampler, w.eng, "points", pt["id"], "record", value=v, sampled_at=None, comment=None)
    assert value(w, "KPI-26")["value"] == 2, "alert and action readings"
    assert value(w, "KPI-30")["value"] == 1, "action readings only"


def test_04_all_63_answer_and_figures_open_their_records(w):
    with w.auth.request(w.viewer) as (db, st):
        for code in DASHBOARDS:
            d = w.an.dashboard(db, st.principal, code, str(w.month))
            assert len(d["tiles"]) == len(DASHBOARDS[code]["tiles"]) and all(len(c["points"]) == 12 for c in d["charts"])
        for kid, k in CATALOGUE.items():
            v = w.an.kpi(db, st.principal, kid, str(w.month))["value"]
            assert v["state"] in ("met", "not_met", "nothing_due", "not_measured", "no_baseline"), kid
            if k.mode == "ratio" and v["value"] is not None and kid != "KPI-60":
                # "x of y" opens y records, x of them counted
                assert v["denominator"] == sum(r["in_den"] for r in v["records"]), kid
                assert v["numerator"] == sum(r["in_num"] and r["in_den"] for r in v["records"]), kid
            if k.mode == "count" and v["value"] is not None:
                assert v["value"] == len(v["records"]), kid
            if k.not_measured:
                assert v["value"] is None and v["state"] == "not_measured" and v["state_note"] == k.not_measured


def test_05_signed_target_change(w):
    with pytest.raises(Forbidden):
        with w.auth.request(w.viewer) as (db, s):
            w.an.set_target(db, s, "KPI-15", {"kind": "min", "value": 95, "reason": "Agreed at management review", **SIG}, Pending())
    with pytest.raises(Invalid):
        with w.auth.request(w.head) as (db, s):
            w.an.set_target(db, s, "KPI-15", {"kind": "min", "value": 120, "reason": "Agreed at management review", **SIG}, Pending())
    pending = Pending()
    with w.auth.request(w.head) as (db, s):
        out = w.an.set_target(db, s, "KPI-15", {"kind": "min", "value": 50, "reason": "Two presses only while TP-02 is recalibrated", **SIG},
                              pending)
    pending.raise_if_any()
    assert out["value"] == 50
    v = value(w, "KPI-15")
    assert v["state"] == "met", "50% now meets the new target of at least 50%"
    with w.auth.request(w.viewer) as (db, st):
        k = w.an.kpi(db, st.principal, "KPI-15", str(w.month))
        assert k["kpi"]["target"]["value"] == 50 and k["history"][0]["reason"].startswith("Two presses")
        assert len(k["series"]) == 12


def test_06_month_end_values_are_saved_once(w):
    mods = {"engineering", "warehouse", "production", "analytics", "quality"}
    with w.auth.request(w.viewer) as (db, _st):
        tz = KpiEngine().time_zone(db)
    nxt = w.month.shift(1)
    after = dt.datetime(nxt.year, nxt.month, 2, tzinfo=tz).astimezone(dt.timezone.utc)  # pretend the month has ended
    with w.auth.request(w.head) as (db, _st):
        db.set_reason("Month-end KPI values saved (test)")
        saved = w.an.engine.save_month_end(db, w.month, mods, after, "test")
    month_end = {k for k, v in CATALOGUE.items() if v.measured == "Month end" and not v.not_measured and v.module in mods}
    assert saved == len(month_end), "every month-end KPI that the modules cover"
    with w.auth.request(w.head) as (db, _st):
        assert w.an.engine.save_month_end(db, w.month, mods, after, "test") == 0, "saved once"
    with pytest.raises((DbError, Forbidden)):  # the app may not even try: no update right on saved values
        with w.auth.request(w.head) as (db, _st):
            db.sql("UPDATE analytics.kpi_snapshot SET value = 1")
    much_later = after + dt.timedelta(days=70)  # two months on, the live position comes from the saved value
    with w.auth.request(w.viewer) as (db, st):
        v = w.an.engine.one(db, "KPI-01", w.month, mods, much_later)["value"]
        v32 = w.an.engine.one(db, "KPI-32", w.month, mods, much_later)["value"]
    assert v["source"] == "saved" and v["denominator"] == 2 and v["partial"] is False
    assert v32["value"] == 2 and v32["source"] == "records", "an as-of position is worked out again from the records"


def test_07_dashboard_panels_attention_and_department_filter(w):
    with w.auth.request(w.viewer) as (db, _st):
        dep = str(db.must("create_department", code="PACK", name="Packing (test)", site_id=None)["id"])
    create(w, w.planner, w.eng, "assets", number="PK-01", name="Blister line", kind="equipment", location="Packing",
           gmp_critical=True, calibration_days=90, department_id=dep)
    with w.auth.request(w.viewer) as (db, st):
        eng = w.an.dashboard(db, st.principal, "engineering", str(w.month))
        only = w.an.dashboard(db, st.principal, "engineering", str(w.month), dep)
        ex = w.an.dashboard(db, st.principal, "executive", str(w.month))
        maint = w.an.dashboard(db, st.principal, "maintenance", str(w.month))
        with pytest.raises(Invalid):
            w.an.dashboard(db, st.principal, "engineering", str(w.month), "not-a-department")
    tile = {t["id"]: t for t in eng["tiles"]}
    tile_d = {t["id"]: t for t in only["tiles"]}
    # KPI-15 for the site: three critical calibrated assets, one in calibration; for Packing: the new line only
    assert (tile["KPI-15"]["value"]["numerator"], tile["KPI-15"]["value"]["denominator"]) == (1, 3)
    assert (tile_d["KPI-15"]["value"]["numerator"], tile_d["KPI-15"]["value"]["denominator"]) == (0, 1)
    assert tile_d["KPI-15"]["by_department"] and dep in {d["id"] for d in only["departments"]}
    # the overdue panel counts the same assets the calibration list names
    overdue = next(p for p in eng["panels"] if p["name"] == "overdue_engineering")
    cal = next(a for a in eng["attention"] if a["title"] == "Calibration overdue")
    assert overdue["series"][0]["values"][overdue["categories"].index("Calibration")] == len(cal["records"])
    assert {"PK-01", "TP-02"} <= {r["ref"] for r in cal["records"]}
    cal_d = next(a for a in only["attention"] if a["title"] == "Calibration overdue")
    assert [r["ref"] for r in cal_d["records"]] == ["PK-01"]
    # the scorecard restates the engine's states: KPI-15 is not met and belongs to Engineering
    sc = next(p for p in ex["panels"] if p["name"] == "scorecard")
    row = sc["categories"].index("Engineering")
    not_met = next(s for s in sc["series"] if s["name"] == "Not met")["values"][row]
    assert tile["KPI-15"]["value"]["state"] == "not_met" and not_met >= 1
    # maintenance: work raised this month adds up to KPI-31's work orders, completed to those done
    wk = next(p for p in maint["panels"] if p["name"] == "work_raised_completed")
    raised = sum(s["values"][-1] for s in wk["series"] if s["stack"] == "raised")
    done = next(s for s in wk["series"] if s["name"] == "Completed")["values"][-1]
    assert raised == value(w, "KPI-31")["denominator"] and done == value(w, "KPI-31")["numerator"]
    cause = next(p for p in maint["panels"] if p["name"] == "breakdowns_by_cause")
    assert cause["categories"] == ["worn bearing"] and cause["series"][0]["values"] == [1.0]


def test_08_reporting_store_gives_the_same_figures_and_cannot_write(w):
    with w.auth.request(w.viewer) as (db, st):
        primary = w.an.dashboard(db, st.principal, "engineering", str(w.month))
    w.auth.reporting_tx = make_tx("ardva_reporting", "ardva_kpitest")
    try:
        with w.auth.request(w.viewer) as (db, st), w.auth.reading(db, st) as rdb:
            assert rdb is not db
            store = w.an.dashboard(rdb, st.principal, "engineering", str(w.month))
            with pytest.raises((DbError, Forbidden)):
                rdb.run("save_kpi_snapshot", kpi_id="KPI-15", month=w.month.first_day(), value=1, numerator=1, denominator=1,
                        state_note=None, records="[]", saved_by="test")
    finally:
        w.auth.reporting_tx = None
    assert [t["value"] for t in store["tiles"]] == [t["value"] for t in primary["tiles"]]
    assert store["panels"] == primary["panels"] and store["attention"] == primary["attention"]
