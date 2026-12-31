"""/api/v1/logbooks/{id}/paper-pages and /api/v1/paper-pages: pages of paper
logbooks, from scan to checked entries."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi.responses import Response

from app.api import schemas as s
from app.api.deps import Services, services, token
from app.services.common import Pending

router = APIRouter(prefix="/api/v1", tags=["paper logbooks"])


@router.get("/logbooks/{logbook_id}/paper-pages")
def pages(logbook_id: uuid.UUID, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.paper.pages(db, st.principal, logbook_id)


@router.post("/logbooks/{logbook_id}/paper-pages", status_code=201)
async def upload(logbook_id: uuid.UUID, request: Request, file: UploadFile = File(...), page_no: int = Form(...),
                 book_ref: str = Form(""), svc: Services = Depends(services)):
    data = await file.read(svc.settings.max_upload_bytes + 1)
    with svc.auth.request(token(request)) as (db, st):
        return svc.paper.upload(db, st, logbook_id, book_ref=book_ref, page_no=page_no, data=data,
                                name=file.filename or f"page-{page_no}", content_type=file.content_type or "")


@router.get("/paper-pages/{page_id}")
def get_page(page_id: uuid.UUID, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.paper.get(db, st.principal, page_id)


@router.get("/paper-pages/{page_id}/image")
def image(page_id: uuid.UUID, request: Request, svc: Services = Depends(services)):
    """The page image, shown beside the entries. Its checksum is checked on every read."""
    pending = Pending()
    with svc.auth.request(token(request)) as (db, st):
        page = svc.paper.get(db, st.principal, page_id)["page"]
        meta, data = svc.files.download(db, st, page["file_id"], pending)
    pending.raise_if_any()
    return Response(data, media_type=meta["content_type"], headers={
        "Content-Disposition": "inline", "X-Content-SHA256": meta["sha256"], "Cache-Control": "private, no-store"})


@router.post("/paper-pages/{page_id}/lines", status_code=201)
def transcribe(page_id: uuid.UUID, body: s.PaperLineIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.paper.transcribe(db, st.principal, page_id, **body.model_dump())


@router.post("/paper-pages/{page_id}/hand-over", status_code=204)
def hand_over(page_id: uuid.UUID, body: s.HandOverIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        svc.paper.hand_over(db, st.principal, page_id, row_version=body.row_version, blank=body.blank)
    return Response(status_code=204)


@router.post("/paper-pages/{page_id}/return", status_code=204)
def return_page(page_id: uuid.UUID, body: s.ReturnPageIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        svc.paper.return_page(db, st.principal, page_id, row_version=body.row_version, reason=body.reason)
    return Response(status_code=204)


@router.post("/paper-pages/{page_id}/check")
def check(page_id: uuid.UUID, body: s.CheckPageIn, request: Request, svc: Services = Depends(services)):
    pending = Pending()
    with svc.auth.request(token(request)) as (db, st):
        result = svc.paper.check(db, st, page_id, row_version=body.row_version, password=body.signature.password,
                                 code=body.signature.code, pending=pending)
    pending.raise_if_any()
    return result
