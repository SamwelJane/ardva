"""What each create and each step of production and the QC laboratory accepts."""

from __future__ import annotations

import datetime as dt
import uuid
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import Field

from app.api import schemas as s

Quantity = Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=4)]
Priority = Literal["low", "normal", "high", "urgent"]


class Versioned(s.Model):
    row_version: int


class Signed(Versioned):
    signature: s.SignedIn


class WithReason(Versioned):
    reason: str = s.Reason


class LinkDocument(s.Model):
    document_id: uuid.UUID


class UnlinkDocument(s.Model):
    child_id: uuid.UUID
    reason: str = s.Reason


# ---- master records, orders, batches -------------------------------------------------------------
class StepIn(s.Model):
    instruction: str = Field(min_length=3, max_length=1000)
    kind: Literal["check", "value", "material"]
    unit: str | None = Field(default=None, max_length=20)
    min: float | None = None
    max: float | None = None
    qty: float | None = None
    material_code: str | None = Field(default=None, max_length=30)
    critical: bool = False
    stage: str | None = Field(default=None, max_length=60)
    equipment: str | None = Field(default=None, max_length=100)
    tolerance: float | None = Field(default=None, gt=0, le=50)
    readings: int | None = Field(default=None, ge=1, le=200)
    every_minutes: int | None = Field(default=None, ge=1, le=1440)


class ReconcileIn(s.Model):
    item: str = Field(min_length=2, max_length=100)
    unit: str = Field(min_length=1, max_length=20)
    limit_pct: float | None = Field(default=None, ge=0, le=100)


class MbrIn(s.Model):
    code: str = Field(min_length=2, max_length=30)
    product: str = Field(min_length=2, max_length=200)
    batch_size: Decimal = Field(gt=0, max_digits=14, decimal_places=3)
    unit: str = Field(min_length=1, max_length=20)
    steps: list[StepIn] = Field(min_length=1, max_length=200)
    kind: Literal["manufacturing", "packaging"] = "manufacturing"
    yield_min_pct: Decimal | None = Field(default=None, ge=0, le=200, decimal_places=2)
    yield_max_pct: Decimal | None = Field(default=None, ge=0, le=200, decimal_places=2)
    spec_code: str | None = Field(default=None, max_length=30)
    reconcile: list[ReconcileIn] = Field(default=[], max_length=30)


class OrderIn(s.Model):
    mbr_code: str = Field(min_length=2, max_length=30)
    quantity: Decimal = Field(gt=0, max_digits=14, decimal_places=3)
    due_on: dt.date
    priority: Priority = "normal"
    reference: str | None = Field(default=None, max_length=100)


class OrderChange(WithReason):
    due_on: dt.date
    priority: Priority
    reference: str | None = Field(default=None, max_length=100)


class OrderClose(Versioned):
    note: str = Field(min_length=1, max_length=1000)


class PlanFields(s.Model):
    planned_start: dt.date | None = None
    planned_end: dt.date | None = None
    line_id: uuid.UUID | None = None
    assigned_to: uuid.UUID | None = None


class BatchIn(PlanFields):
    mbr_code: str = Field(min_length=2, max_length=30)
    planned_qty: Decimal | None = Field(default=None, gt=0, max_digits=14, decimal_places=3)
    order_id: uuid.UUID | None = None
    source_batch_id: uuid.UUID | None = None


class PlanIn(PlanFields):
    row_version: int
    reason: str | None = Field(default=None, max_length=1000)


class Clearance(Versioned):
    clearance_note: str = Field(min_length=1, max_length=2000)


class Dispense(s.Model):
    child_id: uuid.UUID
    lot_number: str = Field(min_length=1, max_length=40)
    gross: Quantity | None = None
    tare: Quantity | None = None
    quantity: Quantity | None = None
    asset_id: uuid.UUID | None = None


class RecordStep(s.Model):
    child_id: uuid.UUID
    row_version: int
    value: Decimal | None = None
    lot_number: str | None = Field(default=None, max_length=40)
    gross: Quantity | None = None
    tare: Quantity | None = None
    asset_id: uuid.UUID | None = None
    confirmed: bool = False
    deviation_ref: str | None = Field(default=None, max_length=30)
    comment: str | None = Field(default=None, max_length=1000)


class Reading(s.Model):
    child_id: uuid.UUID
    units: list[Decimal] = Field(min_length=1, max_length=100)
    action: str | None = Field(default=None, max_length=1000)
    asset_id: uuid.UUID | None = None


class CorrectStep(s.Model):
    child_id: uuid.UUID
    new_value: Decimal
    reason: str = s.Reason
    deviation_ref: str | None = Field(default=None, max_length=30)


class Decide(s.Model):
    child_id: uuid.UUID
    approve: bool
    signature: s.SignedIn


class Reconcile(s.Model):
    item: str = Field(min_length=2, max_length=100)
    unit: str | None = Field(default=None, max_length=20)
    issued: Annotated[Decimal, Field(gt=0, max_digits=14, decimal_places=4)]
    used: Quantity = Decimal(0)
    sampled: Quantity = Decimal(0)
    returned: Quantity = Decimal(0)
    destroyed: Quantity = Decimal(0)
    deviation_ref: str | None = Field(default=None, max_length=30)


class SignChild(s.Model):
    child_id: uuid.UUID
    signature: s.SignedIn


class Complete(Versioned):
    yield_qty: Decimal = Field(ge=0, max_digits=14, decimal_places=3)
    yield_deviation: str | None = Field(default=None, max_length=30)
    deviations: list[str] = Field(default=[], max_length=50)


class BatchReview(Signed):
    review_note: str = Field(min_length=1, max_length=2000)


class Release(Signed):
    release: bool
    release_note: str = Field(min_length=1, max_length=2000)


# ---- specifications, samples, results ---------------------------------------------------------------
class TestIn(s.Model):
    name: str = Field(min_length=2, max_length=100)
    method: str | None = Field(default=None, max_length=100)
    unit: str | None = Field(default=None, max_length=20)
    min: float | None = None
    max: float | None = None
    expected: str | None = Field(default=None, max_length=200)
    calc: Literal["external_standard", "titration", "loss_on_drying"] | None = None
    decimals: int | None = Field(default=None, ge=0, le=6)
    replicates: int | None = Field(default=None, ge=1, le=20)
    max_rsd: float | None = Field(default=None, gt=0, le=100)
    instrument: bool = False


class SpecIn(s.Model):
    code: str = Field(min_length=2, max_length=30)
    subject: str = Field(min_length=2, max_length=200)
    material_code: str | None = Field(default=None, max_length=30)
    tests: list[TestIn] = Field(min_length=1, max_length=100)


class SampleIn(s.Model):
    spec_code: str = Field(min_length=2, max_length=30)
    source_kind: Literal["lot", "batch", "stability", "other"]
    source_ref: str = Field(min_length=1, max_length=60)
    sampled_at: dt.datetime | None = None
    sample_type: Literal["raw_material", "packaging_material", "in_process", "bulk", "finished", "stability", "water", "environmental", "cleaning", "other"] | None = None
    sampling_point: str | None = Field(default=None, max_length=200)
    quantity: Annotated[Decimal, Field(gt=0, max_digits=14, decimal_places=3)] | None = None
    unit: str | None = Field(default=None, max_length=20)
    priority: Priority = "normal"
    due_on: dt.date | None = None
    storage: str | None = Field(default=None, max_length=200)
    keep_until: dt.date | None = None
    retained_qty: Quantity | None = None


class Receive(Versioned):
    receipt_note: str = Field(min_length=1, max_length=1000)
    storage: str | None = Field(default=None, max_length=200)


class Assign(s.Model):
    test_key: str | None = Field(default=None, max_length=30)
    assigned_to: uuid.UUID
    due_on: dt.date | None = None


class Retain(Versioned):
    keep_until: dt.date
    retained_qty: Quantity | None = None
    storage: str | None = Field(default=None, max_length=200)


class Dispose(Versioned):
    note: str = Field(min_length=1, max_length=1000)


class ResultValue(s.Model):
    value: Decimal | None = None
    text_value: str | None = Field(default=None, max_length=500)
    replicates: list[Decimal] = Field(default=[], max_length=20)
    inputs: dict[str, float | None] = Field(default={}, max_length=10)


class Result(ResultValue):
    test_key: str = Field(min_length=1, max_length=30)
    asset_id: uuid.UUID | None = None
    reagents: list[uuid.UUID] = Field(default=[], max_length=20)
    comment: str | None = Field(default=None, max_length=1000)


class CorrectResult(ResultValue):
    child_id: uuid.UUID
    reason: str = s.Reason


class Review(Signed):
    approve: bool
    review_note: str | None = Field(default=None, max_length=1000)


# ---- investigations, methods, stability -----------------------------------------------------------------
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


# ---- reagents, reference standards, solutions --------------------------------------------------------------
class ReagentIn(s.Model):
    kind: Literal["reagent", "reference_standard", "working_standard", "volumetric_solution", "mobile_phase", "indicator", "culture_media", "column", "other"]
    name: str = Field(min_length=2, max_length=200)
    source: str = Field(min_length=2, max_length=200)
    source_lot: str | None = Field(default=None, max_length=60)
    lot_number: str | None = Field(default=None, max_length=40)
    parent_id: uuid.UUID | None = None
    preparation: str | None = Field(default=None, max_length=2000)
    received_on: dt.date
    expiry_date: dt.date
    open_days: int | None = Field(default=None, ge=1, le=3650)
    strength: Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=5)] | None = None
    strength_unit: str | None = Field(default=None, max_length=20)
    storage: str | None = Field(default=None, max_length=200)


class ReagentDecide(Signed):
    approve: bool
    note: str | None = Field(default=None, max_length=1000)


class ReagentOpen(Versioned):
    opened_on: dt.date | None = None


class ReagentFinish(Versioned):
    note: str = Field(min_length=1, max_length=1000)


# ---- settings, procedures, files -------------------------------------------------------------------------------
class SettingsIn(WithReason):
    require_production_review: bool
    require_sample_receipt: bool
    require_result_instrument: bool


class ProcedureIn(s.Model):
    subject: Literal["planning", "manufacturing", "packaging", "in_process_control", "sampling", "testing", "oos", "reagents", "stability"]
    document_id: uuid.UUID


class EndLink(s.Model):
    reason: str = s.Reason


class AttachIn(s.Model):
    file_id: uuid.UUID
    title: str = Field(min_length=3, max_length=200)


CREATE: dict[str, type[s.Model]] = {"mbrs": MbrIn, "batches": BatchIn, "specs": SpecIn, "samples": SampleIn, "methods": MethodIn, "studies": StudyIn,
                                    "orders": OrderIn, "reagents": ReagentIn}
STEPS: dict[tuple[str, str], type[s.Model]] = {
    ("orders", "approve"): Versioned, ("orders", "change"): OrderChange, ("orders", "close"): OrderClose, ("orders", "cancel"): WithReason,
    ("mbrs", "approve"): Signed, ("specs", "approve"): Signed,
    ("batches", "plan"): PlanIn, ("batches", "hold"): WithReason, ("batches", "lift_hold"): WithReason,
    ("batches", "clearance"): Clearance, ("batches", "verify_clearance"): Signed, ("batches", "dispense"): Dispense, ("batches", "reading"): Reading,
    ("batches", "record_step"): RecordStep, ("batches", "verify_step"): SignChild,
    ("batches", "correct_step"): CorrectStep, ("batches", "decide_correction"): Decide,
    ("batches", "reconcile"): Reconcile, ("batches", "verify_reconciliation"): SignChild,
    ("batches", "complete"): Complete, ("batches", "review"): BatchReview, ("batches", "release"): Release,
    ("samples", "receive"): Receive, ("samples", "assign"): Assign, ("samples", "enter_result"): Result, ("samples", "correct_result"): CorrectResult, ("samples", "decide_correction"): Decide,
    ("samples", "submit"): Versioned, ("samples", "return"): WithReason, ("samples", "review"): Review, ("samples", "retain"): Retain, ("samples", "dispose"): Dispose,
    ("oos", "phase1"): Phase1, ("oos", "phase2"): Phase2, ("oos", "approve"): Signed, ("oos", "return"): WithReason,
    ("methods", "approve"): Signed,
    ("studies", "approve"): Signed, ("studies", "pull"): Pull, ("studies", "complete"): Conclusion, ("studies", "cancel"): WithReason,
    ("oot", "assess"): Assess, ("oot", "close"): Signed, ("oot", "return"): WithReason,
    ("reagents", "decide"): ReagentDecide, ("reagents", "open"): ReagentOpen, ("reagents", "finish"): ReagentFinish,
    **{(k, "link_document"): LinkDocument for k in ("mbrs", "specs", "methods")}, **{(k, "unlink_document"): UnlinkDocument for k in ("mbrs", "specs", "methods")},
}
