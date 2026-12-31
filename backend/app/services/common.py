"""Shared pieces of the service layer."""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from typing import Any

from app.db.base import Db
from app.domain.errors import DomainError, Forbidden, Invalid, NotFound, StaleVersion
from app.domain.policy import Principal


@dataclass(frozen=True)
class RequestMeta:
    ip: str | None = None
    user_agent: str | None = None

    def details(self, **extra: Any) -> str:
        return json.dumps({"ip": self.ip, "user_agent": (self.user_agent or "")[:200], **extra})


@dataclass
class Pending:
    """An error to raise after the transaction has committed, so the record of a
    failed attempt (and any lock-out) is kept even though the request fails."""

    error: DomainError | None = None

    def fail(self, error: DomainError) -> None:
        self.error = error

    def raise_if_any(self) -> None:
        if self.error is not None:
            raise self.error


@dataclass(frozen=True)
class AuthState:
    principal: Principal
    stage: str
    session_id: uuid.UUID
    tenant_id: uuid.UUID
    session_idle_minutes: int = 15
    extras: dict = field(default_factory=dict)


def log(db: Db, action: str, *, table: str | None = None, record: Any = None, details: dict | None = None,
        reason: str | None = None) -> None:
    db.run("log_event", action=action, table_name=table, record_id=None if record is None else str(record),
           details=json.dumps(details or {}, default=str), reason=reason)


def need_reason(reason: str | None) -> str:
    clean = (reason or "").strip()
    if len(clean) < 3:
        raise Invalid("Give a reason for this change.", code="reason_required")
    return clean


def updated(db: Db, result: dict | None, *, exists_query: str, **exists_params: Any) -> dict:
    """An UPDATE ... WHERE row_version = :row_version returned nothing: either the
    record does not exist, or someone else changed it first."""
    if result is not None:
        return result
    if db.one(exists_query, **exists_params) is None:
        raise NotFound("The record was not found.")
    raise StaleVersion("Someone else changed this record. Reload it and try again.")


def require_module(db: Db, code: str) -> None:
    """Module screens and APIs work only while the company has the module switched on."""
    if not db.scalar("module_enabled", code=code):
        raise Forbidden("This module is switched off for your company.", code="module_off", details={"module": code})


def reason_text(label: str, comment: str | None) -> str:
    comment = (comment or "").strip()
    return f"{label}: {comment}" if comment else label
