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
"""

from __future__ import annotations

import datetime as dt
import json
import re
from decimal import Decimal

from app.db.base import Db
from app.domain.errors import Conflict, Invalid, SegregationOfDuties
from app.domain.policy import Principal, can, require

from .laboratory import LaboratoryMixin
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
        out.append(test)
    if not out:
        raise Invalid("A specification has at least one test.", code="bad_tests")
    return out


class ProductionService(LaboratoryMixin, RecordsBase):
    MODULE = "production"
    READ = "production.read"
    KINDS = {
        "mbrs": ("prod.mbr", "get_mbr", "list_mbrs", "prod.mbr", "MBR-{SEQ:4}"),
        "batches": ("prod.batch", "get_batch", "list_batches", "prod.batch", "B{YYYY}-{SEQ:4}"),
        "specs": ("lab.spec", "get_spec", "list_specs", "lab.spec", "SPEC-{SEQ:4}"),
        "samples": ("lab.sample", "get_sample", "list_samples", "lab.sample", "S-{YYYY}-{SEQ:5}"),
        "oos": ("lab.oos", "get_oos", "list_oos", "lab.oos", "OOS-{YYYY}-{SEQ:3}"),
        **LaboratoryMixin.LAB_KINDS,
    }
    CREATE_PERMISSION = {"mbrs": "mbr.author", "batches": "batch.execute", "specs": "spec.author", "samples": "sample.manage",
                         **LaboratoryMixin.LAB_CREATE}

    def setup(self) -> None:
        self._creators = {"mbrs": self._create_mbr, "batches": self._create_batch, "specs": self._create_spec,
                          "samples": self._create_sample, "methods": self._create_method, "studies": self._create_study}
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
            **self.lab_setup(),
        }

    def children(self, db: Db, kind: str, rec: dict) -> dict[str, list]:
        if kind in self.LAB_KINDS:
            return self.lab_children(db, kind, rec)
        if kind == "mbrs":
            return {"steps": rec["steps"]}
        if kind == "specs":
            return {"tests": rec["tests"]}
        if kind == "batches":
            return {"steps": db.all("batch_steps", record_id=rec["id"]),
                    "samples": db.all("samples_of_source", source_kind="batch", source_ref=rec["number"])}
        if kind == "samples":
            names = {t["key"]: t for t in rec["tests"]}
            results = [{**r, "test_name": names.get(r["test_key"], {}).get("name", r["test_key"]),
                        "limits": self._limits(names.get(r["test_key"], {}))} for r in db.all("sample_results", record_id=rec["id"])]
            return {"tests": [{**t, "limits": self._limits(t),
                               "result": next((r for r in results if r["test_key"] == t["key"] and r["status"] == "valid"), None)}
                              for t in rec["tests"]], "results": results}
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
                      batch_size=data["batch_size"], unit=data["unit"].strip(), steps=json.dumps(steps), author_id=p.user_id)
        db.set_reason(None)
        return out

    def _mbr_approve(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "mbr.approve")
        if rec["author_id"] == p.user_id:
            raise SegregationOfDuties("A master record is approved by someone other than its author.")
        self._version(rec, data)
        sig = self._sign(db, state, "prod.mbr", rec["id"], rec["row_version"], "approved",
                         {"number": rec["number"], "product": rec["product"], "batch_size": str(rec["batch_size"]),
                          "steps": rec["steps"]}, None, data, pending)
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
        db.set_reason("Batch started from the approved master record")
        batch = db.must("create_batch", number=self._number(db, "batches"), mbr_id=mbr["id"], planned_qty=qty, created_by=p.user_id)
        db.all("copy_batch_steps", batch_id=batch["id"], mbr_id=mbr["id"])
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
        if rec["clearance_by"] is None:
            raise Conflict("Record the line clearance first.", code="clearance_missing")
        if rec["clearance_by"] == p.user_id:
            raise SegregationOfDuties("Line clearance is verified by a second person.")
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
        s = self._batch_step(db, rec, data)
        value = data.get("value")
        lot_number = (data.get("lot_number") or "").strip().upper() or None
        if s["kind"] == "check" and not data.get("confirmed"):
            raise self._bad("confirmed", "Confirm the step was done as written.")
        if s["kind"] in ("value", "material") and value is None:
            raise self._bad("value", "Enter the value.")
        if s["kind"] == "material":
            if not lot_number:
                raise self._bad("lot_number", "Enter the lot dispensed.")
            if db.scalar("module_enabled", code="warehouse"):
                lot = db.one("lot_by_number", number=lot_number)
                if lot is None or lot["material_code"] != s["material_code"]:
                    raise self._bad("lot_number", f"No lot of {s['material_code']} has this number.")
                if lot["status"] != "released" or lot["expiry_date"] < dt.date.today():
                    raise Conflict("Only a released lot within its expiry date is dispensed.", code="lot_not_released")
                db.set_reason(f"Dispensed for batch {rec['number']}")
                db.must("add_movement", lot_id=lot["id"], kind="issue", quantity=-Decimal(str(value)), location=None,
                        reference=f"{rec['number']} step {s['seq']}", reason=None, by_id=p.user_id)
        within = s["kind"] == "check" or ((s["min_value"] is None or Decimal(str(value)) >= s["min_value"])
                                          and (s["max_value"] is None or Decimal(str(value)) <= s["max_value"]))
        deviation = (data.get("deviation_ref") or "").strip().upper() or None
        if not within and not deviation:
            raise self._bad("deviation_ref", "The value is outside its limits: report a deviation and give its number.",
                            "deviation_needed")
        out = self._step(db, "record_step", f"Step {s['seq']} recorded", child_id=s["id"], row_version=data.get("row_version"),
                         user_id=p.user_id, value=value, lot_number=lot_number,
                         confirmed=True if s["kind"] == "check" else None, deviation_ref=deviation,
                         comment=(data.get("comment") or "").strip() or None)
        db.set_reason(f"Out-of-trend check of {rec['number']} step {s['seq']}")
        oot = self.process_trend_check(db, rec, s, value)
        db.set_reason(None)
        return {**out, "oot": oot}

    def _batch_verify_step(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "batch.verify")
        s = self._batch_step(db, rec, data)
        if s["performed_by"] == p.user_id:
            raise SegregationOfDuties("A step is verified by someone other than the person who did it.")
        if s["status"] != "done":
            raise Conflict("Only a recorded step is verified.", code="record_locked")
        sig = self._sign(db, state, "prod.batch_step", s["id"], s["row_version"], "verified",
                         {"batch": rec["number"], "step": s["seq"], "instruction": s["instruction"], "value": str(s["value"]),
                          "lot": s["lot_number"]}, None, data, pending)
        if sig is None:
            return None
        return self._step(db, "verify_step", f"Step {s['seq']} verified", child_id=s["id"], row_version=s["row_version"],
                          user_id=p.user_id, signature_id=sig["id"])

    def _batch_complete(self, db, state, rec, data, pending):
        require(state.principal, "batch.execute")
        steps = db.all("batch_steps", record_id=rec["id"])
        if [s for s in steps if s["status"] == "pending" or (s["critical"] and s["status"] != "verified")]:
            raise Conflict("Every step is done and every critical step verified first.", code="steps_open")
        if data.get("yield_qty") is None or Decimal(str(data["yield_qty"])) < 0:
            raise self._bad("yield_qty", "Enter the yield.")
        deviations = sorted({d.strip().upper() for d in data.get("deviations") or [] if d.strip()}
                            | {s["deviation_ref"] for s in steps if s["deviation_ref"]})
        return self._step(db, "complete_batch", "Batch completed", record_id=rec["id"], row_version=self._version(rec, data),
                          user_id=state.principal.user_id, yield_qty=data["yield_qty"],
                          deviations="{" + ",".join(f'"{d}"' for d in deviations) + "}")

    def _batch_release(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "batch.release")
        steps = db.all("batch_steps", record_id=rec["id"])
        if p.user_id in {rec["completed_by"], *[s["performed_by"] for s in steps], *[s["verified_by"] for s in steps]}:
            raise SegregationOfDuties("A batch is certified by QA who took no part in making it.")
        release = bool(data.get("release"))
        note = self._text(data, "release_note", "The basis of the decision", 5)
        if release:
            if db.scalar("module_enabled", code="quality"):
                open_devs = [d for d in rec["deviations"] if db.scalar("deviation_status", number=d) != "closed"]
                if open_devs:
                    raise Conflict(f"Close the deviations first: {', '.join(open_devs)}.", code="deviations_open")
            samples = db.all("samples_of_source", source_kind="batch", source_ref=rec["number"])
            if not [s for s in samples if s["status"] == "approved"] or [s for s in samples if s["status"] == "rejected"]:
                raise Conflict("A batch is released only with an approved QC sample, and none rejected.", code="qc_needed")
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
        out = db.must("create_spec", code=code, version=db.scalar("next_spec_version", code=code), subject=data["subject"].strip(),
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
                         {"number": rec["number"], "subject": rec["subject"], "tests": rec["tests"]}, None, data, pending)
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
        db.set_reason("Sample registered")
        out = db.must("create_sample", number=self._number(db, "samples"), spec_id=spec["id"], source_kind=data["source_kind"],
                      source_ref=data["source_ref"].strip().upper(), sampled_by=p.user_id, sampled_at=sampled)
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
        numeric = "min" in test or "max" in test
        value = data.get("value")
        text = (data.get("text_value") or "").strip() or None
        if numeric and value is None:
            raise self._bad("value", "This test needs a number.")
        if not numeric and not text:
            raise self._bad("text_value", "Describe the result.")
        db.set_reason(f"Result entered: {test['name']}")
        r = db.must("add_result", record_id=rec["id"], test_key=test["key"], value=value if numeric else None,
                    text_value=None if numeric else text, entered_by=p.user_id)
        out = {"id": r["id"], "within_spec": r["within_spec"], "oos": None, "oot": None}
        if not r["within_spec"]:
            oos = db.must("open_oos", number=self._number(db, "oos"), record_id=rec["id"], result_id=r["id"])
            out["oos"] = oos["number"]
        else:
            out["oot"] = self.stability_trend_check(db, rec, test, r, value if numeric else None)
        db.set_reason(None)
        return out

    def _sample_submit(self, db, state, rec, data, pending):
        require(state.principal, "sample.manage")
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
        deviation = (data.get("deviation_ref") or "").strip().upper() or None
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
        return {**out, **self.lab_tasks(db, p)}

