"""The Ardva platform console: staff sign-in, companies, the module catalogue.

Connects as ardva_platform, which has no privilege on company records; the
only way it touches a company is core.provision_tenant (see db/sql/0004).
"""

from __future__ import annotations

import json
import re
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Iterator

from app.db.base import Context, Db, TxFactory
from app.domain.errors import Forbidden, Invalid, NotAuthenticated
from app.security import passwords, totp
from app.security.tokens import SecretBox, hash_token, new_session_token

from .common import Pending

PLATFORM_TOKEN_PREFIX = "00000000-0000-0000-0000-000000000000"


@dataclass(frozen=True)
class Staff:
    staff_id: uuid.UUID
    email: str
    full_name: str
    session_id: uuid.UUID
    mfa_verified: bool
    role: str = "consultant"
    must_change_password: bool = False


class PlatformService:
    def __init__(self, tx: TxFactory, box: SecretBox) -> None:
        self.tx = tx
        self.box = box

    def _event(self, db: Db, staff_id: uuid.UUID | None, actor: str, action: str, target: str | None,
               details: dict | None = None, *, tenant_id: uuid.UUID | None = None) -> None:
        db.run("platform_event", staff_id=staff_id, actor=actor, action=action, target=target, tenant_id=tenant_id,
               details=json.dumps(details or {}, default=str))

    def sign_in(self, email: str, password: str) -> tuple[str, bool]:
        """Returns (token, mfa_enabled). Staff must always pass the second factor."""
        result: tuple[str, bool] | None = None
        with self.tx(Context()) as db:
            s = db.one("staff_for_sign_in", email=(email or "").strip())
            if s is None:
                passwords.verify_password(password, passwords.DUMMY_HASH)
                self._event(db, None, f'Unknown "{(email or "")[:60]}"', "STAFF_SIGN_IN_FAILED", None)
            else:
                if s["status"] == "locked" and s["lock_expired"]:
                    db.run("staff_unlock_expired", staff_id=s["id"])
                    s["status"] = "active"
                if s["status"] != "active" or not passwords.verify_password(password, s["password_hash"]):
                    if s["status"] == "active":
                        db.scalar("staff_failed", staff_id=s["id"])
                    self._event(db, s["id"], s["full_name"], "STAFF_SIGN_IN_FAILED", None)
                else:
                    db.run("staff_ok", staff_id=s["id"])
                    token, digest = new_session_token(PLATFORM_TOKEN_PREFIX)
                    db.scalar("staff_create_session", staff_id=s["id"], token_hash=digest, mfa_verified=False)
                    self._event(db, s["id"], s["full_name"], "STAFF_SIGN_IN", None)
                    result = (token, bool(s["mfa_enabled"]))
        if result is None:
            raise NotAuthenticated("The e-mail or password is not correct.", code="sign_in_failed")
        return result

    @contextmanager
    def request(self, token: str | None, *, need_mfa: bool = True, own_password: bool = True) -> Iterator[tuple[Db, Staff]]:
        if not token:
            raise NotAuthenticated("Sign in to continue.")
        with self.tx(Context()) as db:
            s = db.one("staff_session", token_hash=hash_token(token))
            if s is None or s["expired"] or s["idle_expired"] or s["status"] != "active":
                if s is not None:
                    db.run("staff_revoke", session_id=s["id"])
                expired = True
            else:
                expired = False
                if need_mfa and not s["mfa_verified"]:
                    raise Forbidden("Enter your authenticator code first.", code="stage_mfa")
                if need_mfa and own_password and s["must_change_password"]:
                    raise Forbidden("Choose your own password first.", code="stage_password")
                db.run("staff_touch", session_id=s["id"])
                db.run("set_staff", staff_id=s["staff_id"])  # row level security and the history go by this
                yield db, Staff(s["staff_id"], s["email"], s["full_name"], s["id"], s["mfa_verified"], s["role"], s["must_change_password"])
        if expired:
            raise NotAuthenticated("Your session has ended. Sign in again.", code="session_expired")

    def verify_mfa(self, db: Db, staff: Staff, code: str, pending: Pending) -> None:
        row = db.must("staff_for_sign_in", email=staff.email)
        if not row["mfa_enabled"] or not row["mfa_secret_enc"]:
            pending.fail(Forbidden("Your authenticator is not set up. Ask the platform owner.", code="mfa_not_set_up"))
            return
        secret = self.box.open(row["mfa_secret_enc"], context=f"staff:{row['id']}")
        step = totp.verify(secret, code, last_step=row["mfa_last_step"])
        if step is None:
            db.scalar("staff_failed", staff_id=row["id"])
            self._event(db, row["id"], row["full_name"], "STAFF_MFA_FAILED", None)
            pending.fail(NotAuthenticated("The code is not correct.", code="mfa_failed"))
            return
        db.run("staff_set_mfa_step", staff_id=row["id"], step=step)
        db.run("staff_session_mfa", session_id=staff.session_id)
        self._event(db, row["id"], row["full_name"], "STAFF_MFA_VERIFIED", None)

    def sign_out(self, db: Db, staff: Staff) -> None:
        db.run("staff_revoke", session_id=staff.session_id)
        self._event(db, staff.staff_id, staff.full_name, "STAFF_SIGN_OUT", None)

    def tenants(self, db: Db, staff: Staff) -> list[dict]:
        return db.all("list_tenants")

    def catalogue(self, db: Db, staff: Staff) -> list[dict]:
        return db.all("list_catalogue")

    def provision(self, db: Db, staff: Staff, *, code: str, name: str, hosting: str, industry: str,
                  time_zone: str, is_demo: bool, admin_username: str, admin_full_name: str,
                  admin_email: str) -> dict:
        if staff.role not in ("super_admin", "operations"):
            raise Forbidden("Your role does not include setting up companies.", code="not_allowed")
        code = code.strip().upper()
        if not re.fullmatch(r"[A-Z0-9][A-Z0-9-]{1,19}", code):
            raise Invalid("The company code is 2 to 20 capital letters, digits or hyphens.", code="bad_code")
        if hosting not in {"cloud", "on_premise"} or industry not in {"pharma", "food"}:
            raise Invalid("Unknown hosting or industry.", code="bad_option")
        temporary = passwords.temporary_password()
        tenant_id = db.scalar("provision_tenant", code=code, name=name.strip(), hosting=hosting, industry=industry,
                              time_zone=time_zone, is_demo=is_demo, admin_username=admin_username.strip(),
                              admin_full_name=admin_full_name.strip(), admin_email=admin_email.strip(),
                              admin_password_hash=passwords.hash_password(temporary), staff_name=staff.full_name)
        self._event(db, staff.staff_id, staff.full_name, "TENANT_PROVISIONED", code,
                    {"tenant_id": tenant_id, "hosting": hosting, "industry": industry, "demo": is_demo}, tenant_id=tenant_id)
        # Given once to the staff member, who passes it to the company administrator
        # by a separate channel; the administrator must change it at first sign-in.
        return {"tenant_id": tenant_id, "admin_temporary_password": temporary}

    def set_status(self, db: Db, staff: Staff, tenant_id: uuid.UUID, *, status: str, row_version: int,
                   reason: str) -> dict:
        if staff.role not in ("super_admin", "operations"):
            raise Forbidden("Your role does not include this.", code="not_allowed")
        if status not in {"active", "suspended", "closed"}:
            raise Invalid("Unknown status.", code="bad_status")
        if len((reason or "").strip()) < 3:
            raise Invalid("Give a reason.", code="reason_required")
        new_version = db.scalar("set_tenant_status", tenant_id=tenant_id, status=status, row_version=row_version)
        if new_version is None:
            from app.domain.errors import StaleVersion
            raise StaleVersion("The company was changed by someone else. Reload and try again.")
        self._event(db, staff.staff_id, staff.full_name, "TENANT_STATUS_CHANGED", str(tenant_id),
                    {"status": status, "reason": reason.strip()}, tenant_id=tenant_id)
        return {"row_version": new_version}
