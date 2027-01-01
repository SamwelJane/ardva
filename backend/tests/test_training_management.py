"""Training management against a real PostgreSQL, through the API's own request models: a course from draft to certificate,
marking, sessions, programmes for a department, practical training to authorisation, the check in another module, exceptions,
training needs, the training impact of a new document version, the worker's round, and who sees whom. The five states
(assigned, completed, knowledge passed, competent, authorised) are tried by the wrong person and out of turn."""

from __future__ import annotations

import datetime as dt
import uuid

import pytest

from app import worker
from app.api.v1 import engineering as eng_api
from app.api.v1 import training_records as api
from app.db.base import Context
from app.domain.errors import Conflict, DomainError, Forbidden, Invalid, NotFound, SegregationOfDuties
from app.services.admin import OrgService
from app.services.common import Pending
from app.services.documents import DocumentService
from app.services.engineering import EngineeringService
from app.services.output import OutputService
from app.services.overview import OverviewService
from app.services.personnel import PersonnelService
from app.services.tasks import TaskService
from app.services.training import TrainingService
from app.services.training_insight import REPORTS
from app.services.training_records import TrainingRecordsService
from tests.pgutil import requires_pg
from tests.pgwire import WireTxFactory
from tests.test_stream_c import PW, SIG, world
from tests.test_training_library import make_effective, person, switch_on

pytestmark = requires_pg
DB = "ardva_trainmgmttest"
TODAY = dt.date.today()
NOW = dt.datetime.now(dt.timezone.utc)
DAY = dt.timedelta(days=1)


@pytest.fixture(scope="module")
def w():
    x = world(DB)
    x.docs, x.training, x.people = DocumentService(x.auth, x.sig), TrainingService(x.auth, x.sig), PersonnelService(x.auth, x.sig)
    x.tr, x.eng = TrainingRecordsService(x.auth, x.sig), EngineeringService(x.auth, x.sig)
    x.tr.training, x.worker_tx = x.training, WireTxFactory(DB, "ardva_worker")
    x.docs.on_effective.append(x.training.on_version_effective)
    x.users.on_role_added.append(x.training.sync_user)
    x.training.on_completed.append(x.people.schedule_check)
    x.tr.on_completed.append(x.people.schedule_check)
    x.tasks = TaskService(None, None, [x.tr])
    switch_on(x, "documents")
    assert switch_on(x, "training")["roles_added"] == 8
    switch_on(x, "engineering")
    with x.auth.request(x.admin) as (db, st):
        x.dep = OrgService().create_department(db, st.principal, code="PRD", name="Production", site_id=None)["id"]
        x.dep2 = OrgService().create_department(db, st.principal, code="QC", name="Quality control", site_id=None)["id"]
    x.author, _ = person(x, "doc.author", "Document Author", ["doc_author", "assessment_author"])
    x.reviewer, _ = person(x, "doc.reviewer", "Document Reviewer", ["doc_reviewer"])
    x.approver, _ = person(x, "doc.approver", "Document Approver", ["doc_approver"])
    x.qa, _ = person(x, "doc.release", "Document Release", ["doc_qa_release"])
    x.coord, x.coord_id = person(x, "coord.one", "Coordinator One", ["training_coordinator", "doc_reader"])
    x.trainer, x.trainer_id = person(x, "trainer.one", "Trainer One", ["trainer", "maintenance_technician"])
    x.trainer2, x.trainer2_id = person(x, "trainer.two", "Trainer Two", ["trainer"])
    x.assessor, _ = person(x, "assessor.one", "Assessor One", ["qualification_assessor"])
    x.tqa, _ = person(x, "tqa.one", "Training QA One", ["training_approver"])
    x.tqa2, _ = person(x, "tqa.two", "Training QA Two", ["training_approver"])
    x.sup, x.sup_id = person(x, "sup.one", "Supervisor Of One", [])
    x.op1, x.op1_id = person(x, "op.one", "Operator A", ["maintenance_technician"])
    x.op2, x.op2_id = person(x, "op.two", "Operator B", [])
    x.lab, x.lab_id = person(x, "lab.one", "Lab Person", [])
    with WireTxFactory(DB, "postgres")(Context(tenant_id=x.tenant, actor="Test harness", reason="Set-up")) as db:
        for u, dep, job in ((x.op1_id, x.dep, "Machine operator"), (x.op2_id, x.dep, "machine operator "), (x.lab_id, x.dep2, "Analyst")):
            db.sql("UPDATE core.app_user SET department_id = $1, job_title = $2 WHERE id = $3", str(dep), job, str(u))
    return x


def new(w, token, kind, /, **data):
    with w.auth.request(token) as (db, st):
        return w.tr.create(db, st.principal, kind, api.CREATE[kind].model_validate(data).model_dump())


def get(w, kind, rid, token=None):
    with w.auth.request(token or w.coord) as (db, st):
        return w.tr.get(db, st.principal, kind, rid)


def step(w, token, kind, rid, name, /, **data):
    model = api.STEPS[(kind, name)]
    if "row_version" in model.model_fields and "row_version" not in data:
        data["row_version"] = get(w, kind, rid)["record"]["row_version"]
    pending = Pending()
    with w.auth.request(token) as (db, st):
        out = w.tr.act(db, st, kind, rid, name, model.model_validate(data).model_dump(), pending)
    pending.raise_if_any()
    return out


def ask(w, token, name, /, *args, **kw):
    with w.auth.request(token) as (db, st):
        return getattr(w.tr, name)(db, st.principal, *args, **kw)


def signed(w, token, name, rid, data):
    pending = Pending()
    with w.auth.request(token) as (db, st):
        out = getattr(w.tr, name)(db, st, rid, data, pending)
    pending.raise_if_any()
    return out


def tasks(w, token):
    with w.auth.request(token) as (db, st):
        return w.tasks.for_user(db, st.principal)


def approve(w, kind, rid):
    step(w, w.coord, kind, rid, "submit")
    return step(w, w.tqa, kind, rid, "approve", **SIG)


def my(w, token, code):
    return next(x for x in ask(w, token, "workspace")["open"] if x.get("code") == code)


def pass_course(w, token, code, right):
    """Starts the assessment, answers with right(question) and hands it in."""
    e = my(w, token, code)
    a = ask(w, token, "start_attempt", e["id"])["id"]
    qs = ask(w, token, "enrolment", e["id"])["running"]["questions"]
    return e["id"], a, ask(w, token, "submit_attempt", a, {str(q["id"]): right(q) for q in qs})


def finish(w, token, eid):
    rv = ask(w, token, "enrolment", eid)["enrolment"]["row_version"]
    return signed(w, token, "complete", eid, api.Signed.model_validate({"row_version": rv, **SIG}).model_dump())


GMP = {"title": "GMP basics", "category": "gmp", "format": "self_study", "objectives": "Know the ten basic rules of GMP."}


def test_01_a_course_from_draft_to_approved(w):
    with pytest.raises(Forbidden):
        new(w, w.trainer, "courses", code="gmp-1", **GMP)
    with pytest.raises(Invalid) as e:  # what shows success is written beforehand
        new(w, w.coord, "courses", code="gmp-1", **GMP, effectiveness_days=30)
    assert "effectiveness_criteria" in e.value.details["fields"]
    w.gmp = new(w, w.coord, "courses", code="gmp-1", **GMP, max_attempts=2, pass_mark=60, refresher_months=12, effectiveness_days=30, effectiveness_criteria="No hygiene observations")["id"]
    with pytest.raises(Conflict):
        step(w, w.coord, "courses", w.gmp, "submit")
    step(w, w.coord, "courses", w.gmp, "add_item", kind="text", title="The ten rules", body="Wash your hands before you enter the area.")
    with pytest.raises(Invalid):
        step(w, w.coord, "courses", w.gmp, "add_item", kind="link", title="A film")
    with pytest.raises(Invalid):
        step(w, w.coord, "courses", w.gmp, "add_question", kind="single", text="What comes first?", options=["Wash hands", "Wash hands"], correct=0)
    step(w, w.coord, "courses", w.gmp, "add_question", kind="single", text="What comes first?", options=["Wash hands", "Start work"], correct=0)
    step(w, w.coord, "courses", w.gmp, "add_question", kind="true_false", text="Records are written at once.", correct=0)
    step(w, w.coord, "courses", w.gmp, "submit")
    with pytest.raises(Forbidden):
        step(w, w.coord, "courses", w.gmp, "approve", **SIG)
    assert [x["number"] for x in tasks(w, w.tqa)["training_versions_to_approve"]] == ["GMP-1 v1"]
    with pytest.raises(DomainError):  # a wrong password signs nothing
        step(w, w.tqa, "courses", w.gmp, "approve", signature={"password": "wrong-password", "code": None})
    step(w, w.tqa, "courses", w.gmp, "approve", **SIG)
    rec = get(w, "courses", w.gmp)
    assert rec["record"]["status"] == "approved" and len(rec["signatures"]) == 1
    with pytest.raises(Conflict):
        step(w, w.coord, "courses", w.gmp, "add_item", kind="text", title="Later", body="Added after the approval")


def test_02_a_programme_for_a_department_enrols_its_people(w):
    with w.auth.request(w.coord) as (db, st):
        w.prog = w.training.create_curriculum(db, st.principal, code="PRD-GMP", name="Production GMP", description="", due_days=14)
    w.prog = w.prog["id"] if isinstance(w.prog, dict) else w.prog
    link = lambda **kw: ask(w, w.coord, "link_programme", w.prog, api.LinkIn.model_validate(kw).model_dump())  # noqa: E731
    assert link(department_id=w.dep)["assigned"] == 0
    assert link(course_code="gmp-1")["assigned"] == 2, "both people of the department"
    assert link(job_title="Machine Operator")["assigned"] == 0, "nobody gets it twice"
    with pytest.raises(Invalid):
        link()
    ws = ask(w, w.op1, "workspace")
    assert [(x["kind"], x["code"], x["programme"], x["questions"]) for x in ws["open"]] == [("course", "GMP-1", "Production GMP", 2)]
    assert ask(w, w.lab, "workspace")["open"] == []
    assert [x["code"] for x in tasks(w, w.op1)["training_courses"]] == ["GMP-1"]
    prog = ask(w, w.coord, "programme", w.prog)
    assert {(p["full_name"], p["required"], p["held"]) for p in prog["progress"]} == {("Operator A", 1, 0), ("Operator B", 1, 0)}
    out = ask(w, w.coord, "update_programme", w.prog, api.ProgrammeIn.model_validate({"name": "Production GMP", "kind": "department", "due_days": 14, "row_version": prog["row_version"], "reason": "Kind added"}).model_dump())
    assert out["row_version"] == prog["row_version"] + 1


def test_03_assessment_attempts_certificate_and_effectiveness(w):
    e1 = my(w, w.op1, "GMP-1")["id"]
    with pytest.raises(Conflict) as e:
        finish(w, w.op1, e1)
    assert e.value.code == "assessment_required"
    with pytest.raises(NotFound):  # nobody opens or takes the training of somebody else
        ask(w, w.op2, "enrolment", e1)
    _, a1, out = pass_course(w, w.op1, "GMP-1", lambda q: 1)
    assert out["passed"] is False
    seen = ask(w, w.op1, "enrolment", e1)
    assert seen["attempts_left"] == 1 and len(seen["attempts"][0]["wrong"]) == 2 and "correct" not in str(seen["running"])
    a2 = ask(w, w.op1, "start_attempt", e1)["id"]
    with pytest.raises(Invalid):
        ask(w, w.op1, "submit_attempt", a2, {})
    qs = ask(w, w.op1, "enrolment", e1)["running"]["questions"]
    assert ask(w, w.op1, "submit_attempt", a2, {str(q["id"]): 1 for q in qs})["passed"] is False
    with pytest.raises(DomainError):  # both attempts are used
        ask(w, w.op1, "start_attempt", e1)
    assert ask(w, w.coord, "requirements", user_id=w.op1_id)[0]["state"] == "failed"
    rv = seen["enrolment"]["row_version"]
    with pytest.raises(Forbidden):
        ask(w, w.op1, "extra_attempt", e1, {"row_version": rv, "reason": "One more please"})
    ask(w, w.trainer, "extra_attempt", e1, {"row_version": rv, "reason": "Went through both questions together"})
    _, _, out = pass_course(w, w.op1, "GMP-1", lambda q: 0)
    assert out["passed"] is True
    done = finish(w, w.op1, e1)
    assert done["certificate_no"].startswith("TC-")
    found = ask(w, w.lab, "certificate", done["certificate_no"].lower())["found"]
    assert (found["full_name"], found["code"], found["current"]) == ("Operator A", "GMP-1", True)
    assert ask(w, w.lab, "certificate", "TC-1999-1")["found"] is None
    with w.auth.request(w.op1) as (db, st):
        name, pdf = OutputService().course_certificate(db, st.principal, e1)
    assert name.startswith("certificate-TC-") and pdf[:4] == b"%PDF"
    with w.auth.request(w.op2) as (db, st), pytest.raises(NotFound):
        OutputService().course_certificate(db, st.principal, e1)
    state = ask(w, w.coord, "requirements", user_id=w.op1_id)[0]
    assert state["state"] == "done" and state["valid_until"] is not None
    with WireTxFactory(DB, "postgres")(Context(tenant_id=w.tenant, actor="Test harness", reason="Look")) as db:
        assert db.sql("SELECT criteria, due_date FROM training.effectiveness_check WHERE enrolment_id = $1", str(e1))[0]["criteria"] == "No hygiene observations"


def test_04_written_answers_are_marked_by_somebody_else(w):
    c = new(w, w.coord, "courses", code="dev-1", title="Reporting deviations", category="quality", format="self_study", objectives="Report a deviation the same day.")["id"]
    step(w, w.coord, "courses", c, "add_item", kind="link", title="Film", url="https://media.example/deviation")
    with pytest.raises(Invalid):
        step(w, w.coord, "courses", c, "add_question", kind="short", text="How do you report a deviation?")
    step(w, w.coord, "courses", c, "add_question", kind="short", text="How do you report a deviation?", guidance="At once, to the supervisor, in the system", points=4)
    approve(w, "courses", c)
    give = lambda token, **kw: ask(w, token, "assign", api.AssignIn.model_validate({"course_code": "DEV-1", "due_date": TODAY + 7 * DAY, **kw}).model_dump())  # noqa: E731
    with pytest.raises(Forbidden):
        give(w.op1, user_ids=[w.op2_id])
    assert give(w.coord, department_id=w.dep) == {"assigned": 2, "already": 0, "not_yours": 0}
    assert give(w.coord, user_ids=[w.op1_id, w.trainer_id])["already"] == 1
    eid, aid, out = pass_course(w, w.op1, "DEV-1", lambda q: "I tell my supervisor at once.")
    assert out["status"] == "to_mark"
    assert [x["id"] for x in tasks(w, w.trainer)["training_to_mark"]] == [aid]
    with pytest.raises(NotFound):
        ask(w, w.op1, "attempt", aid)
    a = ask(w, w.trainer, "attempt", aid)
    assert a["answers"][0]["answer"] == "I tell my supervisor at once." and a["answers"][0]["guidance"]
    marks = {str(a["answers"][0]["id"]): 9}
    with pytest.raises(DomainError):  # more than the question is worth
        ask(w, w.trainer, "mark_attempt", aid, {"row_version": a["attempt"]["row_version"], "marks": marks, "note": None})
    marks = {str(a["answers"][0]["id"]): 3}
    out = ask(w, w.trainer, "mark_attempt", aid, {"row_version": a["attempt"]["row_version"], "marks": marks, "note": "The number is missing"})
    assert (float(out["score"]), out["passed"]) == (75.0, False)
    rv = ask(w, w.trainer, "attempt", aid)["attempt"]["row_version"]
    with pytest.raises(Forbidden):
        ask(w, w.trainer, "void_attempt", aid, {"row_version": rv, "reason": "Marked by mistake"})
    ask(w, w.tqa, "void_attempt", aid, {"row_version": rv, "reason": "The question was not clear"})
    assert ask(w, w.op1, "enrolment", eid)["attempts"][0]["status"] == "void", "it stays on file"
    _, aid, _ = pass_course(w, w.op1, "DEV-1", lambda q: "At once, to my supervisor, in the system.")
    rv = ask(w, w.trainer, "attempt", aid)["attempt"]["row_version"]
    ask(w, w.trainer, "mark_attempt", aid, {"row_version": rv, "marks": {str(a["answers"][0]["id"]): 4}, "note": None})
    finish(w, w.op1, eid)


def test_05_a_session_is_signed_by_its_trainer(w):
    c = new(w, w.coord, "courses", code="hyg-1", title="Hygiene in the clean area", category="hygiene", format="classroom", objectives="Dress and behave correctly in grade C.", prerequisites=["GMP-1"])["id"]
    approve(w, "courses", c)
    base = {"course_code": "HYG-1", "place": "Room 4", "trainer_id": w.trainer_id, "capacity": 2}
    with pytest.raises(Invalid):  # not a trainer
        new(w, w.coord, "sessions", **{**base, "trainer_id": w.op2_id}, starts_at=NOW + DAY, ends_at=NOW + 2 * DAY)
    with pytest.raises(Invalid):
        new(w, w.coord, "sessions", **base, starts_at=NOW + DAY, ends_at=NOW)
    ahead = new(w, w.trainer, "sessions", **base, starts_at=NOW + DAY, ends_at=NOW + DAY + dt.timedelta(hours=2))["id"]
    with pytest.raises(Invalid) as e:
        step(w, w.trainer, "sessions", ahead, "add_people", user_ids=[w.op1_id, w.op2_id, w.lab_id])
    assert e.value.code == "session_full"
    step(w, w.trainer, "sessions", ahead, "add_people", user_ids=[w.lab_id])
    assert get(w, "sessions", ahead, w.lab)["record"]["my_attendance"]["status"] == "invited"
    with pytest.raises(DomainError):
        get(w, "sessions", ahead, w.op2)
    step(w, w.trainer, "sessions", ahead, "cancel", reason="The room is closed")
    s = new(w, w.trainer, "sessions", **base, starts_at=NOW - dt.timedelta(hours=3), ends_at=NOW - dt.timedelta(hours=1))["id"]
    step(w, w.trainer, "sessions", s, "add_people", user_ids=[w.op1_id, w.op2_id])
    e1 = my(w, w.op1, "HYG-1")
    with pytest.raises(Conflict) as e:
        finish(w, w.op1, e1["id"])
    assert e.value.code == "attendance_needed"
    assert [x["id"] for x in tasks(w, w.trainer)["training_sessions_to_sign"]] == [s]
    people = {p["user_id"]: p["id"] for p in get(w, "sessions", s)["children"]["people"]}
    with pytest.raises(Conflict):
        step(w, w.trainer, "sessions", s, "sign", **SIG)
    step(w, w.trainer, "sessions", s, "attendance", people=[{"child_id": people[w.op1_id], "status": "attended"}, {"child_id": people[w.op2_id], "status": "absent"}])
    with pytest.raises(Forbidden):
        step(w, w.trainer2, "sessions", s, "sign", **SIG)
    step(w, w.trainer, "sessions", s, "sign", **SIG)
    with pytest.raises(Conflict) as e:
        finish(w, w.op2, my(w, w.op2, "HYG-1")["id"])
    assert e.value.code in ("prerequisite_missing", "attendance_needed")
    finish(w, w.op1, e1["id"])
    step(w, w.op1, "sessions", s, "feedback", score=4, text="Clear")
    with pytest.raises(DomainError):
        step(w, w.op1, "sessions", s, "feedback", score=1)
    with pytest.raises(DomainError):  # used for a completion: corrected through a deviation, not here
        step(w, w.trainer, "sessions", s, "attendance", people=[{"child_id": people[w.op1_id], "status": "absent", "note": "Left early"}])


def test_06_practical_training_competence_and_authorisation(w):
    a = new(w, w.coord, "activities", code="cal-01", title="Calibrate load cells", category="equipment", risk="critical", description="Calibrates load cells with the reference standard.",
            checklist=[{"text": "Chooses the right standard", "critical": True}, {"text": "Records as found values"}], criteria="Every point is met", min_runs=1, valid_months=12, operation="calibration")["id"]
    step(w, w.coord, "activities", a, "add_need", course_code="gmp-1")
    approve(w, "activities", a)
    w.cal = a
    ask(w, w.coord, "link_programme", w.prog, api.LinkIn(activity_code="CAL-01").model_dump())
    with pytest.raises(Invalid):
        new(w, w.trainer, "practicals", activity_code="CAL-01", user_id=w.trainer_id, trainer_id=w.trainer_id, due_date=TODAY)
    p = new(w, w.trainer, "practicals", activity_code="CAL-01", user_id=w.op1_id, trainer_id=w.trainer_id, due_date=TODAY + 30 * DAY)["id"]
    w.practical = p
    assert [x["id"] for x in tasks(w, w.trainer)["training_to_supervise"]] == [p]
    with pytest.raises(Conflict):
        step(w, w.op1, "practicals", p, "ready", **SIG)
    with pytest.raises(DomainError):
        step(w, w.op1, "practicals", p, "add_run", done_on=TODAY, note="I did it myself")
    step(w, w.trainer, "practicals", p, "add_run", done_on=TODAY, reference="LC-01", note="Calibrated at three points under supervision")
    assert [x["id"] for x in tasks(w, w.op1)["training_to_confirm"]] == [p]
    ok = [{"result": "met"}, {"result": "met"}]
    with pytest.raises(Conflict):
        step(w, w.assessor, "practicals", p, "assess", competent=True, results=ok, outcome_note="Saw a full calibration", **SIG)
    with pytest.raises(Forbidden):
        step(w, w.trainer, "practicals", p, "ready", **SIG)
    step(w, w.op1, "practicals", p, "ready", **SIG)
    assert [x["id"] for x in tasks(w, w.assessor)["training_to_assess"]] == [p]
    with pytest.raises(Conflict):  # a critical point is never "not applicable"
        step(w, w.assessor, "practicals", p, "assess", competent=True, results=[{"result": "not_applicable"}, {"result": "met"}], outcome_note="Saw a full calibration", **SIG)
    with pytest.raises(Conflict):
        step(w, w.tqa, "practicals", p, "authorise", **SIG)
    step(w, w.assessor, "practicals", p, "assess", competent=True, results=ok, outcome_note="Saw a full calibration", **SIG)
    mine = ask(w, w.op1, "workspace")["competence"]
    assert [(c["code"], c["state"]) for c in mine] == [("CAL-01", "competent")], "competent is not yet authorised"
    with pytest.raises(Forbidden):
        step(w, w.assessor, "practicals", p, "authorise", **SIG)
    with pytest.raises(Invalid):
        step(w, w.tqa, "practicals", p, "authorise", valid_until=TODAY + 500 * DAY, **SIG)
    step(w, w.tqa, "practicals", p, "authorise", conditions="Load cells up to 50 kN", **SIG)
    rec = get(w, "practicals", p)["record"]
    w.auth_id = rec["authorisation_id"]
    z = get(w, "authorisations", w.auth_id)
    assert z["record"]["state_now"] == "authorised" and z["record"]["number"].startswith("AUT-") and len(z["signatures"]) == 1
    assert get(w, "authorisations", w.auth_id, w.op1)["record"]["person_name"] == "Operator A"
    with pytest.raises(NotFound):
        get(w, "authorisations", w.auth_id, w.op2)


def calibrate(w, token):
    data = eng_api.CREATE["calibrations"].model_validate({"asset_number": "LC-01", "points": [{"nominal": 10, "as_found": 10.0, "tolerance": 0.1}], "performed_on": TODAY, "standard_ref": "Reference cell, certificate 7"})
    with w.auth.request(token) as (db, st):
        return w.eng.create(db, st.principal, "calibrations", data.model_dump())


def test_07_the_operation_checks_the_authorisation(w):
    planner, _ = person(w, "planner.one", "Planner One", ["engineering_planner"])
    with w.auth.request(planner) as (db, st):
        w.eng.create(db, st.principal, "assets", eng_api.CREATE["assets"].model_validate(
            {"number": "LC-01", "name": "Load cell", "kind": "instrument", "location": "Compression", "gmp_critical": False, "calibration_days": 90}).model_dump())
    with pytest.raises(Forbidden) as e:  # has the permission, has no authorisation
        calibrate(w, w.trainer)
    assert "CAL-01" in str(e.value)
    calibrate(w, w.op1)
    with pytest.raises(Forbidden):
        step(w, w.op2, "authorisations", w.auth_id, "suspend", reason="I would like to")
    step(w, w.tqa, "authorisations", w.auth_id, "suspend", reason="Wrong standard used on 3 January")
    with pytest.raises(Forbidden) as e:
        calibrate(w, w.op1)
    assert "suspended" in str(e.value).lower()
    with pytest.raises(Conflict):  # a suspension is answered, not signed away with a new authorisation
        step(w, w.tqa, "practicals", w.practical, "authorise", **SIG)
    step(w, w.tqa, "authorisations", w.auth_id, "restore", reason="Observed again, no finding", **SIG)
    calibrate(w, w.op1)


def test_08_the_supervisor_sees_their_own_people(w):
    with pytest.raises(Forbidden):
        ask(w, w.sup, "overview")
    who = ask(w, w.coord, "person", w.op1_id)["person"]
    prof = {"employee_no": "E-1", "supervisor_id": w.sup_id, "responsibilities": "Runs the press", "reason": "File opened"}
    ask(w, w.coord, "save_profile", w.op1_id, api.ProfileIn.model_validate({**prof, "row_version": who["row_version"]}).model_dump())
    with pytest.raises(DomainError):  # not in a circle
        ask(w, w.coord, "save_profile", w.sup_id, api.ProfileIn.model_validate({**prof, "employee_no": None, "supervisor_id": w.op1_id, "row_version": 0}).model_dump())
    team = ask(w, w.sup, "team")
    assert [(p["full_name"], p["authorised"]) for p in team["people"]] == [("Operator A", 1)]
    assert ask(w, w.sup, "person", w.op1_id)["person"]["employee_no"] == "E-1"
    with pytest.raises(NotFound):
        ask(w, w.sup, "person", w.op2_id)
    assert ask(w, w.sup, "workspace")["leads"] is True and ask(w, w.op2, "workspace")["leads"] is False
    assert {p["full_name"] for p in ask(w, w.sup, "people")} == {"Operator A", "Supervisor Of One"}
    # their supervisor may stop them at once, and may not start them again
    step(w, w.sup, "authorisations", w.auth_id, "suspend", reason="Back from long leave")
    with pytest.raises(Forbidden):
        step(w, w.sup, "authorisations", w.auth_id, "restore", reason="Looks fine to me", **SIG)
    step(w, w.tqa, "authorisations", w.auth_id, "restore", reason="Refresher seen by the assessor", **SIG)


def test_09_a_permission_for_one_department(w):
    limited, limited_id = person(w, "limited.one", "Limited One", [])
    with w.auth.request(w.admin) as (db, st):
        role = next(r["id"] for r in w.roles.list(db, st.principal) if r["code"] == "training_supervisor")
        w.users.assign_role(db, st.principal, limited_id, role_id=role, department_id=w.dep2, valid_from=TODAY, valid_to=None)
    assert {p["full_name"] for p in ask(w, limited, "people")} == {"Lab Person", "Limited One"}
    with pytest.raises(NotFound):
        ask(w, limited, "person", w.op1_id)
    assert all(r["full_name"] in ("Lab Person", "Limited One") for r in ask(w, limited, "matrix"))
    for code in REPORTS:
        rows = ask(w, limited, "report", code, None, None)["rows"]
        assert "Operator A" not in str(rows), code


def test_10_exceptions_are_decided_by_somebody_else(w):
    ask_for = lambda token, **kw: new(w, token, "waivers", **{"user_id": w.op2_id, "course_code": "DEV-1", "reason": "Trained at the sister site last month", "valid_until": TODAY + 60 * DAY, **kw})  # noqa: E731
    with pytest.raises(Forbidden):
        ask_for(w.op1, kind="waiver")
    with pytest.raises(Invalid):
        ask_for(w.coord, kind="equivalence")
    x = ask_for(w.coord, kind="extension")["id"]
    with pytest.raises(Forbidden):
        step(w, w.coord, "waivers", x, "decide", approve=True, **SIG)
    with pytest.raises(Invalid):
        step(w, w.tqa, "waivers", x, "decide", approve=False, **SIG)
    step(w, w.tqa, "waivers", x, "decide", approve=True, **SIG)
    assert my(w, w.op2, "DEV-1")["due_date"] == TODAY + 60 * DAY
    q = ask_for(w.coord, kind="equivalence", evidence="Certificate 4711 of the sister site")["id"]
    step(w, w.tqa, "waivers", q, "decide", approve=True, **SIG)
    # DEV-1 is in no programme, so it does not show among what is required; the state itself is "waived"
    with w.auth.request(w.coord) as (db, st):
        assert db.scalar("course_state_of", user_id=w.op2_id, code="DEV-1") == "waived"
    step(w, w.tqa, "waivers", q, "end", reason="The certificate was withdrawn")
    with w.auth.request(w.coord) as (db, st):
        assert db.scalar("course_state_of", user_id=w.op2_id, code="DEV-1") == "assigned"


def test_11_a_need_is_answered_before_anybody_is_trained(w):
    n = new(w, w.sup, "needs", source="performance", title="Labels applied crooked", detail="Three pallets relabelled in one week on line 2.")["id"]
    assert [x["id"] for x in tasks(w, w.coord)["training_needs_to_decide"]] == [n]
    with pytest.raises(Invalid):  # training for nobody
        step(w, w.coord, "needs", n, "decide", training=True, note="A refresher helps", course_code="GMP-1", due_date=TODAY + 14 * DAY)
    out = step(w, w.coord, "needs", n, "decide", training=True, note="A refresher helps", course_code="GMP-1", due_date=TODAY + 14 * DAY, user_ids=[w.op1_id])
    assert out["assigned"] == 1 and my(w, w.op1, "GMP-1")["source"] == "need"
    with w.auth.request(w.coord) as (db, st):  # a need does not take away what somebody holds
        assert db.scalar("course_state_of", user_id=w.op1_id, code="GMP-1") in ("done", "assigned", "updating")
    with pytest.raises(Conflict):
        step(w, w.coord, "needs", n, "close", note="No crooked labels since")
    eid, _, _ = pass_course(w, w.op1, "GMP-1", lambda q: 0)
    finish(w, w.op1, eid)
    step(w, w.coord, "needs", n, "close", note="No crooked labels since")
    no = new(w, w.sup, "needs", source="performance", title="Pallet left in the aisle", detail="Seen once, on the night shift.")["id"]
    step(w, w.coord, "needs", no, "decide", training=False, note="A missing marking, not missing knowledge")
    assert get(w, "needs", no)["record"]["status"] == "no_training"


def draft(w, token=None, **kw):
    with w.auth.request(token or w.author) as (db, st):
        return w.docs.create(db, st.principal, title=kw.pop("title", "Line clearance"), doc_type="sop", department_id=None, review_period_months=24, body=kw.pop("body", "1. Clear the line. 2. Sign."), change_summary="First issue", file_id=None)


def test_12_the_training_impact_of_a_new_version(w):
    made = draft(w)
    doc = made["id"]
    make_effective(w, made["version_id"])
    with w.auth.request(w.coord) as (db, st):
        assert w.training.add_document(db, st.principal, w.prog, doc) >= 2
    with w.auth.request(w.op1) as (db, st):
        a = next(x for x in w.training.mine(db, st.principal) if x["document_id"] == doc)
    pending = Pending()
    with w.auth.request(w.op1) as (db, st):
        w.training.complete(db, st, a["id"], row_version=a["row_version"], answers=[], password=PW, code=None, pending=pending)
    pending.raise_if_any()

    def next_version(decision):
        with w.auth.request(w.author) as (db, st):
            v = w.docs.new_version(db, st.principal, doc, change_summary="A typing error corrected")
        vid = v["version_id"] if "version_id" in v else v["id"]
        for token, action in ((w.author, "submit"), (w.reviewer, "review")):
            from tests.test_training_library import step as doc_step
            doc_step(w, token, vid, action)
        if decision:
            assert any(x["id"] == vid for x in tasks(w, w.tqa)["training_impacts_to_decide"])
            data = api.ImpactIn.model_validate({"decision": decision, "reason": "Only spelling; no step changed", **SIG}).model_dump()
            with pytest.raises(Forbidden):
                signed(w, w.coord, "decide_impact", vid, data)
            signed(w, w.tqa, "decide_impact", vid, data)
        doc_step(w, w.approver, vid, "approve")
        doc_step(w, w.qa, vid, "release")
        return vid

    next_version("no_retrain")
    with w.auth.request(w.op1) as (db, st):
        assert not [x for x in w.training.mine(db, st.principal) if x["document_id"] == doc], "who was trained on version 1 stays trained"
    with w.auth.request(w.op2) as (db, st):
        assert [x["version_no"] for x in w.training.mine(db, st.principal) if x["document_id"] == doc] == [2]
    next_version(None)  # nobody decided: everybody reads the new version, as before this release
    with w.auth.request(w.op1) as (db, st):
        assert [x["version_no"] for x in w.training.mine(db, st.principal) if x["document_id"] == doc] == [3]
    row = next(r for r in ask(w, w.coord, "documents_overview") if r["document_id"] == doc)
    assert row["required"] == 2 and row["trained"] == 1, "one may work on while reading the new version"


def test_13_a_new_course_version_retrains_when_it_says_so(w):
    v2 = step(w, w.coord, "courses", w.gmp, "new_version", change_note="A rule on data integrity was added", again=True)["id"]
    with pytest.raises(Conflict):
        step(w, w.coord, "courses", w.gmp, "new_version", change_note="Another one", again=False)
    got = get(w, "courses", v2)
    assert len(got["children"]["questions"]) == 2 and got["record"]["number"] == "GMP-1 v2"
    approve(w, "courses", v2)
    assert get(w, "courses", w.gmp)["record"]["status"] == "superseded"
    assert {my(w, t, "GMP-1")["version_no"] for t in (w.op1, w.op2)} == {2}
    w.gmp = v2


def test_14_the_worker_closes_the_gaps_and_says_what_is_late(w):
    late, _ = person(w, "late.starter", "Late Starter", [])
    with WireTxFactory(DB, "postgres")(Context(tenant_id=w.tenant, actor="Test harness", reason="Joins production")) as db:
        db.sql("UPDATE core.app_user SET department_id = $1 WHERE username = 'late.starter'", str(w.dep))
    assert ask(w, late, "workspace")["open"] == []
    first = worker.run_once(w.worker_tx, w.docs, training=w.tr)
    assert first["assigned"] >= 2 and first["failed"] == 0
    assert {x["kind"] for x in ask(w, late, "workspace")["open"]} == {"document", "course"}
    assert worker.run_once(w.worker_tx, w.docs, training=w.tr)["assigned"] == 0, "once an hour"
    with WireTxFactory(DB, "postgres")(Context(tenant_id=w.tenant, actor="Test harness", reason="An hour passes, and the due date")) as db:
        db.sql("UPDATE training.sync_state SET synced_at = now() - interval '2 hours'")
        db.sql("ALTER TABLE training.enrolment DISABLE TRIGGER enrolment_guard")
        db.sql("UPDATE training.enrolment e SET due_date = current_date - 3 FROM core.app_user u WHERE u.id = e.user_id AND u.username = 'late.starter'")
        db.sql("ALTER TABLE training.enrolment ENABLE TRIGGER enrolment_guard")
    assert worker.run_once(w.worker_tx, w.docs, training=w.tr)["assigned"] == 0, "running it twice changes nothing"
    assert [r["state"] for r in ask(w, w.coord, "matrix") if r["full_name"] == "Late Starter" and r["kind"] == "course"] == ["overdue"]


def test_15_overview_calendar_reports_and_search(w):
    o = ask(w, w.coord, "overview")
    rows = ask(w, w.coord, "matrix")
    t = o["total"]
    assert t["required"] == len(rows) == t["held"] + t["late"] + t["open"] and t["late"] == sum(s in ("overdue", "failed", "due_again") for s in (r["state"] for r in rows))
    assert sum(d["required"] for d in o["departments"]) == t["required"]
    assert [p["name"] for p in o["people"]] == ["Late Starter"] and o["authorisations"]["held"] == 1 and len(o["months"]) == 12
    assert sum(m["completed"] for m in o["months"]) == 5
    cal = ask(w, w.coord, "calendar", TODAY - 30 * DAY, TODAY + 400 * DAY - 31 * DAY)
    assert {"session", "due", "authorisation", "effectiveness"} <= {i["kind"] for i in cal["items"]} and cal["late"]
    assert not [i for i in ask(w, w.op2, "calendar", TODAY, TODAY + 90 * DAY)["items"] if "Operator A" in (i["title"] or "") + (i["ref"] or "")]
    with pytest.raises(Invalid):
        ask(w, w.coord, "calendar", TODAY, TODAY - DAY)
    assert [r["code"] for r in ask(w, w.coord, "report_list")] == list(REPORTS)
    sizes = {code: len(ask(w, w.coord, "report", code, None, None)["rows"]) for code in REPORTS}
    assert all(sizes[c] for c in ("gaps", "department", "programme", "subject", "competence", "authorisations", "completed", "attendance", "exceptions"))
    with pytest.raises(NotFound):
        ask(w, w.coord, "report", "nothing", None, None)
    hist = ask(w, w.op1, "history")
    assert {h["ref"] for h in hist if h["status"] == "completed"} >= {"GMP-1", "DEV-1", "HYG-1"}
    for name in w.tr.CHOICES:
        assert isinstance(ask(w, w.coord, "lookups", name), list), name
    with w.auth.request(w.coord) as (db, st):
        assert "GMP-1 v2" in str(OverviewService().find(db, st.principal, "GMP basics"))


def test_16_every_kind_lists_and_a_stranger_sees_nothing(w):
    for kind in w.tr.KINDS:
        with w.auth.request(w.coord) as (db, st):
            assert w.tr.records(db, st.principal, kind), kind
        with w.auth.request(w.lab) as (db, st):
            if kind in ("practicals", "authorisations", "waivers"):
                assert w.tr.records(db, st.principal, kind) == []
            else:
                with pytest.raises(Forbidden):
                    w.tr.records(db, st.principal, kind)
    with pytest.raises(NotFound):
        get(w, "courses", uuid.uuid4())
    with pytest.raises(SegregationOfDuties):
        step(w, w.trainer, "practicals", new(w, w.coord, "practicals", activity_code="CAL-01", user_id=w.trainer_id, trainer_id=w.trainer2_id, due_date=TODAY + DAY)["id"], "add_run", done_on=TODAY, note="Alone at night")
