"""/api/v1/quality-risk/assessments: quality risk assessments."""

from __future__ import annotations

import uuid
from typing import Literal

from fastapi import Depends, Request
from pydantic import Field

from app.api import schemas as s
from app.api.deps import Services, services, token
from app.api.v1.records_router import make_router

Score = Field(ge=1, le=10)
Text = Field(default="", max_length=2000)


class Versioned(s.Model):
    row_version: int


class Signed(Versioned):
    signature: s.SignedIn
    comment: str | None = Field(default=None, max_length=1000)


class WithReason(Versioned):
    reason: str = Field(min_length=3, max_length=1000)


class RiskIn(s.Model):
    title: str = Field(min_length=5, max_length=200)
    source: Literal["process", "equipment", "facility", "material", "supplier", "change", "deviation", "complaint", "computer_system", "other"]
    source_ref: str | None = Field(default=None, max_length=80)
    purpose: str = Field(min_length=10, max_length=4000)
    scope: str = Field(min_length=5, max_length=4000)
    references_used: str = Field(default="", max_length=4000)
    department_id: uuid.UUID | None = None
    team: list[uuid.UUID] = Field(default_factory=list, max_length=30)


class RiskEdit(RiskIn, Versioned):
    conclusion: str | None = Field(default=None, max_length=6000)
    communication: str | None = Field(default=None, max_length=4000)


class LineIn(s.Model):
    step: str = Field(min_length=2, max_length=300)
    failure_mode: str = Field(min_length=3, max_length=1000)
    effect: str = Field(min_length=3, max_length=1000)
    cause: str = Field(min_length=3, max_length=1000)
    controls: str = Text
    severity: int = Score
    occurrence: int = Score
    detectability: int = Score
    action: str = Text
    capa_id: uuid.UUID | None = None


class LineEdit(LineIn, Versioned):
    child_id: uuid.UUID


class LineOnly(Versioned):
    child_id: uuid.UUID


class After(LineOnly):
    severity: int = Score
    occurrence: int = Score
    detectability: int = Score
    capa_id: uuid.UUID | None = None


def _scales(router) -> None:
    @router.get("/scales")
    def scales(request: Request, svc: Services = Depends(services)):
        with svc.auth.request(token(request)) as (db, st):
            return svc.risk.scales(db, st.principal)


K = "assessments"
router = make_router("/api/v1/quality-risk", "quality risk", "risk", {K: RiskIn},
                     {(K, "save"): RiskEdit, (K, "add_line"): LineIn, (K, "save_line"): LineEdit, (K, "remove_line"): LineOnly, (K, "after"): After, (K, "submit"): Signed,
                      (K, "return"): WithReason, (K, "approve"): Signed, (K, "close"): Signed, (K, "cancel"): WithReason}, before=_scales)
