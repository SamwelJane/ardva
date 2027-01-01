"""What a controlled configuration version may contain: the identity of the
company, its sites and departments, the QMS settings, a document template and
an adopted standard form. The same models check a proposal and feed the
renderers, so what is approved is what is printed."""

from __future__ import annotations

import datetime as dt
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from .errors import Invalid
from .numbering import validate_pattern

CODE = r"^[A-Z0-9][A-Z0-9-]{0,19}$"


class M(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Licence(M):
    authority: str = Field(min_length=2, max_length=120)
    number: str = Field(min_length=1, max_length=80)
    kind: str = Field(default="", max_length=80)
    valid_to: dt.date | None = None


class Company(M):
    legal_name: str = Field(min_length=2, max_length=160)
    trading_name: str = Field(default="", max_length=160)
    registration_no: str = Field(default="", max_length=60)
    tax_no: str = Field(default="", max_length=60)
    registered_address: str = Field(default="", max_length=400)
    postal_address: str = Field(default="", max_length=400)
    phone: str = Field(default="", max_length=60)
    email: str = Field(default="", max_length=160, pattern=r"^$|^[^@\s]+@[^@\s]+\.[^@\s]+$")
    website: str = Field(default="", max_length=160)
    licences: list[Licence] = Field(default_factory=list, max_length=20)
    logo_file_id: str | None = None
    main_site_id: str | None = None
    # Which name heads the pages, and what stands under it.
    print_name: Literal["legal", "trading"] = "legal"


class Site(M):
    code: str = Field(pattern=CODE)
    name: str = Field(min_length=2, max_length=160)
    address: str | None = Field(default=None, max_length=400)
    postal_address: str | None = Field(default=None, max_length=400)
    phone: str | None = Field(default=None, max_length=60)
    email: str | None = Field(default=None, max_length=160)
    licences: list[Licence] = Field(default_factory=list, max_length=20)


class Department(M):
    code: str = Field(pattern=CODE)
    name: str = Field(min_length=2, max_length=160)


# ---- QMS settings ---------------------------------------------------------------------------------
class Numbering(M):
    label: str = Field(default="", max_length=80)
    pattern: str = Field(min_length=3, max_length=60)
    reset_yearly: bool = False
    scope: Literal["company", "site", "department", "site_department"] = "company"

    @model_validator(mode="after")
    def _check(self) -> "Numbering":
        try:
            validate_pattern(self.pattern, reset_yearly=self.reset_yearly, scope=self.scope)
        except Invalid as e:
            raise ValueError(e.message) from None
        return self


class Klass(M):
    code: str = Field(min_length=1, max_length=20)
    name: str = Field(min_length=1, max_length=60)
    definition: str = Field(default="", max_length=600)
    n: int | None = Field(default=None, ge=1, le=730)
    unit: Literal["days", "months"] = "days"
    depth: str = Field(default="", max_length=80)


class Step(M):
    label: str = Field(min_length=3, max_length=60)
    meaning: Literal["reviewed", "approved"] = "reviewed"
    role: str | None = Field(default=None, max_length=60)
    user_id: str | None = None
    # The head of the department (or the head's deputy) signs this step.
    department_head: bool = False
    due_days: int | None = Field(default=None, ge=1, le=90)


class Chain(M):
    """An approval chain. The first that fits is used: its document types and
    departments both have to match (an empty list matches all)."""
    name: str = Field(min_length=2, max_length=80)
    doc_types: list[str] = Field(default_factory=list)
    department_ids: list[str] = Field(default_factory=list)
    site_ids: list[str] = Field(default_factory=list)
    steps: list[Step] = Field(min_length=1, max_length=8)

    @model_validator(mode="after")
    def _ends_with_approval(self) -> "Chain":
        if self.steps[-1].meaning != "approved":
            raise ValueError("the last step of a chain approves")
        return self


class Band(M):
    name: str = Field(min_length=2, max_length=80)
    low: int = Field(ge=1)
    high: int = Field(ge=1)
    action: str = Field(default="", max_length=300)
    tone: Literal["good", "warn", "bad"] = "warn"


class Risk(M):
    severity: list[str] = Field(min_length=3, max_length=10)
    occurrence: list[str] = Field(min_length=3, max_length=10)
    detectability: list[str] = Field(min_length=3, max_length=10)
    bands: list[Band] = Field(min_length=2, max_length=6)

    @model_validator(mode="after")
    def _cover(self) -> "Risk":
        top = len(self.severity) * len(self.occurrence) * len(self.detectability)
        at = 1
        for b in self.bands:
            if b.low != at or b.high < b.low:
                raise ValueError(f"the risk bands follow each other without a gap: '{b.name}' should start at {at}")
            at = b.high + 1
        if at != top + 1:
            raise ValueError(f"the risk bands should end at {top}, the highest possible score")
        return self

    def band(self, score: int) -> Band:
        return next(b for b in self.bands if b.low <= score <= b.high)


class Review(M):
    period_months: int = Field(default=24, ge=1, le=120)
    period_by_type: dict[str, int] = Field(default_factory=dict)
    window_days: int = Field(default=30, ge=0, le=180)
    extensions_allowed: int = Field(default=1, ge=0, le=3)
    extension_months: int = Field(default=12, ge=1, le=36)
    index_review_months: int = Field(default=3, ge=1, le=12)


class Editions(M):
    label: str = Field(default="Edition", min_length=2, max_length=30)
    digits: int = Field(default=3, ge=1, le=4)
    first: int = Field(default=0, ge=0, le=1)


class Forms(M):
    # {SOP} the number of the governing procedure, {F} the form number, {V} its version.
    format_no: str = Field(default="{SOP}/F-{F}.{V}", min_length=3, max_length=60)
    annexure_label: Literal["roman", "number", "letter"] = "roman"

    @field_validator("format_no")
    @classmethod
    def _parts(cls, v: str) -> str:
        if "{SOP}" not in v or "{F}" not in v:
            raise ValueError("the format number needs {SOP} and {F}")
        return v


class Mark(M):
    """What is stamped on a print, and where."""
    words: str = Field(min_length=3, max_length=60)
    colour: str = Field(default="#B42318", pattern=r"^#[0-9A-Fa-f]{6}$")
    position: Literal["upper_left", "upper_right", "centre", "lower_left", "lower_right"] = "upper_left"


MARKS = {"master": {"words": "MASTER COPY", "colour": "#7C3AED", "position": "upper_right"},
         "controlled": {"words": "CONTROLLED COPY", "colour": "#15803D", "position": "upper_left"},
         "uncontrolled": {"words": "UNCONTROLLED COPY", "colour": "#1D4ED8", "position": "lower_left"},
         "superseded": {"words": "SUPERSEDED COPY", "colour": "#B42318", "position": "centre"}}


class QmsSettings(M):
    numbering: dict[str, Numbering] = Field(default_factory=dict)
    classes: dict[Literal["change", "deviation", "complaint", "recall", "finding"], list[Klass]] = Field(default_factory=dict)
    deadlines: dict[str, Klass] = Field(default_factory=dict)
    document_chains: list[Chain] = Field(default_factory=list, max_length=60)
    template_steps: list[Step] = Field(min_length=1, max_length=8)
    configuration_steps: list[Step] = Field(min_length=1, max_length=8)
    # Kinds of configuration change that need an approved eQMS change control behind them.
    change_control_for: list[Literal["company", "site", "department", "qms_settings", "document_template", "form"]] = Field(default_factory=list)
    risk: Risk
    review: Review = Field(default_factory=Review)
    editions: Editions = Field(default_factory=Editions)
    forms: Forms = Field(default_factory=Forms)
    marks: dict[Literal["master", "controlled", "uncontrolled", "superseded"], Mark] = Field(default_factory=dict)

    def mark(self, kind: str) -> Mark:
        return self.marks.get(kind) or Mark.model_validate(MARKS[kind])  # type: ignore[call-overload]

    @field_validator("numbering")
    @classmethod
    def _keys(cls, v: dict[str, Numbering]) -> dict[str, Numbering]:
        import re
        for k in v:
            if not re.match(r"^[a-z][a-z0-9_.]{1,39}$", k):
                raise ValueError(f"'{k}' is not a kind of number")
        return v

    @field_validator("template_steps", "configuration_steps")
    @classmethod
    def _last(cls, v: list[Step]) -> list[Step]:
        if v[-1].meaning != "approved":
            raise ValueError("the last step approves")
        return v


# ---- document templates ------------------------------------------------------------------------------
HEADER_FIELDS = {
    "company": "Company", "site": "Site", "address": "Site address", "department": "Department", "title": "Title",
    "number": "Document no.", "edition": "Edition", "effective": "Effective date", "review": "Review date",
    "supersedes": "Supersedes", "page": "Page", "type": "Document type", "template": "Template",
}
FOOTER_FIELDS = {"text": "Footer text", "number": "Document no. and edition", "page": "Page", "copy": "Copy mark", "printed": "Printed by and when"}
SECTION_KINDS = ("text", "table", "abbreviations", "references", "revision_history", "annexures", "signatures", "distribution")


class Page(M):
    size: Literal["A4", "A5", "A3", "Letter"] = "A4"
    orientation: Literal["portrait", "landscape"] = "portrait"
    top: float = Field(default=15, ge=5, le=50)
    right: float = Field(default=15, ge=5, le=50)
    bottom: float = Field(default=15, ge=5, le=50)
    left: float = Field(default=20, ge=5, le=60)


class Font(M):
    family: Literal["sans", "serif"] = "sans"
    size: float = Field(default=10, ge=8, le=14)
    heading_size: float = Field(default=12, ge=9, le=20)
    line_spacing: float = Field(default=1.3, ge=1.0, le=2.0)


class Header(M):
    logo: Literal["left", "right", "none"] = "left"
    fields: list[Literal[tuple(HEADER_FIELDS)]] = Field(min_length=2, max_length=13)  # type: ignore[valid-type]
    per_row: int = Field(default=2, ge=1, le=4)
    labels: dict[str, str] = Field(default_factory=dict)

    @field_validator("fields")
    @classmethod
    def _needed(cls, v: list[str]) -> list[str]:
        if len(set(v)) != len(v):
            raise ValueError("a header field appears once")
        for need in ("number", "title", "page"):
            if need not in v:
                raise ValueError(f"the header needs the field '{HEADER_FIELDS[need]}', so a loose page can be identified")
        return v


class Footer(M):
    text: str = Field(default="", max_length=300)
    fields: list[Literal[tuple(FOOTER_FIELDS)]] = Field(default_factory=lambda: ["text", "copy", "printed"])  # type: ignore[valid-type]


class TableStyle(M):
    columns: list[str] = Field(default_factory=list, max_length=12)
    rows: int = Field(default=3, ge=1, le=40)
    borders: Literal["all", "horizontal", "none"] = "all"
    header_shade: bool = True


class Section(M):
    title: str = Field(min_length=2, max_length=120)
    kind: Literal[SECTION_KINDS] = "text"  # type: ignore[valid-type]
    required: bool = True
    guidance: str = Field(default="", max_length=1000)
    page_break_before: bool = False
    table: TableStyle | None = None


class SignatureRow(M):
    label: str = Field(min_length=3, max_length=60)
    # Which signature of the version stands here: the author's, or a step of the approval chain (counted from 1).
    step: int = Field(ge=0, le=8)


class Template(M):
    name: str = Field(min_length=3, max_length=120)
    description: str = Field(default="", max_length=400)
    doc_types: list[str] = Field(min_length=1, max_length=20)
    department_ids: list[str] = Field(default_factory=list)
    page: Page = Field(default_factory=Page)
    font: Font = Field(default_factory=Font)
    header: Header
    footer: Footer = Field(default_factory=Footer)
    sections: list[Section] = Field(min_length=1, max_length=40)
    numbering: Literal["decimal", "decimal_dot", "letter", "none"] = "decimal"
    bullets: Literal["disc", "dash", "square"] = "disc"
    signature_rows: list[SignatureRow] = Field(default_factory=list, max_length=9)
    signatures_at: Literal["first_page", "end"] = "end"
    edition_label: str = Field(default="Edition", max_length=30)
    end_line: str = Field(default="", max_length=80)
    extra_sections: bool = True

    @model_validator(mode="after")
    def _sections(self) -> "Template":
        titles = [s.title.lower() for s in self.sections]
        if len(set(titles)) != len(titles):
            raise ValueError("two sections have the same title")
        return self


class Form(M):
    title: str = Field(min_length=3, max_length=160)
    document_id: str | None = None  # the governing procedure in the document register
    form_no: str = Field(default="", max_length=20)
    format_no: str = Field(default="", max_length=80)
    version: int = Field(default=1, ge=0, le=999)
    orientation: Literal["portrait", "landscape"] = "portrait"
    columns: list[str] = Field(default_factory=list, max_length=20)
    note: str = Field(default="", max_length=400)
    active: bool = True


KINDS: dict[str, type[M]] = {"company": Company, "site": Site, "department": Department, "qms_settings": QmsSettings,
                             "document_template": Template, "form": Form}


def check(kind: str, content: dict[str, Any]) -> dict[str, Any]:
    """The content as it will be stored, or Invalid with one message per field."""
    model = KINDS.get(kind)
    if model is None:
        raise Invalid("There is no such kind of configuration.", code="bad_kind")
    try:
        return model.model_validate(content).model_dump(mode="json")
    except ValidationError as e:
        fields = {".".join(str(p) for p in x["loc"]) or kind: x["msg"].removeprefix("Value error, ") for x in e.errors()}
        first = next(iter(fields.items()))
        raise Invalid(f"{first[0].replace('_', ' ')}: {first[1]}", code="bad_configuration", details={"fields": fields}) from None


def differences(before: Any, after: Any, path: str = "") -> list[dict[str, Any]]:
    """Every value that is different, with its place: what a reviewer reads instead of two long texts."""
    if isinstance(before, dict) and isinstance(after, dict):
        out: list[dict[str, Any]] = []
        for k in [*before, *(k for k in after if k not in before)]:
            out += differences(before.get(k), after.get(k), f"{path}.{k}" if path else str(k))
        return out
    if isinstance(before, list) and isinstance(after, list) and any(isinstance(x, (dict, list)) for x in [*before, *after]):
        out = []
        for i in range(max(len(before), len(after))):
            out += differences(before[i] if i < len(before) else None, after[i] if i < len(after) else None, f"{path}[{i + 1}]")
        return out
    empty: tuple[Any, ...] = (None, "", [], {})
    if before == after or (before in empty and after in empty):
        return []
    return [{"field": path, "before": before, "after": after}]


# ---- starting points -------------------------------------------------------------------------------------
def starting_settings(patterns: dict[str, dict[str, Any]] | None = None) -> dict[str, Any]:
    """A proposal to begin from, taken from the Ad reference specification. Nothing here applies to a company
    until its own people have reviewed and approved it."""
    d = lambda c, n, t, k=30, u="days": {"code": c, "name": n, "definition": t, "n": k, "unit": u}  # noqa: E731
    return QmsSettings.model_validate({
        "numbering": patterns or {},
        "classes": {
            "change": [d("high", "Major", "Affects critical attributes of a system, facility, material, product, procedure or process; may significantly affect quality and safety", 2, "months"),
                       d("medium", "Moderate", "May affect identity, quality, purity, strength, stability, safety, efficacy or physical characteristics of the product", 2, "months"),
                       d("low", "Minor", "No effect on identity, quality, purity, strength, stability, safety, efficacy or physical characteristics", 14)],
            "deviation": [d("critical", "Critical", "Affects a quality attribute, critical parameter or critical equipment; harm to the patient highly probable"),
                          d("major", "Major", "Affects a quality attribute, critical parameter or critical equipment; harm to the patient unlikely"),
                          d("minor", "Minor", "No effect on a quality attribute, critical parameter or critical equipment")],
            "complaint": [d("critical", "Critical", "Defects that can cause irreversible or life-threatening harm", 28),
                          d("major", "Major", "Defects with health consequences that are not life-threatening", 28),
                          d("minor", "Minor", "Defects with no risk to the patient", 28)],
            "recall": [{"code": "I", "name": "Class I", "definition": "Potentially life-threatening; serious irreversible harm or death probable", "depth": "Patient"},
                       {"code": "II", "name": "Class II", "definition": "Temporary or reversible harm, or serious harm only remotely probable", "depth": "Wholesale and pharmacy"},
                       {"code": "III", "name": "Class III", "definition": "No significant hazard to health", "depth": "Wholesale and pharmacy"}],
            "finding": [d("critical", "Critical", "Has produced, or leads to a significant risk of producing, a product harmful to the patient", 2),
                        d("major", "Major", "May produce a product that does not meet its marketing authorisation, or a major departure from GMP"),
                        d("minor", "Minor", "A departure from GMP that is neither critical nor major"),
                        d("observation", "Observation", "Not a departure from GMP; a point to improve")]},
        "deadlines": {
            "change_effectiveness": {"code": "change_effectiveness", "name": "Effectiveness check after a change is closed", "n": 90},
            "recall_notice": {"code": "recall_notice", "name": "Recall notice to every recipient", "n": 1},
            "mock_recall": {"code": "mock_recall", "name": "Mock recall when there was no real recall", "n": 24, "unit": "months"},
            "return_closure": {"code": "return_closure", "name": "Goods returned closed", "n": 30},
            "self_inspection": {"code": "self_inspection", "name": "Self-inspection of every area", "n": 12, "unit": "months"}},
        "document_chains": [],
        "template_steps": [{"label": "Checked by"}, {"label": "Reviewed by quality assurance"}, {"label": "Authorised by", "meaning": "approved"}],
        "configuration_steps": [{"label": "Reviewed by"}, {"label": "Approved by", "meaning": "approved"}],
        "change_control_for": [],
        "marks": MARKS,
        "risk": {
            "severity": ["Negligible: brief discomfort", "Marginal: discomfort, no lasting harm", "Moderate: temporary, reversible harm", "Critical: permanent, irreversible harm", "Catastrophic: serious harm including death"],
            "occurrence": ["Rare: failure unlikely", "Unlikely: few failures", "Possible: occasional failures", "Likely: repeated failures", "Almost certain: failure almost inevitable"],
            "detectability": ["Very high: almost certainly detected", "High: good chance of detection", "Moderate: may be detected", "Low: unlikely to be detected", "Very low: will not be detected"],
            "bands": [{"name": "Acceptable", "low": 1, "high": 20, "action": "A routine procedure addresses the risk", "tone": "good"},
                      {"name": "Review", "low": 21, "high": 59, "action": "Review the existing controls and add mitigation", "tone": "warn"},
                      {"name": "Unacceptable", "low": 60, "high": 125, "action": "Act now to mitigate", "tone": "bad"}]},
    }).model_dump(mode="json")


def _sections(*rows: Any) -> list[dict]:
    return [r if isinstance(r, dict) else {"title": r} for r in rows]


def ready_made() -> dict[str, dict[str, Any]]:
    """Layouts a company can start a template from."""
    standard = ["number", "edition", "effective", "review", "supersedes", "department"]
    sop = _sections({"title": "Objective", "guidance": "Why the procedure exists, in one or two sentences."},
                    {"title": "Scope", "guidance": "Where it applies and where it does not."},
                    {"title": "Responsibility", "guidance": "Who does the work and who makes sure it is done."},
                    {"title": "Procedure", "guidance": "The steps, in the order they are done."},
                    {"title": "Abbreviations", "kind": "abbreviations", "required": False}, {"title": "References", "kind": "references"},
                    {"title": "Revision history", "kind": "revision_history"}, {"title": "Annexures", "kind": "annexures", "required": False})
    three = [{"label": "Prepared by", "step": 0}, {"label": "Checked by", "step": 1}, {"label": "Authorised by", "step": 2}]
    raw = {
        "standard_sop": {"name": "Standard pharmaceutical SOP", "doc_types": ["sop"], "sections": sop, "signature_rows": three, "signatures_at": "first_page",
                         "header": {"logo": "left", "fields": ["company", "title", *standard, "page"]}, "end_line": "End of document"},
        "compact_landscape": {"name": "Compact landscape", "doc_types": ["sop", "work_instruction"], "page": {"orientation": "landscape", "top": 10, "bottom": 10, "left": 15, "right": 10},
                              "font": {"size": 9, "heading_size": 10.5, "line_spacing": 1.15}, "sections": sop, "signature_rows": three,
                              "header": {"logo": "left", "fields": ["company", "title", "number", "edition", "effective", "page"], "per_row": 4}},
        "reviewed_sop_set": {"name": "SOP template (reviewed SOP set)", "doc_types": ["sop"], "font": {"family": "serif", "size": 12, "heading_size": 13, "line_spacing": 1.4},
                             "header": {"logo": "left", "fields": ["company", "number", "edition", "effective", "review", "supersedes", "page", "title"], "labels": {"edition": "Edition No.", "number": "SOP No."}},
                             "edition_label": "Edition No.", "sections": sop, "signature_rows": three, "end_line": "End of SOP"},
        "work_instruction": {"name": "Work instruction", "doc_types": ["work_instruction", "test_procedure"], "signature_rows": three,
                             "sections": _sections("Purpose", {"title": "Materials and equipment", "kind": "table", "table": {"columns": ["Item", "Identification", "Remarks"]}}, "Precautions", "Instructions",
                                                   {"title": "Revision history", "kind": "revision_history"}),
                             "header": {"fields": ["company", "title", "number", "edition", "effective", "department", "page"]}},
        "form": {"name": "Form", "doc_types": ["form", "logbook_form"], "numbering": "none", "signature_rows": three, "extra_sections": True,
                 "sections": _sections({"title": "Details", "kind": "table", "table": {"columns": ["Field", "Entry"], "rows": 8}}, {"title": "Remarks", "required": False}),
                 "header": {"fields": ["company", "title", "number", "edition", "effective", "page"]}},
        "report": {"name": "Report", "doc_types": ["report", "protocol"], "signature_rows": three,
                   "sections": _sections("Summary", "Introduction", "Method", "Results", "Discussion", "Conclusion", {"title": "References", "kind": "references", "required": False},
                                         {"title": "Annexures", "kind": "annexures", "required": False}),
                   "header": {"fields": ["company", "title", "number", "edition", "effective", "page"]}},
    }
    return {k: Template.model_validate(v).model_dump(mode="json") for k, v in raw.items()}
