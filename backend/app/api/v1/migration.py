"""/api/v1/migration/runs: loads of records from an earlier system, rehearsed, reconciled, approved by QA and
loaded (db/sql/0026_migration.sql)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from pydantic import Field

from app.api import schemas as s
from app.api.deps import Services, services, token
from app.api.v1.records_router import make_router


class RunIn(s.Model):
    kind: str = Field(min_length=2, max_length=40)
    source_system: str = Field(min_length=2, max_length=120)
    file_name: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1, max_length=20_000_000)


class Versioned(s.Model):
    row_version: int


class Signed(Versioned):
    signature: s.SignedIn


class Cancel(Versioned):
    reason: str = Field(min_length=5, max_length=1000)


def _fixed(router: APIRouter) -> None:
    @router.get("/targets")
    def targets(request: Request, svc: Services = Depends(services)):
        """The record types that can be loaded, with the fields of each."""
        with svc.auth.request(token(request)) as (db, st):
            return svc.migration.describe(db, st.principal)


router = make_router("/api/v1/migration", "migration", "migration", {"runs": RunIn},
                     {("runs", "rehearse"): Versioned, ("runs", "approve"): Signed, ("runs", "load"): Versioned,
                      ("runs", "cancel"): Cancel}, before=_fixed)
