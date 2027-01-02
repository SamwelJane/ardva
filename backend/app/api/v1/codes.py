"""Codes on records (/api/v1/codes): making, printing and looking after them, and reading them. /api/v1/public/code answers
people without an account, and only about codes their company made public."""

from __future__ import annotations

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import Services, meta, services, token
from app.api.download import file_response
from app.domain.errors import TooManyRequests
from app.security.ratelimit import RateLimit

router = APIRouter(prefix="/api/v1/codes", tags=["codes"])
public = APIRouter(prefix="/api/v1/public", tags=["public codes"])
PUBLIC_LIMIT = RateLimit(30, 60)  # for one address in a minute

Symbology = Literal["qr", "gs1_link", "gs1_datamatrix", "gs1_128", "code128", "ean13", "itf14"]


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Generate(Body):
    kind: str = Field(max_length=20)
    symbology: Symbology
    record_ids: list[uuid.UUID] = Field(min_length=1, max_length=100)
    public: bool = False


class LayoutIn(Body):
    width: float = Field(100, ge=15, le=210)
    height: float = Field(50, ge=10, le=297)
    dpi: Literal[203, 300, 600] = 203
    fields: list[str] | None = Field(None, max_length=10)
    show_company: bool = True
    show_logo: bool = False


class Preview(Body):
    kind: str = Field(max_length=20)
    record_id: uuid.UUID
    symbology: Symbology
    template_id: uuid.UUID | None = None
    layout: LayoutIn | None = None


class Labels(Body):
    code_ids: list[uuid.UUID] = Field(min_length=1, max_length=250)
    template_id: uuid.UUID | None = None
    layout: LayoutIn | None = None
    format: Literal["pdf", "zpl", "png", "svg"] = "pdf"
    copies: int = Field(1, ge=1, le=100)
    sheet: bool = False
    reason: str | None = Field(None, max_length=500)
    serial_count: int | None = Field(None, ge=1, le=250)
    serials: list[str] | None = Field(None, max_length=250)


class StatusIn(Body):
    status: Literal["active", "suspended", "revoked"]
    row_version: int
    reason: str = Field(max_length=500)


class PublicIn(Body):
    public: bool
    row_version: int
    reason: str = Field(max_length=500)


class ReplaceIn(Body):
    row_version: int
    reason: str = Field(max_length=500)


class ScanIn(Body):
    code: str = Field(min_length=1, max_length=400)
    method: Literal["camera", "reader", "typed", "link"] = "typed"


class TemplateIn(Body):
    name: str = Field(min_length=3, max_length=80)
    kind: str = Field(max_length=20)
    width_mm: float = Field(ge=15, le=210)
    height_mm: float = Field(ge=10, le=297)
    dpi: Literal[203, 300, 600] = 203
    symbology: Symbology
    fields: list[str] = Field(default_factory=list, max_length=10)
    show_company: bool = True
    show_logo: bool = False
    active: bool = True
    row_version: int = 0
    reason: str = Field(max_length=500)


class SettingIn(Body):
    public_enabled: bool
    public_note: str = Field("", max_length=500)
    public_contact: str = Field("", max_length=200)
    row_version: int = 0
    reason: str = Field(max_length=500)


@router.get("/catalogue")
def catalogue(request: Request, svc: Services = Depends(services)):
    """Kinds of record, kinds of code, label fields, and what the person may do."""
    with svc.auth.request(token(request)) as (db, st):
        return svc.identification.catalogue(db, st.principal)


@router.get("/overview")
def overview(request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.identification.overview(db, st.principal)


@router.get("")
def codes(request: Request, kind: str | None = Query(None, max_length=20), status: str | None = Query(None, max_length=20), q: str | None = Query(None, max_length=100),
          record_id: uuid.UUID | None = None, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.identification.codes(db, st.principal, kind=kind, status=status, search=q, record_id=record_id)


@router.get("/candidates")
def candidates(request: Request, kind: str = Query(max_length=20), q: str | None = Query(None, max_length=100), without: Symbology | None = None, svc: Services = Depends(services)):
    """Records a code can be made for."""
    with svc.auth.request(token(request)) as (db, st):
        return svc.identification.candidates(db, st.principal, kind, q, without)


@router.post("/generate", status_code=201)
def generate(body: Generate, request: Request, svc: Services = Depends(services)):
    """Makes one code for each record; answers for each whether it was made, existed or was refused."""
    with svc.auth.request(token(request)) as (db, st):
        return svc.identification.generate(db, st.principal, **body.model_dump())


@router.post("/preview")
def preview(body: Preview, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        data = svc.identification.preview(db, st.principal, **body.model_dump())
    return file_response("preview.png", data, "image/png", inline=True)


@router.post("/labels")
def labels(body: Labels, request: Request, svc: Services = Depends(services)):
    """The label file. Labels that were made before need a reason."""
    v = body.model_dump()
    with svc.auth.request(token(request)) as (db, st):
        name, data, media = svc.identification.labels(db, st.principal, form=v.pop("format"), **v)
    return file_response(name, data, media)


@router.post("/scan")
def scan(body: ScanIn, request: Request, svc: Services = Depends(services)):
    """What a scanned or typed code stands for, and what the records say about it now. The scan is recorded."""
    with svc.auth.request(token(request)) as (db, st):
        return svc.scanning.scan(db, st.principal, body.code, body.method)


@router.get("/scans")
def scans(request: Request, mine: bool = False, outcome: Literal["ok", "attention", "stop", "unknown", "no_access"] | None = None, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.identification.scans(db, st.principal, mine=mine, outcome=outcome)


@router.get("/prints")
def prints(request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.identification.prints(db, st.principal)


@router.get("/templates")
def templates(request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.identification.templates(db, st.principal)


def _save_template(body: TemplateIn, request: Request, svc: Services, template_id: uuid.UUID | None) -> dict:
    v = body.model_dump()
    with svc.auth.request(token(request)) as (db, st):
        return svc.identification.save_template(db, st.principal, template_id=template_id, row_version=v.pop("row_version"), reason=v.pop("reason"), values=v)


@router.post("/templates", status_code=201)
def add_template(body: TemplateIn, request: Request, svc: Services = Depends(services)):
    return _save_template(body, request, svc, None)


@router.put("/templates/{template_id}")
def change_template(template_id: uuid.UUID, body: TemplateIn, request: Request, svc: Services = Depends(services)):
    return _save_template(body, request, svc, template_id)


@router.get("/settings")
def get_settings(request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.identification.settings(db, st.principal)


@router.put("/settings")
def save_settings(body: SettingIn, request: Request, svc: Services = Depends(services)):
    """What people without an account may see."""
    v = body.model_dump()
    with svc.auth.request(token(request)) as (db, st):
        return svc.identification.save_settings(db, st.principal, row_version=v.pop("row_version"), reason=v.pop("reason"), values=v)


@router.get("/{code_id}")
def code(code_id: uuid.UUID, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.identification.code(db, st.principal, code_id)


@router.get("/{code_id}/image.{form}")
def image(code_id: uuid.UUID, form: Literal["png", "svg"], request: Request, svc: Services = Depends(services)) -> Response:
    """The symbol alone, for artwork."""
    with svc.auth.request(token(request)) as (db, st):
        name, data, media = svc.identification.image(db, st.principal, code_id, form)
    return file_response(name, data, media, inline=form == "png")


@router.post("/{code_id}/status")
def set_status(code_id: uuid.UUID, body: StatusIn, request: Request, svc: Services = Depends(services)):
    """Suspend, reinstate or revoke a code."""
    with svc.auth.request(token(request)) as (db, st):
        return svc.identification.set_status(db, st.principal, code_id, **body.model_dump())


@router.post("/{code_id}/public")
def set_public(code_id: uuid.UUID, body: PublicIn, request: Request, svc: Services = Depends(services)):
    """Show a product or lot to people without an account, or stop showing it."""
    with svc.auth.request(token(request)) as (db, st):
        return svc.identification.set_public(db, st.principal, code_id, **body.model_dump())


@router.post("/{code_id}/replace", status_code=201)
def replace(code_id: uuid.UUID, body: ReplaceIn, request: Request, svc: Services = Depends(services)):
    """A new code for the same record; the old one is answered as replaced."""
    with svc.auth.request(token(request)) as (db, st):
        return svc.identification.replace(db, st.principal, code_id, **body.model_dump())


@public.get("/code")
def public_code(request: Request, text: str = Query(min_length=1, max_length=400), svc: Services = Depends(services)):
    """Without an account: what the company made public about a product or batch. Limited to 30 questions a minute."""
    if not PUBLIC_LIMIT.allow(meta(request).ip or "unknown"):
        raise TooManyRequests("Too many questions in a short time. Wait a minute and try again.")
    return svc.scanning.public(text)
