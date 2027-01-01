"""Facility and engineering, second part (mixed into EngineeringService).

  points        environmental and utility monitoring points with alert and action
                limits; each reading is classed within, alert or action by the
                database; alert and action readings are excursions, assessed by QC
                (an action excursion names its deviation) and closed by QA with a
                signature, never by the assessor. The trend uses the same control
                chart as the process trends, with the alert and action limits.
  cleanings     cleaning of equipment and rooms to an SOP, checked by a second
                person; the clean hold time runs from the check.
  stations      pest control stations and their checks (high activity records the
                action taken); no poison bait inside GMP areas.
  waste         stored -> handed to a licensed contractor (with the consignment note
                for hazardous waste) -> closed with the destruction certificate.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from app.db.base import Db
from app.domain import statistics as stats
from app.domain.errors import Conflict, SegregationOfDuties
from app.domain.policy import Principal, can, require


class FacilityMixin:
    FAC_KINDS = {
        "points": ("eng.monitoring_point", "get_point", "list_points", "eng.monitoring_point", "EM-{SEQ:4}"),
        "cleanings": ("eng.cleaning", "get_cleaning", "list_cleanings", "eng.cleaning", "CLN-{YYYY}-{SEQ:5}"),
        "stations": ("eng.pest_station", "get_station", "list_stations", "eng.pest_station", "PC-{SEQ:4}"),
        "waste": ("eng.waste", "get_waste", "list_waste", "eng.waste", "WST-{YYYY}-{SEQ:4}"),
    }
    FAC_CREATE = {"points": "em.manage", "cleanings": "cleaning.record", "stations": "em.manage", "waste": "waste.manage"}

    _number: Any
    _sign: Any
    _step: Any
    _text: Any
    _version: Any
    _bad: Any
    _asset: Any
    _deviation: Any
    _contractor: Any

    def fac_setup(self) -> tuple[dict, dict]:
        creators = {"points": self._create_point, "cleanings": self._create_cleaning, "stations": self._create_station,
                    "waste": self._create_waste}
        actions = {
            ("points", "record"): self._point_record, ("points", "assess"): self._point_assess, ("points", "close"): self._point_close,
            ("points", "return"): self._point_return, ("points", "active"): self._point_active,
            ("cleanings", "check"): self._cleaning_check,
            ("stations", "check"): self._station_check, ("stations", "active"): self._station_active,
            ("waste", "hand_over"): self._waste_hand_over, ("waste", "close"): self._waste_close,
        }
        return creators, actions

    def fac_children(self, db: Db, kind: str, rec: dict) -> dict[str, list]:
        if kind == "points":
            results = db.all("point_results", record_id=rec["id"])
            return {"results": results, "trend": [self.point_trend(rec, results)]}
        if kind == "stations":
            return {"checks": db.all("station_checks", record_id=rec["id"])}
        return {}

    @staticmethod
    def point_trend(rec: dict, results: list[dict]) -> dict:
        ordered = list(reversed(results))
        s = stats.trend_summary([float(r["value"]) for r in ordered], None, None)
        flags = s.pop("flags")
        limits = {k: (float(rec[k]) if rec[k] is not None else None) for k in ("alert_low", "alert_high", "action_low", "action_high")}
        return {**s, **limits, "points": [{"label": r["sampled_at"].isoformat() if hasattr(r["sampled_at"], "isoformat") else r["sampled_at"],
                                           "value": r["value"], "level": r["level"], "rules": flags.get(i, [])} for i, r in enumerate(ordered)]}

    # ---- monitoring points ---------------------------------------------------------------------------
    def _create_point(self, db: Db, p: Principal, data: dict) -> dict:
        code = data["code"].strip().upper()
        if db.one("point_by_code", code=code):
            raise self._bad("code", "A point has this code already.", "duplicate")
        direction = data["direction"]
        if direction in ("upper", "both") and data.get("action_high") is None:
            raise self._bad("action_high", "Give the upper action limit.")
        if direction in ("lower", "both") and data.get("action_low") is None:
            raise self._bad("action_low", "Give the lower action limit.")
        keep = {"upper": ("alert_high", "action_high"), "lower": ("alert_low", "action_low"),
                "both": ("alert_high", "action_high", "alert_low", "action_low")}[direction]
        limits = {k: (data.get(k) if k in keep else None) for k in ("alert_low", "alert_high", "action_low", "action_high")}
        if limits["alert_high"] is not None and limits["action_high"] is not None and limits["alert_high"] > limits["action_high"]:
            raise self._bad("alert_high", "The alert limit comes before the action limit.")
        if limits["alert_low"] is not None and limits["action_low"] is not None and limits["alert_low"] < limits["action_low"]:
            raise self._bad("alert_low", "The alert limit comes before the action limit.")
        asset = self._asset(db, data["asset_number"])["id"] if data.get("asset_number") else None
        db.set_reason("Monitoring point set up")
        out = db.must("create_point", number=code, name=data["name"].strip(), area=data["area"].strip(), grade=data["grade"],
                      kind=data["kind"], unit=data["unit"].strip(), direction=direction, frequency_days=data["frequency_days"],
                      asset_id=asset, area_id=data.get("area_id"), user_id=p.user_id, **limits)
        db.set_reason(None)
        return out

    def _point_record(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "em.record")
        if not rec["active"]:
            raise Conflict("The point is not in use.", code="record_locked")
        sampled = data.get("sampled_at") or dt.datetime.now(dt.timezone.utc)
        db.set_reason(f"Reading recorded at {rec['code']}")
        out = db.must("add_monitoring_result", record_id=rec["id"], sampled_at=sampled, value=data["value"],
                      comment=(data.get("comment") or "").strip() or None, source="manual", user_id=p.user_id)
        db.set_reason(None)
        return out

    def _result(self, db: Db, rec: dict, data: dict) -> dict:
        r = db.one("get_result", child_id=data.get("child_id"), record_id=rec["id"])
        if r is None:
            raise self._bad("child_id", "Choose a reading of this point.")
        return r

    def _point_assess(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "em.assess")
        r = self._result(db, rec, data)
        deviation = self._deviation(db, data)
        if r["level"] == "action" and not deviation:
            raise self._bad("deviation_ref", "An action-level excursion is a deviation: give its number.", "deviation_needed")
        return self._step(db, "assess_excursion", f"Excursion at {rec['code']} assessed", child_id=r["id"], record_id=rec["id"],
                          row_version=r["row_version"], user_id=p.user_id,
                          assessment=self._text(data, "assessment", "The cause and impact", 10), deviation_ref=deviation)

    def _point_close(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "em.close")
        r = self._result(db, rec, data)
        if r["assessed_by"] == p.user_id:
            raise SegregationOfDuties("QA closes the excursion, not the person who assessed it.")
        sig = self._sign(db, state, "eng.monitoring_result", r["id"], r["row_version"], "approved",
                         {"point": rec["code"], "value": str(r["value"]), "level": r["level"], "assessment": r["assessment"],
                          "deviation": r["deviation_ref"]}, None, data, pending)
        if sig is None:
            return None
        return self._step(db, "close_excursion", f"Excursion at {rec['code']} closed", child_id=r["id"], record_id=rec["id"],
                          row_version=r["row_version"], user_id=p.user_id, signature_id=sig["id"])

    def _point_return(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "em.close")
        r = self._result(db, rec, data)
        if r["assessed_by"] == p.user_id:
            raise SegregationOfDuties("Someone other than the assessor returns the assessment.")
        reason = self._text(data, "reason", "The reason")
        return self._step(db, "return_excursion", f"Assessment returned: {reason}", child_id=r["id"], record_id=rec["id"],
                          row_version=r["row_version"])

    def _point_active(self, db, state, rec, data, pending):
        require(state.principal, "em.manage")
        reason = self._text(data, "reason", "The reason", 5)
        return self._step(db, "set_point_active", f"Point {'back in use' if data.get('active') else 'stopped'}: {reason}",
                          record_id=rec["id"], row_version=self._version(rec, data), active=bool(data.get("active")))

    # ---- cleaning -------------------------------------------------------------------------------------------
    def _create_cleaning(self, db: Db, p: Principal, data: dict) -> dict:
        asset = self._asset(db, data["asset_number"])
        if data["cleaning_type"] == "change_over" and not (data.get("previous_product") or "").strip():
            raise self._bad("previous_product", "Name the previous product.")
        db.set_reason("Cleaning recorded")
        out = db.must("create_cleaning", number=self._number(db, "cleanings"), asset_id=asset["id"], cleaning_type=data["cleaning_type"],
                      previous_product=(data.get("previous_product") or "").strip() or None, sop_ref=self._text(data, "sop_ref", "The SOP"),
                      agent=(data.get("agent") or "").strip() or None, hold_hours=data["hold_hours"], user_id=p.user_id)
        db.set_reason(None)
        return out

    def _cleaning_check(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "cleaning.verify")
        if rec["done_by"] == p.user_id:
            raise SegregationOfDuties("Cleaning is checked by someone other than who cleaned.")
        ok = bool(data.get("clean"))
        note = (data.get("check_note") or "").strip() or None
        if not ok and not note:
            raise self._bad("check_note", "Record what was not clean.")
        return self._step(db, "check_cleaning", "Cleaning checked: visibly clean" if ok else f"Cleaning failed: {note}",
                          record_id=rec["id"], row_version=self._version(rec, data), status="checked" if ok else "failed",
                          user_id=p.user_id, check_note=note)

    # ---- pest control -----------------------------------------------------------------------------------------
    def _create_station(self, db: Db, p: Principal, data: dict) -> dict:
        code = data["code"].strip().upper()
        if db.one("station_by_code", code=code):
            raise self._bad("code", "A station has this code already.", "duplicate")
        if data["zone"] == "internal_gmp" and data["kind"] == "rodent_bait":
            raise self._bad("kind", "No poison bait inside GMP areas: use a trap.")
        db.set_reason("Pest control station set up")
        out = db.must("create_station", number=code, location=data["location"].strip(), kind=data["kind"], zone=data["zone"],
                      check_days=data.get("check_days"), area_id=data.get("area_id"), user_id=p.user_id)
        db.set_reason(None)
        return out

    def _station_check(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "em.record")
        action = (data.get("action") or "").strip() or None
        if data["activity"] == "high" and (not action or len(action) < 5):
            raise self._bad("action", "Record the action taken for high activity.")
        db.set_reason(f"Pest control check at {rec['code']}")
        out = db.must("add_pest_check", record_id=rec["id"], activity=data["activity"], count=data.get("count"), action=action,
                      contractor_id=self._contractor(db, data.get("contractor_id")), report_ref=(data.get("report_ref") or "").strip() or None, user_id=p.user_id)
        db.set_reason(None)
        return out

    def _station_active(self, db, state, rec, data, pending):
        require(state.principal, "em.manage")
        reason = self._text(data, "reason", "The reason", 5)
        return self._step(db, "set_station_active", f"Station {'back in use' if data.get('active') else 'removed'}: {reason}",
                          record_id=rec["id"], row_version=self._version(rec, data), active=bool(data.get("active")))

    # ---- waste --------------------------------------------------------------------------------------------------
    def _create_waste(self, db: Db, p: Principal, data: dict) -> dict:
        db.set_reason("Waste recorded")
        out = db.must("create_waste", number=self._number(db, "waste"), category=data["category"],
                      description=self._text(data, "description", "What the waste is"), quantity=data["quantity"], unit=data["unit"],
                      source_ref=(data.get("source_ref") or "").strip() or None, location=self._text(data, "location", "Where it is stored", 2),
                      user_id=p.user_id)
        db.set_reason(None)
        return out

    def _waste_hand_over(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "waste.manage")
        note = (data.get("consignment_note") or "").strip() or None
        if rec["category"] not in ("general", "recyclable") and not note:
            raise self._bad("consignment_note", "This waste leaves with its consignment note: give its number.", "consignment_needed")
        contractor_id = self._contractor(db, data.get("contractor_id"))
        name = next((c["label"] for c in db.all("choose_contractors") if str(c["id"]) == str(contractor_id)), None) if contractor_id else None
        return self._step(db, "hand_over_waste", "Waste handed to the contractor", record_id=rec["id"], row_version=self._version(rec, data),
                          user_id=p.user_id, contractor=name or self._text(data, "contractor", "The contractor", 2), contractor_id=contractor_id, consignment_note=note)

    def _waste_close(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "waste.manage")
        cert = (data.get("certificate_ref") or "").strip() or None
        if rec["category"] not in ("general", "recyclable") and not cert:
            raise self._bad("certificate_ref", "Give the destruction or disposal certificate.", "certificate_needed")
        return self._step(db, "close_waste", "Waste record closed", record_id=rec["id"], row_version=self._version(rec, data),
                          user_id=p.user_id, certificate_ref=cert)

    # ---- Waiting for you -------------------------------------------------------------------------------------------
    def fac_tasks(self, db: Db, p: Principal) -> dict[str, list[dict]]:
        out: dict[str, list[dict]] = {}
        if can(p, "em.record"):
            out["monitoring_due"] = db.all("monitoring_due")
        if can(p, "em.assess"):
            out["excursions_to_assess"] = db.all("excursions", excursion="open")
        if can(p, "em.close"):
            out["excursions_to_close"] = [r for r in db.all("excursions", excursion="assessed") if r["assessed_by"] != p.user_id]
        if can(p, "cleaning.verify"):
            out["cleanings_to_check"] = [r for r in db.all("list_cleanings", open_only=True, search=None) if r["done_by"] != p.user_id]
        if can(p, "waste.manage"):
            out["waste_to_close"] = [r for r in db.all("list_waste", open_only=True, search=None) if r["status"] == "handed_over"]
        return out
