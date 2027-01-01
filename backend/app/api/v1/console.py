"""/platform/v1: the screens of the Ardva console. See services/platform_console.py for who may do what."""

from __future__ import annotations

import datetime as dt
import uuid
from typing import Any, Literal

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response
from pydantic import EmailStr, Field

from app.api import schemas as s
from app.api.deps import Services, platform_token, services

router = APIRouter(prefix="/platform/v1", tags=["platform console"])
Role = Literal["super_admin", "operations", "templates", "support", "consultant"]


class AgreementIn(s.Model):
    number: str = Field(min_length=2, max_length=60)
    title: str = Field(min_length=3, max_length=200)
    kind: Literal["subscription", "service", "quality", "data_processing", "confidentiality", "other"]
    starts_on: dt.date
    ends_on: dt.date | None = None
    signed_by_company: str = Field("", max_length=160)
    kept_at: str = Field("", max_length=300)
    notes: str = Field("", max_length=4000)
    status: Literal["draft", "active", "ended"] = "active"
    row_version: int | None = None


class EntitlementIn(s.Model):
    allowed: bool
    until: dt.date | None = None
    agreement_id: uuid.UUID | None = None
    reason: str = s.Reason


class StaffIn(s.Model):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=120)
    role: Role


class StaffChangeIn(s.Model):
    full_name: str = Field(min_length=2, max_length=120)
    role: Role
    status: Literal["active", "disabled"]
    reason: str = s.Reason
    row_version: int


class PasswordIn(s.Model):
    current: str = Field(min_length=1, max_length=128)
    new: str = Field(min_length=1, max_length=128)


class AssignIn(s.Model):
    staff_id: uuid.UUID
    purpose: str = Field(min_length=5, max_length=300)
    starts_on: dt.date
    ends_on: dt.date


class FormatIn(s.Model):
    name: str = Field(min_length=3, max_length=160)
    purpose: str = Field("", max_length=2000)
    columns: list[dict[str, Any]]
    header: list[dict[str, Any]] = []
    layout: dict[str, Any] = {}
    instructions: str = Field("", max_length=8000)


class LibraryIn(FormatIn):
    category: str = Field(min_length=1, max_length=4)
    department: str = Field("", max_length=120)
    governing_sop: str = Field("", max_length=200)
    change_note: str = Field(min_length=3, max_length=2000)
    row_version: int | None = None


class LibraryMoveIn(s.Model):
    status: Literal["draft", "in_review", "published", "withdrawn"]
    note: str | None = Field(None, max_length=2000)
    row_version: int


class StepIn(s.Model):
    status: str = Field(max_length=40)
    message: str | None = Field(None, max_length=8000)
    row_version: int


class SayIn(s.Model):
    message: str = Field(min_length=1, max_length=8000)
    internal: bool = False


class PlanIn(s.Model):
    assigned_to: uuid.UUID | None = None
    due_on: dt.date | None = None
    row_version: int


class StartIn(s.Model):
    tenant_id: uuid.UUID
    request_id: uuid.UUID | None = None
    library_id: str | None = Field(None, max_length=10)
    template_code: str | None = Field(None, max_length=30)
    site_id: uuid.UUID | None = None
    department_id: uuid.UUID | None = None


class AdaptationIn(FormatIn):
    note: str = Field("", max_length=4000)
    row_version: int


class PreviewIn(FormatIn):
    name: str = Field("", max_length=160)
    adaptation_id: uuid.UUID | None = None


class SendIn(s.Model):
    row_version: int
    message: str | None = Field(None, max_length=4000)


class DropIn(s.Model):
    row_version: int
    reason: str = s.Reason


def _open(request: Request, svc: Services, **kw: Any):
    return svc.platform.request(platform_token(request), **kw)


@router.post("/password", status_code=204)
def password(body: PasswordIn, request: Request, svc: Services = Depends(services)):
    with _open(request, svc, own_password=False) as (db, staff):
        svc.console.change_password(db, staff, current=body.current, new=body.new)


@router.get("/overview")
def overview(request: Request, svc: Services = Depends(services)):
    with _open(request, svc) as (db, staff):
        return svc.console.overview(db, staff)


@router.get("/companies")
def companies(request: Request, svc: Services = Depends(services)):
    with _open(request, svc) as (db, staff):
        return svc.console.companies(db, staff)


@router.get("/companies/{tenant_id}")
def company(tenant_id: uuid.UUID, request: Request, svc: Services = Depends(services)):
    with _open(request, svc) as (db, staff):
        return svc.console.company(db, staff, tenant_id)


@router.get("/companies/{tenant_id}/activity")
def activity(tenant_id: uuid.UUID, request: Request, svc: Services = Depends(services)):
    with _open(request, svc) as (db, staff):
        return svc.console.activity(db, staff, tenant_id)


@router.post("/companies/{tenant_id}/agreements", status_code=201)
def add_agreement(tenant_id: uuid.UUID, body: AgreementIn, request: Request, svc: Services = Depends(services)):
    with _open(request, svc) as (db, staff):
        return svc.console.save_agreement(db, staff, tenant_id, body.model_dump())


@router.patch("/companies/{tenant_id}/agreements/{agreement_id}")
def save_agreement(tenant_id: uuid.UUID, agreement_id: uuid.UUID, body: AgreementIn, request: Request, svc: Services = Depends(services)):
    with _open(request, svc) as (db, staff):
        return svc.console.save_agreement(db, staff, tenant_id, body.model_dump(), agreement_id)


@router.post("/companies/{tenant_id}/modules/{code}")
def entitlement(tenant_id: uuid.UUID, code: str, body: EntitlementIn, request: Request, svc: Services = Depends(services)):
    with _open(request, svc) as (db, staff):
        return svc.console.set_entitlement(db, staff, tenant_id, code, **body.model_dump())


@router.post("/companies/{tenant_id}/consultants", status_code=201)
def assign(tenant_id: uuid.UUID, body: AssignIn, request: Request, svc: Services = Depends(services)):
    with _open(request, svc) as (db, staff):
        return svc.console.assign(db, staff, tenant_id, **body.model_dump())


@router.post("/assignments/{assignment_id}/end", status_code=204)
def end_assignment(assignment_id: uuid.UUID, request: Request, svc: Services = Depends(services)):
    with _open(request, svc) as (db, staff):
        svc.console.end_assignment(db, staff, assignment_id)


@router.get("/module-use")
def module_use(request: Request, svc: Services = Depends(services)):
    with _open(request, svc) as (db, staff):
        return svc.console.modules(db, staff)


@router.get("/staff")
def people(request: Request, svc: Services = Depends(services)):
    with _open(request, svc) as (db, staff):
        return svc.console.people(db, staff)


@router.get("/staff-names")
def names(request: Request, svc: Services = Depends(services)):
    with _open(request, svc) as (db, staff):
        return svc.console.names(db, staff)


@router.post("/staff", status_code=201)
def add_staff(body: StaffIn, request: Request, svc: Services = Depends(services)):
    with _open(request, svc) as (db, staff):
        return svc.console.add_staff(db, staff, **body.model_dump())


@router.patch("/staff/{staff_id}")
def change_staff(staff_id: uuid.UUID, body: StaffChangeIn, request: Request, svc: Services = Depends(services)):
    with _open(request, svc) as (db, staff):
        return svc.console.change_staff(db, staff, staff_id, **body.model_dump())


@router.post("/staff/{staff_id}/reset")
def reset_staff(staff_id: uuid.UUID, body: s.ReasonIn, request: Request, svc: Services = Depends(services)):
    with _open(request, svc) as (db, staff):
        return svc.console.reset_staff(db, staff, staff_id, reason=body.reason)


@router.get("/library")
def library(request: Request, svc: Services = Depends(services)):
    with _open(request, svc) as (db, staff):
        return svc.console.library(db, staff)


@router.get("/library/{library_id}")
def library_item(library_id: str, request: Request, svc: Services = Depends(services)):
    with _open(request, svc) as (db, staff):
        return svc.console.library_item(db, staff, library_id)


@router.post("/library", status_code=201)
def add_library(body: LibraryIn, request: Request, svc: Services = Depends(services)):
    with _open(request, svc) as (db, staff):
        return svc.console.draft_library(db, staff, body.model_dump(), None)


@router.post("/library/{library_id}/versions", status_code=201)
def draft_library(library_id: str, body: LibraryIn, request: Request, svc: Services = Depends(services)):
    with _open(request, svc) as (db, staff):
        return svc.console.draft_library(db, staff, body.model_dump(), library_id)


@router.patch("/library-versions/{version_id}")
def save_library(version_id: uuid.UUID, body: LibraryIn, request: Request, svc: Services = Depends(services)):
    with _open(request, svc) as (db, staff):
        return svc.console.save_library(db, staff, version_id, body.model_dump())


@router.post("/library-versions/{version_id}/status")
def move_library(version_id: uuid.UUID, body: LibraryMoveIn, request: Request, svc: Services = Depends(services)):
    with _open(request, svc) as (db, staff):
        return svc.console.move_library(db, staff, version_id, **body.model_dump())


@router.get("/requests")
def requests(request: Request, open_only: bool = True, svc: Services = Depends(services)):
    with _open(request, svc) as (db, staff):
        return svc.console.requests(db, staff, open_only=open_only)


@router.get("/requests/{request_id}")
def one_request(request_id: uuid.UUID, request: Request, svc: Services = Depends(services)):
    with _open(request, svc) as (db, staff):
        return svc.console.request(db, staff, request_id)


@router.post("/requests/{request_id}/status")
def step(request_id: uuid.UUID, body: StepIn, request: Request, svc: Services = Depends(services)):
    with _open(request, svc) as (db, staff):
        return svc.console.step(db, staff, request_id, **body.model_dump())


@router.post("/requests/{request_id}/messages", status_code=204)
def say(request_id: uuid.UUID, body: SayIn, request: Request, svc: Services = Depends(services)):
    with _open(request, svc) as (db, staff):
        svc.console.say(db, staff, request_id, **body.model_dump())


@router.post("/requests/{request_id}/plan")
def plan(request_id: uuid.UUID, body: PlanIn, request: Request, svc: Services = Depends(services)):
    with _open(request, svc) as (db, staff):
        return svc.console.plan(db, staff, request_id, **body.model_dump())


@router.get("/requests/{request_id}/files/{file_id}")
def request_file(request_id: uuid.UUID, file_id: uuid.UUID, request: Request, svc: Services = Depends(services)):
    with _open(request, svc) as (db, staff):
        meta, data = svc.console.file(db, staff, request_id, file_id)
    name = "".join(c if c.isascii() and (c.isalnum() or c in "._- ") else "_" for c in meta["original_name"])
    return Response(data, media_type=meta["content_type"], headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/adaptations")
def adaptations(request: Request, svc: Services = Depends(services)):
    with _open(request, svc) as (db, _staff):
        return db.all("adaptations", tenant_id=None, request_id=None)


@router.post("/adaptations", status_code=201)
def start(body: StartIn, request: Request, svc: Services = Depends(services)):
    with _open(request, svc) as (db, staff):
        return svc.console.start_adaptation(db, staff, **body.model_dump())


@router.get("/adaptations/{adaptation_id}")
def adaptation(adaptation_id: uuid.UUID, request: Request, svc: Services = Depends(services)):
    with _open(request, svc) as (db, staff):
        return svc.console.adaptation(db, staff, adaptation_id)


@router.patch("/adaptations/{adaptation_id}")
def save(adaptation_id: uuid.UUID, body: AdaptationIn, request: Request, svc: Services = Depends(services)):
    with _open(request, svc) as (db, staff):
        return svc.console.save_adaptation(db, staff, adaptation_id, body.model_dump())


@router.post("/adaptations/{adaptation_id}/send")
def send(adaptation_id: uuid.UUID, body: SendIn, request: Request, svc: Services = Depends(services)):
    with _open(request, svc) as (db, staff):
        return svc.console.send_adaptation(db, staff, adaptation_id, **body.model_dump())


@router.post("/adaptations/{adaptation_id}/take-back", status_code=204)
def take_back(adaptation_id: uuid.UUID, body: DropIn, request: Request, svc: Services = Depends(services)):
    with _open(request, svc) as (db, staff):
        svc.console.drop_adaptation(db, staff, adaptation_id, **body.model_dump())


@router.post("/preview")
def preview(body: PreviewIn, request: Request, svc: Services = Depends(services)):
    with _open(request, svc) as (db, staff):
        data = svc.console.preview(db, staff, body.model_dump())
    return Response(data, media_type="application/pdf", headers={"Content-Disposition": 'inline; filename="preview.pdf"'})


@router.get("/reports")
def reports(request: Request, svc: Services = Depends(services)):
    with _open(request, svc) as (db, staff):
        return svc.console.reports(db, staff)


@router.get("/events")
def events(request: Request, before_id: int | None = None, svc: Services = Depends(services)):
    with _open(request, svc) as (db, staff):
        return svc.console.events(db, staff, before_id=before_id)
