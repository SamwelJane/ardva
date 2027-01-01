"""SOP management through the services against a real PostgreSQL: templates and editions, approval chains, who may
read, annexures, copies, reviews, coverage, standard forms and risk assessments."""

from __future__ import annotations

import datetime as dt
import io
import json
import zipfile

import pytest

from app.domain import company_config as cfg
from app.domain import document_content as text
from app.domain.errors import Conflict, DomainError, Forbidden, Invalid, SegregationOfDuties
from app.services.admin import OrgService
from app.services.audit_files import FileService, LocalStorage
from app.services.common import Pending
from app.services.configuration import OrganisationService
from app.services.documents import DocumentService
from app.services.output import OutputService
from app.services.risk import RiskService
from app.services.sop import SopService, add_months
from app.services.standard_forms import StandardFormService
from tests.pgutil import requires_pg
from tests.pgwire import WireTxFactory
from tests.test_stream_c import world
from tests.test_training_library import PW, person, switch_on

SIG = {"password": PW, "code": None}
DB = "ardva_soptest"


# ---- rules without a database -----------------------------------------------------------------------------------
def test_clause_numbers_and_content_rules():
    t = cfg.Template.model_validate(cfg.ready_made()["standard_sop"])
    c = text.blank(t)
    assert text.missing(t, c) == ["Objective", "Scope", "Responsibility", "Procedure", "References"]
    c["sections"][3]["text"] = "First words.\n+ Switch off\n++ Hang the tag\n++ Lock it\n+ Clean\n- with water"
    p = text.parts(t, text.clean(t, c))[3]
    assert [(x.kind, x.number) for x in p.lines] == [("para", ""), ("clause", "4.1"), ("sub", "4.1.1"), ("sub", "4.1.2"), ("clause", "4.2"), ("bullet", "")]
    assert "# 4 Procedure" in text.flatten(t, c) and "4.1.2 Lock it" in text.flatten(t, c)
    with pytest.raises(Invalid):  # a required section taken out
        text.clean(t, {"sections": c["sections"][1:]})
    with pytest.raises(Invalid):  # out of order
        text.clean(t, {"sections": [c["sections"][1], c["sections"][0], *c["sections"][2:]]})
    strict = t.model_copy(update={"extra_sections": False})
    with pytest.raises(Invalid):
        text.clean(strict, {"sections": [*c["sections"], {"title": "My own", "text": "x"}]})
    changed = json.loads(json.dumps(c))
    changed["sections"][0]["text"] = "New"
    assert [s["state"] for s in text.compare(c, changed)].count("changed") == 1
    assert [text.annexure_label(s, 4) for s in ("roman", "number", "letter")] == ["Annexure IV", "Annexure 4", "Annexure D"]
    assert add_months(dt.date(2027, 1, 31), 1) == dt.date(2027, 2, 28) and add_months(dt.date(2027, 12, 1), 1) == dt.date(2028, 1, 1)


# ---- with one -----------------------------------------------------------------------------------------------------
@pytest.fixture(scope="module")
def w(tmp_path_factory):
    x = world(DB)
    switch_on(x, "documents")
    switch_on(x, "quality")
    x.docs = DocumentService(x.auth, x.sig)
    x.files = FileService(LocalStorage(str(tmp_path_factory.mktemp("files"))), 20_000_000)
    x.sop = SopService(x.auth, x.sig, x.docs)
    x.out = OutputService(x.files)
    x.forms = StandardFormService(x.files)
    x.risk = RiskService(x.auth, x.sig)
    x.author, x.author_id = person(x, "sop.author", "Sop Author", ["doc_author", "qa_specialist", "deviation_reporter"])
    x.checker, x.checker_id = person(x, "sop.checker", "Sop Checker", ["doc_reviewer", "doc_approver"])
    x.head, x.head_id = person(x, "qa.head", "Quality Head", ["doc_reviewer", "doc_approver", "qa_decision_maker"])
    x.control, x.control_id = person(x, "doc.control", "Document Control", ["doc_qa_release", "doc_controller"])
    x.reader, x.reader_id = person(x, "plain.reader", "Plain Reader", ["doc_reader"])
    org, places = OrgService(), OrganisationService()
    with x.auth.request(x.admin) as (db, st):
        x.site = org.create_site(db, st.principal, code="NBO", name="Nairobi plant", address="Enterprise Road")["id"]
        x.pr = org.create_department(db, st.principal, code="PR", name="Production", site_id=x.site)["id"]
        x.qad = org.create_department(db, st.principal, code="QA", name="Quality assurance", site_id=x.site)["id"]
        places.place_department(db, st.principal, x.pr, {"parent_id": None, "head_id": x.checker_id, "site_id": x.site, "active": True, "row_version": 1, "reason": "Head named"})
    settings = cfg.starting_settings({"documents.sop": {"label": "SOP", "pattern": "SOP/{DEPT}/{NNN}", "scope": "department"}})
    settings["document_chains"] = [{"name": "Production SOPs", "doc_types": ["sop"], "department_ids": [str(x.pr)], "steps": [
        {"label": "Checked by the department head", "department_head": True, "due_days": 3}, {"label": "Reviewed by QA"}, {"label": "Authorised by", "meaning": "approved", "user_id": str(x.head_id)}]}]
    with WireTxFactory(DB, "postgres")(_ctx(x)) as db:  # approved configuration, as test_configuration.py makes it through the steps
        for kind, subject, content in (("qms_settings", "qms", cfg.check("qms_settings", settings)), ("document_template", "SOP-STD", cfg.check("document_template", cfg.ready_made()["standard_sop"])),
                                       ("form", "dev-1", cfg.check("form", {"title": "Deviation report", "form_no": "1", "format_no": "SOP/QA/015/F-1.1"}))):
            db.sql("INSERT INTO core.config_version (kind, subject, version_no, content, status, basis) VALUES ($1, $2, 1, $3::jsonb, 'effective', 'provisioned')", kind, subject, json.dumps(content))
        db.sql("INSERT INTO core.number_sequence (key, pattern, counter_scope, reset_yearly) VALUES ('documents.sop', 'SOP/{DEPT}/{NNN}', 'department', false) ON CONFLICT (tenant_id, key) DO UPDATE SET pattern = excluded.pattern, counter_scope = excluded.counter_scope, reset_yearly = false")
    return x


def _ctx(x):
    from app.db.base import Context
    return Context(tenant_id=x.tenant, actor="Test harness", reason="Set-up")


def run(w, token, service, method, *args, **kw):
    """One request; the signed steps take the whole state, the others the person."""
    signed = method in ("transition", "review", "decide_extension", "complete_index_review", "act")
    pending = Pending()
    with w.auth.request(token) as (db, st):
        out = getattr(service, method)(db, st if signed else st.principal, *args, **kw, **({"pending": pending} if signed else {}))
    pending.raise_if_any()
    return out


def written(t_sections: list[dict]) -> dict:
    return {"sections": [{**s, **({"text": f"What to do about {s['title'].lower()}.\n+ Do it"} if "text" in s else {})} for s in t_sections]}


def new_sop(w, title="Cleaning of the granulator", dept=None, **kw):
    t = cfg.Template.model_validate(cfg.ready_made()["standard_sop"])
    return run(w, w.author, w.docs, "create", title=title, doc_type="sop", department_id=dept or w.pr, review_period_months=24, body="", change_summary="First issue", file_id=None,
               template_code="SOP-STD", content=written(text.blank(t)["sections"]), **kw)


def step(w, token, version_id, action, **kw):
    v = run(w, token, w.docs, "version", version_id)
    return run(w, token, w.docs, "transition", version_id, action, row_version=v["row_version"], comment=kw.pop("comment", None), password=PW, code=None, effective_from=kw.pop("effective_from", None))


def issue(w, doc):
    """A production SOP through its own chain and into use."""
    step(w, w.author, doc["version_id"], "submit")
    step(w, w.checker, doc["version_id"], "review")
    step(w, w.control_as_reviewer, doc["version_id"], "review")
    step(w, w.head, doc["version_id"], "approve")
    return step(w, w.control, doc["version_id"], "release")


@requires_pg
def test_numbers_editions_and_the_chain_of_the_department(w):
    w.control_as_reviewer, _ = person(w, "qa.reviewer", "Qa Reviewer", ["doc_reviewer", "doc_approver"])
    d = new_sop(w)
    assert d["number"] == "SOP/PR/001"
    w.first = d
    v = run(w, w.author, w.docs, "version", d["version_id"])
    assert v["edition"] == "000" and v["template_code"] == "SOP-STD" and v["missing"] == [] and "# 4 Procedure" in v["body"]
    assert step(w, w.author, d["version_id"], "submit")["status"] == "in_review"
    got = run(w, w.head, w.docs, "get", d["id"])["versions"][0]
    assert [s["label"] for s in got["steps"]] == ["Checked by the department head", "Reviewed by QA", "Authorised by"] and got["steps"][0]["person_name"] == "Sop Checker"
    assert got["steps"][0]["due_date"] == dt.date.today() + dt.timedelta(days=3)
    assert "review" not in [a["name"] for a in got["actions"]]  # not their step
    with pytest.raises(Forbidden):
        step(w, w.head, d["version_id"], "review")
    assert step(w, w.checker, d["version_id"], "review")["status"] == "in_review"  # one more review step is open
    with pytest.raises(SegregationOfDuties):  # one person, one step
        step(w, w.checker, d["version_id"], "review")
    with pytest.raises(DomainError):  # the database refuses to skip the open steps
        with w.auth.request(w.head) as (db, _):
            db.set_reason("Trying to skip")
            db.sql("UPDATE docs.document_version SET status = 'approved' WHERE id = $1", d["version_id"])
    # Sent back: the steps of this round end, and the next submission starts a new round.
    step(w, w.control_as_reviewer, d["version_id"], "return_review", comment="Name the detergent")
    step(w, w.author, d["version_id"], "submit")
    step(w, w.checker, d["version_id"], "review")
    assert step(w, w.control_as_reviewer, d["version_id"], "review")["status"] == "in_approval"
    with pytest.raises(Forbidden):  # named person only
        step(w, w.control_as_reviewer, d["version_id"], "approve")
    assert step(w, w.head, d["version_id"], "approve")["status"] == "approved"
    assert step(w, w.control, d["version_id"], "release")["status"] == "effective"
    got = run(w, w.author, w.docs, "get", d["id"])
    assert {s["round"] for s in got["versions"][0]["steps"]} == {1, 2}
    # The issued version keeps the company details of that day.
    assert run(w, w.author, w.docs, "version", d["version_id"])["identity"]["department"]["code"] == "PR"


@requires_pg
def test_prints_carry_the_template_marks_and_signatures(w):
    import subprocess
    d = w.first
    run(w, w.control, w.docs, "issue_copy", d["version_id"], holder="Granulation", location="Room 4")
    copy = run(w, w.control, w.docs, "get", d["id"])["copies"][0]

    def words(pdf: bytes) -> str:
        return subprocess.run(["pdftotext", "-layout", "-", "-"], input=pdf, capture_output=True, check=True).stdout.decode()

    name, pdf = run(w, w.control, w.out, "version_pdf", d["version_id"], copy_id=copy["id"])
    page = words(pdf)
    for x in ("CONTROLLED COPY", "No. 1", "SOP/PR/001", "Sop Author", "Quality Head", "Revision history", "1 of", "End of document"):
        assert x in page, x
    assert "UNCONTROLLED COPY" in words(run(w, w.reader, w.out, "version_pdf", d["version_id"])[1])
    assert "MASTER COPY" in words(run(w, w.control, w.out, "version_pdf", d["version_id"], master=True)[1])
    with pytest.raises(Forbidden):
        run(w, w.reader, w.out, "version_pdf", d["version_id"], master=True)
    with pytest.raises(Invalid):
        run(w, w.author, w.out, "template_preview", {"name": "x"})
    sample = run(w, w.author, w.out, "template_preview", cfg.ready_made()["compact_landscape"])
    # The watermark runs across the page, so a laid-out reading scatters its letters.
    assert "PREVIEW" in subprocess.run(["pdftotext", "-raw", "-", "-"], input=sample, capture_output=True, check=True).stdout.decode().replace(" ", "").replace("\n", "")
    docx = run(w, w.author, w.out, "template_preview", cfg.ready_made()["reviewed_sop_set"], word=True)
    header = "".join(zipfile.ZipFile(io.BytesIO(docx)).read(n).decode() for n in zipfile.ZipFile(io.BytesIO(docx)).namelist() if "header" in n)
    assert "SOP No." in header and "NUMPAGES" in header


@requires_pg
def test_new_edition_keeps_content_and_annexures(w):
    d = w.first
    nv = run(w, w.author, w.docs, "new_version", d["id"], change_summary="Detergent changed")
    a = run(w, w.author, w.sop, "add_annexure", nv["id"], {"title": "Cleaning checklist", "kind": "text", "body": "+ Walls\n+ Floor"})
    b = run(w, w.author, w.sop, "add_annexure", nv["id"], {"title": "Detergent table", "kind": "text", "body": "Table"})
    assert (a["label"], b["label"]) == ("Annexure I", "Annexure II")
    rows = run(w, w.author, w.sop, "order_annexures", nv["id"], [b["id"], a["id"]])
    assert [(r["label"], r["title"]) for r in rows] == [("Annexure I", "Detergent table"), ("Annexure II", "Cleaning checklist")]
    with pytest.raises(Invalid):
        run(w, w.author, w.sop, "add_annexure", nv["id"], {"title": "Form", "kind": "form", "form_code": "nothing"})
    v = run(w, w.author, w.docs, "version", nv["id"])
    assert v["edition"] == "001"
    content = v["content"]
    content["sections"][0]["text"] = "The new objective."
    run(w, w.author, w.docs, "update_draft", nv["id"], title=v["title"], body="ignored", file_id=None, change_summary=v["change_summary"], row_version=v["row_version"], reason="Objective rewritten", content=content)
    c = run(w, w.author, w.sop, "compare", d["id"], 1, 2)
    assert [s["title"] for s in c["sections"] if s["state"] == "changed"] == ["Objective"] and len(c["annexures"]["after"]) == 2
    assert run(w, w.author, w.out, "draft_preview", nv["id"], title="", content=content)[:4] == b"%PDF"
    issue(w, {"version_id": nv["id"]})
    with pytest.raises(Conflict):  # locked once issued
        run(w, w.author, w.sop, "add_annexure", nv["id"], {"title": "Late one", "kind": "text", "body": "x"})
    third = run(w, w.author, w.docs, "new_version", d["id"], change_summary="Third")
    assert [x["title"] for x in run(w, w.author, w.docs, "version", third["id"])["annexures"]] == ["Detergent table", "Cleaning checklist"]


@requires_pg
def test_who_may_read_a_restricted_document(w):
    d = new_sop(w, "Recipe of the coating solution", restricted=True)
    with pytest.raises(Forbidden) as e:
        run(w, w.reader, w.docs, "get", d["id"])
    assert "access" in e.value.message and "Recipe" not in e.value.message
    with pytest.raises(Forbidden):
        run(w, w.reader, w.docs, "version", d["version_id"])
    with pytest.raises(Forbidden):
        run(w, w.reader, w.out, "version_pdf", d["version_id"])
    assert d["id"] not in [x["id"] for x in run(w, w.reader, w.docs, "list")]
    assert d["id"] in [x["id"] for x in run(w, w.checker, w.docs, "list")]  # heads the department
    with w.auth.request(w.admin) as (db, _):  # the refusals are on record
        assert db.sql("SELECT count(*) AS n FROM audit.audit_event WHERE action = 'ACCESS_DENIED' AND actor LIKE 'plain.reader%'")[0]["n"] >= 3
    with pytest.raises(Forbidden):
        run(w, w.author, w.sop, "share", d["id"], kind="user", target=str(w.reader_id), reason="Needs it")
    grant = run(w, w.control, w.sop, "share", d["id"], kind="user", target=str(w.reader_id), reason="Works on the coating line")
    assert run(w, w.reader, w.docs, "get", d["id"])["document"]["title"].startswith("Recipe")
    with pytest.raises(Conflict):
        run(w, w.control, w.sop, "share", d["id"], kind="user", target=str(w.reader_id), reason="Twice")
    run(w, w.control, w.sop, "unshare", d["id"], grant["id"], "Moved to another line")
    with pytest.raises(Forbidden):
        run(w, w.reader, w.docs, "get", d["id"])


@requires_pg
def test_copy_requests_receipt_and_lost_copies(w):
    d = w.first
    ask = {"copies": 2, "location": "Coating room", "reason": "New line opened", "department_id": w.pr, "lost_copy_id": None, "deviation_number": None}
    r = run(w, w.reader, w.sop, "request_copies", d["id"], **ask)
    with pytest.raises(Forbidden):
        run(w, w.reader, w.sop, "decide_copies", r["id"], decision="issue", note=None, holder=None, row_version=1)
    made = run(w, w.control, w.sop, "decide_copies", r["id"], decision="issue", note=None, holder="Coating supervisor", row_version=1)
    assert [c["copy_no"] for c in made["copies"]] == [1, 2]  # edition 001 has its own copies
    rows = run(w, w.control, w.sop, "copies", document_id=d["id"], open_only=True)
    mine = next(c for c in rows if c["version_no"] == 2 and c["copy_no"] == 1)
    assert any(c["must_retrieve"] for c in rows)  # the copy of the edition that was replaced
    with pytest.raises(Forbidden):
        run(w, w.control, w.sop, "copy_step", mine["id"], "receive", row_version=mine["row_version"], reason=None)
    run(w, w.reader, w.sop, "copy_step", mine["id"], "receive", row_version=mine["row_version"], reason=None)
    with pytest.raises(Invalid):  # a lost copy is a deviation
        run(w, w.reader, w.sop, "request_copies", d["id"], **{**ask, "lost_copy_id": mine["id"]})
    r2 = run(w, w.reader, w.sop, "request_copies", d["id"], **ask)
    with pytest.raises(DomainError):
        run(w, w.control, w.sop, "decide_copies", r2["id"], decision="refuse", note="", holder=None, row_version=1)
    assert run(w, w.control, w.sop, "decide_copies", r2["id"], decision="refuse", note="One copy is enough", holder=None, row_version=1)["status"] == "refused"


@requires_pg
def test_periodic_review_and_its_one_extension(w):
    d = w.first
    doc = run(w, w.checker, w.docs, "get", d["id"])["document"]
    with pytest.raises(Conflict):  # two years early
        run(w, w.checker, w.sop, "review", d["id"], outcome="no_change", findings="Read it, still right.", row_version=doc["row_version"], signature=SIG)
    soon = dt.date.today() + dt.timedelta(days=10)
    with WireTxFactory(DB, "postgres")(_ctx(w)) as db:
        db.sql("UPDATE docs.document SET review_due = $1 WHERE id = $2", soon, d["id"])
    assert [x["number"] for x in run(w, w.checker, w.sop, "reviews")["due"]] == ["SOP/PR/001"]
    with pytest.raises(DomainError):  # longer than the settings allow
        run(w, w.author, w.sop, "ask_extension", d["id"], new_due=add_months(soon, 13), reason="Line is being moved")
    e = run(w, w.author, w.sop, "ask_extension", d["id"], new_due=add_months(soon, 3), reason="Line is being moved")
    with pytest.raises(Forbidden):
        run(w, w.author, w.sop, "decide_extension", e["id"], accept=True, note=None, row_version=1, signature=SIG)
    run(w, w.head, w.sop, "decide_extension", e["id"], accept=True, note=None, row_version=1, signature=SIG)
    doc = run(w, w.checker, w.docs, "get", d["id"])["document"]
    assert doc["review_due"] == add_months(soon, 3)
    with pytest.raises(DomainError) as x:  # one extension, no second
        run(w, w.author, w.sop, "ask_extension", d["id"], new_due=add_months(soon, 5), reason="Still being moved")
    assert "extended" in x.value.message
    with WireTxFactory(DB, "postgres")(_ctx(w)) as db:
        db.sql("UPDATE docs.document SET review_due = $1 WHERE id = $2", soon, d["id"])
    doc = run(w, w.checker, w.docs, "get", d["id"])["document"]
    done = run(w, w.checker, w.sop, "review", d["id"], outcome="no_change", findings="Read it, still right.", row_version=doc["row_version"], signature=SIG)
    assert done["next_due"] == add_months(dt.date.today(), 24)


@requires_pg
def test_review_of_the_index(w):
    r = run(w, w.control, w.sop, "open_index_review")
    items = run(w, w.control, w.sop, "index_review", r["id"])["items"]
    assert [i["number"] for i in items] == ["SOP/PR/001"] and items[0]["edition"] == "001"
    with pytest.raises(Conflict):
        run(w, w.control, w.sop, "complete_index_review", r["id"], conclusion="All in order", row_version=1, signature=SIG)
    with pytest.raises(DomainError):  # a finding needs words
        run(w, w.control, w.sop, "check_index", r["id"], item_id=items[0]["id"], finding="wrong_entry", note="", row_version=1, rest=None)
    run(w, w.control, w.sop, "check_index", r["id"], item_id=None, finding="correct", note=None, row_version=None, rest=[items[0]["id"]])
    run(w, w.control, w.sop, "complete_index_review", r["id"], conclusion="All in order", row_version=1, signature=SIG)
    with pytest.raises(Conflict):
        run(w, w.control, w.sop, "open_index_review")


@requires_pg
def test_specimen_signatures(w):
    s = run(w, w.author, w.sop, "give_specimen", initials="SA", file_id=None)
    with pytest.raises(Conflict):
        run(w, w.checker, w.sop, "give_specimen", initials="sa", file_id=None)
    with pytest.raises(Forbidden):
        run(w, w.author, w.sop, "verify_specimen", s["id"], 1)
    run(w, w.control, w.sop, "verify_specimen", s["id"], 1)
    run(w, w.author, w.sop, "give_specimen", initials="S.A.", file_id=None)
    assert [x["status"] for x in run(w, w.control, w.sop, "specimens", history=True)["specimens"]] == ["given", "replaced"]


@requires_pg
def test_coverage_follows_the_documents(w):
    with pytest.raises(Forbidden):
        run(w, w.reader, w.sop, "adopt", codes=None, operations=[], site_id=None)
    n = run(w, w.control, w.sop, "adopt", codes=None, operations=["cs"], site_id=None)["added"]
    assert n == 269 and run(w, w.control, w.sop, "adopt", codes=None, operations=["cs"], site_id=None)["added"] == 0
    c = run(w, w.reader, w.sop, "coverage")
    assert sum(c["counts"].values()) == 269 and c["counts"]["not_applicable"] > 0 and c["counts"]["effective"] == 0
    line = next(r for r in c["rows"] if r["department_code"] == "PR" and r["coverage"] == "required")
    d = new_sop(w, line["title"], requirement_id=line["id"])

    def now():
        return next(r for r in run(w, w.reader, w.sop, "coverage")["rows"] if r["id"] == line["id"])["coverage"]

    assert now() == "draft"
    with pytest.raises(Conflict):
        new_sop(w, "Second document", requirement_id=line["id"])
    step(w, w.author, d["version_id"], "submit")
    assert now() == "under_review"
    step(w, w.checker, d["version_id"], "review")
    step(w, w.control_as_reviewer, d["version_id"], "review")
    assert now() == "awaiting_approval"
    step(w, w.head, d["version_id"], "approve")
    assert now() == "approved"
    step(w, w.control, d["version_id"], "release")
    assert now() == "effective"
    run(w, w.author, w.docs, "new_version", d["id"], change_summary="Second edition")
    assert now() == "under_revision"
    other = next(r for r in c["rows"] if r["coverage"] == "required" and r["id"] != line["id"])
    with pytest.raises(Invalid):
        run(w, w.control, w.sop, "update_requirement", other["id"], {"title": other["title"], "department_id": None, "site_wide": False, "owner_id": None, "target_date": None, "applicable": False,
                                                                       "not_applicable_reason": "", "document_id": None, "row_version": 1, "reason": "No such line"})


@requires_pg
def test_every_standard_form_draws_blank_and_an_adopted_one_from_its_record(w):
    forms = run(w, w.author, w.forms, "register")["forms"]
    assert len(forms) == 23 and [f["code"] for f in forms if f["adopted"]] == ["dev-1"]
    for f in forms:
        for word in (False, True):
            name, data = run(w, w.author, w.forms, "print", f["code"], empty=True, word=word)
            assert data[:4] == (b"PK\x03\x04" if word else b"%PDF"), f["code"]
    with pytest.raises(Conflict):  # not adopted: no use print
        run(w, w.author, w.forms, "print", "capa-1", record_id=w.first["id"])
    from app.services.quality import QualityService
    q = QualityService(w.auth, w.sig)
    now = dt.datetime.now(dt.timezone.utc)
    with w.auth.request(w.author) as (db, st):
        try:
            dev = q.report(db, st.principal, title="Wrong sieve fitted", description="The 1 mm sieve was fitted in place of 2 mm.", category="process", department_id=w.pr, location="Granulation", batches=["B1001"],
                           occurred_at=now, discovered_at=now, immediate_action="Stopped the run")
        except TypeError as e:
            raise AssertionError(e) from e
    name, pdf = run(w, w.author, w.forms, "print", "dev-1", record_id=dev["id"])
    assert dev["number"] in name.replace("-", "-") and pdf[:4] == b"%PDF"
    assert any(c["id"] == dev["id"] for c in run(w, w.author, w.forms, "choices", "dev-1", "sieve"))


@requires_pg
def test_risk_assessment_from_draft_to_closure(w):
    K = "assessments"
    base = {"title": "Cross contamination at granulation", "source": "process", "source_ref": None, "purpose": "Find the steps that can mix products.", "scope": "Granulation room 4", "references_used": "ICH Q9",
            "department_id": w.pr, "team": [w.reader_id]}
    r = run(w, w.author, w.risk, "create", K, dict(base))
    assert r["number"].startswith("QRM-")
    line = {"step": "Charging", "failure_mode": "Residue of the last batch", "effect": "Mixed product", "cause": "Poor cleaning", "controls": "", "severity": 5, "occurrence": 4, "detectability": 4, "action": "", "capa_id": None}

    def act(token, action, /, **data):
        rec = run(w, token, w.risk, "get", K, r["id"])["record"]
        return run(w, token, w.risk, "act", K, r["id"], action, {"row_version": rec["row_version"], "signature": SIG, "comment": None, **data})

    one = act(w.author, "add_line", **line)
    with pytest.raises(DomainError):  # outside the five-point scale
        act(w.author, "add_line", **{**line, "severity": 6})
    got = run(w, w.author, w.risk, "get", K, r["id"])["children"]["lines"][0]
    assert got["score"] == 80 and got["band"]["tone"] == "bad"
    act(w.author, "save", **{**base, "conclusion": "Cleaning has to be proven.", "communication": "Told the shift leaders"})
    with pytest.raises(DomainError) as e:
        act(w.author, "submit")
    assert "needs an action" in e.value.message
    act(w.author, "save_line", **{**line, "action": "Swab test after cleaning", "child_id": one["id"], "row_version": got["row_version"]})
    act(w.author, "submit")
    act(w.head, "approve")
    with pytest.raises(DomainError):  # not scored again yet
        act(w.head, "close")
    got = run(w, w.author, w.risk, "get", K, r["id"])["children"]["lines"][0]
    act(w.author, "after", child_id=one["id"], row_version=got["row_version"], severity=5, occurrence=1, detectability=2, capa_id=None)
    act(w.head, "close")
    assert run(w, w.author, w.risk, "get", K, r["id"])["record"]["status"] == "closed"


@requires_pg
def test_a_late_step_is_escalated_once(w):
    d = new_sop(w, "Weighing of raw materials")
    step(w, w.author, d["version_id"], "submit")
    with WireTxFactory(DB, "postgres")(_ctx(w)) as db:
        db.sql("UPDATE docs.version_step SET due_date = current_date - 1 WHERE version_id = $1 AND seq = 1", d["version_id"])
    with w.tx(_ctx(w)) as db:
        assert w.docs.escalate_late_steps(db) == 1
        assert w.docs.escalate_late_steps(db) == 0
