"""Production and QC laboratory, first part.

  mbrs     master batch records: steps (check, value with limits, material
           with quantity, critical or not); approved by someone other than the
           author; a new version retires the previous one.
  batches  made from the approved master record: line clearance by one person,
           verified with a signature by another -> steps in order by the person
           who did them (a dispensing step issues the lot from the warehouse
           when that module is on) -> critical steps verified -> completed with
           the yield -> released or rejected by QA who took no part, with a
           signature, only with its deviations closed and an approved QC sample.
  specs    specifications (tests with limits or expected text), approved versions.
  samples  results are checked against the specification by the database; a
           result out of specification opens an OOS investigation at once ->
           submitted -> reviewed with a signature by someone who entered none.
  oos      phase I (laboratory) -> phase II when no assignable cause -> outcome
           (invalidated, so the test is repeated; or confirmed, with a deviation)
           -> approved by QA, not the investigator or the analyst.

Production orders, the plan, weighing, readings, corrections and reconciliation are in production_floor.py, receipt, assignment and
reagents in laboratory_bench.py, figures, reports and prints in production_insight.py.
"""

from __future__ import annotations

import datetime as dt
import json
import re
from decimal import Decimal
from typing import Any

from app.db.base import Db
from app.domain.errors import Conflict, Invalid, SegregationOfDuties
from app.domain.policy import Principal, can, require

from .common import require_module
from .laboratory import LaboratoryMixin
from .laboratory_bench import INPUTS, SAMPLE_OF, BenchMixin
from .production_floor import FloorMixin
from .production_insight import DOCUMENTED, ProductionInsightMixin
from .records_base import RecordsBase

CODE = re.compile(r"[A-Z0-9][A-Z0-9-]{1,29}")


def _steps(raw: list[dict]) -> list[dict]:
    out = []
    for i, s in enumerate(raw, start=1):
        kind = s.get("kind")
        if kind not in ("check", "value", "material") or len((s.get("instruction") or "").strip()) < 3:
            raise Invalid(f"Step {i}: give the instruction and its kind.", code="bad_steps")
        step = {"seq": i, "instruction": s["instruction"].strip(), "kind": kind, "critical": bool(s.get("critical"))}
        if kind in ("value", "material"):
            step["unit"] = (s.get("unit") or "").strip()
            for k in ("min", "max", "qty"):
                if s.get(k) not in (None, ""):
                    step[k] = float(s[k])
            if "min" in step and "max" in step and step["min"] > step["max"]:
                raise Invalid(f"Step {i}: the lower limit is above the upper limit.", code="bad_steps")
        if kind == "material":
            if not s.get("material_code"):
                raise Invalid(f"Step {i}: name the material to dispense.", code="bad_steps")
            step["material_code"] = s["material_code"].strip().upper()
            step["critical"] = True  # dispensing is always checked by a second person
            if s.get("tolerance") not in (None, ""):
                if "qty" not in step or not 0 < float(s["tolerance"]) <= 50:
                    raise Invalid(f"Step {i}: a tolerance is a percentage up to 50 of a given quantity.", code="bad_steps")
                step["tolerance"] = float(s["tolerance"])
        for k in ("stage", "equipment"):
            if (s.get(k) or "").strip():
                step[k] = s[k].strip()
        if s.get("readings"):
            if kind != "value" or not ("min" in step or "max" in step):
                raise Invalid(f"Step {i}: readings are taken of a value with limits.", code="bad_steps")
            step["readings"] = int(s["readings"])
            if s.get("every_minutes"):
                step["every_minutes"] = int(s["every_minutes"])
        out.append(step)
    if not out:
        raise Invalid("A master record has at least one step.", code="bad_steps")
    return out


def _tests(raw: list[dict]) -> list[dict]:
    out, keys = [], set()
    for i, t in enumerate(raw, start=1):
        name = (t.get("name") or "").strip()
        key = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:30]
        if len(name) < 2 or not key or key in keys:
            raise Invalid(f"Test {i}: give each test its own name.", code="bad_tests")
        keys.add(key)
        test = {"key": key, "name": name, "method": (t.get("method") or "").strip(), "unit": (t.get("unit") or "").strip()}
        for k in ("min", "max"):
            if t.get(k) not in (None, ""):
                test[k] = float(t[k])
        if t.get("expected"):
            test["expected"] = str(t["expected"]).strip()
        if not any(k in test for k in ("min", "max", "expected")):
            raise Invalid(f"Test {i}: give limits or the expected result.", code="bad_tests")
        numeric = "min" in test or "max" in test
        if t.get("calc"):
            if t["calc"] not in INPUTS or not numeric or t.get("replicates"):
                raise Invalid(f"Test {i}: a calculated test has limits, one of the known calculations and no replicates.", code="bad_tests")
            test["calc"] = t["calc"]
        if t.get("replicates"):
            if not numeric:
                raise Invalid(f"Test {i}: replicates are for a test with limits.", code="bad_tests")
            test["replicates"] = int(t["replicates"])
        if t.get("max_rsd") not in (None, ""):
            if int(t.get("replicates") or 0) < 2:
                raise Invalid(f"Test {i}: a limit on the relative standard deviation needs at least two replicates.", code="bad_tests")
            test["max_rsd"] = float(t["max_rsd"])
        if t.get("decimals") not in (None, ""):
            if not numeric:
                raise Invalid(f"Test {i}: decimals are for a test with limits.", code="bad_tests")
            test["decimals"] = int(t["decimals"])
        if t.get("instrument"):
            test["instrument"] = True
        out.append(test)
    if not out:
        raise Invalid("A specification has at least one test.", code="bad_tests")
    return out


class ProductionService(FloorMixin, BenchMixin, ProductionInsightMixin, LaboratoryMixin, RecordsBase):
    MODULE = "production"
    READ = "production.read"
    KINDS = {
        "mbrs": ("prod.mbr", "get_mbr", "list_mbrs", "prod.mbr", "MBR-{SEQ:4}"),
        "batches": ("prod.batch", "get_batch", "list_batches", "prod.batch", "B{YYYY}-{SEQ:4}"),
        "specs": ("lab.spec", "get_spec", "list_specs", "lab.spec", "SPEC-{SEQ:4}"),
        "samples": ("lab.sample", "get_sample", "list_samples", "lab.sample", "S-{YYYY}-{SEQ:5}"),
        "oos": ("lab.oos", "get_oos", "list_oos", "lab.oos", "OOS-{YYYY}-{SEQ:3}"),
        "orders": ("prod.production_order", "get_order", "list_orders", "prod.production_order", "MO-{YYYY}-{SEQ:4}"),
        "reagents": ("lab.reagent", "get_reagent", "list_reagents", "lab.reagent", "LR-{YYYY}-{SEQ:4}"),
        **LaboratoryMixin.LAB_KINDS,
    }
    CREATE_PERMISSION = {"mbrs": "mbr.author", "batches": "batch.execute", "specs": "spec.author", "samples": "sample.manage",
                         "orders": "plan.manage", "reagents": "reagent.manage", **LaboratoryMixin.LAB_CREATE}

    def setup(self) -> None:
        self._creators = {"mbrs": self._create_mbr, "batches": self._create_batch, "specs": self._create_spec,
                          "samples": self._create_sample, "methods": self._create_method, "studies": self._create_study,
                          "orders": self._create_order, "reagents": self._create_reagent}
        self._actions = {
            ("mbrs", "approve"): self._mbr_approve,
            ("batches", "clearance"): self._batch_clearance, ("batches", "verify_clearance"): self._batch_verify_clearance,
            ("batches", "record_step"): self._batch_record_step, ("batches", "verify_step"): self._batch_verify_step,
            ("batches", "complete"): self._batch_complete, ("batches", "release"): self._batch_release,
            ("specs", "approve"): self._spec_approve,
            ("samples", "enter_result"): self._sample_enter, ("samples", "submit"): self._sample_submit,
            ("samples", "return"): self._sample_return, ("samples", "review"): self._sample_review,
            ("oos", "phase1"): self._oos_phase1, ("oos", "phase2"): self._oos_phase2, ("oos", "approve"): self._oos_approve,
            ("oos", "return"): self._oos_return,
            **self.lab_setup(), **self.floor_setup(), **self.bench_setup(), **self.document_steps(),
        }

    def create(self, db: Db, p: Principal, kind: str, data: dict) -> dict:
        if kind == "batches" and can(p, "plan.manage") and not can(p, "batch.execute"):  # planned by the planner, executed by production
            require_module(db, self.MODULE)
            return self._create_batch(db, p, data)
        return super().create(db, p, kind, data)

    def get(self, db: Db, p: Principal, kind: str, record_id: Any) -> dict:
        out = super().get(db, p, kind, record_id)
        kids, rec = out["children"], out["record"]
        if kind in ("batches", "samples"):
            out["signatures"] = self.record_signatures(db, kind, rec["id"])
        if kind in DOCUMENTED:
            kids["documents"] = self.documents(db, p, rec["id"])
        elif kind == "batches":
            kids["documents"] = self.documents(db, p, rec["mbr_id"])
            if db.scalar("module_enabled", code="quality") and can(p, "quality.read"):
                kids["quality"] = db.all("lot_quality_records", refs='{"' + rec["number"] + '"}')
        elif kind == "samples":
            kids["documents"] = self.documents(db, p, rec["spec_id"])
        return out

    def children(self, db: Db, kind: str, rec: dict) -> dict[str, list]:
        if kind in self.LAB_KINDS:
            return self.lab_children(db, kind, rec)
        if kind == "mbrs":
            return {"steps": rec["steps"]}
        if kind == "specs":
            return {"tests": rec["tests"]}
        if kind == "batches":
            return {"steps": db.all("batch_steps", record_id=rec["id"]),
                    "samples": db.all("samples_of_source", source_kind="batch", source_ref=rec["number"]), **self.floor_children(db, rec)}
        if kind == "orders":
            return {"batches": db.all("order_batches", record_id=rec["id"])}
        if kind == "reagents":
            return {"results": [{**r, "row": i} for i, r in enumerate(db.all("reagent_results", record_id=rec["id"]))], "prepared": db.all("reagent_children", record_id=rec["id"]),
                    "files": db.all("attachments", subject="reagent", record_id=rec["id"])}
        if kind == "samples":
            names = {t["key"]: t for t in rec["tests"]}
            results = [{**r, "test_name": names.get(r["test_key"], {}).get("name", r["test_key"]),
                        "limits": self._limits(names.get(r["test_key"], {}))} for r in db.all("sample_results", record_id=rec["id"])]
            assigned = {a["test_key"]: a for a in db.all("sample_assignments", record_id=rec["id"])}
            return {"tests": [{**t, "id": t["key"], "limits": self._limits(t), "assigned_to": assigned.get(t["key"], {}).get("assigned_to"),
                               "assigned_to_name": assigned.get(t["key"], {}).get("assigned_to_name"), "test_due_on": assigned.get(t["key"], {}).get("due_on"),
                               "result": next((r for r in results if r["test_key"] == t["key"] and r["status"] == "valid"), None)}
                              for t in rec["tests"]], "results": results,
                    "corrections": [{**c, "test_name": names.get(c["test_key"], {}).get("name", c["test_key"])} for c in db.all("sample_corrections", record_id=rec["id"])],
                    "files": db.all("attachments", subject="sample", record_id=rec["id"])}
        return {}

    @staticmethod
    def _limits(t: dict) -> str:
        if "expected" in t:
            return str(t["expected"])
        unit = f" {t['unit']}" if t.get("unit") else ""
        if "min" in t and "max" in t:
            return f"{t['min']:g} to {t['max']:g}{unit}"
        return f"at least {t['min']:g}{unit}" if "min" in t else f"at most {t.get('max', 0):g}{unit}"

    # ---- master batch records -------------------------------------------------------------------
    def _create_mbr(self, db: Db, p: Principal, data: dict) -> dict:
        code = data["code"].strip().upper()
        if not CODE.fullmatch(code):
            raise self._bad("code", "2 to 30 capital letters, digits or hyphens.")
        steps = _steps(data["steps"])
        db.set_reason("Master batch record drafted")
        out = db.must("create_mbr", code=code, version=db.scalar("next_mbr_version", code=code), product=data["product"].strip(),
                      batch_size=data["batch_size"], unit=data["unit"].strip(), steps=json.dumps(steps), author_id=p.user_id, **self._mbr_rules(db, data))
        db.set_reason(None)
        return out

    def _mbr_rules(self, db: Db, data: dict) -> dict:
        """Yield limits, the specification that decides release, and what is reconciled. Each applies only when the master record gives it."""
        low, high = data.get("yield_min_pct"), data.get("yield_max_pct")
        if low is not None and high is not None and low > high:
            raise self._bad("yield_max_pct", "Not below the lower limit.")
        spec = (data.get("spec_code") or "").strip().upper() or None
        if spec and db.scalar("next_spec_version", code=spec) == 1:
            raise self._bad("spec_code", "No specification has this code.")
        items, seen = [], set()
        for i, r in enumerate(data.get("reconcile") or [], start=1):
            name = r["item"].strip()
            if name.lower() in seen:
                raise self._bad("reconcile", f"Item {i} is listed twice.")
            seen.add(name.lower())
            items.append({"item": name, "unit": r["unit"].strip(), **({"limit_pct": float(r["limit_pct"])} if r.get("limit_pct") is not None else {})})
        return {"kind": data.get("kind") or "manufacturing", "yield_min_pct": low, "yield_max_pct": high, "spec_code": spec, "reconcile": json.dumps(items)}

    def _mbr_approve(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "mbr.approve")
        if rec["author_id"] == p.user_id:
            raise SegregationOfDuties("A master record is approved by someone other than its author.")
        self._version(rec, data)
        sig = self._sign(db, state, "prod.mbr", rec["id"], rec["row_version"], "approved",
                         {"number": rec["number"], "product": rec["product"], "batch_size": str(rec["batch_size"]),
                          "steps": rec["steps"], "kind": rec["kind"], "yield_limits": [str(rec["yield_min_pct"]), str(rec["yield_max_pct"])], "spec": rec["spec_code"],
                          "reconcile": rec["reconcile"]}, None, data, pending)
        if sig is None:
            return None
        db.set_reason(f"Superseded by {rec['number']}")
        db.all("retire_mbr", code=rec["code"], record_id=rec["id"])
        db.set_reason(None)
        return self._step(db, "approve_mbr", "Master batch record approved", record_id=rec["id"], row_version=rec["row_version"],
                          user_id=p.user_id, signature_id=sig["id"])

    # ---- batches ----------------------------------------------------------------------------------
    def _create_batch(self, db: Db, p: Principal, data: dict) -> dict:
        mbr = db.one("approved_mbr", code=data["mbr_code"].strip().upper())
        if mbr is None:
            raise self._bad("mbr_code", "No approved master record has this code.")
        qty = data.get("planned_qty") or mbr["batch_size"]
        if data.get("order_id"):
            order = db.one("get_order", record_id=data["order_id"])
            if order is None or order["status"] != "approved" or order["mbr_code"] != mbr["code"]:
                raise self._bad("order_id", "Choose an approved order for this master record.", "order_not_approved")
        bulk = db.one("get_batch", record_id=data["source_batch_id"]) if data.get("source_batch_id") else None
        if (mbr["kind"] == "packaging") != (bulk is not None):
            raise self._bad("source_batch_id", "Name the bulk batch that is packed." if bulk is None else "Only a packaging batch packs a bulk batch.", "bulk_not_ready")
        if bulk is not None and (bulk["status"] not in ("completed", "released") or bulk["hold_reason"] or bulk["kind"] != "manufacturing"):
            raise self._bad("source_batch_id", "The bulk batch is completed first, and not on hold.", "bulk_not_ready")
        db.set_reason("Batch started from the approved master record")
        batch = db.must("create_batch", number=self._number(db, "batches"), mbr_id=mbr["id"], planned_qty=qty, created_by=p.user_id,
                        order_id=data.get("order_id"), source_batch_id=data.get("source_batch_id"), **self._plan(db, data))
        db.all("copy_batch_steps", batch_id=batch["id"])
        db.set_reason(None)
        return batch

    def _batch_clearance(self, db, state, rec, data, pending):
        require(state.principal, "batch.execute")
        return self._step(db, "record_clearance", "Line clearance recorded", record_id=rec["id"], row_version=self._version(rec, data),
                          user_id=state.principal.user_id,
                          clearance_note=self._text(data, "clearance_note", "What was checked on the line", 10))

    def _batch_verify_clearance(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "batch.verify")
        self.not_held(rec)
        if rec["clearance_by"] is None:
            raise Conflict("Record the line clearance first.", code="clearance_missing")
        if rec["clearance_by"] == p.user_id:
            raise SegregationOfDuties("Line clearance is verified by a second person.")
        if rec["mbr_status"] != "approved":
            raise Conflict(f"{rec['mbr_number']} was replaced since: start a new batch from the current version.", code="mbr_not_approved")
        self._asset(db, rec["line_id"], "line_id")
        self._version(rec, data)
        sig = self._sign(db, state, "prod.batch", rec["id"], rec["row_version"], "verified",
                         {"number": rec["number"], "clearance": rec["clearance_note"]}, None, data, pending)
        if sig is None:
            return None
        return self._step(db, "verify_clearance", "Line clearance verified; batch started", record_id=rec["id"],
                          row_version=rec["row_version"], user_id=p.user_id, signature_id=sig["id"])

    def _batch_step(self, db: Db, rec: dict, data: dict) -> dict:
        s = db.one("get_batch_step", record_id=rec["id"], child_id=data.get("child_id"))
        if s is None:
            raise self._bad("child_id", "The step was not found.")
        return s

    def _batch_record_step(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "batch.execute")
        if rec["status"] != "in_progress":
            raise Conflict("Steps are recorded while the batch is in progress.", code="batch_not_started")
        self.not_held(rec)
        s = self._batch_step(db, rec, data)
        value = data.get("value")
        lot_number = (data.get("lot_number") or "").strip().upper() or None
        within = True
        if s["kind"] == "check" and not data.get("confirmed"):
            raise self._bad("confirmed", "Confirm the step was done as written.")
        if s["kind"] == "value" and s["readings"] is not None:
            taken = [r for r in db.all("batch_readings", record_id=rec["id"]) if r["step_id"] == s["id"]]
            if len(taken) < s["readings"]:
                raise Conflict(f"{len(taken)} of {s['readings']} readings are taken.", code="readings_missing")
            within = all(r["within_limits"] for r in taken)
            value = round(sum(Decimal(str(r["mean"])) for r in taken) / len(taken), 6)
        elif s["kind"] == "material":
            weighed = [d for d in db.all("batch_dispensings", record_id=rec["id"]) if d["step_id"] == s["id"]]
            if lot_number or not weighed:  # one more lot, or the only one
                if value is None and data.get("gross") is None:
                    raise self._bad("value", "Enter the value.")
                weighed.append(self.weigh(db, p, rec, s, {**data, "quantity": value}))
            value, lot_number = sum(Decimal(str(d["quantity"])) for d in weighed), lot_number or weighed[0]["lot_number"]
        elif s["kind"] == "value" and value is None:
            raise self._bad("value", "Enter the value.")
        within = within and (s["kind"] == "check" or ((s["min_value"] is None or Decimal(str(value)) >= s["min_value"])
                                                      and (s["max_value"] is None or Decimal(str(value)) <= s["max_value"])))
        deviation = self._deviation(db, data)
        if not within and not deviation:
            raise self._bad("deviation_ref", "The value is outside its limits: report a deviation and give its number.",
                            "deviation_needed")
        asset = self._asset(db, data.get("asset_id"))
        if s["equipment"] and asset is None and db.scalar("module_enabled", code="engineering"):
            raise self._bad("asset_id", f"Name the {s['equipment'].lower()} used.", "equipment_needed")
        out = self._step(db, "record_step", f"Step {s['seq']} recorded", child_id=s["id"], row_version=data.get("row_version"),
                         user_id=p.user_id, value=value, lot_number=lot_number, asset_id=asset,
                         confirmed=True if s["kind"] == "check" else None, deviation_ref=deviation,
                         comment=(data.get("comment") or "").strip() or None)
        db.set_reason(f"Out-of-trend check of {rec['number']} step {s['seq']}")
        oot = self.process_trend_check(db, rec, s, value)
        db.set_reason(None)
        return {**out, "oot": oot}

    def _issue(self, db: Db, p: Principal, rec: dict, s: dict, lot_number: str, quantity: Decimal) -> None:
        """Takes a dispensed lot out of the warehouse, when that module is on. Only a released lot within its dates."""
        if not db.scalar("module_enabled", code="warehouse"):
            return
        lot = db.one("lot_by_number", number=lot_number)
        if lot is None or lot["material_code"] != s["material_code"]:
            raise self._bad("lot_number", f"No lot of {s['material_code']} has this number.")
        if lot["status"] != "released" or lot["expiry_date"] < dt.date.today():
            raise Conflict("Only a released lot within its expiry date is dispensed.", code="lot_not_released")
        if lot["retest_date"] is not None and lot["retest_date"] < dt.date.today():
            raise Conflict("The lot is past its retest date.", code="retest_due")
        self._dispense(db, p, rec, s, lot, quantity)

    def _dispense(self, db: Db, p: Principal, rec: dict, s: dict, lot: dict, quantity: Decimal) -> None:
        """Issues the lot. What was reserved for this batch is used first; the rest comes from stock nobody reserved."""
        db.set_reason(f"Dispensed for batch {rec['number']}")
        parts: list[tuple[Decimal, Any]] = []
        left = quantity
        for r in db.all("batch_reservations", number=rec["number"], lot_id=lot["id"]):
            take = min(left, Decimal(str(r["waiting"])))
            if take > 0:
                db.must("issue_reservation", child_id=r["id"], quantity=take)
                parts.append((take, r["line_id"]))
                left -= take
        if left > 0 or not parts:
            line = db.one("batch_requisition_line", number=rec["number"], material_id=lot["material_id"])
            parts.append((left, line["id"] if line else None))
        for part, line_id in parts:
            db.must("add_movement", lot_id=lot["id"], kind="issue", quantity=-part, location=None, reference=f"{rec['number']} step {s['seq']}", reason=None,
                    by_id=p.user_id, requisition_line_id=line_id)

    def _batch_verify_step(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "batch.verify")
        self.not_held(rec)
        s = self._batch_step(db, rec, data)
        if s["performed_by"] == p.user_id:
            raise SegregationOfDuties("A step is verified by someone other than the person who did it.")
        if s["status"] != "done":
            raise Conflict("Only a recorded step is verified.", code="record_locked")
        sig = self._sign(db, state, "prod.batch_step", s["id"], s["row_version"], "verified",
                         {"batch": rec["number"], "step": s["seq"], "instruction": s["instruction"], "value": str(s["value"]),
                          "lot": s["lot_number"], "equipment": str(s["asset_id"] or "")}, None, data, pending)
        if sig is None:
            return None
        return self._step(db, "verify_step", f"Step {s['seq']} verified", child_id=s["id"], row_version=s["row_version"],
                          user_id=p.user_id, signature_id=sig["id"])

    def _batch_complete(self, db, state, rec, data, pending):
        require(state.principal, "batch.execute")
        self.not_held(rec)
        steps = db.all("batch_steps", record_id=rec["id"])
        if [s for s in steps if s["status"] == "pending" or (s["critical"] and s["status"] != "verified")]:
            raise Conflict("Every step is done and every critical step verified first.", code="steps_open")
        if data.get("yield_qty") is None or Decimal(str(data["yield_qty"])) < 0:
            raise self._bad("yield_qty", "Enter the yield.")
        for c in self.release_checks(db, rec):
            if c["code"] in ("corrections_open", "reconciliation_open") and not c["ok"]:
                raise Conflict(f"{c['check']}: {c['detail']}.", code=c["code"])
        percent = Decimal(str(data["yield_qty"])) * 100 / rec["planned_qty"]
        low, high = rec["yield_min_pct"], rec["yield_max_pct"]
        yield_deviation = self._deviation(db, data, "yield_deviation")
        if ((low is not None and percent < low) or (high is not None and percent > high)) and not yield_deviation:
            raise self._bad("yield_deviation", f"The yield is {percent:.2f} % of the planned quantity, outside its limits: report a deviation and give its number.", "deviation_needed")
        for d in data.get("deviations") or []:
            self._deviation(db, {"deviations": d}, "deviations")
        deviations = sorted({d.strip().upper() for d in data.get("deviations") or [] if d.strip()}
                            | {s["deviation_ref"] for s in steps if s["deviation_ref"]} | ({yield_deviation} if yield_deviation else set())
                            | {r["deviation_ref"] for r in db.all("batch_reconciliations", record_id=rec["id"]) if r["deviation_ref"] and r["status"] != "replaced"})
        return self._step(db, "complete_batch", "Batch completed", record_id=rec["id"], row_version=self._version(rec, data),
                          user_id=state.principal.user_id, yield_qty=data["yield_qty"], yield_deviation=yield_deviation,
                          deviations="{" + ",".join(f'"{d}"' for d in deviations) + "}")

    def _batch_release(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "batch.release")
        steps = db.all("batch_steps", record_id=rec["id"])
        if p.user_id in {rec["completed_by"], *[s["performed_by"] for s in steps], *[s["verified_by"] for s in steps]}:
            raise SegregationOfDuties("A batch is certified by QA who took no part in making it.")
        if rec["reviewed_by"] == p.user_id:
            raise SegregationOfDuties("QA certifies the batch, not its production reviewer.")
        release = bool(data.get("release"))
        note = self._text(data, "release_note", "The basis of the decision", 5)
        if release:
            for c in self.release_checks(db, rec):
                if not c["ok"]:
                    raise Conflict(f"{c['check']}: {c['detail']}.", code=c["code"])
        self._version(rec, data)
        sig = self._sign(db, state, "prod.batch", rec["id"], rec["row_version"], "released" if release else "rejected",
                         {"number": rec["number"], "product": rec["product"], "yield": str(rec["yield_qty"]),
                          "deviations": rec["deviations"], "decision": "released" if release else "rejected", "note": note},
                         note, data, pending)
        if sig is None:
            return None
        return self._step(db, "release_batch", "Batch released" if release else f"Batch rejected: {note}", record_id=rec["id"],
                          row_version=rec["row_version"], status="released" if release else "rejected", user_id=p.user_id,
                          release_note=note, signature_id=sig["id"])

    def trend(self, db: Db, p: Principal, code: str, seq: int) -> list[dict]:
        """In-process values of one step across batches, for the trend chart."""
        require(p, self.READ)
        return db.all("batch_trend", code=code.upper(), seq=seq)

    # ---- specifications and samples ------------------------------------------------------------------
    def _create_spec(self, db: Db, p: Principal, data: dict) -> dict:
        code = data["code"].strip().upper()
        if not CODE.fullmatch(code):
            raise self._bad("code", "2 to 30 capital letters, digits or hyphens.")
        db.set_reason("Specification drafted")
        out = db.must("create_spec", code=code, version=db.scalar("next_spec_version", code=code), subject=data["subject"].strip(), material_code=(data.get("material_code") or "").strip().upper() or None,
                      tests=json.dumps(self._checked_tests(db, data["tests"])), author_id=p.user_id)
        db.set_reason(None)
        return out

    def _checked_tests(self, db: Db, raw: list[dict]) -> list[dict]:
        tests = _tests(raw)
        self.check_methods(db, tests)
        return tests

    def _spec_approve(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "mbr.approve")
        if rec["author_id"] == p.user_id:
            raise SegregationOfDuties("A specification is approved by someone other than its author.")
        self._version(rec, data)
        sig = self._sign(db, state, "lab.spec", rec["id"], rec["row_version"], "approved",
                         {"number": rec["number"], "subject": rec["subject"], "tests": rec["tests"], "material": rec["material_code"]}, None, data, pending)
        if sig is None:
            return None
        db.set_reason(f"Superseded by {rec['number']}")
        db.all("retire_spec", code=rec["code"], record_id=rec["id"])
        db.set_reason(None)
        return self._step(db, "approve_spec", "Specification approved", record_id=rec["id"], row_version=rec["row_version"],
                          user_id=p.user_id, signature_id=sig["id"])

    def _create_sample(self, db: Db, p: Principal, data: dict) -> dict:
        spec = db.one("approved_spec", code=data["spec_code"].strip().upper())
        if spec is None:
            raise self._bad("spec_code", "No approved specification has this code.")
        sampled = data.get("sampled_at") or dt.datetime.now(dt.timezone.utc)
        ref = data["source_ref"].strip().upper()
        if sampled > dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=5):
            raise self._bad("sampled_at", "The sample is registered after it is taken.")
        if data["source_kind"] == "batch":
            status = db.scalar("batch_status_by_number", number=ref)
            if status is None:
                raise self._bad("source_ref", "There is no batch with this number.")
            if status in ("released", "rejected"):
                raise Conflict("The batch is decided already.", code="record_locked")
        if data["source_kind"] == "lot" and db.scalar("module_enabled", code="warehouse"):
            lot = db.one("lot_by_number", number=ref)
            if lot is None:
                raise self._bad("source_ref", "There is no lot with this number.")
            if spec["material_code"] and spec["material_code"] != lot["material_code"]:
                raise self._bad("spec_code", f"{spec['number']} is for {spec['material_code']}; the lot is {lot['material_code']}.", "wrong_specification")
        db.set_reason("Sample registered")
        out = db.must("create_sample", number=self._number(db, "samples"), spec_id=spec["id"], source_kind=data["source_kind"],
                      source_ref=ref, sampled_by=p.user_id, sampled_at=sampled, sample_type=data.get("sample_type") or SAMPLE_OF[data["source_kind"]], priority=data.get("priority") or "normal",
                      **{k: (data.get(k) or "").strip() or None for k in ("sampling_point", "unit", "storage")}, **{k: data.get(k) for k in ("quantity", "due_on", "keep_until", "retained_qty")})
        db.set_reason(None)
        return out

    def _sample_enter(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "result.enter")
        test = next((t for t in rec["tests"] if t["key"] == data.get("test_key")), None)
        if test is None:
            raise self._bad("test_key", "Choose a test of the specification.")
        if rec["status"] != "testing":
            raise Conflict("Results are entered while the sample is in testing.", code="record_locked")
        given = self.result_input(db, test, data)
        db.run("ensure_production_setting")
        rules = db.must("production_setting")
        if rules["require_sample_receipt"] and rec["received_at"] is None and rec["source_kind"] != "stability":
            raise Conflict("The laboratory receives the sample first.", code="not_received")
        other = next((a for a in db.all("sample_assignments", record_id=rec["id"]) if a["test_key"] == test["key"] and a["assigned_to"] != p.user_id), None)
        if other:
            raise Conflict(f"The test is assigned to {other['assigned_to_name']}. Assign it again to change that.", code="assigned_elsewhere")
        asset = self._asset(db, data.get("asset_id"))
        numeric = "min" in test or "max" in test
        if asset is None and (test.get("instrument") or (numeric and rules["require_result_instrument"])) and db.scalar("module_enabled", code="engineering"):
            raise self._bad("asset_id", "Name the instrument used.", "instrument_needed")
        self.check_methods(db, [test])
        used = [db.one("get_reagent", record_id=x) for x in dict.fromkeys(data.get("reagents") or [])]
        for g in used:
            if g is None or g["status"] != "approved" or g["use_by"] < dt.date.today():
                raise Conflict(f"{g['number']} {g['name']} is not approved or past its date." if g else "Choose reagents of the register.", code="reagent_not_ok")
        db.set_reason(f"Result entered: {test['name']}")
        r = db.must("add_result", record_id=rec["id"], test_key=test["key"], entered_by=p.user_id, asset_id=asset, comment=(data.get("comment") or "").strip() or None, corrects=None, **given)
        for g in used:
            db.must("add_result_reagent", result_id=r["id"], reagent_id=g["id"])
        out = self._open_result(db, rec, test, r)
        db.set_reason(None)
        return out

    def _open_result(self, db: Db, rec: dict, test: dict, r: dict) -> dict:
        """What a new result opens at once: an OOS investigation, or an out-of-trend record."""
        out = {"id": r["id"], "within_spec": r["within_spec"], "oos": None, "oot": None}
        if not r["within_spec"]:
            oos = db.must("open_oos", number=self._number(db, "oos"), record_id=rec["id"], result_id=r["id"])
            out["oos"] = oos["number"]
        else:
            out["oot"] = self.stability_trend_check(db, rec, test, r, r["value"])
        return out

    @staticmethod
    def check_corrections(db: Db, rec: dict) -> None:
        if any(c["status"] == "requested" for c in db.all("sample_corrections", record_id=rec["id"])):
            raise Conflict("Decide every correction of the sample first.", code="corrections_open")

    def _sample_submit(self, db, state, rec, data, pending):
        require(state.principal, "sample.manage")
        self.check_corrections(db, rec)
        return self._step(db, "submit_sample", "Results submitted for review", record_id=rec["id"],
                          row_version=self._version(rec, data), user_id=state.principal.user_id)

    def _sample_return(self, db, state, rec, data, pending):
        require(state.principal, "result.review")
        reason = self._text(data, "reason", "The reason")
        return self._step(db, "return_sample", f"Returned to the analyst: {reason}", record_id=rec["id"],
                          row_version=self._version(rec, data), reason=reason)

    def _sample_review(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "result.review")
        results = [r for r in db.all("sample_results", record_id=rec["id"]) if r["status"] == "valid"]
        if any(r["entered_by"] == p.user_id for r in results):
            raise SegregationOfDuties("Results are reviewed by someone who entered none of them.")
        approve = bool(data.get("approve"))
        self.check_corrections(db, rec)
        if approve and any(not r["within_spec"] for r in results):
            raise Conflict("A sample with a result out of specification cannot be approved.", code="out_of_spec")
        note = (data.get("review_note") or "").strip() or None
        if not approve and not note:
            raise self._bad("review_note", "Say why the sample is rejected.")
        self._version(rec, data)
        sig = self._sign(db, state, "lab.sample", rec["id"], rec["row_version"], "reviewed" if approve else "rejected",
                         {"number": rec["number"], "spec": rec["spec_number"], "source": rec["source_ref"],
                          "results": {r["test_key"]: str(r["value"] if r["value"] is not None else r["text_value"]) for r in results},
                          "decision": "approved" if approve else "rejected"}, note, data, pending)
        if sig is None:
            return None
        return self._step(db, "review_sample", "Sample approved" if approve else f"Sample rejected: {note}", record_id=rec["id"],
                          row_version=rec["row_version"], status="approved" if approve else "rejected", user_id=p.user_id,
                          review_note=note, signature_id=sig["id"])

    # ---- OOS ------------------------------------------------------------------------------------------
    def _oos_phase1(self, db, state, rec, data, pending):
        require(state.principal, "oos.investigate")
        if rec["status"] != "phase1":
            raise Conflict("Phase I is done.", code="record_locked")
        cause = data.get("assignable_cause")
        if cause is None:
            raise self._bad("assignable_cause", "Say whether an assignable laboratory cause was found.")
        phase1 = self._text(data, "phase1", "The laboratory investigation", 10)
        if cause:
            outcome, conclusion = "invalidated", self._text(data, "conclusion", "The conclusion", 5)
        else:
            outcome, conclusion = None, None
        return self._step(db, "oos_phase", "OOS phase I recorded", record_id=rec["id"], row_version=self._version(rec, data),
                          status="approval" if cause else "phase2", user_id=state.principal.user_id, phase1=phase1,
                          assignable_cause=bool(cause), phase2=None, outcome=outcome, conclusion=conclusion, deviation_ref=None)

    def _oos_phase2(self, db, state, rec, data, pending):
        require(state.principal, "oos.investigate")
        if rec["status"] != "phase2":
            raise Conflict("The investigation is not in phase II.", code="record_locked")
        outcome = data.get("outcome")
        if outcome not in ("invalidated", "confirmed"):
            raise self._bad("outcome", "Choose the outcome.")
        deviation = self._deviation(db, data)
        if outcome == "confirmed" and not deviation:
            raise self._bad("deviation_ref", "A confirmed OOS is a deviation: give its number.", "deviation_needed")
        return self._step(db, "oos_phase", "OOS phase II recorded", record_id=rec["id"], row_version=self._version(rec, data),
                          status="approval", user_id=state.principal.user_id, phase1=None,
                          assignable_cause=True if outcome == "invalidated" else None,
                          phase2=self._text(data, "phase2", "The full investigation", 10), outcome=outcome,
                          conclusion=self._text(data, "conclusion", "The conclusion", 5), deviation_ref=deviation)

    def _oos_approve(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "oos.approve")
        if p.user_id in (rec["investigator_id"], rec["analyst_id"]):
            raise SegregationOfDuties("QA approves the outcome, not the investigator or the analyst.")
        self._version(rec, data)
        sig = self._sign(db, state, "lab.oos", rec["id"], rec["row_version"], "approved",
                         {"number": rec["number"], "sample": rec["sample_number"], "test": rec["test_key"],
                          "value": str(rec["value"]), "outcome": rec["outcome"], "conclusion": rec["conclusion"]},
                         None, data, pending)
        if sig is None:
            return None
        out = self._step(db, "approve_oos", f"OOS outcome approved: {rec['outcome']}", record_id=rec["id"],
                         row_version=rec["row_version"], user_id=p.user_id, signature_id=sig["id"])
        if rec["outcome"] == "invalidated":
            db.set_reason(f"{rec['number']}: assignable laboratory cause")
            db.scalar("invalidate_result", result_id=rec["result_id"], reason=f"{rec['number']}: {rec['conclusion']}")
            db.set_reason(None)
        return out

    def _oos_return(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "oos.approve")
        if p.user_id == rec["investigator_id"]:
            raise SegregationOfDuties("The approver returns the investigation.")
        reason = self._text(data, "reason", "What the investigation still needs")
        return self._step(db, "return_oos", f"OOS returned: {reason}", record_id=rec["id"], row_version=self._version(rec, data),
                          reason=reason)

    # ---- Waiting for you ------------------------------------------------------------------------
    def tasks(self, db: Db, p: Principal) -> dict[str, list[dict]]:
        out: dict[str, list[dict]] = {}

        def rows(kind: str) -> list[dict]:
            return db.all(self.KINDS[kind][2], open_only=True, search=None)

        if can(p, "mbr.approve"):
            out["mbrs_to_approve"] = [r for r in rows("mbrs") if r["status"] == "draft" and r["author_id"] != p.user_id]
            out["specs_to_approve"] = [r for r in rows("specs") if r["status"] == "draft" and r["author_id"] != p.user_id]
        if can(p, "batch.release"):
            out["batches_to_release"] = [r for r in rows("batches") if r["status"] == "completed" and r["completed_by"] != p.user_id]
        if can(p, "result.review"):
            out["samples_to_review"] = [r for r in rows("samples") if r["status"] == "review"]
        if can(p, "oos.investigate"):
            out["oos_to_investigate"] = [r for r in rows("oos") if r["status"] in ("phase1", "phase2")]
        if can(p, "oos.approve"):
            out["oos_to_approve"] = [r for r in rows("oos") if r["status"] == "approval" and r["investigator_id"] != p.user_id]
        return {**out, **self.lab_tasks(db, p), **self.floor_tasks(db, p), **self.bench_tasks(db, p)}

