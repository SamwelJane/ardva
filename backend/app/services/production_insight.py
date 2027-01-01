"""Production and laboratory figures, schedules, choices for the forms, reports, prints and settings. Only the settings and document links change anything."""

from __future__ import annotations

import datetime as dt
from typing import Any
from zoneinfo import ZoneInfo

from app.db.base import Db
from app.domain.errors import Conflict, Invalid, NotFound
from app.domain.policy import Principal, can, require
from app.output.labels import plain_label
from app.output.production import batch_record_pdf, certificate_of_analysis_pdf

from .common import log, require_module
from .output import OutputService

# code -> (title, query, area, basis, takes a period)
REPORTS: dict[str, tuple[str, str, str, str, bool]] = {
    "batches": ("Batches", "report_prod_batches", "production", "past", True),
    "plan": ("Planned against actual", "report_prod_plan", "production", "past", True),
    "yield": ("Yield", "report_prod_yield", "production", "past", True),
    "materials": ("Materials dispensed", "report_prod_materials", "production", "past", True),
    "limits": ("Values and readings outside their limits", "report_prod_limits", "production", "past", True),
    "reconciliation": ("Reconciliation", "report_prod_reconciliation", "production", "past", True),
    "samples": ("Samples and time to result", "report_lab_samples", "laboratory", "past", True),
    "results": ("Results", "report_lab_results", "laboratory", "past", True),
    "investigations": ("OOS and out-of-trend records", "report_lab_investigations", "laboratory", "past", True),
    "workload": ("Work of the analysts", "report_lab_workload", "laboratory", "past", True),
    "reagents": ("Reagents and standards by use-by date", "report_lab_reagents", "laboratory", "current", False),
    "retained": ("Samples kept", "report_lab_retained", "laboratory", "current", False),
    "corrections": ("Corrections", "report_prod_corrections", "both", "past", True),
}
BASIS = {"current": "As the records stand now.", "past": "What was recorded in the period."}
CHOICES = {"mbrs": "choose_mbrs", "specs": "choose_specs", "orders": "choose_orders", "bulk": "choose_bulk", "batches": "choose_open_batches", "methods": "choose_methods", "reagents": "choose_reagents",
           "lines": "choose_prod_assets", "equipment": "choose_prod_assets", "instruments": "choose_prod_assets", "documents": "choose_documents"}
ASSET_KINDS = {"lines": {"equipment", "room"}, "equipment": {"equipment", "instrument", "tooling"}, "instruments": {"instrument"}}
DOCUMENTED = {"mbrs": "mbr", "specs": "spec", "methods": "method"}


class ProductionInsightMixin:
    MODULE: str
    READ: str
    _record: Any
    _text: Any
    _step: Any
    children: Any

    def _look(self, db: Db, p: Principal) -> None:
        require_module(db, self.MODULE)
        require(p, self.READ)

    @staticmethod
    def _tz(db: Db) -> str:
        return str(db.scalar("kpi_time_zone") or "UTC")

    def _today(self, db: Db) -> dt.date:
        """The day it is where the company works, which is not always the server's."""
        return dt.datetime.now(ZoneInfo(self._tz(db))).date()

    # ---- overview -------------------------------------------------------------------------------------
    def overview(self, db: Db, p: Principal) -> dict:
        self._look(db, p)
        db.run("ensure_production_setting")
        materials = []
        if db.scalar("module_enabled", code="warehouse"):
            for b in db.all("list_batches", open_only=True, search=None):
                if b["status"] in ("planned", "in_progress"):
                    short = [m["material_code"] for m in self.batch_materials(db, b) if m["short"]]  # type: ignore[attr-defined]
                    if short:
                        materials.append({"id": b["id"], "number": b["number"], "product": b["product"], "short": short})
        return {"counts": db.must("production_counts"), "months": db.all("production_months", tz=self._tz(db)), "running": db.all("running_batches"), "samples": db.all("samples_in_work"),
                "short": materials[:8], "short_count": len(materials), "settings": db.must("production_setting"),
                "set_up": {"mbrs": bool(db.all("choose_mbrs")), "specs": bool(db.all("choose_specs")), "engineering": bool(db.scalar("module_enabled", code="engineering"))}}

    # ---- schedules ----------------------------------------------------------------------------------------
    @staticmethod
    def _window(today: dt.date, date_from: dt.date | None, date_to: dt.date | None, before: int, after: int, most: int) -> tuple[dt.date, dt.date]:
        first = date_from or today - dt.timedelta(days=before)
        last = date_to or first + dt.timedelta(days=before + after)
        if last < first or (last - first).days > most:
            raise Invalid(f"Choose a period of at most {most} days.", code="bad_period", details={"fields": {"date_from": "Not after the last day."}})
        return first, last

    def schedule(self, db: Db, p: Principal, date_from: dt.date | None, date_to: dt.date | None) -> dict:
        self._look(db, p)
        first, last = self._window(self._today(db), date_from, date_to, 3, 24, 120)
        rows = db.all("schedule_batches", date_from=first, date_to=last, tz=self._tz(db))
        busy = [b for b in rows if b["line_id"] and b["planned_start"] and b["status"] in ("planned", "in_progress")]
        for b in rows:
            b["conflicts"] = [c["number"] for c in busy if b in busy and c is not b and c["line_id"] == b["line_id"] and c["planned_start"] <= b["planned_end"] and c["planned_end"] >= b["planned_start"]]
        return {"date_from": first, "date_to": last, "today": self._today(db), "lines": db.all("schedule_lines"),
                "batches": [b for b in rows if b["planned_start"]], "unplanned": [b for b in rows if not b["planned_start"]]}

    def stability_schedule(self, db: Db, p: Principal, date_from: dt.date | None, date_to: dt.date | None) -> dict:
        self._look(db, p)
        first, last = self._window(self._today(db), date_from, date_to, 30, 180, 1100)
        return {"date_from": first, "date_to": last, "pulls": db.all("stability_schedule", date_from=first, date_to=last, tz=self._tz(db))}

    def instruments(self, db: Db, p: Principal) -> list[dict]:
        """The instruments of the engineering register, with what engineering says about them. There is no second register here."""
        self._look(db, p)
        return db.all("lab_instruments") if db.scalar("module_enabled", code="engineering") else []

    # ---- choices --------------------------------------------------------------------------------------------------
    def lookups(self, db: Db, p: Principal, name: str) -> list[dict]:
        self._look(db, p)
        if name not in CHOICES:
            raise NotFound("There is no such list.")
        if name in ASSET_KINDS and not db.scalar("module_enabled", code="engineering"):
            return []
        if name == "documents":
            if not db.scalar("module_enabled", code="documents"):
                return []
            return [{"value": d["value"], "label": d["label"]} for d in db.all("choose_documents") if can(p, "docs.read", d["department_id"])]
        rows = db.all(CHOICES[name])
        if name in ASSET_KINDS:
            rows = [r for r in rows if r["kind"] in ASSET_KINDS[name]]
        return [{"id": r["id"], "value": r["value"], "label": r["label"]} for r in rows]

    # ---- reports ------------------------------------------------------------------------------------------------------
    def report_list(self, db: Db, p: Principal) -> list[dict]:
        self._look(db, p)
        return [{"code": k, "title": v[0], "area": v[2], "basis": v[3], "period": v[4]} for k, v in REPORTS.items()]

    def report(self, db: Db, p: Principal, code: str, date_from: dt.date | None, date_to: dt.date | None) -> dict:
        self._look(db, p)
        if code not in REPORTS:
            raise NotFound("There is no such report.")
        title, query, _, basis, period = REPORTS[code]
        today = self._today(db)
        first, last = date_from or today - dt.timedelta(days=90), date_to or today
        if period and first > last:
            raise Invalid("The first day is after the last day.", code="bad_period", details={"fields": {"date_from": "Not after the last day."}})
        rows = db.all(query, **({"date_from": first, "date_to": last, "tz": self._tz(db)} if period else {}))
        return {"code": code, "title": title, "basis": basis, "basis_text": BASIS[basis], "date_from": first if period else None, "date_to": last if period else None, "rows": rows}

    # ---- prints ----------------------------------------------------------------------------------------------------------
    @staticmethod
    def record_signatures(db: Db, kind: str, record_id: Any) -> list[dict]:
        """Every signature of the record, also those on its steps, corrections and reconciliations, with what was signed."""
        return db.all("batch_signatures" if kind == "batches" else "sample_signatures", record_id=record_id)

    def batch_record(self, db: Db, p: Principal, record_id: Any) -> tuple[str, bytes]:
        self._look(db, p)
        rec = self._record(db, "batches", record_id)
        kids = self.children(db, "batches", rec)
        signatures = self.record_signatures(db, "batches", record_id)
        data = batch_record_pdf(layout=OutputService().layout(db), batch=rec, children=kids, signatures=signatures, printed_by=p.username, printed_at=dt.datetime.now(dt.timezone.utc))
        log(db, "BATCH_RECORD_PRINTED", table="prod.batch", record=record_id, details={"number": rec["number"], "status": rec["status"]})
        return f"{rec['number']}-batch-record.pdf", data

    def certificate(self, db: Db, p: Principal, record_id: Any) -> tuple[str, bytes]:
        """A certificate of analysis: only from a sample whose results a second person reviewed and signed."""
        self._look(db, p)
        rec = self._record(db, "samples", record_id)
        if rec["status"] not in ("approved", "rejected"):
            raise Conflict("The certificate is made from reviewed results: the sample is not reviewed yet.", code="not_reviewed")
        kids = self.children(db, "samples", rec)
        signatures = self.record_signatures(db, "samples", record_id)
        data = certificate_of_analysis_pdf(layout=OutputService().layout(db), sample=rec, tests=kids["tests"], signatures=signatures, printed_by=p.username, printed_at=dt.datetime.now(dt.timezone.utc))
        log(db, "CERTIFICATE_PRINTED", table="lab.sample", record=record_id, details={"number": rec["number"], "status": rec["status"]})
        return f"{rec['number']}-certificate.pdf", data

    def label(self, db: Db, p: Principal, kind: str, record_id: Any) -> tuple[str, bytes]:
        self._look(db, p)
        r = self._record(db, kind, record_id)
        if kind == "samples":
            head, title = {"testing": "Sample", "review": "Sample", "approved": "Approved", "rejected": "Rejected"}[r["status"]], f"{r['source_kind']} {r['source_ref']}"
            tone = {"approved": "good", "rejected": "bad"}.get(r["status"], "neutral")
            rows = [("Sample", r["number"]), ("Test to", r["spec_number"]), ("Taken", f"{r['sampled_at']:%Y-%m-%d}"), ("By", r["sampled_by_name"]), ("Point", r["sampling_point"] or "-"),
                    ("Storage", r["storage"] or "-"), ("Keep until", r["keep_until"] or "-")]
        else:
            word = "expired" if r["expired"] else {"waiting": "do not use yet", "approved": "approved"}.get(r["status"], r["status"])
            head, title, tone = word, r["name"], "good" if word == "approved" else "bad" if word in ("expired", "rejected", "finished") else "warn"
            rows = [("Number", r["number"]), ("Lot", r["source_lot"] or "-"), ("Strength", f"{r['strength']:g} {r['strength_unit']}" if r["strength"] is not None else "-"), ("Received", r["received_on"]),
                    ("Opened", r["opened_on"] or "-"), ("Use by", r["use_by"]), ("Storage", r["storage"] or "-")]
        return f"{r['number']}-label.pdf", plain_label(OutputService().layout(db), head=head, tone=tone, title=title, rows=rows, code=r["number"], printed_by=p.username,
                                                       printed_at=dt.datetime.now(dt.timezone.utc))

    # ---- files --------------------------------------------------------------------------------------------------------------------
    FILES = {"batches": ("batch", ("batch.execute", "batch.verify", "batch.review")), "samples": ("sample", ("result.enter", "sample.manage")), "reagents": ("reagent", ("reagent.manage",))}

    def attach(self, db: Db, p: Principal, kind: str, record_id: Any, file_id: Any, title: str) -> dict:
        self._look(db, p)
        if kind not in self.FILES:
            raise NotFound("Files are not attached to these records.")
        subject, who = self.FILES[kind]
        if not any(can(p, x) for x in who):
            require(p, who[0])
        rec = self._record(db, kind, record_id)
        if rec["status"] in ("released",) or (kind != "reagents" and rec["status"] in ("rejected", "approved")):
            raise Conflict("Files are attached before the decision on the record.", code="record_locked")
        db.set_reason(f"File attached: {title}")
        out = db.must("add_attachment", subject=subject, record_id=record_id, file_id=file_id, title=title.strip(), user_id=p.user_id)
        db.set_reason(None)
        return out

    # ---- settings, procedures --------------------------------------------------------------------------------------------------------
    def settings(self, db: Db, p: Principal) -> dict:
        self._look(db, p)
        db.run("ensure_production_setting")
        return db.must("production_setting")

    def save_settings(self, db: Db, p: Principal, data: dict) -> dict:
        self._look(db, p)
        require(p, "production.settings")
        db.run("ensure_production_setting")
        return self._step(db, "update_production_setting", self._text(data, "reason", "The reason"), row_version=data["row_version"],
                          **{k: data[k] for k in ("require_production_review", "require_sample_receipt", "require_result_instrument")})

    def documents(self, db: Db, p: Principal | None, record_id: Any = None) -> list[dict]:
        """Linked controlled documents the person may read; none while the documents module is off."""
        if p is None or not db.scalar("module_enabled", code="documents"):
            return []
        return [d for d in db.all("production_documents", record_id=record_id) if can(p, "docs.read", d["department_id"])]

    def procedures(self, db: Db, p: Principal) -> list[dict]:
        self._look(db, p)
        return self.documents(db, p)

    def link_document(self, db: Db, p: Principal, subject: str, record_id: Any, document_id: Any) -> dict:
        self._look(db, p)
        require(p, "production.settings")
        doc = next((d for d in db.all("choose_documents") if str(d["id"]) == str(document_id)), None)
        if doc is None or not can(p, "docs.read", doc["department_id"]):
            raise Invalid("Choose a document with an effective version.", code="bad_record", details={"fields": {"document_id": "Choose a document."}})
        if any(str(d["document_id"]) == str(document_id) and d["subject"] == subject for d in db.all("production_documents", record_id=record_id)):
            raise Conflict("The document is linked already.", code="record_locked")
        db.set_reason("Document linked")
        out = db.must("link_production_document", subject=subject, record_id=record_id, document_id=document_id, user_id=p.user_id)
        db.set_reason(None)
        return out

    def end_link(self, db: Db, p: Principal, child_id: Any, reason: str) -> dict:
        self._look(db, p)
        require(p, "production.settings")
        db.set_reason(f"Document link ended: {reason}")
        out = db.one("end_production_link", child_id=child_id)
        db.set_reason(None)
        if out is None:
            raise Conflict("The link has ended already.", code="record_locked")
        return out

    def document_steps(self) -> dict:
        def link(subject: str):
            return lambda db, state, rec, data, pending: self.link_document(db, state.principal, subject, rec["id"], data["document_id"])

        def unlink(db, state, rec, data, pending):
            return self.end_link(db, state.principal, data["child_id"], self._text(data, "reason", "The reason"))
        return {**{(k, "link_document"): link(s) for k, s in DOCUMENTED.items()}, **{(k, "unlink_document"): unlink for k in DOCUMENTED}}
