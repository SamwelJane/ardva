"""What the third part of the engineering API accepts: areas, standards, impact assessments, permits, planning, checklists, tests, links."""

from __future__ import annotations

import datetime as dt
import uuid
from decimal import Decimal
from typing import Literal

from pydantic import AwareDatetime, Field

from app.api import schemas as s

Role = Literal["procedure", "manual", "drawing", "specification", "protocol", "report", "other"]


class Reason(s.Model):
    reason: str = s.Reason


class Versioned(s.Model):
    row_version: int


class Reasoned(Versioned):
    reason: str = s.Reason


class Signed(Versioned):
    signature: s.SignedIn


class ChildReason(Reason):
    child_id: uuid.UUID


# ---- areas, standards ----------------------------------------------------------------------------------
class AreaFields(s.Model):
    name: str = Field(min_length=2, max_length=120)
    parent_id: uuid.UUID | None = None
    grade: Literal["A", "B", "C", "D", "CNC"] | None = None
    purpose: str | None = Field(default=None, max_length=300)
    department_id: uuid.UUID | None = None


class AreaIn(AreaFields):
    code: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9-]{0,29}$")
    kind: Literal["site", "building", "floor", "room"]


class AreaUpdate(AreaFields, Reasoned):
    pass


class Active(Reasoned):
    active: bool


class StandardIn(s.Model):
    name: str = Field(min_length=3, max_length=200)
    measures: str = Field(min_length=3, max_length=200)
    serial_no: str | None = Field(default=None, max_length=100)
    range_text: str | None = Field(default=None, max_length=200)


class CertificateIn(s.Model):
    certificate_no: str = Field(min_length=2, max_length=100)
    issued_by: str = Field(min_length=2, max_length=200)
    traceable_to: str = Field(min_length=2, max_length=200)
    uncertainty: str | None = Field(default=None, max_length=200)
    calibrated_on: dt.date
    valid_until: dt.date


class StandardStatus(Reasoned):
    status: Literal["active", "withdrawn"]


# ---- assets ---------------------------------------------------------------------------------------------
class AssetDetails(Reasoned):
    location: str = Field(min_length=1, max_length=100)
    area_id: uuid.UUID | None = None
    parent_number: str | None = Field(default=None, max_length=30)
    owner_id: uuid.UUID | None = None
    supplier_id: uuid.UUID | None = None
    department_id: uuid.UUID | None = None
    intended_use: str | None = Field(default=None, max_length=1000)
    specification: str | None = Field(default=None, max_length=5000)
    installed_on: dt.date | None = None
    commissioned_on: dt.date | None = None
    warranty_until: dt.date | None = None
    replace_on: dt.date | None = None


class Rate(Versioned):
    criticality: Literal["high", "medium", "low"]
    criticality_basis: str = Field(min_length=5, max_length=1000)


class RequirementIn(s.Model):
    ref: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9.-]{0,29}$")
    text: str = Field(min_length=5, max_length=2000)
    critical: bool = False


class PartIn(s.Model):
    material_id: uuid.UUID
    quantity: Decimal = Field(gt=0, max_digits=14, decimal_places=3)
    note: str | None = Field(default=None, max_length=300)


class CleaningPlanIn(s.Model):
    cleaning_type: Literal["routine", "major"]
    every_hours: int = Field(ge=1, le=8784)
    starts_at: AwareDatetime | None = None
    sop_ref: str = Field(min_length=3, max_length=60)
    agent: str | None = Field(default=None, max_length=200)
    hold_hours: int = Field(ge=1, le=2160)


class LinkDocument(s.Model):
    document_id: uuid.UUID
    role: Role = "procedure"


class ProcedureIn(LinkDocument):
    subject: Literal["maintenance", "calibration", "qualification", "monitoring", "cleaning", "pest", "waste", "permits"]


# ---- qualification tests, impact assessments ----------------------------------------------------------------
class TestValues(s.Model):
    result: str = Field(min_length=1, max_length=2000)
    outcome: Literal["pass", "fail"]
    evidence_ref: str | None = Field(default=None, max_length=200)
    deviation_ref: str | None = Field(default=None, max_length=30)


class TestIn(TestValues):
    title: str = Field(min_length=3, max_length=300)
    criterion: str = Field(min_length=3, max_length=1000)
    requirement_ref: str | None = Field(default=None, max_length=30)


class TestCorrect(TestValues, ChildReason):
    row_version: int


class ImpactIn(s.Model):
    asset_number: str = Field(min_length=2, max_length=30)
    description: str = Field(min_length=5, max_length=2000)
    event_on: dt.date
    blocks_use: bool


class AssessImpact(Versioned):
    assessment: str = Field(min_length=1, max_length=5000)
    conclusion: Literal["no_effect", "recalibrate", "requalify", "both"]
    batches: list[str] = Field(default=[], max_length=500)
    deviation_ref: str | None = Field(default=None, max_length=30)


# ---- permits, work --------------------------------------------------------------------------------------------
class Isolation(s.Model):
    point: str = Field(min_length=2, max_length=200)
    method: str = Field(min_length=2, max_length=200)
    lock: str | None = Field(default=None, max_length=60)


class PermitIn(s.Model):
    work_order_number: str = Field(min_length=2, max_length=30)
    kind: Literal["isolation", "electrical", "hot_work", "confined_space", "height", "chemical", "other"]
    hazards: str = Field(min_length=5, max_length=2000)
    precautions: str = Field(min_length=5, max_length=2000)
    isolations: list[Isolation] = Field(default=[], max_length=50)
    valid_from: AwareDatetime
    valid_to: AwareDatetime


class ClosePermit(Versioned):
    all_clear: bool
    close_note: str = Field(min_length=5, max_length=1000)


class PlanWork(Versioned):
    assigned_to: uuid.UUID | None = None
    planned_on: dt.date | None = None
    due_on: dt.date | None = None
    planned_hours: Decimal | None = Field(default=None, gt=0, le=1000, max_digits=6, decimal_places=2)
    permit_needed: bool = False
    contractor_id: uuid.UUID | None = None
    plan_note: str | None = Field(default=None, max_length=1000)


class LabourIn(s.Model):
    person_id: uuid.UUID | None = None
    outside: str | None = Field(default=None, max_length=200)
    worked_on: dt.date
    hours: Decimal = Field(gt=0, le=24, max_digits=4, decimal_places=2)
    note: str | None = Field(default=None, max_length=500)


class CheckAnswer(s.Model):
    child_id: uuid.UUID
    result: Literal["ok", "not_ok", "not_applicable"]
    remark: str | None = Field(default=None, max_length=1000)


class Plain(s.Model):
    pass


class PointPlace(Reasoned):
    asset_number: str | None = Field(default=None, max_length=30)
    area_id: uuid.UUID | None = None


class StationPlan(Reasoned):
    check_days: int | None = Field(default=None, ge=1, le=366)
    area_id: uuid.UUID | None = None


CREATE: dict[str, type[s.Model]] = {"areas": AreaIn, "standards": StandardIn, "impacts": ImpactIn, "permits": PermitIn}
STEPS: dict[tuple[str, str], type[s.Model]] = {
    ("areas", "update"): AreaUpdate, ("areas", "active"): Active, ("areas", "link_document"): LinkDocument, ("areas", "unlink_document"): ChildReason,
    ("standards", "add_certificate"): CertificateIn, ("standards", "status"): StandardStatus,
    ("impacts", "assess"): AssessImpact, ("impacts", "return"): Reasoned, ("impacts", "close"): Signed,
    ("permits", "issue"): Signed, ("permits", "refuse"): Reasoned, ("permits", "close"): ClosePermit,
    ("assets", "details"): AssetDetails, ("assets", "rate"): Rate, ("assets", "add_requirement"): RequirementIn, ("assets", "end_requirement"): ChildReason,
    ("assets", "add_part"): PartIn, ("assets", "end_part"): ChildReason, ("assets", "add_cleaning_plan"): CleaningPlanIn, ("assets", "end_cleaning_plan"): ChildReason,
    ("assets", "link_document"): LinkDocument, ("assets", "unlink_document"): ChildReason,
    ("qualifications", "add_test"): TestIn, ("qualifications", "correct_test"): TestCorrect,
    ("work_orders", "plan"): PlanWork, ("work_orders", "hold"): Reasoned, ("work_orders", "resume"): Versioned, ("work_orders", "add_labour"): LabourIn,
    ("work_orders", "check"): CheckAnswer, ("work_orders", "check_rest"): Plain,
    ("points", "place"): PointPlace, ("stations", "plan"): StationPlan,
}
