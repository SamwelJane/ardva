"""/platform/v1: the Ardva platform console. Separate cookie, separate database
role; configuration only, never company records."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Request, Response

from app.api import schemas as s
from app.api.deps import PLATFORM_COOKIE_NAME, Services, clear_cookie, platform_token, services, set_cookie
from app.services.common import Pending

router = APIRouter(prefix="/platform/v1", tags=["platform"])


@router.post("/sign-in")
def sign_in(body: s.StaffSignInIn, response: Response, svc: Services = Depends(services)):
    token, mfa_enabled = svc.platform.sign_in(body.email, body.password)
    set_cookie(response, svc.settings, PLATFORM_COOKIE_NAME, token)
    return {"stage": "mfa" if mfa_enabled else "mfa_not_set_up"}


@router.post("/mfa")
def verify_mfa(body: s.CodeIn, request: Request, svc: Services = Depends(services)):
    pending = Pending()
    with svc.platform.request(platform_token(request), need_mfa=False) as (db, staff):
        svc.platform.verify_mfa(db, staff, body.code, pending)
    pending.raise_if_any()
    return {"stage": "done"}


@router.post("/sign-out", status_code=204)
def sign_out(request: Request, response: Response, svc: Services = Depends(services)):
    with svc.platform.request(platform_token(request), need_mfa=False) as (db, staff):
        svc.platform.sign_out(db, staff)
    clear_cookie(response, svc.settings, PLATFORM_COOKIE_NAME)
    response.status_code = 204
    return response


@router.get("/me")
def me(request: Request, svc: Services = Depends(services)):
    with svc.platform.request(platform_token(request), own_password=False) as (_db, staff):
        return {"id": staff.staff_id, "email": staff.email, "full_name": staff.full_name, "role": staff.role, "must_change_password": staff.must_change_password}


@router.get("/tenants")
def tenants(request: Request, svc: Services = Depends(services)):
    with svc.platform.request(platform_token(request)) as (db, staff):
        return svc.platform.tenants(db, staff)


@router.post("/tenants", status_code=201)
def provision(body: s.ProvisionIn, request: Request, svc: Services = Depends(services)):
    with svc.platform.request(platform_token(request)) as (db, staff):
        return svc.platform.provision(db, staff, **body.model_dump(mode="python"))


@router.post("/tenants/{tenant_id}/status")
def set_status(tenant_id: uuid.UUID, body: s.TenantStatusIn, request: Request, svc: Services = Depends(services)):
    with svc.platform.request(platform_token(request)) as (db, staff):
        return svc.platform.set_status(db, staff, tenant_id, status=body.status, row_version=body.row_version,
                                       reason=body.reason)


@router.get("/modules")
def catalogue(request: Request, svc: Services = Depends(services)):
    with svc.platform.request(platform_token(request)) as (db, staff):
        return svc.platform.catalogue(db, staff)
