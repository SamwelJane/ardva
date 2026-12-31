"""/api/v1/deviations and /api/v1/capas: Quality management, first part."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response

from app.api import schemas as s
from app.api.deps import Services, services, token
from app.services.common import Pending
from app.services.quality import CATEGORIES, INVESTIGATION_DAYS, RC_CATEGORIES, RC_METHODS

router = APIRouter(prefix="/api/v1", tags=["quality"])


@router.get("/deviations/form")
def form() -> dict:
    """The choices on the deviation forms, so the screen and the rules match."""
    return {"categories": CATEGORIES, "investigation_days": INVESTIGATION_DAYS, "root_cause_methods": RC_METHODS,
            "root_cause_categories": RC_CATEGORIES}


@router.get("/deviations")
def deviations(request: Request, status: str | None = None, open_only: bool = False, search: str | None = None,
               svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.quality.deviations(db, st.principal, status=status, open_only=open_only, search=search)


@router.post("/deviations", status_code=201)
def report(body: s.DeviationIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.quality.report(db, st.principal, **body.model_dump())


@router.get("/deviations/{deviation_id}")
def get(deviation_id: uuid.UUID, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.quality.get(db, st.principal, deviation_id)


@router.post("/deviations/{deviation_id}/triage")
def triage(deviation_id: uuid.UUID, body: s.TriageIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.quality.triage(db, st.principal, deviation_id, **body.model_dump())


@router.post("/deviations/{deviation_id}/reassign", status_code=204)
def reassign(deviation_id: uuid.UUID, body: s.ReassignIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        svc.quality.reassign(db, st.principal, deviation_id, **body.model_dump())
    return Response(status_code=204)


@router.post("/deviations/{deviation_id}/cancel")
def cancel(deviation_id: uuid.UUID, body: s.SignedReasonIn, request: Request, svc: Services = Depends(services)):
    pending = Pending()
    with svc.auth.request(token(request)) as (db, st):
        out = svc.quality.cancel(db, st, deviation_id, row_version=body.row_version, reason=body.reason,
                                 password=body.signature.password, code=body.signature.code, pending=pending)
    pending.raise_if_any()
    return out


@router.put("/deviations/{deviation_id}/investigation")
def save_investigation(deviation_id: uuid.UUID, body: s.InvestigationIn, request: Request,
                       svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.quality.save_investigation(db, st.principal, deviation_id, **body.model_dump())


@router.post("/deviations/{deviation_id}/submit")
def submit(deviation_id: uuid.UUID, body: s.RowVersionIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.quality.submit(db, st.principal, deviation_id, row_version=body.row_version)


@router.post("/deviations/{deviation_id}/return", status_code=204)
def return_investigation(deviation_id: uuid.UUID, body: s.ReturnPageIn, request: Request,
                         svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        svc.quality.return_investigation(db, st.principal, deviation_id, row_version=body.row_version,
                                         reason=body.reason)
    return Response(status_code=204)


@router.post("/deviations/{deviation_id}/close")
def close(deviation_id: uuid.UUID, body: s.CloseDeviationIn, request: Request, svc: Services = Depends(services)):
    pending = Pending()
    with svc.auth.request(token(request)) as (db, st):
        out = svc.quality.close(db, st, deviation_id, row_version=body.row_version, comment=body.comment,
                                password=body.signature.password, code=body.signature.code, pending=pending)
    pending.raise_if_any()
    return out


@router.get("/capas")
def capas(request: Request, mine: bool = False, open_only: bool = True, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.quality.capas(db, st.principal, mine=mine, open_only=open_only)


@router.get("/capas/{capa_id}")
def capa(capa_id: uuid.UUID, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.quality.capa(db, st.principal, capa_id)


@router.post("/capas", status_code=201)
def create_capa(body: s.CapaIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.quality.create_capa(db, st.principal, **body.model_dump())


@router.post("/capas/{capa_id}/implement")
def implement(capa_id: uuid.UUID, body: s.ImplementIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.quality.implement(db, st.principal, capa_id, **body.model_dump())


@router.post("/capas/{capa_id}/replan", status_code=204)
def replan(capa_id: uuid.UUID, body: s.ReplanIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        svc.quality.replan(db, st.principal, capa_id, **body.model_dump())
    return Response(status_code=204)


@router.post("/capas/{capa_id}/cancel", status_code=204)
def cancel_capa(capa_id: uuid.UUID, body: s.ReturnPageIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        svc.quality.cancel_capa(db, st.principal, capa_id, row_version=body.row_version, reason=body.reason)
    return Response(status_code=204)


@router.post("/capas/{capa_id}/verify")
def verify(capa_id: uuid.UUID, body: s.VerifyCapaIn, request: Request, svc: Services = Depends(services)):
    pending = Pending()
    with svc.auth.request(token(request)) as (db, st):
        out = svc.quality.verify(db, st, capa_id, row_version=body.row_version, effective=body.effective,
                                 result=body.result, password=body.signature.password, code=body.signature.code,
                                 pending=pending)
    pending.raise_if_any()
    return out
