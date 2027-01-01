"""Facility and engineering, third part (mixed into EngineeringService).

  areas       site, building, floor and room; assets, monitoring points and stations stand in one.
  standards   reference standards with every certificate; without a valid one no calibration can name the standard.
  impacts     what GMP work, a modification, a move or a failed calibration means for the qualified state and for product:
              assessed by validation, closed by QA with a signature. It ends in no effect, recalibration or requalification,
              and the asset stays unfit until that is approved.
  permits     permit to work with the isolation points, issued with a signature and closed by someone other than who asked.
  assets      place, owner, supplier, criticality with its basis, requirements, spare parts, cleaning plans, documents.
  work        planning and assignment, hold, hours, checklist.

The database checks each rule again (0033); this file turns what it can into a message at the right field."""

from __future__ import annotations

import datetime as dt
import json
from typing import Any

from app.db.base import Db
from app.domain.errors import Conflict, Forbidden, SegregationOfDuties
from app.domain.policy import Principal, can, require

DOCUMENT_SUBJECTS = {"assets": "asset", "areas": "area"}


def opt(data: dict, key: str, upper: bool = False) -> str | None:
    value = (data.get(key) or "").strip()
    return (value.upper() if upper else value) or None


def pg_texts(values: Any) -> str:
    return "{" + ",".join('"' + str(v).replace("\\", "\\\\").replace('"', '\\"') + '"' for v in values) + "}"


class EngRecordsMixin:
    ENG_KINDS = {
        "areas": ("eng.area", "get_area", "list_areas", "eng.area", "AREA-{SEQ:3}"),
        "standards": ("eng.standard", "get_standard", "list_standards", "eng.standard", "STD-{SEQ:4}"),
        "impacts": ("eng.impact", "get_impact", "list_impacts", "eng.impact", "IMP-{YYYY}-{SEQ:4}"),
        "permits": ("eng.permit", "get_permit", "list_permits", "eng.permit", "PTW-{YYYY}-{SEQ:4}"),
    }
    ENG_CREATE = {"areas": "asset.manage", "standards": "asset.manage", "impacts": "qualification.manage", "permits": "maintenance.perform"}

    _number: Any
    _sign: Any
    _step: Any
    _text: Any
    _version: Any
    _bad: Any
    _asset: Any

    def eng_setup(self) -> tuple[dict, dict]:
        creators = {"areas": self._create_area, "standards": self._create_standard, "impacts": self._create_impact, "permits": self._create_permit}
        actions = {
            ("areas", "update"): self._area_update, ("areas", "active"): self._area_active,
            ("areas", "link_document"): self._link_step, ("areas", "unlink_document"): self._unlink_step,
            ("standards", "add_certificate"): self._standard_certificate, ("standards", "status"): self._standard_status,
            ("impacts", "assess"): self._impact_assess, ("impacts", "return"): self._impact_return, ("impacts", "close"): self._impact_close,
            ("permits", "issue"): self._permit_issue, ("permits", "refuse"): self._permit_refuse, ("permits", "close"): self._permit_close,
            ("assets", "details"): self._asset_details, ("assets", "rate"): self._asset_rate, ("assets", "change_plan"): self._asset_change_plan,
            ("assets", "add_requirement"): self._requirement_add, ("assets", "end_requirement"): self._end("end_requirement", "Requirement ended"),
            ("assets", "add_part"): self._part_add, ("assets", "end_part"): self._end("end_part", "Spare part taken off the list"),
            ("assets", "add_cleaning_plan"): self._cleaning_plan_add, ("assets", "end_cleaning_plan"): self._end("end_cleaning_plan", "Cleaning plan ended"),
            ("assets", "link_document"): self._link_step, ("assets", "unlink_document"): self._unlink_step,
            ("qualifications", "add_test"): self._test_add, ("qualifications", "correct_test"): self._test_correct,
            ("work_orders", "plan"): self._work_plan, ("work_orders", "hold"): self._work_hold, ("work_orders", "resume"): self._work_resume,
            ("work_orders", "add_labour"): self._work_labour, ("work_orders", "check"): self._work_check, ("work_orders", "check_rest"): self._work_check_rest,
            ("points", "place"): self._point_place, ("stations", "plan"): self._station_plan,
        }
        return creators, actions

    # ---- helpers -----------------------------------------------------------------------------------------
    @staticmethod
    def _one_of(p: Principal, *permissions: str) -> None:
        if not any(can(p, x) for x in permissions):
            raise Forbidden("Your roles do not allow this.")

    def _add(self, db: Db, why: str, query: str, taken: str, /, **params: Any) -> dict:
        """Adds a row; the query answers nothing when the same one is there already."""
        db.set_reason(why)
        out = db.one(query, **params)
        db.set_reason(None)
        if out is None:
            raise Conflict(taken, code="duplicate")
        return out

    def _end(self, query: str, why: str):
        def end(db, state, rec, data, pending):
            require(state.principal, "asset.manage")
            db.set_reason(f"{why}: {self._text(data, 'reason', 'The reason')}")
            out = db.one(query, child_id=data["child_id"], record_id=rec["id"])
            db.set_reason(None)
            if out is None:
                raise Conflict("This has ended already.", code="record_locked")
            return out
        return end

    def _deviation(self, db: Db, data: dict) -> str | None:
        ref = opt(data, "deviation_ref", upper=True)
        if ref and not db.scalar("deviation_known", ref=ref):
            raise self._bad("deviation_ref", "Quality management has no deviation with this number.", "deviation_unknown")
        return ref

    def _choice(self, db: Db, query: str, field: str, value: Any, message: str) -> Any:
        """An id that the person chose from a list: it has to be on the list still."""
        if value is None:
            return None
        if not any(str(r["id"]) == str(value) for r in db.all(query)):
            raise self._bad(field, message)
        return value

    def _contractor(self, db: Db, value: Any, field: str = "contractor_id") -> Any:
        return self._choice(db, "choose_contractors", field, value, "The supplier register does not show this contractor as approved.")

    def _document(self, db: Db, p: Principal, value: Any) -> Any:
        if value is None:
            return None
        doc = next((d for d in db.all("choose_documents") if str(d["id"]) == str(value)), None)
        if doc is None or not can(p, "docs.read", doc["department_id"]):
            raise self._bad("document_id", "Choose a document with an effective version.")
        return value

    def _plan_params(self, db: Db, p: Principal, data: dict) -> dict:
        items = [str(i).strip() for i in data.get("checklist") or [] if str(i).strip()]
        return {"kind": data.get("kind") or "maintenance", "checklist": pg_texts(items), "planned_hours": data.get("planned_hours"),
                "permit_needed": bool(data.get("permit_needed")), "document_id": self._document(db, p, data.get("document_id"))}

    # ---- areas -------------------------------------------------------------------------------------------
    def _create_area(self, db: Db, p: Principal, data: dict) -> dict:
        code = data["code"].strip().upper()
        if db.one("area_by_code", code=code):
            raise self._bad("code", "An area has this code already.", "duplicate")
        if (data["kind"] == "site") != (data.get("parent_id") is None):
            raise self._bad("parent_id", "A site stands alone; anything else is inside another area.", "area_order")
        db.set_reason("Area registered")
        out = db.must("create_area", number=code, name=self._text(data, "name", "The name", 2), kind=data["kind"], parent_id=data.get("parent_id"), grade=data.get("grade"),
                      purpose=opt(data, "purpose"), department_id=data.get("department_id"), user_id=p.user_id)
        db.set_reason(None)
        return out

    def _area_update(self, db, state, rec, data, pending):
        require(state.principal, "asset.manage")
        return self._step(db, "update_area", self._text(data, "reason", "The reason"), record_id=rec["id"], row_version=self._version(rec, data),
                          name=self._text(data, "name", "The name", 2), parent_id=data.get("parent_id"), grade=data.get("grade"), purpose=opt(data, "purpose"),
                          department_id=data.get("department_id"))

    def _area_active(self, db, state, rec, data, pending):
        require(state.principal, "asset.manage")
        reason = self._text(data, "reason", "The reason", 5)
        return self._step(db, "set_area_active", f"Area {'back in use' if data['active'] else 'taken out of use'}: {reason}", record_id=rec["id"],
                          row_version=self._version(rec, data), active=data["active"])

    # ---- assets ------------------------------------------------------------------------------------------
    def _asset_details(self, db, state, rec, data, pending):
        require(state.principal, "asset.manage")
        parent = self._asset(db, data["parent_number"], "parent_number")["id"] if opt(data, "parent_number") else None
        if data.get("owner_id") is not None and db.one("active_user", user_id=data["owner_id"]) is None:
            raise self._bad("owner_id", "Choose an active person.")
        return self._step(db, "set_asset_details", self._text(data, "reason", "The reason"), record_id=rec["id"], row_version=self._version(rec, data),
                          area_id=data.get("area_id"), location=self._text(data, "location", "The location", 1), parent_id=parent, owner_id=data.get("owner_id"),
                          supplier_id=data.get("supplier_id"), department_id=data.get("department_id"), intended_use=opt(data, "intended_use"),
                          specification=opt(data, "specification"), **{k: data.get(k) for k in ("installed_on", "commissioned_on", "warranty_until", "replace_on")})

    def _asset_rate(self, db, state, rec, data, pending):
        require(state.principal, "asset.manage")
        basis = self._text(data, "criticality_basis", "What the rating is based on", 5)
        return self._step(db, "rate_asset", f"Criticality rated {data['criticality']}: {basis}", record_id=rec["id"], row_version=self._version(rec, data),
                          criticality=data["criticality"], criticality_basis=basis)

    def _asset_change_plan(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "asset.manage")
        plan = db.one("get_plan", child_id=data["child_id"], record_id=rec["id"])
        if plan is None or not plan["active"]:
            raise self._bad("child_id", "Choose a plan of this asset that is in use.")
        return self._step(db, "change_plan", f"Maintenance plan changed: {self._text(data, 'reason', 'The reason', 5)}", child_id=plan["id"], record_id=rec["id"],
                          row_version=plan["row_version"], task=self._text(data, "task", "The task", 5), interval_days=data["interval_days"], next_due=data["next_due"],
                          **self._plan_params(db, p, data))

    def _requirement_add(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "qualification.manage")
        ref = data["ref"].strip().upper()
        if db.one("requirement_exists", record_id=rec["id"], ref=ref):
            raise self._bad("ref", "This asset has a requirement with this number already.", "duplicate")
        return self._add(db, "Requirement recorded", "add_requirement", "", record_id=rec["id"], ref=ref, text=self._text(data, "text", "The requirement", 5),
                         critical=bool(data.get("critical")), user_id=p.user_id)

    def _part_add(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "asset.manage")
        if not db.scalar("module_enabled", code="warehouse"):
            raise Conflict("Spare parts come from the warehouse, and the warehouse module is off.", code="module_off")
        self._choice(db, "choose_materials", "material_id", data["material_id"], "Choose a material that is in use.")
        return self._add(db, "Spare part named", "add_part", "This part is on the list already.", record_id=rec["id"], material_id=data["material_id"], quantity=data["quantity"],
                         note=opt(data, "note"), user_id=p.user_id)

    def _cleaning_plan_add(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "asset.manage")
        return self._add(db, "Cleaning planned", "add_cleaning_plan", "There is a plan for this kind of cleaning already: end it first.", record_id=rec["id"],
                         cleaning_type=data["cleaning_type"], every_hours=data["every_hours"], starts_at=data.get("starts_at") or dt.datetime.now(dt.timezone.utc),
                         sop_ref=self._text(data, "sop_ref", "The SOP"), agent=opt(data, "agent"), hold_hours=data["hold_hours"], user_id=p.user_id)

    # ---- linked documents: they stay in document management, in the version that is effective -----------------
    def documents(self, db: Db, p: Principal, record_id: Any = None) -> list[dict]:
        if not db.scalar("module_enabled", code="documents"):
            return []
        return [d for d in db.all("eng_documents", record_id=record_id) if can(p, "docs.read", d["department_id"])]

    def link_document(self, db: Db, p: Principal, subject: str, record_id: Any, data: dict) -> dict:
        require(p, "asset.manage")
        return self._add(db, "Document linked", "eng_link_document", "This document is linked already.", subject=subject, record_id=record_id, role=data.get("role") or "procedure",
                         document_id=self._document(db, p, data["document_id"]), user_id=p.user_id)

    def end_link(self, db: Db, p: Principal, child_id: Any, reason: str) -> dict:
        require(p, "asset.manage")
        db.set_reason(f"Document link ended: {reason}")
        out = db.one("eng_unlink_document", child_id=child_id)
        db.set_reason(None)
        if out is None:
            raise Conflict("The link has ended already.", code="record_locked")
        return out

    def _link_step(self, db, state, rec, data, pending):
        return self.link_document(db, state.principal, "area" if "parent_code" in rec else "asset", rec["id"], data)

    def _unlink_step(self, db, state, rec, data, pending):
        if not any(str(d["id"]) == str(data["child_id"]) for d in db.all("eng_documents", record_id=rec["id"])):
            raise self._bad("child_id", "Choose a document linked here.")
        return self.end_link(db, state.principal, data["child_id"], self._text(data, "reason", "The reason"))

    # ---- reference standards --------------------------------------------------------------------------------
    def _create_standard(self, db: Db, p: Principal, data: dict) -> dict:
        db.set_reason("Reference standard registered")
        out = db.must("create_standard", number=self._number(db, "standards"), name=self._text(data, "name", "The name"), measures=self._text(data, "measures", "What it measures"),
                      serial_no=opt(data, "serial_no"), range_text=opt(data, "range_text"), user_id=p.user_id)
        db.set_reason(None)
        return out

    def _standard_certificate(self, db, state, rec, data, pending):
        p = state.principal
        self._one_of(p, "asset.manage", "calibration.review")
        if data["valid_until"] <= data["calibrated_on"]:
            raise self._bad("valid_until", "The certificate ends after the calibration.")
        if data["calibrated_on"] > dt.date.today():
            raise self._bad("calibrated_on", "The calibration has been done already.")
        return self._add(db, "Certificate recorded", "add_certificate", "", record_id=rec["id"], certificate_no=self._text(data, "certificate_no", "The certificate number", 2),
                         issued_by=self._text(data, "issued_by", "Who issued it", 2), traceable_to=self._text(data, "traceable_to", "What it is traceable to", 2),
                         uncertainty=opt(data, "uncertainty"), calibrated_on=data["calibrated_on"], valid_until=data["valid_until"], user_id=p.user_id)

    def _standard_status(self, db, state, rec, data, pending):
        require(state.principal, "asset.manage")
        reason = self._text(data, "reason", "The reason", 5)
        return self._step(db, "set_standard_status", f"Standard {data['status']}: {reason}", record_id=rec["id"], row_version=self._version(rec, data), status=data["status"], reason=reason)

    # ---- qualification tests ------------------------------------------------------------------------------------
    def _test_values(self, db: Db, data: dict) -> dict:
        deviation = self._deviation(db, data)
        if data["outcome"] == "fail" and not deviation:
            raise self._bad("deviation_ref", "A failed test is a deviation: report it and give its number.", "deviation_needed")
        return {"result": self._text(data, "result", "The result", 1), "outcome": data["outcome"], "evidence_ref": opt(data, "evidence_ref"), "deviation_ref": deviation}

    def _test_add(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "qualification.manage")
        need = None
        if ref := opt(data, "requirement_ref", upper=True):
            need = db.scalar("requirement_by_ref", asset_id=rec["asset_id"], ref=ref)
            if need is None:
                raise self._bad("requirement_ref", f"{rec['asset_number']} has no requirement with this number.")
        return self._add(db, f"Test recorded in {rec['number']}", "add_test", "", record_id=rec["id"], requirement_id=need, title=self._text(data, "title", "The test"),
                         criterion=self._text(data, "criterion", "The acceptance criterion"), user_id=p.user_id, **self._test_values(db, data))

    def _test_correct(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "qualification.manage")
        reason = self._text(data, "reason", "The reason", 5)
        return self._step(db, "correct_test", f"Test result corrected: {reason}", child_id=data["child_id"], record_id=rec["id"], row_version=data["row_version"], user_id=p.user_id,
                          **self._test_values(db, data))

    # ---- impact assessments ----------------------------------------------------------------------------------------
    def _create_impact(self, db: Db, p: Principal, data: dict) -> dict:
        asset = self._asset(db, data["asset_number"])
        if data["event_on"] > dt.date.today():
            raise self._bad("event_on", "The event has happened already.")
        db.set_reason("Impact assessment asked for")
        out = db.must("create_impact", number=self._number(db, "impacts"), asset_id=asset["id"], description=self._text(data, "description", "What happened", 5),
                      event_on=data["event_on"], blocks_use=data["blocks_use"], user_id=p.user_id)
        db.set_reason(None)
        return out

    def _impact_assess(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "qualification.manage")
        if data["conclusion"] in ("recalibrate", "both") and rec["calibration_days"] is None:
            raise self._bad("conclusion", "The asset has no calibration interval, so it cannot be recalibrated.", "not_calibrated")
        batches = sorted({b.strip().upper() for b in data.get("batches") or [] if b.strip()})
        deviation = self._deviation(db, data)
        if batches and not deviation and not rec["deviation_ref"]:
            raise self._bad("deviation_ref", "Affected batches are assessed in a deviation: give its number.", "deviation_needed")
        return self._step(db, "assess_impact", f"Impact assessed: {data['conclusion'].replace('_', ' ')}", record_id=rec["id"], row_version=self._version(rec, data), user_id=p.user_id,
                          assessment=self._text(data, "assessment", "The assessment", 10), conclusion=data["conclusion"], batches=pg_texts(batches), deviation_ref=deviation)

    def _impact_return(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "qualification.approve")
        if rec["assessed_by"] == p.user_id:
            raise SegregationOfDuties("Someone other than the assessor returns the assessment.")
        reason = self._text(data, "reason", "The reason", 5)
        return self._step(db, "return_impact", f"Assessment returned: {reason}", record_id=rec["id"], row_version=self._version(rec, data), reason=reason)

    def _impact_close(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "qualification.approve")
        if rec["status"] != "assessed":
            raise Conflict("The impact is assessed before it is closed.", code="record_locked")
        if rec["assessed_by"] == p.user_id:
            raise SegregationOfDuties("QA closes the assessment, not the person who wrote it.")
        self._version(rec, data)
        sig = self._sign(db, state, "eng.impact", rec["id"], rec["row_version"], "approved",
                         {"number": rec["number"], "asset": rec["asset_number"], "assessment": rec["assessment"], "conclusion": rec["conclusion"], "batches": rec["batches"],
                          "deviation": rec["deviation_ref"]}, None, data, pending)
        if sig is None:
            return None
        return self._step(db, "close_impact", "Impact assessment closed", record_id=rec["id"], row_version=rec["row_version"], user_id=p.user_id, signature_id=sig["id"])

    # ---- permits to work ------------------------------------------------------------------------------------------------
    def _create_permit(self, db: Db, p: Principal, data: dict) -> dict:
        work = db.one("work_by_number", number=data["work_order_number"].strip().upper())
        if work is None or work["status"] not in ("open", "in_progress"):
            raise self._bad("work_order_number", "Choose a work order that is open.")
        if data["valid_to"] <= data["valid_from"] or data["valid_to"] - data["valid_from"] > dt.timedelta(days=7):
            raise self._bad("valid_to", "A permit ends after it begins and lasts at most 7 days.")
        isolations = [{"point": i["point"].strip(), "method": i["method"].strip(), "lock": (i.get("lock") or "").strip()} for i in data.get("isolations") or []]
        if data["kind"] == "isolation" and not isolations:
            raise self._bad("isolations", "Name each point that is isolated and how.")
        db.set_reason("Permit to work asked for")
        out = db.must("create_permit", number=self._number(db, "permits"), work_order_id=work["id"], kind=data["kind"], hazards=self._text(data, "hazards", "The hazards", 5),
                      precautions=self._text(data, "precautions", "The precautions", 5), isolations=json.dumps(isolations), valid_from=data["valid_from"], valid_to=data["valid_to"],
                      user_id=p.user_id)
        db.set_reason(None)
        return out

    def _permit_by_other(self, p: Principal, rec: dict) -> None:
        require(p, "permit.issue")
        if rec["requested_by"] == p.user_id:
            raise SegregationOfDuties("Someone other than the person who asked decides on the permit.")

    def _permit_issue(self, db, state, rec, data, pending):
        p = state.principal
        self._permit_by_other(p, rec)
        self._version(rec, data)
        if rec["status"] != "requested":
            raise Conflict("The permit was decided already.", code="record_locked")
        if rec["valid_to"] <= dt.datetime.now(dt.timezone.utc):
            raise Conflict("The time asked for is over: ask for a new permit.", code="permit_over")
        sig = self._sign(db, state, "eng.permit", rec["id"], rec["row_version"], "approved",
                         {"number": rec["number"], "work_order": rec["work_number"], "asset": rec["asset_number"], "kind": rec["kind"], "precautions": rec["precautions"],
                          "isolations": rec["isolations"], "valid_from": str(rec["valid_from"]), "valid_to": str(rec["valid_to"])}, None, data, pending)
        if sig is None:
            return None
        return self._step(db, "issue_permit", "Permit issued", record_id=rec["id"], row_version=rec["row_version"], user_id=p.user_id, signature_id=sig["id"])

    def _permit_refuse(self, db, state, rec, data, pending):
        p = state.principal
        self._permit_by_other(p, rec)
        reason = self._text(data, "reason", "The reason", 5)
        return self._step(db, "refuse_permit", f"Permit refused: {reason}", record_id=rec["id"], row_version=self._version(rec, data), user_id=p.user_id, reason=reason)

    def _permit_close(self, db, state, rec, data, pending):
        p = state.principal
        self._permit_by_other(p, rec)
        if not data["all_clear"]:
            raise self._bad("all_clear", "Confirm that people, tools and locks are cleared first.")
        note = self._text(data, "close_note", "How the place was left", 5)
        return self._step(db, "close_permit", f"Permit closed: {note}", record_id=rec["id"], row_version=self._version(rec, data), user_id=p.user_id, note=note)

    # ---- work orders ---------------------------------------------------------------------------------------------------------
    def _work_plan(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "maintenance.plan")
        self._choice(db, "choose_technicians", "assigned_to", data.get("assigned_to"), "Choose someone whose role carries out maintenance.")
        contractor = data.get("contractor_id")
        if str(contractor) != str(rec["contractor_id"]):
            self._contractor(db, contractor)
        if data.get("planned_on") and data.get("due_on") and data["planned_on"] > data["due_on"]:
            raise self._bad("planned_on", "Plan the work before it is due.")
        if rec["status"] == "in_progress" and rec["permit_needed"] and not data["permit_needed"]:
            raise self._bad("permit_needed", "The work has started under a permit, so it stays needed.", "permit_needed")
        return self._step(db, "plan_work", "Work planned", record_id=rec["id"], row_version=self._version(rec, data), user_id=p.user_id, contractor_id=contractor,
                          plan_note=opt(data, "plan_note"), **{k: data.get(k) for k in ("assigned_to", "planned_on", "due_on", "planned_hours", "permit_needed")})

    def _work_hold(self, db, state, rec, data, pending):
        self._one_of(state.principal, "maintenance.perform", "maintenance.plan")
        reason = self._text(data, "reason", "What the work waits for", 5)
        return self._step(db, "hold_work", f"Work on hold: {reason}", record_id=rec["id"], row_version=self._version(rec, data), on_hold=True, reason=reason)

    def _work_resume(self, db, state, rec, data, pending):
        self._one_of(state.principal, "maintenance.perform", "maintenance.plan")
        return self._step(db, "hold_work", "Work off hold", record_id=rec["id"], row_version=self._version(rec, data), on_hold=False, reason=rec["hold_reason"])

    def _work_labour(self, db, state, rec, data, pending):
        p = state.principal
        self._one_of(p, "maintenance.perform", "maintenance.plan")
        if rec["status"] not in ("in_progress", "done"):
            raise Conflict("Hours are recorded once the work has started and before it is verified.", code="record_locked")
        if data["worked_on"] > dt.date.today():
            raise self._bad("worked_on", "Record hours after the work.")
        outside = opt(data, "outside")
        person = None if outside else data.get("person_id") or p.user_id
        if person is not None:
            self._person(db, person, "worker")  # type: ignore[attr-defined]
        return self._add(db, "Hours recorded", "add_labour", "", record_id=rec["id"], person_id=person, outside=outside, worked_on=data["worked_on"], hours=data["hours"],
                         note=opt(data, "note"), user_id=p.user_id)

    def _work_check(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "maintenance.perform")
        remark = opt(data, "remark")
        if data["result"] != "ok" and len(remark or "") < 3:
            raise self._bad("remark", "Say what was not in order, or why it does not apply.", "remark_needed")
        return self._add(db, "Checklist item answered", "answer_check", "Choose an item of this checklist.", child_id=data["child_id"], record_id=rec["id"], result=data["result"],
                         remark=remark, user_id=p.user_id)

    def _work_check_rest(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "maintenance.perform")
        db.set_reason("The rest of the checklist found in order")
        n = db.scalar("answer_rest", record_id=rec["id"], user_id=p.user_id)
        db.set_reason(None)
        return {"answered": n}

    # ---- places and intervals of points and stations -------------------------------------------------------------------------------
    def _point_place(self, db, state, rec, data, pending):
        require(state.principal, "em.manage")
        asset = self._asset(db, data["asset_number"])["id"] if opt(data, "asset_number") else None
        return self._step(db, "set_point_place", self._text(data, "reason", "The reason"), record_id=rec["id"], row_version=self._version(rec, data), asset_id=asset,
                          area_id=data.get("area_id"))

    def _station_plan(self, db, state, rec, data, pending):
        require(state.principal, "em.manage")
        return self._step(db, "set_station_plan", self._text(data, "reason", "The reason"), record_id=rec["id"], row_version=self._version(rec, data), check_days=data.get("check_days"),
                          area_id=data.get("area_id"))

    # ---- what belongs to a record --------------------------------------------------------------------------------------------------------
    def _is_on(self, db: Db, code: str) -> bool:
        return bool(db.scalar("module_enabled", code=code))

    def eng_children(self, db: Db, p: Principal, kind: str, rec: dict) -> dict[str, list]:
        """Everything about the asset or work order that other modules hold is shown only to people who may read it there."""
        rid = rec["id"]
        if kind == "areas":
            return {"inside": db.all("area_inside", record_id=rid), "assets": db.all("area_assets", record_id=rid), "points": db.all("area_points", record_id=rid),
                    "documents": self.documents(db, p, rid)}
        if kind == "standards":
            return {"certificates": db.all("standard_certificates", record_id=rid), "used": db.all("standard_used", record_id=rid)}
        if kind == "impacts":
            show = self._is_on(db, "production") and can(p, "production.read")
            return {"batches_made": db.all("batches_between", date_from=rec["affected_from"], date_to=rec["event_on"]) if show else []}
        if kind == "permits":
            return {"isolations": [{**i, "seq": n} for n, i in enumerate(rec["isolations"], start=1)]}
        if kind == "qualifications":
            return {"tests": db.all("qualification_tests", record_id=rid)}
        if kind == "work_orders":
            stock = self._is_on(db, "warehouse") and can(p, "stock.read")
            return {"checks": db.all("work_checks", record_id=rid), "labour": db.all("work_labour", record_id=rid), "permits": db.all("work_permits", record_id=rid),
                    "material": db.all("work_material", number=rec["number"]) if stock else [],
                    "spares": db.all("asset_parts", record_id=rec["asset_id"]) if stock else []}
        if kind == "assets":
            return {"components": db.all("asset_components", record_id=rid), "monitoring": db.all("asset_points", record_id=rid), "impacts": db.all("asset_impacts", record_id=rid),
                    "requirements": db.all("asset_requirements", record_id=rid), "cleaning_plans": db.all("asset_cleaning_plans", record_id=rid),
                    "parts": db.all("asset_parts", record_id=rid) if self._is_on(db, "warehouse") and can(p, "stock.read") else [],
                    "quality": db.all("asset_quality", record_id=rid, number=rec["number"]) if self._is_on(db, "quality") and can(p, "quality.read") else [],
                    "documents": self.documents(db, p, rid)}
        return {}

    # ---- Waiting for you --------------------------------------------------------------------------------------------------------------------
    def eng_tasks(self, db: Db, p: Principal) -> dict[str, list[dict]]:
        out: dict[str, list[dict]] = {}
        if can(p, "maintenance.plan"):
            out["work_to_plan"] = [r for r in db.all("list_work_orders", open_only=True, search=None) if r["stage"] == "to_plan"]
        if can(p, "permit.issue"):
            permits = [r for r in db.all("list_permits", open_only=True, search=None) if r["requested_by"] != p.user_id]
            out["permits_to_issue"] = [r for r in permits if r["status"] == "requested"]
            out["permits_to_close"] = [r for r in permits if r["overdue"]]
        if can(p, "qualification.manage") or can(p, "qualification.approve"):
            impacts = db.all("list_impacts", open_only=True, search=None)
            if can(p, "qualification.manage"):
                out["impacts_to_assess"] = [r for r in impacts if r["status"] == "open"]
            if can(p, "qualification.approve"):
                out["impacts_to_close"] = [r for r in impacts if r["status"] == "assessed" and r["assessed_by"] != p.user_id]
        if can(p, "cleaning.record"):
            out["cleanings_due"] = db.all("cleanings_due")
        if can(p, "em.record"):
            out["pest_checks_due"] = db.all("pest_checks_due")
        if can(p, "calibration.review"):
            out["standards_expiring"] = db.all("standards_expiring")
        return out

