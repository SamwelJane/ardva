"""Which records can carry a code, what stands in it, and what a scan says about the record. Pure rules, no database.

A code only says which record is meant. What may be done with the thing is worked out here from the record as it is at the
time of the scan, never from the label."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import Any

from . import gs1
from .errors import Invalid

LEVELS = ("ok", "attention", "stop")


@dataclass(frozen=True)
class Kind:
    label: str
    plural: str
    module: str
    permission: str
    fields: dict[str, str]            # what a label or a scan can show: field of the record -> words
    usual: tuple[str, ...]            # on a label without a template
    gs1: bool = False                 # can carry a GS1 identity


KINDS: dict[str, Kind] = {
    "materials": Kind("Material", "Materials and products", "warehouse", "stock.read",
                      {"number": "Code", "material_kind": "Kind", "gtin": "GTIN", "storage": "Storage", "unit": "Unit"}, ("number", "gtin", "storage"), gs1=True),
    "lots": Kind("Lot", "Lots", "warehouse", "stock.read",
                 {"number": "Lot", "material_code": "Code", "batch": "Batch", "gtin": "GTIN", "supplier_name": "Supplier", "supplier_lot": "Supplier lot", "expiry_date": "Expiry",
                  "retest_date": "Retest", "manufactured_on": "Made on", "storage": "Storage", "location": "Location", "balance": "In stock"},
                 ("number", "material_code", "supplier_lot", "expiry_date", "storage"), gs1=True),
    "locations": Kind("Location", "Storage locations", "warehouse", "stock.read",
                      {"number": "Code", "zone": "Zone", "storage_class": "Storage class", "restricted": "Restricted"}, ("number", "zone", "storage_class")),
    "dispatches": Kind("Dispatch", "Dispatches", "warehouse", "stock.read",
                       {"number": "Dispatch", "customer": "Customer", "order_ref": "Order", "product": "Product", "quantity": "Quantity", "packages": "Packages", "carrier": "Carrier", "shipped_on": "Shipped"},
                       ("number", "customer", "order_ref", "packages")),
    "batches": Kind("Batch", "Production batches", "production", "production.read",
                    {"number": "Batch", "product": "Product", "batch_record": "Batch record", "planned_qty": "Planned", "line": "Line", "started_on": "Started", "completed_on": "Completed"},
                    ("number", "batch_record", "planned_qty", "line")),
    "samples": Kind("Sample", "Samples", "production", "production.read",
                    {"number": "Sample", "source_ref": "Taken from", "specification": "Specification", "sampled_on": "Sampled", "storage": "Storage", "due_on": "Due", "keep_until": "Keep until"},
                    ("number", "source_ref", "specification", "sampled_on", "storage")),
    "reagents": Kind("Reagent or standard", "Reagents and laboratory standards", "production", "production.read",
                     {"number": "Number", "reagent_kind": "Kind", "lot_number": "Lot", "strength": "Strength", "expiry_date": "Expiry", "use_by": "Use by", "storage": "Storage"},
                     ("number", "lot_number", "strength", "expiry_date", "storage")),
    "assets": Kind("Asset", "Equipment and assets", "engineering", "eng.read",
                   {"number": "Asset", "asset_kind": "Kind", "location": "Location", "manufacturer": "Manufacturer", "model": "Model", "serial_no": "Serial no.", "owner": "Responsible",
                    "criticality": "Criticality", "condition": "Condition", "calibration_due": "Calibration due", "qualification": "Qualification", "qualified_until": "Qualified until",
                    "next_maintenance": "Next maintenance", "open_work": "Open work"},
                   ("number", "location", "model", "serial_no")),
    "areas": Kind("Area", "Rooms and areas", "engineering", "eng.read",
                  {"number": "Code", "area_kind": "Kind", "grade": "Grade", "path": "Where", "purpose": "Purpose"}, ("number", "area_kind", "grade")),
    "standards": Kind("Reference standard", "Reference standards", "engineering", "eng.read",
                      {"number": "Number", "measures": "Measures", "serial_no": "Serial no.", "range_text": "Range", "valid_until": "Certificate valid until"}, ("number", "measures", "serial_no", "range_text")),
    "documents": Kind("Document", "Controlled documents", "documents", "docs.read",
                      {"number": "Number", "doc_type": "Type", "edition": "Edition in force", "effective_from": "In force since", "review_due": "Review due", "department": "Department"},
                      ("number", "doc_type", "department")),
}
PUBLIC_KINDS = ("materials", "lots")
SYMBOLOGY_ORDER = ("qr", "gs1_datamatrix", "gs1_link", "gs1_128", "code128", "ean13", "itf14")
# What changes while a label hangs on a thing. It may be chosen, and the label then says from when it is.
CHANGING = frozenset({"location", "balance", "condition", "calibration_due", "qualification", "qualified_until", "next_maintenance", "open_work", "owner", "edition", "effective_from", "review_due", "valid_until"})


@dataclass(frozen=True)
class Finding:
    level: str   # attention or stop
    code: str
    text: str


def words(value: Any) -> str:
    if value is None or value == "":
        return ""
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, dt.datetime):
        return value.date().isoformat()
    if isinstance(value, dt.date):
        return value.isoformat()
    return str(value).replace("_", " ")


def shown(kind: str, facts: dict[str, Any], names: tuple[str, ...] | list[str]) -> list[tuple[str, str]]:
    have = KINDS[kind].fields
    return [(have[f], words(facts.get(f))) for f in names if f in have and words(facts.get(f))]


# The same words as on the screens of engineering (frontend/src/lib/engWords.tsx).
EQUIPMENT = {
    "out_of_service": "taken out of service", "retired": "retired", "never_calibrated": "never calibrated", "calibration_overdue": "calibration overdue", "calibration_failed": "last calibration failed",
    "calibration_to_review": "calibration not reviewed yet", "not_qualified": "not qualified", "qualification_expired": "qualification expired", "breakdown": "broken down",
    "under_maintenance": "under maintenance", "work_to_verify": "work not verified yet", "impact_to_assess": "impact not assessed yet", "recalibration_needed": "to be calibrated again",
    "requalification_needed": "to be requalified", "calibration_soon": "calibration due soon", "requalification_soon": "requalification due soon", "maintenance_overdue": "maintenance overdue",
    "cleaning_overdue": "cleaning overdue", "excursion_open": "monitoring excursion open", "failure_to_assess": "calibration failure to assess", "replacement_due": "due for replacement",
}


# ---- what stands in a code ---------------------------------------------------------------------------------------------
def symbologies(kind: str) -> tuple[str, ...]:
    """The kinds of code a record can have. Retail numbers name a product, never a lot of it."""
    if not KINDS[kind].gs1:
        return ("qr", "code128")
    return SYMBOLOGY_ORDER if kind == "materials" else tuple(s for s in SYMBOLOGY_ORDER if s not in ("ean13", "itf14"))


def gs1_parts(kind: str, r: dict[str, Any]) -> dict[str, str]:
    """The GS1 fields of a product or lot, from the record alone. Nothing is made up when something is missing."""
    if not r.get("gtin"):
        raise Invalid("The product has no GTIN. Enter the number GS1 gave your company on the material first.", code="no_gtin")
    parts = {"01": str(r["gtin"]).zfill(14)}
    if kind == "lots":
        if not r.get("batch"):
            raise Invalid("Only lots of finished products carry a batch number of your own.", code="no_batch")
        parts["10"] = str(r["batch"])
        if r.get("expiry_date"):
            parts["17"] = gs1.gs1_date(r["expiry_date"])
    return parts


def content(kind: str, symbology: str, r: dict[str, Any], token: str, base: str | None) -> tuple[str, str]:
    """What the symbol holds, and what a reading of it is compared with."""
    if symbology not in symbologies(kind):
        raise Invalid(f"A {KINDS[kind].label.lower()} does not carry this kind of code.", code="bad_symbology")
    if symbology == "qr":
        return (f"{base.rstrip('/')}/c/{token}" if base else f"ADS:{token}"), token
    if symbology == "code128":
        return str(r["number"]), str(r["number"])
    parts = gs1_parts(kind, r)
    key = gs1.identity(parts)
    if symbology == "gs1_link":
        if not base:
            raise Invalid("A GS1 Digital Link needs the public web address of this system (ARDVA_PUBLIC_URL). It is not set.", code="no_public_url")
        return gs1.digital_link(base, parts), key
    if symbology == "ean13":
        if not parts["01"].startswith("0"):
            raise Invalid("This GTIN has 14 figures: it is the number of a case. Use ITF-14.", code="not_ean13")
        return parts["01"][1:], key
    return (parts["01"] if symbology == "itf14" else gs1.bracketed(parts)), key


# ---- what a scan says ------------------------------------------------------------------------------------------------------
def _past(day: Any, today: dt.date) -> bool:
    return day is not None and day < today


def judge(kind: str, r: dict[str, Any], today: dt.date) -> list[Finding]:
    """Why the thing must not be used (stop) or what to know before it is (attention). Nothing found means nothing in the records speaks against it."""
    out: list[Finding] = []

    def stop(code: str, text: str) -> None:
        out.append(Finding("stop", code, text))

    def note(code: str, text: str) -> None:
        out.append(Finding("attention", code, text))
    status = r["status"]
    if r.get("recalls"):
        stop("recalled", f"Recalled ({', '.join(r['recalls'])}). Do not use or supply it. Set it apart and follow the recall.")
    if r.get("recalls_proposed"):
        note("recall_proposed", f"A recall is being decided ({', '.join(r['recalls_proposed'])}). Ask quality assurance before it moves.")
    if kind == "lots":
        if status == "quarantine":
            stop("not_released", "Not released: the lot is in quarantine.")
        elif status in ("rejected", "blocked"):
            stop(status, f"The lot is {status}" + (f": {r['status_reason']}" if r.get("status_reason") else "") + ".")
        if _past(r["expiry_date"], today):
            stop("expired", f"Expired on {r['expiry_date'].isoformat()}.")
        elif _past(r.get("retest_date"), today):
            stop("retest_due", f"Retest was due on {r['retest_date'].isoformat()}.")
        if r.get("balance") is not None and r["balance"] <= 0:
            note("empty", "The records show nothing left of this lot.")
    elif kind == "batches":
        if r.get("on_hold"):
            stop("on_hold", "The batch is on hold" + (f": {r['hold_reason']}" if r.get("hold_reason") else "") + ".")
        if status == "rejected":
            stop("rejected", "The batch is rejected.")
        elif status != "released":
            note("not_released", f"Not released: the batch is {words(status)}.")
    elif kind == "reagents":
        if status != "approved":
            stop("not_approved", {"waiting": "Not approved for use yet.", "rejected": "Rejected: do not use it.", "finished": "Registered as used up."}[status])
        for field, code in (("expiry_date", "Expired"), ("use_by", "Use by date passed")):
            if _past(r.get(field), today):
                stop("expired", f"{code} on {r[field].isoformat()}.")
                break
    elif kind == "samples":
        if status == "rejected":
            note("rejected", "The results of this sample were rejected.")
        if r.get("disposed"):
            stop("disposed", "Registered as disposed of.")
    elif kind == "assets":
        if r.get("blocks"):
            stop("not_fit", f"Not fit for use: {'; '.join(r['blocks'])}.")
        elif status == "retired":
            stop("retired", "The asset is retired.")
        for w in r.get("warnings") or []:
            note("warning", f"{w[:1].upper()}{w[1:]}.")
    elif kind == "standards":
        if status != "active":
            stop("withdrawn", "The standard was withdrawn from use.")
        elif r.get("valid_until") is None:
            stop("no_certificate", "There is no certificate for this standard.")
        elif _past(r["valid_until"], today):
            stop("expired", f"The certificate ended on {r['valid_until'].isoformat()}.")
    elif kind == "documents":
        if status == "retired":
            stop("withdrawn", "The document was withdrawn. Do not work by it.")
        elif not r.get("edition"):
            stop("not_in_force", "No edition of this document is in force.")
        elif _past(r.get("review_due"), today):
            note("review_due", f"Its review was due on {r['review_due'].isoformat()}.")
    elif kind == "dispatches":
        if status == "cancelled":
            stop("cancelled", "The dispatch was cancelled.")
    elif status == "inactive":
        stop("inactive", f"No longer in use: this {KINDS[kind].label.lower()} was switched off.")
    return sorted(out, key=lambda f: -LEVELS.index(f.level))


def compare(parts: dict[str, str], r: dict[str, Any]) -> list[Finding]:
    """What a GS1 code says against what the record of the lot says."""
    read = gs1.read_date(parts.get("17", ""))
    if read and r.get("expiry_date") and read != r["expiry_date"]:
        return [Finding("stop", "mismatch", f"The code says it expires on {read.isoformat()}, the records say {r['expiry_date'].isoformat()}. Set it apart and report it: the label may be old or false.")]
    return []


CODE_STATUS = {
    "suspended": Finding("stop", "code_suspended", "This code is suspended. Do not rely on the label; ask who looks after the labels."),
    "revoked": Finding("stop", "code_revoked", "This code was revoked. The label is no longer valid: set the item apart and ask."),
    "replaced": Finding("attention", "code_replaced", "A newer label replaced this one. Take this label off."),
}


def worst(findings: list[Finding]) -> str:
    return max((f.level for f in findings), key=LEVELS.index, default="ok")
