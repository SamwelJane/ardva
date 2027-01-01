"""Shared mechanics for modules whose records have the same shape for the
screens: create, list, get (with child tables), and named steps. Subclasses
define the kinds and one explicit method per step; the database checks every
rule again."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from typing import Any

from app.db.base import Db
from app.domain.errors import Invalid, NotFound, StaleVersion
from app.domain.policy import Principal, require

from .admin import SignatureService
from .auth import AuthService
from .common import AuthState, Pending, require_module


class RecordsBase:
    MODULE: str = ""
    READ: str = ""
    # kind -> (table, get query, list query, number key, number pattern)
    KINDS: dict[str, tuple[str, str, str, str, str]] = {}
    CREATE_PERMISSION: dict[str, str] = {}

    def __init__(self, auth: AuthService, signatures: SignatureService) -> None:
        self.auth = auth
        self.signatures = signatures
        self._actions: dict[tuple[str, str], Callable[..., dict | None]] = {}
        self._creators: dict[str, Callable[[Db, Principal, dict], dict]] = {}
        self.setup()

    def setup(self) -> None:  # register actions and creators
        raise NotImplementedError

    # ---- helpers ------------------------------------------------------------------------------
    def _kind(self, kind: str) -> tuple[str, str, str, str, str]:
        if kind not in self.KINDS:
            raise NotFound("There is no such kind of record.")
        return self.KINDS[kind]

    def _record(self, db: Db, kind: str, record_id: uuid.UUID) -> dict:
        row = db.one(self._kind(kind)[1], record_id=record_id)
        if row is None:
            raise NotFound("The record was not found.")
        return row

    def _number(self, db: Db, kind: str, department_id: Any = None) -> str:
        _, _, _, key, pattern = self._kind(kind)
        db.run("ensure_numbering", key=key, pattern=pattern)
        return str(db.scalar("issue_number", key=key, department_id=department_id, site_id=None))

    def _person(self, db: Db, user_id: Any, role: str) -> None:
        if user_id is None or db.one("active_user", user_id=user_id) is None:
            raise Invalid(f"Choose an active person as the {role}.", code="bad_person")

    @staticmethod
    def _step(db: Db, query: str, why: str, /, **params: Any) -> dict:
        db.set_reason(why)
        out = db.scalar(query, **params)
        db.set_reason(None)
        if out is None:
            raise StaleVersion("The record was changed by someone else, or is not at this step. Reload it.")
        return {"row_version": out}

    def _sign(self, db: Db, state: AuthState, table: str, record_id: Any, record_version: int, meaning: str,
              content: dict, reason: str | None, data: dict, pending: Pending) -> dict | None:
        sig = data.get("signature") or {}
        method = self.auth.check_signature(db, state, sig.get("password", ""), sig.get("code"), pending)
        if method is None:
            return None
        return self.signatures.sign(db, state, record_table=table, record_id=str(record_id),
                                    record_version=record_version, meaning=meaning, content={"record": table, **content},
                                    reason=reason, auth_method=method)

    @staticmethod
    def _text(data: dict, key: str, label: str, n: int = 3) -> str:
        value = (data.get(key) or "").strip()
        if len(value) < n:
            raise Invalid(f"{label} is needed.", code="bad_record", details={"fields": {key: f"At least {n} characters."}})
        return value

    @staticmethod
    def _version(rec: dict, data: dict) -> int:
        if data.get("row_version") != rec["row_version"]:
            raise StaleVersion("The record was changed by someone else. Reload it.")
        return int(rec["row_version"])

    @staticmethod
    def _bad(field: str, message: str, code: str = "bad_record") -> Invalid:
        return Invalid(message, code=code, details={"fields": {field: message}})

    # ---- generic entry points ------------------------------------------------------------------------
    def children(self, db: Db, kind: str, rec: dict) -> dict[str, list]:
        return {}

    def records(self, db: Db, p: Principal, kind: str, *, open_only: bool = False, search: str | None = None) -> list[dict]:
        require_module(db, self.MODULE)
        require(p, self.READ)
        return db.all(self._kind(kind)[2], open_only=open_only, search=(search or "").strip() or None)

    def get(self, db: Db, p: Principal, kind: str, record_id: uuid.UUID) -> dict:
        require_module(db, self.MODULE)
        require(p, self.READ)
        rec = self._record(db, kind, record_id)
        return {"record": rec, "children": self.children(db, kind, rec), "capas": [],
                "signatures": db.all("signatures_for_record", record_table=self._kind(kind)[0], record_id=str(record_id))}

    def create(self, db: Db, p: Principal, kind: str, data: dict) -> dict:
        require_module(db, self.MODULE)
        self._kind(kind)
        if kind not in self._creators:
            raise NotFound("These records are not created directly.")
        require(p, self.CREATE_PERMISSION[kind])
        return self._creators[kind](db, p, data)

    def act(self, db: Db, state: AuthState, kind: str, record_id: uuid.UUID, action: str, data: dict,
            pending: Pending) -> dict | None:
        require_module(db, self.MODULE)
        handler = self._actions.get((kind, action))
        if handler is None:
            raise NotFound("There is no such step for this record.")
        return handler(db, state, self._record(db, kind, record_id), data, pending)
