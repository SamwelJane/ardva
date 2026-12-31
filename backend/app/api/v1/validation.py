"""/api/v1/validation: validation protocols (PQ, OQ, UAT) from the client pack, their execution step by step,
test deviations and the signed report (db/sql/0029_validation.sql)."""

from __future__ import annotations

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response
from pydantic import Field

from app.api import schemas as s
from app.api.deps import Services, services, token
from app.api.v1.records_router import make_router


class ProtocolIn(s.Model):
    template_code: str | None = Field(default=None, max_length=40)
    kind: Literal["IQ", "OQ", "PQ", "UAT"] | None = None
    title: str | None = Field(default=None, max_length=200)
    purpose: str | None = Field(default=None, max_length=4000)
    scope: str | None = Field(default=None, max_length=4000)
    acceptance: str | None = Field(default=None, max_length=4000)


class Step(s.Model):
    action: str = Field(min_length=2, max_length=2000)
    expected: str = Field(min_length=2, max_length=2000)


class ScriptIn(s.Model):
    row_version: int
    title: str = Field(min_length=3, max_length=200)
    objective: str = Field(min_length=3, max_length=2000)
    requirement_refs: list[str] = Field(default_factory=list, max_length=50)
    risk: Literal["H", "M", "L"]
    prerequisites: str | None = Field(default=None, max_length=2000)
    steps: list[Step] = Field(min_length=1, max_length=60)


class ScriptEdit(ScriptIn):
    script_id: uuid.UUID


class Signed(s.Model):
    row_version: int
    signature: s.SignedIn


class Close(Signed):
    result: Literal["accepted", "not_accepted"]
    conclusion: str = Field(min_length=10, max_length=4000)


class Reason(s.Model):
    row_version: int
    reason: str = Field(min_length=5, max_length=1000)


class StartRun(s.Model):
    script_id: uuid.UUID
    environment: str = Field(min_length=2, max_length=200)


class RecordStep(s.Model):
    step_seq: int = Field(ge=1, le=60)
    actual: str = Field(min_length=2, max_length=4000)
    result: Literal["pass", "fail", "na"]
    evidence_file: uuid.UUID | None = None


class RaiseDeviation(s.Model):
    step_seq: int = Field(ge=1, le=60)
    description: str = Field(min_length=5, max_length=4000)
    classification: Literal["minor", "major", "critical"]


class CloseDeviation(Signed):
    impact: str = Field(min_length=5, max_length=4000)
    root_cause: str = Field(min_length=5, max_length=4000)
    resolution: str = Field(min_length=5, max_length=4000)
    retest_required: bool
    quality_deviation: str | None = Field(default=None, max_length=40)


def _fixed(router: APIRouter) -> None:
    @router.get("/templates")
    def templates(request: Request, svc: Services = Depends(services)):
        """The client pack's PQ templates."""
        with svc.auth.request(token(request)) as (db, st):
            return svc.validation.templates(db, st.principal)

    @router.get("/protocols/{record_id}/report")
    def report(record_id: uuid.UUID, request: Request, svc: Services = Depends(services)):
        with svc.auth.request(token(request)) as (db, st):
            name, data = svc.validation.report(db, st.principal, record_id, svc.output.layout(db))
        return Response(data, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{name}"'})


router = make_router("/api/v1/validation", "validation", "validation", {"protocols": ProtocolIn},
                     {("protocols", "add_script"): ScriptIn, ("protocols", "edit_script"): ScriptEdit, ("protocols", "approve"): Signed,
                      ("protocols", "start_run"): StartRun, ("protocols", "close"): Close, ("protocols", "cancel"): Reason,
                      ("runs", "record_step"): RecordStep, ("runs", "raise_deviation"): RaiseDeviation, ("runs", "complete"): Signed,
                      ("runs", "invalidate"): Reason, ("test_deviations", "close"): CloseDeviation}, before=_fixed)
