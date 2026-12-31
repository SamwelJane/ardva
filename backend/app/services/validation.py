"""Validation testing in the system (Data analytics module; db/sql/0029_validation.sql).

The client's validation lead prepares a protocol from a client pack template (app/validation/pq_templates.py) or
blank, adapts its scripts while it is a draft, and QA approves it with a signature. Testers then execute each
script: they record the actual result of every step in order (pass, fail, or not applicable with the reason),
raise a test deviation for each failed step, and sign the run as executed. QA closes the test deviations (impact,
cause, resolution, whether a retest is needed) and finally closes the protocol with its result and conclusion;
the report prints as PDF/A from the records.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import uuid
from typing import Any

from app.db.base import Db
from app.domain.errors import Conflict, Invalid, SegregationOfDuties
from app.domain.policy import Principal, can, require
from app.output.pdfa import LABEL as PDFA_LABEL
from app.output.render import validation_report_pdf
from app.validation.pq_templates import TEMPLATES, VERSION

from .common import log, require_module
from .records_base import RecordsBase


def _steps(raw: Any) -> list[dict]:
    if not isinstance(raw, list) or not raw:
        raise Invalid("A script needs at least one step.", code="bad_steps", details={"fields": {"steps": "Add a step."}})
    out = []
    for i, st in enumerate(raw, 1):
        action, expected = (st.get("action") or "").strip(), (st.get("expected") or "").strip()
        if len(action) < 2 or len(expected) < 2:
            raise Invalid(f"Step {i} needs an action and an expected result.", code="bad_steps", details={"fields": {"steps": f"Step {i}."}})
        out.append({"seq": i, "action": action, "expected": expected})
    return out


class ValidationService(RecordsBase):
    MODULE = "analytics"
    READ = "analytics.read"
    KINDS = {"protocols": ("val.protocol", "get_protocol", "list_protocols", "val.protocol", ""),
             "runs": ("val.run", "get_run", "list_runs", "val.run", ""),
             "test_deviations": ("val.test_deviation", "get_test_deviation", "list_test_deviations", "val.test_deviation", "")}
    CREATE_PERMISSION = {"protocols": "val.author"}

    def setup(self) -> None:
        self._creators = {"protocols": self._create}
        self._actions = {("protocols", "add_script"): self._add_script, ("protocols", "edit_script"): self._edit_script,
                         ("protocols", "approve"): self._approve, ("protocols", "start_run"): self._start_run,
                         ("protocols", "close"): self._close, ("protocols", "cancel"): self._cancel,
                         ("runs", "record_step"): self._record_step, ("runs", "raise_deviation"): self._raise_deviation,
                         ("runs", "complete"): self._complete, ("runs", "invalidate"): self._invalidate,
                         ("test_deviations", "close"): self._close_deviation}

    def templates(self, db: Db, p: Principal) -> list[dict]:
        require_module(db, self.MODULE)
        require(p, self.READ)
        return [{"code": code, "title": t["title"], "purpose": t["purpose"], "scope": t["scope"], "version": VERSION,
                 "scripts": len(t["scripts"]), "steps": sum(len(s["steps"]) for s in t["scripts"])} for code, t in TEMPLATES.items()]

    def children(self, db: Db, kind: str, rec: dict) -> dict[str, list]:
        if kind == "protocols":
            return {"scripts": db.all("protocol_scripts", protocol_id=rec["id"]), "runs": db.all("protocol_runs", protocol_id=rec["id"]),
                    "deviations": db.all("protocol_deviations", protocol_id=rec["id"])}
        if kind == "runs":
            done = {r["step_seq"]: r for r in db.all("run_steps", run_id=rec["id"])}
            steps = rec["steps"] if isinstance(rec["steps"], list) else json.loads(rec["steps"])
            devs = [d for d in db.all("protocol_deviations", protocol_id=rec["protocol_id"]) if d["run_id"] == rec["id"]]
            return {"steps": [{**st, **({k: v for k, v in done[st["seq"]].items() if k != "step_seq"} if st["seq"] in done else {})} for st in steps],
                    "deviations": devs}
        return {}

    # ---- protocols ----------------------------------------------------------------------------------
    def _create(self, db: Db, p: Principal, data: dict) -> dict:
        code = (data.get("template_code") or "").strip() or None
        if code:
            if code not in TEMPLATES:
                raise self._bad("template_code", "Choose a template from the client pack.")
            t = TEMPLATES[code]
            fields = {"kind": "PQ", "title": t["title"], "purpose": t["purpose"], "scope": t["scope"], "acceptance": t["acceptance"]}
        else:
            fields = {k: self._text(data, k, k.capitalize(), 5) for k in ("title", "purpose", "scope", "acceptance")}
            fields["kind"] = data.get("kind") or "PQ"
            if fields["kind"] not in ("IQ", "OQ", "PQ", "UAT"):
                raise self._bad("kind", "Choose IQ, OQ, PQ or UAT.")
        db.set_reason(f"Protocol prepared{' from template ' + code if code else ''}")
        out = db.must("create_protocol", **fields, template_code=code, template_version=VERSION if code else None, user_id=p.user_id)
        if code:
            for seq, sc in enumerate(TEMPLATES[code]["scripts"], 1):
                db.must("add_script", protocol_id=out["id"], seq=seq, title=sc["title"], objective=sc["objective"],
                        requirement_refs="{" + ",".join(sc["requirement_refs"]) + "}", risk=sc["risk"], prerequisites=sc["prerequisites"],
                        steps=json.dumps(sc["steps"]))
        db.set_reason(None)
        return out

    def _author_only(self, p: Principal, rec: dict) -> None:
        require(p, "val.author")
        if rec["status"] != "draft":
            raise Conflict("Scripts change only while the protocol is a draft.", code="record_locked")

    def _script_fields(self, data: dict) -> dict:
        risk = data.get("risk")
        if risk not in ("H", "M", "L"):
            raise self._bad("risk", "Choose the risk: H, M or L.")
        refs = [r.strip().upper() for r in (data.get("requirement_refs") or []) if r.strip()]
        return {"title": self._text(data, "title", "The title"), "objective": self._text(data, "objective", "The objective"),
                "requirement_refs": "{" + ",".join(refs) + "}", "risk": risk, "prerequisites": (data.get("prerequisites") or "").strip() or None,
                "steps": json.dumps(_steps(data.get("steps")))}

    def _add_script(self, db, state, rec, data, pending):
        self._author_only(state.principal, rec)
        self._version(rec, data)
        seq = 1 + max([s["seq"] for s in db.all("protocol_scripts", protocol_id=rec["id"])] or [0])
        db.set_reason(f"{rec['number']}: script {seq} added")
        out = db.must("add_script", protocol_id=rec["id"], seq=seq, **self._script_fields(data))
        db.set_reason(None)
        return out

    def _edit_script(self, db, state, rec, data, pending):
        self._author_only(state.principal, rec)
        return self._step(db, "update_script", f"{rec['number']}: script changed", script_id=data.get("script_id"), protocol_id=rec["id"],
                          **self._script_fields(data))

    def _approve(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "val.approve")
        if rec["author_id"] == p.user_id:
            raise SegregationOfDuties("QA approves the protocol, not its author.")
        scripts = db.all("protocol_scripts", protocol_id=rec["id"])
        if not scripts:
            raise Conflict("Add at least one script first.", code="no_scripts")
        content = {"number": rec["number"], "title": rec["title"],
                   "scripts_sha256": hashlib.sha256(json.dumps([[s["seq"], s["title"], s["steps"]] for s in scripts], default=str).encode()).hexdigest()}
        sig = self._sign(db, state, "val.protocol", rec["id"], rec["row_version"], "approved", content, None, data, pending)
        if sig is None:
            return None
        return self._step(db, "approve_protocol", f"{rec['number']} approved for execution", record_id=rec["id"], user_id=p.user_id,
                          signature_id=sig["id"], row_version=self._version(rec, data))

    def _start_run(self, db, state, rec, data, pending):
        require(state.principal, "val.execute")
        if rec["status"] != "approved":
            raise Conflict("Scripts are executed after the protocol is approved.", code="not_approved")
        env = self._text(data, "environment", "The environment", 2)
        db.set_reason(f"{rec['number']}: run started")
        out = db.one("start_val_run", script_id=data.get("script_id"), protocol_id=rec["id"], environment=env, user_id=state.principal.user_id)
        db.set_reason(None)
        if out is None:
            raise self._bad("script_id", "Choose a script of this protocol.")
        return out

    def _close(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "val.approve")
        if rec["author_id"] == p.user_id:
            raise SegregationOfDuties("QA closes the protocol, not its author.")
        result = data.get("result")
        if result not in ("accepted", "not_accepted"):
            raise self._bad("result", "Choose accepted or not accepted.")
        conclusion = self._text(data, "conclusion", "The conclusion", 10)
        sig = self._sign(db, state, "val.protocol", rec["id"], rec["row_version"], "approved",
                         {"number": rec["number"], "result": result, "conclusion": conclusion}, conclusion, data, pending)
        if sig is None:
            return None
        return self._step(db, "close_protocol", f"{rec['number']} closed: {result.replace('_', ' ')}", record_id=rec["id"], result=result,
                          conclusion=conclusion, user_id=p.user_id, signature_id=sig["id"], row_version=self._version(rec, data))

    def _cancel(self, db, state, rec, data, pending):
        require(state.principal, "val.author")
        reason = self._text(data, "reason", "The reason", 5)
        return self._step(db, "cancel_protocol", f"{rec['number']} cancelled: {reason}", record_id=rec["id"], reason=reason,
                          row_version=self._version(rec, data))

    # ---- runs ---------------------------------------------------------------------------------------
    def _mine(self, p: Principal, rec: dict) -> None:
        require(p, "val.execute")
        if rec["tester_id"] != p.user_id:
            raise SegregationOfDuties("Only the tester of this run records its steps.")
        if rec["status"] != "in_progress":
            raise Conflict("This run is finished.", code="record_locked")

    def _record_step(self, db, state, rec, data, pending):
        self._mine(state.principal, rec)
        result = data.get("result")
        if result not in ("pass", "fail", "na"):
            raise self._bad("result", "Choose pass, fail or not applicable.")
        actual = self._text(data, "actual", "The actual result", 2)
        db.set_reason(f"{rec['number']}: step {data.get('step_seq')} recorded")
        out = db.must("record_run_step", run_id=rec["id"], step_seq=data.get("step_seq"), actual=actual, result=result,
                      evidence_file=data.get("evidence_file"), user_id=state.principal.user_id)
        db.set_reason(None)
        return out

    def _raise_deviation(self, db, state, rec, data, pending):
        require(state.principal, "val.execute")
        classification = data.get("classification")
        if classification not in ("minor", "major", "critical"):
            raise self._bad("classification", "Choose minor, major or critical.")
        db.set_reason(f"{rec['number']}: test deviation raised")
        out = db.must("raise_test_deviation", protocol_id=rec["protocol_id"], run_id=rec["id"], step_seq=data.get("step_seq"),
                      description=self._text(data, "description", "The description", 5), classification=classification, user_id=state.principal.user_id)
        db.set_reason(None)
        return out

    def _complete(self, db, state, rec, data, pending):
        self._mine(state.principal, rec)
        steps = db.all("run_steps", run_id=rec["id"])
        total = len(rec["steps"] if isinstance(rec["steps"], list) else json.loads(rec["steps"]))
        if len(steps) < total:
            raise Conflict(f"Record every step first ({len(steps)} of {total}).", code="steps_missing")
        status = "failed" if any(s["result"] == "fail" for s in steps) else "passed"
        sig = self._sign(db, state, "val.run", rec["id"], rec["row_version"], "executed",
                         {"run": rec["number"], "result": status, "steps": [[s["step_seq"], s["result"], s["actual"]] for s in steps]}, None, data, pending)
        if sig is None:
            return None
        out = self._step(db, "complete_run", f"{rec['number']} {status}", record_id=rec["id"], status=status, signature_id=sig["id"],
                         row_version=self._version(rec, data))
        return {**out, "status": status}

    def _invalidate(self, db, state, rec, data, pending):
        p = state.principal
        if not (can(p, "val.approve") or rec["tester_id"] == p.user_id):
            raise SegregationOfDuties("The tester or QA invalidates a run.")
        reason = self._text(data, "reason", "The reason", 5)
        return self._step(db, "invalidate_run", f"{rec['number']} invalidated: {reason}", record_id=rec["id"], reason=reason,
                          row_version=self._version(rec, data))

    # ---- test deviations ----------------------------------------------------------------------------
    def _close_deviation(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "val.approve")
        if rec["raised_by"] == p.user_id:
            raise SegregationOfDuties("QA closes the test deviation, not the person who raised it.")
        if not isinstance(data.get("retest_required"), bool):
            raise self._bad("retest_required", "Say whether a retest is needed.")
        fields = {k: self._text(data, k, label, 5) for k, label in (("impact", "The impact"), ("root_cause", "The cause"), ("resolution", "The resolution"))}
        sig = self._sign(db, state, "val.test_deviation", rec["id"], rec["row_version"], "approved",
                         {"number": rec["number"], **fields, "retest_required": data["retest_required"]}, None, data, pending)
        if sig is None:
            return None
        return self._step(db, "close_test_deviation", f"{rec['number']} closed", record_id=rec["id"], **fields,
                          retest_required=data["retest_required"], quality_deviation=(data.get("quality_deviation") or "").strip() or None,
                          user_id=p.user_id, signature_id=sig["id"], row_version=self._version(rec, data))

    # ---- report and tasks ---------------------------------------------------------------------------
    def report(self, db: Db, p: Principal, record_id: uuid.UUID, layout) -> tuple[str, bytes]:
        require_module(db, self.MODULE)
        require(p, self.READ)
        rec = self._record(db, "protocols", record_id)
        kids = self.children(db, "protocols", rec)
        steps = {r["id"]: db.all("run_steps", run_id=r["id"]) for r in kids["runs"]}
        sigs = db.all("signatures_for_record", record_table="val.protocol", record_id=str(record_id))
        now = dt.datetime.now(dt.timezone.utc)
        pdf = validation_report_pdf(layout=layout, protocol=rec, scripts=kids["scripts"], runs=kids["runs"], steps=steps,
                                    deviations=kids["deviations"], signatures=sigs, printed_by=f"{p.full_name} ({p.username})", printed_at=now)
        log(db, "VALIDATION_REPORT_PRINTED", table="val.protocol", record=record_id,
            details={"number": rec["number"], "status": rec["status"], "format": PDFA_LABEL, "sha256": hashlib.sha256(pdf).hexdigest()})
        return f"{rec['number']}-report.pdf", pdf

    def tasks(self, db: Db, p: Principal) -> dict[str, list[dict]]:
        out: dict[str, list[dict]] = {}
        if can(p, "val.approve"):
            out["protocols_to_approve"] = [r for r in db.all("protocols_to_approve") if r["author_id"] != p.user_id]
            out["test_deviations_to_close"] = [r for r in db.all("test_deviations_to_close") if r["raised_by"] != p.user_id]
        if can(p, "val.execute"):
            out["runs_in_progress"] = db.all("my_open_runs", user_id=p.user_id)
        return out
