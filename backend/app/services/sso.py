"""Single sign-on with the company's directory (OpenID Connect).

A person signs in with their password once, links their directory account from their profile (which asks for the
password again), and can then sign in through the directory. Nothing is matched by e-mail or name. What is needed to
finish a sign-in (company, state, nonce, PKCE verifier) travels in a sealed cookie that only the starting browser has
and that expires after ten minutes. The directory is never called inside a database transaction.

Signatures are unchanged: each still needs the person's own password (21 CFR 11.200(a)), so everyone keeps one.
"""

from __future__ import annotations

import json
import logging
import secrets
import time
import uuid
from dataclasses import dataclass

from cryptography.exceptions import InvalidTag

from app.core.config import Settings
from app.db.base import Context, Db, TxFactory
from app.domain.errors import Conflict, DomainError, Invalid, NotAuthenticated, NotFound
from app.domain.policy import Principal, require
from app.security import passwords
from app.security.oidc import Challenge, OidcClient, OidcError
from app.security.tokens import SecretBox, new_session_token

from .auth import SYSTEM_ACTOR, AuthService, SignInResult, stage_for
from .common import AuthState, Pending, RequestMeta, log, need_reason, updated

logger = logging.getLogger("ardva.sso")
FLOW_SECONDS = 600
FLOW_CONTEXT = "sso-flow"
NOT_OFFERED = "Your company has not set up this way of signing in. Use your user name and password."
FAILED = "Signing in with your company account did not work. Try again, or use your user name and password."


class DirectoryUnavailable(DomainError):
    status = 502
    code = "sso_unavailable"


@dataclass(frozen=True)
class SsoResult:
    session: SignInResult | None  # None when an account was linked


class SsoService:
    def __init__(self, tx: TxFactory, box: SecretBox, settings: Settings, auth: AuthService,
                 client: OidcClient | None = None) -> None:
        self.tx = tx
        self.box = box
        self.settings = settings
        self.auth = auth
        self.client = client or OidcClient()

    @property
    def redirect_uri(self) -> str:
        return self.settings.public_url.rstrip("/") + "/sso/callback"

    # ---- company settings ---------------------------------------------------
    def get(self, db: Db, p: Principal) -> dict:
        require(p, "settings.manage")
        row = db.one("sso_provider") or {"issuer": "", "client_id": "", "client_secret_enc": None, "trust_mfa": False,
                                         "enabled": False, "row_version": 0}
        secret = row.pop("client_secret_enc")
        return {**row, "has_secret": bool(secret), "redirect_uri": self.redirect_uri if self.settings.public_url else ""}

    def save(self, db: Db, st: AuthState, *, issuer: str, client_id: str, client_secret: str | None, trust_mfa: bool,
             enabled: bool, row_version: int, reason: str) -> dict:
        """An empty client_secret keeps the stored one, unless the issuer or client changes: a secret is only ever
        sent to the directory it was entered for."""
        require(st.principal, "settings.manage")
        if enabled and not self.settings.public_url:
            raise Invalid("This installation has no public address set (ARDVA_PUBLIC_URL), so a directory cannot send "
                          "people back to it.", code="sso_no_public_url")
        current = db.one("sso_provider")
        sealed = None
        if client_secret:
            sealed = self.box.seal(client_secret, context=f"{st.tenant_id}:sso")
        elif current and (current["issuer"], current["client_id"]) == (issuer, client_id):
            sealed = current["client_secret_enc"]
        values = {"issuer": issuer, "client_id": client_id, "client_secret_enc": sealed, "trust_mfa": trust_mfa,
                  "enabled": enabled}
        db.set_reason(need_reason(reason))
        if current is None:
            return db.must("create_sso_provider", **values)
        return updated(db, db.one("update_sso_provider", row_version=row_version, **values), exists_query="sso_provider")

    # ---- a person's link ------------------------------------------------------
    def link_status(self, db: Db, st: AuthState) -> dict:
        provider = db.one("sso_provider")
        link = db.one("sso_link", user_id=st.principal.user_id)
        return {"offered": bool(provider and provider["enabled"]), "issuer": provider["issuer"] if provider else None,
                "linked": bool(link and provider and link["issuer"] == provider["issuer"]),
                "linked_at": link["linked_at"] if link else None}

    def unlink(self, db: Db, p: Principal, user_id: uuid.UUID, *, reason: str) -> None:
        require(p, "users.manage")
        db.set_reason(need_reason(reason))
        if db.one("end_sso_link", user_id=user_id) is None:
            raise NotFound("This person has no linked company account.")
        db.run("revoke_user_sessions", user_id=user_id)

    # ---- leaving for the directory ----------------------------------------------
    def _provider(self, tenant_id: uuid.UUID) -> dict:
        with self.tx(Context(tenant_id=tenant_id, actor="Single sign-on")) as db:
            row = db.one("sso_provider")
        if row is None or not row["enabled"] or not self.settings.public_url:
            raise Invalid(NOT_OFFERED, code="sso_not_offered")
        return row

    def _leave(self, tenant_id: uuid.UUID, user_id: uuid.UUID | None) -> tuple[str, str]:
        provider, challenge = self._provider(tenant_id), Challenge.new()
        try:
            url = self.client.authorization_url(provider["issuer"], provider["client_id"], self.redirect_uri, challenge)
        except OidcError as exc:
            logger.warning("single sign-on for company %s: %s", tenant_id, exc)
            raise DirectoryUnavailable("Your company's directory cannot be reached. Try again later, or use your "
                                       "user name and password.") from exc
        flow = self.box.seal(json.dumps({"t": str(tenant_id), "u": str(user_id) if user_id else None,
                                         "s": challenge.state, "n": challenge.nonce, "v": challenge.verifier,
                                         "x": int(time.time()) + FLOW_SECONDS}), context=FLOW_CONTEXT)
        return url, flow

    def start_sign_in(self, company_code: str) -> tuple[str, str]:
        with self.tx(Context()) as db:
            tenant_id = db.scalar("tenant_for_code", code=company_code or "")
        if tenant_id is None:  # the same answer as a company without single sign-on
            raise Invalid(NOT_OFFERED, code="sso_not_offered")
        return self._leave(tenant_id, None)

    def confirm_password(self, db: Db, st: AuthState, password: str, pending: Pending) -> None:
        """Linking adds a way into the account, so it asks for the password again."""
        user = db.must("user_security", user_id=st.principal.user_id)
        if not passwords.verify_password(password, user["password_hash"]):
            log(db, "SSO_LINK_FAILED", table="auth", record=user["id"], details={"cause": "wrong_password"})
            self.auth._count_failure(db, user, "linking a company account", restore_user=user["id"])
            pending.fail(Invalid("Your password is not correct.", code="wrong_password"))
        elif db.one("sso_link", user_id=user["id"]) is not None:
            pending.fail(Conflict("A company account is already linked. Ask an administrator to unlink it first.",
                                  code="sso_already_linked"))

    def start_link(self, st: AuthState) -> tuple[str, str]:
        return self._leave(st.tenant_id, st.principal.user_id)

    # ---- coming back ------------------------------------------------------------
    def _open_flow(self, flow: str | None, state: str) -> dict:
        try:
            data = json.loads(self.box.open(flow or "", context=FLOW_CONTEXT))
        except (ValueError, InvalidTag) as exc:
            raise NotAuthenticated(FAILED, code="sign_in_failed") from exc
        if data["x"] < time.time() or not secrets.compare_digest(data["s"].encode(), state.encode()):
            raise NotAuthenticated(FAILED, code="sign_in_failed")
        return data

    def complete(self, flow: str | None, state: str, code: str, meta: RequestMeta, session_token: str | None) -> SsoResult:
        data = self._open_flow(flow, state)
        tenant_id = uuid.UUID(data["t"])
        provider = self._provider(tenant_id)
        sealed = provider["client_secret_enc"]
        try:
            who = self.client.exchange(
                provider["issuer"], provider["client_id"],
                self.box.open(sealed, context=f"{tenant_id}:sso") if sealed else None, self.redirect_uri, code,
                Challenge(data["s"], data["n"], data["v"]))
        except OidcError as exc:
            logger.warning("single sign-on for company %s: %s", tenant_id, exc)
            with self.tx(Context(tenant_id=tenant_id, actor="Single sign-on")) as db:
                log(db, "SIGN_IN_FAILED", table="auth", details={**_meta(meta), "cause": "directory_answer_refused"})
            raise NotAuthenticated(FAILED, code="sign_in_failed") from exc
        if data["u"]:
            self._link(uuid.UUID(data["u"]), who.issuer, who.subject, session_token)
            return SsoResult(None)
        return SsoResult(self._sign_in(tenant_id, provider, who.issuer, who.subject, who.second_factor, meta))

    def _link(self, user_id: uuid.UUID, issuer: str, subject: str, session_token: str | None) -> None:
        try:
            with self.auth.request(session_token) as (db, st):
                if st.principal.user_id != user_id:
                    raise NotAuthenticated(FAILED, code="sign_in_failed")
                db.must("create_sso_link", user_id=user_id, issuer=issuer, subject=subject)
                log(db, "SSO_LINKED", table="auth", record=user_id, details={"issuer": issuer})
        except Conflict as exc:
            raise Conflict("This company account, or yours here, is already linked.", code="sso_already_linked") from exc

    def _sign_in(self, tenant_id: uuid.UUID, provider: dict, issuer: str, subject: str, second_factor: bool,
                 meta: RequestMeta) -> SignInResult:
        details = {**_meta(meta), "method": "sso"}
        result: SignInResult | None = None
        cause = "not_linked"
        with self.tx(Context(tenant_id=tenant_id, actor="Single sign-on")) as db:
            user = db.one("user_for_sso", issuer=issuer, subject=subject)
            if user is None:
                log(db, "SIGN_IN_FAILED", table="auth", details={**details, "cause": cause})
            else:
                if user["status"] == "locked" and user["lock_expired"]:
                    db.set_actor(user_id=None, actor=SYSTEM_ACTOR)
                    db.set_reason("Lock-out period ended")
                    db.run("end_expired_lock", user_id=user["id"])
                    db.set_reason(None)
                    user["status"] = "active"
                db.set_actor(user_id=user["id"], actor=None)
                if user["status"] != "active":
                    cause = f"account_{user['status']}"
                    log(db, "SIGN_IN_REFUSED", table="auth", record=user["id"], details={**details, "cause": cause})
                else:
                    verified = provider["trust_mfa"] and second_factor
                    needed = bool(user["mfa_required"] or user["mfa_enabled"])
                    db.run("sign_in_succeeded", user_id=user["id"])
                    token, digest = new_session_token(tenant_id)
                    db.scalar("create_session", user_id=user["id"], token_hash=digest, mfa_verified=verified or not needed,
                              hours=self.settings.session_hours, ip=meta.ip, user_agent=(meta.user_agent or "")[:300])
                    log(db, "SIGN_IN", table="auth", record=user["id"], details={**details, "directory_mfa": verified})
                    result = SignInResult(token, stage_for(
                        mfa_needed=needed, mfa_verified=verified or not needed, mfa_enabled=user["mfa_enabled"],
                        must_change=user["must_change_password"] or user["password_expired"]), tenant_id, user["id"])
        if result is None:
            if cause == "not_linked":
                raise NotAuthenticated("This company account is not linked to a person here. Sign in with your user name "
                                       "and password, then link it under Company account.", code="sign_in_failed")
            raise NotAuthenticated(FAILED, code="sign_in_failed")
        return result


def _meta(meta: RequestMeta) -> dict:
    return {"ip": meta.ip, "user_agent": (meta.user_agent or "")[:200]}
