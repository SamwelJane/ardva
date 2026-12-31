"""The database interface the services use.

Services call named queries (app/db/queries/*.sql) through ``Db``. Production
uses the SQLAlchemy + psycopg implementation in sqlalchemy_db.py; the test
suite can run the same services through any implementation of this protocol.
Every implementation raises ``DbError`` for database errors, and every
transaction is opened with the request context (company, user, actor) set.
"""

from __future__ import annotations

import uuid
from contextlib import AbstractContextManager
from dataclasses import dataclass
from typing import Any, Protocol

from app.domain.errors import (Conflict, DomainError, Forbidden, Invalid, NotFound, ReasonRequired,
                               SegregationOfDuties)


class DbError(Exception):
    def __init__(self, sqlstate: str | None, message: str, hint: str | None = None) -> None:
        super().__init__(message)
        self.sqlstate = sqlstate
        self.message = message
        self.hint = hint


class Db(Protocol):
    def one(self, query: str, **params: Any) -> dict | None: ...
    def must(self, query: str, **params: Any) -> dict: ...
    def all(self, query: str, **params: Any) -> list[dict]: ...
    def scalar(self, query: str, **params: Any) -> Any: ...
    def run(self, query: str, **params: Any) -> int: ...
    def set_actor(self, *, user_id: uuid.UUID | None, actor: str | None) -> None: ...
    def set_reason(self, reason: str | None) -> None: ...


@dataclass(frozen=True)
class Context:
    tenant_id: uuid.UUID | None = None
    user_id: uuid.UUID | None = None
    actor: str | None = None
    reason: str | None = None


class TxFactory(Protocol):
    """Opens one transaction with the context set; commits on success, rolls back on error."""

    def __call__(self, context: Context) -> AbstractContextManager[Db]: ...


def translate(error: DbError) -> DomainError:
    """Database refusals become domain errors with stable codes."""
    if error.hint == "reason_required":
        return ReasonRequired("Give a reason for this change.")
    if error.hint == "segregation_of_duties":
        return SegregationOfDuties(error.message)
    state = error.sqlstate or ""
    if state == "42501":
        return Forbidden(error.message)
    if state == "23505":
        return Conflict("A record with this code or name already exists.", code="already_exists")
    if state == "P0002":
        return NotFound(error.message)
    if state.startswith("22") or state.startswith("23"):
        return Invalid(error.message)
    return DomainError(error.message, code="database_error")
