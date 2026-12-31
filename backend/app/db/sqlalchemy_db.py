"""Production database access: SQLAlchemy 2 Core with the psycopg 3 driver.

One transaction per request. The request context is set with
set_config(..., true), so it ends with the transaction and can never leak to
the next request that reuses the pooled connection.
"""

from __future__ import annotations

import uuid
from contextlib import contextmanager
from typing import Any, Iterator

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.exc import DBAPIError

from app.db.base import Context, DbError, translate
from app.db.queries import SQL

_TEXT = {name: text(sql) for name, sql in SQL.items()}

_SET_CONTEXT = text(
    "SELECT set_config('app.tenant_id', coalesce(CAST(:tenant AS text), ''), true),"
    " set_config('app.user_id', coalesce(CAST(:user_id AS text), ''), true),"
    " set_config('app.actor', coalesce(CAST(:actor AS text), ''), true),"
    " set_config('app.reason', coalesce(CAST(:reason AS text), ''), true)")


def _db_error(exc: DBAPIError) -> DbError:
    orig = exc.orig
    diag = getattr(orig, "diag", None)
    return DbError(getattr(orig, "sqlstate", None),
                   getattr(diag, "message_primary", None) or str(orig),
                   getattr(diag, "message_hint", None))


class SqlAlchemyDb:
    def __init__(self, conn: Connection) -> None:
        self._conn = conn

    def _execute(self, query: str, params: dict[str, Any]):
        try:
            return self._conn.execute(_TEXT[query], params)
        except DBAPIError as exc:
            raise _db_error(exc) from exc

    def one(self, query: str, **params: Any) -> dict | None:
        row = self._execute(query, params).mappings().first()
        return dict(row) if row is not None else None

    def must(self, query: str, **params: Any) -> dict:
        """One row that must exist; a missing row is a NotFound error."""
        row = self.one(query, **params)
        if row is None:
            from app.domain.errors import NotFound
            raise NotFound("The record was not found.")
        return row

    def all(self, query: str, **params: Any) -> list[dict]:
        return [dict(r) for r in self._execute(query, params).mappings().all()]

    def scalar(self, query: str, **params: Any) -> Any:
        return self._execute(query, params).scalar()

    def run(self, query: str, **params: Any) -> int:
        return self._execute(query, params).rowcount

    def set_actor(self, *, user_id: uuid.UUID | None, actor: str | None) -> None:
        self._conn.execute(text("SELECT set_config('app.user_id', coalesce(CAST(:u AS text), ''), true),"
                                " set_config('app.actor', coalesce(CAST(:a AS text), ''), true)"),
                           {"u": str(user_id) if user_id else None, "a": actor})

    def set_reason(self, reason: str | None) -> None:
        self._execute("set_reason", {"reason": reason.strip() if reason else None})


class SqlAlchemyTxFactory:
    def __init__(self, url: str, *, pool_size: int = 10) -> None:
        self.engine: Engine = create_engine(url, pool_size=pool_size, pool_pre_ping=True)

    @contextmanager
    def __call__(self, context: Context) -> Iterator[SqlAlchemyDb]:
        try:
            with self.engine.begin() as conn:
                conn.execute(_SET_CONTEXT, {
                    "tenant": str(context.tenant_id) if context.tenant_id else None,
                    "user_id": str(context.user_id) if context.user_id else None,
                    "actor": context.actor, "reason": context.reason})
                yield SqlAlchemyDb(conn)
        except DbError as exc:
            raise translate(exc) from exc
