"""/api/v1/documents and /api/v1/logbooks: the Document management module."""

from __future__ import annotations

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request

from app.api import schemas as s
from app.api.deps import Services, services, token
from app.services.common import Pending

router = APIRouter(prefix="/api/v1", tags=["documents"])


# ---- documents -----------------------------------------------------------------
@router.get("/document-groups")
def groups(request: Request, svc: Services = Depends(services)):
    from app.domain.document_workflow import DOCUMENT_TYPES
    with svc.auth.request(token(request)):
        return {"groups": [{"code": "site", "name": "Site documents"},
                           {"code": "sop_bmr", "name": "SOPs and batch manufacturing records"},
                           {"code": "protocols", "name": "Protocols, specifications, work instructions and testing procedures"},
                           {"code": "records", "name": "Records and logbooks"}],
                "types": [{"code": k, "group": g, "prefix": p} for k, (g, p) in DOCUMENT_TYPES.items()]}


@router.get("/documents")
def list_documents(request: Request, group: str | None = None, search: str | None = None, due_only: bool = False,
                   state: Literal["effective", "in_progress", "overdue", "new", "retired", "draft", "in_review",
                                  "in_approval", "approved", "released"] | None = None,
                   doc_type: str | None = Query(None, max_length=40), department_id: uuid.UUID | None = None,
                   in_content: bool = False,
                   sort: Literal["number", "title", "department", "effective", "review", "changed"] = "number",
                   descending: bool = False,
                   limit: int = Query(100, ge=1, le=200), offset: int = Query(0, ge=0),
                   svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.documents.list(db, st.principal, group_code=group, search=search, due_only=due_only, state=state,
                                  doc_type=doc_type, department_id=department_id, in_content=in_content, sort=sort,
                                  descending=descending, limit=limit, offset=offset)


@router.get("/documents/summary")
def documents_summary(request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.documents.summary(db, st.principal)


@router.post("/documents", status_code=201)
def create_document(body: s.DocumentCreateIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.documents.create(db, st.principal, **body.model_dump())


@router.get("/documents/{document_id}")
def get_document(document_id: uuid.UUID, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.documents.get(db, st.principal, document_id)


@router.post("/documents/{document_id}/versions", status_code=201)
def new_version(document_id: uuid.UUID, body: s.NewVersionIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.documents.new_version(db, st.principal, document_id, **body.model_dump())


@router.get("/document-versions/{version_id}")
def get_version(version_id: uuid.UUID, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.documents.version(db, st.principal, version_id)


@router.patch("/document-versions/{version_id}")
def update_draft(version_id: uuid.UUID, body: s.DraftUpdateIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.documents.update_draft(db, st.principal, version_id, title=body.title, body=body.body,
                                          file_id=body.file_id, change_summary=body.change_summary,
                                          row_version=body.row_version, reason=body.reason, content=body.content,
                                          template_code=body.template_code, quality_change_id=body.quality_change_id)


@router.post("/document-versions/{version_id}/transition")
def transition(version_id: uuid.UUID, body: s.TransitionIn, request: Request, svc: Services = Depends(services)):
    pending = Pending()
    with svc.auth.request(token(request)) as (db, st):
        result = svc.documents.transition(
            db, st, version_id, body.action, row_version=body.row_version, comment=body.comment,
            password=body.signature.password if body.signature else None,
            code=body.signature.code if body.signature else None, effective_from=body.effective_from,
            pending=pending)
    pending.raise_if_any()
    return result


@router.post("/document-versions/{version_id}/copies", status_code=201)
def issue_copy(version_id: uuid.UUID, body: s.CopyIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.documents.issue_copy(db, st.principal, version_id, holder=body.holder, location=body.location)


@router.post("/controlled-copies/{copy_id}/retrieve", status_code=204)
def retrieve_copy(copy_id: uuid.UUID, body: s.CopyRetrieveIn, request: Request, svc: Services = Depends(services)):
    from fastapi.responses import Response
    with svc.auth.request(token(request)) as (db, st):
        svc.documents.retrieve_copy(db, st.principal, copy_id, lost=body.lost, row_version=body.row_version,
                                    reason=body.reason)
    return Response(status_code=204)


# ---- logbooks ------------------------------------------------------------------
@router.get("/logbook-templates")
def templates(request: Request, status: str | None = None, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.logbooks.templates(db, st.principal, status=status)


@router.post("/logbook-templates", status_code=201)
def create_template(body: s.TemplateCreateIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.logbooks.create_template(db, st.principal, **body.model_dump())


@router.post("/logbook-templates/{template_id}/new-version", status_code=201)
def new_template_version(template_id: uuid.UUID, request: Request, body: s.FormatVersionIn | None = None, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.logbooks.new_template_version(db, st.principal, template_id, **(body or s.FormatVersionIn()).model_dump())


@router.patch("/logbook-templates/{template_id}")
def update_template(template_id: uuid.UUID, body: s.TemplateUpdateIn, request: Request,
                    svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.logbooks.update_template(db, st.principal, template_id, **body.model_dump())


@router.post("/logbook-templates/{template_id}/approve")
def approve_template(template_id: uuid.UUID, body: s.SignedActionIn, request: Request,
                     svc: Services = Depends(services)):
    pending = Pending()
    with svc.auth.request(token(request)) as (db, st):
        result = svc.logbooks.approve_template(db, st, template_id, row_version=body.row_version, comment=body.comment,
                                               password=body.signature.password, code=body.signature.code,
                                               pending=pending)
    pending.raise_if_any()
    return result


@router.get("/logbooks")
def logbooks(request: Request, status: str | None = None, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.logbooks.logbooks(db, st.principal, status=status)


@router.post("/logbooks", status_code=201)
def open_logbook(body: s.LogbookOpenIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.logbooks.open(db, st.principal, **body.model_dump())


@router.get("/logbooks/{logbook_id}")
def get_logbook(logbook_id: uuid.UUID, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.logbooks.get(db, st.principal, logbook_id)


@router.post("/logbooks/{logbook_id}/close", status_code=204)
def close_logbook(logbook_id: uuid.UUID, body: s.CloseIn, request: Request, svc: Services = Depends(services)):
    from fastapi.responses import Response
    with svc.auth.request(token(request)) as (db, st):
        svc.logbooks.close(db, st.principal, logbook_id, row_version=body.row_version, reason=body.reason)
    return Response(status_code=204)


@router.post("/logbooks/{logbook_id}/entries", status_code=201)
def add_entry(logbook_id: uuid.UUID, body: s.EntryIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.logbooks.add_entry(db, st.principal, logbook_id, values=body.values, comment=body.comment,
                                      corrects_id=body.corrects_id, correction_reason=body.correction_reason)


@router.post("/logbook-entries/{entry_id}/verify")
def verify_entry(entry_id: uuid.UUID, body: s.SignedActionIn, request: Request, svc: Services = Depends(services)):
    pending = Pending()
    with svc.auth.request(token(request)) as (db, st):
        result = svc.logbooks.verify_entry(db, st, entry_id, row_version=body.row_version,
                                           password=body.signature.password, code=body.signature.code,
                                           pending=pending)
    pending.raise_if_any()
    return result


@router.get("/logbook-entries/awaiting-verification")
def awaiting(request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.logbooks.awaiting(db, st.principal)
