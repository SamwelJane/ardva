"""/api/v1: document PDF and Word output, the company document layout,
training certificates and the 'waiting for you' list."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response

from app.api import schemas as s
from app.api.deps import Services, services, token

router = APIRouter(prefix="/api/v1", tags=["output"])


def _file(name: str, data: bytes, media: str) -> Response:
    return Response(data, media_type=media, headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/tasks")
def tasks(request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.tasks.for_user(db, st.principal)


@router.get("/document-layout")
def get_layout(request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.output.get_layout(db, st.principal)


@router.patch("/document-layout")
def update_layout(body: s.LayoutIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.output.update_layout(db, st.principal, **body.model_dump())


@router.get("/document-versions/{version_id}/pdf")
def version_pdf(version_id: uuid.UUID, request: Request, copy_id: uuid.UUID | None = None,
                svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        name, data = svc.output.version_pdf(db, st.principal, version_id, copy_id=copy_id)
    return _file(name, data, "application/pdf")


@router.get("/document-versions/{version_id}/docx")
def version_docx(version_id: uuid.UUID, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        name, data = svc.output.version_docx(db, st.principal, version_id)
    return _file(name, data, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")


@router.get("/training/enrolments/{enrolment_id}/certificate")
def course_certificate(enrolment_id: uuid.UUID, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        name, data = svc.output.course_certificate(db, st.principal, enrolment_id)
    return _file(name, data, "application/pdf")


@router.get("/training/assignments/{assignment_id}/certificate")
def certificate(assignment_id: uuid.UUID, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        name, data = svc.output.certificate(db, st.principal, assignment_id)
    return _file(name, data, "application/pdf")
