"""Production, third part (mixed into ProductionService): production orders, the plan, and what happens on a batch between its steps.

  orders    what is to be made and by when; approved by someone other than the author; batches hang on it; closed when they are decided.
  plan      days, line and person of a batch; moved with a reason, the first plan kept.
  hold      stops a batch; lifted by someone else.
  dispense  one line a lot, gross and tare or net; the step takes the sum. The lot is issued from the warehouse at once.
  reading   in-process control: the units measured, their mean, and what was done when it is outside the limits.
  correct   a wrong entry of a recorded value: asked for with a reason, decided with a signature by someone else, the original kept.
  reconcile issued = used + sampled + returned + destroyed, the difference against the limit of the master record.
  review    of the completed record, for production, before QA decides.
"""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from typing import Any

from app.db.base import Db
from app.domain.errors import Conflict, SegregationOfDuties
from app.domain.policy import Principal, can, require

PRIORITIES = ("low", "normal", "high", "urgent")


def numbers(values: Any) -> str:
    return "{" + ",".join(str(v) for v in values) + "}"


class FloorMixin:
    # provided by RecordsBase and ProductionService
    _number: Any
    _sign: Any
    _step: Any
    _text: Any
    _version: Any
    _bad: Any
    _batch_step: Any
    _issue: Any

    def floor_setup(self) -> dict:
        return {
            ("orders", "approve"): self._order_approve, ("orders", "change"): self._order_change, ("orders", "close"): self._order_close, ("orders", "cancel"): self._order_cancel,
            ("batches", "plan"): self._batch_plan, ("batches", "hold"): self._batch_hold, ("batches", "lift_hold"): self._batch_lift_hold,
            ("batches", "dispense"): self._batch_dispense, ("batches", "reading"): self._batch_reading,
            ("batches", "correct_step"): self._batch_correct, ("batches", "decide_correction"): self._batch_decide_correction,
            ("batches", "reconcile"): self._batch_reconcile, ("batches", "verify_reconciliation"): self._batch_verify_reconciliation,
            ("batches", "review"): self._batch_review,
        }

    # ---- shared checks ---------------------------------------------------------------------------------
    def _deviation(self, db: Db, data: dict, key: str = "deviation_ref") -> str | None:
        """A deviation number as typed; with the quality module on, one that exists."""
        number = (data.get(key) or "").strip().upper() or None
        if number and db.scalar("module_enabled", code="quality") and db.scalar("deviation_status", number=number) is None:
            raise self._bad(key, f"There is no deviation {number}. Report it first, then give its number.", "deviation_unknown")
        return number

    def _asset(self, db: Db, asset_id: Any, key: str = "asset_id") -> Any:
        """Equipment of the engineering register that may be used today. Whether it is fit is engineering's rule, not repeated here."""
        if asset_id is None:
            return None
        asset = db.one("usable_asset", asset_id=asset_id)
        if asset is None:
            raise self._bad(key, "Choose equipment of the engineering register.")
        if not asset["fit"]:
            raise Conflict(f"{asset['number']} {asset['name']} is not fit for use: see its calibration, qualification and open breakdowns.", code="equipment_not_fit")
        return asset["id"]

    # ---- production orders ------------------------------------------------------------------------------------
    def _create_order(self, db: Db, p: Principal, data: dict) -> dict:
        mbr = db.one("approved_mbr", code=data["mbr_code"].strip().upper())
        if mbr is None:
            raise self._bad("mbr_code", "No approved master record has this code.")
        db.set_reason("Production order written")
        out = db.must("create_order", number=self._number(db, "orders"), mbr_code=mbr["code"], product=mbr["product"], quantity=data["quantity"], unit=mbr["unit"],
                      due_on=data["due_on"], priority=data["priority"], reference=(data.get("reference") or "").strip(), user_id=p.user_id)
        db.set_reason(None)
        return out

    def _order_step(self, db: Db, rec: dict, data: dict, user_id: Any, status: str, why: str, note: str | None = None) -> dict:
        return self._step(db, "step_order", why, record_id=rec["id"], row_version=self._version(rec, data), status=status, user_id=user_id, note=note)

    def _order_approve(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "plan.approve")
        if rec["created_by"] == p.user_id:
            raise SegregationOfDuties("A production order is approved by someone other than its author.")
        if rec["status"] != "draft":
            raise Conflict("The order is not waiting for approval.", code="record_locked")
        return self._order_step(db, rec, data, p.user_id, "approved", "Production order approved")

    def _order_change(self, db, state, rec, data, pending):
        require(state.principal, "plan.manage")
        return self._step(db, "change_order", self._text(data, "reason", "The reason"), record_id=rec["id"], row_version=self._version(rec, data), due_on=data["due_on"],
                          priority=data["priority"], reference=(data.get("reference") or "").strip())

    def _order_close(self, db, state, rec, data, pending):
        require(state.principal, "plan.manage")
        if [b for b in db.all("order_batches", record_id=rec["id"]) if b["status"] not in ("released", "rejected")]:
            raise Conflict("Every batch of the order is released or rejected first.", code="batches_open")
        return self._order_step(db, rec, data, state.principal.user_id, "closed", "Production order closed", self._text(data, "note", "What was made against the order"))

    def _order_cancel(self, db, state, rec, data, pending):
        require(state.principal, "plan.manage")
        reason = self._text(data, "reason", "The reason")
        return self._order_step(db, rec, data, state.principal.user_id, "cancelled", f"Production order cancelled: {reason}", reason)

    # ---- plan, hold ---------------------------------------------------------------------------------------------------
    def _plan(self, db: Db, data: dict) -> dict:
        start, end = data.get("planned_start"), data.get("planned_end")
        if (start is None) != (end is None):
            raise self._bad("planned_end" if end is None else "planned_start", "Give both the first and the last day.")
        if start and end < start:
            raise self._bad("planned_end", "The last day is not before the first day.")
        line = data.get("line_id")
        if line is not None and db.one("usable_asset", asset_id=line) is None:
            raise self._bad("line_id", "Choose a line of the engineering register.")
        if data.get("assigned_to") is not None and db.one("active_user", user_id=data["assigned_to"]) is None:
            raise self._bad("assigned_to", "Choose an active person.")
        return {"planned_start": start, "planned_end": end, "line_id": line, "assigned_to": data.get("assigned_to")}

    def _batch_plan(self, db, state, rec, data, pending):
        require(state.principal, "plan.manage")
        plan = self._plan(db, data)
        reason = (data.get("reason") or "").strip() or None
        if rec["planned_start"] is not None:
            if plan["planned_start"] is None:
                raise self._bad("planned_start", "A planned batch is moved, not taken out of the plan.")
            if not reason:
                raise self._bad("reason", "Say why the plan changes.")
        out = self._step(db, "plan_batch", f"Batch planned: {reason}" if reason else "Batch planned", record_id=rec["id"], row_version=self._version(rec, data), reason=reason, **plan)
        clash = self._conflicts(db, {**rec, **plan})
        return {**out, "conflicts": [c["number"] for c in clash]}

    @staticmethod
    def _conflicts(db: Db, rec: dict) -> list[dict]:
        if rec["line_id"] is None or rec["planned_start"] is None or rec["status"] not in ("planned", "in_progress"):
            return []
        return db.all("line_conflicts", record_id=rec["id"], line_id=rec["line_id"], planned_start=rec["planned_start"], planned_end=rec["planned_end"])

    def _batch_hold(self, db, state, rec, data, pending):
        p = state.principal
        if not (can(p, "batch.verify") or can(p, "batch.release")):
            require(p, "batch.verify")
        if rec["status"] in ("released", "rejected") or rec["hold_reason"]:
            raise Conflict("The batch is decided or on hold already.", code="record_locked")
        reason = self._text(data, "reason", "The reason", 5)
        return self._step(db, "hold_batch", f"Batch put on hold: {reason}", record_id=rec["id"], row_version=self._version(rec, data), user_id=p.user_id, reason=reason)

    def _batch_lift_hold(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "batch.release")
        if rec["held_by"] == p.user_id:
            raise SegregationOfDuties("A hold is lifted by someone other than the person who set it.")
        reason = self._text(data, "reason", "Why work may go on", 5)
        return self._step(db, "lift_hold", f"Hold lifted: {reason}", record_id=rec["id"], row_version=self._version(rec, data))

    @staticmethod
    def not_held(rec: dict) -> None:
        if rec.get("hold_reason"):
            raise Conflict(f"The batch is on hold: {rec['hold_reason']}", code="batch_on_hold")

    # ---- weighing, readings ------------------------------------------------------------------------------------------------
    def _open_step(self, db: Db, rec: dict, data: dict, kind: str) -> dict:
        if rec["status"] != "in_progress":
            raise Conflict("Steps are recorded while the batch is in progress.", code="batch_not_started")
        self.not_held(rec)
        s = self._batch_step(db, rec, data)
        if s["status"] != "pending" or (kind == "material") != (s["kind"] == "material"):
            raise Conflict("The step is recorded already, or asks for something else.", code="record_locked")
        return s

    def _batch_dispense(self, db, state, rec, data, pending):
        """One lot for a dispensing step. The step itself is recorded when every lot is weighed."""
        require(state.principal, "batch.execute")
        s = self._open_step(db, rec, data, "material")
        return self.weigh(db, state.principal, rec, s, data)

    def weigh(self, db: Db, p: Principal, rec: dict, s: dict, data: dict) -> dict:
        lot_number = (data.get("lot_number") or "").strip().upper()
        if not lot_number:
            raise self._bad("lot_number", "Enter the lot dispensed.")
        gross, tare, quantity = data.get("gross"), data.get("tare"), data.get("quantity")
        if (gross is None) != (tare is None):
            raise self._bad("tare" if tare is None else "gross", "Give both the gross and the tare weight, or the net quantity.")
        if gross is not None:
            if gross <= tare:
                raise self._bad("gross", "The gross weight is more than the tare.", "bad_weight")
            if quantity is not None and Decimal(str(quantity)) != Decimal(str(gross)) - Decimal(str(tare)):
                raise self._bad("quantity", "Gross less tare is another quantity. Leave the net quantity empty; it is worked out.", "bad_weight")
            quantity = Decimal(str(gross)) - Decimal(str(tare))
        if quantity is None or Decimal(str(quantity)) <= 0:
            raise self._bad("quantity", "Enter the quantity, or gross and tare.")
        asset = self._asset(db, data.get("asset_id"))
        db.set_reason(f"Dispensed for batch {rec['number']} step {s['seq']}")
        out = db.must("add_dispensing", record_id=rec["id"], child_id=s["id"], lot_number=lot_number, gross=gross, tare=tare, quantity=quantity, asset_id=asset, user_id=p.user_id)
        db.set_reason(None)
        self._issue(db, p, rec, s, lot_number, Decimal(str(quantity)))
        return out

    def _batch_reading(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "batch.execute")
        s = self._open_step(db, rec, data, "value")
        if s["readings"] is None:
            raise Conflict("This step takes one value, not readings.", code="record_locked")
        units = data.get("units") or []
        if not units:
            raise self._bad("units", "Enter each unit measured.")
        mean = sum(Decimal(str(u)) for u in units) / len(units)
        action = (data.get("action") or "").strip() or None
        within = (s["min_value"] is None or mean >= s["min_value"]) and (s["max_value"] is None or mean <= s["max_value"])
        if not within and len(action or "") < 5:
            raise self._bad("action", f"The mean, {mean:.4g}, is outside the limits: say what was adjusted or stopped.", "action_needed")
        db.set_reason(f"In-process reading, step {s['seq']}")
        out = db.must("add_reading", record_id=rec["id"], child_id=s["id"], units=numbers(units), action=action, asset_id=self._asset(db, data.get("asset_id")), user_id=p.user_id)
        db.set_reason(None)
        return out

    # ---- corrections --------------------------------------------------------------------------------------------------------------
    def _batch_correct(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "batch.execute")
        self.not_held(rec)
        s = self._batch_step(db, rec, data)
        if rec["status"] not in ("in_progress", "completed") or s["status"] == "pending" or rec["reviewed_by"]:
            raise Conflict("A recorded value is corrected before the batch record is reviewed.", code="record_locked")
        if s["kind"] != "value" or s["readings"] is not None:
            raise Conflict("Only a single recorded value is corrected this way. Report a deviation for a dispensed quantity or a reading.", code="not_correctable")
        new = data.get("new_value")
        if new is None or Decimal(str(new)) == s["value"]:
            raise self._bad("new_value", "Enter the right value.")
        deviation = self._deviation(db, data)
        within = (s["min_value"] is None or new >= s["min_value"]) and (s["max_value"] is None or new <= s["max_value"])
        if not within and not (deviation or s["deviation_ref"]):
            raise self._bad("deviation_ref", "The right value is outside its limits: report a deviation and give its number.", "deviation_needed")
        db.set_reason(f"Correction of step {s['seq']} asked for")
        out = db.must("request_step_correction", record_id=rec["id"], child_id=s["id"], old_value=s["value"], new_value=new, reason=self._text(data, "reason", "The reason", 5),
                      deviation_ref=deviation, user_id=p.user_id)
        db.set_reason(None)
        return out

    def _batch_decide_correction(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "batch.verify")
        c = db.one("get_step_correction", record_id=rec["id"], child_id=data["child_id"])
        if c is None or c["status"] != "requested":
            raise Conflict("The correction is decided already.", code="record_locked")
        if c["requested_by"] == p.user_id:
            raise SegregationOfDuties("A correction is decided by someone other than the person who asked for it.")
        approve = bool(data["approve"])
        sig = self._sign(db, state, "prod.step_correction", c["id"], c["row_version"], "verified" if approve else "rejected",
                         {"batch": rec["number"], "old_value": str(c["old_value"]), "new_value": str(c["new_value"]), "reason": c["reason"], "decision": "approved" if approve else "refused"},
                         None, data, pending)
        if sig is None:
            return None
        return self._step(db, "decide_step_correction", f"Correction approved: {c['reason']}" if approve else "Correction refused", child_id=c["id"], row_version=c["row_version"],
                          status="approved" if approve else "refused", user_id=p.user_id, signature_id=sig["id"])

    # ---- reconciliation -------------------------------------------------------------------------------------------------------------------
    def _batch_reconcile(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "batch.execute")
        if rec["status"] != "in_progress":
            raise Conflict("Items are reconciled while the batch is in progress.", code="batch_not_started")
        self.not_held(rec)
        item = data["item"].strip()
        wanted = next((r for r in rec["reconcile"] if r["item"].lower() == item.lower()), None)
        parts = {k: Decimal(str(data.get(k) or 0)) for k in ("used", "sampled", "returned", "destroyed")}
        issued = Decimal(str(data["issued"]))
        diff = issued - sum(parts.values())
        deviation = self._deviation(db, data)
        limit = wanted.get("limit_pct") if wanted else None
        if limit is not None and abs(diff * 100 / issued) > Decimal(str(limit)) and not deviation:
            raise self._bad("deviation_ref", f"The difference is {diff:g} ({diff * 100 / issued:.2f} %), above the limit of {limit:g} %: report a deviation and give its number.", "deviation_needed")
        db.set_reason(f"{item} reconciled")
        db.all("replace_reconciliation", record_id=rec["id"], item=item)
        out = db.must("add_reconciliation", record_id=rec["id"], item=item, unit=wanted["unit"] if wanted else self._text(data, "unit", "The unit", 1), issued=issued, deviation_ref=deviation,
                      user_id=p.user_id, **parts)
        db.set_reason(None)
        return out

    def _batch_verify_reconciliation(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "batch.verify")
        r = db.one("get_reconciliation", record_id=rec["id"], child_id=data["child_id"])
        if r is None or r["status"] != "recorded":
            raise Conflict("The reconciliation is verified or replaced already.", code="record_locked")
        if r["recorded_by"] == p.user_id:
            raise SegregationOfDuties("A reconciliation is verified by a second person.")
        sig = self._sign(db, state, "prod.reconciliation", r["id"], r["row_version"], "verified",
                         {"batch": rec["number"], "item": r["item"], "issued": str(r["issued"]), "difference": str(r["difference"])}, None, data, pending)
        if sig is None:
            return None
        return self._step(db, "verify_reconciliation", f"Reconciliation of {r['item']} verified", child_id=r["id"], row_version=r["row_version"], user_id=p.user_id, signature_id=sig["id"])

    # ---- production review ----------------------------------------------------------------------------------------------------------------------
    def _batch_review(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "batch.review")
        if rec["status"] != "completed" or rec["reviewed_by"]:
            raise Conflict("Only a completed record that is not reviewed yet is reviewed.", code="record_locked")
        self.not_held(rec)
        if rec["completed_by"] == p.user_id:
            raise SegregationOfDuties("The record is reviewed by someone other than the person who completed it.")
        if any(c["status"] == "requested" for c in db.all("batch_corrections", record_id=rec["id"])):
            raise Conflict("Decide every correction first.", code="corrections_open")
        self._version(rec, data)
        note = self._text(data, "review_note", "What was reviewed")
        sig = self._sign(db, state, "prod.batch", rec["id"], rec["row_version"], "reviewed",
                         {"number": rec["number"], "product": rec["product"], "yield": str(rec["yield_qty"]), "deviations": rec["deviations"], "note": note}, note, data, pending)
        if sig is None:
            return None
        return self._step(db, "review_batch", "Batch record reviewed by production", record_id=rec["id"], row_version=rec["row_version"], user_id=p.user_id, review_note=note, signature_id=sig["id"])

    # ---- what stands in the way ------------------------------------------------------------------------------------------------------------------------
    def release_checks(self, db: Db, rec: dict) -> list[dict]:
        """Everything a release waits for, each settled or not. The database checks the same again."""
        steps = db.all("batch_steps", record_id=rec["id"])
        samples = db.all("samples_of_source", source_kind="batch", source_ref=rec["number"])
        open_records = db.all("batch_open_investigations", number=rec["number"])
        out: list[dict] = []

        def check(name: str, ok: bool, detail: str, code: str) -> None:
            out.append({"id": code, "check": name, "ok": ok, "detail": detail, "code": code})

        left = [s for s in steps if s["status"] == "pending" or (s["critical"] and s["status"] != "verified")]
        check("Every step done and critical steps verified", not left, f"{len(left)} of {len(steps)} still open" if left else f"{len(steps)} steps", "steps_open")
        waiting = [c for c in db.all("batch_corrections", record_id=rec["id"]) if c["status"] == "requested"]
        check("Corrections decided", not waiting, f"{len(waiting)} waiting" if waiting else "none waiting", "corrections_open")
        if rec["reconcile"]:
            done = {r["item"].lower() for r in db.all("batch_reconciliations", record_id=rec["id"]) if r["status"] == "verified"}
            missing = [r["item"] for r in rec["reconcile"] if r["item"].lower() not in done]
            check("Items reconciled and verified", not missing, ", ".join(missing) or "all", "reconciliation_open")
        check("Batch completed with its yield", rec["yield_qty"] is not None, "" if rec["yield_qty"] is None else f"{rec['yield_pct']:g} % of the planned quantity", "not_completed")
        if db.scalar("module_enabled", code="quality"):
            named = sorted(set(rec["deviations"] or []) | {s["deviation_ref"] for s in steps if s["deviation_ref"]})
            open_devs = [d for d in named if db.scalar("deviation_status", number=d) != "closed"]
            check("Deviations closed", not open_devs, ", ".join(open_devs) or (", ".join(named) if named else "none named"), "deviations_open")
        approved = [s for s in samples if s["status"] == "approved" and (rec["spec_code"] is None or s["spec_code"] == rec["spec_code"])]
        rest = [s["number"] for s in samples if s["status"] != "approved"]
        wanted = f"tested to {rec['spec_code']}" if rec["spec_code"] else "approved"
        check("QC sample approved", bool(approved) and not rest, f"not approved: {', '.join(rest)}" if rest else ", ".join(s["number"] for s in approved) or f"no sample {wanted} yet", "qc_needed")
        check("OOS and out-of-trend records closed", not open_records, ", ".join(r["number"] for r in open_records) or "none open", "investigations_open")
        db.run("ensure_production_setting")
        if db.must("production_setting")["require_production_review"]:
            check("Reviewed by production", rec["reviewed_by"] is not None, rec["reviewed_by_name"] or "waiting", "review_needed")
        if rec["source_batch_id"]:
            check("Bulk batch released", rec["source_status"] == "released", f"{rec['source_number']} {rec['source_status'].replace('_', ' ')}", "bulk_not_ready")
        if rec["hold_reason"]:
            check("Not on hold", False, rec["hold_reason"], "batch_on_hold")
        return out

    def start_checks(self, db: Db, rec: dict, materials: list[dict]) -> list[dict]:
        """What to look at before a planned batch starts. Only an unfit line or a replaced master record stops the start."""
        out = []

        def check(code: str, name: str, ok: bool | None, detail: str) -> None:
            out.append({"id": code, "check": name, "ok": ok, "detail": detail, "code": code})

        check("mbr_not_approved", "Master record is the current version", rec["mbr_status"] == "approved", rec["mbr_number"] + ("" if rec["mbr_status"] == "approved" else " was replaced: start a new batch"))
        if rec["line_id"]:
            line = db.must("line_state", record_id=rec["id"], line_id=rec["line_id"])
            check("equipment_not_fit", "Line fit for use", line["fit"], f"{line['number']} {line['name']}")
            now = dt.datetime.now(dt.timezone.utc)
            clean = line["cleaning_status"] == "checked" and (line["clean_until"] is None or line["clean_until"] >= now)
            state = "no cleaning recorded" if line["cleaning_status"] is None else "clean" if clean else "clean time over" if line["cleaning_status"] == "checked" else line["cleaning_status"]
            check("line_clean", "Line cleaned and checked", clean or None, state + (f"; last product {line['previous_product']}" if line["previous_product"] else ""))
            clash = self._conflicts(db, rec)
            check("line_busy", "Line free on the planned days", not clash or None, ", ".join(f"{c['number']} {c['planned_start']} to {c['planned_end']}" for c in clash) or "free")
        else:
            check("line_busy", "Line chosen", None, "no line in the plan")
        if materials:
            short = [m["material_code"] for m in materials if m["short"]]
            check("materials", "Released material in stock", not short or None, f"short: {', '.join(short)}" if short else f"{len(materials)} materials")
        return out

    def batch_materials(self, db: Db, rec: dict) -> list[dict]:
        if not db.scalar("module_enabled", code="warehouse"):
            return []
        rows = db.all("batch_materials", record_id=rec["id"])
        for r in rows:
            still = max(Decimal(str(r["needed"] or 0)) - Decimal(str(r["dispensed"] or 0)), Decimal(0))
            r["short"] = rec["status"] in ("planned", "in_progress") and still > Decimal(str(r["available"])) + Decimal(str(r["reserved"]))
        return rows

    def floor_children(self, db: Db, rec: dict) -> dict[str, list]:
        materials = self.batch_materials(db, rec)
        checks = self.start_checks(db, rec, materials) if rec["status"] == "planned" else [] if rec["status"] in ("released", "rejected") else self.release_checks(db, rec)
        return {"checks": checks, "materials": materials, "dispensings": db.all("batch_dispensings", record_id=rec["id"]), "readings": db.all("batch_readings", record_id=rec["id"]),
                "corrections": db.all("batch_corrections", record_id=rec["id"]), "reconciliations": db.all("batch_reconciliations", record_id=rec["id"]),
                "packed": db.all("batches_from_bulk", record_id=rec["id"]), "investigations": db.all("batch_open_investigations", number=rec["number"]),
                "files": db.all("attachments", subject="batch", record_id=rec["id"])}

    def floor_tasks(self, db: Db, p: Principal) -> dict[str, list[dict]]:
        out: dict[str, list[dict]] = {}
        if can(p, "plan.approve"):
            out["orders_to_approve"] = [r for r in db.all("list_orders", open_only=True, search=None) if r["status"] == "draft" and r["created_by"] != p.user_id]
        if can(p, "batch.execute"):
            out["my_batches"] = db.all("my_batches", user_id=p.user_id)
        if can(p, "batch.verify"):
            out["clearances_to_verify"] = db.all("clearances_to_verify", user_id=p.user_id)
            out["steps_to_verify"] = db.all("steps_to_verify", user_id=p.user_id)
            out["step_corrections_open"] = db.all("step_corrections_open", user_id=p.user_id)
            out["reconciliations_to_verify"] = db.all("reconciliations_to_verify", user_id=p.user_id)
        if can(p, "batch.review"):
            out["batches_to_review"] = [r for r in db.all("list_batches", open_only=True, search=None) if r["status"] == "completed" and not r["reviewed_by"] and r["completed_by"] != p.user_id]
        return out



