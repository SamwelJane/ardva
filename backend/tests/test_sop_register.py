"""The SOP coverage register through the services against a real PostgreSQL: signed decisions, what counts as covered, who
sees which document, the regulations, their impact assessments, and the page of one document."""

from __future__ import annotations

import csv
import datetime as dt
import io
import json

import pytest

from app.db.base import Context, DbError
from app.domain.errors import Conflict, DomainError, Forbidden, Invalid, SignatureFailed, StaleVersion
from app.services.admin import OrgService
from app.services.common import Pending
from app.services.documents import DocumentService
from app.services.quality_records import QualityRecordsService
from app.services.sop import SopService
from app.services.sop_register import SopRegisterService, percent, tally, topic_state
from app.services.training import TrainingService
from tests.pgutil import requires_pg
from tests.pgwire import WireTxFactory
from tests.test_stream_c import world
from tests.test_training_library import PW, person, switch_on

SIG = {"password": PW, "code": None}
DB = "ardva_sopregtest"
SOURCE = {"source_url": "https://health.ec.europa.eu/x", "published_on": None, "effective_on": None}


# ---- rules without a database -------------------------------------------------------------------------------
def test_the_percentage_leaves_out_what_does_not_apply_and_never_rounds_up():
    rows = [{"state": "covered"}] * 199 + [{"state": "none"}] + [{"state": "not_applicable"}] * 50
    t = tally(rows)
    assert (t["total"], t["applicable"], t["not_applicable"], t["percent"]) == (250, 200, 50, 99.5)
    assert percent(9999, 10000) == 99.9 and percent(3, 3) == 100 and percent(0, 0) is None


def test_a_topic_is_as_far_as_its_least_advanced_sop():
    def lines(*s):
        return [{"state": x} for x in s]
    assert topic_state([]) == "none"
    assert topic_state(lines("covered", "none")) == "none"
    assert topic_state(lines("covered", "being_written")) == "being_written"
    assert topic_state(lines("covered", "not_applicable")) == "covered"
    assert topic_state(lines("not_applicable")) == "not_applicable"


# ---- with one ------------------------------------------------------------------------------------------------
@pytest.fixture(scope="module")
def w():
    x = world(DB)
    for m in ("documents", "quality", "training"):
        switch_on(x, m)
    x.docs = DocumentService(x.auth, x.sig)
    x.docs.on_effective.append(TrainingService(x.auth, x.sig).on_version_effective)
    x.quality = QualityRecordsService(x.auth, x.sig)
    x.reg = SopRegisterService(x.auth, x.sig, x.quality)
    x.sop = SopService(x.auth, x.sig, x.docs)
    x.author, _ = person(x, "reg.author", "Reg Author", ["doc_author", "deviation_reporter"])
    x.checker, _ = person(x, "reg.checker", "Reg Checker", ["doc_reviewer"])
    x.approver, _ = person(x, "reg.approver", "Reg Approver", ["doc_approver"])
    x.qa1, _ = person(x, "reg.qa", "Reg Quality", ["doc_qa_release", "change_proposer", "qa_specialist"])
    x.reader, x.reader_id = person(x, "reg.reader", "Reg Reader", ["doc_reader"])
    org = OrgService()
    with x.auth.request(x.admin) as (db, st):
        x.site = org.create_site(db, st.principal, code="NBO", name="Nairobi plant", address="Enterprise Road")["id"]
        x.pr = org.create_department(db, st.principal, code="PR", name="Production", site_id=x.site)["id"]
        x.qad = org.create_department(db, st.principal, code="QA", name="Quality assurance", site_id=x.site)["id"]
    return x


def run(w, token, service, method, *args, **kw):
    signed = method in ("transition", "decide", "end_decision", "close_impact", "adopt")
    pending = Pending()
    with w.auth.request(token) as (db, st):
        out = getattr(service, method)(db, st if signed else st.principal, *args, **kw, **({"pending": pending} if signed else {}))
    pending.raise_if_any()
    return out


def reg(w, token, method, *args, **kw):
    return run(w, token, w.reg, method, *args, **kw)


def row(w, code, token=None):
    ids = w.__dict__.setdefault("line_ids", {})
    if code not in ids:
        ids.update({r["code"]: r["id"] for r in sql(w, "SELECT code, id FROM docs.sop_requirement")})
    return reg(w, token or w.qa1, "line", ids[code])["line"]


def draft(w, title, dept=None, **kw):
    return run(w, w.author, w.docs, "create", title=title, doc_type="sop", department_id=dept, review_period_months=24, body="# Objective\nWords", change_summary="First issue", file_id=None, **kw)


def step(w, token, version_id, action, **kw):
    v = run(w, token, w.docs, "version", version_id)
    return run(w, token, w.docs, "transition", version_id, action, row_version=v["row_version"], comment=kw.get("comment"), password=PW, code=None, effective_from=kw.get("effective_from"))


def approve(w, d):
    step(w, w.author, d["version_id"], "submit")
    step(w, w.checker, d["version_id"], "review")
    step(w, w.approver, d["version_id"], "approve")


def issue(w, d, **kw):
    approve(w, d)
    return step(w, w.qa1, d["version_id"], "release", **kw)


def decide(w, line, kind="document", document=None, reason="It answers the whole procedure", token=None, signature=SIG):
    return reg(w, token or w.qa1, "decide", line["id"], kind=kind, document_id=document, reason=reason, signature=signature)


def sql(w, statement, *args):
    with WireTxFactory(DB, "postgres")(Context(tenant_id=w.tenant, actor="Test harness", reason="Test")) as db:
        return db.sql(statement, *args)


@requires_pg
def test_01_taking_the_library_needs_a_signature_for_what_does_not_apply(w):
    with pytest.raises(Forbidden):
        reg(w, w.reader, "adopt", codes=None, operations=[], site_id=None, signature=SIG)
    empty = reg(w, w.reader, "coverage")
    assert empty["rows"] == [] and len(empty["topics"]) == 163 and empty["topic_totals"]["none"] == 163 and empty["topic_totals"]["percent"] == 0
    assert len([d for d in empty["departments"] if d["code"]]) == 10
    with pytest.raises(Invalid) as e:
        reg(w, w.qa1, "adopt", codes=None, operations=["cs"], site_id=None, signature=None)
    assert e.value.code == "signature_required" and reg(w, w.qa1, "coverage")["rows"] == []
    with pytest.raises(SignatureFailed):
        reg(w, w.qa1, "adopt", codes=None, operations=["cs"], site_id=None, signature={"password": "wrong", "code": None})
    assert reg(w, w.qa1, "coverage")["rows"] == []
    out = reg(w, w.qa1, "adopt", codes=None, operations=["cs"], site_id=None, signature=SIG)
    assert out["added"] == 269 and out["not_applicable"] > 0
    assert reg(w, w.qa1, "adopt", codes=None, operations=["cs"], site_id=None, signature=SIG) == {"added": 0, "not_applicable": 0}
    c = reg(w, w.reader, "coverage")
    assert c["sop_totals"]["not_applicable"] == out["not_applicable"] and c["sop_totals"]["total"] == 269 and not c["can_manage"]
    signed = sql(w, "SELECT count(*) AS n FROM docs.sop_decision d JOIN core.e_signature s ON s.id = d.signature_id AND s.record_id = d.id::text WHERE d.status = 'open'")
    assert signed[0]["n"] == out["not_applicable"]


@requires_pg
def test_02_every_citation_of_the_library_has_a_reference(w):
    r = reg(w, w.reader, "regulations")
    assert r["citations"]["topics"] > 163 and r["citations"]["sops"] > 269
    assert {g["state"] for g in r["rows"]} == {"pending", "body_only", "company_document"}  # nobody has checked anything yet, and the screen says so
    assert all(x["references"] for x in reg(w, w.reader, "coverage")["rows"])


@requires_pg
def test_03_written_then_in_use_then_confirmed(w):
    line = row(w, "PR-001")
    assert (line["state"], line["stage"]) == ("none", "required")
    d = w.first = draft(w, line["title"], w.pr, requirement_id=line["id"])
    assert (row(w, "PR-001")["state"], row(w, "PR-001")["stage"]) == ("being_written", "draft")
    with pytest.raises(Conflict):
        draft(w, "Second document", requirement_id=line["id"])
    approve(w, d)
    assert row(w, "PR-001")["stage"] == "approved"
    step(w, w.qa1, d["version_id"], "release")
    now = row(w, "PR-001")
    assert (now["state"], now["stage"]) == ("being_written", "to_confirm")  # in use, but nobody has signed that it covers the SOP
    assert reg(w, w.qa1, "tasks")["coverage_to_confirm"][0]["code"] == "PR-001" and reg(w, w.reader, "tasks")["coverage_to_confirm"] == []
    assert decide(w, line, document=d["id"])["state"] == "covered"
    now = row(w, "PR-001")
    assert now["stage"] == "effective" and now["decided_by_name"] == "Reg Quality" and now["decision_basis"] == "signed"
    run(w, w.author, w.docs, "new_version", d["id"], change_summary="Second edition")
    assert (row(w, "PR-001")["state"], row(w, "PR-001")["stage"]) == ("covered", "under_revision")


@requires_pg
def test_04_released_for_later_does_not_count_as_covered(w):
    line = row(w, "PR-002")
    d = w.later = draft(w, "Cleaning of later", w.pr)
    decide(w, line, document=d["id"])
    assert row(w, "PR-002")["state"] == "being_written"
    issue(w, d, effective_from=dt.date.today() + dt.timedelta(days=5))
    now = row(w, "PR-002")
    assert (now["state"], now["stage"]) == ("being_written", "released") and now["planned_from"] is not None


@requires_pg
def test_05_who_may_decide_and_how(w):
    line = row(w, "PR-003")
    for token in (w.reader, w.author, w.checker):
        with pytest.raises(Forbidden):
            decide(w, line, document=w.first["id"], token=token)
    with pytest.raises(DomainError):
        decide(w, line, document=w.first["id"], reason="")
    with pytest.raises(Invalid):
        decide(w, line, document=None)
    with pytest.raises(SignatureFailed):
        decide(w, line, document=w.first["id"], signature={"password": "not it", "code": None})
    assert row(w, "PR-003")["state"] == "none"
    decide(w, line, document=w.first["id"])  # one document may cover several lines
    assert row(w, "PR-003")["state"] == "covered" and row(w, "PR-003")["document_number"] == row(w, "PR-001")["document_number"]
    with pytest.raises(Conflict) as e:
        decide(w, line, kind="not_applicable", reason="A second opinion")
    assert e.value.code == "decision_open"


@requires_pg
def test_06_a_decision_is_ended_never_edited_or_deleted(w):
    line = row(w, "PR-003")
    with pytest.raises(StaleVersion):
        reg(w, w.qa1, "end_decision", line["decision_id"], reason="Another SOP is better", row_version=99, signature=SIG)
    with pytest.raises(DomainError):
        reg(w, w.qa1, "end_decision", line["decision_id"], reason="", row_version=line["decision_row_version"], signature=SIG)
    with pytest.raises(Forbidden):
        reg(w, w.reader, "end_decision", line["decision_id"], reason="Another SOP is better", row_version=line["decision_row_version"], signature=SIG)
    reg(w, w.qa1, "end_decision", line["decision_id"], reason="Another SOP is better", row_version=line["decision_row_version"], signature=SIG)
    decide(w, line, kind="not_applicable", reason="This work is contracted out")
    d = reg(w, w.reader, "line", line["id"])
    assert d["line"]["state"] == "not_applicable" and [x["status"] for x in d["decisions"]] == ["open", "ended"]
    old = d["decisions"][1]
    assert old["end_reason"] == "Another SOP is better" and old["ended_by_name"] == "Reg Quality"
    for statement in ("UPDATE docs.sop_decision SET reason = 'Something else' WHERE id = $1", "UPDATE docs.sop_decision SET status = 'open' WHERE id = $1", "DELETE FROM docs.sop_decision WHERE id = $1"):
        with pytest.raises((DbError, DomainError)):
            sql(w, statement, old["id"])
    events = sql(w, "SELECT action, reason FROM audit.audit_event WHERE table_name = 'docs.sop_decision' AND record_id = $1 ORDER BY id", str(old["id"]))
    assert [e["action"] for e in events] == ["SIGN", "INSERT", "SIGN", "UPDATE"] and events[3]["reason"] == "Another SOP is better"
    assert sql(w, "SELECT ok FROM audit.verify_chain($1::uuid)", str(w.tenant))[0]["ok"]


@requires_pg
def test_07_a_retired_document_covers_nothing(w):
    line = row(w, "PR-004")
    d = draft(w, "Short-lived SOP", w.pr)
    issue(w, d)
    decide(w, line, document=d["id"])
    assert row(w, "PR-004")["state"] == "covered"
    step(w, w.approver, d["version_id"], "retire", comment="No longer done")
    now = row(w, "PR-004")
    assert (now["state"], now["stage"]) == ("none", "obsolete") and reg(w, w.qa1, "coverage")["attention"]["retired"] == 1
    with pytest.raises(Conflict) as e:
        decide(w, row(w, "PR-005"), document=d["id"])
    assert e.value.code == "document_retired"


@requires_pg
def test_08_a_document_stays_closed_to_those_who_may_not_read_it(w):
    d = draft(w, "Secret recipe", w.qad, restricted=True)
    issue(w, d)
    decide(w, row(w, "QA-005"), document=d["id"], reason="The secret recipe answers it")
    token, _ = person(w, "pr.reader", "Pr Reader", [])
    sql(w, "INSERT INTO core.role_assignment (user_id, role_id, department_id) SELECT u.id, r.id, $1::uuid FROM core.app_user u, core.role r WHERE u.username = 'pr.reader' AND r.code = 'doc_reader'", str(w.pr))
    seen = row(w, "QA-005", token)
    assert seen["state"] == "covered" and seen["document_hidden"] and seen["document_number"] is None and seen["document_id"] is None and seen["decision_reason"] is None
    assert reg(w, token, "line", seen["id"])["decisions"][0]["document_number"] is None and reg(w, token, "line", seen["id"])["decisions"][0]["reason"] is None
    assert "Secret recipe" not in json.dumps([reg(w, token, m) for m in ("coverage", "department_sops")], default=str)
    with pytest.raises(Forbidden):
        reg(w, token, "context", d["id"])


@requires_pg
def test_09_a_line_of_the_company_and_the_export(w):
    data = {"code": "CO-01", "title": "Visitors on the roof", "area": "Company additions", "basis": "", "site_id": None, "department_id": w.pr, "site_wide": False, "owner_id": None,
            "target_date": dt.date.today() - dt.timedelta(days=1), "reference_codes": ["EU-GMP-3"]}
    with pytest.raises(Invalid):
        reg(w, w.qa1, "add_line", {**data, "reference_codes": ["NO-SUCH"]})
    with pytest.raises(Forbidden):
        reg(w, w.author, "add_line", dict(data))
    reg(w, w.qa1, "add_line", dict(data))
    with pytest.raises(Conflict):
        reg(w, w.qa1, "add_line", dict(data))
    r = row(w, "CO-01")
    assert r["late"] and r["references"] == [{"code": "EU-GMP-3", "clause": None}] and r["topic_code"] is None
    edit = {"title": "=Visitors on the roof", "department_id": w.pr, "site_wide": False, "owner_id": None, "target_date": None, "reference_codes": [], "row_version": r["row_version"], "reason": "Better title"}
    reg(w, w.qa1, "update_line", r["id"], dict(edit))
    with pytest.raises(StaleVersion):
        reg(w, w.qa1, "update_line", r["id"], dict(edit))
    with pytest.raises(Forbidden):
        reg(w, w.reader, "export")
    out = list(csv.reader(io.StringIO(reg(w, w.qa1, "export"))))
    assert len(out) == 271 and next(x for x in out if x[1] == "CO-01")[2] == "'=Visitors on the roof"
    assert sql(w, "SELECT count(*) AS n FROM audit.audit_event WHERE action = 'EXPORT' AND table_name = 'docs.sop_requirement'")[0]["n"] == 1


@requires_pg
def test_10_a_new_version_of_a_regulation_opens_an_assessment_and_changes_no_sop(w):
    with pytest.raises(Forbidden):
        reg(w, w.reader, "check_regulation", "EU-GMP-5", status="in_force", version_label="2015", note="Read on the site", **SOURCE)
    with pytest.raises(Invalid):
        reg(w, w.qa1, "check_regulation", "PPB", status="in_force", version_label="2015", note="Read on the site", **SOURCE)
    with pytest.raises(Invalid):
        reg(w, w.qa1, "check_regulation", "EU-GMP-5", status="in_force", version_label=" ", note="Read on the site", **SOURCE)
    assert reg(w, w.qa1, "check_regulation", "EU-GMP-5", status="in_force", version_label="2015", note="Read on the site", **SOURCE)["impact_id"] is None
    assert reg(w, w.qa1, "check_regulation", "EU-GMP-5", status="in_force", version_label="2015", note="Read again on the site", **SOURCE)["impact_id"] is None
    before = {r["code"]: (r["state"], r["document_number"]) for r in reg(w, w.qa1, "coverage")["rows"]}
    out = reg(w, w.qa1, "check_regulation", "EU-GMP-5", status="newer_version", version_label="2027", note="Revised text published", **SOURCE)
    assert out["impact_number"].startswith("RIA-")
    w.impact = out["impact_id"]
    assert reg(w, w.qa1, "check_regulation", "EU-GMP-5", status="newer_version", version_label="2027", note="Seen once more", **SOURCE)["impact_id"] is None  # the same edition is assessed once
    assert {r["code"]: (r["state"], r["document_number"]) for r in reg(w, w.qa1, "coverage")["rows"]} == before
    d = reg(w, w.reader, "regulation", "EU-GMP-5")
    assert d["reference"]["state"] == "newer_version" and len(d["checks"]) == 4 and {c["version_label"] for c in d["checks"]} == {"2015", "2027"}
    m = reg(w, w.reader, "impact", w.impact)
    apply = [x for x in d["lines"] if x["state"] != "not_applicable"]
    assert m["impact"]["old_version"] == "2015" and len(m["items"]) == len(apply) > 20
    assert all(r["impacts_open"] == 1 for r in reg(w, w.qa1, "coverage")["rows"] if r["id"] in {i["requirement_id"] for i in m["items"]})


@requires_pg
def test_11_the_assessment_is_decided_line_by_line_raises_a_change_and_is_signed(w):
    def now():
        return reg(w, w.qa1, "impact", w.impact)
    items = now()["items"]
    first, rest = items[:2], items[2:]
    close = {"conclusion": "Two SOPs are revised under change control", "signature": SIG}
    with pytest.raises(Conflict):
        reg(w, w.qa1, "close_impact", w.impact, row_version=now()["impact"]["row_version"], **close)
    with pytest.raises(Forbidden):
        reg(w, w.reader, "decide_impact", w.impact, items=first, decision="revise", rationale="New clause on cross-contamination")
    reg(w, w.qa1, "decide_impact", w.impact, items=rest, decision="no_change", rationale="The new text changes nothing here")
    proposal = {"title": "Revise SOPs for Chapter 5", "description": "The 2027 edition adds a clause", "justification": "The regulation has changed", "department_id": None}
    with pytest.raises(Conflict):
        reg(w, w.qa1, "change_for_impact", w.impact, item_ids=[rest[0]["id"]], number=None, proposal=proposal)  # not marked for revision
    reg(w, w.qa1, "decide_impact", w.impact, items=first, decision="revise", rationale="New clause on cross-contamination")
    with pytest.raises(StaleVersion):
        reg(w, w.qa1, "decide_impact", w.impact, items=first, decision="no_change", rationale="On second thoughts no")
    change = reg(w, w.qa1, "change_for_impact", w.impact, item_ids=[first[0]["id"]], number=None, proposal=proposal)
    assert reg(w, w.qa1, "change_for_impact", w.impact, item_ids=[first[1]["id"]], number=change["number"], proposal=None)["id"] == change["id"]
    got = {i["id"]: i for i in now()["items"]}
    assert {got[i["id"]]["change_number"] for i in first} == {change["number"]} and got[first[0]["id"]]["change_status"] == "proposed"
    with pytest.raises(SignatureFailed):
        reg(w, w.qa1, "close_impact", w.impact, row_version=now()["impact"]["row_version"], **{**close, "signature": {"password": "no", "code": None}})
    reg(w, w.qa1, "close_impact", w.impact, row_version=now()["impact"]["row_version"], **close)
    m = now()
    assert m["impact"]["status"] == "closed" and m["impact"]["closed_by_name"] == "Reg Quality" and len(m["signatures"]) == 1
    with pytest.raises(Conflict):
        reg(w, w.qa1, "decide_impact", w.impact, items=[{"id": first[0]["id"], "row_version": got[first[0]["id"]]["row_version"]}], decision="revise", rationale="One more thing")
    assert all(r["impacts_open"] == 0 for r in reg(w, w.qa1, "coverage")["rows"])


@requires_pg
def test_12_the_page_of_a_document_and_its_quality_events(w):
    c = reg(w, w.qa1, "context", w.first["id"])
    assert [x["code"] for x in c["lines"]] == ["PR-001"] and c["references"]
    change = sql(w, "SELECT number FROM quality.change_request LIMIT 1")[0]["number"]
    with pytest.raises(Forbidden):
        reg(w, w.reader, "link_event", w.first["id"], number=change, note="This SOP is concerned")
    with pytest.raises(Invalid):
        reg(w, w.qa1, "link_event", w.first["id"], number="DEV-0000-0000", note="This SOP is concerned")
    link = reg(w, w.qa1, "link_event", w.first["id"], number=change.lower(), note="This SOP is concerned")["id"]
    e = next(x for x in reg(w, w.qa1, "context", w.first["id"])["events"] if x["link_id"] == link)
    assert e["number"] == change and e["kind"] == "changes" and e["status"] == "proposed"
    assert reg(w, w.reader, "context", w.first["id"])["events"] is None  # quality records are not for every reader
    reg(w, w.qa1, "unlink_event", w.first["id"], link, "The wrong number")
    assert all(x["link_id"] != link for x in reg(w, w.qa1, "context", w.first["id"])["events"])


@requires_pg
def test_13_training_numbers_keep_reading_competence_and_authorisation_apart(w):
    version = sql(w, "SELECT id FROM docs.document_version WHERE document_id = $1::uuid AND status = 'effective'", str(w.first["id"]))[0]["id"]
    sql(w, "INSERT INTO training.assignment (user_id, document_id, version_id, source, due_date) VALUES ($1::uuid, $2::uuid, $3::uuid, 'manual', current_date - 1)", str(w.reader_id), str(w.first["id"]), str(version))
    boss, _ = person(w, "reg.trainer", "Reg Trainer", ["training_coordinator", "doc_reader"])
    t = reg(w, boss, "context", w.first["id"])["training"]
    assert (t["numbers"]["assigned"], t["numbers"]["completed"], t["numbers"]["overdue"]) == (1, 0, 1) and t["waiting"][0]["full_name"] == "Reg Reader" and t["activities"] == []
    mine = reg(w, w.reader, "context", w.first["id"])["training"]
    assert mine["mine"]["status"] == "assigned" and mine["numbers"] is None and mine["waiting"] == []  # names and numbers only for those who may see training


@requires_pg
def test_14_department_sops(w):
    rows = {r["title"]: r for r in reg(w, w.qa1, "department_sops")["rows"]}
    assert rows["Cleaning of later"]["open_status"] == "released" and rows["Cleaning of later"]["in_library"] and rows["Cleaning of later"]["author_name"] == "Reg Author"
    assert rows["Short-lived SOP"]["status"] == "retired"
    extra = draft(w, "Our own way", w.pr)
    step(w, w.author, extra["version_id"], "submit")
    own = next(r for r in reg(w, w.qa1, "department_sops")["rows"] if r["id"] == extra["id"])
    assert not own["in_library"] and own["open_status"] == "in_review" and own["lines"] == []
