"""Single sign-on: leaving for the company's directory and coming back, linking an account, the settings.

The directory sends the browser to /sso/callback, a page of the web app, which posts the code and state here. So the
request is same-site: the strict cookies are sent, the client header is required, and errors show in the app."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Request, Response
from pydantic import Field

from app.api import schemas as s
from app.api.deps import COOKIE_NAME, Services, meta, services, set_cookie, token
from app.core.config import SSO_COOKIE_NAME
from app.domain.errors import TooManyRequests
from app.security.ratelimit import RateLimit
from app.services.common import Pending
from app.services.sso import FLOW_SECONDS

router = APIRouter(prefix="/api/v1", tags=["single sign-on"])
SSO_LIMIT = RateLimit(120, 60)  # per address and company: a whole shift may share one address
COOKIE_PATH = "/api/v1/auth/sso"


class StartIn(s.Model):
    company_code: str = Field(min_length=2, max_length=20)


class LinkIn(s.Model):
    password: str = Field(min_length=1, max_length=128)


class CompleteIn(s.Model):
    code: str = Field(min_length=1, max_length=4096)
    state: str = Field(min_length=1, max_length=200)


class ProviderIn(s.Model):
    issuer: str = Field(pattern=r"^https://[^\s/?#@]+(/[^\s?#]*)?$", max_length=500)
    client_id: str = Field(min_length=1, max_length=300)
    client_secret: str | None = Field(default=None, max_length=1000)
    trust_mfa: bool
    enabled: bool
    row_version: int = Field(ge=0)
    reason: str = s.Reason


def _limit(request: Request, what: str) -> None:
    where = request.client.host if request.client else "unknown"
    if not SSO_LIMIT.allow(f"{where}:{what}"):
        raise TooManyRequests("Too many sign-in attempts from here: wait a minute.")


def _leave(response: Response, svc: Services, url: str, flow: str) -> dict:
    response.set_cookie(SSO_COOKIE_NAME, flow, httponly=True, secure=svc.settings.cookie_secure, samesite="strict",
                        max_age=FLOW_SECONDS, path=COOKIE_PATH)
    return {"url": url}


@router.post("/auth/sso/start")
def start(body: StartIn, request: Request, response: Response, svc: Services = Depends(services)):
    _limit(request, body.company_code.upper())
    return _leave(response, svc, *svc.sso.start_sign_in(body.company_code))


@router.get("/auth/sso/link")
def link_status(request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.sso.link_status(db, st)


@router.post("/auth/sso/link")
def start_link(body: LinkIn, request: Request, response: Response, svc: Services = Depends(services)):
    pending = Pending()
    with svc.auth.request(token(request)) as (db, st):
        svc.sso.confirm_password(db, st, body.password, pending)
    pending.raise_if_any()
    return _leave(response, svc, *svc.sso.start_link(st))


@router.post("/auth/sso/complete")
def complete(body: CompleteIn, request: Request, response: Response, svc: Services = Depends(services)):
    _limit(request, "complete")
    result = svc.sso.complete(request.cookies.get(SSO_COOKIE_NAME), body.state, body.code, meta(request), token(request))
    response.delete_cookie(SSO_COOKIE_NAME, path=COOKIE_PATH, secure=svc.settings.cookie_secure, samesite="strict", httponly=True)
    if result.session is None:
        return {"stage": "done", "linked": True}
    set_cookie(response, svc.settings, COOKIE_NAME, result.session.token)
    return {"stage": result.session.stage, "linked": False}


@router.get("/settings/sso")
def get_provider(request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.sso.get(db, st.principal)


@router.put("/settings/sso")
def save_provider(body: ProviderIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.sso.save(db, st, issuer=body.issuer, client_id=body.client_id, client_secret=body.client_secret,
                            trust_mfa=body.trust_mfa, enabled=body.enabled, row_version=body.row_version, reason=body.reason)


@router.post("/users/{user_id}/sso/unlink", status_code=204)
def unlink(user_id: uuid.UUID, body: s.ReasonIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        svc.sso.unlink(db, st.principal, user_id, reason=body.reason)
    return Response(status_code=204)
