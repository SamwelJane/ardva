"""Company administration: people, roles, sites and departments, security
settings, module switches (signed), numbering, Ardva support access, signatures."""

from __future__ import annotations

import datetime as dt
import uuid
from typing import Any, List

from app.db.base import Db
from app.domain import numbering as numbering_rules
from app.domain import signatures as sig
from app.domain.errors import Forbidden, Invalid, NotFound
from app.domain.policy import Principal, can, require
from app.security import passwords

from .auth import AuthService
from .common import AuthState, Pending, log, need_reason, updated

MAX_PAGE = 200


def _page(limit: int, offset: int) -> tuple[int, int]:
    return max(1, min(int(limit), MAX_PAGE)), max(0, int(offset))


# ---------------------------------------------------------------------------
class UserService:
    def __init__(self) -> None:
        # Called with (db, user_id) after a role is added (training assignments).
        self.on_role_added: list = []

    def list(self, db: Db, p: Principal, *, search: str | None = None, status: str | None = None,
             limit: int = 50, offset: int = 0) -> List[dict]:
        require(p, "users.read")
        limit, offset = _page(limit, offset)
        return db.all("list_users", search=(search or "").strip() or None, status=status, limit=limit, offset=offset)

    def create(self, db: Db, p: Principal, *, username: str, full_name: str, email: str | None,
               job_title: str | None, department_id: uuid.UUID | None, role_ids: List[uuid.UUID]) -> dict:
        require(p, "users.manage")
        temporary = passwords.temporary_password()
        hashed = passwords.hash_password(temporary)
        row = db.must("create_user", username=username.strip(), full_name=full_name.strip(), email=email,
                     job_title=job_title, department_id=department_id, password_hash=hashed)
        db.run("add_password_history", user_id=row["id"], hash=hashed)
        staff = db.one("role_by_code", code="staff")
        for role_id in {*(role_ids or []), *( [staff["id"]] if staff else [])}:
            db.scalar("assign_role", user_id=row["id"], role_id=role_id, department_id=None,
                      valid_from=dt.date.today(), valid_to=None)
        for hook in self.on_role_added:
            hook(db, row["id"])
        # The temporary password is shown once to the administrator and never stored in clear.
        return {"id": row["id"], "temporary_password": temporary}

    def update(self, db: Db, p: Principal, user_id: uuid.UUID, *, full_name: str, email: str | None,
               job_title: str | None, department_id: uuid.UUID | None, row_version: int, reason: str) -> dict:
        require(p, "users.manage")
        db.set_reason(need_reason(reason))
        result = db.one("update_user", user_id=user_id, full_name=full_name.strip(), email=email,
                        job_title=job_title, department_id=department_id, row_version=row_version)
        return updated(db, result, exists_query="get_user", user_id=user_id)

    def set_mobile(self, db: Db, p: Principal, user_id: uuid.UUID, *, mobile: str | None, reason: str) -> dict:
        """The mobile number SMS notifications go to, written in full with the country code (+254...)."""
        require(p, "users.manage")
        clean = (mobile or "").replace(" ", "") or None
        if clean is not None and not (clean.startswith("+") and clean[1:].isdigit() and 8 <= len(clean) - 1 <= 15):
            raise Invalid("Write the mobile number in full with the country code, e.g. +254700000000.", code="bad_mobile",
                          details={"fields": {"mobile": "With the country code."}})
        db.set_reason(need_reason(reason))
        result = db.one("set_user_mobile", user_id=user_id, mobile=clean)
        db.set_reason(None)
        if result is None:
            raise NotFound("The person was not found.")
        return result

    def set_status(self, db: Db, p: Principal, user_id: uuid.UUID, *, status: str, row_version: int,
                   reason: str) -> dict:
        require(p, "users.manage")
        if status not in {"active", "disabled"}:
            raise Invalid("Status must be active or disabled.", code="bad_status")
        if user_id == p.user_id:
            raise Forbidden("You cannot change the status of your own account.", code="own_account")
        db.set_reason(need_reason(reason))
        result = updated(db, db.one("set_user_status", user_id=user_id, status=status, row_version=row_version),
                         exists_query="get_user", user_id=user_id)
        if status != "active":
            db.run("revoke_user_sessions", user_id=user_id)
        return result

    def reset_password(self, db: Db, p: Principal, user_id: uuid.UUID, *, reason: str) -> dict:
        require(p, "users.manage")
        if user_id == p.user_id:
            raise Forbidden("Change your own password from your profile.", code="own_account")
        if db.one("get_user", user_id=user_id) is None:
            raise NotFound("The person was not found.")
        temporary = passwords.temporary_password()
        hashed = passwords.hash_password(temporary)
        db.set_reason(need_reason(reason))
        db.run("set_password", user_id=user_id, hash=hashed, must_change=True)
        db.run("add_password_history", user_id=user_id, hash=hashed)
        db.run("revoke_user_sessions", user_id=user_id)
        log(db, "PASSWORD_RESET", table="core.app_user", record=user_id, reason=reason)
        return {"temporary_password": temporary}

    def reset_mfa(self, db: Db, p: Principal, user_id: uuid.UUID, *, reason: str) -> None:
        require(p, "users.manage")
        if user_id == p.user_id:
            raise Forbidden("Ask another administrator to reset your authenticator.", code="own_account")
        if db.one("get_user", user_id=user_id) is None:
            raise NotFound("The person was not found.")
        db.set_reason(need_reason(reason))
        db.run("set_mfa_secret", user_id=user_id, secret=None)
        db.run("revoke_user_sessions", user_id=user_id)

    def set_badge(self, db: Db, p: Principal, auth: AuthService, user_id: uuid.UUID, *, badge: str, pin: str,
                  reason: str) -> None:
        require(p, "users.manage")
        if not (pin.isdigit() and 4 <= len(pin) <= 8) or len(set(pin)) < 2:
            raise Invalid("The PIN must be 4 to 8 digits and not all the same.", code="bad_pin")
        if len(badge.strip()) < 4:
            raise Invalid("Scan or type the badge number.", code="bad_badge")
        db.set_reason(need_reason(reason))
        if db.one("set_badge", user_id=user_id, badge_hash=auth.badge_hash(p.tenant_id, badge),
                  pin_hash=passwords.hash_password(pin)) is None:
            raise NotFound("The person was not found.")

    def assign_role(self, db: Db, p: Principal, user_id: uuid.UUID, *, role_id: uuid.UUID,
                    department_id: uuid.UUID | None, valid_from: dt.date | None, valid_to: dt.date | None) -> uuid.UUID:
        require(p, "users.manage")
        if user_id == p.user_id:
            raise Forbidden("You cannot change your own roles. Ask another administrator.", code="own_account")
        made = db.scalar("assign_role", user_id=user_id, role_id=role_id, department_id=department_id,
                         valid_from=valid_from or dt.date.today(), valid_to=valid_to)
        for hook in self.on_role_added:
            hook(db, user_id)
        return made

    def end_assignment(self, db: Db, p: Principal, assignment_id: uuid.UUID, *, reason: str) -> None:
        require(p, "users.manage")
        current = db.one("get_assignment", assignment_id=assignment_id)
        if current is None or not current["active"]:
            raise NotFound("The role assignment was not found.")
        if current["user_id"] == p.user_id:
            raise Forbidden("You cannot change your own roles. Ask another administrator.", code="own_account")
        db.set_reason(need_reason(reason))
        db.scalar("end_assignment", assignment_id=assignment_id)


# ---------------------------------------------------------------------------
class RoleService:
    def list(self, db: Db, p: Principal) -> List[dict]:
        require(p, "users.read")
        return db.all("list_roles")

    def permissions(self, db: Db, p: Principal) -> List[dict]:
        """The foundation's permissions and those of the modules switched on."""
        return db.all("list_permissions")

    def _check(self, db: Db, permissions: List[str]) -> List[str]:
        known = {r["code"] for r in db.all("all_permission_codes")}
        unknown = sorted(set(permissions) - known)
        if unknown:
            raise Invalid("Unknown permissions.", code="unknown_permission", details={"permissions": unknown})
        return sorted(set(permissions))

    def create(self, db: Db, p: Principal, *, code: str, name: str, description: str, permissions: List[str]) -> dict:
        require(p, "roles.manage")
        return db.must("create_role", code=code, name=name, description=description, permissions=self._check(db, permissions))

    def update(self, db: Db, p: Principal, role_id: uuid.UUID, *, name: str, description: str,
               permissions: List[str], active: bool, row_version: int, reason: str) -> dict:
        require(p, "roles.manage")
        db.set_reason(need_reason(reason))
        result = db.one("update_role", role_id=role_id, name=name, description=description,
                        permissions=self._check(db, permissions), active=active, row_version=row_version)
        return updated(db, result, exists_query="get_role", role_id=role_id)

    def sync_preview(self, db: Db, p: Principal) -> List[dict]:
        """For each module switched on: the template permissions and roles a later release added that this
        company's module roles do not have yet."""
        require(p, "roles.manage")
        out = []
        for m in [{"code": "foundation"}, *db.all("enabled_modules")]:
            gaps = db.all("module_role_gaps", module=m["code"])
            if gaps:
                out.append({"module": m["code"], "roles": gaps})
        return out

    def sync(self, db: Db, p: Principal, *, module: str, reason: str) -> dict:
        """Adds what the preview lists for one module. Only adds; never removes what the company changed."""
        require(p, "roles.manage")
        if module != "foundation" and module not in {m["code"] for m in db.all("enabled_modules")}:
            raise Invalid("The module is switched off for your company.", code="module_off")
        gaps = db.all("module_role_gaps", module=module)
        db.set_reason(need_reason(reason))
        changed = int(db.scalar("sync_module_roles", module=module) or 0)
        db.set_reason(None)
        log(db, "ROLES_SYNCED", details={"module": module, "roles": [g["role_code"] for g in gaps], "changed": changed})
        return {"module": module, "changed": changed, "roles": gaps}


# ---------------------------------------------------------------------------
class OrgService:
    def sites(self, db: Db, p: Principal) -> List[dict]:
        return db.all("list_sites")

    def create_site(self, db: Db, p: Principal, *, code: str, name: str, address: str | None) -> dict:
        require(p, "departments.manage")
        return db.must("create_site", code=code, name=name, address=address)

    def departments(self, db: Db, p: Principal) -> List[dict]:
        return db.all("list_departments")

    def create_department(self, db: Db, p: Principal, *, code: str, name: str, site_id: uuid.UUID | None) -> dict:
        require(p, "departments.manage")
        return db.must("create_department", code=code, name=name, site_id=site_id)

    def update_department(self, db: Db, p: Principal, department_id: uuid.UUID, *, name: str,
                          site_id: uuid.UUID | None, active: bool, row_version: int, reason: str) -> dict:
        require(p, "departments.manage")
        db.set_reason(need_reason(reason))
        result = db.one("update_department", department_id=department_id, name=name, site_id=site_id,
                        active=active, row_version=row_version)
        return updated(db, result, exists_query="get_department", department_id=department_id)


# ---------------------------------------------------------------------------
SETTING_FIELDS = ("password_min_length", "password_max_age_days", "password_history", "lockout_threshold",
                  "lockout_minutes", "session_idle_minutes", "mfa_required", "signature_second_factor")


class SettingsService:
    def get(self, db: Db, p: Principal) -> dict:
        require(p, "settings.manage")
        return db.must("get_settings")

    def update(self, db: Db, p: Principal, *, values: dict[str, Any], row_version: int, reason: str) -> dict:
        require(p, "settings.manage")
        current = db.must("get_settings")
        merged = {k: values.get(k, current[k]) for k in SETTING_FIELDS}
        db.set_reason(need_reason(reason))
        result = db.one("update_settings", row_version=row_version, **merged)
        return updated(db, result, exists_query="get_settings")


# ---------------------------------------------------------------------------
class SignatureService:
    def for_record(self, db: Db, p: Principal, record_table: str, record_id: str) -> List[dict]:
        require(p, "signatures.read")
        return db.all("signatures_for_record", record_table=record_table, record_id=record_id)

    def sign(self, db: Db, state: AuthState, *, record_table: str, record_id: str, record_version: int,
             meaning: str, content: dict, reason: str | None, auth_method: str) -> dict:
        """Writes the signature and links the audit events of this transaction to it.
        Call after check_signature succeeded and before changing the record."""
        row = db.must("insert_signature", record_table=record_table, record_id=record_id,
                     record_version=record_version, meaning=meaning, signer_user_id=state.principal.user_id,
                     content_sha256=sig.content_hash(content), auth_method=auth_method, reason=reason)
        db.scalar("set_signature_context", signature_id=row["id"])
        return row


class ModuleService:
    """Switching a module on or off changes what the company's validated system
    does, so it needs a reason and an electronic signature (meaning 'approved')."""

    def __init__(self, auth: AuthService, signatures: SignatureService) -> None:
        self.auth = auth
        self.signatures = signatures

    def list(self, db: Db, p: Principal) -> List[dict]:
        rows = db.all("list_modules")
        return rows if can(p, "modules.manage") else [r for r in rows if r["enabled"]]

    def set(self, db: Db, state: AuthState, code: str, *, enabled: bool, row_version: int, reason: str,
            password: str, totp_code: str | None, pending: Pending) -> dict | None:
        require(state.principal, "modules.manage")
        reason = need_reason(reason)
        current = db.one("module_for_update", code=code)
        if current is None:
            raise NotFound("Unknown module.")
        if current["row_version"] != row_version:
            from app.domain.errors import StaleVersion
            raise StaleVersion("Someone else changed this module switch. Reload and try again.")
        if current["enabled"] == enabled:
            raise Invalid("The module is already " + ("on." if enabled else "off."), code="no_change")
        method = self.auth.check_signature(db, state, password, totp_code, pending)
        if method is None:
            return None
        content = {"record": "core.tenant_module", "module_code": code, "enabled": enabled,
                   "previous": current["enabled"], "reason": reason}
        signature = self.signatures.sign(db, state, record_table="core.tenant_module", record_id=code,
                                         record_version=row_version + 1, meaning="approved", content=content,
                                         reason=reason, auth_method=method)
        db.set_reason(reason)
        new_version = db.scalar("set_module", code=code, enabled=enabled, row_version=row_version)
        added = db.scalar("add_module_roles", code=code) if enabled else 0
        return {"code": code, "enabled": enabled, "row_version": new_version, "signature": signature,
                "roles_added": added}


# ---------------------------------------------------------------------------
class NumberingService:
    def list(self, db: Db, p: Principal) -> List[dict]:
        require(p, "numbering.manage")
        return db.all("list_numbering")

    def preview(self, pattern: str) -> str:
        numbering_rules.validate_pattern(pattern)
        return numbering_rules.format_number(pattern, 1, dt.date.today(), co="CO", site="SITE", dept="DEPT")

    def create(self, db: Db, p: Principal, *, key: str, pattern: str, reset_yearly: bool, counter_scope: str = "company") -> dict:
        require(p, "numbering.manage")
        numbering_rules.validate_pattern(pattern, reset_yearly=reset_yearly, scope=counter_scope)
        return {"row_version": db.scalar("create_numbering", key=key, pattern=pattern, reset_yearly=reset_yearly, counter_scope=counter_scope)}

    def update(self, db: Db, p: Principal, key: str, *, pattern: str, reset_yearly: bool, row_version: int,
               reason: str, counter_scope: str = "company") -> dict:
        require(p, "numbering.manage")
        numbering_rules.validate_pattern(pattern, reset_yearly=reset_yearly, scope=counter_scope)
        db.set_reason(need_reason(reason))
        result = db.one("update_numbering", key=key, pattern=pattern, reset_yearly=reset_yearly, counter_scope=counter_scope, row_version=row_version)
        return updated(db, result, exists_query="get_numbering", key=key)


# ---------------------------------------------------------------------------
class SupportService:
    def list(self, db: Db, p: Principal) -> List[dict]:
        require(p, "support.grant")
        return db.all("list_support_grants")

    def grant(self, db: Db, p: Principal, *, clause_ref: str, purpose: str, days: int) -> uuid.UUID:
        require(p, "support.grant")
        if not 1 <= int(days) <= 30:
            raise Invalid("Support access lasts 1 to 30 days.", code="bad_days")
        return db.scalar("create_support_grant", granted_by=p.user_id, clause_ref=clause_ref.strip(),
                         purpose=purpose.strip(), days=int(days))

    def revoke(self, db: Db, p: Principal, grant_id: uuid.UUID, *, reason: str) -> None:
        require(p, "support.grant")
        db.set_reason(need_reason(reason))
        if db.scalar("revoke_support_grant", grant_id=grant_id) is None:
            raise NotFound("The grant was not found or is already revoked.")
