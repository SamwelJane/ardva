"""/api/v1/quality/{kind}: change control, complaints, returns, recalls,
suppliers, audits and management reviews. One set of routes; each record type
and step has its own request model, so every body is checked before the
service sees it."""

from __future__ import annotations

import datetime as dt
import uuid
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import Field

from app.api import schemas as s
from app.api.deps import Services, services, token
from app.domain.errors import NotFound
from app.services.common import Pending

router = APIRouter(prefix="/api/v1/quality", tags=["quality records"])
Text = Field(min_length=1, max_length=5000)


class Versioned(s.Model):
    row_version: int


class Signed(Versioned):
    signature: s.SignedIn


class Child(s.Model):
    child_id: uuid.UUID
    row_version: int | None = None


# ---- create -------------------------------------------------------------------------------------------
class ChangeIn(s.Model):
    title: str = Field(min_length=5, max_length=200)
    description: str = Field(min_length=10, max_length=5000)
    justification: str = Field(min_length=10, max_length=2000)
    change_type: Literal["process", "equipment", "facility", "document", "material", "supplier", "computer_system",
                         "organisation", "other"]
    temporary_until: dt.date | None = None
    department_id: uuid.UUID | None = None


class ComplaintIn(s.Model):
    received_at: dt.datetime
    channel: Literal["phone", "email", "letter", "visit", "distributor", "regulator", "other"]
    complainant: str = Field(min_length=2, max_length=200)
    contact: str | None = Field(default=None, max_length=200)
    product: str = Field(min_length=2, max_length=200)
    batch: str | None = Field(default=None, max_length=40)
    description: str = Field(min_length=10, max_length=5000)
    category: Literal["quality", "packaging", "labelling", "efficacy", "adverse_event", "suspected_falsified", "other"]
    adverse_event: bool = False


class ReturnIn(s.Model):
    customer: str = Field(min_length=2, max_length=200)
    product: str = Field(min_length=2, max_length=200)
    batch: str = Field(min_length=1, max_length=40)
    quantity: Decimal = Field(gt=0, max_digits=14, decimal_places=3)
    unit: str = Field(min_length=1, max_length=20)
    reason: str = Field(min_length=5, max_length=2000)
    complaint_number: str | None = Field(default=None, max_length=30)
    packaging_intact: bool
    storage_assured: bool
    received_at: dt.datetime


class RecallIn(s.Model):
    product: str = Field(min_length=2, max_length=200)
    batches: list[str] = Field(min_length=1, max_length=50)
    reason: str = Field(min_length=10, max_length=5000)
    recall_class: Literal["I", "II", "III"]
    recall_level: Literal["wholesale", "pharmacy", "patient"]
    is_mock: bool = False
    complaint_id: uuid.UUID | None = None
    deviation_id: uuid.UUID | None = None


class SupplierIn(s.Model):
    name: str = Field(min_length=2, max_length=200)
    kind: Literal["active_substance", "excipient", "packaging", "service", "laboratory", "equipment", "distributor", "other"]
    address: str = Field(default="", max_length=500)
    materials: str = Field(min_length=3, max_length=1000)
    risk: Literal["low", "medium", "high"]


class AuditIn(s.Model):
    kind: Literal["internal", "supplier", "inspection", "client"]
    title: str = Field(min_length=5, max_length=200)
    scope: str = Field(min_length=5, max_length=2000)
    department_id: uuid.UUID | None = None
    supplier_id: uuid.UUID | None = None
    auditor: str = Field(min_length=2, max_length=200)
    lead_auditor_id: uuid.UUID | None = None
    planned_on: dt.date


class ReviewIn(s.Model):
    period_from: dt.date
    period_to: dt.date


CREATE: dict[str, type[s.Model]] = {"changes": ChangeIn, "complaints": ComplaintIn, "returns": ReturnIn, "recalls": RecallIn,
          "suppliers": SupplierIn, "audits": AuditIn, "reviews": ReviewIn}


# ---- steps --------------------------------------------------------------------------------------------
class Assess(Versioned):
    risk: Literal["low", "medium", "high"] | None = None
    impact_assessment: str = Field(default="", max_length=5000)
    regulatory_impact: bool | None = None
    validation_needed: bool | None = None
    training_needed: bool | None = None
    documents_affected: str | None = Field(default=None, max_length=2000)


class WithReason(Versioned):
    reason: str = s.Reason


class Decide(Signed):
    approve: bool
    reason: str | None = Field(default=None, max_length=500)


class AddAction(s.Model):
    description: str = Field(min_length=5, max_length=1000)
    owner_id: uuid.UUID
    due_date: dt.date


class ChildNote(Child):
    note: str = Field(min_length=1, max_length=2000)


class Implemented(Versioned):
    implemented_note: str = Field(min_length=1, max_length=5000)


class CloseChange(Signed):
    review_text: str = Text


class TriageComplaint(Versioned):
    classification: Literal["minor", "major", "critical"]
    investigator_id: uuid.UUID
    due_date: dt.date | None = None


class SaveComplaint(Versioned):
    batch_record_reviewed: bool | None = None
    retained_sample_tested: bool | None = None
    finding: Literal["confirmed", "not_confirmed", "inconclusive"] | None = None
    root_cause: str | None = Field(default=None, max_length=5000)
    conclusion: str | None = Field(default=None, max_length=5000)
    pv_reference: str | None = Field(default=None, max_length=60)
    deviation_number: str | None = Field(default=None, max_length=30)


class CloseComplaint(Signed):
    response: str = Text
    responded_on: dt.date


class DecideReturn(Signed):
    disposition: Literal["return_to_stock", "destroy", "retain_for_investigation"]
    justification: str = Text


class CompleteReturn(Versioned):
    completed_note: str = Text


class DecideRecall(Signed):
    recall: bool
    decision_note: str = Text
    authority_notified_at: dt.datetime | None = None
    authority_reference: str | None = Field(default=None, max_length=100)


class NoBody(s.Model):
    pass


class AddContact(s.Model):
    customer: str = Field(min_length=2, max_length=200)
    batch: str = Field(min_length=1, max_length=40)
    quantity_supplied: Decimal = Field(gt=0, max_digits=14, decimal_places=3)


class UpdateContact(Child):
    notified: bool = False
    quantity_returned: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=3)
    note: str | None = Field(default=None, max_length=500)


class CloseRecall(Signed):
    quantity_distributed: Decimal = Field(ge=0, max_digits=14, decimal_places=3)
    quantity_recovered: Decimal = Field(ge=0, max_digits=14, decimal_places=3)
    effectiveness: str = Text


class ApproveSupplier(Signed):
    conditional: bool = False
    qualification_basis: str = Text
    quality_agreement_on: dt.date | None = None
    conditions: str | None = Field(default=None, max_length=2000)
    next_review: dt.date


class SignedReason(Signed):
    reason: str = s.Reason


class ReportAudit(Versioned):
    conducted_from: dt.date
    conducted_to: dt.date
    summary: str = Text


class AddFinding(s.Model):
    classification: Literal["critical", "major", "minor", "observation"]
    requirement: str = Field(min_length=3, max_length=300)
    description: str = Field(min_length=10, max_length=5000)
    owner_id: uuid.UUID
    due_date: dt.date


class Respond(Child):
    response: str = Text


class Judge(Child):
    accept: bool
    close_note: str = Text


class HoldReview(Versioned):
    held_on: dt.date
    attendees: str = Field(min_length=3, max_length=1000)
    conclusions: str = Text
    decisions: str = Text


STEPS: dict[tuple[str, str], type[s.Model]] = {
    ("changes", "assess"): Assess, ("changes", "return"): WithReason, ("changes", "decide"): Decide,
    ("changes", "add_action"): AddAction, ("changes", "action_done"): ChildNote, ("changes", "action_cancel"): ChildNote,
    ("changes", "implemented"): Implemented, ("changes", "close"): CloseChange,
    ("complaints", "triage"): TriageComplaint, ("complaints", "save"): SaveComplaint, ("complaints", "submit"): Versioned,
    ("complaints", "return"): WithReason, ("complaints", "close"): CloseComplaint,
    ("returns", "decide"): DecideReturn, ("returns", "complete"): CompleteReturn,
    ("recalls", "decide"): DecideRecall, ("recalls", "add_contact"): AddContact, ("recalls", "fill_from_shipments"): NoBody, ("recalls", "update_contact"): UpdateContact,
    ("recalls", "close"): CloseRecall,
    ("suppliers", "approve"): ApproveSupplier, ("suppliers", "disqualify"): SignedReason,
    ("audits", "report"): ReportAudit, ("audits", "cancel"): WithReason, ("audits", "add_finding"): AddFinding,
    ("audits", "respond"): Respond, ("audits", "judge"): Judge, ("audits", "close"): Signed,
    ("reviews", "refresh"): Versioned, ("reviews", "hold"): HoldReview, ("reviews", "approve"): Signed,
}


@router.get("/{kind}")
def list_records(kind: str, request: Request, open_only: bool = False, search: str | None = None,
                 svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.quality_records.records(db, st.principal, kind, open_only=open_only, search=search)


@router.post("/{kind}", status_code=201)
async def create(kind: str, request: Request, svc: Services = Depends(services)):
    model = CREATE.get(kind)
    if model is None:
        raise NotFound("There is no such kind of quality record.")
    body = model.model_validate(await request.json())
    with svc.auth.request(token(request)) as (db, st):
        return svc.quality_records.create(db, st.principal, kind, body.model_dump())


@router.get("/{kind}/{record_id}")
def get(kind: str, record_id: uuid.UUID, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.quality_records.get(db, st.principal, kind, record_id)


@router.post("/{kind}/{record_id}/{action}")
async def act(kind: str, record_id: uuid.UUID, action: str, request: Request, svc: Services = Depends(services)):
    model = STEPS.get((kind, action))
    if model is None:
        raise NotFound("There is no such step for this record.")
    body = model.model_validate(await request.json())
    pending = Pending()
    with svc.auth.request(token(request)) as (db, st):
        out = svc.quality_records.act(db, st, kind, record_id, action, body.model_dump(), pending)
    pending.raise_if_any()
    return out
