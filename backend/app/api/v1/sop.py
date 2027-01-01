"""/api/v1/sop: SOP management around the document register (access, annexures,
copies, reviews, specimen signatures, coverage, standard forms, previews)."""

from __future__ import annotations

import datetime as dt
import uuid
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import Field

from app.api import schemas as s
from app.api.deps import Services, services, token
from app.services.common import Pending

router = APIRouter(prefix="/api/v1/sop", tags=["SOP management"])
Why = Field(min_length=3, max_length=500)
WORD = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def sent(name: str, data: bytes, *, inline: bool = False) -> Response:
    return Response(data, media_type=WORD if name.endswith(".docx") else "application/pdf", headers={"Content-Disposition": f'{"inline" if inline else "attachment"}; filename="{name}"'})


class Signed(s.Model):
    row_version: int
    signature: s.SignedIn


class ScopeIn(s.Model):
    restricted: bool
    site_wide: bool
    site_id: uuid.UUID | None = None
    row_version: int
    reason: str = Why


class ShareIn(s.Model):
    kind: Literal["department", "site", "user", "role"]
    target: str = Field(min_length=1, max_length=60)
    reason: str = Why


class ReasonOnly(s.Model):
    reason: str = Why


class AnnexureIn(s.Model):
    title: str = Field(min_length=3, max_length=200)
    kind: Literal["text", "file", "form", "logbook"]
    body: str = Field(default="", max_length=100_000)
    file_id: uuid.UUID | None = None
    form_code: str | None = Field(default=None, max_length=60)
    template_code: str | None = Field(default=None, max_length=60)


class AnnexureEdit(AnnexureIn):
    row_version: int


class OrderIn(s.Model):
    ids: list[uuid.UUID] = Field(max_length=49)
    remove: uuid.UUID | None = None


class CopiesIn(s.Model):
    copies: int = Field(ge=1, le=5)
    location: str = Field(min_length=2, max_length=120)
    reason: str = Field(min_length=5, max_length=500)
    department_id: uuid.UUID | None = None
    lost_copy_id: uuid.UUID | None = None
    deviation_number: str | None = Field(default=None, max_length=60)


class CopiesDecision(s.Model):
    decision: Literal["issue", "refuse", "withdrawn"]
    note: str | None = Field(default=None, max_length=500)
    holder: str | None = Field(default=None, max_length=120)
    row_version: int


class CopyStep(s.Model):
    row_version: int
    reason: str | None = Field(default=None, max_length=500)


class ReviewIn(Signed):
    outcome: Literal["no_change", "revise", "retire"]
    findings: str = Field(min_length=10, max_length=4000)


class ExtensionIn(s.Model):
    new_due: dt.date
    reason: str = Field(min_length=10, max_length=2000)


class DecisionIn(Signed):
    accept: bool
    note: str | None = Field(default=None, max_length=1000)


class IndexCheck(s.Model):
    item_id: uuid.UUID | None = None
    finding: Literal["correct", "overdue", "copy_missing", "wrong_entry", "to_retire"] = "correct"
    note: str | None = Field(default=None, max_length=1000)
    row_version: int | None = None
    rest: list[uuid.UUID] | None = Field(default=None, max_length=5000)


class IndexDone(Signed):
    conclusion: str = Field(min_length=5, max_length=4000)


class SpecimenIn(s.Model):
    initials: str = Field(min_length=1, max_length=10)
    file_id: uuid.UUID | None = None


class VersionOnly(s.Model):
    row_version: int


class AdoptIn(s.Model):
    codes: list[str] | None = Field(default=None, max_length=400)
    operations: list[Literal["sterile", "cs", "serial"]] = Field(default_factory=list)
    site_id: uuid.UUID | None = None


class RequirementIn(s.Model):
    code: str = Field(min_length=1, max_length=40)
    title: str = Field(min_length=3, max_length=200)
    area: str = Field(default="Company additions", min_length=2, max_length=120)
    basis: str = Field(default="", max_length=300)
    site_id: uuid.UUID | None = None
    department_id: uuid.UUID | None = None
    site_wide: bool = False
    owner_id: uuid.UUID | None = None
    target_date: dt.date | None = None


class RequirementEdit(s.Model):
    title: str = Field(min_length=3, max_length=200)
    department_id: uuid.UUID | None = None
    site_wide: bool = False
    owner_id: uuid.UUID | None = None
    target_date: dt.date | None = None
    applicable: bool = True
    not_applicable_reason: str | None = Field(default=None, max_length=500)
    document_id: uuid.UUID | None = None
    row_version: int
    reason: str = Why


class PreviewIn(s.Model):
    content: dict[str, Any]
    word: bool = False


class DraftPreviewIn(s.Model):
    title: str = Field(default="", max_length=200)
    content: dict[str, Any]


@router.get("/options")
def options(request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.sop.options(db, st.principal)


# ---- one document ---------------------------------------------------------------------------------------
@router.get("/documents/{document_id}/access")
def access(document_id: uuid.UUID, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.sop.access(db, st.principal, document_id)


@router.patch("/documents/{document_id}/access")
def set_scope(document_id: uuid.UUID, body: ScopeIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.sop.set_scope(db, st.principal, document_id, **body.model_dump())


@router.post("/documents/{document_id}/access", status_code=201)
def share(document_id: uuid.UUID, body: ShareIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.sop.share(db, st.principal, document_id, **body.model_dump())


@router.post("/documents/{document_id}/access/{access_id}/end", status_code=204)
def unshare(document_id: uuid.UUID, access_id: uuid.UUID, body: ReasonOnly, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        svc.sop.unshare(db, st.principal, document_id, access_id, body.reason)
    return Response(status_code=204)


@router.get("/documents/{document_id}/compare")
def compare(document_id: uuid.UUID, older: int, newer: int, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.sop.compare(db, st.principal, document_id, older, newer)


@router.get("/documents/{document_id}/reviews")
def review_history(document_id: uuid.UUID, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.sop.review_history(db, st.principal, document_id)


@router.post("/documents/{document_id}/review", status_code=201)
def review(document_id: uuid.UUID, body: ReviewIn, request: Request, svc: Services = Depends(services)):
    pending = Pending()
    with svc.auth.request(token(request)) as (db, st):
        out = svc.sop.review(db, st, document_id, pending=pending, **body.model_dump())
    pending.raise_if_any()
    return out


@router.post("/documents/{document_id}/extension", status_code=201)
def ask_extension(document_id: uuid.UUID, body: ExtensionIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.sop.ask_extension(db, st.principal, document_id, **body.model_dump())


@router.post("/documents/{document_id}/copy-requests", status_code=201)
def request_copies(document_id: uuid.UUID, body: CopiesIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.sop.request_copies(db, st.principal, document_id, **body.model_dump())


# ---- annexures and previews of a draft ----------------------------------------------------------------------
@router.post("/versions/{version_id}/annexures", status_code=201)
def add_annexure(version_id: uuid.UUID, body: AnnexureIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.sop.add_annexure(db, st.principal, version_id, body.model_dump())


@router.patch("/versions/{version_id}/annexures/{annexure_id}")
def update_annexure(version_id: uuid.UUID, annexure_id: uuid.UUID, body: AnnexureEdit, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.sop.update_annexure(db, st.principal, version_id, annexure_id, body.model_dump())


@router.post("/versions/{version_id}/annexures/order")
def order_annexures(version_id: uuid.UUID, body: OrderIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.sop.order_annexures(db, st.principal, version_id, body.ids, body.remove)


@router.post("/versions/{version_id}/preview")
def draft_preview(version_id: uuid.UUID, body: DraftPreviewIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return sent("preview.pdf", svc.output.draft_preview(db, st.principal, version_id, title=body.title, content=body.content), inline=True)


@router.post("/template-preview")
def template_preview(body: PreviewIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return sent("preview.docx" if body.word else "preview.pdf", svc.output.template_preview(db, st.principal, body.content, word=body.word), inline=not body.word)


# ---- copies ---------------------------------------------------------------------------------------------------
@router.get("/copies")
def copies(request: Request, document_id: uuid.UUID | None = None, open_only: bool = False, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.sop.copies(db, st.principal, document_id=document_id, open_only=open_only)


@router.post("/copies/{copy_id}/{step}")
def copy_step(copy_id: uuid.UUID, step: Literal["receive", "destroy"], body: CopyStep, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.sop.copy_step(db, st.principal, copy_id, step, **body.model_dump())


@router.get("/copy-requests")
def copy_requests(request: Request, document_id: uuid.UUID | None = None, open_only: bool = False, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.sop.copy_requests(db, st.principal, document_id=document_id, open_only=open_only)


@router.post("/copy-requests/{request_id}/decide")
def decide_copies(request_id: uuid.UUID, body: CopiesDecision, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.sop.decide_copies(db, st.principal, request_id, **body.model_dump())


# ---- reviews ------------------------------------------------------------------------------------------------------
@router.get("/reviews")
def reviews(request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.sop.reviews(db, st.principal)


@router.post("/extensions/{extension_id}/decide")
def decide_extension(extension_id: uuid.UUID, body: DecisionIn, request: Request, svc: Services = Depends(services)):
    pending = Pending()
    with svc.auth.request(token(request)) as (db, st):
        out = svc.sop.decide_extension(db, st, extension_id, pending=pending, **body.model_dump())
    pending.raise_if_any()
    return out


@router.get("/index")
def master_index(request: Request, doc_type: str | None = Query(None, max_length=40), svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.sop.index(db, st.principal, doc_type=doc_type)


@router.get("/index-reviews")
def index_reviews(request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.sop.index_reviews(db, st.principal)


@router.post("/index-reviews", status_code=201)
def open_index_review(request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.sop.open_index_review(db, st.principal)


@router.get("/index-reviews/{review_id}")
def index_review(review_id: uuid.UUID, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.sop.index_review(db, st.principal, review_id)


@router.post("/index-reviews/{review_id}/check")
def check_index(review_id: uuid.UUID, body: IndexCheck, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.sop.check_index(db, st.principal, review_id, **body.model_dump())


@router.post("/index-reviews/{review_id}/complete")
def complete_index_review(review_id: uuid.UUID, body: IndexDone, request: Request, svc: Services = Depends(services)):
    pending = Pending()
    with svc.auth.request(token(request)) as (db, st):
        out = svc.sop.complete_index_review(db, st, review_id, pending=pending, **body.model_dump())
    pending.raise_if_any()
    return out


# ---- specimen signatures ----------------------------------------------------------------------------------------------
@router.get("/specimens")
def specimens(request: Request, history: bool = False, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.sop.specimens(db, st.principal, history=history)


@router.post("/specimens", status_code=201)
def give_specimen(body: SpecimenIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.sop.give_specimen(db, st.principal, **body.model_dump())


@router.post("/specimens/{specimen_id}/verify")
def verify_specimen(specimen_id: uuid.UUID, body: VersionOnly, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.sop.verify_specimen(db, st.principal, specimen_id, body.row_version)


# ---- coverage --------------------------------------------------------------------------------------------------------------
@router.get("/coverage")
def coverage(request: Request, state: str | None = Query(None, max_length=30), department_id: uuid.UUID | None = None, site_id: uuid.UUID | None = None, search: str | None = Query(None, max_length=100),
             svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.sop.coverage(db, st.principal, state=state, department_id=department_id, site_id=site_id, search=search)


@router.get("/catalogue")
def catalogue(request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.sop.catalogue(db, st.principal)


@router.post("/coverage/adopt", status_code=201)
def adopt(body: AdoptIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.sop.adopt(db, st.principal, **body.model_dump())


@router.post("/coverage", status_code=201)
def add_requirement(body: RequirementIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.sop.add_requirement(db, st.principal, body.model_dump())


@router.patch("/coverage/{requirement_id}")
def update_requirement(requirement_id: uuid.UUID, body: RequirementEdit, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.sop.update_requirement(db, st.principal, requirement_id, body.model_dump())


# ---- standard forms -----------------------------------------------------------------------------------------------------------
@router.get("/forms")
def forms(request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.standard_forms.register(db, st.principal)


@router.get("/forms/{code}/records")
def form_records(code: str, request: Request, search: str | None = Query(None, max_length=100), svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.standard_forms.choices(db, st.principal, code, search)


@router.get("/forms/{code}/print")
def print_form(code: str, request: Request, record_id: uuid.UUID | None = None, period: str | None = Query(None, max_length=7), word: bool = False, empty: bool = False,
               svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        name, data = svc.standard_forms.print(db, st.principal, code, record_id=record_id, period=period, word=word, empty=empty)
        return sent(name, data)
