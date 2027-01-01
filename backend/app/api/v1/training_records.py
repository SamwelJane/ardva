"""/api/v1/training-records/{kind}: courses, sessions, activities, practicals, authorisations, waivers and needs, with
their steps. Fixed addresses: overview, workspace, team, people, matrices, calendar, reports, programmes, documents and
their training impact, enrolments and assessments. The first part of the module keeps its own addresses (/training,
/qualifications, /visits, /effectiveness-checks)."""

from __future__ import annotations

import datetime as dt
import uuid
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import AwareDatetime, Field

from app.api import schemas as s
from app.api.deps import Services, services, token
from app.api.v1.records_router import make_router
from app.api.v1.warehouse import _csv
from app.services.common import Pending, log

Code = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9-]{1,29}$")
Month = Field(default=None, ge=1, le=60)


class Versioned(s.Model):
    row_version: int


class Reasoned(Versioned):
    reason: str = s.Reason


class Signed(Versioned):
    signature: s.SignedIn


class Child(s.Model):
    child_id: uuid.UUID


class ChildReason(Child):
    reason: str = s.Reason


class CourseFields(s.Model):
    title: str = Field(min_length=3, max_length=200)
    category: Literal["induction", "gmp", "hygiene", "data_integrity", "documentation", "quality", "technical", "computer_system", "safety", "other"]
    format: Literal["self_study", "classroom", "online", "practical"]
    objectives: str = Field(min_length=10, max_length=5000)
    duration_minutes: int | None = Field(default=None, ge=1, le=10000)
    pass_mark: float = Field(default=80, ge=1, le=100)
    questions_drawn: int | None = Field(default=None, ge=1, le=100)
    max_attempts: int | None = Field(default=None, ge=1, le=10)
    due_days: int = Field(default=14, ge=1, le=180)
    refresher_months: int | None = Month
    effectiveness_days: int | None = Field(default=None, ge=7, le=365)
    effectiveness_criteria: str | None = Field(default=None, max_length=1000)
    prerequisites: list[str] = Field(default=[], max_length=20)


class CourseIn(CourseFields):
    code: str = Code


class CourseUpdate(CourseFields, Versioned):
    pass


class ItemIn(s.Model):
    kind: Literal["document", "file", "link", "text"]
    title: str = Field(min_length=2, max_length=200)
    body: str | None = Field(default=None, min_length=10, max_length=50000)
    url: str | None = Field(default=None, max_length=1000, pattern=r"^https://[^\s]+$")
    document_id: uuid.UUID | None = None
    file_id: uuid.UUID | None = None


class QuestionIn(s.Model):
    kind: Literal["single", "true_false", "short"]
    text: str = Field(min_length=6, max_length=1000)
    options: list[str] = Field(default=[], max_length=6)
    correct: int | None = Field(default=None, ge=0, le=5)
    guidance: str | None = Field(default=None, max_length=2000)
    points: int = Field(default=1, ge=1, le=20)


class NewVersion(Versioned):
    change_note: str = Field(min_length=5, max_length=1000)
    again: bool = Field(description="Course: people who completed an earlier version train again. Activity: authorised people are assessed again.")


class SessionFields(s.Model):
    place: str = Field(min_length=2, max_length=200)
    starts_at: AwareDatetime
    ends_at: AwareDatetime
    trainer_id: uuid.UUID
    capacity: int = Field(ge=1, le=500)


class SessionIn(SessionFields):
    course_code: str = Code
    notes: str | None = Field(default=None, max_length=2000)


class SessionUpdate(SessionFields, Reasoned):
    pass


class Audience(s.Model):
    user_ids: list[uuid.UUID] = Field(default=[], max_length=1000)
    department_id: uuid.UUID | None = None
    role_id: uuid.UUID | None = None


class Mark(Child):
    status: Literal["attended", "absent", "excused"]
    note: str | None = Field(default=None, max_length=500)


class Attendance(s.Model):
    people: list[Mark] = Field(min_length=1, max_length=500)


class Feedback(s.Model):
    score: int = Field(ge=1, le=5)
    text: str | None = Field(default=None, max_length=1000)


class Point(s.Model):
    text: str = Field(min_length=3, max_length=500)
    critical: bool = False


class ActivityFields(s.Model):
    title: str = Field(min_length=3, max_length=200)
    category: Literal["manufacturing", "packaging", "sampling", "weighing", "gowning", "cleaning", "equipment", "laboratory", "warehouse", "maintenance", "documentation", "other"]
    department_id: uuid.UUID | None = None
    risk: Literal["standard", "critical"]
    description: str = Field(min_length=10, max_length=5000)
    checklist: list[Point] = Field(min_length=1, max_length=60)
    criteria: str = Field(min_length=5, max_length=2000)
    min_runs: int = Field(default=1, ge=0, le=50)
    valid_months: int = Field(ge=1, le=60)
    operation: Literal["batch_step", "lab_result", "calibration", "maintenance", "cleaning", "issue"] | None = None
    scope_ref: str | None = Field(default=None, max_length=60)


class ActivityIn(ActivityFields):
    code: str = Code


class ActivityUpdate(ActivityFields, Versioned):
    pass


class NeedOf(s.Model):
    document_id: uuid.UUID | None = None
    course_code: str | None = Field(default=None, max_length=30)
    type_id: uuid.UUID | None = None


class PracticalIn(s.Model):
    activity_code: str = Code
    user_id: uuid.UUID
    trainer_id: uuid.UUID
    due_date: dt.date


class RunIn(s.Model):
    done_on: dt.date
    reference: str | None = Field(default=None, max_length=60)
    note: str = Field(min_length=5, max_length=2000)


class Reassign(Reasoned):
    trainer_id: uuid.UUID
    due_date: dt.date


class Answer(s.Model):
    result: Literal["met", "not_met", "not_applicable"]
    note: str | None = Field(default=None, max_length=500)


class Assess(Signed):
    competent: bool
    results: list[Answer] = Field(min_length=1, max_length=60)
    outcome_note: str = Field(min_length=5, max_length=2000)


class Authorise(Signed):
    valid_until: dt.date | None = None
    conditions: str | None = Field(default=None, max_length=500)


class Restore(Signed):
    reason: str = s.Reason


class WaiverIn(s.Model):
    kind: Literal["waiver", "equivalence", "extension"]
    user_id: uuid.UUID
    document_id: uuid.UUID | None = None
    course_code: str | None = Field(default=None, max_length=30)
    reason: str = Field(min_length=10, max_length=2000)
    evidence: str | None = Field(default=None, max_length=1000)
    file_id: uuid.UUID | None = None
    valid_until: dt.date


class Decide(Signed):
    approve: bool
    note: str | None = Field(default=None, max_length=1000)


class NeedIn(s.Model):
    source: Literal["deviation", "capa", "audit", "change", "complaint", "performance", "role_change", "absence", "regulation", "request"]
    source_ref: str | None = Field(default=None, max_length=30)
    title: str = Field(min_length=5, max_length=200)
    detail: str = Field(min_length=10, max_length=5000)


class NeedDecide(Audience, Versioned):
    training: bool
    note: str = Field(min_length=5, max_length=2000)
    document_id: uuid.UUID | None = None
    course_code: str | None = Field(default=None, max_length=30)
    due_date: dt.date | None = None


class NeedClose(Versioned):
    note: str = Field(min_length=5, max_length=2000)


class AssignIn(Audience):
    document_id: uuid.UUID | None = None
    course_code: str | None = Field(default=None, max_length=30)
    due_date: dt.date


class ProfileIn(Reasoned):
    employee_no: str | None = Field(default=None, max_length=30)
    supervisor_id: uuid.UUID | None = None
    job_document_id: uuid.UUID | None = None
    responsibilities: str | None = Field(default=None, max_length=5000)
    started_on: dt.date | None = None


class ProgrammeIn(Reasoned):
    name: str = Field(min_length=3, max_length=160)
    description: str = Field(default="", max_length=500)
    kind: Literal["induction", "role", "department", "gmp", "technical", "other"]
    objectives: str | None = Field(default=None, max_length=5000)
    due_days: int = Field(ge=1, le=180)
    refresher_months: int | None = Month
    effectiveness_days: int | None = Field(default=None, ge=7, le=365)
    active: bool = True


class LinkIn(s.Model):
    department_id: uuid.UUID | None = None
    job_title: str | None = Field(default=None, max_length=120)
    course_code: str | None = Field(default=None, max_length=30)
    activity_code: str | None = Field(default=None, max_length=30)


class LinkEnd(s.Model):
    kind: Literal["audience", "course", "activity"]
    reason: str = s.Reason


class ImpactIn(s.Model):
    decision: Literal["retrain", "no_retrain"]
    reason: str = Field(min_length=10, max_length=2000)
    signature: s.SignedIn


class Answers(s.Model):
    answers: dict[str, int | str] = Field(max_length=100)


class Marks(Versioned):
    marks: dict[str, float] = Field(max_length=100)
    note: str | None = Field(default=None, max_length=2000)


CREATE: dict[str, type[s.Model]] = {"courses": CourseIn, "sessions": SessionIn, "activities": ActivityIn, "practicals": PracticalIn, "waivers": WaiverIn, "needs": NeedIn}
_VERSION_STEPS: dict[str, type[s.Model]] = {"submit": Versioned, "return": Reasoned, "approve": Signed, "new_version": NewVersion, "retire": Reasoned}
_VERSIONS: dict[tuple[str, str], type[s.Model]] = {(k, a): m for k in ("courses", "activities") for a, m in _VERSION_STEPS.items()}
STEPS: dict[tuple[str, str], type[s.Model]] = {
    **_VERSIONS, ("courses", "update"): CourseUpdate, ("courses", "add_item"): ItemIn, ("courses", "remove_item"): Child, ("courses", "add_question"): QuestionIn, ("courses", "remove_question"): Child,
    ("activities", "update"): ActivityUpdate, ("activities", "add_need"): NeedOf, ("activities", "remove_need"): Child,
    ("sessions", "update"): SessionUpdate, ("sessions", "add_people"): Audience, ("sessions", "attendance"): Attendance, ("sessions", "withdraw"): ChildReason, ("sessions", "sign"): Signed,
    ("sessions", "cancel"): Reasoned, ("sessions", "feedback"): Feedback,
    ("practicals", "add_run"): RunIn, ("practicals", "ready"): Signed, ("practicals", "return"): Reasoned, ("practicals", "reassign"): Reassign, ("practicals", "assess"): Assess, ("practicals", "cancel"): Reasoned,
    ("practicals", "authorise"): Authorise,
    ("authorisations", "suspend"): Reasoned, ("authorisations", "withdraw"): Reasoned, ("authorisations", "restore"): Restore,
    ("waivers", "decide"): Decide, ("waivers", "end"): Reasoned, ("needs", "decide"): NeedDecide, ("needs", "close"): NeedClose,
}


def _extra(router: APIRouter) -> None:
    def read(path: str, method: str) -> None:
        """A fixed address that only reads and takes nothing."""
        def handler(request: Request, svc: Services = Depends(services)) -> Any:
            with svc.auth.request(token(request)) as (db, st):
                return getattr(svc.training_records, method)(db, st.principal)
        handler.__name__ = f"training_{method}"
        router.get(path)(handler)

    for path, method in (("/overview", "overview"), ("/workspace", "workspace"), ("/history", "history"), ("/team", "team"), ("/people", "people"), ("/matrix", "matrix"), ("/competence", "competence"),
                         ("/marking", "to_mark"), ("/documents", "documents_overview"), ("/reports", "report_list")):
        read(path, method)

    @router.get("/people/{user_id}")
    def person(user_id: uuid.UUID, request: Request, svc: Services = Depends(services)):
        with svc.auth.request(token(request)) as (db, st):
            return svc.training_records.person(db, st.principal, user_id)

    @router.post("/people/{user_id}")
    def save_profile(user_id: uuid.UUID, body: ProfileIn, request: Request, svc: Services = Depends(services)):
        with svc.auth.request(token(request)) as (db, st):
            return svc.training_records.save_profile(db, st.principal, user_id, body.model_dump())

    @router.get("/calendar")
    def calendar(date_from: dt.date, date_to: dt.date, request: Request, svc: Services = Depends(services)):
        with svc.auth.request(token(request)) as (db, st):
            return svc.training_records.calendar(db, st.principal, date_from, date_to)

    @router.get("/reports/{code}")
    def report(code: str, request: Request, date_from: dt.date | None = None, date_to: dt.date | None = None, format: Literal["json", "csv"] = "json", svc: Services = Depends(services)):
        """One report. As a file it is recorded in the audit trail, because it leaves the system."""
        with svc.auth.request(token(request)) as (db, st):
            out = svc.training_records.report(db, st.principal, code, date_from, date_to)
            if format == "json":
                return out
            log(db, "REPORT_EXPORTED", table="training.report", record=code, details={"rows": len(out["rows"]), "date_from": out["date_from"], "date_to": out["date_to"]})
        return Response("\ufeff" + _csv(out["rows"]), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="training-{code}-{dt.date.today():%Y%m%d}.csv"'})

    @router.get("/lookups/{name}")
    def lookups(name: str, request: Request, svc: Services = Depends(services)):
        with svc.auth.request(token(request)) as (db, st):
            return svc.training_records.lookups(db, st.principal, name)

    @router.get("/certificate")
    def certificate(request: Request, number: str = Query(min_length=2, max_length=40), svc: Services = Depends(services)):
        with svc.auth.request(token(request)) as (db, st):
            return svc.training_records.certificate(db, st.principal, number)

    @router.post("/assign", status_code=201)
    def assign(body: AssignIn, request: Request, svc: Services = Depends(services)):
        with svc.auth.request(token(request)) as (db, st):
            return svc.training_records.assign(db, st.principal, body.model_dump())

    @router.get("/programmes/{curriculum_id}")
    def programme(curriculum_id: uuid.UUID, request: Request, svc: Services = Depends(services)):
        with svc.auth.request(token(request)) as (db, st):
            return svc.training_records.programme(db, st.principal, curriculum_id)

    @router.post("/programmes/{curriculum_id}")
    def update_programme(curriculum_id: uuid.UUID, body: ProgrammeIn, request: Request, svc: Services = Depends(services)):
        with svc.auth.request(token(request)) as (db, st):
            return svc.training_records.update_programme(db, st.principal, curriculum_id, body.model_dump())

    @router.post("/programmes/{curriculum_id}/links", status_code=201)
    def link_programme(curriculum_id: uuid.UUID, body: LinkIn, request: Request, svc: Services = Depends(services)):
        with svc.auth.request(token(request)) as (db, st):
            return svc.training_records.link_programme(db, st.principal, curriculum_id, body.model_dump())

    @router.post("/programme-links/{link_id}/end", status_code=204)
    def unlink_programme(link_id: uuid.UUID, body: LinkEnd, request: Request, svc: Services = Depends(services)):
        with svc.auth.request(token(request)) as (db, st):
            svc.training_records.unlink_programme(db, st.principal, link_id, body.kind, body.reason)
        return Response(status_code=204)

    @router.post("/documents/{version_id}/impact")
    def impact(version_id: uuid.UUID, body: ImpactIn, request: Request, svc: Services = Depends(services)):
        pending = Pending()
        with svc.auth.request(token(request)) as (db, st):
            out = svc.training_records.decide_impact(db, st, version_id, body.model_dump(), pending)
        pending.raise_if_any()
        return out

    @router.get("/enrolments/{enrolment_id}")
    def enrolment(enrolment_id: uuid.UUID, request: Request, svc: Services = Depends(services)):
        with svc.auth.request(token(request)) as (db, st):
            return svc.training_records.enrolment(db, st.principal, enrolment_id)

    @router.post("/enrolments/{enrolment_id}/start", status_code=201)
    def start(enrolment_id: uuid.UUID, request: Request, svc: Services = Depends(services)):
        with svc.auth.request(token(request)) as (db, st):
            return svc.training_records.start_attempt(db, st.principal, enrolment_id)

    @router.post("/enrolments/{enrolment_id}/complete")
    def complete(enrolment_id: uuid.UUID, body: Signed, request: Request, svc: Services = Depends(services)):
        pending = Pending()
        with svc.auth.request(token(request)) as (db, st):
            out = svc.training_records.complete(db, st, enrolment_id, body.model_dump(), pending)
        pending.raise_if_any()
        return out

    @router.post("/enrolments/{enrolment_id}/cancel")
    def cancel(enrolment_id: uuid.UUID, body: Reasoned, request: Request, svc: Services = Depends(services)):
        with svc.auth.request(token(request)) as (db, st):
            return svc.training_records.cancel_enrolment(db, st.principal, enrolment_id, body.model_dump())

    @router.post("/enrolments/{enrolment_id}/extra-attempt")
    def extra(enrolment_id: uuid.UUID, body: Reasoned, request: Request, svc: Services = Depends(services)):
        with svc.auth.request(token(request)) as (db, st):
            return svc.training_records.extra_attempt(db, st.principal, enrolment_id, body.model_dump())

    @router.get("/attempts/{attempt_id}")
    def attempt(attempt_id: uuid.UUID, request: Request, svc: Services = Depends(services)):
        with svc.auth.request(token(request)) as (db, st):
            return svc.training_records.attempt(db, st.principal, attempt_id)

    @router.post("/attempts/{attempt_id}/submit")
    def submit(attempt_id: uuid.UUID, body: Answers, request: Request, svc: Services = Depends(services)):
        with svc.auth.request(token(request)) as (db, st):
            return svc.training_records.submit_attempt(db, st.principal, attempt_id, body.answers)

    @router.post("/attempts/{attempt_id}/mark")
    def mark(attempt_id: uuid.UUID, body: Marks, request: Request, svc: Services = Depends(services)):
        with svc.auth.request(token(request)) as (db, st):
            return svc.training_records.mark_attempt(db, st.principal, attempt_id, body.model_dump())

    @router.post("/attempts/{attempt_id}/void")
    def void(attempt_id: uuid.UUID, body: Reasoned, request: Request, svc: Services = Depends(services)):
        with svc.auth.request(token(request)) as (db, st):
            return svc.training_records.void_attempt(db, st.principal, attempt_id, body.model_dump())


router = make_router("/api/v1/training-records", "training", "training_records", CREATE, STEPS, before=_extra)
