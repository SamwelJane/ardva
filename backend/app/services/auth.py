"""Sign-in, sessions, the second factor, passwords and signature re-authentication.

21 CFR Part 11 §11.10(d), §11.300; EU GMP Annex 11 §12: unique accounts,
passwords that expire, lock-out after repeated failures, every attempt logged,
idle sessions ended, and a fresh password (and code, where the company asks
for it) for each signature.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Iterator

from app.core.config import Settings
from app.core.request_path import REQUEST_PATH
from app.db.base import Context, Db, TxFactory
from app.domain.errors import Forbidden, Invalid, NotAuthenticated, SignatureFailed
from app.domain.policy import Grant, Principal
from app.security import passwords, totp
from app.security.tokens import SecretBox, hash_token, new_session_token, tenant_of_token

from .common import AuthState, Pending, RequestMeta, log

GENERIC_FAILURE = "The company code, user name or password is not correct."
SYSTEM_ACTOR = "System (sign-in protection)"


@dataclass(frozen=True)
class SignInResult:
    token: str
    stage: str
    tenant_id: uuid.UUID
    user_id: uuid.UUID


def stage_for(*, mfa_needed: bool, mfa_verified: bool, mfa_enabled: bool, must_change: bool) -> str:
    """What the person must do next before they can work."""
    if mfa_needed and not mfa_verified:
        return "mfa" if mfa_enabled else "mfa_enrol"
    if must_change:
        return "change_password"
    return "done"


class AuthService:
    def __init__(self, tx: TxFactory, box: SecretBox, settings: Settings, reporting_tx: TxFactory | None = None) -> None:
        self.tx = tx
        self.box = box
        self.settings = settings
        self.reporting_tx = reporting_tx

    @contextmanager
    def reading(self, db: Db, state: AuthState) -> Iterator[Db]:
        """Where dashboards, KPI pages and reports read: the reporting store (read-only role, optionally a
        replica) when one is configured, otherwise the request's own transaction. Opened only after the
        session was checked on the primary; the same company and person are in context."""
        if self.reporting_tx is None:
            yield db
            return
        with self.reporting_tx(Context(tenant_id=state.tenant_id, user_id=state.principal.user_id)) as rdb:
            yield rdb

    # ---- helpers ----------------------------------------------------------
    def _context(self, tenant_id: uuid.UUID, user_id: uuid.UUID) -> str:
        return f"{tenant_id}:{user_id}"

    def badge_hash(self, tenant_id: uuid.UUID, badge: str) -> str:
        key = base64.b64decode(self.settings.badge_pepper)
        return hmac.new(key, f"{tenant_id}:{badge.strip()}".encode(), hashlib.sha256).hexdigest()

    def _count_failure(self, db: Db, user: dict, cause: str, restore_user: uuid.UUID | None) -> None:
        """Counts a failed attempt; locks the account at the company's threshold."""
        count = db.scalar("record_failed_attempt", user_id=user["id"])
        if count is not None and count >= user["lockout_threshold"]:
            db.set_actor(user_id=None, actor=SYSTEM_ACTOR)
            db.set_reason(f"Locked after {count} failed attempts ({cause})")
            if db.run("lock_user", user_id=user["id"], minutes=user["lockout_minutes"]):
                log(db, "ACCOUNT_LOCKED", table="core.app_user", record=user["id"],
                    details={"attempts": count, "cause": cause, "minutes": user["lockout_minutes"]})
            db.set_reason(None)
            db.set_actor(user_id=restore_user, actor=None if restore_user else SYSTEM_ACTOR)

    # ---- sign-in ----------------------------------------------------------
    def sign_in(self, company_code: str, username: str, password: str, meta: RequestMeta) -> SignInResult:
        with self.tx(Context()) as db:
            tenant_id = db.scalar("tenant_for_code", code=company_code or "")
        if tenant_id is None:
            passwords.verify_password(password, passwords.DUMMY_HASH)
            raise NotAuthenticated(GENERIC_FAILURE, code="sign_in_failed")

        result: SignInResult | None = None
        attempt = f'Sign-in attempt for "{(username or "")[:40]}"'
        with self.tx(Context(tenant_id=tenant_id, actor=attempt)) as db:
            user = db.one("user_for_sign_in", username=(username or "").strip())
            if user is None:
                passwords.verify_password(password, passwords.DUMMY_HASH)
                log(db, "SIGN_IN_FAILED", table="auth", details={**_meta(meta), "cause": "unknown_user"})
            else:
                if user["status"] == "locked" and user["lock_expired"]:
                    db.set_actor(user_id=None, actor=SYSTEM_ACTOR)
                    db.set_reason("Lock-out period ended")
                    db.run("end_expired_lock", user_id=user["id"])
                    db.set_reason(None)
                    user["status"] = "active"
                db.set_actor(user_id=user["id"], actor=None)
                if user["status"] != "active":
                    passwords.verify_password(password, passwords.DUMMY_HASH)
                    log(db, "SIGN_IN_REFUSED", table="auth", record=user["id"],
                        details={**_meta(meta), "cause": f"account_{user['status']}"})
                elif not passwords.verify_password(password, user["password_hash"]):
                    log(db, "SIGN_IN_FAILED", table="auth", record=user["id"],
                        details={**_meta(meta), "cause": "wrong_password"})
                    self._count_failure(db, user, "password", restore_user=user["id"])
                else:
                    db.run("sign_in_succeeded", user_id=user["id"])
                    mfa_needed = bool(user["mfa_required"] or user["mfa_enabled"])
                    token, digest = new_session_token(tenant_id)
                    db.scalar("create_session", user_id=user["id"], token_hash=digest, mfa_verified=not mfa_needed,
                              hours=self.settings.session_hours, ip=meta.ip, user_agent=(meta.user_agent or "")[:300])
                    log(db, "SIGN_IN", table="auth", record=user["id"], details=_meta(meta))
                    stage = stage_for(mfa_needed=mfa_needed, mfa_verified=not mfa_needed,
                                      mfa_enabled=user["mfa_enabled"],
                                      must_change=user["must_change_password"] or user["password_expired"])
                    result = SignInResult(token, stage, tenant_id, user["id"])
        if result is None:
            raise NotAuthenticated(GENERIC_FAILURE, code="sign_in_failed")
        return result

    def badge_sign_in(self, company_code: str, badge: str, pin: str, meta: RequestMeta) -> SignInResult:
        """Shared shop-floor tablets: badge (something you have) and PIN (something
        you know) together count as two factors."""
        with self.tx(Context()) as db:
            tenant_id = db.scalar("tenant_for_code", code=company_code or "")
        if tenant_id is None:
            raise NotAuthenticated("The badge or PIN is not correct.", code="sign_in_failed")
        result: SignInResult | None = None
        with self.tx(Context(tenant_id=tenant_id, actor="Badge sign-in attempt")) as db:
            user = db.one("user_for_badge", badge_hash=self.badge_hash(tenant_id, badge))
            if user is None or not user["pin_hash"]:
                passwords.verify_password(pin, passwords.DUMMY_HASH)
                log(db, "SIGN_IN_FAILED", table="auth", details={**_meta(meta), "cause": "unknown_badge"})
            else:
                if user["status"] == "locked" and user["lock_expired"]:
                    db.set_actor(user_id=None, actor=SYSTEM_ACTOR)
                    db.set_reason("Lock-out period ended")
                    db.run("end_expired_lock", user_id=user["id"])
                    db.set_reason(None)
                    user["status"] = "active"
                db.set_actor(user_id=user["id"], actor=None)
                if user["status"] != "active":
                    log(db, "SIGN_IN_REFUSED", table="auth", record=user["id"],
                        details={**_meta(meta), "cause": f"account_{user['status']}", "method": "badge"})
                elif not passwords.verify_password(pin, user["pin_hash"]):
                    log(db, "SIGN_IN_FAILED", table="auth", record=user["id"],
                        details={**_meta(meta), "cause": "wrong_pin"})
                    self._count_failure(db, user, "PIN", restore_user=user["id"])
                else:
                    db.run("sign_in_succeeded", user_id=user["id"])
                    token, digest = new_session_token(tenant_id)
                    db.scalar("create_session", user_id=user["id"], token_hash=digest, mfa_verified=True,
                              hours=self.settings.session_hours, ip=meta.ip, user_agent=(meta.user_agent or "")[:300])
                    log(db, "SIGN_IN", table="auth", record=user["id"], details={**_meta(meta), "method": "badge"})
                    result = SignInResult(token, "done", tenant_id, user["id"])
        if result is None:
            raise NotAuthenticated("The badge or PIN is not correct.", code="sign_in_failed")
        return result

    # ---- every request ----------------------------------------------------
    @contextmanager
    def request(self, token: str | None, *, stages: tuple[str, ...] = ("done",)) -> Iterator[tuple[Db, AuthState]]:
        """Opens the request transaction for a signed-in person. The transaction
        commits when the block ends without an error."""
        tenant_id = tenant_of_token(token) if token else None
        if tenant_id is None:
            raise NotAuthenticated("Sign in to continue.")
        ended: dict | None = None
        who: uuid.UUID | None = None
        try:
            with self.tx(Context(tenant_id=tenant_id)) as db:
                s = db.one("session_by_token", token_hash=hash_token(token or ""))
                if s is None:
                    raise NotAuthenticated("Sign in to continue.")
                if s["idle_expired"] or s["expired"] or s["status"] != "active":
                    ended = s
                else:
                    grants = frozenset(Grant(r["permission"], r["department_id"])
                                       for r in db.all("grants_for_user", user_id=s["user_id"]))
                    principal = Principal(user_id=s["user_id"], tenant_id=tenant_id, username=s["username"],
                                          full_name=s["full_name"], grants=grants, mfa_verified=s["mfa_verified"],
                                          session_id=s["id"])
                    db.set_actor(user_id=s["user_id"], actor=None)
                    who = s["user_id"]
                    db.run("touch_session", session_id=s["id"])
                    stage = stage_for(mfa_needed=bool(s["mfa_required"] or s["mfa_enabled"]),
                                      mfa_verified=s["mfa_verified"], mfa_enabled=s["mfa_enabled"],
                                      must_change=s["must_change_password"] or s["password_expired"])
                    if stage not in stages:
                        if stage == "done":
                            raise Forbidden("You have already completed this step.", code="stage_done")
                        raise Forbidden("Finish signing in first.", code=f"stage_{stage}", details={"stage": stage})
                    yield db, AuthState(principal, stage, s["id"], tenant_id, s["session_idle_minutes"])
                    return
        except Forbidden as refused:
            # The refused request rolls back; that it was refused is kept, in a transaction of its own.
            if who is not None and refused.code == "forbidden":
                with self.tx(Context(tenant_id=tenant_id, user_id=who)) as db:
                    log(db, "ACCESS_DENIED", table="access", record=None, details={
                        "request": REQUEST_PATH.get(), "permission": refused.details.get("permission"), "reason": refused.message[:300]})
            raise
        cause = "idle" if ended["idle_expired"] else "expired" if ended["expired"] else f"account_{ended['status']}"
        with self.tx(Context(tenant_id=tenant_id, user_id=ended["user_id"])) as db:
            if db.run("revoke_session", session_id=ended["id"]):
                log(db, "SESSION_ENDED", table="auth", record=ended["user_id"], details={"cause": cause})
        raise NotAuthenticated("Your session has ended. Sign in again.", code="session_expired")

    def sign_out(self, db: Db, state: AuthState) -> None:
        db.run("revoke_session", session_id=state.session_id)
        log(db, "SIGN_OUT", table="auth", record=state.principal.user_id)

    # ---- second factor ----------------------------------------------------
    def start_mfa_enrolment(self, db: Db, state: AuthState) -> dict:
        user = db.must("user_security", user_id=state.principal.user_id)
        if user["mfa_enabled"]:
            raise Invalid("An authenticator is already set up. Ask an administrator to reset it.",
                          code="mfa_already_set_up")
        secret = totp.new_secret()
        db.set_reason("Authenticator set-up started")
        db.run("set_mfa_secret", user_id=user["id"],
               secret=self.box.seal(secret, context=self._context(state.tenant_id, user["id"])))
        db.set_reason(None)
        return {"secret": secret,
                "uri": totp.provisioning_uri(secret, account=f"{user['username']}", issuer=self.settings.issuer)}

    def confirm_mfa_enrolment(self, db: Db, state: AuthState, code: str, pending: Pending) -> None:
        user = db.must("user_security", user_id=state.principal.user_id)
        if user["mfa_enabled"] or not user["mfa_secret_enc"]:
            pending.fail(Invalid("Start the authenticator set-up first.", code="mfa_not_started"))
            return
        secret = self.box.open(user["mfa_secret_enc"], context=self._context(state.tenant_id, user["id"]))
        step = totp.verify(secret, code, last_step=None)
        if step is None:
            log(db, "MFA_FAILED", table="auth", record=user["id"], details={"during": "set-up"})
            self._count_failure(db, user, "authenticator code", restore_user=user["id"])
            pending.fail(NotAuthenticated("The code is not correct. Check the time on your phone and try again.",
                                          code="mfa_failed"))
            return
        db.set_reason("Authenticator set up")
        db.run("enable_mfa", user_id=user["id"], step=step)
        db.set_reason(None)
        db.run("mark_session_mfa", session_id=state.session_id)
        log(db, "MFA_ENROLLED", table="auth", record=user["id"])

    def verify_mfa(self, db: Db, state: AuthState, code: str, pending: Pending) -> None:
        user = db.must("user_security", user_id=state.principal.user_id)
        if not user["mfa_enabled"]:
            pending.fail(Invalid("Set up your authenticator first.", code="mfa_not_set_up"))
            return
        secret = self.box.open(user["mfa_secret_enc"], context=self._context(state.tenant_id, user["id"]))
        step = totp.verify(secret, code, last_step=user["mfa_last_step"])
        if step is None:
            log(db, "MFA_FAILED", table="auth", record=user["id"], details={"during": "sign-in"})
            self._count_failure(db, user, "authenticator code", restore_user=user["id"])
            pending.fail(NotAuthenticated("The code is not correct.", code="mfa_failed"))
            return
        db.run("set_mfa_step", user_id=user["id"], step=step)
        db.run("mark_session_mfa", session_id=state.session_id)
        log(db, "MFA_VERIFIED", table="auth", record=user["id"])

    # ---- passwords --------------------------------------------------------
    def change_password(self, db: Db, state: AuthState, current: str, new: str, pending: Pending) -> None:
        user = db.must("user_security", user_id=state.principal.user_id)
        if not passwords.verify_password(current, user["password_hash"]):
            log(db, "PASSWORD_CHANGE_FAILED", table="auth", record=user["id"])
            self._count_failure(db, user, "password change", restore_user=user["id"])
            pending.fail(Invalid("Your current password is not correct.", code="wrong_password"))
            return
        recent = [r["password_hash"] for r in
                  db.all("recent_password_hashes", user_id=user["id"], n=max(int(user["password_history"]), 1))]
        problems = passwords.check_password_rules(new, min_length=user["password_min_length"],
                                                  username=user["username"], full_name=user["full_name"],
                                                  recent_hashes=[*recent, user["password_hash"]])
        if problems:
            pending.fail(Invalid("The new password does not meet the rules.", code="password_rules",
                                 details={"problems": [p.__dict__ for p in problems]}))
            return
        new_hash = passwords.hash_password(new)
        db.set_reason("Password changed by the user")
        db.run("set_password", user_id=user["id"], hash=new_hash, must_change=False)
        db.set_reason(None)
        db.run("add_password_history", user_id=user["id"], hash=new_hash)
        log(db, "PASSWORD_CHANGED", table="auth", record=user["id"])

    # ---- signatures -------------------------------------------------------
    def check_signature(self, db: Db, state: AuthState, password: str, code: str | None,
                        pending: Pending) -> str | None:
        """Re-authenticates for one signature. Returns the method used, or None
        (and a pending error) when the credentials are wrong; nothing is signed then."""
        user = db.must("user_security", user_id=state.principal.user_id)
        ok = passwords.verify_password(password or "", user["password_hash"])
        method = "password"
        if ok and user["signature_second_factor"]:
            if not user["mfa_enabled"]:
                ok = False
            else:
                secret = self.box.open(user["mfa_secret_enc"], context=self._context(state.tenant_id, user["id"]))
                step = totp.verify(secret, code or "", last_step=user["mfa_last_step"])
                if step is None:
                    ok = False
                else:
                    db.run("set_mfa_step", user_id=user["id"], step=step)
                    method = "password_totp"
        if not ok:
            log(db, "SIGNATURE_FAILED", table="auth", record=user["id"])
            self._count_failure(db, user, "signature", restore_user=user["id"])
            pending.fail(SignatureFailed("The password or code is not correct. Nothing was signed.",
                                         details={"code_required": bool(user["signature_second_factor"])}))
            return None
        return method


def _meta(meta: RequestMeta) -> dict:
    return {"ip": meta.ip, "user_agent": (meta.user_agent or "")[:200]}
