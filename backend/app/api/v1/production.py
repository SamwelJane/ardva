"""/api/v1/production/{kind}: master batch records, batches, specifications,
samples, OOS investigations, the methods register, stability studies and
out-of-trend records; and the process trend of one step."""

from __future__ import annotations

import datetime as dt
import uuid
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import Field

from app.api import schemas as s
from app.api.deps import Services, services, token
from app.api.v1.records_router import make_router


class Versioned(s.Model):
    row_version: int


class Signed(Versioned):
    signature: s.SignedIn


class StepIn(s.Model):
    instruction: str = Field(min_length=3, max_length=1000)
    kind: Literal["check", "value", "material"]
    unit: str | None = Field(default=None, max_length=20)
    min: float | None = None
    max: float | None = None
    qty: float | None = None
    material_code: str | None = Field(default=None, max_length=30)
    critical: bool = False


class MbrIn(s.Model):
    code: str = Field(min_length=2, max_length=30)
    product: str = Field(min_length=2, max_length=200)
    batch_size: Decimal = Field(gt=0, max_digits=14, decimal_places=3)
    unit: str = Field(min_length=1, max_length=20)
    steps: list[StepIn] = Field(min_length=1, max_length=200)


class BatchIn(s.Model):
    mbr_code: str = Field(min_length=2, max_length=30)
    planned_qty: Decimal | None = Field(default=None, gt=0, max_digits=14, decimal_places=3)


class TestIn(s.Model):
    name: str = Field(min_length=2, max_length=100)
    method: str | None = Field(default=None, max_length=100)
    unit: str | None = Field(default=None, max_length=20)
    min: float | None = None
    max: float | None = None
    expected: str | None = Field(default=None, max_length=200)


class SpecIn(s.Model):
    code: str = Field(min_length=2, max_length=30)
    subject: str = Field(min_length=2, max_length=200)
    tests: list[TestIn] = Field(min_length=1, max_length=100)


class SampleIn(s.Model):
    spec_code: str = Field(min_length=2, max_length=30)
    source_kind: Literal["lot", "batch", "stability", "other"]
    source_ref: str = Field(min_length=1, max_length=60)
    sampled_at: dt.datetime | None = None


class Clearance(Versioned):
    clearance_note: str = Field(min_length=1, max_length=2000)


class RecordStep(s.Model):
    child_id: uuid.UUID
    row_version: int
    value: Decimal | None = None
    lot_number: str | None = Field(default=None, max_length=40)
    confirmed: bool = False
    deviation_ref: str | None = Field(default=None, max_length=30)
    comment: str | None = Field(default=None, max_length=1000)


class VerifyStep(s.Model):
    child_id: uuid.UUID
    signature: s.SignedIn


class Complete(Versioned):
    yield_qty: Decimal = Field(ge=0, max_digits=14, decimal_places=3)
    deviations: list[str] = Field(default=[], max_length=50)


class Release(Signed):
    release: bool
    release_note: str = Field(min_length=1, max_length=2000)


class Result(s.Model):
    test_key: str = Field(min_length=1, max_length=30)
    value: Decimal | None = None
    text_value: str | None = Field(default=None, max_length=500)


class Review(Signed):
    approve: bool
    review_note: str | None = Field(default=None, max_length=1000)


class WithReason(Versioned):
    reason: str = s.Reason


class Phase1(Versioned):
    phase1: str = Field(min_length=1, max_length=5000)
    assignable_cause: bool | None = None
    conclusion: str | None = Field(default=None, max_length=2000)


class Phase2(Versioned):
    phase2: str = Field(min_length=1, max_length=5000)
    outcome: Literal["invalidated", "confirmed"] | None = None
    conclusion: str = Field(min_length=1, max_length=2000)
    deviation_ref: str | None = Field(default=None, max_length=30)


class MethodIn(s.Model):
    code: str = Field(min_length=2, max_length=30, pattern=r"^[A-Za-z0-9][A-Za-z0-9-]{1,29}$")
    title: str = Field(min_length=3, max_length=200)
    technique: Literal["hplc", "gc", "titration", "uv_vis", "ir", "karl_fischer", "dissolution", "microbiology", "physical", "other"]
    basis: Literal["compendial", "validated", "verified", "transferred"]
    reference: str = Field(min_length=3, max_length=200)
    validated_on: dt.date | None = None
    review_due: dt.date


class StudyIn(s.Model):
    product: str = Field(min_length=2, max_length=200)
    batch_ref: str = Field(min_length=1, max_length=40)
    spec_code: str = Field(min_length=2, max_length=30)
    study_type: Literal["long_term", "intermediate", "accelerated", "ongoing", "in_use", "photostability"]
    condition: Literal["25C_60RH", "30C_65RH", "30C_75RH", "40C_75RH", "5C", "minus20C", "other"]
    condition_note: str | None = Field(default=None, max_length=200)
    start_date: dt.date
    timepoints: list[int] = Field(min_length=1, max_length=30)
    oot_limits: dict[str, Decimal | None] = Field(default={}, max_length=50)


class Pull(s.Model):
    child_id: uuid.UUID


class Conclusion(Versioned):
    conclusion: str = Field(min_length=1, max_length=5000)


class Assess(Versioned):
    assessment: str = Field(min_length=1, max_length=5000)
    action: Literal["none", "monitor", "deviation"] | None = None
    deviation_ref: str | None = Field(default=None, max_length=30)


CREATE: dict[str, type[s.Model]] = {"mbrs": MbrIn, "batches": BatchIn, "specs": SpecIn, "samples": SampleIn,
                                    "methods": MethodIn, "studies": StudyIn}
STEPS: dict[tuple[str, str], type[s.Model]] = {
    ("mbrs", "approve"): Signed, ("specs", "approve"): Signed,
    ("batches", "clearance"): Clearance, ("batches", "verify_clearance"): Signed, ("batches", "record_step"): RecordStep,
    ("batches", "verify_step"): VerifyStep, ("batches", "complete"): Complete, ("batches", "release"): Release,
    ("samples", "enter_result"): Result, ("samples", "submit"): Versioned, ("samples", "return"): WithReason,
    ("samples", "review"): Review,
    ("oos", "phase1"): Phase1, ("oos", "phase2"): Phase2, ("oos", "approve"): Signed, ("oos", "return"): WithReason,
    ("methods", "approve"): Signed,
    ("studies", "approve"): Signed, ("studies", "pull"): Pull, ("studies", "complete"): Conclusion, ("studies", "cancel"): WithReason,
    ("oot", "assess"): Assess, ("oot", "close"): Signed, ("oot", "return"): WithReason,
}


def _trend_routes(router: APIRouter) -> None:
    @router.get("/trends", tags=["production"])
    def trend_steps(request: Request, svc: Services = Depends(services)):
        """The value steps of approved master records, to choose a trend."""
        with svc.auth.request(token(request)) as (db, st):
            return svc.production.trend_steps(db, st.principal)

    @router.get("/trends/{code}/{seq}", tags=["production"])
    def trend(code: str, seq: int, request: Request, svc: Services = Depends(services)):
        """Values of one step across batches with the control limits, Nelson rules and capability."""
        with svc.auth.request(token(request)) as (db, st):
            return svc.production.trend_chart(db, st.principal, code, seq)


router = make_router("/api/v1/production", "production", "production", CREATE, STEPS, before=_trend_routes)
