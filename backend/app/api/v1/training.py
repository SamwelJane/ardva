"""/api/v1/training and the logbook library: the Training and personnel module
and the standard logbooks of the Document management module."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response

from app.api import schemas as s
from app.api.deps import Services, services, token
from app.services.common import Pending

router = APIRouter(prefix="/api/v1", tags=["training"])


@router.get("/logbook-library")
def library(request: Request, category: str | None = None, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.logbooks.library(db, st.principal, category=category)


@router.post("/logbook-library/{library_id}/import", status_code=201)
def import_library(library_id: str, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.logbooks.import_from_library(db, st.principal, library_id)


@router.get("/training/mine")
def mine(request: Request, include_done: bool = False, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.training.mine(db, st.principal, include_done=include_done)


@router.get("/training/assignments/{assignment_id}")
def open_assignment(assignment_id: uuid.UUID, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.training.open(db, st.principal, assignment_id)


@router.post("/training/assignments/{assignment_id}/complete")
def complete(assignment_id: uuid.UUID, body: s.CompleteIn, request: Request, svc: Services = Depends(services)):
    pending = Pending()
    with svc.auth.request(token(request)) as (db, st):
        result = svc.training.complete(db, st, assignment_id, row_version=body.row_version, answers=body.answers,
                                       password=body.signature.password, code=body.signature.code, pending=pending)
    pending.raise_if_any()
    return result


@router.post("/training/assignments/{assignment_id}/cancel", status_code=204)
def cancel(assignment_id: uuid.UUID, body: s.CancelIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        svc.training.cancel(db, st.principal, assignment_id, row_version=body.row_version, reason=body.reason)
    return Response(status_code=204)


@router.post("/training/assignments", status_code=201)
def assign(body: s.ManualAssignIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return {"id": svc.training.assign_manual(db, st.principal, user_id=body.user_id, document_id=body.document_id,
                                                 due_date=body.due_date)}


@router.get("/training/curricula")
def curricula(request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.training.curricula(db, st.principal)


@router.post("/training/curricula", status_code=201)
def create_curriculum(body: s.CurriculumIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.training.create_curriculum(db, st.principal, **body.model_dump())


@router.post("/training/curricula/{curriculum_id}/links", status_code=201)
def add_link(curriculum_id: uuid.UUID, body: s.CurriculumLinkIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        if body.role_id:
            assigned = svc.training.add_role(db, st.principal, curriculum_id, body.role_id)
        elif body.document_id:
            assigned = svc.training.add_document(db, st.principal, curriculum_id, body.document_id)
        else:
            from app.domain.errors import Invalid
            raise Invalid("Give a role or a document.")
        return {"assigned": assigned}


@router.post("/training/curriculum-links/{link_id}/end", status_code=204)
def end_link(link_id: uuid.UUID, body: s.LinkEndIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        svc.training.remove_link(db, st.principal, link_id, kind=body.kind, reason=body.reason)
    return Response(status_code=204)


@router.get("/training/matrix")
def matrix(request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.training.matrix(db, st.principal)


@router.get("/document-versions/{version_id}/questions")
def questions(version_id: uuid.UUID, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.training.questions(db, st.principal, version_id)


@router.post("/document-versions/{version_id}/questions", status_code=201)
def add_question(version_id: uuid.UUID, body: s.QuestionIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return {"id": svc.training.add_question(db, st.principal, version_id, text=body.text, options=body.options,
                                                correct=body.correct)}


@router.post("/training/questions/{question_id}/retire", status_code=204)
def retire_question(question_id: uuid.UUID, body: s.ReasonIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        svc.training.retire_question(db, st.principal, question_id, reason=body.reason)
    return Response(status_code=204)
