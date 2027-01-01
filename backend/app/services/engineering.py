"""Facility and engineering, first part.

  assets          the register: kind, location, GMP-critical, calibration interval;
                  the database works out the calibration due date, the qualification
                  state and whether the asset is fit for use; status changes give a
                  reason. Preventive maintenance plans belong to the asset.
  calibrations    points (nominal, as found, as left, tolerance) recorded by the
                  technician; the database decides pass or out of tolerance; out of
                  tolerance names the deviation that assesses the impact on product;
                  reviewed with a signature by someone else; still out of tolerance
                  after adjustment is never approved for use.
  qualifications  DQ, IQ, OQ, PQ and requalification in order, each with its protocol
                  and report; approved or rejected by QA with a signature, not by the
                  author; PQ and requalification carry their validity.
  (monitoring, cleaning, pest control and waste: see facility.py; areas, standards,
                  impact assessments, permits and planning: see eng_records.py; overview,
                  calendar and reports: see eng_insight.py)
  work_orders     preventive (raised from a plan), breakdown (with when it failed),
                  corrective and modification (with its change control): open ->
                  in progress -> done (work, parts, cause, GMP impact) -> verified by
                  someone else, signed for GMP-critical assets; verified preventive
                  work moves its plan on.
"""

from __future__ import annotations

import datetime as dt
import json
import re
from typing import Any

from app.db.base import Db
from app.domain import reliability
from app.domain.errors import Conflict, Invalid, SegregationOfDuties
from app.domain.policy import Principal, can, require

from .common import require_module
from .eng_insight import EngInsightMixin
from .eng_records import EngRecordsMixin
from .facility import FacilityMixin
from .records_base import RecordsBase

CODE = re.compile(r"[A-Z0-9][A-Z0-9-]{1,29}")


class EngineeringService(EngInsightMixin, EngRecordsMixin, FacilityMixin, RecordsBase):
    MODULE = "engineering"
    READ = "eng.read"
    KINDS = {
        "assets": ("eng.asset", "get_asset", "list_assets", "eng.asset", "EQ-{SEQ:4}"),
        "calibrations": ("eng.calibration", "get_calibration", "list_calibrations", "eng.calibration", "CAL-{YYYY}-{SEQ:5}"),
        "qualifications": ("eng.qualification", "get_eq_qualification", "list_eq_qualifications", "eng.qualification", "QUAL-{YYYY}-{SEQ:3}"),
        "work_orders": ("eng.work_order", "get_work_order", "list_work_orders", "eng.work_order", "WO-{YYYY}-{SEQ:5}"),
        **FacilityMixin.FAC_KINDS, **EngRecordsMixin.ENG_KINDS,
    }
    CREATE_PERMISSION = {"assets": "asset.manage", "calibrations": "calibration.perform", "qualifications": "qualification.manage",
                         "work_orders": "maintenance.request", **FacilityMixin.FAC_CREATE, **EngRecordsMixin.ENG_CREATE}

    def setup(self) -> None:
        self._creators = {"assets": self._create_asset, "calibrations": self._create_calibration,
                          "qualifications": self._create_qualification, "work_orders": self._create_work_order}
        self._actions = {
            ("assets", "update"): self._asset_update, ("assets", "status"): self._asset_status,
            ("assets", "add_plan"): self._asset_add_plan, ("assets", "stop_plan"): self._asset_stop_plan,
            ("assets", "raise_pm"): self._asset_raise_pm,
            ("calibrations", "review"): self._calibration_review,
            ("qualifications", "decide"): self._qualification_decide,
            ("work_orders", "start"): self._work_start, ("work_orders", "complete"): self._work_complete,
            ("work_orders", "verify"): self._work_verify, ("work_orders", "return"): self._work_return,
            ("work_orders", "cancel"): self._work_cancel,
        }
        for creators, actions in (self.fac_setup(), self.eng_setup()):
            self._creators.update(creators)
            self._actions.update(actions)

    def children(self, db: Db, kind: str, rec: dict) -> dict[str, list]:
        if kind in self.FAC_KINDS:
            return self.fac_children(db, kind, rec)
        if kind == "assets":
            latest = db.one("latest_cleaning", record_id=rec["id"])
            return {"plans": db.all("asset_plans", record_id=rec["id"]), "calibrations": db.all("asset_calibrations", record_id=rec["id"]),
                    "qualifications": db.all("asset_qualifications", record_id=rec["id"]), "work": db.all("asset_work", record_id=rec["id"]),
                    "cleaning": [latest] if latest else []}
        if kind == "calibrations":
            return {"points": [{**pt, "seq": i + 1} for i, pt in enumerate(rec["points"])]}
        return {}

    def get(self, db: Db, p: Principal, kind: str, record_id: Any) -> dict:
        out = super().get(db, p, kind, record_id)
        out["children"].update(self.eng_children(db, p, kind, out["record"]))
        return out

    def _asset(self, db: Db, number: str, field: str = "asset_number") -> dict:
        a = db.one("asset_by_number", number=(number or "").strip().upper())
        if a is None:
            raise self._bad(field, "No asset has this number.")
        return a

    # ---- assets ---------------------------------------------------------------------------------------
    def _create_asset(self, db: Db, p: Principal, data: dict) -> dict:
        number = data["number"].strip().upper()
        if not CODE.fullmatch(number):
            raise self._bad("number", "2 to 30 capital letters, digits or hyphens.")
        if db.one("asset_by_number", number=number):
            raise self._bad("number", "An asset has this number already.", "duplicate")
        db.set_reason("Asset registered")
        out = db.must("create_asset", number=number, name=data["name"].strip(), kind=data["kind"], location=data["location"].strip(),
                      department_id=data.get("department_id"), manufacturer=(data.get("manufacturer") or "").strip() or None,
                      model=(data.get("model") or "").strip() or None, serial_no=(data.get("serial_no") or "").strip() or None,
                      gmp_critical=bool(data["gmp_critical"]), calibration_days=data.get("calibration_days"), area_id=data.get("area_id"), created_by=p.user_id)
        db.set_reason(None)
        return out

    def _asset_update(self, db, state, rec, data, pending):
        require(state.principal, "asset.manage")
        return self._step(db, "update_asset", self._text(data, "reason", "The reason"), record_id=rec["id"],
                          row_version=self._version(rec, data), name=self._text(data, "name", "The name", 2),
                          location=self._text(data, "location", "The location", 1),
                          manufacturer=(data.get("manufacturer") or "").strip() or None, model=(data.get("model") or "").strip() or None,
                          serial_no=(data.get("serial_no") or "").strip() or None, calibration_days=data.get("calibration_days"))

    def _asset_status(self, db, state, rec, data, pending):
        p = state.principal
        status = data.get("status")
        if status not in ("active", "out_of_service", "retired") or status == rec["status"]:
            raise self._bad("status", "Choose the new status.")
        release = status == "active" and rec["gmp_critical"]
        if release:  # back into GMP use: a release, not a register change
            self._one_of(p, "maintenance.verify", "qualification.approve")
        elif status == "out_of_service":
            self._one_of(p, "asset.manage", "maintenance.verify")
        else:
            require(p, "asset.manage")
        reason = self._text(data, "reason", "The reason", 5)
        self._version(rec, data)
        sig_id = None
        if release:
            if rec["status_by"] == p.user_id:
                raise SegregationOfDuties("A GMP-critical asset is returned to service by someone other than who took it out.")
            if any(w["status"] in ("in_progress", "done") or (w["status"] == "open" and w["kind"] == "breakdown") for w in db.all("asset_work", record_id=rec["id"])):
                raise Conflict("Work on the asset is finished and verified before it returns to service.", code="work_open")
            sig = self._sign(db, state, "eng.asset", rec["id"], rec["row_version"], "released",
                             {"number": rec["number"], "name": rec["name"], "out_because": rec["status_reason"], "reason": reason}, reason, data, pending)
            if sig is None:
                return None
            sig_id = sig["id"]
        return self._step(db, "set_asset_status", f"Asset {status.replace('_', ' ')}: {reason}", record_id=rec["id"], row_version=rec["row_version"], status=status, reason=reason,
                          signature_id=sig_id)

    def _asset_add_plan(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "asset.manage")
        if rec["status"] == "retired":
            raise Conflict("A retired asset gets no maintenance plan.", code="record_locked")
        db.set_reason("Preventive maintenance planned")
        out = db.must("add_plan", record_id=rec["id"], task=self._text(data, "task", "The task", 5), interval_days=data["interval_days"],
                      next_due=data["next_due"], user_id=p.user_id, **self._plan_params(db, p, data))
        db.set_reason(None)
        return out

    def _asset_stop_plan(self, db, state, rec, data, pending):
        require(state.principal, "asset.manage")
        reason = self._text(data, "reason", "The reason", 5)
        plan = db.one("get_plan", child_id=data.get("child_id"), record_id=rec["id"])
        if plan is None:
            raise self._bad("child_id", "Choose a plan of this asset.")
        return self._step(db, "stop_plan", f"Maintenance plan stopped: {reason}", child_id=plan["id"], record_id=rec["id"],
                          row_version=plan["row_version"])

    def _asset_raise_pm(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "maintenance.request")
        plan = db.one("get_plan", child_id=data.get("child_id"), record_id=rec["id"])
        if plan is None or not plan["active"]:
            raise self._bad("child_id", "Choose a plan of this asset that is in use.")
        if any(x["id"] == plan["id"] and x["open_work"] for x in db.all("asset_plans", record_id=rec["id"])):
            raise Conflict("This plan already has open work.", code="work_open")
        db.set_reason(f"Preventive maintenance raised from the plan, due {plan['next_due']}")
        out = db.must("create_work_order", number=self._number(db, "work_orders"), asset_id=rec["id"], kind="preventive",
                      pm_plan_id=plan["id"], description=plan["task"], priority="normal", failed_at=None, change_ref=None, user_id=p.user_id)
        db.set_reason(None)
        return out

    # ---- calibrations ---------------------------------------------------------------------------------
    def _create_calibration(self, db: Db, p: Principal, data: dict) -> dict:
        asset = self._asset(db, data["asset_number"])
        if asset["calibration_days"] is None:
            raise self._bad("asset_number", "This asset is not calibrated; give it a calibration interval first.")
        points: list[dict[str, Any]] = []
        out_found = False
        for i, pt in enumerate(data["points"], start=1):
            try:
                nominal, found, tol = float(pt["nominal"]), float(pt["as_found"]), float(pt["tolerance"])
                left = None if pt.get("as_left") in (None, "") else float(pt["as_left"])
            except (KeyError, TypeError, ValueError):
                raise Invalid(f"Point {i}: give the nominal value, the reading as found and the tolerance.", code="bad_points") from None
            if tol <= 0:
                raise Invalid(f"Point {i}: the tolerance is a positive number.", code="bad_points")
            out_found = out_found or abs(found - nominal) > tol
            points.append({"point": (pt.get("point") or f"Point {i}").strip(), "nominal": nominal, "as_found": found, "tolerance": tol,
                           "as_left": left, "unit": (pt.get("unit") or "").strip()})
        deviation = self._deviation(db, data)
        if out_found and not deviation:
            raise self._bad("deviation_ref", "Out of tolerance as found: report a deviation to assess the product made since the last calibration, "
                            "and give its number.", "deviation_needed")
        standard_id, provider_id = data.get("standard_id"), self._contractor(db, data.get("provider_id"), "provider_id")
        standard_ref = (data.get("standard_ref") or "").strip()
        if standard_id is not None:
            standard = db.one("get_standard", record_id=standard_id)
            valid = standard and next((c for c in db.all("standard_certificates", record_id=standard_id) if c["calibrated_on"] <= data["performed_on"] <= c["valid_until"]), None)
            if not standard or standard["stored_status"] != "active" or not valid:
                raise self._bad("standard_id", "This standard had no valid certificate on the day of the calibration.", "standard_expired")
            standard_ref = f"{standard['number']} {standard['name']}, certificate {valid['certificate_no']}"
        elif provider_id is None and db.all("choose_standards"):
            raise self._bad("standard_id", "Choose the reference standard, or the outside provider who used their own.", "standard_needed")
        certificate = (data.get("certificate_ref") or "").strip() or None
        if provider_id is not None:
            if not certificate:
                raise self._bad("certificate_ref", "Give the number of the provider's certificate.", "certificate_needed")
            standard_ref = standard_ref or f"Standards of the provider, certificate {certificate}"
        if len(standard_ref) < 3:
            raise self._bad("standard_ref", "Name the reference standard and its certificate.")
        db.set_reason("Calibration recorded")
        out = db.must("create_calibration", number=self._number(db, "calibrations"), asset_id=asset["id"], points=json.dumps(points),
                      standard_ref=standard_ref, user_id=p.user_id, performed_on=data["performed_on"], deviation_ref=deviation, standard_id=standard_id,
                      provider_id=provider_id, certificate_ref=certificate, method_ref=(data.get("method_ref") or "").strip() or None)
        db.set_reason(None)
        return out

    def _calibration_review(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "calibration.review")
        if rec["performed_by"] == p.user_id:
            raise SegregationOfDuties("A calibration is reviewed by someone other than the technician.")
        approve = bool(data.get("approve"))
        if approve and not rec["as_left_ok"]:
            raise Conflict("The instrument is still out of tolerance as left: reject it and take it out of use.", code="as_left_out")
        note = (data.get("review_note") or "").strip() or None
        if not approve and not note:
            raise self._bad("review_note", "Say why the calibration is rejected.")
        self._version(rec, data)
        sig = self._sign(db, state, "eng.calibration", rec["id"], rec["row_version"], "approved" if approve else "rejected",
                         {"number": rec["number"], "asset": rec["asset_number"], "points": rec["points"], "result": rec["result"],
                          "deviation": rec["deviation_ref"]}, note, data, pending)
        if sig is None:
            return None
        return self._step(db, "review_calibration", "Calibration approved" if approve else f"Calibration rejected: {note}",
                          record_id=rec["id"], row_version=rec["row_version"], status="approved" if approve else "rejected",
                          user_id=p.user_id, signature_id=sig["id"], review_note=note)

    # ---- qualifications -------------------------------------------------------------------------------
    def _create_qualification(self, db: Db, p: Principal, data: dict) -> dict:
        asset = self._asset(db, data["asset_number"])
        if not asset["gmp_critical"]:
            raise self._bad("asset_number", "Qualification is recorded for GMP-critical assets.")
        stage = data["stage"]
        valid = data.get("valid_until")
        if stage in ("pq", "requalification") and not valid:
            raise self._bad("valid_until", "Give the date until which the qualification is valid.")
        if stage not in ("pq", "requalification"):
            valid = None
        deviations = sorted({d.strip().upper() for d in data.get("deviations") or [] if d.strip()})
        if data["outcome"] == "pass_with_deviations" and not deviations:
            raise self._bad("deviations", "Name the deviations.")
        for d in deviations:
            if not db.scalar("deviation_known", ref=d):
                raise self._bad("deviations", f"Quality management has no deviation {d}.", "deviation_unknown")
        db.set_reason(f"{stage.upper()} recorded")
        out = db.must("create_eq_qualification", number=self._number(db, "qualifications"), asset_id=asset["id"], stage=stage,
                      protocol_ref=self._text(data, "protocol_ref", "The protocol"), report_ref=self._text(data, "report_ref", "The report"),
                      executed_on=data["executed_on"], outcome=data["outcome"], deviations="{" + ",".join(f'"{d}"' for d in deviations) + "}",
                      valid_until=valid, summary=self._text(data, "summary", "The summary", 10), user_id=p.user_id)
        db.set_reason(None)
        return out

    def _qualification_decide(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "qualification.approve")
        if rec["author_id"] == p.user_id:
            raise SegregationOfDuties("QA approves the record, not its author.")
        approve = bool(data.get("approve"))
        note = (data.get("approval_note") or "").strip() or None
        if not approve and not note:
            raise self._bad("approval_note", "Say why it is rejected.")
        self._version(rec, data)
        sig = self._sign(db, state, "eng.qualification", rec["id"], rec["row_version"], "approved" if approve else "rejected",
                         {"number": rec["number"], "asset": rec["asset_number"], "stage": rec["stage"], "outcome": rec["outcome"],
                          "protocol": rec["protocol_ref"], "report": rec["report_ref"], "valid_until": str(rec["valid_until"])},
                         note, data, pending)
        if sig is None:
            return None
        return self._step(db, "decide_eq_qualification", f"{rec['stage'].upper()} {'approved' if approve else 'rejected'}",
                          record_id=rec["id"], row_version=rec["row_version"], status="approved" if approve else "rejected",
                          user_id=p.user_id, signature_id=sig["id"], approval_note=note)

    # ---- work orders ------------------------------------------------------------------------------------
    def _create_work_order(self, db: Db, p: Principal, data: dict) -> dict:
        asset = self._asset(db, data["asset_number"])
        kind = data["kind"]
        if kind == "preventive":
            raise self._bad("kind", "Preventive work is raised from the asset's maintenance plan.")
        failed = data.get("failed_at")
        if kind == "breakdown" and failed is None:
            raise self._bad("failed_at", "Give when the asset failed.")
        if failed is not None and failed > dt.datetime.now(dt.timezone.utc):
            raise self._bad("failed_at", "The failure has happened already.")
        change = (data.get("change_ref") or "").strip().upper() or None
        if kind == "modification" and not change:
            raise self._bad("change_ref", "A modification is made under change control: give the change number.")
        if change and not db.scalar("change_known", ref=change):
            raise self._bad("change_ref", "Quality management has no change request with this number, or it was rejected.", "change_unknown")
        db.set_reason(f"{kind.capitalize()} work requested")
        out = db.must("create_work_order", number=self._number(db, "work_orders"), asset_id=asset["id"], kind=kind, pm_plan_id=None,
                      description=self._text(data, "description", "What is wrong or needed", 5), priority=data["priority"],
                      failed_at=failed if kind == "breakdown" else None, change_ref=change, user_id=p.user_id)
        db.set_reason(None)
        return out

    def _work_start(self, db, state, rec, data, pending):
        require(state.principal, "maintenance.perform")
        if rec["assigned_to"] is not None and rec["assigned_to"] != state.principal.user_id:
            raise Conflict(f"The work is assigned to {rec['assigned_to_name']}; the planner can change that.", code="assigned_to_other")
        return self._step(db, "start_work", "Work started", record_id=rec["id"], row_version=self._version(rec, data),
                          user_id=state.principal.user_id)

    def _work_complete(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "maintenance.perform")
        if data.get("gmp_impact") is None:
            raise self._bad("gmp_impact", "Say whether the work affects GMP (validated state, product contact, calibration).")
        cause = (data.get("failure_cause") or "").strip() or None
        if rec["kind"] == "breakdown" and not cause:
            raise self._bad("failure_cause", "Record the cause of the breakdown.")
        return self._step(db, "complete_work", "Work recorded as done", record_id=rec["id"], row_version=self._version(rec, data),
                          user_id=p.user_id, work_done=self._text(data, "work_done", "The work done", 10),
                          parts_used=(data.get("parts_used") or "").strip() or None, failure_cause=cause, gmp_impact=bool(data["gmp_impact"]),
                          service_ref=(data.get("service_ref") or "").strip() or None)

    def _work_verify(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "maintenance.verify")
        if rec["performed_by"] == p.user_id:
            raise SegregationOfDuties("The work is verified by someone other than who did it.")
        self._version(rec, data)
        note = (data.get("verify_note") or "").strip() or None
        sig_id = None
        if rec["gmp_critical"]:
            sig = self._sign(db, state, "eng.work_order", rec["id"], rec["row_version"], "verified",
                             {"number": rec["number"], "asset": rec["asset_number"], "work": rec["work_done"], "gmp_impact": rec["gmp_impact"]},
                             note, data, pending)
            if sig is None:
                return None
            sig_id = sig["id"]
        return self._step(db, "verify_work", "Work verified; asset returned to service", record_id=rec["id"],
                          row_version=rec["row_version"], user_id=p.user_id, signature_id=sig_id, verify_note=note)

    def _work_return(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "maintenance.verify")
        if rec["performed_by"] == p.user_id:
            raise SegregationOfDuties("Someone other than the technician returns the work.")
        note = self._text(data, "verify_note", "What is still to do", 5)
        return self._step(db, "return_work", f"Work returned: {note}", record_id=rec["id"], row_version=self._version(rec, data),
                          verify_note=note)

    def _work_cancel(self, db, state, rec, data, pending):
        require(state.principal, "maintenance.request")
        if rec["kind"] == "preventive":
            raise Conflict("Planned maintenance is done or rescheduled, not cancelled.", code="pm_not_cancelled")
        if rec["gmp_critical"] and rec["kind"] == "breakdown":
            require(state.principal, "maintenance.verify")
            if rec["requested_by"] == state.principal.user_id:
                raise SegregationOfDuties("A breakdown of a GMP-critical asset is cancelled by someone other than who reported it.")
        reason = self._text(data, "reason", "The reason", 5)
        return self._step(db, "cancel_work", f"Work cancelled: {reason}", record_id=rec["id"], row_version=self._version(rec, data),
                          reason=reason)

    # ---- reliability ------------------------------------------------------------------------------------
    def reliability(self, db: Db, p: Principal, months: int = 12) -> list[dict]:
        require_module(db, self.MODULE)
        require(p, self.READ)
        end = dt.datetime.now(dt.timezone.utc)
        start = end - dt.timedelta(days=round(months * 30.4375))
        rows = db.all("reliability_breakdowns", since=start)
        by: dict[Any, list[dict]] = {}
        for r in rows:
            by.setdefault(r["asset_id"], []).append(r)
        out = []
        for items in by.values():
            stats = reliability.summary([(r["failed_at"], r["verified_at"]) for r in items], start, end)
            low, high = reliability.mtbf_range(stats["failures"], stats["period_hours"] - stats["downtime_hours"])
            out.append({"asset_id": items[0]["asset_id"], "number": items[0]["number"], "name": items[0]["name"], **stats, "mtbf_low_hours": round(low, 1),
                        "mtbf_high_hours": round(high, 1) if high else None})
        return sorted(out, key=lambda x: (x["availability"] if x["availability"] is not None else 1))

    # ---- Waiting for you --------------------------------------------------------------------------------
    def tasks(self, db: Db, p: Principal) -> dict[str, list[dict]]:
        out: dict[str, list[dict]] = {}

        def rows(kind: str) -> list[dict]:
            return db.all(self.KINDS[kind][2], open_only=True, search=None)

        if can(p, "calibration.perform"):
            out["calibrations_due"] = db.all("calibrations_due")
        if can(p, "calibration.review"):
            out["calibrations_to_review"] = [r for r in rows("calibrations") if r["performed_by"] != p.user_id]
        if can(p, "qualification.approve"):
            out["qualifications_to_approve"] = [r for r in rows("qualifications") if r["author_id"] != p.user_id]
        if can(p, "qualification.manage"):
            out["requalification_due"] = db.all("requalification_due")
        if can(p, "maintenance.request") and can(p, "maintenance.perform"):
            out["pm_due"] = db.all("pm_due")
        if can(p, "maintenance.perform"):
            out["work_to_do"] = [r for r in rows("work_orders") if not r["on_hold"] and (r["assigned_to"] == p.user_id and r["status"] in ("open", "in_progress") or
                                                                                         r["status"] == "open" and r["assigned_to"] is None)]
        if can(p, "maintenance.verify"):
            out["work_to_verify"] = [r for r in rows("work_orders") if r["status"] == "done" and r["performed_by"] != p.user_id]
        return {**out, **self.fac_tasks(db, p), **self.eng_tasks(db, p)}
