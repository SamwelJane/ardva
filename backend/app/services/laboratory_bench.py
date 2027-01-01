"""QC laboratory, third part (mixed into ProductionService): what happens to a sample besides its results, and what the laboratory works with.

  samples   received in the laboratory, tests assigned, kept until a date, disposed of; a transcription error corrected with a second person.
  reagents  reagents, reference standards and solutions: approved by someone else before use, used only within their dates, and traceable to
            every result they were used for. The warehouse keeps the stock; this register keeps the bottle on the bench.
"""

from __future__ import annotations

import datetime as dt
import json
from typing import Any

from app.db.base import Db
from app.domain.errors import Conflict, SegregationOfDuties
from app.domain.policy import Principal, can, require

from .production_floor import numbers

SAMPLE_OF = {"lot": "raw_material", "batch": "finished", "stability": "stability", "other": "other"}
INPUTS = {"external_standard": ("sample_area", "standard_area", "standard_conc", "sample_conc", "potency"), "titration": ("sample_volume", "blank_volume", "factor", "mg_per_ml", "sample_mg"),
          "loss_on_drying": ("before", "after", "tare")}


class BenchMixin:
    _number: Any
    _sign: Any
    _step: Any
    _text: Any
    _version: Any
    _bad: Any
    _open_result: Any

    def bench_setup(self) -> dict:
        return {
            ("samples", "receive"): self._sample_receive, ("samples", "assign"): self._sample_assign, ("samples", "retain"): self._sample_retain, ("samples", "dispose"): self._sample_dispose,
            ("samples", "correct_result"): self._sample_correct, ("samples", "decide_correction"): self._sample_decide_correction,
            ("reagents", "decide"): self._reagent_decide, ("reagents", "open"): self._reagent_open, ("reagents", "finish"): self._reagent_finish,
        }

    # ---- samples ------------------------------------------------------------------------------------------
    def _sample_receive(self, db, state, rec, data, pending):
        require(state.principal, "sample.manage")
        if rec["status"] != "testing" or rec["received_by"]:
            raise Conflict("The sample is received already.", code="record_locked")
        return self._step(db, "receive_sample", "Sample received in the laboratory", record_id=rec["id"], row_version=self._version(rec, data), user_id=state.principal.user_id,
                          receipt_note=self._text(data, "receipt_note", "The condition of the sample"), storage=(data.get("storage") or "").strip() or None)

    def _sample_assign(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "sample.assign")
        if rec["status"] != "testing":
            raise Conflict("Tests are assigned while the sample is in testing.", code="record_locked")
        if db.one("active_user", user_id=data["assigned_to"]) is None:
            raise self._bad("assigned_to", "Choose an active person.")
        done = {r["test_key"] for r in db.all("sample_results", record_id=rec["id"]) if r["status"] == "valid"}
        keys = [data["test_key"]] if data.get("test_key") else [t["key"] for t in rec["tests"] if t["key"] not in done]
        if not keys or any(k not in {t["key"] for t in rec["tests"]} for k in keys):
            raise self._bad("test_key", "Choose a test of the specification that has no result yet.")
        for key in keys:
            db.set_reason(f"Test assigned: {key}")
            db.all("end_test_assignment", record_id=rec["id"], test_key=key)
            db.must("assign_test", record_id=rec["id"], test_key=key, assigned_to=data["assigned_to"], due_on=data.get("due_on") or rec["due_on"], user_id=p.user_id)
        db.set_reason(None)
        return {"assigned": len(keys)}

    def _sample_retain(self, db, state, rec, data, pending):
        require(state.principal, "sample.manage")
        return self._step(db, "retain_sample", "Retention set", record_id=rec["id"], row_version=self._version(rec, data), keep_until=data["keep_until"], retained_qty=data.get("retained_qty"),
                          storage=(data.get("storage") or "").strip() or None)

    def _sample_dispose(self, db, state, rec, data, pending):
        require(state.principal, "sample.manage")
        if rec["status"] not in ("approved", "rejected"):
            raise Conflict("Only a reviewed sample is disposed of.", code="record_locked")
        if rec["keep_until"] and rec["keep_until"] > dt.date.today():
            raise Conflict(f"The sample is kept until {rec['keep_until']}.", code="still_retained")
        return self._step(db, "dispose_sample", "Sample disposed of", record_id=rec["id"], row_version=self._version(rec, data), user_id=state.principal.user_id,
                          note=self._text(data, "note", "How it was disposed of"))

    def result_input(self, db: Db, test: dict, data: dict) -> dict:
        """What a test asks for: a number, replicates, the inputs of its calculation, or a description. Everything is worked out again by the database."""
        numeric = "min" in test or "max" in test
        out: dict[str, Any] = {"value": None, "text_value": None, "replicates": None, "inputs": None}
        if test.get("calc"):
            given = data.get("inputs") or {}
            missing = [k for k in INPUTS[test["calc"]] if given.get(k) is None]
            if missing:
                raise self._bad("inputs", f"The calculation needs: {', '.join(k.replace('_', ' ') for k in missing)}.", "inputs_missing")
            out["inputs"] = json.dumps({k: float(given[k]) for k in INPUTS[test["calc"]]})
        elif data.get("replicates"):
            wanted = test.get("replicates")
            if not numeric:
                raise self._bad("replicates", "This test is described, not measured.")
            if wanted and len(data["replicates"]) != wanted:
                raise self._bad("replicates", f"This test needs {wanted} replicates.", "replicates_missing")
            out["replicates"] = numbers(data["replicates"])
        elif test.get("replicates"):
            raise self._bad("replicates", f"This test needs {test['replicates']} replicates.", "replicates_missing")
        elif numeric:
            if data.get("value") is None:
                raise self._bad("value", "This test needs a number.")
            out["value"] = data["value"]
        else:
            out["text_value"] = (data.get("text_value") or "").strip() or None
            if not out["text_value"]:
                raise self._bad("text_value", "Describe the result.")
        return out

    def _sample_correct(self, db, state, rec, data, pending):
        """Asks for the correction of a result that was written down wrongly. A result out of specification goes through its OOS investigation, never here."""
        p = state.principal
        require(p, "result.enter")
        r = db.one("get_lab_result", record_id=rec["id"], child_id=data["child_id"])
        if r is None or r["status"] != "valid" or rec["status"] != "testing":
            raise Conflict("A valid result is corrected while the sample is in testing. The reviewer can return the sample.", code="record_locked")
        if r["entered_by"] != p.user_id:
            raise SegregationOfDuties("The analyst who entered the result asks for its correction.")
        if not r["within_spec"]:
            raise Conflict("A result out of specification is settled only by its OOS investigation.", code="oos_needed")
        test = next(t for t in rec["tests"] if t["key"] == r["test_key"])
        new = self.result_input(db, test, data)
        db.set_reason(f"Correction of {test['name']} asked for")
        out = db.must("request_result_correction", record_id=rec["id"], child_id=r["id"], new_value=new["value"], new_text=new["text_value"], new_replicates=new["replicates"], new_inputs=new["inputs"],
                      reason=self._text(data, "reason", "The reason", 5), user_id=p.user_id)
        db.set_reason(None)
        return out

    def _sample_decide_correction(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "result.review")
        c = db.one("get_result_correction", record_id=rec["id"], child_id=data["child_id"])
        if c is None or c["status"] != "requested":
            raise Conflict("The correction is decided already.", code="record_locked")
        if c["requested_by"] == p.user_id:
            raise SegregationOfDuties("A correction is decided by someone other than the analyst.")
        approve = bool(data["approve"])
        new = next(v for v in (c["new_value"], c["new_text"], c["new_replicates"], c["new_inputs"]) if v is not None)
        sig = self._sign(db, state, "lab.result_correction", c["id"], c["row_version"], "reviewed" if approve else "rejected",
                         {"sample": rec["number"], "test": c["test_key"], "old": str(c["old_value"] if c["old_value"] is not None else c["old_text"]), "new": str(new), "reason": c["reason"],
                          "decision": "approved" if approve else "refused"}, None, data, pending)
        if sig is None:
            return None
        out = self._step(db, "decide_result_correction", f"Correction approved: {c['reason']}" if approve else "Correction refused", child_id=c["id"], row_version=c["row_version"],
                         status="approved" if approve else "refused", user_id=p.user_id, signature_id=sig["id"])
        if not approve:
            return out
        db.set_reason(f"Corrected: {c['reason']}")
        db.scalar("invalidate_result", result_id=c["result_id"], reason=f"Corrected: {c['reason']}")
        row = db.must("add_result", record_id=rec["id"], test_key=c["test_key"], value=c["new_value"], text_value=c["new_text"], entered_by=c["requested_by"],
                      replicates=numbers(c["new_replicates"]) if c["new_replicates"] else None, inputs=json.dumps(c["new_inputs"]) if c["new_inputs"] else None, asset_id=c["asset_id"],
                      comment=f"Corrects an earlier entry: {c['reason']}", corrects=c["result_id"])
        found = self._open_result(db, rec, next(t for t in rec["tests"] if t["key"] == c["test_key"]), row)
        db.set_reason(None)
        return {**out, **found}

    # ---- reagents, reference standards, solutions --------------------------------------------------------------------
    def _create_reagent(self, db: Db, p: Principal, data: dict) -> dict:
        if data["expiry_date"] < data["received_on"]:
            raise self._bad("expiry_date", "Not before the day it was received or prepared.")
        if (data.get("strength") is None) != (not (data.get("strength_unit") or "").strip()):
            raise self._bad("strength_unit", "Give both the strength and its unit, or neither.")
        if data["kind"] in ("reference_standard", "working_standard", "volumetric_solution") and data.get("strength") is None:
            raise self._bad("strength", "A standard has a potency, a volumetric solution a factor.")
        lot = (data.get("lot_number") or "").strip().upper() or None
        if lot and db.scalar("module_enabled", code="warehouse"):
            found = db.one("lot_by_number", number=lot)
            if found is None or found["status"] != "released":
                raise self._bad("lot_number", "No released lot of the warehouse has this number.")
        if data.get("parent_id") and db.one("get_reagent", record_id=data["parent_id"]) is None:
            raise self._bad("parent_id", "Choose one of the register.")
        db.set_reason("Reagent or standard registered")
        out = db.must("create_reagent", number=self._number(db, "reagents"), lot_number=lot, user_id=p.user_id, strength_unit=(data.get("strength_unit") or "").strip() or None,
                      **{k: (data.get(k) or "").strip() for k in ("name", "source", "source_lot", "storage")}, preparation=(data.get("preparation") or "").strip() or None,
                      **{k: data.get(k) for k in ("kind", "parent_id", "received_on", "expiry_date", "open_days", "strength")})
        db.set_reason(None)
        return out

    def _reagent_decide(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "reagent.approve")
        if rec["status"] != "waiting":
            raise Conflict("It is decided already.", code="record_locked")
        if rec["registered_by"] == p.user_id:
            raise SegregationOfDuties("It is approved by someone other than the person who registered it.")
        approve = bool(data["approve"])
        note = (data.get("note") or "").strip() or None
        if not approve and not note:
            raise self._bad("note", "Say why it is rejected.")
        if approve and rec["expiry_date"] < dt.date.today():
            raise Conflict("It has expired already.", code="reagent_not_ok")
        self._version(rec, data)
        sig = self._sign(db, state, "lab.reagent", rec["id"], rec["row_version"], "approved" if approve else "rejected",
                         {"number": rec["number"], "name": rec["name"], "source_lot": rec["source_lot"], "expiry": str(rec["expiry_date"]), "strength": str(rec["strength"])}, note, data, pending)
        if sig is None:
            return None
        return self._step(db, "decide_reagent", "Approved for use" if approve else f"Rejected: {note}", record_id=rec["id"], row_version=rec["row_version"], status="approved" if approve else "rejected",
                          user_id=p.user_id, signature_id=sig["id"], note=note)

    def _reagent_open(self, db, state, rec, data, pending):
        require(state.principal, "reagent.manage")
        day = data.get("opened_on") or dt.date.today()
        if day > dt.date.today() or day < rec["received_on"]:
            raise self._bad("opened_on", "Between the day it was received and today.")
        return self._step(db, "open_reagent", "Opened", record_id=rec["id"], row_version=self._version(rec, data), opened_on=day)

    def _reagent_finish(self, db, state, rec, data, pending):
        require(state.principal, "reagent.manage")
        note = self._text(data, "note", "The reason")
        return self._step(db, "finish_reagent", f"Finished or discarded: {note}", record_id=rec["id"], row_version=self._version(rec, data), note=note)

    # ---- waiting for you ---------------------------------------------------------------------------------------------------
    def bench_tasks(self, db: Db, p: Principal) -> dict[str, list[dict]]:
        out: dict[str, list[dict]] = {}
        if can(p, "result.enter"):
            out["my_tests"] = db.all("my_tests", user_id=p.user_id)
        if can(p, "result.review"):
            out["result_corrections_open"] = db.all("result_corrections_open", user_id=p.user_id)
        if can(p, "reagent.approve"):
            out["reagents_to_approve"] = [r for r in db.all("list_reagents", open_only=True, search=None) if r["status"] == "waiting" and r["registered_by"] != p.user_id]
        if can(p, "reagent.manage"):
            out["reagents_expired"] = [r for r in db.all("list_reagents", open_only=True, search=None) if r["expired"]]
        return out
