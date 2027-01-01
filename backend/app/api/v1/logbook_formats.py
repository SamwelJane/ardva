"""/api/v1: printed logbook pages, scans set aside, reviews of formats, paper to electronic keeping."""

from __future__ import annotations

import datetime as dt
import uuid
from typing import Any, Literal

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response
from pydantic import Field

from app.api import schemas as s
from app.api.deps import Services, services, token
from app.services.common import Pending

router = APIRouter(prefix="/api/v1", tags=["logbook formats"])


class PreviewIn(s.Model):
    name: str = Field("", max_length=160)
    columns: list[dict[str, Any]]
    header: list[dict[str, Any]] = []
    layout: dict[str, Any] | None = None
    instructions: str = Field("", max_length=8000)
    department_id: uuid.UUID | None = None
    format_no: str | None = Field(None, max_length=80)
    version_no: int | None = None


class PrintIn(s.Model):
    first_page: int = Field(ge=1, le=100000)
    last_page: int = Field(ge=1, le=100000)
    replaces: str | None = Field(None, max_length=500)


class ReviewIn(s.Model):
    status: Literal["no_change", "revise"]
    note: str = Field(min_length=5, max_length=2000)
    row_version: int


class ConversionIn(s.Model):
    paper_book_ref: str = Field("", max_length=60)
    last_paper_page: int = Field(ge=0, le=100000)
    last_paper_on: dt.date
    reason: str = s.Reason
    evidence: str = Field(min_length=5, max_length=4000)


class DecideIn(s.Model):
    accept: bool
    note: str | None = Field(None, max_length=2000)
    signature: s.SignedIn


class SetAsideIn(s.Model):
    action: Literal["accept", "reject", "move"]
    note: str = Field(min_length=5, max_length=2000)
    row_version: int
    logbook_id: uuid.UUID | None = None
    page_no: int | None = Field(None, ge=1, le=100000)


def pdf(name: str, data: bytes, *, inline: bool = False) -> Response:
    return Response(data, media_type="application/pdf", headers={"Content-Disposition": f'{"inline" if inline else "attachment"}; filename="{name}"'})


@router.post("/logbook-templates/preview")
def preview(body: PreviewIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        data = svc.logbook_formats.preview(db, st.principal, body.model_dump())
    return pdf("preview.pdf", data, inline=True)


@router.get("/logbook-templates/{template_id}")
def template_detail(template_id: uuid.UUID, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.logbook_formats.detail(db, st.principal, template_id)


@router.get("/logbook-templates/{template_id}/pdf")
def template_pdf(template_id: uuid.UUID, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        name, data = svc.logbook_formats.template_pdf(db, st.principal, template_id)
    return pdf(name, data, inline=True)


@router.post("/logbooks/{logbook_id}/blank-pages")
def blank(logbook_id: uuid.UUID, body: PrintIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        name, data = svc.logbook_formats.print_blank(db, st.principal, logbook_id, **body.model_dump())
    return pdf(name, data)


@router.get("/logbooks/{logbook_id}/pdf")
def book(logbook_id: uuid.UUID, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        name, data = svc.logbook_formats.print_book(db, st.principal, logbook_id)
    return pdf(name, data)


@router.get("/logbooks/{logbook_id}/keeping")
def keeping(logbook_id: uuid.UUID, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.logbook_formats.keeping(db, st.principal, logbook_id)


@router.post("/logbooks/{logbook_id}/conversion", status_code=201)
def propose_conversion(logbook_id: uuid.UUID, body: ConversionIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.logbook_formats.propose_conversion(db, st.principal, logbook_id, body.model_dump())


@router.post("/logbook-conversions/{conversion_id}/decide")
def decide_conversion(conversion_id: uuid.UUID, body: DecideIn, request: Request, svc: Services = Depends(services)):
    pending = Pending()
    with svc.auth.request(token(request)) as (db, st):
        out = svc.logbook_formats.decide_conversion(db, st, conversion_id, accept=body.accept, note=body.note, signature=body.signature.model_dump(), pending=pending)
    pending.raise_if_any()
    return out


@router.get("/format-reviews")
def reviews(request: Request, open_only: bool = False, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.logbook_formats.reviews(db, st.principal, open_only=open_only)


@router.post("/format-reviews/{review_id}")
def decide_review(review_id: uuid.UUID, body: ReviewIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.logbook_formats.decide_review(db, st.principal, review_id, **body.model_dump())


@router.get("/pages-set-aside")
def set_aside(request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.paper.set_aside(db, st.principal)


@router.post("/pages-set-aside/{page_id}")
def decide_set_aside(page_id: uuid.UUID, body: SetAsideIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.paper.decide_set_aside(db, st.principal, page_id, **body.model_dump())
