"""/api/v1/governance/{kind}: computerised systems (periodic reviews, audit trail reviews, ALCOA+), the
validation master plan, the AI and model register, and file imports."""

from __future__ import annotations

import datetime as dt
import uuid
from typing import Literal

from pydantic import Field

from app.api import schemas as s
from app.api.v1.records_router import make_router


class Versioned(s.Model):
    row_version: int


class Signed(Versioned):
    signature: s.SignedIn


class Child(s.Model):
    child_id: uuid.UUID


class SignedChild(Child):
    signature: s.SignedIn


class SystemIn(s.Model):
    code: str = Field(min_length=2, max_length=30, pattern=r"^[A-Za-z0-9][A-Za-z0-9-]{1,29}$")
    name: str = Field(min_length=2, max_length=200)
    gamp_category: Literal[1, 3, 4, 5]
    gxp: bool
    owner_id: uuid.UUID
    validated_on: dt.date | None = None
    review_months: int = Field(ge=6, le=60)
    at_review_months: int | None = Field(default=None, ge=1, le=24)


class VmpIn(s.Model):
    code: str = Field(min_length=2, max_length=30, pattern=r"^[A-Za-z0-9][A-Za-z0-9-]{1,29}$")
    title: str = Field(min_length=3, max_length=200)
    kind: Literal["equipment", "utility", "facility", "computer_system", "process", "cleaning", "method"]
    subject_ref: str | None = Field(default=None, max_length=60)
    planned_by_date: dt.date | None = None
    revalidation_months: int | None = Field(default=None, ge=6, le=120)


class ModelIn(s.Model):
    code: str = Field(min_length=2, max_length=30, pattern=r"^[A-Za-z0-9][A-Za-z0-9-]{1,29}$")
    version: str = Field(min_length=1, max_length=30)
    name: str = Field(min_length=3, max_length=200)
    intended_use: str = Field(min_length=10, max_length=2000)
    gmp_use: bool
    learning: bool
    human_review: bool
    generative: bool = False
    hosting: str = Field(min_length=2, max_length=200)
    metric: str = Field(min_length=2, max_length=100)
    threshold: float
    higher_is_better: bool = True


class ImportIn(s.Model):
    source: Literal["bms_alarms", "scada_alarms", "erp_orders"]
    file_name: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1, max_length=5_000_000)


class AddReview(s.Model):
    reviewed_on: dt.date
    outcome: Literal["remains_validated", "actions_needed", "revalidate"]
    summary: str = Field(min_length=1, max_length=5000)
    change_ref: str | None = Field(default=None, max_length=30)


class PlanAtReview(s.Model):
    period_from: dt.date
    period_to: dt.date
    due_date: dt.date


class RecordAtReview(SignedChild):
    outcome: Literal["no_issues", "issues_found"] | None = None
    findings: str = Field(min_length=1, max_length=5000)
    deviation_ref: str | None = Field(default=None, max_length=30)


class AddAlcoa(s.Model):
    assessed_on: dt.date
    scores: dict[str, Literal["met", "partly", "not_met"]]
    actions: str | None = Field(default=None, max_length=5000)
    next_due: dt.date


class WithReason(Versioned):
    reason: str = s.Reason


class VmpStatus(Versioned):
    status: Literal["in_progress", "validated", "withdrawn"]
    validated_on: dt.date | None = None
    report_ref: str | None = Field(default=None, max_length=100)
    reason: str = s.Reason


class Validation(Versioned):
    validation_ref: str = Field(min_length=3, max_length=100)
    validated_on: dt.date


class Monitoring(s.Model):
    period: dt.date
    value: float
    sample_size: int = Field(gt=0, le=10_000_000)


class CloseAlert(Child):
    note: str = Field(min_length=1, max_length=2000)


CREATE: dict[str, type[s.Model]] = {"systems": SystemIn, "vmp": VmpIn, "models": ModelIn, "imports": ImportIn}
STEPS: dict[tuple[str, str], type[s.Model]] = {
    ("systems", "add_review"): AddReview, ("systems", "approve_review"): SignedChild, ("systems", "plan_at_review"): PlanAtReview,
    ("systems", "record_at_review"): RecordAtReview, ("systems", "add_alcoa"): AddAlcoa, ("systems", "approve_alcoa"): SignedChild,
    ("systems", "retire"): WithReason, ("vmp", "status"): VmpStatus,
    ("models", "validation"): Validation, ("models", "approve"): Signed, ("models", "record"): Monitoring,
    ("models", "close_alert"): CloseAlert, ("models", "retire"): WithReason,
}
router = make_router("/api/v1/governance", "governance", "governance", CREATE, STEPS)
