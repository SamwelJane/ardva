"""Production and QC laboratory, second part (mixed into ProductionService).

  methods  analytical methods register: technique, basis (compendial, validated,
           verified, transferred), reference and review date; approved versions.
           A specification may only name a registered method once it is approved.
  studies  stability protocols: product, batch, condition, time points and OOT
           limits per test; approved by someone other than the author with a
           signature, which schedules the time points; each pull creates the
           stability sample; completed when every pull is reviewed and every
           out-of-trend record is closed.
  oot      out-of-trend records, opened by the system: a stability result that
           moved from its initial value by more than the protocol's limit, or a
           batch value that breaks a Nelson rule against the earlier batches.
           Assessed by QC (cause, action, deviation if needed), closed by QA with
           a signature, never by the assessor.
"""

from __future__ import annotations

import datetime as dt
import json
from typing import Any

from app.db.base import Db
from app.domain import statistics as stats
from app.domain.errors import Conflict, Invalid, SegregationOfDuties
from app.domain.policy import Principal, can, require

from .common import require_module

TECHNIQUES = ("hplc", "gc", "titration", "uv_vis", "ir", "karl_fischer", "dissolution", "microbiology", "physical", "other")
CONDITIONS = ("25C_60RH", "30C_65RH", "30C_75RH", "40C_75RH", "5C", "minus20C", "other")


class LaboratoryMixin:
    LAB_KINDS = {
        "methods": ("lab.method", "get_method", "list_methods", "lab.method", "MTH-{SEQ:4}"),
        "studies": ("lab.stability_study", "get_study", "list_studies", "lab.stability_study", "STB-{YYYY}-{SEQ:3}"),
        "oot": ("lab.oot", "get_oot", "list_oot", "lab.oot", "OOT-{YYYY}-{SEQ:3}"),
    }
    LAB_CREATE = {"methods": "method.author", "studies": "stability.manage"}

    # provided by RecordsBase
    _number: Any
    _sign: Any
    _step: Any
    _text: Any
    _version: Any
    _bad: Any
    _deviation: Any

    def lab_setup(self) -> dict:
        return {
            ("methods", "approve"): self._method_approve,
            ("studies", "approve"): self._study_approve, ("studies", "pull"): self._study_pull,
            ("studies", "complete"): self._study_complete, ("studies", "cancel"): self._study_cancel,
            ("oot", "assess"): self._oot_assess, ("oot", "close"): self._oot_close, ("oot", "return"): self._oot_return,
        }

    def lab_children(self, db: Db, kind: str, rec: dict) -> dict[str, list]:
        if kind == "methods":
            return {"specs": db.all("specs_using_method", code=rec["code"])}
        if kind == "studies":
            results = db.all("study_results", record_id=rec["id"])
            return {"pulls": db.all("study_pulls", record_id=rec["id"]), "results": results,
                    "oot": db.all("oot_of_study", record_id=rec["id"])}
        return {}

    # ---- methods ------------------------------------------------------------------------------------
    def _create_method(self, db: Db, p: Principal, data: dict) -> dict:
        code = data["code"].strip().upper()
        if data["technique"] not in TECHNIQUES:
            raise self._bad("technique", "Choose the technique.")
        basis = data["basis"]
        validated = data.get("validated_on")
        if basis != "compendial" and not validated:
            raise self._bad("validated_on", "Give the date of the validation, verification or transfer.")
        if data["review_due"] <= dt.date.today():
            raise self._bad("review_due", "The review date is in the future.")
        db.set_reason("Method entered in the register")
        out = db.must("create_method", code=code, version=db.scalar("next_method_version", code=code), title=data["title"].strip(),
                      technique=data["technique"], basis=basis, reference=data["reference"].strip(), validated_on=validated,
                      review_due=data["review_due"], author_id=p.user_id)
        db.set_reason(None)
        return out

    def _method_approve(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "mbr.approve")
        if rec["author_id"] == p.user_id:
            raise SegregationOfDuties("A method is approved by someone other than its author.")
        self._version(rec, data)
        sig = self._sign(db, state, "lab.method", rec["id"], rec["row_version"], "approved",
                         {"number": rec["number"], "title": rec["title"], "basis": rec["basis"], "reference": rec["reference"],
                          "review_due": str(rec["review_due"])}, None, data, pending)
        if sig is None:
            return None
        db.set_reason(f"Superseded by {rec['number']}")
        db.all("retire_method", code=rec["code"], record_id=rec["id"])
        return self._step(db, "approve_method", "Method approved", record_id=rec["id"], row_version=rec["row_version"],
                          user_id=p.user_id, signature_id=sig["id"])

    @staticmethod
    def check_methods(db: Db, tests: list[dict]) -> None:
        """A test may name a registered method only when an approved version exists."""
        codes = sorted({t["method"].upper() for t in tests if t.get("method")})
        if not codes:
            return
        known = {r["code"]: r["approved"] for r in db.all("method_codes_known", codes="{" + ",".join(codes) + "}")}
        unapproved = [c for c, ok in known.items() if not ok]
        if unapproved:
            raise Invalid(f"Method {', '.join(unapproved)} is in the register but not approved.", code="method_not_approved",
                          details={"fields": {"tests": "Use approved methods."}})

    # ---- stability ------------------------------------------------------------------------------------
    def _create_study(self, db: Db, p: Principal, data: dict) -> dict:
        spec = db.one("approved_spec", code=data["spec_code"].strip().upper())
        if spec is None:
            raise self._bad("spec_code", "No approved specification has this code.")
        if data["condition"] not in CONDITIONS:
            raise self._bad("condition", "Choose the storage condition.")
        if data["condition"] == "other" and not (data.get("condition_note") or "").strip():
            raise self._bad("condition_note", "Describe the condition.")
        months = sorted({int(m) for m in data["timepoints"]})
        if not months or months[0] < 0 or months[-1] > 120:
            raise self._bad("timepoints", "Give months between 0 and 120.")
        keys = {t["key"]: t for t in spec["tests"]}
        limits: dict[str, float] = {}
        for k, v in (data.get("oot_limits") or {}).items():
            if v in (None, ""):
                continue
            if k not in keys or not ("min" in keys[k] or "max" in keys[k]):
                raise self._bad("oot_limits", f"{k} is not a numeric test of the specification.")
            if float(v) <= 0:
                raise self._bad("oot_limits", "Each OOT limit is a positive number.")
            limits[k] = float(v)
        if limits and 0 not in months:
            raise self._bad("timepoints", "OOT limits compare with the initial result: include month 0.")
        db.set_reason("Stability protocol drafted")
        out = db.must("create_study", number=self._number(db, "studies"), product=data["product"].strip(),
                      batch_ref=data["batch_ref"].strip().upper(), spec_id=spec["id"], study_type=data["study_type"],
                      condition=data["condition"], condition_note=(data.get("condition_note") or "").strip() or None,
                      start_date=data["start_date"], timepoints="{" + ",".join(str(m) for m in months) + "}",
                      oot_limits=json.dumps(limits), author_id=p.user_id)
        db.set_reason(None)
        return out

    def _study_approve(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "mbr.approve")
        if rec["author_id"] == p.user_id:
            raise SegregationOfDuties("A protocol is approved by someone other than its author.")
        self._version(rec, data)
        sig = self._sign(db, state, "lab.stability_study", rec["id"], rec["row_version"], "approved",
                         {"number": rec["number"], "product": rec["product"], "batch": rec["batch_ref"], "spec": rec["spec_number"],
                          "condition": rec["condition"], "start": str(rec["start_date"]), "timepoints": list(rec["timepoints"]),
                          "oot_limits": rec["oot_limits"]}, None, data, pending)
        if sig is None:
            return None
        out = self._step(db, "approve_study", "Stability protocol approved", record_id=rec["id"], row_version=rec["row_version"],
                         user_id=p.user_id, signature_id=sig["id"])
        db.set_reason("Time points scheduled from the approved protocol")
        db.all("schedule_pulls", record_id=rec["id"], timepoints="{" + ",".join(str(m) for m in rec["timepoints"]) + "}")
        db.set_reason(None)
        return out

    def _study_pull(self, db, state, rec, data, pending):
        p = state.principal
        if not (can(p, "stability.manage") or can(p, "sample.manage")):
            require(p, "stability.manage")
        if rec["status"] != "active":
            raise Conflict("Samples are pulled while the study is active.", code="record_locked")
        pull = db.one("get_pull", child_id=data.get("child_id"), record_id=rec["id"])
        if pull is None:
            raise self._bad("child_id", "Choose a time point of this study.")
        if pull["sample_id"] is not None:
            raise Conflict("This time point is pulled already.", code="record_locked")
        db.set_reason(f"Stability sample pulled: {rec['number']} month {pull['month']}")
        sample = db.must("create_sample", number=self._number(db, "samples"), spec_id=rec["spec_id"], source_kind="stability",
                         source_ref=f"{rec['number']} M{pull['month']}", sampled_by=p.user_id,
                         sampled_at=dt.datetime.now(dt.timezone.utc), sample_type="stability", priority="normal", storage=rec["condition"],
                         **dict.fromkeys(("sampling_point", "quantity", "unit", "due_on", "keep_until", "retained_qty")))
        out = self._step(db, "record_pull", f"Month {pull['month']} pulled", child_id=pull["id"], sample_id=sample["id"],
                         user_id=p.user_id, row_version=pull["row_version"])
        return {**out, "sample_id": sample["id"], "sample": sample["number"]}

    def _study_complete(self, db, state, rec, data, pending):
        require(state.principal, "stability.manage")
        pulls = db.all("study_pulls", record_id=rec["id"])
        if any(x["sample_status"] not in ("approved", "rejected") for x in pulls):
            raise Conflict("Every time point is pulled and its results reviewed first.", code="pulls_open")
        if any(o["status"] != "closed" for o in db.all("oot_of_study", record_id=rec["id"])):
            raise Conflict("Every out-of-trend result is closed first.", code="oot_open")
        return self._step(db, "complete_study", "Stability study completed", record_id=rec["id"], row_version=self._version(rec, data),
                          user_id=state.principal.user_id, conclusion=self._text(data, "conclusion", "The conclusion", 10))

    def _study_cancel(self, db, state, rec, data, pending):
        require(state.principal, "stability.manage")
        reason = self._text(data, "reason", "The reason", 5)
        return self._step(db, "cancel_study", f"Stability study cancelled: {reason}", record_id=rec["id"],
                          row_version=self._version(rec, data), reason=reason)

    # ---- out-of-trend checks (called when results and batch values are recorded) -------------------
    def stability_trend_check(self, db: Db, sample: dict, test: dict, result: dict, value: Any) -> str | None:
        if sample["source_kind"] != "stability" or value is None:
            return None
        pull = db.one("pull_of_sample", sample_id=sample["id"])
        if pull is None or pull["month"] == 0:
            return None
        limit = (pull["oot_limits"] or {}).get(test["key"])
        if limit is None:
            return None
        initial = db.scalar("initial_result", study_id=pull["study_id"], test_key=test["key"])
        if initial is None or not stats.stability_out_of_trend(float(initial), float(value), float(limit)):
            return None
        change = float(value) - float(initial)
        oot = db.must("open_oot", number=self._number(db, "oot"), source="stability", study_id=pull["study_id"], result_id=result["id"],
                      batch_step_id=None, subject=f"{pull['study_number']} month {pull['month']}: {test['name']}", value=value,
                      rule="change_from_initial",
                      detail=f"Changed by {change:+g} from the initial {float(initial):g}; the protocol allows {float(limit):g}.")
        return str(oot["number"])

    def process_trend_check(self, db: Db, batch: dict, step: dict, value: Any) -> str | None:
        if step["kind"] != "value" or value is None:
            return None
        code = batch["mbr_number"].rsplit(" v", 1)[0]
        prior = [float(r["value"]) for r in reversed(db.all("prior_step_values", code=code, seq=step["seq"], batch_id=batch["id"]))]
        lim, rules = stats.process_check(prior, float(value))
        if lim is None or not rules:
            return None
        lcl, ucl = lim.zone(3)
        oot = db.must("open_oot", number=self._number(db, "oot"), source="process", study_id=None, result_id=None, batch_step_id=step["id"],
                      subject=f"{batch['number']} step {step['seq']}: {step['instruction']}", value=value,
                      rule=",".join(f"nelson_{r}" for r in rules),
                      detail="; ".join(stats.RULES[r] for r in rules)
                      + f". Against {lim.n} earlier batches: centre {lim.centre:.4g}, control limits {lcl:.4g} to {ucl:.4g}.")
        return str(oot["number"])

    def trend_steps(self, db: Db, p: Principal) -> list[dict]:
        require_module(db, "production")
        require(p, "production.read")
        return db.all("trend_steps")

    def trend_chart(self, db: Db, p: Principal, code: str, seq: int) -> dict:
        require_module(db, "production")
        require(p, "production.read")
        code = code.upper()
        step = next((s for s in db.all("trend_steps") if s["code"] == code and s["seq"] == seq), None)
        points = db.all("batch_trend", code=code, seq=seq)
        values = [float(x["value"]) for x in points]
        lsl = float(step["min"]) if step and step["min"] is not None else None
        usl = float(step["max"]) if step and step["max"] is not None else None
        summary = stats.trend_summary(values, lsl, usl)
        flags = summary.pop("flags")
        return {"step": step, "lsl": lsl, "usl": usl, **summary,
                "points": [{**pt, "rules": flags.get(i, [])} for i, pt in enumerate(points)]}

    # ---- out-of-trend records ---------------------------------------------------------------------------
    def _oot_assess(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "oot.assess")
        action = data.get("action")
        if action not in ("none", "monitor", "deviation"):
            raise self._bad("action", "Choose what follows.")
        deviation = self._deviation(db, data)
        if action == "deviation" and not deviation:
            raise self._bad("deviation_ref", "Give the deviation number.", "deviation_needed")
        return self._step(db, "assess_oot", "Out-of-trend result assessed", record_id=rec["id"], row_version=self._version(rec, data),
                          user_id=p.user_id, assessment=self._text(data, "assessment", "The assessment", 10), action=action,
                          deviation_ref=deviation)

    def _oot_close(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "oos.approve")
        if rec["assessed_by"] == p.user_id:
            raise SegregationOfDuties("QA closes the record, not the person who assessed it.")
        self._version(rec, data)
        sig = self._sign(db, state, "lab.oot", rec["id"], rec["row_version"], "approved",
                         {"number": rec["number"], "subject": rec["subject"], "value": str(rec["value"]), "rule": rec["rule"],
                          "assessment": rec["assessment"], "action": rec["action"], "deviation": rec["deviation_ref"]},
                         None, data, pending)
        if sig is None:
            return None
        return self._step(db, "close_oot", "Out-of-trend record closed", record_id=rec["id"], row_version=rec["row_version"],
                          user_id=p.user_id, signature_id=sig["id"])

    def _oot_return(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "oos.approve")
        if rec["assessed_by"] == p.user_id:
            raise SegregationOfDuties("Someone other than the assessor returns the assessment.")
        reason = self._text(data, "reason", "The reason")
        return self._step(db, "return_oot", f"Assessment returned: {reason}", record_id=rec["id"], row_version=self._version(rec, data))

    def lab_tasks(self, db: Db, p: Principal) -> dict[str, list[dict]]:
        out: dict[str, list[dict]] = {}

        def rows(kind: str) -> list[dict]:
            return db.all(self.LAB_KINDS[kind][2], open_only=True, search=None)

        if can(p, "mbr.approve"):
            out["methods_to_approve"] = [r for r in rows("methods") if r["status"] == "draft" and r["author_id"] != p.user_id]
            out["studies_to_approve"] = [r for r in rows("studies") if r["status"] == "draft" and r["author_id"] != p.user_id]
        if can(p, "method.author"):
            out["methods_to_review"] = [r for r in rows("methods") if r["review_overdue"]]
        if can(p, "stability.manage") or can(p, "sample.manage"):
            out["pulls_due"] = db.all("pulls_due")
        if can(p, "oot.assess"):
            out["oot_to_assess"] = [r for r in rows("oot") if r["status"] == "open"]
        if can(p, "oos.approve"):
            out["oot_to_close"] = [r for r in rows("oot") if r["status"] == "assessed" and r["assessed_by"] != p.user_id]
        return out
