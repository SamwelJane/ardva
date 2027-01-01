"""Quality management, second part: change control, complaints, returned
product, recalls, suppliers, audits and inspections, management review.

Every record type has the same shape for the screens: create, list, get, and
named steps ("actions"). Each step checks its permission and the person's role
in the record here, and the database checks the same rules again (0015).

  changes     proposed -> approval (impact assessed) -> implementation (approved, signed)
              or rejected (signed) -> review (all actions done) -> closed (reviewed, signed)
  complaints  received -> investigation -> approval -> closed (reply recorded, signed)
  returns     quarantine -> decided (disposition, signed) -> completed
  recalls     proposed -> in_progress (decided, signed; authority told) or not_recalled
              -> closed (every customer told, quantities reconciled, signed)
  suppliers   proposed -> approved or conditional (signed; reviewed again by a date) -> disqualified (signed)
  audits      planned -> reported (with findings) -> closed (every finding closed, signed)
  reviews     draft (inputs calculated from the records) -> held -> approved (senior management, signed)
"""

from __future__ import annotations

import datetime as dt
import json
import re
import uuid
from collections.abc import Callable
from typing import Any

from app.db.base import Db
from app.domain.errors import Conflict, Forbidden, Invalid, NotFound, SegregationOfDuties, StaleVersion
from app.domain.policy import Principal, can, require

from .admin import SignatureService
from .auth import AuthService
from .common import AuthState, Pending, need_reason, require_module

MODULE = "quality"
BATCH = re.compile(r"[A-Z0-9][A-Z0-9/._-]{0,39}")
COMPLAINT_DAYS = {"minor": 30, "major": 30, "critical": 7}

# kind -> (table, get query, list query, number key, number pattern)
KINDS: dict[str, tuple[str, str, str, str, str]] = {
    "changes": ("quality.change_request", "get_change", "list_changes", "quality.change", "CC-{YYYY}-{SEQ:4}"),
    "complaints": ("quality.complaint", "get_complaint", "list_complaints", "quality.complaint", "CMP-{YYYY}-{SEQ:4}"),
    "returns": ("quality.product_return", "get_return", "list_returns", "quality.return", "RET-{YYYY}-{SEQ:4}"),
    "recalls": ("quality.recall", "get_recall", "list_recalls", "quality.recall", "RCL-{YYYY}-{SEQ:3}"),
    "suppliers": ("quality.supplier", "get_supplier", "list_suppliers", "quality.supplier", "SUP-{SEQ:4}"),
    "audits": ("quality.audit", "get_audit", "list_audits", "quality.audit", "AUD-{YYYY}-{SEQ:3}"),
    "reviews": ("quality.management_review", "get_review", "list_reviews", "quality.review", "MR-{YYYY}-{SEQ:2}"),
}
CREATE_PERMISSION = {"changes": "change.propose", "complaints": "complaint.record", "returns": "complaint.record",
                     "recalls": "recall.manage", "suppliers": "supplier.manage", "audits": "audit.manage",
                     "reviews": "review.manage"}


def _batches(values: list[str]) -> list[str]:
    clean = sorted({v.strip().upper() for v in values if v.strip()})
    bad = [b for b in clean if not BATCH.fullmatch(b)]
    if bad:
        raise Invalid("Batch numbers are letters, digits and - / . _ only.", code="bad_batch",
                      details={"fields": {"batches": ", ".join(bad)}})
    return clean


def _pg_array(values: list[str]) -> str:
    return "{" + ",".join(f'"{v}"' for v in values) + "}"


class QualityRecordsService:
    def __init__(self, auth: AuthService, signatures: SignatureService) -> None:
        self.auth = auth
        self.signatures = signatures
        self._actions: dict[tuple[str, str], Callable[..., dict | None]] = {
            ("changes", "assess"): self._change_assess, ("changes", "return"): self._change_return,
            ("changes", "decide"): self._change_decide, ("changes", "add_action"): self._change_add_action,
            ("changes", "action_done"): self._change_action_done, ("changes", "action_cancel"): self._change_action_cancel,
            ("changes", "implemented"): self._change_implemented, ("changes", "close"): self._change_close,
            ("complaints", "triage"): self._complaint_triage, ("complaints", "save"): self._complaint_save,
            ("complaints", "submit"): self._complaint_submit, ("complaints", "return"): self._complaint_return,
            ("complaints", "close"): self._complaint_close,
            ("returns", "decide"): self._return_decide, ("returns", "complete"): self._return_complete,
            ("recalls", "decide"): self._recall_decide, ("recalls", "add_contact"): self._recall_add_contact,
            ("recalls", "fill_from_shipments"): self._recall_fill_from_shipments,
            ("recalls", "update_contact"): self._recall_update_contact, ("recalls", "close"): self._recall_close,
            ("suppliers", "approve"): self._supplier_approve, ("suppliers", "disqualify"): self._supplier_disqualify,
            ("audits", "report"): self._audit_report, ("audits", "cancel"): self._audit_cancel,
            ("audits", "add_finding"): self._audit_add_finding, ("audits", "respond"): self._audit_respond,
            ("audits", "judge"): self._audit_judge, ("audits", "close"): self._audit_close,
            ("reviews", "refresh"): self._review_refresh, ("reviews", "hold"): self._review_hold,
            ("reviews", "approve"): self._review_approve,
        }

    # ---- shared ----------------------------------------------------------------------------------
    def _kind(self, kind: str) -> tuple[str, str, str, str, str]:
        if kind not in KINDS:
            raise NotFound("There is no such kind of quality record.")
        return KINDS[kind]

    def _record(self, db: Db, kind: str, record_id: uuid.UUID) -> dict:
        row = db.one(self._kind(kind)[1], record_id=record_id)
        if row is None:
            raise NotFound("The record was not found.")
        return row

    def _number(self, db: Db, kind: str, department_id: Any = None) -> str:
        _, _, _, key, pattern = self._kind(kind)
        db.run("ensure_numbering", key=key, pattern=pattern)
        return str(db.scalar("issue_number", key=key, department_id=department_id, site_id=None))

    def _person(self, db: Db, user_id: Any, role: str) -> None:
        if user_id is None or db.one("active_user", user_id=user_id) is None:
            raise Invalid(f"Choose an active person as the {role}.", code="bad_person")

    @staticmethod
    def _step(db: Db, query: str, why: str, /, **params: Any) -> dict:
        db.set_reason(why)
        out = db.scalar(query, **params)
        db.set_reason(None)
        if out is None:
            raise StaleVersion("The record was changed by someone else, or is not at this step. Reload it.")
        return {"row_version": out}

    def _sign(self, db: Db, state: AuthState, kind: str, rec: dict, meaning: str, content: dict, reason: str | None,
              data: dict, pending: Pending) -> dict | None:
        sig = data.get("signature") or {}
        method = self.auth.check_signature(db, state, sig.get("password", ""), sig.get("code"), pending)
        if method is None:
            return None
        table = self._kind(kind)[0]
        return self.signatures.sign(db, state, record_table=table, record_id=str(rec["id"]),
                                    record_version=rec["row_version"], meaning=meaning,
                                    content={"record": table, "number": rec.get("number"), **content},
                                    reason=reason, auth_method=method)

    @staticmethod
    def _text(data: dict, key: str, label: str, n: int = 3) -> str:
        value = (data.get(key) or "").strip()
        if len(value) < n:
            raise Invalid(f"{label} is needed.", code="bad_record", details={"fields": {key: f"At least {n} characters."}})
        return value

    @staticmethod
    def _version(rec: dict, data: dict) -> int:
        if data.get("row_version") != rec["row_version"]:
            raise StaleVersion("The record was changed by someone else. Reload it.")
        return int(rec["row_version"])

    # ---- generic entry points ------------------------------------------------------------------------
    def records(self, db: Db, p: Principal, kind: str, *, open_only: bool = False, search: str | None = None) -> list[dict]:
        require_module(db, MODULE)
        query = self._kind(kind)[2]
        rows = db.all(query, open_only=open_only, search=(search or "").strip() or None)
        if can(p, "quality.read"):
            return rows
        if kind == "changes" and can(p, "change.propose"):
            return [r for r in rows if r["proposed_by"] == p.user_id]
        require(p, "quality.read")
        return rows

    def get(self, db: Db, p: Principal, kind: str, record_id: uuid.UUID) -> dict:
        require_module(db, MODULE)
        rec = self._record(db, kind, record_id)
        if not can(p, "quality.read"):
            if not (kind == "changes" and rec["proposed_by"] == p.user_id):
                require(p, "quality.read")
        out: dict[str, Any] = {"record": rec, "children": {}, "capas": [],
                               "signatures": db.all("signatures_for_record", record_table=self._kind(kind)[0],
                                                    record_id=str(record_id))}
        if kind == "changes":
            out["children"]["actions"] = db.all("change_actions", record_id=record_id)
        elif kind == "recalls":
            out["children"]["contacts"] = db.all("recall_contacts", record_id=record_id)
        elif kind == "audits":
            out["children"]["findings"] = db.all("audit_findings", record_id=record_id)
        elif kind == "suppliers":
            out["children"]["audits"] = db.all("supplier_audits", record_id=record_id)
        if kind in ("complaints", "audits", "reviews"):
            out["capas"] = db.all("capas_from_source", record_id=record_id)
        return out

    def create(self, db: Db, p: Principal, kind: str, data: dict) -> dict:
        require_module(db, MODULE)
        self._kind(kind)
        require(p, CREATE_PERMISSION[kind])
        if kind == "changes":
            if data.get("temporary_until") and data["temporary_until"] <= dt.date.today():
                raise Invalid("A temporary change ends after today.", code="bad_date")
            return db.must("create_change", number=self._number(db, kind, data.get("department_id")), title=data["title"].strip(),
                           description=data["description"].strip(), justification=data["justification"].strip(),
                           change_type=data["change_type"], temporary_until=data.get("temporary_until"),
                           department_id=data.get("department_id"), proposed_by=p.user_id)
        if kind == "complaints":
            return db.must("create_complaint", number=self._number(db, kind), received_at=data["received_at"],
                           channel=data["channel"], complainant=data["complainant"].strip(),
                           contact=(data.get("contact") or "").strip() or None, product=data["product"].strip(),
                           batch=next(iter(_batches([data.get("batch") or ""])), None), description=data["description"].strip(),
                           category=data["category"],
                           adverse_event=bool(data.get("adverse_event")) or data["category"] == "adverse_event",
                           recorded_by=p.user_id)
        if kind == "returns":
            complaint_id = None
            if data.get("complaint_number"):
                complaint_id = db.scalar("complaint_by_number", number=data["complaint_number"].strip().upper())
                if complaint_id is None:
                    raise Invalid("No complaint has that number.", code="bad_link",
                                  details={"fields": {"complaint_number": "Not found."}})
            return db.must("create_return", number=self._number(db, kind), customer=data["customer"].strip(),
                           product=data["product"].strip(), batch=_batches([data["batch"]])[0], quantity=data["quantity"],
                           unit=data["unit"].strip(), reason=data["reason"].strip(), complaint_id=complaint_id,
                           packaging_intact=data["packaging_intact"], storage_assured=data["storage_assured"],
                           received_at=data["received_at"], recorded_by=p.user_id)
        if kind == "recalls":
            batches = _batches(data["batches"])
            if not batches:
                raise Invalid("Name the batches to recall.", code="bad_batch", details={"fields": {"batches": "Required."}})
            return db.must("create_recall", number=self._number(db, kind), product=data["product"].strip(),
                           batches=_pg_array(batches), reason=data["reason"].strip(), recall_class=data["recall_class"],
                           recall_level=data["recall_level"], is_mock=bool(data.get("is_mock")),
                           complaint_id=data.get("complaint_id"), deviation_id=data.get("deviation_id"),
                           proposed_by=p.user_id)
        if kind == "suppliers":
            return db.must("create_supplier", number=self._number(db, kind), name=data["name"].strip(),
                           kind=data["kind"], address=(data.get("address") or "").strip(),
                           materials=data["materials"].strip(), risk=data["risk"], proposed_by=p.user_id)
        if kind == "audits":
            if data["kind"] == "internal":
                self._person(db, data.get("lead_auditor_id"), "lead auditor")
            if data["kind"] == "supplier" and not data.get("supplier_id"):
                raise Invalid("Choose the supplier to audit.", code="bad_audit", details={"fields": {"supplier_id": "Required."}})
            return db.must("create_audit", number=self._number(db, kind, data.get("department_id")), kind=data["kind"], title=data["title"].strip(),
                           scope=data["scope"].strip(), department_id=data.get("department_id"),
                           supplier_id=data.get("supplier_id") if data["kind"] == "supplier" else None,
                           auditor=data["auditor"].strip(), lead_auditor_id=data.get("lead_auditor_id"),
                           planned_on=data["planned_on"], created_by=p.user_id)
        # reviews
        if data["period_to"] < data["period_from"]:
            raise Invalid("The period ends after it starts.", code="bad_date")
        inputs = db.scalar("review_inputs", period_from=data["period_from"], period_to=data["period_to"])
        return db.must("create_review", number=self._number(db, kind), period_from=data["period_from"],
                       period_to=data["period_to"], inputs=json.dumps(inputs), prepared_by=p.user_id)

    def act(self, db: Db, state: AuthState, kind: str, record_id: uuid.UUID, action: str, data: dict,
            pending: Pending) -> dict | None:
        require_module(db, MODULE)
        handler = self._actions.get((kind, action))
        if handler is None:
            raise NotFound("There is no such step for this record.")
        return handler(db, state, self._record(db, kind, record_id), data, pending)

    # ---- change control -------------------------------------------------------------------------------
    def _change_assess(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "change.assess")
        if rec["proposed_by"] == p.user_id:
            raise SegregationOfDuties("The proposer does not assess their own change.")
        if data.get("risk") not in ("low", "medium", "high"):
            raise Invalid("Choose the risk.", code="bad_record", details={"fields": {"risk": "Required."}})
        flags = {k: data.get(k) for k in ("regulatory_impact", "validation_needed", "training_needed")}
        if any(v is None for v in flags.values()):
            raise Invalid("Answer the regulatory, validation and training questions.", code="bad_record",
                          details={"fields": {k: "Required." for k, v in flags.items() if v is None}})
        return self._step(db, "assess_change", f"Impact assessed: risk {data['risk']}", record_id=rec["id"],
                          row_version=self._version(rec, data), risk=data["risk"],
                          impact_assessment=self._text(data, "impact_assessment", "The impact assessment", 10),
                          documents_affected=(data.get("documents_affected") or "").strip() or None, user_id=p.user_id,
                          **flags)

    def _change_return(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "change.approve")
        if rec["assessed_by"] == p.user_id:
            raise SegregationOfDuties("The assessor does not return their own assessment.")
        reason = need_reason(data.get("reason"))
        return self._step(db, "return_change", f"Returned: {reason}", record_id=rec["id"],
                          row_version=self._version(rec, data), reason=reason)

    def _change_decide(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "change.approve")
        if p.user_id in (rec["proposed_by"], rec["assessed_by"]):
            raise SegregationOfDuties("A change is approved by someone who neither proposed nor assessed it.")
        approve = bool(data.get("approve"))
        reason = None if approve else need_reason(data.get("reason"))
        actions = db.all("change_actions", record_id=rec["id"])
        if approve and not [a for a in actions if a["status"] != "cancelled"]:
            raise Invalid("Plan at least one implementation action before approving.", code="actions_needed")
        self._version(rec, data)
        sig = self._sign(db, state, "changes", rec, "approved" if approve else "rejected",
                         {"title": rec["title"], "risk": rec["risk"], "assessment": rec["impact_assessment"],
                          "actions": [a["description"] for a in actions], "decision": "approved" if approve else reason},
                         reason, data, pending)
        if sig is None:
            return None
        return self._step(db, "decide_change", "Change approved" if approve else f"Change rejected: {reason}",
                          record_id=rec["id"], row_version=rec["row_version"], user_id=p.user_id,
                          status="implementation" if approve else "rejected", signature_id=sig["id"],
                          rejected_reason=reason)

    def _change_add_action(self, db, state, rec, data, pending):
        p = state.principal
        if not (can(p, "change.assess") or can(p, "change.approve")):
            require(p, "change.assess")
        if rec["status"] not in ("proposed", "approval", "implementation"):
            raise Conflict("Actions are planned before the change is finished.", code="record_locked")
        self._person(db, data.get("owner_id"), "action owner")
        if not data.get("due_date") or data["due_date"] < dt.date.today():
            raise Invalid("Choose a due date from today on.", code="bad_date", details={"fields": {"due_date": "Required."}})
        db.set_reason("Implementation action planned")
        out = db.must("add_change_action", record_id=rec["id"], owner_id=data["owner_id"], due_date=data["due_date"],
                      description=self._text(data, "description", "The action", 5))
        db.set_reason(None)
        return out

    def _change_child(self, db, rec, data) -> dict:
        a = db.one("get_change_action", record_id=rec["id"], child_id=data.get("child_id"))
        if a is None:
            raise NotFound("The action was not found.")
        return a

    def _change_action_done(self, db, state, rec, data, pending):
        a = self._change_child(db, rec, data)
        if a["owner_id"] != state.principal.user_id:
            raise Forbidden("Only the owner records the action as done.", code="not_owner")
        if rec["status"] != "implementation":
            raise Conflict("Nothing is implemented before the change is approved.", code="not_approved")
        return self._step(db, "finish_change_action", f"Action {a['seq']} done", child_id=a["id"], status="done",
                          note=self._text(data, "note", "What was done", 5), row_version=data.get("row_version"))

    def _change_action_cancel(self, db, state, rec, data, pending):
        require(state.principal, "change.assess")
        a = self._change_child(db, rec, data)
        reason = need_reason(data.get("note"))
        return self._step(db, "finish_change_action", f"Action {a['seq']} cancelled: {reason}", child_id=a["id"],
                          status="cancelled", note=reason, row_version=data.get("row_version"))

    def _change_implemented(self, db, state, rec, data, pending):
        p = state.principal
        if p.user_id != rec["proposed_by"]:
            require(p, "change.assess")
        if [a for a in db.all("change_actions", record_id=rec["id"]) if a["status"] == "open"]:
            raise Conflict("Every action is done or cancelled first.", code="actions_open")
        return self._step(db, "change_implemented", "Change implemented; ready for review", record_id=rec["id"],
                          row_version=self._version(rec, data),
                          implemented_note=self._text(data, "implemented_note", "How the change was implemented", 10))

    def _change_close(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "change.approve")
        if p.user_id == rec["proposed_by"]:
            raise SegregationOfDuties("The proposer does not review their own change.")
        review = self._text(data, "review_text", "The review after the change", 10)
        self._version(rec, data)
        sig = self._sign(db, state, "changes", rec, "verified", {"implemented": rec["implemented_note"], "review": review},
                         None, data, pending)
        if sig is None:
            return None
        return self._step(db, "close_change", "Change reviewed and closed", record_id=rec["id"],
                          row_version=rec["row_version"], user_id=p.user_id, review_text=review, signature_id=sig["id"])

    # ---- complaints ------------------------------------------------------------------------------------
    def _complaint_triage(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "complaint.investigate")
        cls = data.get("classification")
        if cls not in COMPLAINT_DAYS:
            raise Invalid("Classify the complaint.", code="bad_record", details={"fields": {"classification": "Required."}})
        self._person(db, data.get("investigator_id"), "investigator")
        due = data.get("due_date") or dt.date.today() + dt.timedelta(days=COMPLAINT_DAYS[cls])
        return {**self._step(db, "triage_complaint", f"Complaint classified {cls}", record_id=rec["id"],
                             row_version=self._version(rec, data), classification=cls,
                             investigator_id=data["investigator_id"], due_date=due, user_id=p.user_id), "due_date": due}

    def _complaint_save(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "complaint.investigate")
        if rec["investigator_id"] != p.user_id:
            raise Forbidden("Only the assigned investigator writes the investigation.", code="not_investigator")
        if data.get("finding") not in (None, "confirmed", "not_confirmed", "inconclusive"):
            raise Invalid("Choose the finding.", code="bad_record")
        deviation_id = rec["deviation_id"]
        if data.get("deviation_number"):
            deviation_id = db.scalar("deviation_by_number", number=data["deviation_number"].strip().upper())
            if deviation_id is None:
                raise Invalid("No deviation has that number.", code="bad_link",
                              details={"fields": {"deviation_number": "Not found."}})
        return self._step(db, "save_complaint_investigation", "Complaint investigation updated", record_id=rec["id"],
                          row_version=self._version(rec, data), batch_record_reviewed=data.get("batch_record_reviewed"),
                          retained_sample_tested=data.get("retained_sample_tested"), finding=data.get("finding"),
                          root_cause=(data.get("root_cause") or "").strip() or None,
                          conclusion=(data.get("conclusion") or "").strip() or None,
                          pv_reference=(data.get("pv_reference") or "").strip() or None, deviation_id=deviation_id)

    def _complaint_submit(self, db, state, rec, data, pending):
        p = state.principal
        if rec["investigator_id"] != p.user_id:
            raise Forbidden("Only the assigned investigator submits the investigation.", code="not_investigator")
        missing = [k for k in ("batch_record_reviewed", "retained_sample_tested", "finding") if rec[k] is None]
        missing += [k for k, n in (("root_cause", 5), ("conclusion", 3)) if len((rec[k] or "").strip()) < n]
        if missing:
            raise Invalid("Complete the investigation before submitting it.", code="investigation_incomplete",
                          details={"fields": {k: "Required." for k in missing}})
        if rec["adverse_event"] and not (rec["pv_reference"] or "").strip():
            raise Invalid("Pass the adverse event to pharmacovigilance and record its reference first.", code="pv_needed",
                          details={"fields": {"pv_reference": "Required for an adverse event."}})
        return self._step(db, "submit_complaint", "Complaint investigation submitted", record_id=rec["id"],
                          row_version=self._version(rec, data))

    def _complaint_return(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "complaint.approve")
        if rec["investigator_id"] == p.user_id:
            raise SegregationOfDuties("An investigator does not return their own investigation.")
        reason = need_reason(data.get("reason"))
        return self._step(db, "return_complaint", f"Returned: {reason}", record_id=rec["id"],
                          row_version=self._version(rec, data), reason=reason)

    def _complaint_close(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "complaint.approve")
        if rec["investigator_id"] == p.user_id:
            raise SegregationOfDuties("A complaint is closed by someone other than its investigator.")
        response = self._text(data, "response", "The reply to the complainant", 10)
        if not data.get("responded_on"):
            raise Invalid("Record when the reply was sent.", code="bad_record", details={"fields": {"responded_on": "Required."}})
        self._version(rec, data)
        sig = self._sign(db, state, "complaints", rec, "approved",
                         {"product": rec["product"], "batch": rec["batch"], "finding": rec["finding"],
                          "root_cause": rec["root_cause"], "conclusion": rec["conclusion"], "response": response},
                         None, data, pending)
        if sig is None:
            return None
        return self._step(db, "close_complaint", "Complaint closed", record_id=rec["id"], row_version=rec["row_version"],
                          user_id=p.user_id, response=response, responded_on=data["responded_on"], signature_id=sig["id"])

    # ---- returns ----------------------------------------------------------------------------------------
    def _return_decide(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "return.decide")
        disposition = data.get("disposition")
        if disposition not in ("return_to_stock", "destroy", "retain_for_investigation"):
            raise Invalid("Choose what happens to the product.", code="bad_record", details={"fields": {"disposition": "Required."}})
        if disposition == "return_to_stock" and not (rec["packaging_intact"] and rec["storage_assured"]):
            raise Invalid("Returned product goes back to stock only in intact packaging, with its storage conditions assured.",
                          code="not_resaleable")
        justification = self._text(data, "justification", "The justification", 10)
        self._version(rec, data)
        sig = self._sign(db, state, "returns", rec, "approved", {"batch": rec["batch"], "quantity": str(rec["quantity"]),
                         "disposition": disposition, "justification": justification}, None, data, pending)
        if sig is None:
            return None
        return self._step(db, "decide_return", f"Returned product: {disposition.replace('_', ' ')}", record_id=rec["id"],
                          row_version=rec["row_version"], disposition=disposition, justification=justification,
                          user_id=p.user_id, signature_id=sig["id"])

    def _return_complete(self, db, state, rec, data, pending):
        p = state.principal
        if not (can(p, "complaint.record") or can(p, "return.decide")):
            require(p, "return.decide")
        return self._step(db, "complete_return", "Returned product handled", record_id=rec["id"],
                          row_version=self._version(rec, data), user_id=p.user_id,
                          completed_note=self._text(data, "completed_note", "What was done with the product", 5))

    # ---- recalls ----------------------------------------------------------------------------------------
    def _recall_decide(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "recall.approve")
        if rec["proposed_by"] == p.user_id:
            raise SegregationOfDuties("A recall is decided by someone other than its proposer.")
        go = bool(data.get("recall"))
        note = self._text(data, "decision_note", "The reason for the decision", 5)
        notified = data.get("authority_notified_at")
        if go and not rec["is_mock"] and not notified:
            raise Invalid("Record when the competent authority was told.", code="authority_needed",
                          details={"fields": {"authority_notified_at": "Required for a real recall."}})
        self._version(rec, data)
        sig = self._sign(db, state, "recalls", rec, "approved" if go else "rejected",
                         {"product": rec["product"], "batches": rec["batches"], "class": rec["recall_class"],
                          "level": rec["recall_level"], "mock": rec["is_mock"], "recall": go, "note": note}, note, data, pending)
        if sig is None:
            return None
        return self._step(db, "decide_recall", "Recall started" if go else f"No recall: {note}", record_id=rec["id"],
                          row_version=rec["row_version"], status="in_progress" if go else "not_recalled", user_id=p.user_id,
                          signature_id=sig["id"], decision_note=note, authority_notified_at=notified if go else None,
                          authority_reference=(data.get("authority_reference") or "").strip() or None)

    def _recall_add_contact(self, db, state, rec, data, pending):
        require(state.principal, "recall.manage")
        if rec["status"] not in ("proposed", "in_progress"):
            raise Conflict("The contact list is kept while the recall is open.", code="record_locked")
        batch = _batches([data.get("batch") or ""])
        if not batch or batch[0] not in rec["batches"]:
            raise Invalid("Choose one of the recalled batches.", code="bad_batch", details={"fields": {"batch": "Not recalled."}})
        if not data.get("quantity_supplied") or data["quantity_supplied"] <= 0:
            raise Invalid("Enter the quantity supplied.", code="bad_record", details={"fields": {"quantity_supplied": "Required."}})
        db.set_reason("Customer added to the recall")
        out = db.must("add_recall_contact", record_id=rec["id"], customer=self._text(data, "customer", "The customer", 2),
                      batch=batch[0], quantity_supplied=data["quantity_supplied"])
        db.set_reason(None)
        return out

    def _recall_fill_from_shipments(self, db, state, rec, data, pending):
        """Adds every customer who received a recalled batch, from the warehouse's shipments."""
        require(state.principal, "recall.manage")
        if rec["status"] not in ("proposed", "in_progress"):
            raise Conflict("The contact list is kept while the recall is open.", code="record_locked")
        if not db.scalar("module_enabled", code="warehouse"):
            raise Conflict("Shipments come from the Warehouse module, which is off. Add the customers by hand.", code="module_off")
        have = {(c["customer"], c["batch"]) for c in db.all("recall_contacts", record_id=rec["id"])}
        found = db.all("shipments_of_batches", batches="{" + ",".join(rec["batches"]) + "}")
        added = 0
        db.set_reason("Customers added to the recall from the shipments")
        for x in found:
            if (x["customer"], x["batch"]) in have:
                continue
            db.must("add_recall_contact", record_id=rec["id"], customer=x["customer"], batch=x["batch"], quantity_supplied=x["quantity"])
            added += 1
        db.set_reason(None)
        return {"added": added, "shipments": len(found)}

    def _recall_update_contact(self, db, state, rec, data, pending):
        require(state.principal, "recall.manage")
        contact = next((c for c in db.all("recall_contacts", record_id=rec["id"]) if str(c["id"]) == str(data.get("child_id"))), None)
        if contact is None:
            raise NotFound("The customer was not found on this recall.")
        returned = data.get("quantity_returned")
        if returned is not None and (returned < 0 or returned > contact["quantity_supplied"]):
            raise Invalid("The returned quantity is between 0 and what was supplied.", code="bad_record",
                          details={"fields": {"quantity_returned": "Out of range."}})
        return self._step(db, "update_recall_contact", "Recall contact updated", record_id=rec["id"], child_id=contact["id"],
                          notified=bool(data.get("notified")), quantity_returned=returned,
                          note=(data.get("note") or "").strip() or None, row_version=data.get("row_version"))

    def _recall_close(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "recall.approve")
        if rec["proposed_by"] == p.user_id:
            raise SegregationOfDuties("A recall is closed by someone other than its proposer.")
        contacts = db.all("recall_contacts", record_id=rec["id"])
        if not contacts or any(c["notified_at"] is None or c["quantity_returned"] is None for c in contacts):
            raise Conflict("Every customer is told and their returned quantity recorded first.", code="contacts_open")
        effectiveness = self._text(data, "effectiveness", "The judgement of the recall's effectiveness", 10)
        for k in ("quantity_distributed", "quantity_recovered"):
            if data.get(k) is None:
                raise Invalid("Reconcile the quantities.", code="bad_record", details={"fields": {k: "Required."}})
        self._version(rec, data)
        sig = self._sign(db, state, "recalls", rec, "verified",
                         {"distributed": str(data["quantity_distributed"]), "recovered": str(data["quantity_recovered"]),
                          "effectiveness": effectiveness, "customers": len(contacts)}, None, data, pending)
        if sig is None:
            return None
        return self._step(db, "close_recall", "Recall reconciled and closed", record_id=rec["id"], row_version=rec["row_version"],
                          user_id=p.user_id, quantity_distributed=data["quantity_distributed"],
                          quantity_recovered=data["quantity_recovered"], effectiveness=effectiveness, signature_id=sig["id"])

    # ---- suppliers ---------------------------------------------------------------------------------------
    def _supplier_approve(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "supplier.approve")
        if rec["proposed_by"] == p.user_id:
            raise SegregationOfDuties("A supplier is approved by someone other than its proposer.")
        conditional = bool(data.get("conditional"))
        basis = self._text(data, "qualification_basis", "The basis of the approval", 10)
        conditions = self._text(data, "conditions", "The conditions", 3) if conditional else None
        if not data.get("next_review") or data["next_review"] <= dt.date.today():
            raise Invalid("Set the next review date.", code="bad_date", details={"fields": {"next_review": "After today."}})
        gmp = rec["kind"] in ("active_substance", "excipient", "packaging", "laboratory")
        if gmp and not data.get("quality_agreement_on"):
            raise Invalid("A GMP supplier has a quality agreement: record its date.", code="agreement_needed",
                          details={"fields": {"quality_agreement_on": "Required."}})
        if rec["risk"] == "high" and (rec["last_audit"] is None or rec["last_audit"] < dt.date.today() - dt.timedelta(days=1095)):
            raise Conflict("A high-risk supplier is audited (and the audit closed) within the last three years first.",
                           code="audit_needed")
        self._version(rec, data)
        status = "conditional" if conditional else "approved"
        sig = self._sign(db, state, "suppliers", rec, "approved",
                         {"name": rec["name"], "materials": rec["materials"], "risk": rec["risk"], "status": status,
                          "basis": basis, "conditions": conditions, "next_review": data["next_review"]},
                         None, data, pending)
        if sig is None:
            return None
        return self._step(db, "approve_supplier", f"Supplier {status}" if rec["status"] == "proposed" else "Supplier reviewed",
                          record_id=rec["id"], row_version=rec["row_version"], status=status, user_id=p.user_id,
                          qualification_basis=basis, quality_agreement_on=data.get("quality_agreement_on"),
                          conditions=conditions, next_review=data["next_review"], signature_id=sig["id"])

    def _supplier_disqualify(self, db, state, rec, data, pending):
        require(state.principal, "supplier.approve")
        reason = need_reason(data.get("reason"))
        self._version(rec, data)
        sig = self._sign(db, state, "suppliers", rec, "rejected", {"name": rec["name"], "disqualified": reason}, reason,
                         data, pending)
        if sig is None:
            return None
        return self._step(db, "disqualify_supplier", f"Supplier disqualified: {reason}", record_id=rec["id"],
                          row_version=rec["row_version"], reason=reason, signature_id=sig["id"])

    # ---- audits ------------------------------------------------------------------------------------------
    def _audit_report(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "audit.manage")
        if not data.get("conducted_from") or not data.get("conducted_to") or data["conducted_to"] < data["conducted_from"] \
                or data["conducted_from"] > dt.date.today():
            raise Invalid("Enter when the audit took place (not in the future).", code="bad_date",
                          details={"fields": {"conducted_from": "Check the dates."}})
        return self._step(db, "report_audit", "Audit reported", record_id=rec["id"], row_version=self._version(rec, data),
                          user_id=p.user_id, conducted_from=data["conducted_from"], conducted_to=data["conducted_to"],
                          summary=self._text(data, "summary", "The summary", 10))

    def _audit_cancel(self, db, state, rec, data, pending):
        require(state.principal, "audit.manage")
        reason = need_reason(data.get("reason"))
        return self._step(db, "cancel_audit", f"Audit cancelled: {reason}", record_id=rec["id"],
                          row_version=self._version(rec, data), reason=reason)

    def _audit_add_finding(self, db, state, rec, data, pending):
        require(state.principal, "audit.manage")
        if rec["status"] != "reported":
            raise Conflict("Findings are recorded with the audit report.", code="record_locked")
        if data.get("classification") not in ("critical", "major", "minor", "observation"):
            raise Invalid("Classify the finding.", code="bad_record", details={"fields": {"classification": "Required."}})
        self._person(db, data.get("owner_id"), "finding owner")
        if not data.get("due_date"):
            raise Invalid("Set when the response is due.", code="bad_date", details={"fields": {"due_date": "Required."}})
        db.set_reason("Audit finding recorded")
        out = db.must("add_finding", record_id=rec["id"], classification=data["classification"],
                      requirement=self._text(data, "requirement", "The requirement"),
                      description=self._text(data, "description", "The finding", 10), owner_id=data["owner_id"],
                      due_date=data["due_date"])
        db.set_reason(None)
        return out

    def _finding(self, db, rec, data) -> dict:
        f = db.one("get_finding", record_id=rec["id"], child_id=data.get("child_id"))
        if f is None:
            raise NotFound("The finding was not found.")
        return f

    def _audit_respond(self, db, state, rec, data, pending):
        f = self._finding(db, rec, data)
        if f["owner_id"] != state.principal.user_id:
            raise Forbidden("Only the finding's owner responds to it.", code="not_owner")
        return self._step(db, "respond_finding", f"Finding {f['seq']} answered", child_id=f["id"],
                          row_version=data.get("row_version"),
                          response=self._text(data, "response", "The cause and what will be done", 10))

    def _audit_judge(self, db, state, rec, data, pending):
        p = state.principal
        if not (can(p, "audit.manage") or can(p, "audit.close")):
            require(p, "audit.manage")
        f = self._finding(db, rec, data)
        if f["owner_id"] == p.user_id:
            raise SegregationOfDuties("A response is accepted by someone other than its owner.")
        accept = bool(data.get("accept"))
        if accept and f["classification"] in ("critical", "major") and not [
                c for c in db.all("capas_from_source", record_id=f["id"]) if c["status"] != "cancelled"]:
            raise Conflict("A critical or major finding is closed with a CAPA: plan one first.", code="capa_needed")
        return self._step(db, "judge_finding", f"Finding {f['seq']} " + ("closed" if accept else "returned to its owner"),
                          child_id=f["id"], row_version=data.get("row_version"), status="closed" if accept else "open",
                          close_note=self._text(data, "close_note", "Why the response is accepted or not"))

    def _audit_close(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "audit.close")
        findings = db.all("audit_findings", record_id=rec["id"])
        if [f for f in findings if f["status"] != "closed"]:
            raise Conflict("Every finding is closed first.", code="findings_open")
        self._version(rec, data)
        sig = self._sign(db, state, "audits", rec, "approved",
                         {"title": rec["title"], "summary": rec["summary"],
                          "findings": [f"{f['seq']} {f['classification']}: {f['description']}" for f in findings]},
                         None, data, pending)
        if sig is None:
            return None
        return self._step(db, "close_audit", "Audit closed", record_id=rec["id"], row_version=rec["row_version"],
                          user_id=p.user_id, signature_id=sig["id"])

    # ---- management review ------------------------------------------------------------------------------
    def _review_refresh(self, db, state, rec, data, pending):
        require(state.principal, "review.manage")
        inputs = db.scalar("review_inputs", period_from=rec["period_from"], period_to=rec["period_to"])
        return self._step(db, "refresh_review", "Review inputs recalculated", record_id=rec["id"],
                          row_version=self._version(rec, data), inputs=json.dumps(inputs))

    def _review_hold(self, db, state, rec, data, pending):
        require(state.principal, "review.manage")
        if not data.get("held_on") or data["held_on"] > dt.date.today():
            raise Invalid("Enter when the review was held.", code="bad_date", details={"fields": {"held_on": "Not in the future."}})
        return self._step(db, "hold_review", "Management review held", record_id=rec["id"], row_version=self._version(rec, data),
                          held_on=data["held_on"], attendees=self._text(data, "attendees", "Who attended"),
                          conclusions=self._text(data, "conclusions", "The conclusions", 10),
                          decisions=self._text(data, "decisions", "The decisions", 5))

    def _review_approve(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "review.approve")
        if rec["prepared_by"] == p.user_id:
            raise SegregationOfDuties("The review is approved by senior management, not its preparer.")
        self._version(rec, data)
        sig = self._sign(db, state, "reviews", rec, "approved",
                         {"period": f"{rec['period_from']} to {rec['period_to']}", "inputs": rec["inputs"],
                          "conclusions": rec["conclusions"], "decisions": rec["decisions"]}, None, data, pending)
        if sig is None:
            return None
        return self._step(db, "approve_review", "Management review approved", record_id=rec["id"],
                          row_version=rec["row_version"], user_id=p.user_id, signature_id=sig["id"])

    # ---- for "Waiting for you" ----------------------------------------------------------------------------
    def tasks(self, db: Db, p: Principal) -> dict[str, list[dict]]:
        out: dict[str, list[dict]] = {}

        def rows(kind: str) -> list[dict]:
            return db.all(KINDS[kind][2], open_only=True, search=None)

        if can(p, "change.assess"):
            out["changes_to_assess"] = [r for r in rows("changes") if r["status"] == "proposed" and r["proposed_by"] != p.user_id]
        if can(p, "change.approve"):
            out["changes_to_decide"] = [r for r in rows("changes") if r["status"] in ("approval", "review")
                                        and p.user_id not in (r["proposed_by"], r["assessed_by"])]
        if can(p, "complaint.investigate"):
            cs = rows("complaints")
            out["complaints_to_handle"] = [c for c in cs if c["status"] == "received"
                                           or (c["status"] == "investigation" and c["investigator_id"] == p.user_id)]
        if can(p, "complaint.approve"):
            out["complaints_to_approve"] = [c for c in rows("complaints") if c["status"] == "approval"
                                            and c["investigator_id"] != p.user_id]
        if can(p, "return.decide"):
            out["returns_to_decide"] = [r for r in rows("returns") if r["status"] == "quarantine"]
        if can(p, "recall.approve"):
            out["recalls_to_decide"] = [r for r in rows("recalls") if r["status"] == "proposed" and r["proposed_by"] != p.user_id]
        out["findings_to_answer"] = db.all("findings_of_owner", user_id=p.user_id) if can(p, "audit.respond") else []
        if can(p, "supplier.approve"):
            out["suppliers_to_review"] = [s for s in rows("suppliers") if s["status"] == "proposed" or s["review_due"]]
        if can(p, "review.approve"):
            out["reviews_to_approve"] = [r for r in rows("reviews") if r["status"] == "held" and r["prepared_by"] != p.user_id]
        return out
