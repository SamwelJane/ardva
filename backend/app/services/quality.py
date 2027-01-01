"""Quality management, first part: deviations and CAPA.

Deviation: reported by whoever sees it -> classified by QA, with an
investigator and a due date -> investigated (root cause, impact on the product
and on other batches, conclusion, CAPAs) -> approved and closed by QA with a
signature, by someone who neither reported nor investigated it.

CAPA: planned by QA during the investigation, with how its effect will be
judged -> done by its owner -> verified effective (or not) by someone else, with
a signature. CAPAs carry on after their deviation is closed.
"""

from __future__ import annotations

import datetime as dt
import re
import uuid
from typing import Any

from app.db.base import Db
from app.domain.errors import Conflict, Forbidden, Invalid, NotFound, SegregationOfDuties, StaleVersion
from app.domain.policy import Principal, can, require

from .admin import SignatureService
from .auth import AuthService
from .common import AuthState, Pending, need_reason, require_module

MODULE = "quality"
CATEGORIES = ("equipment", "process", "material", "documentation", "environment", "personnel", "laboratory",
              "utilities", "other")
CLASSES = ("minor", "major", "critical")
# Days allowed for the investigation by classification (a company procedure may set others).
INVESTIGATION_DAYS = {"minor": 30, "major": 30, "critical": 15}
RC_METHODS = ("five_whys", "fishbone", "fault_tree", "other")
RC_CATEGORIES = ("human_error", "equipment", "method", "material", "environment", "measurement", "management", "unknown")


def _changed(out: Any, what: str = "deviation") -> None:
    if out is None:
        raise StaleVersion(f"The {what} was changed by someone else, or is not at this step. Reload it.")


class QualityService:
    def __init__(self, auth: AuthService, signatures: SignatureService) -> None:
        self.auth = auth
        self.signatures = signatures

    def _deviation(self, db: Db, deviation_id: uuid.UUID) -> dict:
        d = db.one("get_deviation", deviation_id=deviation_id)
        if d is None:
            raise NotFound("The deviation was not found.")
        return d

    def _person(self, db: Db, user_id: uuid.UUID, role: str) -> dict:
        u = db.one("active_user", user_id=user_id)
        if u is None:
            raise Invalid(f"Choose an active person as the {role}.", code="bad_person")
        return u

    def _number(self, db: Db, key: str, prefix: str, department_id: uuid.UUID | None = None) -> str:
        db.run("ensure_numbering", key=key, pattern=f"{prefix}-{{YYYY}}-{{SEQ:4}}")
        return str(db.scalar("issue_number", key=key, department_id=department_id, site_id=None))

    # ---- deviations: report and read ---------------------------------------------------------
    def report(self, db: Db, p: Principal, *, title: str, description: str, category: str,
               department_id: uuid.UUID | None, location: str | None, batches: list[str], occurred_at: dt.datetime,
               discovered_at: dt.datetime, immediate_action: str) -> dict:
        require_module(db, MODULE)
        require(p, "deviation.report")
        if category not in CATEGORIES:
            raise Invalid("Choose the kind of deviation.", code="bad_category")
        if discovered_at < occurred_at:
            raise Invalid("It was discovered after it happened: check the two times.", code="bad_times",
                          details={"fields": {"discovered_at": "Not before the time it happened."}})
        clean_batches = sorted({b.strip().upper() for b in batches if b.strip()})
        bad = [b for b in clean_batches if not re.fullmatch(r"[A-Z0-9][A-Z0-9/._-]{0,39}", b)]
        if bad:
            raise Invalid("Batch numbers are letters, digits and - / . _ only.", code="bad_batch",
                          details={"fields": {"batches": ", ".join(bad)}})
        number = self._number(db, "quality.deviation", "DEV", department_id)
        row = db.must("create_deviation", number=number, title=title.strip(), description=description.strip(),
                      category=category, department_id=department_id, location=(location or "").strip() or None,
                      batches="{" + ",".join(f'"{b}"' for b in clean_batches) + "}", occurred_at=occurred_at,
                      discovered_at=discovered_at, immediate_action=immediate_action.strip(), reported_by=p.user_id)
        return row

    def deviations(self, db: Db, p: Principal, *, status: str | None = None, open_only: bool = False,
                   search: str | None = None) -> list[dict]:
        require_module(db, MODULE)
        rows = db.all("list_deviations", status=status, open_only=open_only, search=(search or "").strip() or None)
        if can(p, "quality.read"):
            return rows
        require(p, "deviation.report")
        return [d for d in rows if d["reported_by"] == p.user_id]

    def get(self, db: Db, p: Principal, deviation_id: uuid.UUID) -> dict:
        require_module(db, MODULE)
        d = self._deviation(db, deviation_id)
        if not can(p, "quality.read") and d["reported_by"] != p.user_id:
            require(p, "quality.read")
        return {"deviation": d, "capas": db.all("list_capas", deviation_id=deviation_id, owner_id=None, open_only=False),
                "signatures": db.all("signatures_for_record", record_table="quality.deviation", record_id=str(deviation_id))}

    # ---- triage -------------------------------------------------------------------------------
    def triage(self, db: Db, p: Principal, deviation_id: uuid.UUID, *, row_version: int, classification: str,
               reason: str, investigator_id: uuid.UUID, due_date: dt.date | None = None) -> dict:
        require_module(db, MODULE)
        require(p, "deviation.triage")
        if classification not in CLASSES:
            raise Invalid("Classify the deviation as minor, major or critical.", code="bad_class")
        self._person(db, investigator_id, "investigator")
        due = due_date or dt.date.today() + dt.timedelta(days=INVESTIGATION_DAYS[classification])
        if due < dt.date.today():
            raise Invalid("The due date is in the past.", code="bad_date")
        reason = need_reason(reason)
        db.set_reason(f"Classified {classification}: {reason}")
        out = db.scalar("triage_deviation", deviation_id=deviation_id, classification=classification,
                        classification_reason=reason, investigator_id=investigator_id, due_date=due,
                        triaged_by=p.user_id, row_version=row_version)
        db.set_reason(None)
        _changed(out)
        return {"row_version": out, "due_date": due}

    def reassign(self, db: Db, p: Principal, deviation_id: uuid.UUID, *, row_version: int, classification: str,
                 investigator_id: uuid.UUID, due_date: dt.date, reason: str) -> None:
        require_module(db, MODULE)
        require(p, "deviation.triage")
        if classification not in CLASSES:
            raise Invalid("Classify the deviation as minor, major or critical.", code="bad_class")
        self._person(db, investigator_id, "investigator")
        db.set_reason(need_reason(reason))
        out = db.scalar("reassign_deviation", deviation_id=deviation_id, classification=classification,
                        investigator_id=investigator_id, due_date=due_date, row_version=row_version)
        db.set_reason(None)
        _changed(out)

    def cancel(self, db: Db, state: AuthState, deviation_id: uuid.UUID, *, row_version: int, reason: str,
               password: str, code: str | None, pending: Pending) -> dict | None:
        """Not a deviation after all (for example a planned event under change control). Signed."""
        require_module(db, MODULE)
        require(state.principal, "deviation.triage")
        d = self._deviation(db, deviation_id)
        reason = need_reason(reason)
        method = self.auth.check_signature(db, state, password, code, pending)
        if method is None:
            return None
        signature = self.signatures.sign(db, state, record_table="quality.deviation", record_id=str(deviation_id),
                                         record_version=row_version, meaning="rejected",
                                         content={"record": "quality.deviation", "number": d["number"],
                                                  "title": d["title"], "cancelled": reason},
                                         reason=reason, auth_method=method)
        db.set_reason(f"Cancelled: {reason}")
        out = db.scalar("cancel_deviation", deviation_id=deviation_id, reason=reason, signature_id=signature["id"],
                        row_version=row_version)
        db.set_reason(None)
        _changed(out)
        return {"row_version": out}

    # ---- investigation ---------------------------------------------------------------------------
    def save_investigation(self, db: Db, p: Principal, deviation_id: uuid.UUID, *, row_version: int,
                           root_cause_method: str | None, root_cause_category: str | None, root_cause: str,
                           product_impact: str, other_batches: str, conclusion: str,
                           no_capa_reason: str | None) -> dict:
        require_module(db, MODULE)
        require(p, "deviation.investigate")
        d = self._deviation(db, deviation_id)
        if d["investigator_id"] != p.user_id:
            raise Forbidden("Only the assigned investigator writes the investigation.", code="not_investigator")
        if root_cause_method is not None and root_cause_method not in RC_METHODS:
            raise Invalid("Choose how the root cause was found.", code="bad_method")
        if root_cause_category is not None and root_cause_category not in RC_CATEGORIES:
            raise Invalid("Choose the kind of root cause.", code="bad_root_cause")
        db.set_reason("Investigation updated")
        out = db.scalar("save_investigation", deviation_id=deviation_id, row_version=row_version,
                        root_cause_method=root_cause_method, root_cause_category=root_cause_category,
                        root_cause=root_cause.strip() or None, product_impact=product_impact.strip() or None,
                        other_batches=other_batches.strip() or None, conclusion=conclusion.strip() or None,
                        no_capa_reason=(no_capa_reason or "").strip() or None)
        db.set_reason(None)
        _changed(out)
        return {"row_version": out}

    def submit(self, db: Db, p: Principal, deviation_id: uuid.UUID, *, row_version: int) -> dict:
        require_module(db, MODULE)
        require(p, "deviation.investigate")
        d = self._deviation(db, deviation_id)
        if d["investigator_id"] != p.user_id:
            raise Forbidden("Only the assigned investigator submits the investigation.", code="not_investigator")
        missing = [k for k, n in (("root_cause_method", 1), ("root_cause_category", 1), ("root_cause", 10),
                                  ("product_impact", 3), ("other_batches", 3), ("conclusion", 3))
                   if len((d[k] or "").strip()) < n]
        if missing:
            raise Invalid("Complete the investigation before submitting it.", code="investigation_incomplete",
                          details={"fields": {k: "Required." for k in missing}})
        capas = [c for c in db.all("list_capas", deviation_id=deviation_id, owner_id=None, open_only=False)
                 if c["status"] != "cancelled"]
        if d["classification"] in ("major", "critical") and not capas and not (d["no_capa_reason"] or "").strip():
            raise Invalid("A major or critical deviation needs a CAPA, or the reason why none is needed.",
                          code="capa_needed", details={"fields": {"no_capa_reason": "Required without a CAPA."}})
        db.set_reason("Investigation submitted for approval")
        out = db.scalar("submit_investigation", deviation_id=deviation_id, row_version=row_version)
        db.set_reason(None)
        _changed(out)
        return {"row_version": out}

    def return_investigation(self, db: Db, p: Principal, deviation_id: uuid.UUID, *, row_version: int,
                             reason: str) -> None:
        require_module(db, MODULE)
        require(p, "deviation.approve")
        d = self._deviation(db, deviation_id)
        if d["investigator_id"] == p.user_id:
            raise SegregationOfDuties("An investigator does not approve or return their own investigation.")
        reason = need_reason(reason)
        db.set_reason(f"Returned to the investigator: {reason}")
        out = db.scalar("return_investigation", deviation_id=deviation_id, reason=reason, row_version=row_version)
        db.set_reason(None)
        _changed(out)

    def close(self, db: Db, state: AuthState, deviation_id: uuid.UUID, *, row_version: int, comment: str | None,
              password: str, code: str | None, pending: Pending) -> dict | None:
        require_module(db, MODULE)
        p = state.principal
        require(p, "deviation.approve")
        d = self._deviation(db, deviation_id)
        if p.user_id in (d["investigator_id"], d["reported_by"]):
            raise SegregationOfDuties("A deviation is closed by someone who neither reported nor investigated it.")
        if d["status"] != "approval" or d["row_version"] != row_version:
            raise StaleVersion("The deviation is not waiting for approval, or was changed. Reload it.")
        method = self.auth.check_signature(db, state, password, code, pending)
        if method is None:
            return None
        capas = db.all("list_capas", deviation_id=deviation_id, owner_id=None, open_only=False)
        content = {"record": "quality.deviation", "number": d["number"], "title": d["title"],
                   "classification": d["classification"], "batches": d["batches"], "root_cause": d["root_cause"],
                   "root_cause_category": d["root_cause_category"], "product_impact": d["product_impact"],
                   "other_batches": d["other_batches"], "conclusion": d["conclusion"],
                   "capas": [c["number"] for c in capas if c["status"] != "cancelled"],
                   "no_capa_reason": d["no_capa_reason"]}
        signature = self.signatures.sign(db, state, record_table="quality.deviation", record_id=str(deviation_id),
                                         record_version=row_version, meaning="approved", content=content,
                                         reason=(comment or "").strip() or None, auth_method=method)
        db.set_reason("Investigation approved; deviation closed")
        out = db.scalar("close_deviation", deviation_id=deviation_id, closed_by=p.user_id,
                        signature_id=signature["id"], row_version=row_version)
        db.set_reason(None)
        _changed(out)
        return {"row_version": out, "signature": signature}

    # ---- CAPA ----------------------------------------------------------------------------------
    def create_capa(self, db: Db, p: Principal, *, deviation_id: uuid.UUID | None, source: str, kind: str,
                    action: str, owner_id: uuid.UUID, due_date: dt.date, effectiveness_criteria: str,
                    effectiveness_due: dt.date, source_id: uuid.UUID | None = None,
                    source_ref: str | None = None) -> dict:
        require_module(db, MODULE)
        require(p, "capa.manage")
        if source not in ("deviation", "audit", "complaint", "management_review", "other"):
            raise Invalid("Choose where the CAPA comes from.", code="bad_source")
        if (source == "deviation") != (deviation_id is not None):
            raise Invalid("A CAPA from a deviation names the deviation.", code="bad_source")
        if deviation_id is not None and self._deviation(db, deviation_id)["status"] not in ("reported", "investigation"):
            raise Conflict("CAPAs are planned while the deviation is under investigation.", code="deviation_locked")
        if kind not in ("corrective", "preventive"):
            raise Invalid("Choose corrective or preventive.", code="bad_kind")
        if due_date < dt.date.today():
            raise Invalid("The due date is in the past.", code="bad_date")
        if effectiveness_due < due_date:
            raise Invalid("The effectiveness check comes after the CAPA is due.", code="bad_date",
                          details={"fields": {"effectiveness_due": "Not before the due date."}})
        self._person(db, owner_id, "CAPA owner")
        number = self._number(db, "quality.capa", "CAPA")
        return db.must("create_capa", number=number, source=source, deviation_id=deviation_id, source_id=source_id,
                       source_ref=(source_ref or "").strip()[:100] or None, kind=kind,
                       action=action.strip(), owner_id=owner_id, due_date=due_date,
                       effectiveness_criteria=effectiveness_criteria.strip(), effectiveness_due=effectiveness_due,
                       created_by=p.user_id)

    def capas(self, db: Db, p: Principal, *, mine: bool = False, open_only: bool = True) -> list[dict]:
        require_module(db, MODULE)
        if not mine:
            require(p, "quality.read")
        return db.all("list_capas", deviation_id=None, owner_id=p.user_id if mine else None, open_only=open_only)

    def _capa(self, db: Db, capa_id: uuid.UUID) -> dict:
        c = db.one("get_capa", capa_id=capa_id)
        if c is None:
            raise NotFound("The CAPA was not found.")
        return c

    def capa(self, db: Db, p: Principal, capa_id: uuid.UUID) -> dict:
        """One CAPA with its signatures, for those who read quality records and for its owner."""
        require_module(db, MODULE)
        c = db.one("capa_detail", capa_id=capa_id)
        if c is None:
            raise NotFound("The CAPA was not found.")
        if c["owner_id"] != p.user_id:
            require(p, "quality.read")
        return {"capa": c, "signatures": db.all("signatures_for_record", record_table="quality.capa", record_id=str(capa_id))}

    def implement(self, db: Db, p: Principal, capa_id: uuid.UUID, *, row_version: int, implementation: str,
                  evidence_file_id: uuid.UUID | None) -> dict:
        require_module(db, MODULE)
        c = self._capa(db, capa_id)
        if c["owner_id"] != p.user_id:
            raise Forbidden("Only the CAPA owner records it as done.", code="not_owner")
        if len(implementation.strip()) < 10:
            raise Invalid("Describe what was done.", code="bad_capa",
                          details={"fields": {"implementation": "Describe what was done (at least 10 characters)."}})
        db.set_reason("CAPA done")
        out = db.scalar("implement_capa", capa_id=capa_id, implementation=implementation.strip(),
                        evidence_file_id=evidence_file_id, row_version=row_version)
        db.set_reason(None)
        _changed(out, "CAPA")
        return {"row_version": out}

    def replan(self, db: Db, p: Principal, capa_id: uuid.UUID, *, row_version: int, owner_id: uuid.UUID,
               due_date: dt.date, effectiveness_due: dt.date, reason: str) -> None:
        require_module(db, MODULE)
        require(p, "capa.manage")
        self._person(db, owner_id, "CAPA owner")
        if effectiveness_due < due_date:
            raise Invalid("The effectiveness check comes after the CAPA is due.", code="bad_date")
        db.set_reason(need_reason(reason))
        out = db.scalar("replan_capa", capa_id=capa_id, owner_id=owner_id, due_date=due_date,
                        effectiveness_due=effectiveness_due, row_version=row_version)
        db.set_reason(None)
        _changed(out, "CAPA")

    def cancel_capa(self, db: Db, p: Principal, capa_id: uuid.UUID, *, row_version: int, reason: str) -> None:
        require_module(db, MODULE)
        require(p, "capa.manage")
        reason = need_reason(reason)
        db.set_reason(f"CAPA cancelled: {reason}")
        out = db.scalar("cancel_capa", capa_id=capa_id, reason=reason, row_version=row_version)
        db.set_reason(None)
        _changed(out, "CAPA")

    def verify(self, db: Db, state: AuthState, capa_id: uuid.UUID, *, row_version: int, effective: bool,
               result: str, password: str, code: str | None, pending: Pending) -> dict | None:
        require_module(db, MODULE)
        p = state.principal
        require(p, "capa.verify")
        c = self._capa(db, capa_id)
        if c["owner_id"] == p.user_id:
            raise SegregationOfDuties("The CAPA owner does not verify their own CAPA.")
        if c["status"] != "implemented" or c["row_version"] != row_version:
            raise StaleVersion("The CAPA is not waiting for its effectiveness check, or was changed. Reload it.")
        if len(result.strip()) < 10:
            raise Invalid("Record what showed the CAPA worked or did not.", code="bad_capa",
                          details={"fields": {"result": "At least 10 characters."}})
        method = self.auth.check_signature(db, state, password, code, pending)
        if method is None:
            return None
        content = {"record": "quality.capa", "number": c["number"], "action": c["action"],
                   "criteria": c["effectiveness_criteria"], "implementation": c["implementation"],
                   "effective": effective, "result": result.strip()}
        signature = self.signatures.sign(db, state, record_table="quality.capa", record_id=str(capa_id),
                                         record_version=row_version, meaning="verified", content=content,
                                         reason=None, auth_method=method)
        db.set_reason("CAPA effective" if effective else "CAPA not effective")
        out = db.scalar("verify_capa", capa_id=capa_id, status="effective" if effective else "not_effective",
                        verified_by=p.user_id, effectiveness_result=result.strip(), signature_id=signature["id"],
                        row_version=row_version)
        db.set_reason(None)
        _changed(out, "CAPA")
        return {"row_version": out, "status": "effective" if effective else "not_effective"}

    # ---- for "Waiting for you" -------------------------------------------------------------------
    def tasks(self, db: Db, p: Principal) -> dict[str, list[dict]]:
        out: dict[str, list[dict]] = {"deviations_to_triage": [], "investigations": [], "deviations_to_approve": [],
                                      "capas_to_do": [], "capas_to_verify": []}
        if can(p, "deviation.triage"):
            out["deviations_to_triage"] = db.all("list_deviations", status="reported", open_only=True, search=None)
        if can(p, "deviation.investigate"):
            out["investigations"] = [d for d in db.all("list_deviations", status="investigation", open_only=True,
                                                       search=None) if d["investigator_id"] == p.user_id]
        if can(p, "deviation.approve"):
            out["deviations_to_approve"] = [d for d in db.all("list_deviations", status="approval", open_only=True,
                                                              search=None)
                                            if p.user_id not in (d["investigator_id"], d["reported_by"])]
        out["capas_to_do"] = [c for c in db.all("list_capas", deviation_id=None, owner_id=p.user_id, open_only=True)
                              if c["status"] == "open"]
        if can(p, "capa.verify"):
            out["capas_to_verify"] = [c for c in db.all("list_capas", deviation_id=None, owner_id=None, open_only=True)
                                      if c["check_due"] and c["owner_id"] != p.user_id]
        return out
