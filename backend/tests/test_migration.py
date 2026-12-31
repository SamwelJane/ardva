"""Migration through the service: a CSV file of deviations from an earlier system, mapped (user names and
department codes resolved, unknown ones rejected with the reason), rehearsed and reconciled, approved by QA
with a signature, loaded with the original dates, and then counted by the KPIs like any other record."""

from __future__ import annotations

import pytest

from app.domain.errors import Conflict, Invalid, SegregationOfDuties
from app.services.analytics import AnalyticsService
from app.services.migration import MigrationService
from tests.pgutil import requires_pg
from tests.test_stream_c import SIG, act, create, get, world
from tests.test_training_library import person, switch_on

pytestmark = requires_pg

CSV = """number,title,description,category,department,occurred_at,discovered_at,immediate_action,reported_by,reported_at,status,classification,investigator,due_date,closed_by,closed_at
LEG-0001,Label roll mix-up,Two label rolls were mixed on the line,process,PACK,2026-03-03T08:00:00+03:00,2026-03-03T09:00:00+03:00,Line stopped,lead.one,2026-03-03T09:10:00+03:00,closed,major,lead.one,2026-04-02,qa.gov,2026-03-20T16:00:00+03:00
LEG-0002,Balance check failed,Daily check of the balance failed,equipment,PACK,2026-03-10T08:00:00+03:00,2026-03-10T08:05:00+03:00,Balance tagged,lead.one,2026-03-10T08:30:00+03:00,closed,minor,lead.one,2026-04-09,qa.gov,2026-04-20T10:00:00+03:00
LEG-0003,Unknown reporter,Reported by someone who left,other,PACK,2026-03-11T08:00:00+03:00,2026-03-11T08:05:00+03:00,Noted,someone.gone,2026-03-11T08:30:00+03:00,reported,,,,,
"""


@pytest.fixture(scope="module")
def w():
    x = world("ardva_migrationtest")
    switch_on(x, "quality")
    switch_on(x, "analytics")
    x.mig = MigrationService(x.auth, x.sig)
    x.an = AnalyticsService(x.auth, x.sig)
    x.lead, _ = person(x, "lead.one", "Migration Lead One", ["migration_lead", "dashboard_viewer", "qa_governance"])
    x.qagov, _ = person(x, "qa.gov", "QA Governance One", ["qa_governance"])
    with x.auth.request(x.admin) as (db, _st):
        db.must("create_department", code="PACK", name="Packing (test)", site_id=None)
    return x


def test_01_csv_to_loaded_records(w):
    out = create(w, w.lead, w.mig, "runs", kind="deviations", source_system="Legacy QMS", file_name="deviations.csv", content=CSV)
    rec = get(w, w.mig, "runs", out["id"], w.lead)
    r = rec["record"]
    assert r["rows_count"] == 2 and r["rejected_count"] == 1
    assert "No user 'someone.gone'" in rec["children"]["rejected"][0]["reason"] and rec["children"]["rejected"][0]["line"] == 4
    report = act(w, w.lead, w.mig, "runs", out["id"], "rehearse")["report"]
    assert report["reconciled"] and report["loaded"] == 2 and report["rejected"] == 1 and report["mismatches"] == []
    assert report["source_sha256"] == report["loaded_sha256"]
    with pytest.raises(SegregationOfDuties):
        act(w, w.lead, w.mig, "runs", out["id"], "approve", **SIG)
    with pytest.raises(Conflict):  # not approved yet
        act(w, w.lead, w.mig, "runs", out["id"], "load")
    act(w, w.qagov, w.mig, "runs", out["id"], "approve", **SIG)
    report = act(w, w.lead, w.mig, "runs", out["id"], "load")["report"]
    assert report["reconciled"] and report["after"] - report["before"] == 2
    assert get(w, w.mig, "runs", out["id"], w.lead)["record"]["status"] == "loaded"
    # the migrated records count in the KPIs of the months they were closed: LEG-0001 on time in March,
    # LEG-0002 late in April
    with w.auth.request(w.lead) as (db, st):
        march = w.an.kpi(db, st.principal, "KPI-19", "2026-03")["value"]
        april = w.an.kpi(db, st.principal, "KPI-19", "2026-04")["value"]
    assert [(r["ref"], r["in_num"]) for r in march["records"]] == [("LEG-0001", True)] and march["value"] == 100.0
    assert [(r["ref"], r["in_num"]) for r in april["records"]] == [("LEG-0002", False)] and april["value"] == 0.0
    with pytest.raises(Conflict):
        create(w, w.lead, w.mig, "runs", kind="deviations", source_system="Legacy QMS", file_name="again.csv", content=CSV)


def test_02_bad_files(w):
    with pytest.raises(Invalid):
        create(w, w.lead, w.mig, "runs", kind="deviations", source_system="Legacy QMS", file_name="x.csv",
               content="number,colour\nX-1,blue\n")
    with pytest.raises(Invalid):
        create(w, w.lead, w.mig, "runs", kind="deviations", source_system="Legacy QMS", file_name="x.csv",
               content="number,signature_id\nX-1,abc\n")
    with w.auth.request(w.lead) as (db, st):
        kinds = {t["kind"]: t for t in w.mig.describe(db, st.principal)}
    assert "reported_by" in {r["fills"] for r in kinds["deviations"]["references"]} and "title" in kinds["deviations"]["fields"]
