"""Numbered reports against a real PostgreSQL: RPT-512 to RPT-515 take the KPI engine's figures unchanged (the
same values the dashboards and KPI pages show), are numbered by revision, are signed by three different
people in order, and print as PDF/A from the saved content."""

from __future__ import annotations

import datetime as dt

import pytest

from app.domain.errors import Forbidden, Invalid, SegregationOfDuties
from app.kpi.engine import KpiEngine, last_complete_month
from app.output.pdfa import check
from app.output.render import Layout
from app.services.analytics import AnalyticsService
from app.services.engineering import EngineeringService
from app.services.reports import ReportService
from tests.pgutil import requires_pg
from tests.test_stream_c import SIG, act, create, world
from tests.test_training_library import person, switch_on

pytestmark = requires_pg


@pytest.fixture(scope="module")
def w():
    x = world("ardva_reporttest")
    switch_on(x, "engineering")
    switch_on(x, "analytics")
    x.eng = EngineeringService(x.auth, x.sig)
    x.an = AnalyticsService(x.auth, x.sig)
    x.rep = ReportService(x.auth, x.sig, x.an)
    x.author, _ = person(x, "rpt.author", "Report Author One", ["report_author"])
    x.reviewer, _ = person(x, "rpt.reviewer", "Report Reviewer One", ["report_reviewer"])
    x.approver, _ = person(x, "rpt.approver", "Report Approver One", ["report_approver", "report_reviewer"])
    x.viewer, _ = person(x, "viewer.one", "Director One", ["dashboard_viewer"])
    x.planner, _ = person(x, "planner.one", "Planner One", ["engineering_planner"])
    for n in ("TP-01", "TP-02"):
        create(x, x.planner, x.eng, "assets", number=n, name="Tablet press", kind="equipment", location="Compression",
               gmp_critical=True, calibration_days=90)
    with x.auth.request(x.viewer) as (db, _st):
        x.month = last_complete_month(KpiEngine().time_zone(db))
    return x


def make(w, **data):
    return create(w, w.author, w.rep, "reports", **data)


def get(w, rid):
    with w.auth.request(w.viewer) as (db, st):
        return w.rep.get(db, st.principal, "reports", rid)


def test_01_monthly_report_holds_the_dashboard_figures(w):
    out = make(w, code="RPT-512", to_month=str(w.month), from_month=None)
    assert out["number"] == f"RPT-512-{w.month}-R1"
    rec = get(w, out["id"])["record"]
    content = rec["content"]
    assert content["months"] == [str(w.month)] and len(content["kpis"]) == 63
    with w.auth.request(w.viewer) as (db, st):
        for k in content["kpis"]:
            screen = w.an.kpi(db, st.principal, k["id"], str(w.month))["value"]
            mine = k["points"][-1]
            assert (mine["value"], mine["numerator"], mine["denominator"], mine["state"]) == \
                (screen["value"], screen["numerator"], screen["denominator"], screen["state"]), k["id"]
        ex = w.an.dashboard(db, st.principal, "executive", str(w.month))
    board = next(p for p in ex["panels"] if p["name"] == "scorecard")
    for row in content["scorecard"]:
        i = board["categories"].index(row["area"])
        assert [row["met"], row["not_met"], row["nothing_due"]] == [s["values"][i] for s in board["series"]], row["area"]
    assert rec["status"] == "draft" and len(rec["content_sha256"]) == 64


def test_02_three_signatures_in_order_by_three_people(w):
    rid = make(w, code="RPT-515", to_month=str(w.month), from_month=str(w.month.shift(-2)))["id"]
    with pytest.raises(Forbidden):
        act(w, w.reviewer, w.rep, "reports", rid, "prepare", **SIG)
    act(w, w.author, w.rep, "reports", rid, "prepare", **SIG)
    act(w, w.reviewer, w.rep, "reports", rid, "review", note="Figures checked against the dashboards", **SIG)
    with pytest.raises(Forbidden):
        act(w, w.reviewer, w.rep, "reports", rid, "approve", **SIG)
    act(w, w.approver, w.rep, "reports", rid, "approve", **SIG)
    got = get(w, rid)
    assert got["record"]["status"] == "approved" and [s["meaning"] for s in got["signatures"]] == ["authored", "reviewed", "approved"]
    assert len(got["record"]["content"]["months"]) == 3
    # preparing the same report again gives revision 2; approving it supersedes revision 1
    rid2 = make(w, code="RPT-515", to_month=str(w.month), from_month=str(w.month.shift(-2)))["id"]
    rec2 = get(w, rid2)["record"]
    assert rec2["number"].endswith("-R2") and rec2["revision"] == 2
    act(w, w.author, w.rep, "reports", rid2, "prepare", **SIG)
    act(w, w.approver, w.rep, "reports", rid2, "review", note=None, **SIG)
    with pytest.raises(SegregationOfDuties):
        act(w, w.approver, w.rep, "reports", rid2, "approve", **SIG)


def test_03_periods_fit_the_report(w):
    current = w.month.shift(1)
    with pytest.raises(Invalid):
        make(w, code="RPT-512", to_month=str(current), from_month=None)
    with pytest.raises(Invalid):
        make(w, code="RPT-515", to_month=str(w.month), from_month=str(w.month.shift(-12)))
    year = w.month.year - 1
    out = make(w, code="RPT-513", to_month=f"{year}-06", from_month=None)
    rec = get(w, out["id"])["record"]
    assert out["number"] == f"RPT-513-{year}-R1" and rec["content"]["months"][0] == f"{year}-01" and len(rec["content"]["months"]) == 12
    out = make(w, code="RPT-514", to_month=str(w.month), from_month=None)
    rec = get(w, out["id"])["record"]
    assert len(rec["content"]["months"]) == 12 and {b["dashboard"] for b in rec["content"]["open_records"]} >= {"Engineering and asset health"}
    cal = next(lst for b in rec["content"]["open_records"] for lst in b["lists"] if lst["title"] == "Calibration overdue")
    assert {r["ref"] for r in cal["records"]} == {"TP-01", "TP-02"}


def test_04_pdf_from_the_saved_content(w):
    rid = make(w, code="RPT-512", to_month=str(w.month.shift(-1)), from_month=None)["id"]
    with w.auth.request(w.viewer) as (db, st):
        name, pdf = w.rep.pdf(db, st.principal, rid, Layout(display_name="Demo Company Alpha (test)", time_zone="Africa/Nairobi"))
    assert name == f"RPT-512-{w.month.shift(-1)}-R1.pdf" and pdf.startswith(b"%PDF") and check(pdf) == []
    with w.auth.request(w.planner) as (db, st), pytest.raises(Forbidden):  # reading reports needs analytics.read
        w.rep.pdf(db, st.principal, rid, Layout(display_name="x"))


def test_05_withdraw_before_approval_only(w):
    rid = make(w, code="RPT-512", to_month=str(w.month.shift(-2)), from_month=None)["id"]
    act(w, w.author, w.rep, "reports", rid, "withdraw", reason="Prepared before the month-end review")
    assert get(w, rid)["record"]["status"] == "withdrawn"
    with w.auth.request(w.viewer) as (db, st):
        listed = w.rep.records(db, st.principal, "reports", open_only=True)
    assert rid not in {r["id"] for r in listed}
    assert dt.date.fromisoformat(str(listed[0]["period_end"])) < dt.date.today()
