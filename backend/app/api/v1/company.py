"""/api/v1/company: the company's identity, organisation, QMS settings and
templates, with the controlled changes that alter them."""

from __future__ import annotations

import datetime as dt
import uuid
from typing import Any, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import Field

from app.api import schemas as s
from app.api.deps import Services, services, token
from app.services.common import Pending

router = APIRouter(prefix="/api/v1/company", tags=["company configuration"])


class ChangeIn(s.Model):
    content: dict[str, Any]
    title: str = Field("", max_length=160)
    reason: str = s.Reason
    impact: str = Field("", max_length=8000)
    effective_on: dt.date | None = None
    quality_change_id: uuid.UUID | None = None


class ChangeUpdateIn(ChangeIn):
    row_version: int


class SubmitIn(s.Model):
    row_version: int
    signature: s.SignedIn


class DecideIn(s.Model):
    accept: bool
    note: str | None = Field(None, max_length=2000)
    signature: s.SignedIn


class ReasonIn(s.Model):
    reason: str = s.Reason


class PatternIn(s.Model):
    pattern: str = Field(min_length=3, max_length=60)
    reset_yearly: bool = False
    scope: Literal["company", "site", "department", "site_department"] = "company"


class PlaceIn(s.Model):
    parent_id: uuid.UUID | None = None
    head_id: uuid.UUID | None = None
    site_id: uuid.UUID | None = None
    active: bool = True
    row_version: int
    reason: str = s.Reason


class AreaIn(s.Model):
    site_id: uuid.UUID | None = None
    reason: str = s.Reason


class PersonIn(s.Model):
    department_ids: list[uuid.UUID] = Field(default_factory=list, max_length=40)
    cadre: str | None = Field(None, max_length=80)
    reason: str = s.Reason


class DeputyIn(s.Model):
    principal_id: uuid.UUID | None = None
    deputy_id: uuid.UUID
    permissions: list[str] = Field(min_length=1, max_length=100)
    starts_on: dt.date
    ends_on: dt.date
    reason: str = s.Reason


class DeputyAnswerIn(s.Model):
    status: Literal["accepted", "declined", "revoked"]
    row_version: int
    reason: str | None = Field(None, max_length=500)


@router.get("")
def overview(request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.configuration.overview(db, st.principal)


@router.get("/organisation")
def organisation(request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.organisation.structure(db, st.principal)


@router.patch("/departments/{department_id}")
def place_department(department_id: uuid.UUID, body: PlaceIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.organisation.place_department(db, st.principal, department_id, body.model_dump())


@router.patch("/areas/{area_id}")
def link_area(area_id: uuid.UUID, body: AreaIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.organisation.link_area(db, st.principal, area_id, body.site_id, body.reason)


@router.get("/people/{user_id}")
def person(user_id: uuid.UUID, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.organisation.person(db, st.principal, user_id)


@router.patch("/people/{user_id}")
def set_person(user_id: uuid.UUID, body: PersonIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.organisation.set_person(db, st.principal, user_id, **body.model_dump())


@router.get("/deputies")
def deputies(request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.organisation.deputies(db, st.principal)


@router.get("/deputies/permissions/{user_id}")
def delegable(user_id: uuid.UUID, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.organisation.delegable(db, st.principal, user_id)


@router.post("/deputies", status_code=201)
def name_deputy(body: DeputyIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.organisation.name_deputy(db, st.principal, body.model_dump())


@router.post("/deputies/{delegation_id}")
def answer_deputy(delegation_id: uuid.UUID, body: DeputyAnswerIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.organisation.answer(db, st.principal, delegation_id, **body.model_dump())


@router.get("/access-denials")
def denials(request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.organisation.denials(db, st.principal)


@router.post("/number-preview")
def number_preview(body: PatternIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.configuration.preview_number(db, st.principal, **body.model_dump())


@router.get("/starting-point/{kind}")
def starting_point(kind: str, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.configuration.starting_point(db, st.principal, kind)


@router.get("/changes")
def changes(request: Request, kind: str | None = None, open_only: bool = False, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.configuration.changes(db, st.principal, kind=kind, open_only=open_only)


@router.get("/changes/{change_id}")
def change(change_id: uuid.UUID, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.configuration.change(db, st.principal, change_id)


@router.patch("/changes/{change_id}")
def update_change(change_id: uuid.UUID, body: ChangeUpdateIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.configuration.update(db, st.principal, change_id, body.model_dump())


@router.post("/changes/{change_id}/submit")
def submit(change_id: uuid.UUID, body: SubmitIn, request: Request, svc: Services = Depends(services)):
    pending = Pending()
    with svc.auth.request(token(request)) as (db, st):
        out = svc.configuration.submit(db, st, change_id, row_version=body.row_version, signature=body.signature.model_dump(), pending=pending)
    pending.raise_if_any()
    return out


@router.post("/changes/{change_id}/decide")
def decide(change_id: uuid.UUID, body: DecideIn, request: Request, svc: Services = Depends(services)):
    pending = Pending()
    with svc.auth.request(token(request)) as (db, st):
        out = svc.configuration.decide(db, st, change_id, accept=body.accept, note=body.note, signature=body.signature.model_dump(), pending=pending)
    pending.raise_if_any()
    return out


@router.post("/changes/{change_id}/withdraw")
def withdraw(change_id: uuid.UUID, body: ReasonIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.configuration.withdraw(db, st.principal, change_id, body.reason)


@router.post("/changes/{change_id}/activate")
def activate(change_id: uuid.UUID, body: ReasonIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.configuration.activate(db, st.principal, change_id, body.reason)


@router.get("/configuration/{kind}")
def list_current(kind: str, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.configuration.list_current(db, st.principal, kind)


@router.get("/configuration/{kind}/{subject}")
def current(kind: str, subject: str, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.configuration.current(db, st.principal, kind, subject)


@router.get("/configuration/{kind}/{subject}/compare")
def compare(kind: str, subject: str, older: int, newer: int, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.configuration.compare(db, st.principal, kind, subject, older, newer)


@router.post("/configuration/{kind}/{subject}/changes", status_code=201)
def propose(kind: str, subject: str, body: ChangeIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.configuration.propose(db, st.principal, kind, subject, body.model_dump())
