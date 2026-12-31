"""One figure, the same everywhere, on twelve months of linked demo history (app/demo/history.py loaded through
the migration loader). For every dashboard and month: a tile, the KPI page, the month chart and the saved
RPT-512 report give the same value; "x of y" opens y records with x counted; the scorecard adds up to the KPIs
it counts; deviations raised less those closed is the change in the open count; and the plan's events show
where the plan puts them."""

from __future__ import annotations

import datetime as dt

import pytest

from app.demo import history
from app.kpi.catalogue import CATALOGUE, DASHBOARDS
from app.kpi.engine import KpiEngine
from app.services.analytics import AnalyticsService
from app.services.reports import ReportService
from tests.pgutil import requires_pg
from tests.test_stream_c import create, world
from tests.test_training_library import person, switch_on

pytestmark = requires_pg


@pytest.fixture(scope="module")
def w():
    x = world("ardva_recontest")
    for m in ("quality", "engineering", "analytics"):
        switch_on(x, m)
    x.an = AnalyticsService(x.auth, x.sig)
    x.rep = ReportService(x.auth, x.sig, x.an)
    x.viewer, _ = person(x, "viewer.one", "Director One", ["dashboard_viewer", "report_author"])
    with x.auth.request(x.admin) as (db, st):
        x.reports = history.load(db, st.principal.user_id)
        tz = KpiEngine().time_zone(db)
    x.months = history.window(tz, dt.datetime.now(dt.timezone.utc))
    return x


def test_01_every_load_reconciled(w):
    assert set(w.reports) == set(history.ORDER)
    for kind, rep in w.reports.items():
        assert rep["reconciled"] and rep["loaded"] == rep["rows"] and rep["source_sha256"] == rep["loaded_sha256"], kind
    with w.auth.request(w.admin) as (db, st), pytest.raises(RuntimeError):
        history.load(db, st.principal.user_id)


def test_02_tile_page_chart_and_report_agree(w):
    last = w.months[-1]
    rid = create(w, w.viewer, w.rep, "reports", code="RPT-512", to_month=str(last), from_month=None)["id"]
    with w.auth.request(w.viewer) as (db, st):
        report = {k["id"]: k["points"][-1] for k in w.rep.get(db, st.principal, "reports", rid)["record"]["content"]["kpis"]}
        for code in DASHBOARDS:
            d = w.an.dashboard(db, st.principal, code, str(last))
            charts = {c["kpi"]["id"]: c["points"] for c in d["charts"]}
            for t in d["tiles"]:
                page = w.an.kpi(db, st.principal, t["id"], str(last))
                v = page["value"]
                assert (t["value"]["value"], t["value"]["state"]) == (v["value"], v["state"]) == (report[t["id"]]["value"], report[t["id"]]["state"]), t["id"]
                assert page["series"][-1]["value"] == v["value"], t["id"]
                if t["id"] in charts:
                    assert charts[t["id"]][-1]["value"] == v["value"], t["id"]
                k = CATALOGUE[t["id"]]
                if k.mode == "ratio" and v["value"] is not None and t["id"] != "KPI-60":
                    assert v["denominator"] == sum(r["in_den"] for r in v["records"]), t["id"]
                    assert v["numerator"] == sum(r["in_num"] and r["in_den"] for r in v["records"]), t["id"]
                if k.mode == "count" and v["value"] is not None:
                    assert v["value"] == len(v["records"]), t["id"]


def test_03_splits_add_up(w):
    last = w.months[-1]
    with w.auth.request(w.viewer) as (db, st):
        ex = w.an.dashboard(db, st.principal, "executive", str(last))
        q = w.an.dashboard(db, st.principal, "quality", str(last))
    sc = next(p for p in ex["panels"] if p["name"] == "scorecard")
    counted = sum(sum(s["values"]) for s in sc["series"])
    measurable = [k for k in CATALOGUE.values() if not k.not_measured]
    assert 0 < counted <= len(measurable)
    rc = next(p for p in q["panels"] if p["name"] == "deviations_raised_closed")
    raised = dict(zip(rc["categories"], rc["series"][0]["values"]))
    closed = dict(zip(rc["categories"], rc["series"][1]["values"]))
    ages = next(p for p in q["panels"] if p["name"] == "open_by_age")
    open_at_end = sum(ages["series"][0]["values"])
    # the history starts with nothing open: what was raised and not closed in the window is open at its end
    assert sum(raised.values()) - sum(closed.values()) == open_at_end > 0


def test_04_the_plans_events_show(w):
    by_month = {m.month: str(m) for m in w.months}
    with w.auth.request(w.viewer) as (db, st):
        mf = w.an.dashboard(db, st.principal, "manufacturing", str(w.months[-1]))
        rel = w.an.dashboard(db, st.principal, "maintenance", str(w.months[-1]))
        apr19 = w.an.kpi(db, st.principal, "KPI-19", by_month[4])["value"]
        oct19 = w.an.kpi(db, st.principal, "KPI-19", by_month[10])["value"]
        sup_last = w.an.kpi(db, st.principal, "KPI-12", str(w.months[-1]))["value"]
        sup_before = w.an.kpi(db, st.principal, "KPI-12", str(w.months[-2]))["value"]
    decided = next(p for p in mf["panels"] if p["name"] == "batches_decided")
    rejected = dict(zip(decided["categories"], next(s for s in decided["series"] if s["name"] == "Rejected")["values"]))
    assert rejected[by_month[2]] >= 1 and rejected[by_month[6]] >= 1, rejected
    dots = next(p for p in mf["panels"] if p["name"] == "yield_by_product")
    assert min(d["value"] for pts in dots["points"] for d in pts) == 92.0
    cause = next(p for p in rel["panels"] if p["name"] == "breakdowns_by_cause")
    counts = dict(zip(cause["categories"], cause["series"][0]["values"]))
    assert counts["worn bearing (demo)"] >= 3 and counts["worn bearing (demo)"] == max(counts.values()), counts
    # the backlog: on-time closure in April is below October's
    assert apr19["value"] is not None and oct19["value"] is not None and apr19["value"] < oct19["value"]
    # the supplier re-evaluation fell due in November and is not done (a month-end position: worked out for the
    # last complete month; earlier months show only values saved at their month end)
    assert sup_last["denominator"] == 5 and sup_last["numerator"] == 4
    assert sup_before["value"] is None and sup_before["state_note"] == "No month-end value was saved for this month."
