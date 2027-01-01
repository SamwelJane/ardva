"""Computerised systems and the data integrity programme, the validation master plan, the AI and model
register, and file-import integrations (Data analytics module).

  systems   GAMP category, GxP, validation date, periodic review interval (next review worked out by the
            database from the last approved review); periodic reviews and ALCOA+ assessments recorded by
            the validation lead and approved by QA with a signature, not by the reviewer; audit trail
            reviews planned for a period and recorded with the reviewer's signature (issues name their
            deviation).
  vmp       validation master plan items: planned -> in progress -> validated (with the report) or
            withdrawn; revalidation due from the validation date.
  models    the AI register: intended use, GMP use, learning or fixed, human review, hosting, the metric
            and its threshold. A model used in a GMP decision must be fixed, reviewed by a person, not
            generative, and validated before QA approves its use with a signature (draft EU GMP Annex 22).
            Monthly monitoring; the database decides a drift alert; QA closes alerts with an assessment.
  imports   CSV files from building management or SCADA (alarm readings into monitoring points) and ERP
            (customer orders into dispatches), with their SHA-256; the same file is never imported twice;
            each rejected row is kept with its reason.
"""

from __future__ import annotations

import csv
import datetime as dt
import hashlib
import io
import json
from decimal import Decimal, InvalidOperation
from typing import Any

from app.db.base import Db
from app.domain.errors import Conflict, Invalid, SegregationOfDuties
from app.domain.policy import Principal, can, require

from .records_base import RecordsBase

PRINCIPLES = ("attributable", "legible", "contemporaneous", "original", "accurate", "complete", "consistent", "enduring", "available")
MAX_IMPORT_ROWS = 20000


IMPORT_HEADER = {"bms_alarms": ("timestamp", "point", "value"), "scada_alarms": ("timestamp", "point", "value"), "erp_orders": ("customer", "order_ref", "product_code", "quantity")}


class GovernanceService(RecordsBase):
    MODULE = "analytics"
    READ = "analytics.read"
    KINDS = {
        "systems": ("gov.system", "get_system", "list_systems", "gov.system", "CS-{SEQ:4}"),
        "vmp": ("gov.vmp_item", "get_vmp_item", "list_vmp", "gov.vmp_item", "VMP-{SEQ:4}"),
        "models": ("gov.ai_model", "get_model", "list_models", "gov.ai_model", "AI-{SEQ:4}"),
        "imports": ("gov.import_run", "get_import", "list_imports", "gov.import_run", "IMP-{YYYY}-{SEQ:4}"),
    }
    CREATE_PERMISSION = {"systems": "system.manage", "vmp": "system.manage", "models": "ai.manage", "imports": "integration.import"}

    def setup(self) -> None:
        self._creators = {"systems": self._create_system, "vmp": self._create_vmp, "models": self._create_model,
                          "imports": self._create_import}
        self._actions = {
            ("systems", "add_review"): self._add_review, ("systems", "approve_review"): self._approve_review,
            ("systems", "plan_at_review"): self._plan_at_review, ("systems", "record_at_review"): self._record_at_review,
            ("systems", "add_alcoa"): self._add_alcoa, ("systems", "approve_alcoa"): self._approve_alcoa,
            ("systems", "retire"): self._retire_system,
            ("vmp", "status"): self._vmp_status,
            ("models", "validation"): self._model_validation, ("models", "approve"): self._model_approve,
            ("models", "record"): self._model_record, ("models", "close_alert"): self._model_close_alert,
            ("models", "retire"): self._model_retire,
        }

    def children(self, db: Db, kind: str, rec: dict) -> dict[str, list]:
        if kind == "systems":
            return {"reviews": db.all("system_reviews", record_id=rec["id"]), "at_reviews": db.all("system_at_reviews", record_id=rec["id"]),
                    "alcoa": db.all("system_alcoa", record_id=rec["id"])}
        if kind == "models":
            return {"monitoring": db.all("model_monitoring", record_id=rec["id"])}
        if kind == "imports":
            return {"rejected": list(rec["rejected"])}
        return {}

    @staticmethod
    def _child(db: Db, query: str, rec: dict, data: dict, what: str) -> dict:
        row = db.one(query, child_id=data.get("child_id"), record_id=rec["id"])
        if row is None:
            raise Invalid(f"Choose a {what} of this record.", code="bad_record", details={"fields": {"child_id": "Not found."}})
        return row

    # ---- systems ----------------------------------------------------------------------------------------
    def _create_system(self, db: Db, p: Principal, data: dict) -> dict:
        code = data["code"].strip().upper()
        if db.one("system_by_code", code=code):
            raise self._bad("code", "A system has this code already.", "duplicate")
        self._person(db, data["owner_id"], "system owner")
        if data["gxp"] and not data.get("at_review_months"):
            raise self._bad("at_review_months", "A GxP system has its audit trail reviewed: give how often.")
        db.set_reason("Computerised system registered")
        out = db.must("create_system", number=code, name=data["name"].strip(), gamp_category=data["gamp_category"], gxp=bool(data["gxp"]),
                      owner_id=data["owner_id"], validated_on=data.get("validated_on"), review_months=data["review_months"],
                      at_review_months=data.get("at_review_months"), user_id=p.user_id)
        db.set_reason(None)
        return out

    def _retire_system(self, db, state, rec, data, pending):
        require(state.principal, "system.manage")
        reason = self._text(data, "reason", "The reason", 5)
        return self._step(db, "retire_system", f"System retired: {reason}", record_id=rec["id"], row_version=self._version(rec, data))

    def _add_review(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "di.review")
        outcome = data["outcome"]
        change = (data.get("change_ref") or "").strip().upper() or None
        if outcome != "remains_validated" and not change:
            raise self._bad("change_ref", "Actions or revalidation go through change control: give the change number.")
        if data["reviewed_on"] > dt.date.today():
            raise self._bad("reviewed_on", "The review has been done.")
        db.set_reason("Periodic review recorded")
        out = db.must("add_system_review", record_id=rec["id"], reviewed_on=data["reviewed_on"], outcome=outcome,
                      summary=self._text(data, "summary", "The summary", 10), change_ref=change, user_id=p.user_id)
        db.set_reason(None)
        return out

    def _approve_review(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "gov.approve")
        r = self._child(db, "get_system_review", rec, data, "review")
        if r["reviewed_by"] == p.user_id:
            raise SegregationOfDuties("QA approves the review, not the reviewer.")
        sig = self._sign(db, state, "gov.system_review", r["id"], r["row_version"], "approved",
                         {"system": rec["code"], "reviewed_on": str(r["reviewed_on"]), "outcome": r["outcome"], "summary": r["summary"]},
                         None, data, pending)
        if sig is None:
            return None
        return self._step(db, "approve_system_review", f"Periodic review of {rec['code']} approved", child_id=r["id"], record_id=rec["id"],
                          row_version=r["row_version"], user_id=p.user_id, signature_id=sig["id"])

    def _plan_at_review(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "system.manage")
        if not rec["gxp"]:
            raise Conflict("Audit trail reviews are for GxP systems.", code="not_gxp")
        if data["period_to"] < data["period_from"] or data["due_date"] < data["period_to"]:
            raise self._bad("due_date", "The period comes before the due date.")
        db.set_reason("Audit trail review planned")
        out = db.must("plan_at_review", record_id=rec["id"], period_from=data["period_from"], period_to=data["period_to"],
                      due_date=data["due_date"], user_id=p.user_id)
        db.set_reason(None)
        return out

    def _record_at_review(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "di.review")
        r = self._child(db, "get_at_review", rec, data, "audit trail review")
        outcome = data.get("outcome")
        if outcome not in ("no_issues", "issues_found"):
            raise self._bad("outcome", "Say whether issues were found.")
        deviation = (data.get("deviation_ref") or "").strip().upper() or None
        if outcome == "issues_found" and not deviation:
            raise self._bad("deviation_ref", "Issues found are a deviation: give its number.", "deviation_needed")
        findings = self._text(data, "findings", "What was reviewed and found", 5)
        sig = self._sign(db, state, "gov.at_review", r["id"], r["row_version"], "reviewed",
                         {"system": rec["code"], "period": f"{r['period_from']} to {r['period_to']}", "outcome": outcome, "findings": findings,
                          "deviation": deviation}, None, data, pending)
        if sig is None:
            return None
        return self._step(db, "record_at_review", f"Audit trail review of {rec['code']} recorded", child_id=r["id"], record_id=rec["id"],
                          row_version=r["row_version"], user_id=p.user_id, outcome=outcome, findings=findings, deviation_ref=deviation,
                          signature_id=sig["id"])

    def _add_alcoa(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "di.review")
        scores = data.get("scores") or {}
        if sorted(scores) != sorted(PRINCIPLES) or any(v not in ("met", "partly", "not_met") for v in scores.values()):
            raise self._bad("scores", "Score each of the nine ALCOA+ principles met, partly or not met.")
        actions = (data.get("actions") or "").strip() or None
        if any(v != "met" for v in scores.values()) and (not actions or len(actions) < 10):
            raise self._bad("actions", "A principle not fully met records the actions.")
        if data["next_due"] <= data["assessed_on"]:
            raise self._bad("next_due", "The next assessment comes after this one.")
        db.set_reason("ALCOA+ assessment recorded")
        out = db.must("add_alcoa", record_id=rec["id"], assessed_on=data["assessed_on"], scores=json.dumps(scores), actions=actions,
                      next_due=data["next_due"], user_id=p.user_id)
        db.set_reason(None)
        return out

    def _approve_alcoa(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "gov.approve")
        a = self._child(db, "get_alcoa", rec, data, "assessment")
        if a["assessed_by"] == p.user_id:
            raise SegregationOfDuties("QA approves the assessment, not the assessor.")
        sig = self._sign(db, state, "gov.alcoa_assessment", a["id"], a["row_version"], "approved",
                         {"system": rec["code"], "assessed_on": str(a["assessed_on"]), "scores": a["scores"], "next_due": str(a["next_due"])},
                         None, data, pending)
        if sig is None:
            return None
        return self._step(db, "approve_alcoa", f"ALCOA+ assessment of {rec['code']} approved", child_id=a["id"], record_id=rec["id"],
                          row_version=a["row_version"], user_id=p.user_id, signature_id=sig["id"])

    # ---- validation master plan ----------------------------------------------------------------------------
    def _create_vmp(self, db: Db, p: Principal, data: dict) -> dict:
        code = data["code"].strip().upper()
        if db.one("vmp_by_code", code=code):
            raise self._bad("code", "The plan has an item with this code already.", "duplicate")
        db.set_reason("Validation master plan item added")
        out = db.must("create_vmp_item", number=code, title=data["title"].strip(), kind=data["kind"],
                      subject_ref=(data.get("subject_ref") or "").strip().upper() or None, planned_by_date=data.get("planned_by_date"),
                      revalidation_months=data.get("revalidation_months"), user_id=p.user_id)
        db.set_reason(None)
        return out

    def _vmp_status(self, db, state, rec, data, pending):
        require(state.principal, "system.manage")
        status = data.get("status")
        if status not in ("in_progress", "validated", "withdrawn") or status == rec["status"]:
            raise self._bad("status", "Choose the new status.")
        report = (data.get("report_ref") or "").strip() or None
        validated = data.get("validated_on")
        if status == "validated" and (not report or not validated):
            raise self._bad("report_ref", "A validated item gives its report and the date.")
        reason = self._text(data, "reason", "The reason")
        return self._step(db, "set_vmp_status", f"{rec['code']} {status.replace('_', ' ')}: {reason}", record_id=rec["id"],
                          row_version=self._version(rec, data), status=status,
                          validated_on=validated if status == "validated" else rec["validated_on"],
                          report_ref=report if status == "validated" else rec["report_ref"])

    # ---- AI register ------------------------------------------------------------------------------------------
    def _create_model(self, db: Db, p: Principal, data: dict) -> dict:
        code = data["code"].strip().upper()
        version = data["version"].strip()
        if db.scalar("model_exists", code=code, version=version):
            raise self._bad("version", "This version is registered already; a change is a new version.", "duplicate")
        if data["gmp_use"] and (data["learning"] or not data["human_review"] or data.get("generative")):
            raise self._bad("gmp_use", "A model in a GMP decision is fixed (not learning), has its output reviewed by a person and is not "
                            "generative.", "not_allowed_for_gmp")
        db.set_reason("Model registered")
        out = db.must("create_model", code=code, version=version, name=data["name"].strip(), intended_use=data["intended_use"].strip(),
                      gmp_use=bool(data["gmp_use"]), learning=bool(data["learning"]), human_review=bool(data["human_review"]),
                      generative=bool(data.get("generative")), hosting=data["hosting"].strip(), metric=data["metric"].strip(),
                      threshold=data["threshold"], higher_is_better=bool(data.get("higher_is_better", True)), user_id=p.user_id)
        db.set_reason(None)
        return out

    def _model_validation(self, db, state, rec, data, pending):
        require(state.principal, "ai.manage")
        if data["validated_on"] > dt.date.today():
            raise self._bad("validated_on", "The validation is done.")
        return self._step(db, "set_model_validation", "Model validation recorded", record_id=rec["id"], row_version=self._version(rec, data),
                          validation_ref=self._text(data, "validation_ref", "The validation report"), validated_on=data["validated_on"])

    def _model_approve(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "gov.approve")
        if rec["owner_id"] == p.user_id:
            raise SegregationOfDuties("QA approves the use, not the model owner.")
        if rec["gmp_use"] and not rec["validation_ref"]:
            raise Conflict("A model in a GMP use is validated first.", code="validation_needed")
        self._version(rec, data)
        sig = self._sign(db, state, "gov.ai_model", rec["id"], rec["row_version"], "approved",
                         {"model": rec["number"], "intended_use": rec["intended_use"], "gmp_use": rec["gmp_use"], "learning": rec["learning"],
                          "validation": rec["validation_ref"], "metric": rec["metric"], "threshold": str(rec["threshold"])}, None, data, pending)
        if sig is None:
            return None
        return self._step(db, "approve_model", f"{rec['number']} approved for use", record_id=rec["id"], row_version=rec["row_version"],
                          user_id=p.user_id, signature_id=sig["id"])

    def _model_record(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "ai.manage")
        if rec["status"] != "in_use":
            raise Conflict("Monitoring is recorded for a model in use.", code="record_locked")
        period = dt.date(data["period"].year, data["period"].month, 1)
        db.set_reason(f"Monitoring of {rec['number']} recorded")
        out = db.must("add_monitoring", record_id=rec["id"], period=period, value=data["value"], sample_size=data["sample_size"], user_id=p.user_id)
        db.set_reason(None)
        return out

    def _model_close_alert(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "gov.approve")
        x = self._child(db, "get_monitoring", rec, data, "monitoring result")
        if rec["owner_id"] == p.user_id:
            raise SegregationOfDuties("QA closes a drift alert, not the model owner.")
        return self._step(db, "close_alert", f"Drift alert on {rec['number']} closed", child_id=x["id"], record_id=rec["id"],
                          row_version=x["row_version"], user_id=p.user_id, note=self._text(data, "note", "The assessment", 10))

    def _model_retire(self, db, state, rec, data, pending):
        require(state.principal, "ai.manage")
        reason = self._text(data, "reason", "The reason", 5)
        return self._step(db, "retire_model", f"{rec['number']} retired: {reason}", record_id=rec["id"], row_version=self._version(rec, data),
                          reason=reason)

    # ---- imports ------------------------------------------------------------------------------------------------
    def _create_import(self, db: Db, p: Principal, data: dict) -> dict:
        source = data["source"]
        content: str = data["content"]
        raw = content.encode("utf-8")
        sha = hashlib.sha256(raw).hexdigest()
        done = db.scalar("import_exists", source=source, sha256=sha)
        if done:
            raise Conflict(f"This file was imported already as {done}.", code="already_imported")
        need = "engineering" if source in ("bms_alarms", "scada_alarms") else "warehouse"
        if not db.scalar("module_enabled", code=need):
            raise Conflict(f"These rows go into the {need} module, which is off.", code="module_off")
        reader = csv.DictReader(io.StringIO(content.lstrip("\ufeff")))
        header = [h.strip().lower() for h in (reader.fieldnames or [])]
        want = list(IMPORT_HEADER[source])
        if header[:len(want)] != want:
            raise Invalid(f"The file's first line is the header: {','.join(want)}.", code="bad_header", details={"fields": {"content": "Header."}})
        rows = list(reader)
        if len(rows) > MAX_IMPORT_ROWS:
            raise Invalid(f"At most {MAX_IMPORT_ROWS} rows per file.", code="too_many_rows")
        rejected: list[dict[str, Any]] = []
        imported = 0
        db.set_reason(f"Imported from {data['file_name']} (SHA-256 {sha[:12]})")
        for n, row in enumerate(rows, start=2):
            r = {k.strip().lower(): (v or "").strip() for k, v in row.items() if k}
            why = self._import_bms(db, p, r, data["file_name"]) if need == "engineering" else self._import_erp(db, p, r)
            if why:
                rejected.append({"line": n, "reason": why, "row": r})
            else:
                imported += 1
        out = db.must("create_import", number=self._number(db, "imports"), source=source, file_name=data["file_name"], sha256=sha,
                      rows_total=len(rows), rows_imported=imported, rows_rejected=len(rejected), rejected=json.dumps(rejected), user_id=p.user_id)
        db.set_reason(None)
        return {**out, "rows_imported": imported, "rows_rejected": len(rejected), "sha256": sha}

    @staticmethod
    def _import_bms(db: Db, p: Principal, r: dict, file_name: str) -> str | None:
        try:
            at = dt.datetime.fromisoformat(r["timestamp"].replace("Z", "+00:00"))
        except ValueError:
            return "The time is not ISO 8601 (for example 2026-12-30T08:00:00+03:00)."
        if at.tzinfo is None:
            return "The time has no time zone."
        if at > dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=5):
            return "The time is in the future."
        try:
            value = Decimal(r["value"])
        except (InvalidOperation, KeyError):
            return "The value is not a number."
        point = db.one("point_code_exists", code=r.get("point", "").upper())
        if point is None or not point["active"]:
            return "No monitoring point in use has this code."
        if db.scalar("reading_exists", point_id=point["id"], sampled_at=at):
            return "This point has a reading at this time already."
        db.must("add_monitoring_result", record_id=point["id"], sampled_at=at, value=value, comment=f"Imported from {file_name}", source="import", user_id=p.user_id)
        return None

    @staticmethod
    def _import_erp(db: Db, p: Principal, r: dict) -> str | None:
        try:
            qty = Decimal(r["quantity"])
        except (InvalidOperation, KeyError):
            return "The quantity is not a number."
        if qty <= 0 or len(r.get("customer", "")) < 2:
            return "Give the customer and a positive quantity."
        mat = db.one("material_by_code", code=r.get("product_code", "").upper())
        if mat is None or mat["kind"] != "finished" or not mat["active"]:
            return "No finished product in use has this code."
        # the same order sent again, for example in a corrected file, must not become a second dispatch
        again = db.scalar("dispatch_already", customer=r["customer"], order_ref=r["order_ref"], material_id=mat["id"], quantity=qty) if r.get("order_ref") else None
        if again:
            return f"This order is in the system already as {again}."
        db.must("create_dispatch", number=GovernanceService._dispatch_number(db), customer=r["customer"], order_ref=r.get("order_ref", ""),
                material_id=mat["id"], quantity=qty, created_by=p.user_id, customer_id=None, sales_line_id=None)
        return None

    @staticmethod
    def _dispatch_number(db: Db) -> str:
        db.run("ensure_numbering", key="stock.dispatch", pattern="DSP-{YYYY}-{SEQ:5}")
        return str(db.scalar("next_number", key="stock.dispatch"))

    # ---- Waiting for you --------------------------------------------------------------------------------------------
    def tasks(self, db: Db, p: Principal) -> dict[str, list[dict]]:
        out: dict[str, list[dict]] = {}
        if can(p, "gov.approve"):
            out["governance_to_approve"] = [r for r in db.all("reviews_to_approve") if r["reviewed_by"] != p.user_id]
            out["models_to_approve"] = [r for r in db.all("list_models", open_only=True, search=None)
                                        if r["status"] == "draft" and r["owner_id"] != p.user_id]
            out["drift_alerts"] = db.all("drift_alerts")
        if can(p, "di.review"):
            out["at_reviews_due"] = db.all("at_reviews_due")
        if can(p, "system.manage"):
            out["periodic_reviews_due"] = db.all("periodic_reviews_due")
        if can(p, "ai.manage"):
            out["model_monitoring_due"] = db.all("models_without_monitoring")
        return out
