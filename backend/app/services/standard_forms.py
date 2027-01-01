"""The standard forms of the eQMS, filled from the records they belong to.

A form is a controlled resource: a company adopts it under its own procedure
(configuration kind 'form'), which gives it a format number, and only an adopted
form is printed for use. Before that it can be looked at, marked NOT ADOPTED. A
field the record does not hold stays empty; nothing is invented."""

from __future__ import annotations

import datetime as dt
import hashlib
import uuid
from collections.abc import Callable
from typing import Any

from app.db.base import Db
from app.domain.company_config import Risk, Template
from app.domain.document_content import Line, Part
from app.domain.errors import Conflict, Invalid, NotFound
from app.domain.policy import Principal, can, departments_for, require
from app.domain.signatures import MEANING_TEXT
from app.output.document_page import Doc, Sign, document_docx, document_pdf, stamp

from .audit_files import FileService
from .common import log, require_module
from .document_print import company_values, day
from .documents import readable
from .logbook_formats import logo_of

RECORDS = {"change": ("quality.change_request", "get_change", "list_changes"), "complaint": ("quality.complaint", "get_complaint", "list_complaints"),
           "recall": ("quality.recall", "get_recall", "list_recalls"), "deviation": ("quality.deviation", "get_deviation", "list_deviations"),
           "capa": ("quality.capa", "capa_detail", "list_capas"), "audit": ("quality.audit", "get_audit", "list_audits"), "risk": ("quality.risk_assessment", "get_risk", "list_risks")}
NOTICE = ("Stop the sale and use of these batches now.", "Put all stock you hold aside and mark it.", "Tell us in writing how much you hold.", "Return the stock to us as agreed with our quality unit.",
          "Pass this notice to anyone you supplied.")
SETTING = ("Objective", "Scope", "Responsibility", "Procedure", "Abbreviations", "References", "Revision history", "Annexures")


def kv(*rows: tuple[str, Any]) -> Part:
    return Part("", "", "table", rows=[[f"**{a}**", "" if b is None else str(b)] for a, b in rows])


def grid(title: str, columns: list[str], rows: list[list[Any]], blank: int = 0) -> Part:
    rows = rows or [[""] * len(columns)] * blank
    return Part("", title, "table", columns=columns, rows=[["" if c is None else str(c) for c in r] for r in rows])


def words(title: str, *lines: str) -> Part:
    return Part("", title, "text", lines=[Line("para", x) for x in lines])


def yes(v: Any) -> str:
    return "" if v is None else "Yes" if v else "No"


def nice(v: Any) -> str:
    return "" if v is None else str(v).replace("_", " ").capitalize()


class StandardFormService:
    MODULE = "documents"

    def __init__(self, files: FileService) -> None:
        self.files = files

    def register(self, db: Db, p: Principal) -> dict:
        require_module(db, self.MODULE)
        if not departments_for(p, "docs.read") and not can(p, "docs.read"):
            require(p, "docs.read")
        return {"forms": [{**f, "adopted": bool(f["content"] and f["content"]["active"]), "may_fill": f["source"] in ("blank", "live", "document") or can(p, "quality.read")} for f in db.all("standard_forms")],
                "can_propose": can(p, "config.propose")}

    def choices(self, db: Db, p: Principal, code: str, search: str | None) -> list[dict]:
        """The records a form can be filled from."""
        f = self._form(db, code)
        if f["source"] == "document":
            scope = departments_for(p, "docs.read")
            rows = db.all("master_index", doc_type=None, departments=None if scope is None else sorted(scope))
            return [{"id": r["id"], "label": f"{r['number']} {r['title']}"} for r in rows if not search or search.lower() in f"{r['number']} {r['title']}".lower()][:200]
        if f["source"] not in RECORDS:
            return []
        self._quality(db, p)
        extra: dict[str, Any] = {"deviation": {"status": None}, "capa": {"deviation_id": None, "owner_id": None}}.get(f["source"], {})
        params = {"open_only": False, **extra, **({} if f["source"] == "capa" else {"search": search or None})}
        rows = db.all(RECORDS[f["source"]][2], **params)
        out = [{"id": r["id"], "label": f"{r['number']} {r.get('title') or r.get('product') or r.get('action') or ''}".strip()[:120]} for r in rows if f["source"] != "audit" or r["kind"] == "internal"]
        return [r for r in out if not search or search.lower() in r["label"].lower()][:200]

    def _form(self, db: Db, code: str) -> dict:
        require_module(db, self.MODULE)
        f = next((x for x in db.all("standard_forms") if x["code"] == code), None)
        if f is None:
            raise NotFound("The form was not found.")
        return f

    @staticmethod
    def _quality(db: Db, p: Principal) -> None:
        require_module(db, "quality")
        require(p, "quality.read")

    # ---- printing ----------------------------------------------------------------------------------------
    def print(self, db: Db, p: Principal, code: str, *, record_id: uuid.UUID | None = None, period: str | None = None, word: bool = False, empty: bool = False) -> tuple[str, bytes]:
        f = self._form(db, code)
        zone = db.must("get_layout")["time_zone"] if db.one("get_layout") else db.must("tenant_facts")["time_zone"]
        adopted = bool(f["content"] and f["content"]["active"])
        if not adopted and not empty:
            raise Conflict("Your company has not adopted this form yet. Adopt it under its procedure first.", code="form_not_adopted")
        facts = db.must("tenant_facts")
        number, site, department = "", None, None
        if empty and f["source"] not in ("blank", "live"):
            parts, signs = self._blank(f, zone)
        else:
            parts, signs, number, site, department = self._filled(db, p, f, record_id, period, zone, facts["today"])
        content = f["content"] or {}
        title = content.get("title") or f["title"]
        t = Template.model_validate({
            "name": f["title"], "doc_types": ["form"], "page": {"orientation": content.get("orientation") or f["orientation"], "left": 15, "right": 15}, "numbering": "none", "font": {"size": 9, "heading_size": 10.5},
            "header": {"logo": "left", "fields": ["company", "address", "title", "number", "edition", "template", "page"], "labels": {"number": "Format no.", "edition": "Version", "template": "Record no."}, "per_row": 4},
            "sections": [{"title": "Form"}], "signatures_at": "end"})
        identity = db.scalar("identity_for", site_id=site, department_id=department)
        now = dt.datetime.now(dt.timezone.utc)
        doc = Doc(t, {**company_values(identity), "title": title, "number": content.get("format_no") or "Not adopted", "edition": str(content.get("version") or ""), "template": number or period or ""},
                  parts + ([words("", content["note"])] if content.get("note") else []), signs, logo=logo_of(db, self.files, identity), watermark="" if adopted else "NOT ADOPTED",
                  printed=f"Printed by {p.full_name} ({p.username}) on {stamp(now, zone)}. The electronic record is the original." if not empty else f"Printed by {p.full_name} ({p.username}) on {stamp(now, zone)}. Blank form.")
        data = document_docx(doc) if word else document_pdf(doc)
        log(db, "FORM_PRINTED", table=RECORDS.get(f["source"], ("core.config_version",))[0], record=record_id or f["config_id"],
            details={"form": code, "format_no": content.get("format_no"), "record": number, "period": period, "blank": empty, "word": word, "sha256": hashlib.sha256(data).hexdigest()})
        safe = "".join(c if c.isalnum() or c in "-_" else "-" for c in f"{code}-{number or period or 'blank'}")
        return f"{safe}.{'docx' if word else 'pdf'}", data

    def _filled(self, db: Db, p: Principal, f: dict, record_id: uuid.UUID | None, period: str | None, zone: str, today: dt.date) -> tuple[list[Part], list[Sign], str, Any, Any]:
        d: Callable[[Any], str] = lambda v: day(v, zone)  # noqa: E731
        source = f["source"]
        if source in ("year", "month"):
            self._quality(db, p)
            return [getattr(self, f"_log_{f['code'].replace('-', '_')}")(db, self._span(source, period, today), d)], [], "", None, None
        if source in RECORDS:
            self._quality(db, p)
            if record_id is None:
                raise Invalid("Choose the record the form is filled from.", code="record_needed")
            table, query, _ = RECORDS[source]
            rec = db.one(query, **({"capa_id": record_id} if source == "capa" else {"record_id": record_id} if source != "deviation" else {"deviation_id": record_id}))
            if rec is None:
                raise NotFound("The record was not found.")
            signatures = db.all("signatures_for_record", record_table=table, record_id=str(record_id))
            parts, labels = getattr(self, f"_{f['code'].replace('-', '_')}")(db, rec, d)
            signs = [Sign(label, *((s["signer_name"], stamp(s["signed_at"], zone), MEANING_TEXT[s["meaning"]].removesuffix(" by")) if (s := next((x for x in reversed(signatures) if x["meaning"] == m), None)) else ()))
                     for label, m in labels]
            return parts, signs, rec["number"], None, rec.get("department_id")
        if source == "document":
            if record_id is None:
                raise Invalid("Choose the document.", code="record_needed")
            readable(db, p, record_id)
            doc = db.must("get_document", document_id=record_id)
            return [self._dm_2(db, doc, d)], [], doc["number"], doc["site_id"], doc["department_id"]
        return getattr(self, f"_{f['code'].replace('-', '_')}")(db, p, d), [], "", None, None

    @staticmethod
    def _span(source: str, period: str | None, today: dt.date) -> dict[str, dt.date]:
        period = period or (f"{today:%Y}" if source == "year" else f"{today:%Y-%m}")
        try:
            if source == "year":
                y = int(period)
                return {"date_from": dt.date(y, 1, 1), "date_to": dt.date(y + 1, 1, 1)}
            y, m = (int(x) for x in period.split("-"))
            return {"date_from": dt.date(y, m, 1), "date_to": dt.date(y + m // 12, m % 12 + 1, 1)}
        except ValueError:
            raise Invalid("Give the year as 2027, or the month as 2027-03.", code="bad_period") from None

    def _blank(self, f: dict, zone: str) -> tuple[list[Part], list[Sign]]:
        """The form with no record in it: the same heads and rows, empty."""
        class Empty(dict):
            def __missing__(self, key: str) -> Any:
                return None

        class NoDb:
            @staticmethod
            def all(*_: Any, **__: Any) -> list:
                return []

        d: Callable[[Any], str] = lambda v: day(v, zone)  # noqa: E731
        make = getattr(self, f"_{f['code'].replace('-', '_')}", None)
        if f["source"] in ("year", "month"):
            return [getattr(self, f"_log_{f['code'].replace('-', '_')}")(NoDb(), {}, d, blank=14)], []
        if f["source"] == "document":
            return [self._dm_2(NoDb(), Empty(), d)], []
        parts, labels = make(NoDb(), Empty(), d)  # type: ignore[misc]
        return parts, [Sign(label) for label, _ in labels]

    # ---- documents -------------------------------------------------------------------------------------------
    def _dm_1(self, db: Db, p: Principal, d: Callable) -> list[Part]:
        rows = db.all("config_all_current", kind="document_template")
        t = next((Template.model_validate(r["content"]) for r in rows if "sop" in r["content"]["doc_types"]), None)
        names = [s.title for s in t.sections] if t else list(SETTING)
        return [kv(("Title", ""), ("SOP number", ""), (t.edition_label if t else "Edition", ""), ("Effective date", ""), ("Review date", ""), ("Supersedes", ""), ("Department", "")),
                *(Part(str(i), n, "text", lines=[Line("para", " ")]) for i, n in enumerate(names, 1)),
                grid("Signatures", ["Step", "Name", "Signature and date"], [[r.label, "", ""] for r in t.signature_rows] if t else [["Prepared by", "", ""], ["Checked by", "", ""], ["Authorised by", "", ""]])]

    def _dm_2(self, db: Any, doc: dict, d: Callable) -> Part:
        copies = db.all("copy_register", document_id=doc["id"], open_only=False, departments=None)
        rows = [[c["copy_no"], c["edition"] or c["version_no"], f"{c['holder']}{', ' + c['location'] if c['location'] else ''}", f"{c['issued_by_name']} {d(c['issued_at'])}",
                 f"{c['received_by_name'] or ''} {d(c['received_at'])}".strip(), f"{c['retrieved_by_name'] or ''} {d(c['retrieved_at'])}".strip(),
                 "; ".join(x for x in ("Lost" if c["status"] == "lost" else "", c["retrieval_note"] or "", f"Destroyed {d(c['destroyed_at'])}" if c["destroyed_at"] else "") if x)] for c in copies]
        return grid(f"{doc['number'] or ''} {doc['title'] or ''}".strip(), ["Copy no.", "Edition", "Issued to (location)", "Issued by and date", "Received by and date", "Retrieved by and date", "Remarks"], rows, 14)

    def _dm_3(self, db: Db, p: Principal, d: Callable) -> list[Part]:
        return [kv(*((x, "") for x in ("SOP number and title", "Edition", "Location where the copy will be kept", "Number of copies (1 to 5)", "Reason", "Replacing a lost copy? Deviation number",
                                       "Requested by (name, signature, date)", "Issued by QA (name, signature, date)", "Refused (reason)")))]

    def _dm_4(self, db: Db, p: Principal, d: Callable) -> list[Part]:
        scope = departments_for(p, "docs.read")
        rows = db.all("master_index", doc_type="sop", departments=None if scope is None else sorted(scope))
        return [grid("", ["No.", "SOP number", "Title", "Department", "Edition", "Effective", "Review due"],
                     [[i, r["number"], r["title"], r["department_name"], r["edition"] or r["version_no"], d(r["effective_at"]), d(r["review_due"])] for i, r in enumerate(rows, 1)], 14)]

    def _dm_5(self, db: Db, p: Principal, d: Callable) -> list[Part]:
        from app.domain.company_config import MARKS

        from .configuration import settings_now
        s = settings_now(db)
        use = {"master": "The signed master copy", "controlled": "Copies issued by document control", "uncontrolled": "Any other print", "superseded": "Prints of an edition no longer in use"}
        marks = {k: (s.mark(k).model_dump() if s else MARKS[k]) for k in MARKS}
        return [grid("", ["Stamp", "Colour", "Position", "Used on"], [[m["words"], m["colour"], nice(m["position"]), use[k]] for k, m in marks.items()])]

    # ---- change control ------------------------------------------------------------------------------------------
    def _cc_1(self, db: Any, c: dict, d: Callable) -> tuple[list[Part], list[tuple[str, str]]]:
        actions = db.all("change_actions", record_id=c["id"])
        return [kv(("Change control no.", c["number"]), ("Date", d(c["proposed_at"])), ("Initiated by", c["proposed_by_name"]), ("Department", c["department_name"]), ("Title", c["title"]), ("Relates to", nice(c["change_type"])),
                   ("Proposed change", c["description"]), ("Justification", c["justification"]), ("Temporary until", d(c["temporary_until"])), ("Class (risk)", nice(c["risk"])), ("Impact assessment", c["impact_assessment"]),
                   ("Regulatory impact", nice(c["regulatory_impact"])), ("Validation needed", yes(c["validation_needed"])), ("Training needed", yes(c["training_needed"])), ("Documents affected", c["documents_affected"]),
                   ("Implementation", c["implemented_note"]), ("Review after the change", c["review_text"]), ("Status", nice(c["status"]))),
                grid("Tasks", ["Task", "Owner", "Due", "Status"], [[a["description"], a["owner_name"], d(a["due_date"]), nice(a["status"])] for a in actions], 4)], \
            [("Authorised by", "approved"), ("Closed by", "verified")]

    def _log_cc_2(self, db: Any, span: dict, d: Callable, blank: int = 3) -> Part:
        return grid("", ["Date", "Change control no.", "Title", "Class", "Related to", "Issued by", "Issued to", "Closure", "Remarks"],
                    [[d(r["at"]), r["number"], r["title"], nice(r["risk"]), nice(r["change_type"]), r["proposed_by_name"], r["owners"] or r["department_name"], d(r["closed_at"]), r["rejected_reason"]] for r in db.all("log_changes", **span)], blank)

    # ---- complaints ------------------------------------------------------------------------------------------------
    def _log_cmp_1(self, db: Any, span: dict, d: Callable, blank: int = 3) -> Part:
        return grid("", ["Date", "Number", "Product", "Batch", "Complaint", "Class", "Customer", "Investigation no.", "CAPA", "Customer feedback", "QA closure"],
                    [[d(r["at"]), r["number"], r["product"], r["batch"], r["description"], nice(r["classification"]), r["complainant"], r["deviation_number"], r["capas"], r["response"], f"{d(r['closed_at'])} {r['closed_by_name'] or ''}".strip()]
                     for r in db.all("log_complaints", **span)], blank)

    def _cmp_2(self, db: Any, c: dict, d: Callable) -> tuple[list[Part], list[tuple[str, str]]]:
        return [words("Acknowledgement of a market complaint", d(c["received_at"]), c["complainant"] or "", c["contact"] or "", f"Dear {c['complainant'] or '…'},",
                      "We confirm that we have received your complaint and that we are investigating it. We will write to you with the outcome."),
                kv(("Complaint number", c["number"]), ("Product", c["product"]), ("Batch", c["batch"]), ("Nature of the complaint", c["description"])),
                words("", "Yours faithfully,", " ", "Name, signature and date: ……………………………………………………", "Head of quality assurance or designee")], []

    # ---- recall --------------------------------------------------------------------------------------------------------
    @staticmethod
    def _recall_type(c: dict) -> str:
        return "Mock recall" if c["is_mock"] else "Recall" if c["number"] else ""

    def _rcl_1(self, db: Any, c: dict, d: Callable) -> tuple[list[Part], list[tuple[str, str]]]:
        return [kv(("Recall no.", c["number"]), ("Type", self._recall_type(c)), ("Date", d(c["proposed_at"])), ("Initiated by", c["proposed_by_name"]), ("Product", c["product"]), ("Batches", ", ".join(c["batches"] or [])),
                   ("Class", c["recall_class"]), ("Depth", nice(c["recall_level"])), ("Reason", c["reason"]), ("Complaint", c["complaint_number"]), ("Deviation", c["deviation_number"]),
                   ("Quantity distributed", c["quantity_distributed"] if c["quantity_distributed"] is not None else c["listed_supplied"]), ("Authority informed", d(c["authority_notified_at"])), ("Authority reference", c["authority_reference"]),
                   ("Decision", c["decision_note"]))], [("Decided by", "approved"), ("Closed by", "verified")]

    def _log_rcl_2(self, db: Any, span: dict, d: Callable, blank: int = 3) -> Part:
        return grid("", ["Date", "Number", "Product", "Batch", "Class", "Depth", "Reason", "Complaint no.", "Closure date", "Closed by"],
                    [[d(r["at"]), r["number"] + (" (mock)" if r["is_mock"] else ""), r["product"], ", ".join(r["batches"]), r["recall_class"], nice(r["recall_level"]), r["reason"], r["complaint_number"], d(r["closed_at"]), r["closed_by_name"]]
                     for r in db.all("log_recalls", **span)], blank)

    def _rcl_3(self, db: Any, c: dict, d: Callable) -> tuple[list[Part], list[tuple[str, str]]]:
        rows = db.all("recall_contacts", record_id=c["id"])
        return [kv(("Recall no.", c["number"]), ("Product", c["product"]), ("Batches", ", ".join(c["batches"] or []))),
                grid("", ["No.", "Customer", "Batch", "Quantity supplied", "Informed", "Quantity returned", "Remarks"],
                     [[i, r["customer"], r["batch"], r["quantity_supplied"], d(r["notified_at"]), r["quantity_returned"], r["note"]] for i, r in enumerate(rows, 1)], 12)], []

    def _rcl_4(self, db: Any, c: dict, d: Callable) -> tuple[list[Part], list[tuple[str, str]]]:
        by: dict[str, list[dict]] = {}
        for r in db.all("recall_contacts", record_id=c["id"]):
            by.setdefault(r["customer"], []).append(r)
        out: list[Part] = []
        for i, (customer, rows) in enumerate((by or {"": []}).items()):
            head = words("Product recall notice" if not c["is_mock"] else "Product mock recall notice", f"To: {customer}",
                         "**This is a mock recall to test our records. Do not move any stock.** Please confirm in writing the quantity you hold." if c["is_mock"] else "We are recalling the product below.")
            head.page_break_before = i > 0
            out += [head, kv(("Recall number", c["number"]), ("Product", c["product"]), ("Batches", ", ".join(sorted({r["batch"] for r in rows if r["batch"]}) or c["batches"] or [])),
                             ("Supplied to you", "; ".join(f"{r['batch'] or ''} {r['quantity_supplied'] or ''}".strip() for r in rows)), ("Reason", c["reason"]))]
            if not c["is_mock"]:
                out.append(Part("", "Please", "text", lines=[Line("clause", x, str(n)) for n, x in enumerate(NOTICE, 1)]))
            out.append(words("", "Quality assurance: name, signature and date ……………………………………………………"))
        return out, []

    def _rcl_5(self, db: Any, c: dict, d: Callable) -> tuple[list[Part], list[tuple[str, str]]]:
        rows = [("Name of product", c["product"]), ("Strength", ""), ("Pack size", ""), ("Batch numbers", ", ".join(c["batches"] or [])), ("Registration number", ""), ("Manufacturing and expiry dates", ""), ("Quantity manufactured", ""),
                ("Quantity distributed", c["quantity_distributed"] if c["quantity_distributed"] is not None else c["listed_supplied"]), ("Quantity in stock", ""), ("Distribution areas and export countries", ""),
                ("Nature of the defect and reason for recall", c["reason"]), ("Health hazard", ""), ("Class and depth", f"{c['recall_class'] or ''} {nice(c['recall_level'])}".strip()), ("Proposed action and urgency", c["decision_note"]),
                ("Quantity recovered to date", c["quantity_recovered"] if c["quantity_recovered"] is not None else c["listed_returned"])]
        return [words("Recall assessment form for the Pharmacy and Poisons Board", f"Recall no. {c['number'] or ''}    Board informed: {d(c['authority_notified_at']) or 'not yet'}"),
                grid("", ["Item", "Company", "For the Board's use"], [[a, b, ""] for a, b in rows])], [("Decided by", "approved")]

    # ---- deviations and CAPA --------------------------------------------------------------------------------------------
    def _dev_1(self, db: Any, x: dict, d: Callable) -> tuple[list[Part], list[tuple[str, str]]]:
        capas = db.all("list_capas", deviation_id=x["id"], owner_id=None, open_only=False)
        return [kv(("Deviation no.", x["number"]), ("Department", x["department_name"]), ("Title", x["title"]), ("Relates to", nice(x["category"])), ("Location", x["location"]), ("Occurred", d(x["occurred_at"])),
                   ("Discovered", d(x["discovered_at"])), ("Batches", ", ".join(x["batches"] or [])), ("Observed deviation", x["description"]), ("Immediate action", x["immediate_action"]), ("Reported by", x["reported_by_name"])),
                kv(("Class", nice(x["classification"])), ("Reason for the class", x["classification_reason"]), ("Assessed by", x["triaged_by_name"]), ("Investigator", x["investigator_name"]), ("Due", d(x["due_date"])),
                   ("Root cause", x["root_cause"]), ("Impact on product quality", x["product_impact"]), ("Other batches", x["other_batches"]), ("Conclusion", x["conclusion"]), ("No CAPA because", x["no_capa_reason"])),
                grid("CAPA", ["Number", "Action", "Owner", "Due", "Status"], [[c["number"], c["action"], c["owner_name"], d(c["due_date"]), nice(c["status"])] for c in capas], 2)], [("Closed by", "approved")]

    def _log_dev_2(self, db: Any, span: dict, d: Callable, blank: int = 3) -> Part:
        return grid("", ["No.", "Date", "Department", "Class", "Description", "CAPA", "Target date", "Investigator", "Closed by"],
                    [[r["number"], d(r["at"]), r["department_name"], nice(r["classification"]), r["title"], r["capas"], d(r["due_date"]), r["investigator_name"], f"{r['closed_by_name'] or ''} {d(r['closed_at'])}".strip()]
                     for r in db.all("log_deviations", **span)], blank)

    def _capa_1(self, db: Any, c: dict, d: Callable) -> tuple[list[Part], list[tuple[str, str]]]:
        return [kv(("CAPA no.", c["number"]), ("Source", f"{nice(c['source'])} {c['deviation_number'] or c['source_ref'] or ''}".strip()), ("Kind", nice(c["kind"])), ("Root cause", c["deviation_root_cause"]), ("Action", c["action"]),
                   ("Owner", c["owner_name"]), ("Proposed by", c["created_by_name"]), ("Expected completion", d(c["due_date"])), ("Evidence of completion", c["implementation"]), ("Attached evidence", c["evidence_name"]),
                   ("How effectiveness is judged", c["effectiveness_criteria"]), ("Effectiveness check due", d(c["effectiveness_due"])), ("Result", c["effectiveness_result"]), ("Status", nice(c["status"])))], [("Verified by", "verified")]

    def _log_capa_2(self, db: Any, span: dict, d: Callable, blank: int = 3) -> Part:
        return grid("", ["Date", "CAPA no.", "Source", "Description", "Department", "Owner", "Closure"],
                    [[d(r["at"]), r["number"], r["source_ref"] or nice(r["source"]), r["action"], r["department_name"], r["owner_name"], d(r["verified_at"]) or nice(r["status"])] for r in db.all("log_capas", **span)], blank)

    def _log_ret_1(self, db: Any, span: dict, d: Callable, blank: int = 3) -> Part:
        return grid("", ["Date", "Number", "Product", "Batch", "Customer", "Reason", "QA inspection", "CAPA", "Closure"],
                    [[d(r["at"]), r["number"], r["product"], r["batch"], r["customer"], r["reason"],
                      f"Packaging {'intact' if r['packaging_intact'] else 'not intact'}, storage {'assured' if r['storage_assured'] else 'not assured'}{'; ' + nice(r['disposition']) if r['disposition'] else ''}", r["capas"], d(r["completed_at"])]
                     for r in db.all("log_returns", **span)], blank)

    # ---- self-inspection and risk ------------------------------------------------------------------------------------------
    def _si_1(self, db: Any, a: dict, d: Callable) -> tuple[list[Part], list[tuple[str, str]]]:
        rows = db.all("audit_findings", record_id=a["id"])
        return [kv(("Self-inspection no.", a["number"]), ("Department inspected", a["department_name"] or a["scope"]), ("Scope", a["scope"]), ("Date", d(a["conducted_from"] or a["planned_on"])), ("Inspector", a["lead_auditor_name"] or a["auditor"])),
                grid("Observations", ["No.", "Observation", "Category", "CAPA", "Responsibility", "Timeline", "QA closure"],
                     [[r["seq"], f"{r['description']} ({r['requirement']})" if r["requirement"] else r["description"], nice(r["classification"]), r["capas"] or r["response"], r["owner_name"], d(r["due_date"]), r["close_note"]] for r in rows], 8)], \
            [("Closed by", "approved")]

    def _log_qrm_1(self, db: Any, span: dict, d: Callable, blank: int = 3) -> Part:
        return grid("", ["Sr. no.", "Date of initiation", "QRM no.", "Source", "Description", "Submitted to QA", "Closure date and remarks"],
                    [[i, d(r["at"]), r["number"], f"{nice(r['source'])} {r['source_ref'] or ''}".strip(), r["title"], d(r["submitted_at"]), d(r["closed_at"]) or nice(r["status"])] for i, r in enumerate(db.all("log_risks", **span), 1)], blank)

    def _lines(self, db: Any, x: dict, blank: int = 10) -> Part:
        risk = Risk.model_validate(x["scales"]) if x["scales"] else None

        def ok(score: int | None) -> str:
            return "" if score is None or risk is None else "Yes" if risk.band(score).tone == "good" else "No"

        rows = [[r["seq"], f"{r['step']}: {r['failure_mode']}", r["effect"], r["cause"], r["controls"], r["severity"], r["occurrence"], r["detectability"], r["score"], ok(r["score"]), r["action"], r["after_severity"], r["after_occurrence"],
                 r["after_detectability"], r["after_score"], ok(r["after_score"]), r["capa_number"]] for r in db.all("risk_lines", record_id=x["id"])]
        return grid("", ["No.", "Step and failure mode", "Effect", "Probable cause", "Existing control", "S", "P", "D", "RPN", "Accepted", "Added control", "S", "P", "D", "RPN", "Accepted", "Reference"], rows, blank)

    def _qrm_2(self, db: Any, x: dict, d: Callable) -> tuple[list[Part], list[tuple[str, str]]]:
        return [kv(("Assessment", f"{x['number'] or ''} {x['title'] or ''}".strip()), ("Scope", x["scope"])), self._lines(db, x)], [("Prepared by", "authored"), ("Approved by", "approved")]

    def _qrm_3(self, db: Any, x: dict, d: Callable) -> tuple[list[Part], list[tuple[str, str]]]:
        team = db.all("people_named", ids=x["team"] or [])
        s = x["scales"]
        scales = grid("Scales", ["Score", "Severity", "Occurrence", "Detectability"], [[i + 1, *(s[k][i] if i < len(s[k]) else "" for k in ("severity", "occurrence", "detectability"))] for i in range(max(len(s[k]) for k in ("severity", "occurrence", "detectability")))]
                      if s else [], 5)
        bands = grid("Risk bands", ["Band", "Score", "Action"], [[b["name"], f"{b['low']} to {b['high']}", b["action"]] for b in s["bands"]] if s else [], 3)
        lines = [Part(n, t, "text", lines=[Line("para", v or " ")]) for n, t, v in (("1", "Purpose", x["purpose"]), ("2", "Scope", x["scope"]), ("3", "Source", f"{nice(x['source'])} {x['source_ref'] or ''}".strip()),
                 ("4", "Cross-functional team", ", ".join(f"{m['full_name']}{' (' + m['job_title'] + ')' if m['job_title'] else ''}" for m in team)), ("5", "References", x["references_used"]), ("6", "Tool used", "Failure mode and effects analysis (FMEA)"))]
        grid_part = self._lines(db, x, 5)
        grid_part.title = "Evaluation grid"
        tail = [Part(n, t, "text", lines=[Line("para", v or " ")]) for n, t, v in (("10", "Conclusion", x["conclusion"]), ("11", "Risk communication", x["communication"]))]
        for n, part in (("7", scales), ("8", bands), ("9", grid_part)):
            part.number = n
        return [*lines, scales, bands, grid_part, *tail], [("Prepared by", "authored"), ("Approved by", "approved"), ("Closed by", "verified")]

