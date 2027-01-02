"""Request and response bodies (Pydantic v2). FastAPI publishes them in the
OpenAPI description, from which the frontend's typed client is generated."""

from __future__ import annotations

import datetime as dt
import uuid
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints

Reason = Field(min_length=3, max_length=500, description="Why the change is made; kept in the audit trail")


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


# ---- auth ------------------------------------------------------------------
class SignInIn(Model):
    company_code: str = Field(min_length=2, max_length=20)
    username: str = Field(min_length=3, max_length=40)
    password: str = Field(min_length=1, max_length=128)


class BadgeSignInIn(Model):
    company_code: str = Field(min_length=2, max_length=20)
    badge: str = Field(min_length=4, max_length=64)
    pin: str = Field(min_length=4, max_length=8)


class StageOut(BaseModel):
    stage: Literal["mfa", "mfa_enrol", "change_password", "done"]


class CodeIn(Model):
    code: str = Field(pattern=r"^\d{6}$")


class MfaEnrolOut(BaseModel):
    secret: str
    uri: str


class PasswordChangeIn(Model):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=1, max_length=128)


class MeOut(BaseModel):
    stage: str
    user: dict[str, Any]
    tenant: dict[str, Any]
    permissions: list[str]
    modules: list[dict[str, Any]]
    session_idle_minutes: int
    signature_needs_code: bool
    branding: dict[str, Any] | None = None  # None: the platform's own look


# ---- administration ----------------------------------------------------------
class UserCreateIn(Model):
    username: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{2,39}$")
    full_name: str = Field(min_length=2, max_length=120)
    email: EmailStr | None = None
    job_title: str | None = Field(default=None, max_length=120)
    department_id: uuid.UUID | None = None
    role_ids: list[uuid.UUID] = []


class UserUpdateIn(Model):
    full_name: str = Field(min_length=2, max_length=120)
    email: EmailStr | None = None
    job_title: str | None = Field(default=None, max_length=120)
    department_id: uuid.UUID | None = None
    row_version: int
    reason: str = Reason


class StatusIn(Model):
    status: Literal["active", "disabled"]
    row_version: int
    reason: str = Reason


class ReasonIn(Model):
    reason: str = Reason


class BadgeIn(Model):
    badge: str = Field(min_length=4, max_length=64)
    pin: str = Field(pattern=r"^\d{4,8}$")
    reason: str = Reason


class AssignRoleIn(Model):
    role_id: uuid.UUID
    department_id: uuid.UUID | None = None
    valid_from: dt.date | None = None
    valid_to: dt.date | None = None


class RoleCreateIn(Model):
    code: str = Field(pattern=r"^[a-z][a-z0-9_]{1,39}$")
    name: str = Field(min_length=2, max_length=80)
    description: str = Field(default="", max_length=500)
    permissions: list[str] = []


class RoleUpdateIn(Model):
    name: str = Field(min_length=2, max_length=80)
    description: str = Field(default="", max_length=500)
    permissions: list[str]
    active: bool = True
    row_version: int
    reason: str = Reason


class SiteIn(Model):
    code: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9-]{0,19}$")
    name: str = Field(min_length=2, max_length=120)
    address: str | None = Field(default=None, max_length=300)


class DepartmentIn(Model):
    code: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9-]{0,19}$")
    name: str = Field(min_length=2, max_length=120)
    site_id: uuid.UUID | None = None


class DepartmentUpdateIn(Model):
    name: str = Field(min_length=2, max_length=120)
    site_id: uuid.UUID | None = None
    active: bool = True
    row_version: int
    reason: str = Reason


class SettingsUpdateIn(Model):
    password_min_length: int | None = Field(default=None, ge=8, le=64)
    password_max_age_days: int | None = Field(default=None, ge=0, le=730)
    password_history: int | None = Field(default=None, ge=0, le=24)
    lockout_threshold: int | None = Field(default=None, ge=3, le=10)
    lockout_minutes: int | None = Field(default=None, ge=5, le=1440)
    session_idle_minutes: int | None = Field(default=None, ge=5, le=240)
    mfa_required: bool | None = None
    signature_second_factor: bool | None = None
    row_version: int
    reason: str = Reason


Colour = Annotated[str, StringConstraints(to_lower=True, pattern=r"^#[0-9A-Fa-f]{6}$")]


class BrandingIn(Model):
    """An empty colour or picture is the platform's own."""
    primary_colour: Colour | None = None
    secondary_colour: Colour | None = None
    accent_colour: Colour | None = None
    font: Literal["system", "arial", "verdana", "georgia"] = "system"
    logo_file_id: uuid.UUID | None = None
    icon_file_id: uuid.UUID | None = None
    row_version: int = Field(ge=0)
    reason: str = Reason


class SignedIn(Model):
    """Credentials for one electronic signature."""
    password: str = Field(min_length=1, max_length=128)
    code: str | None = Field(default=None, pattern=r"^\d{6}$")


class ModuleSetIn(Model):
    enabled: bool
    row_version: int
    reason: str = Reason
    signature: SignedIn


class NumberingIn(Model):
    key: str = Field(pattern=r"^[a-z][a-z0-9_.]{1,39}$")
    pattern: str = Field(min_length=5, max_length=60)
    reset_yearly: bool = False
    counter_scope: str = Field(default="company", pattern="^(company|site|department|site_department)$")


class NumberingUpdateIn(Model):
    pattern: str = Field(min_length=5, max_length=60)
    reset_yearly: bool = False
    counter_scope: str = Field(default="company", pattern="^(company|site|department|site_department)$")
    row_version: int
    reason: str = Reason


class SupportGrantIn(Model):
    clause_ref: str = Field(min_length=2, max_length=80)
    purpose: str = Field(min_length=5, max_length=500)
    days: int = Field(ge=1, le=30)


# ---- platform ----------------------------------------------------------------
class StaffSignInIn(Model):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class ProvisionIn(Model):
    code: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9-]{1,19}$")
    name: str = Field(min_length=2, max_length=160)
    hosting: Literal["cloud", "on_premise"] = "cloud"
    industry: Literal["pharma", "food"] = "pharma"
    time_zone: str = "Africa/Nairobi"
    is_demo: bool = False
    admin_username: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{2,39}$")
    admin_full_name: str = Field(min_length=2, max_length=120)
    admin_email: EmailStr


class TenantStatusIn(Model):
    status: Literal["active", "suspended", "closed"]
    row_version: int
    reason: str = Reason


# ---- documents -----------------------------------------------------------------
class DocumentCreateIn(Model):
    title: str = Field(min_length=3, max_length=200)
    doc_type: Literal["site_master_file", "policy", "quality_manual", "sop", "bmr", "protocol", "specification",
                      "work_instruction", "test_procedure", "form", "logbook_form", "report", "register"]
    department_id: uuid.UUID | None = None
    review_period_months: int = Field(default=24, ge=6, le=60)
    body: str = Field(default="", max_length=200_000)
    change_summary: str = Field(default="First issue", min_length=3, max_length=500)
    file_id: uuid.UUID | None = None
    template_code: str | None = Field(default=None, max_length=60)
    content: dict[str, Any] | None = None
    site_id: uuid.UUID | None = None
    site_wide: bool = False
    restricted: bool = False
    requirement_id: uuid.UUID | None = None  # the line of the coverage register this document answers


class NewVersionIn(Model):
    change_summary: str = Field(min_length=3, max_length=500)
    template_code: str | None = Field(default=None, max_length=60)
    quality_change_id: uuid.UUID | None = None


class DraftUpdateIn(Model):
    title: str = Field(min_length=3, max_length=200)
    body: str = Field(default="", max_length=200_000)
    file_id: uuid.UUID | None = None
    change_summary: str = Field(min_length=3, max_length=500)
    row_version: int
    reason: str = Reason
    content: dict[str, Any] | None = None
    template_code: str | None = Field(default=None, max_length=60)
    quality_change_id: uuid.UUID | None = None


class TransitionIn(Model):
    action: str = Field(pattern=r"^[a-z_]{3,30}$")
    row_version: int
    comment: str | None = Field(default=None, max_length=500)
    effective_from: dt.date | None = None
    signature: SignedIn | None = None


class CopyIn(Model):
    holder: str = Field(min_length=2, max_length=120)
    location: str | None = Field(default=None, max_length=120)


class CopyRetrieveIn(Model):
    lost: bool = False
    row_version: int
    reason: str = Reason


# ---- logbooks ------------------------------------------------------------------
class TemplateCreateIn(Model):
    code: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9-]{1,29}$")
    name: str = Field(min_length=3, max_length=160)
    purpose: str = Field(default="", max_length=500)
    columns: list[dict[str, Any]]
    header: list[dict[str, Any]] = []
    verify_all: bool = False
    layout: dict[str, Any] | None = None
    instructions: str = Field(default="", max_length=8000)
    department_id: uuid.UUID | None = None
    governing_document_id: uuid.UUID | None = None
    form_no: str | None = Field(default=None, max_length=20)
    change_reason: str | None = Field(default=None, max_length=2000)
    quality_change_id: uuid.UUID | None = None


class TemplateUpdateIn(Model):
    name: str = Field(min_length=3, max_length=160)
    purpose: str = Field(default="", max_length=500)
    columns: list[dict[str, Any]]
    header: list[dict[str, Any]] = []
    verify_all: bool = False
    layout: dict[str, Any] | None = None
    instructions: str | None = Field(default=None, max_length=8000)
    department_id: uuid.UUID | None = None
    governing_document_id: uuid.UUID | None = None
    form_no: str | None = Field(default=None, max_length=20)
    change_reason: str | None = Field(default=None, max_length=2000)
    quality_change_id: uuid.UUID | None = None
    row_version: int
    reason: str = Reason


class SignedActionIn(Model):
    row_version: int
    comment: str | None = Field(default=None, max_length=500)
    signature: SignedIn


class FormatVersionIn(Model):
    change_reason: str | None = Field(default=None, max_length=2000)
    quality_change_id: uuid.UUID | None = None


class LogbookOpenIn(Model):
    template_code: str = Field(min_length=2, max_length=30)
    title: str = Field(min_length=3, max_length=160)
    department_id: uuid.UUID | None = None
    location: str | None = Field(default=None, max_length=120)
    header_values: dict[str, str] = {}
    site_id: uuid.UUID | None = None
    asset_id: uuid.UUID | None = None
    keeping: str = Field(default="both", pattern="^(electronic|paper|both)$")
    continues_id: uuid.UUID | None = None


class EntryIn(Model):
    values: dict[str, Any]
    comment: str | None = Field(default=None, max_length=1000)
    corrects_id: uuid.UUID | None = None
    correction_reason: str | None = Field(default=None, max_length=500)


class CloseIn(Model):
    row_version: int
    reason: str = Reason


# ---- training ------------------------------------------------------------------
class CurriculumIn(Model):
    code: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9-]{1,29}$")
    name: str = Field(min_length=3, max_length=160)
    description: str = Field(default="", max_length=500)
    due_days: int = Field(default=14, ge=1, le=180)
    effectiveness_days: int | None = Field(default=None, ge=7, le=365,
                                           description="Days after completion when a supervisor checks the training worked")


class CurriculumLinkIn(Model):
    role_id: uuid.UUID | None = None
    document_id: uuid.UUID | None = None


class LinkEndIn(Model):
    kind: Literal["role", "document"]
    reason: str = Reason


class ManualAssignIn(Model):
    user_id: uuid.UUID
    document_id: uuid.UUID
    due_date: dt.date


class CancelIn(Model):
    row_version: int
    reason: str = Reason


class CompleteIn(Model):
    row_version: int
    answers: dict[str, int] = {}
    signature: SignedIn


class QuestionIn(Model):
    text: str = Field(min_length=6, max_length=500)
    options: list[str] = Field(min_length=2, max_length=6)
    correct: int = Field(ge=0, le=5)


class LayoutIn(Model):
    display_name: str = Field(min_length=2, max_length=160)
    address: str = Field(default="", max_length=300)
    footer_text: str = Field(default="", max_length=120)
    row_version: int
    reason: str = Reason


class QualificationTypeIn(Model):
    code: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9-]{1,29}$")
    name: str = Field(min_length=3, max_length=160)
    description: str = Field(default="", max_length=500)
    valid_months: int = Field(default=12, ge=1, le=60)
    document_id: uuid.UUID | None = None


class QualifyIn(Model):
    user_id: uuid.UUID
    type_id: uuid.UUID
    evidence: str = Field(min_length=3, max_length=1000, description="What the assessor observed")
    signature: SignedIn


class RevokeIn(Model):
    row_version: int
    reason: str = Reason


class VisitIn(Model):
    visitor_name: str = Field(min_length=2, max_length=160)
    organisation: str = Field(default="", max_length=160)
    purpose: str = Field(min_length=3, max_length=300)
    host_id: uuid.UUID
    areas: Literal["office", "non_gmp", "gmp", "clean"]
    badge_no: str | None = Field(default=None, max_length=30)
    health_answers: dict[str, bool]
    briefing_given: bool = False


class EffectivenessIn(Model):
    row_version: int
    effective: bool
    observation: str = Field(min_length=3, max_length=1000)
    signature: SignedIn


class PaperLineIn(Model):
    line_no: int = Field(ge=1, le=500)
    values: dict[str, Any]
    written_by: str = Field(min_length=1, max_length=120, description="Name or initials as written on the paper")
    written_on: dt.date | None = None
    comment: str | None = Field(default=None, max_length=1000)
    corrects_id: uuid.UUID | None = None
    correction_reason: str | None = Field(default=None, max_length=500)


class HandOverIn(Model):
    row_version: int
    blank: bool = False


class ReturnPageIn(Model):
    row_version: int
    reason: str = Reason


class CheckPageIn(Model):
    row_version: int
    signature: SignedIn


# ---- quality --------------------------------------------------------------------------------
class DeviationIn(Model):
    title: str = Field(min_length=5, max_length=200)
    description: str = Field(min_length=10, max_length=5000)
    category: str
    department_id: uuid.UUID | None = None
    location: str | None = Field(default=None, max_length=200)
    batches: list[str] = Field(default=[], max_length=50)
    occurred_at: dt.datetime
    discovered_at: dt.datetime
    immediate_action: str = Field(min_length=3, max_length=2000)


class TriageIn(Model):
    row_version: int
    classification: Literal["minor", "major", "critical"]
    reason: str = Reason
    investigator_id: uuid.UUID
    due_date: dt.date | None = None


class ReassignIn(Model):
    row_version: int
    classification: Literal["minor", "major", "critical"]
    investigator_id: uuid.UUID
    due_date: dt.date
    reason: str = Reason


class SignedReasonIn(Model):
    row_version: int
    reason: str = Reason
    signature: SignedIn


class InvestigationIn(Model):
    row_version: int
    root_cause_method: str | None = None
    root_cause_category: str | None = None
    root_cause: str = Field(default="", max_length=5000)
    product_impact: str = Field(default="", max_length=5000)
    other_batches: str = Field(default="", max_length=2000)
    conclusion: str = Field(default="", max_length=5000)
    no_capa_reason: str | None = Field(default=None, max_length=2000)


class RowVersionIn(Model):
    row_version: int


class CloseDeviationIn(Model):
    row_version: int
    comment: str | None = Field(default=None, max_length=500)
    signature: SignedIn


class CapaIn(Model):
    deviation_id: uuid.UUID | None = None
    source_id: uuid.UUID | None = None
    source_ref: str | None = Field(default=None, max_length=100)
    source: Literal["deviation", "audit", "complaint", "management_review", "other"] = "deviation"
    kind: Literal["corrective", "preventive"]
    action: str = Field(min_length=10, max_length=2000)
    owner_id: uuid.UUID
    due_date: dt.date
    effectiveness_criteria: str = Field(min_length=10, max_length=1000)
    effectiveness_due: dt.date


class ImplementIn(Model):
    row_version: int
    implementation: str = Field(min_length=10, max_length=5000)
    evidence_file_id: uuid.UUID | None = None


class ReplanIn(Model):
    row_version: int
    owner_id: uuid.UUID
    due_date: dt.date
    effectiveness_due: dt.date
    reason: str = Reason


class VerifyCapaIn(Model):
    row_version: int
    effective: bool
    result: str = Field(min_length=10, max_length=2000)
    signature: SignedIn
