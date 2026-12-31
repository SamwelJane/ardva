"""Validation testing through the service: a PQ prepared from the client pack template, approved by QA, executed
step by step (one failure, its test deviation, QA's closure with a retest, the retest passing), closed by QA as
accepted, and printed as PDF/A from the records."""

from __future__ import annotations

import pytest

from app.domain.errors import Conflict, Forbidden, Invalid, SegregationOfDuties, StaleVersion
from app.output.pdfa import check
from app.output.render import Layout
from app.services.validation import ValidationService
from app.validation.pq_templates import TEMPLATES
from tests.pgutil import requires_pg
from tests.test_stream_c import SIG, act, create, get, world
from tests.test_training_library import person, switch_on

pytestmark = requires_pg


@pytest.fixture(scope="module")
def w():
    x = world("ardva_validationtest")
    switch_on(x, "analytics")
    x.val = ValidationService(x.auth, x.sig)
    x.lead, _ = person(x, "val.lead", "Validation Lead One", ["validation_lead"])
    x.qa, _ = person(x, "qa.gov", "QA Governance One", ["qa_governance"])
    x.tester, _ = person(x, "tester.one", "Tester One", ["validation_tester"])
    return x


def run_script(w, protocol_id, script_id, results):
    out = act(w, w.tester, w.val, "protocols", protocol_id, "start_run", script_id=script_id, environment="Validation, release 1.4")
    rid = out["id"]
    for seq, res in enumerate(results, 1):
        act(w, w.tester, w.val, "runs", rid, "record_step", step_seq=seq, actual=f"Seen as expected at step {seq}" if res != "fail" else "Button missing",
            result=res)
    return rid


def test_01_templates_cover_the_pack(w):
    with w.auth.request(w.lead) as (db, st):
        t = w.val.templates(db, st.principal)
    assert {x["code"] for x in t} == set(TEMPLATES) and all(x["steps"] >= 4 for x in t)
    refs = {r for tpl in TEMPLATES.values() for sc in tpl["scripts"] for r in sc["requirement_refs"]}
    import csv
    from pathlib import Path
    known = {r["id"] for r in csv.DictReader((Path(__file__).resolve().parents[2] / "validation/requirements.csv").open())}
    assert refs <= known, refs - known


def test_02_pq_from_template_to_accepted(w):
    pid = create(w, w.lead, w.val, "protocols", template_code="PQ-QMS")["id"]
    got = get(w, w.val, "protocols", pid, w.lead)
    scripts = got["children"]["scripts"]
    assert got["record"]["number"].startswith("PQ-") and len(scripts) == len(TEMPLATES["PQ-QMS"]["scripts"])
    with pytest.raises(Conflict):  # not approved yet
        act(w, w.tester, w.val, "protocols", pid, "start_run", script_id=scripts[0]["id"], environment="Validation")
    # the author adds a site-specific script while it is a draft
    act(w, w.lead, w.val, "protocols", pid, "add_script", title="Site SOP numbering", objective="Deviation numbers follow the site SOP",
        requirement_refs=["URS-022"], risk="L", prerequisites=None, steps=[{"action": "Report a deviation", "expected": "Its number follows DEV-YYYY-NNNN"}])
    with pytest.raises(Forbidden):  # the author cannot approve: no permission, and the database also refuses the author
        act(w, w.lead, w.val, "protocols", pid, "approve", **SIG)
    act(w, w.qa, w.val, "protocols", pid, "approve", **SIG)
    with pytest.raises(Conflict):
        act(w, w.lead, w.val, "protocols", pid, "add_script", title="Late", objective="Too late", requirement_refs=[], risk="L",
            prerequisites=None, steps=[{"action": "x action", "expected": "y result"}])
    scripts = get(w, w.val, "protocols", pid, w.lead)["children"]["scripts"]
    # script 1 fails at its last step
    first = scripts[0]
    n = len(first["steps"])
    rid = run_script(w, pid, first["id"], ["pass"] * (n - 1) + ["fail"])
    with pytest.raises(Invalid):  # a failed step needs its test deviation
        act(w, w.tester, w.val, "runs", rid, "complete", **SIG)
    act(w, w.tester, w.val, "runs", rid, "raise_deviation", step_seq=n, description="QA role could not close the deviation", classification="major")
    assert act(w, w.tester, w.val, "runs", rid, "complete", **SIG)["status"] == "failed"
    td = get(w, w.val, "protocols", pid, w.lead)["children"]["deviations"][0]
    with pytest.raises(Forbidden):
        act(w, w.tester, w.val, "test_deviations", td["id"], "close", impact="No product impact", root_cause="Role set-up",
            resolution="Permission added", retest_required=True, **SIG)
    act(w, w.qa, w.val, "test_deviations", td["id"], "close", impact="No product impact", root_cause="Role set-up at the site",
        resolution="Permission added to the QA role", retest_required=True, quality_deviation=None, **SIG)
    # the others pass; closing before the retest is refused
    for sc in scripts[1:]:
        rid2 = run_script(w, pid, sc["id"], ["pass"] * len(sc["steps"]))
        act(w, w.tester, w.val, "runs", rid2, "complete", **SIG)
    with pytest.raises(Invalid):  # script 1 needs its retest
        act(w, w.qa, w.val, "protocols", pid, "close", result="accepted", conclusion="All scripts passed as expected", **SIG)
    rid3 = run_script(w, pid, first["id"], ["pass"] * n)
    act(w, w.tester, w.val, "runs", rid3, "complete", **SIG)
    act(w, w.qa, w.val, "protocols", pid, "close", result="accepted", conclusion="All scripts passed; the test deviation was resolved and retested", **SIG)
    rec = get(w, w.val, "protocols", pid, w.lead)
    assert rec["record"]["status"] == "closed" and rec["record"]["result"] == "accepted"
    assert [r["status"] for r in rec["children"]["runs"] if r["script_seq"] == 1] == ["failed", "passed"]
    with w.auth.request(w.lead) as (db, st):
        name, pdf = w.val.report(db, st.principal, pid, Layout(display_name="Demo Company Alpha (test)", time_zone="Africa/Nairobi"))
    assert name.endswith("-report.pdf") and check(pdf) == []
    w.pid = pid


def test_03_runs_belong_to_their_tester(w):
    pid = create(w, w.lead, w.val, "protocols", template_code="PQ-DATA")["id"]
    act(w, w.qa, w.val, "protocols", pid, "approve", **SIG)
    sc = get(w, w.val, "protocols", pid, w.lead)["children"]["scripts"][0]
    rid = act(w, w.tester, w.val, "protocols", pid, "start_run", script_id=sc["id"], environment="Validation")["id"]
    with pytest.raises((Forbidden, SegregationOfDuties)):
        act(w, w.qa, w.val, "runs", rid, "record_step", step_seq=1, actual="Not mine", result="pass")
    with w.auth.request(w.tester) as (db, st):
        assert [r["id"] for r in w.val.tasks(db, st.principal)["runs_in_progress"]] == [rid]
    run = get(w, w.val, "runs", rid, w.tester)
    assert len(run["children"]["steps"]) == len(sc["steps"]) and "actual" not in run["children"]["steps"][0]
    act(w, w.qa, w.val, "runs", rid, "invalidate", reason="Wrong environment chosen", row_version=run["record"]["row_version"])
    with pytest.raises((StaleVersion, Conflict)):
        act(w, w.tester, w.val, "runs", rid, "record_step", step_seq=1, actual="Late", result="pass")
