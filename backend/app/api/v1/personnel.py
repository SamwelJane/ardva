"""/api/v1/qualifications, /api/v1/visits and /api/v1/effectiveness-checks:
the personnel part of the Training and personnel module."""

from __future__ import annotations

import datetime as dt
import uuid

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response

from app.api import schemas as s
from app.api.deps import Services, services, token
from app.services.common import Pending
from app.services.personnel import AREAS, HEALTH_QUESTIONS

router = APIRouter(prefix="/api/v1", tags=["personnel"])


@router.get("/people-directory")
def directory(request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.personnel.directory(db, st.principal)


@router.get("/qualification-types")
def types(request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.personnel.qualification_types(db, st.principal)


@router.post("/qualification-types", status_code=201)
def create_type(body: s.QualificationTypeIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return {"id": svc.personnel.create_type(db, st.principal, **body.model_dump())}


@router.get("/qualifications")
def qualifications(request: Request, user_id: uuid.UUID | None = None, current_only: bool = True,
                   svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.personnel.qualifications(db, st.principal, user_id=user_id, current_only=current_only)


@router.get("/qualifications/mine")
def my_qualifications(request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.personnel.qualifications(db, st.principal, user_id=st.principal.user_id)


@router.post("/qualifications", status_code=201)
def qualify(body: s.QualifyIn, request: Request, svc: Services = Depends(services)):
    pending = Pending()
    with svc.auth.request(token(request)) as (db, st):
        result = svc.personnel.grant(db, st, user_id=body.user_id, type_id=body.type_id, evidence=body.evidence,
                                     password=body.signature.password, code=body.signature.code, pending=pending)
    pending.raise_if_any()
    return result


@router.post("/qualifications/{qualification_id}/revoke", status_code=204)
def revoke(qualification_id: uuid.UUID, body: s.RevokeIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        svc.personnel.revoke(db, st.principal, qualification_id, row_version=body.row_version, reason=body.reason)
    return Response(status_code=204)


@router.get("/visits/form")
def visit_form() -> dict:
    """The health questions and area choices, so the screen and the rule match."""
    return {"health_questions": HEALTH_QUESTIONS, "areas": AREAS}


@router.get("/visits")
def visits(request: Request, on_site: bool = True, date_from: dt.date | None = None, date_to: dt.date | None = None,
           svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.personnel.visits(db, st.principal, on_site=on_site, date_from=date_from, date_to=date_to)


@router.post("/visits", status_code=201)
def sign_in(body: s.VisitIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.personnel.sign_in_visitor(db, st.principal, **body.model_dump())


@router.post("/visits/{visit_id}/sign-out")
def sign_out(visit_id: uuid.UUID, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.personnel.sign_out_visitor(db, st.principal, visit_id)


@router.get("/effectiveness-checks")
def checks(request: Request, pending_only: bool = True, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.personnel.checks(db, st.principal, pending_only=pending_only)


@router.post("/effectiveness-checks/{check_id}")
def record(check_id: uuid.UUID, body: s.EffectivenessIn, request: Request, svc: Services = Depends(services)):
    pending = Pending()
    with svc.auth.request(token(request)) as (db, st):
        result = svc.personnel.record_check(db, st, check_id, effective=body.effective, observation=body.observation,
                                            row_version=body.row_version, password=body.signature.password,
                                            code=body.signature.code, pending=pending)
    pending.raise_if_any()
    return result
