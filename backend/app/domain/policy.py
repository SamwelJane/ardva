"""Who may do what.

A person holds roles; each role assignment may be limited to one department.
A permission held without a department applies everywhere; one held for a
department applies only to records of that department. Row-level security in
PostgreSQL separates companies; this module decides within a company.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field

from .errors import Forbidden


@dataclass(frozen=True)
class Grant:
    permission: str
    department_id: uuid.UUID | None = None


@dataclass(frozen=True)
class Principal:
    user_id: uuid.UUID
    tenant_id: uuid.UUID
    username: str
    full_name: str
    grants: frozenset[Grant] = field(default_factory=frozenset)
    mfa_verified: bool = False
    session_id: uuid.UUID | None = None

    @property
    def actor(self) -> str:
        return f"{self.username} ({self.full_name})"


def can(principal: Principal, permission: str, department_id: uuid.UUID | None = None) -> bool:
    """With no department: needs the permission without a department limit.
    With a department: the permission without a limit, or for that department."""
    for grant in principal.grants:
        if grant.permission != permission:
            continue
        if grant.department_id is None:
            return True
        if department_id is not None and grant.department_id == department_id:
            return True
    return False


def require(principal: Principal, permission: str, department_id: uuid.UUID | None = None) -> None:
    if not can(principal, permission, department_id):
        raise Forbidden(f"You do not have permission for this action ({permission}).",
                        details={"permission": permission})


def departments_for(principal: Principal, permission: str) -> frozenset[uuid.UUID] | None:
    """The departments a permission covers: None means all departments,
    an empty set means none. Lists use this to filter rows."""
    scoped: set[uuid.UUID] = set()
    for grant in principal.grants:
        if grant.permission != permission:
            continue
        if grant.department_id is None:
            return None
        scoped.add(grant.department_id)
    return frozenset(scoped)


def permission_codes(principal: Principal) -> list[str]:
    return sorted({g.permission for g in principal.grants})
