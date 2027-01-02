"""/api/v1/auth: sign-in, the second factor, password change, who am I, sign-out."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response

from app.api import schemas as s
from app.api.deps import COOKIE_NAME, Services, clear_cookie, meta, services, set_cookie, token
from app.domain.errors import TooManyRequests
from app.security.ratelimit import RateLimit
from app.services.common import Pending

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])
ALL_STAGES = ("mfa", "mfa_enrol", "change_password", "done")


# Per address, company and account, on each process: a shift signing in together from one site address is not
# held up, while repeated guessing at one account is (accounts also lock after failed tries).
SIGN_IN_LIMIT = RateLimit(10, 60)


def _limit(request: Request, company: str, who: str) -> None:
    where = request.client.host if request.client else "unknown"
    if not SIGN_IN_LIMIT.allow(f"{where}:{company.strip().upper()}:{who.strip().lower()}"):
        raise TooManyRequests("Too many sign-in attempts for this account from here: wait a minute.")


@router.post("/sign-in", response_model=s.StageOut)
def sign_in(body: s.SignInIn, request: Request, response: Response, svc: Services = Depends(services)):
    _limit(request, body.company_code, body.username)
    result = svc.auth.sign_in(body.company_code, body.username, body.password, meta(request))
    set_cookie(response, svc.settings, COOKIE_NAME, result.token)
    return {"stage": result.stage}


@router.post("/badge-sign-in", response_model=s.StageOut)
def badge_sign_in(body: s.BadgeSignInIn, request: Request, response: Response, svc: Services = Depends(services)):
    _limit(request, body.company_code, "badge:" + body.badge[-4:])
    result = svc.auth.badge_sign_in(body.company_code, body.badge, body.pin, meta(request))
    set_cookie(response, svc.settings, COOKIE_NAME, result.token)
    return {"stage": result.stage}


@router.get("/me", response_model=s.MeOut)
def me(request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request), stages=ALL_STAGES) as (db, st):
        p = st.principal
        settings = db.must("get_settings")
        return {
            "stage": st.stage,
            "user": {"id": str(p.user_id), "username": p.username, "full_name": p.full_name},
            "tenant": {k: str(v) if k == "id" else v for k, v in db.must("current_tenant").items()},
            "permissions": sorted({g.permission for g in p.grants}),
            "modules": db.all("enabled_modules") if st.stage == "done" else [],
            "session_idle_minutes": settings["session_idle_minutes"],
            "signature_needs_code": settings["signature_second_factor"],
            "branding": svc.branding.theme(db) if st.stage == "done" else None,
        }


@router.post("/mfa/enrol/start", response_model=s.MfaEnrolOut)
def mfa_enrol_start(request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request), stages=("mfa_enrol",)) as (db, st):
        return svc.auth.start_mfa_enrolment(db, st)


@router.post("/mfa/enrol/confirm", response_model=s.StageOut)
def mfa_enrol_confirm(body: s.CodeIn, request: Request, svc: Services = Depends(services)):
    pending = Pending()
    with svc.auth.request(token(request), stages=("mfa_enrol",)) as (db, st):
        svc.auth.confirm_mfa_enrolment(db, st, body.code, pending)
    pending.raise_if_any()
    return _stage(request, svc)


@router.post("/mfa/verify", response_model=s.StageOut)
def mfa_verify(body: s.CodeIn, request: Request, svc: Services = Depends(services)):
    pending = Pending()
    with svc.auth.request(token(request), stages=("mfa",)) as (db, st):
        svc.auth.verify_mfa(db, st, body.code, pending)
    pending.raise_if_any()
    return _stage(request, svc)


@router.post("/password", response_model=s.StageOut)
def change_password(body: s.PasswordChangeIn, request: Request, svc: Services = Depends(services)):
    pending = Pending()
    with svc.auth.request(token(request), stages=("change_password", "done")) as (db, st):
        svc.auth.change_password(db, st, body.current_password, body.new_password, pending)
    pending.raise_if_any()
    return _stage(request, svc)


@router.post("/sign-out", status_code=204)
def sign_out(request: Request, response: Response, svc: Services = Depends(services)):
    with svc.auth.request(token(request), stages=ALL_STAGES) as (db, st):
        svc.auth.sign_out(db, st)
    clear_cookie(response, svc.settings, COOKIE_NAME)
    response.status_code = 204
    return response


def _stage(request: Request, svc: Services) -> dict:
    with svc.auth.request(token(request), stages=ALL_STAGES) as (_db, st):
        return {"stage": st.stage}
