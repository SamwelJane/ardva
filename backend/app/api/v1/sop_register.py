"""/api/v1/sop: the SOP coverage register, its signed decisions, the regulations behind it and their impact, the SOPs of the
departments, and what the page of one document shows around it."""

from __future__ import annotations

import datetime as dt
import uuid
from typing import Any, Literal

from fastapi import APIRouter, Depends, Request, Response
from pydantic import Field

from app.api import schemas as s
from app.api.deps import Services, services, token
from app.services.common import Pending

router = APIRouter(prefix="/api/v1/sop", tags=["SOP register"])
Why = Field(min_length=5, max_length=500)
Codes: Any = Field(default_factory=list, max_length=60)


class AdoptIn(s.Model):
    codes: list[str] | None = Field(default=None, max_length=400)
    operations: list[Literal["sterile", "cs", "serial"]] = Field(default_factory=list)
    site_id: uuid.UUID | None = None
    signature: s.SignedIn | None = None


class LineIn(s.Model):
    code: str = Field(min_length=1, max_length=40)
    title: str = Field(min_length=3, max_length=200)
    area: str = Field(default="Company additions", min_length=2, max_length=120)
    basis: str = Field(default="", max_length=300)
    site_id: uuid.UUID | None = None
    department_id: uuid.UUID | None = None
    site_wide: bool = False
    owner_id: uuid.UUID | None = None
    target_date: dt.date | None = None
    reference_codes: list[str] = Codes


class LineEdit(s.Model):
    title: str = Field(min_length=3, max_length=200)
    department_id: uuid.UUID | None = None
    site_wide: bool = False
    owner_id: uuid.UUID | None = None
    target_date: dt.date | None = None
    reference_codes: list[str] = Codes
    row_version: int
    reason: str = Why


class DecisionIn(s.Model):
    kind: Literal["document", "not_applicable"]
    document_id: uuid.UUID | None = None
    reason: str = Why
    signature: s.SignedIn


class EndIn(s.Model):
    reason: str = Why
    row_version: int
    signature: s.SignedIn


class CheckIn(s.Model):
    status: Literal["in_force", "revision_in_progress", "newer_version", "superseded"]
    version_label: str | None = Field(default=None, max_length=100)
    published_on: dt.date | None = None
    effective_on: dt.date | None = None
    source_url: str = Field(pattern=r"^https?://\S+$", max_length=500)
    note: str = Field(min_length=5, max_length=1000)


class ItemRef(s.Model):
    id: uuid.UUID
    row_version: int


class ItemsDecision(s.Model):
    items: list[ItemRef] = Field(min_length=1, max_length=400)
    decision: Literal["no_change", "revise"]
    rationale: str = Why


class Proposal(s.Model):
    title: str = Field(min_length=5, max_length=200)
    description: str = Field(min_length=10, max_length=4000)
    justification: str = Field(min_length=10, max_length=4000)
    department_id: uuid.UUID | None = None


class ChangeIn(s.Model):
    item_ids: list[uuid.UUID] = Field(min_length=1, max_length=400)
    number: str | None = Field(default=None, max_length=40)
    proposal: Proposal | None = None


class CloseIn(s.Model):
    conclusion: str = Field(min_length=10, max_length=4000)
    row_version: int
    signature: s.SignedIn


class EventIn(s.Model):
    number: str = Field(min_length=2, max_length=40)
    note: str = Why


class ReasonIn(s.Model):
    reason: str = Why


# ---- coverage ------------------------------------------------------------------------------------------------------
@router.get("/coverage")
def coverage(request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.sop_register.coverage(db, st.principal)


@router.get("/coverage/export")
def export(request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        body = svc.sop_register.export(db, st.principal)
    return Response("\ufeff" + body, media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="sop-coverage-{dt.date.today().isoformat()}.csv"'})


@router.get("/catalogue")
def catalogue(request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.sop_register.catalogue(db, st.principal)


@router.post("/coverage/adopt", status_code=201)
def adopt(body: AdoptIn, request: Request, svc: Services = Depends(services)):
    pending = Pending()
    with svc.auth.request(token(request)) as (db, st):
        out = svc.sop_register.adopt(db, st, pending=pending, **body.model_dump())
    pending.raise_if_any()
    return out


@router.post("/coverage", status_code=201)
def add_line(body: LineIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.sop_register.add_line(db, st.principal, body.model_dump())


@router.get("/coverage/{requirement_id}")
def line(requirement_id: uuid.UUID, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.sop_register.line(db, st.principal, requirement_id)


@router.patch("/coverage/{requirement_id}")
def update_line(requirement_id: uuid.UUID, body: LineEdit, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.sop_register.update_line(db, st.principal, requirement_id, body.model_dump())


@router.post("/coverage/{requirement_id}/decisions", status_code=201)
def decide(requirement_id: uuid.UUID, body: DecisionIn, request: Request, svc: Services = Depends(services)):
    pending = Pending()
    with svc.auth.request(token(request)) as (db, st):
        out = svc.sop_register.decide(db, st, requirement_id, pending=pending, **body.model_dump())
    pending.raise_if_any()
    return out


@router.post("/decisions/{decision_id}/end")
def end_decision(decision_id: uuid.UUID, body: EndIn, request: Request, svc: Services = Depends(services)):
    pending = Pending()
    with svc.auth.request(token(request)) as (db, st):
        out = svc.sop_register.end_decision(db, st, decision_id, pending=pending, **body.model_dump())
    pending.raise_if_any()
    return out


# ---- regulations and their impact ------------------------------------------------------------------------------------
@router.get("/references")
def references(request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.sop_register.regulations(db, st.principal)


@router.get("/references/{code}")
def reference(code: str, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.sop_register.regulation(db, st.principal, code)


@router.post("/references/{code}/checks", status_code=201)
def check_reference(code: str, body: CheckIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.sop_register.check_regulation(db, st.principal, code, **body.model_dump())


@router.get("/impacts/{impact_id}")
def impact(impact_id: uuid.UUID, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.sop_register.impact(db, st.principal, impact_id)


@router.post("/impacts/{impact_id}/decide")
def decide_impact(impact_id: uuid.UUID, body: ItemsDecision, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.sop_register.decide_impact(db, st.principal, impact_id, **body.model_dump())


@router.post("/impacts/{impact_id}/change", status_code=201)
def change_for_impact(impact_id: uuid.UUID, body: ChangeIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.sop_register.change_for_impact(db, st.principal, impact_id, **body.model_dump())


@router.post("/impacts/{impact_id}/close")
def close_impact(impact_id: uuid.UUID, body: CloseIn, request: Request, svc: Services = Depends(services)):
    pending = Pending()
    with svc.auth.request(token(request)) as (db, st):
        out = svc.sop_register.close_impact(db, st, impact_id, pending=pending, **body.model_dump())
    pending.raise_if_any()
    return out


# ---- departments and documents -----------------------------------------------------------------------------------------
@router.get("/department-sops")
def department_sops(request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.sop_register.department_sops(db, st.principal)


@router.get("/documents/{document_id}/context")
def context(document_id: uuid.UUID, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.sop_register.context(db, st.principal, document_id)


@router.post("/documents/{document_id}/events", status_code=201)
def link_event(document_id: uuid.UUID, body: EventIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.sop_register.link_event(db, st.principal, document_id, **body.model_dump())


@router.post("/documents/{document_id}/events/{link_id}/end", status_code=204)
def unlink_event(document_id: uuid.UUID, link_id: uuid.UUID, body: ReasonIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        svc.sop_register.unlink_event(db, st.principal, document_id, link_id, body.reason)
    return Response(status_code=204)
