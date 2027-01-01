"""The intelligence screens on twelve months of linked demo records: the same figures as the dashboards, thresholds and
definitions agreed with a signature and never edited, findings that name their basis, analysis that says when there is
too little data, questions answered from records only, and the checks on the data itself."""

from __future__ import annotations

import datetime as dt
import re
import uuid

import pytest

from app.db.queries import SQL
from app.demo import history
from app.domain.errors import Conflict, Forbidden, Invalid, NotFound
from app.kpi.catalogue import CATALOGUE
from app.kpi.engine import KpiEngine, Month
from app.kpi.lineage import SOURCES, fingerprint, lineage
from app.services.analysis import PARETO, AnalysisService
from app.services.analytics import AnalyticsService
from app.services.common import Pending
from app.services.data_trust import DataTrustService
from app.services.governance import GovernanceService
from app.services.intelligence import IntelligenceService, _period, _words, thresholds_fit, tier_of
from tests.pgutil import psql, requires_pg
from tests.test_stream_c import SIG, create, world
from tests.test_training_library import person, switch_on

DB = "ardva_inteltest"


# ---- rules that need no database -------------------------------------------------------------------------------
def test_lineage_is_read_from_the_calculation():
    for k in CATALOGUE.values():
        line = lineage(k.id)
        assert bool(line["sources"]) == bool(k.query), k.id
        assert set(line["sources"]) <= set(SOURCES)
    assert lineage("KPI-19")["tables"] == ["quality.deviation"]
    assert "eng.work_order" in lineage("KPI-38")["tables"] and "eng.asset" in lineage("KPI-37")["tables"]
    assert "eng.calibration_due" in lineage("KPI-01")["functions"]


def test_fingerprint_changes_with_the_calculation(monkeypatch):
    before = fingerprint("KPI-19")
    fingerprint.cache_clear()
    assert fingerprint("KPI-19") == before
    monkeypatch.setitem(SQL, "kpi_19", SQL["kpi_19"].replace("30", "45"))
    fingerprint.cache_clear()
    assert fingerprint("KPI-19") != before
    fingerprint.cache_clear()


def test_an_exported_cell_is_safe_and_a_negative_number_stays_a_number():
    from app.api.v1.intelligence import _cell
    assert [_cell(v) for v in ("-5.2", "=1+1", "-1+cmd", "+44", "ok", -3, None)] == ["-5.2", "'=1+1", "'-1+cmd", "'+44", "ok", -3, None]


def test_tiers():
    low, high = {"kind": "min", "value": 90.0}, {"kind": "max", "value": 10.0}
    g = {"warning_value": 95, "critical_value": 80}
    assert [tier_of(v, "met" if v >= 90 else "not_met", low, g) for v in (97, 95, 92, 90, 85, 80, 50)] == \
           ["on_target", "on_target", "at_risk", "at_risk", "below_target", "critical", "critical"]
    h = {"warning_value": 8, "critical_value": 15}
    assert [tier_of(v, "met" if v <= 10 else "not_met", high, h) for v in (5, 8, 9, 12, 15)] == ["on_target", "on_target", "at_risk", "below_target", "critical"]
    assert tier_of(None, "nothing_due", low, g) == "no_data" and tier_of(3, "no_baseline", {"kind": "falling", "value": None}, None) == "no_data"
    assert tier_of(0, "met", high, None) == "on_target", "zero is a figure, not missing data"
    assert not thresholds_fit(low, 85, None) and not thresholds_fit(low, None, 95) and not thresholds_fit({"kind": "falling", "value": None}, 1, None)
    # a target moved past the warning value: the old thresholds are not applied
    assert tier_of(96, "met", {"kind": "min", "value": 96.0}, g) == "on_target"


def test_questions_are_split_into_words_and_months():
    assert _words("How many CAPAs are overdue this month?") == {"capa", "overdue"}
    last = Month(2026, 11)
    assert _period("deviations this month", last)[0] == Month(2026, 12)
    assert _period("in march", last)[0] == Month(2026, 3) and _period("in december", last)[0] == Month(2026, 12)
    assert _period("for december 2025", last)[0] == Month(2025, 12) and _period("may i see yield", last)[0] == last
    assert _period("in march", Month(2026, 1))[0] == Month(2025, 3)


# ---- against the records ------------------------------------------------------------------------------------------
@pytest.fixture(scope="module")
def w():
    x = world(DB)
    for m in ("quality", "engineering", "analytics"):
        switch_on(x, m)
    x.an = AnalyticsService(x.auth, x.sig)
    x.intel, x.stat, x.trust = IntelligenceService(x.auth, x.sig, x.an), AnalysisService(x.an), DataTrustService(x.an)
    x.viewer, _ = person(x, "viewer.one", "Director One", ["dashboard_viewer"])
    x.head, x.head_id = person(x, "head.qa", "Head of QA One", ["kpi_owner"])
    x.steward, _ = person(x, "sys.owner", "System Owner One", ["validation_lead"])
    x.outsider, _ = person(x, "out.sider", "Out Sider", ["qa_officer"])
    with x.auth.request(x.admin) as (db, st):
        history.load(db, st.principal.user_id)
        tz = KpiEngine().time_zone(db)
    x.months = history.window(tz, dt.datetime.now(dt.timezone.utc))
    x.last = str(x.months[-1])
    return x


def ask(w, f, *a, token=None, **k):
    with w.auth.request(token or w.viewer) as (db, st):
        return f(db, st.principal, *a, **k)


@requires_pg
def test_01_scorecard_and_home_equal_the_kpi_pages(w):
    card = {k["id"]: k for k in ask(w, w.intel.scorecard, w.last)["kpis"]}
    assert list(card) == list(CATALOGUE)
    for kid in CATALOGUE:
        page = ask(w, w.an.kpi, kid, w.last)["value"]
        assert (card[kid]["value"], card[kid]["state"], card[kid]["previous"]["value"]) == (page["value"], page["state"], page["previous"]["value"]), kid
    h = ask(w, w.intel.home, w.last)
    assert sum(h["totals"].values()) == 63 and h["governed"] == 0 and h["last_record_change"]
    board = next(p for p in ask(w, w.an.dashboard, "executive", w.last)["panels"] if p["name"] == "scorecard")
    met = dict(zip(board["categories"], board["series"][0]["values"], strict=True))
    for a in h["areas"]:
        assert a["tiers"]["on_target"] + a["tiers"]["at_risk"] == met.get(a["area"], 0), a["area"]
    assert all(len(k["points"]) == 12 for k in h["headline"])
    missing = [k for k in card.values() if k["value"] is None]
    assert missing and all(k["tier"] == "no_data" and k["variance"] is None for k in missing), "no figure is never shown as zero"


@requires_pg
def test_02_permissions(w):
    for f in (w.intel.home, w.intel.scorecard, w.intel.insights, w.stat.options, w.stat.forecasts, w.trust.quality, w.trust.sources, w.trust.report_calendar):
        with pytest.raises(Forbidden):
            ask(w, f, token=w.outsider)
    with pytest.raises(Forbidden):
        ask(w, w.intel.ask, "overdue CAPA", token=w.outsider)
    with w.auth.request(w.viewer) as (db, st):
        with pytest.raises(Forbidden):
            w.intel.agree(db, st, "KPI-19", {}, Pending())
        with pytest.raises(Forbidden):
            w.trust.record_source(db, st.principal, "quality", {})
        ops = w.trust.operations(db, db, st.principal)
    assert ops["messages"] is None and ops["keys"] is None, "messages and keys are for the integration administrator"


def definition(w, **over):
    return {"purpose": "Shows whether investigations finish in time", "owner_id": w.head_id, "department_id": None, "warning_value": 95.0, "critical_value": 70.0,
            "reason": "Agreed in the March management review", **SIG, **over}


@requires_pg
def test_03_a_definition_is_signed_versioned_and_never_edited(w):
    with w.auth.request(w.head) as (db, st):
        with pytest.raises(Invalid) as e:
            w.intel.agree(db, st, "KPI-19", definition(w, warning_value=85.0), Pending())
        assert "warning_value" in e.value.details["fields"]
        with pytest.raises(Invalid):
            w.intel.agree(db, st, "KPI-08", definition(w), Pending())  # a falling target has no fixed value to warn against
        with pytest.raises(Invalid):
            w.intel.agree(db, st, "KPI-19", definition(w, owner_id=uuid.uuid4()), Pending())
    bad = Pending()
    with w.auth.request(w.head) as (db, st):
        assert w.intel.agree(db, st, "KPI-19", definition(w, signature={"password": "wrong", "code": None}), bad) is None
    assert bad.error is not None
    for n in (1, 2):
        with w.auth.request(w.head) as (db, st):
            assert w.intel.agree(db, st, "KPI-19", definition(w), Pending())["version"] == n
    g = ask(w, w.intel.governance, "KPI-19", w.last)
    assert [v["version_no"] for v in g["versions"]] == [2, 1] and not g["versions"][0]["calculation_changed"]
    assert g["lineage"]["tables"] == ["quality.deviation"] and all(t["same"] for t in g["target_then"])
    k = next(k for k in ask(w, w.intel.scorecard, w.last)["kpis"] if k["id"] == "KPI-19")
    assert k["owner"] == "Head of QA One" and k["version"] == 2 and k["warning"] == 95
    with pytest.raises(Exception, match="never edited"):
        psql(DB, "UPDATE analytics.kpi_governance SET purpose = 'something else entirely'")
    with pytest.raises(Exception):
        psql(DB, "DELETE FROM analytics.kpi_governance")


@requires_pg
def test_04_a_changed_target_marks_the_months_run_under_the_old_one(w):
    with w.auth.request(w.head) as (db, st):
        w.an.set_target(db, st, "KPI-49", {"kind": "min", "value": 95, "reason": "Raised by the management review", **SIG}, Pending())
    g = ask(w, w.intel.governance, "KPI-49", w.last)
    assert all(t["value"] == 90 and not t["same"] for t in g["target_then"])


@requires_pg
def test_05_findings_name_their_kind_and_basis(w):
    got = ask(w, w.intel.insights, w.last)["insights"]
    assert got and {i["kind"] for i in got} <= {"event", "finding", "forecast"} and all(i["basis"] and i["title"] and i["link"] for i in got)
    assert len({i["id"] for i in got}) == len(got)
    card = {k["id"]: k for k in ask(w, w.intel.scorecard, w.last)["kpis"]}
    missed = {i["kpi"] for i in got if i["id"].startswith("target:")}
    assert missed == {k for k, v in card.items() if v["state"] == "not_met"}
    for i in (i for i in got if i["id"].startswith("failures:")):
        ref = i["records"][0]["ref"]
        n = psql(DB, f"SELECT count(*) FROM eng.work_order w JOIN eng.asset a ON a.id = w.asset_id WHERE a.number = '{ref}' AND w.kind = 'breakdown'")
        assert int(n.splitlines()[-1]) >= 3


@requires_pg
def test_06_analysis_reports_or_says_what_is_missing(w):
    opts = ask(w, w.stat.options)
    assert {g["label"].split(",")[0] for g in opts["groups"]} >= {"KPI", "Batch yield"}
    s = ask(w, w.stat.analyse, "kpi:KPI-19", w.last, 12, None, "kpi:KPI-08")
    page = ask(w, w.an.kpi, "KPI-19", w.last)["series"]
    assert [p["value"] for p in s["points"]] == [p["value"] for p in page if p["value"] is not None]
    assert s["summary"]["n"] == len(s["points"]) and not s["capability"]["ok"] and "target" in s["capability"]["why"]
    assert s["relation"]["ok"] and -1 <= s["relation"]["rho"] <= 1 and "not cause" in " ".join(s["relation"]["assumes"])
    short = ask(w, w.stat.analyse, "kpi:KPI-19", w.last, 6)
    for part in ("control", "trend", "shape", "outliers", "periods"):
        assert not short[part]["ok"] and "at least" in short[part]["why"], part
    product = next(i["value"] for g in opts["groups"] if g["label"].startswith("Batch yield") for i in g["items"])
    y = ask(w, w.stat.analyse, product, w.last, 12)
    assert y["points"][0]["kind"] == "batches" and y["control"]["ok"] and sum(b["n"] for b in y["shape"]["bins"]) == y["summary"]["n"]
    with pytest.raises(NotFound):
        ask(w, w.stat.analyse, "yield:No such product", w.last)
    with pytest.raises(NotFound):
        ask(w, w.stat.analyse, "table:core.app_user", w.last)
    with pytest.raises(Invalid):
        ask(w, w.stat.analyse, "kpi:KPI-19", w.last, 240)


@requires_pg
def test_07_pareto_counts_every_record_once(w):
    for by in PARETO:
        assert ask(w, w.stat.pareto, by, w.last)["title"]
    tz = "Africa/Nairobi"
    p = ask(w, w.stat.pareto, "deviation_category", w.last)
    n = psql(DB, f"SELECT count(*) FROM quality.deviation WHERE status <> 'cancelled' AND to_char(reported_at AT TIME ZONE '{tz}', 'YYYY-MM') BETWEEN '{w.months[0]}' AND '{w.last}'")
    assert p["total"] == int(n.splitlines()[-1]) and p["rows"][-1]["cumulative"] == pytest.approx(100)


@requires_pg
def test_08_forecasts_carry_a_range_and_their_test(w):
    f = ask(w, w.stat.forecasts, "KPI-19")
    assert f["register"] is None and {x["title"] for x in f["workload"]} >= {"Deviations raised", "Work orders raised"}
    for x in [*f["workload"], f["kpi"]]:
        assert x["ok"] or x["why"]
        for q in x.get("points", []):
            assert q["low"] <= q["value"] <= q["high"] and q["trials"] >= 1 and q["month"] > f["month"]
    assert f["kpi"]["ok"] and max(q["high"] for q in f["kpi"]["points"]) <= 100
    assert all(r["ok"] == (r["events"] >= 3) and r["chance_low"] <= r["chance"] <= r["chance_high"] for r in [*f["failures"], *f["recurrence"]])


@requires_pg
def test_09_questions_are_answered_from_records_only(w):
    a = ask(w, w.intel.ask, f"What was the batch yield in {dt.date(2000, w.months[-2].month, 1):%B}?")
    assert a["answer"]["id"] == "KPI-43" and a["month"] == str(w.months[-2])
    assert a["answer"]["value"] == ask(w, w.an.kpi, "KPI-43", str(w.months[-2]))["value"]["value"]
    a = ask(w, w.intel.ask, "Which CAPAs are overdue?")
    assert a["lists"][0]["title"] == "Overdue CAPA"
    for q in ("Should we release batch B2026-0431?", "Can you approve this deviation for me"):
        r = ask(w, w.intel.ask, q)
        assert "GMP decision" in r["refused"] and r["answer"] is None and not r["lists"]
    r = ask(w, w.intel.ask, "What is the weather in Mombasa?")
    assert r["answer"] is None and not r["lists"], "no match gives no answer"
    expect = {"mttr": "KPI-33", "stock accuracy last month": "KPI-56", "how is our right first time rate": "KPI-44", "OOS frequency": "KPI-50",
              "laboratory turnaround time": "KPI-48", "calibration compliance": "KPI-15", "customer returns": "KPI-60", "maintenance backlog": "KPI-32"}
    for q, kid in expect.items():
        assert (ask(w, w.intel.ask, q)["answer"] or {}).get("id") == kid, q


@requires_pg
def test_10_sources_and_checks(w):
    src = {s["source"]: s for s in ask(w, w.trust.sources)["sources"]}
    assert src["quality"]["state"] == "not_agreed" and src["quality"]["last_change"] and "KPI-19" in src["quality"]["kpis"]
    with w.auth.request(w.steward) as (db, st):
        w.trust.record_source(db, st.principal, "quality", {"owner_id": w.head_id, "max_age_days": 7, "note": None, "reason": "Agreed with the quality unit"})
        with pytest.raises(NotFound):
            w.trust.record_source(db, st.principal, "payroll", {"owner_id": w.head_id, "reason": "Agreed with the quality unit"})
    q = next(s for s in ask(w, w.trust.sources)["sources"] if s["source"] == "quality")
    assert q["state"] == "fresh" and q["owner"] == "Head of QA One" and q["version"] == 1
    checks = {c["key"]: c for c in ask(w, w.trust.quality)["checks"]}
    n = psql(DB, "SELECT count(*) FROM quality.deviation WHERE nullif(btrim(location), '') IS NULL AND status <> 'cancelled'").splitlines()[-1]
    assert checks["deviation_place"]["count"] <= int(n) and all(len(c["records"]) <= 25 for c in checks.values())
    assert set(checks) >= {"month_end", "breakdown_cause", "deviation_department"}
    cal = ask(w, w.trust.report_calendar)
    assert len(cal["months"]) == 12 and cal["months"][0]["period"] == w.last


@requires_pg
def test_11_views_belong_to_one_person(w):
    pin = ask(w, w.intel.save_view, "kpi", "kpi-19", "")
    ask(w, w.intel.save_view, "view", "/modules/analytics/statistics?series=kpi:KPI-19&months=24", "On-time closure")
    h = ask(w, w.intel.home, w.last)
    assert [k["id"] for k in h["pinned"]] == ["KPI-19"] and h["views"][0]["label"] == "On-time closure"
    assert ask(w, w.intel.home, w.last, token=w.head)["pinned"] == []
    with pytest.raises(NotFound):
        ask(w, w.intel.drop_view, pin["id"], token=w.head)
    ask(w, w.intel.drop_view, pin["id"])
    assert ask(w, w.intel.home, w.last)["pinned"] == []
    for bad in ("https://example.org/", "/admin/people", "/modules/analytics/../../x y", "//evil.example/analytics/"):
        with pytest.raises(Invalid):
            ask(w, w.intel.save_view, "view", bad, "A view")


@requires_pg
def test_12_the_same_order_is_not_imported_twice(w):
    gov = GovernanceService(w.auth, w.sig)
    importer, _ = person(w, "data.importer", "Data Importer", ["integration_operator"])
    create(w, w.store, w.wh, "materials", code="TAB-DUP", name="Test tablets 10 mg", kind="finished", unit="packs", storage="",
           shelf_life_months=24, controlled=False, gtin=None)
    code = ["TAB-DUP"]
    head = "customer,order_ref,product_code,quantity\n"
    first = create(w, importer, gov, "imports", source="erp_orders", file_name="orders.csv", content=f"{head}Afya Pharmacy,SO-1,{code[-1]},10\nAfya Pharmacy,SO-2,{code[-1]},wrong\n")
    assert (first["rows_imported"], first["rows_rejected"]) == (1, 1)
    rows = ask(w, w.trust.rejected, first["id"])["rows"]
    assert rows[0]["order_ref"] == "SO-2" and rows[0]["line_in_file"] == 3
    # the downloaded file, corrected, is a file the import takes: its columns come first and in their order, the reason after them
    assert list(rows[0]) == ["customer", "order_ref", "product_code", "quantity", "rejected_because", "line_in_file"]
    text = ",".join(rows[0]) + "\n" + ",".join(str(v).replace(",", ";") for v in {**rows[0], "quantity": "7", "order_ref": "SO-9"}.values()) + "\n"
    fixed = create(w, importer, gov, "imports", source="erp_orders", file_name="fixed.csv", content="\ufeff" + text)
    assert (fixed["rows_imported"], fixed["rows_rejected"]) == (1, 0)
    again = create(w, importer, gov, "imports", source="erp_orders", file_name="orders-2.csv", content=f"{head}Afya Pharmacy,SO-1,{code[-1]},10\nAfya Pharmacy,SO-2,{code[-1]},5\n")
    assert (again["rows_imported"], again["rows_rejected"]) == (1, 1)
    with pytest.raises(Conflict):
        create(w, importer, gov, "imports", source="erp_orders", file_name="orders-3.csv", content=f"{head}Afya Pharmacy,SO-1,{code[-1]},10\nAfya Pharmacy,SO-2,{code[-1]},5\n")


@requires_pg
def test_13_every_panel_draws_for_every_dashboard(w):
    from app.kpi.extras import LAYOUT
    for code, lay in LAYOUT.items():
        got = {p["name"]: p for p in ask(w, w.an.dashboard, code, w.last)["panels"]}
        assert set(got) == set(lay["panels"]), code
        for p in got.values():
            for s in p.get("series", []):
                assert len(s["values"]) == len(p["categories"]), p["name"]


@requires_pg
def test_14_the_database_keeps_other_companies_out(w):
    seen = psql(DB, "SET ROLE ardva_app; SELECT set_config('app.tenant_id', gen_random_uuid()::text, false); SELECT count(*) FROM analytics.kpi_governance;"
                    " SELECT count(*) FROM analytics.last_changes(ARRAY['quality.deviation']) WHERE changed_at IS NOT NULL;").splitlines()
    assert seen[-2:] == ["0", "0"]


@requires_pg
def test_15_over_http(w, tmp_path):
    import base64
    import os

    from fastapi.testclient import TestClient

    from app.main import create_app
    from app.core.config import Settings
    from tests.test_services import make_tx

    settings = Settings(secret_box_key=base64.b64encode(os.urandom(32)).decode(), badge_pepper=base64.b64encode(os.urandom(32)).decode(),
                        file_storage_dir=str(tmp_path), cookie_secure=False)
    app = create_app(settings, make_tx("ardva_app", DB), make_tx("ardva_platform", DB))
    c = TestClient(app, headers={"X-Ardva-Client": "web"})
    base = "/api/v1/analytics"
    assert c.get(f"{base}/home").status_code == 401
    c.cookies.set("ardva_session", w.viewer)
    for path in ("home", "scorecard", "insights", "analysis/options", "analysis?series=kpi:KPI-19", "analysis/pareto?by=root_cause", "forecasts?kpi=KPI-19",
                 "data/quality", "data/sources", "data/operations", "report-calendar", "kpis/KPI-19/governance", "kpis/KPI-19", "dashboards/ai"):
        r = c.get(f"{base}/{path}")
        assert r.status_code == 200 and r.json(), path
    r = c.get(f"{base}/scorecard?format=csv&month={w.last}")
    lines = r.content.decode("utf-8-sig").splitlines()
    assert r.headers["content-type"].startswith("text/csv") and len(lines) == 64 and lines[0].startswith("KPI,Area") and not re.search(r"KPI-\d", r.text)
    n = psql(DB, "SELECT count(*) FROM audit.audit_event WHERE action = 'REPORT_EXPORTED' AND table_name = 'analytics.scorecard'").splitlines()[-1]
    assert int(n) == 1, "a file that leaves the system is in the audit trail"
    assert c.post(f"{base}/ask", json={"question": "overdue CAPA"}).json()["lists"]
    pin = c.post(f"{base}/views", json={"kind": "kpi", "target": "KPI-20"})
    assert pin.status_code == 201 and c.post(f"{base}/views/{pin.json()['id']}/remove").status_code == 200
    assert c.post(f"{base}/kpis/KPI-19/governance", json={**definition(w), "owner_id": str(w.head_id)}).status_code == 403
    assert c.post(f"{base}/data/sources/quality", json={"owner_id": str(w.head_id), "reason": "Not allowed to do this"}).status_code == 403
    assert c.get(f"{base}/analysis?series=kpi:KPI-19&months=99").status_code == 422
    assert c.get(f"{base}/kpis/KPI-99/governance").status_code == 404
