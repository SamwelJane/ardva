"""/api/v1/logbook-requests: a company asks Ardva for logbooks and decides on what Ardva prepares."""

from __future__ import annotations

import datetime as dt
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response
from pydantic import Field

from app.api import schemas as s
from app.api.deps import Services, services, token

router = APIRouter(prefix="/api/v1", tags=["logbook requests"])


class RequestIn(s.Model):
    kind: Literal["new", "modify", "add_columns", "remove_columns", "layout", "header_fields", "department", "site", "other"]
    title: str = Field(min_length=5, max_length=200)
    description: str = Field(min_length=10, max_length=8000)
    reason: str = Field(min_length=5, max_length=4000)
    proposed: str = Field("", max_length=8000)
    justification: str = Field("", max_length=4000)
    site_id: uuid.UUID | None = None
    department_id: uuid.UUID | None = None
    procedure: str = Field("", max_length=200)
    keeping: Literal["electronic", "paper", "both"] = "electronic"
    priority: Literal["low", "normal", "high", "urgent"] = "normal"
    needed_by: dt.date | None = None
    library_id: str | None = Field(None, max_length=10)
    template_code: str | None = Field(None, max_length=30)
    attachments: list[uuid.UUID] = Field(default_factory=list, max_length=10)
    row_version: int | None = None


class ActionIn(s.Model):
    action: Literal["submit", "answer", "withdraw", "complete"]
    message: str | None = Field(None, max_length=8000)
    row_version: int


class MessageIn(s.Model):
    message: str = Field(min_length=1, max_length=8000)


class TakeOverIn(s.Model):
    code: str | None = Field(None, max_length=30)
    department_id: uuid.UUID | None = None
    governing_document_id: uuid.UUID | None = None
    form_no: str | None = Field(None, max_length=20)
    verify_all: bool = False
    change_reason: str = Field(min_length=5, max_length=2000)
    quality_change_id: uuid.UUID | None = None
    row_version: int


class RefuseIn(s.Model):
    reason: str = Field(min_length=5, max_length=4000)
    again: bool = True
    row_version: int


@router.get("/logbook-requests")
def listing(request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.logbook_requests.list(db, st.principal)


@router.post("/logbook-requests", status_code=201)
def create(body: RequestIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.logbook_requests.create(db, st.principal, body.model_dump())


@router.get("/logbook-requests/{request_id}")
def get(request_id: uuid.UUID, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.logbook_requests.get(db, st.principal, request_id)


@router.patch("/logbook-requests/{request_id}")
def save(request_id: uuid.UUID, body: RequestIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.logbook_requests.save(db, st.principal, request_id, body.model_dump())


@router.post("/logbook-requests/{request_id}/action")
def act(request_id: uuid.UUID, body: ActionIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.logbook_requests.step(db, st.principal, request_id, **body.model_dump())


@router.post("/logbook-requests/{request_id}/messages", status_code=204)
def say(request_id: uuid.UUID, body: MessageIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        svc.logbook_requests.say(db, st.principal, request_id, message=body.message)


@router.get("/logbook-adaptations/{adaptation_id}")
def adaptation(adaptation_id: uuid.UUID, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.logbook_requests.adaptation(db, st.principal, adaptation_id)


@router.get("/logbook-adaptations/{adaptation_id}/pdf")
def page(adaptation_id: uuid.UUID, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        data = svc.logbook_requests.page(db, st.principal, adaptation_id)
    return Response(data, media_type="application/pdf", headers={"Content-Disposition": 'inline; filename="adaptation.pdf"'})


@router.post("/logbook-adaptations/{adaptation_id}/take-over")
def take_over(adaptation_id: uuid.UUID, body: TakeOverIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.logbook_requests.take_over(db, st.principal, adaptation_id, **body.model_dump())


@router.post("/logbook-adaptations/{adaptation_id}/refuse", status_code=204)
def refuse(adaptation_id: uuid.UUID, body: RefuseIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        svc.logbook_requests.refuse(db, st.principal, adaptation_id, **body.model_dump())


@router.get("/ardva-arrangements")
def arrangements(request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.logbook_requests.arrangements(db, st.principal)
