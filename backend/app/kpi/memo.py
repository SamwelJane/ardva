"""Asks the database each question once within a read-only request."""

from __future__ import annotations

from typing import Any

from app.db.base import Db


class Memo:
    """A database handle that asks each question once. The engine reads targets, the time zone and saved months for
    every KPI; for a screen with all KPIs the answers are the same, inside one read-only request."""

    def __init__(self, db: Db) -> None:
        self._db = db
        self._seen: dict[tuple, Any] = {}

    def _ask(self, how: str, query: str, params: dict) -> Any:
        key = (how, query, repr(sorted(params.items())))
        if key not in self._seen:
            self._seen[key] = getattr(self._db, how)(query, **params)
        return self._seen[key]

    def all(self, query: str, **params: Any) -> list[dict]:
        return self._ask("all", query, params)

    def scalar(self, query: str, **params: Any) -> Any:
        return self._ask("scalar", query, params)

    def one(self, query: str, **params: Any) -> dict | None:
        return self._ask("one", query, params)
