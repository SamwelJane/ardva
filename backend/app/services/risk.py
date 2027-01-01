"""Quality risk assessments (ICH Q9): failure modes scored with the scales of the
company's QMS settings, kept with the assessment so a later change of the
settings does not change an old score."""

from __future__ import annotations

import json
from typing import Any

from app.db.base import Db
from app.domain.company_config import QmsSettings, Risk, starting_settings
from app.domain.errors import Invalid, NotFound
from app.domain.policy import Principal, can, require

from .common import AuthState, Pending, need_reason
from .configuration import settings_now
from .records_base import RecordsBase

TABLE = "quality.risk_assessment"
LINE = ("step", "failure_mode", "effect", "cause", "controls", "severity", "occurrence", "detectability", "action", "capa_id")


class RiskService(RecordsBase):
    MODULE = "quality"
    READ = "quality.read"
    KINDS = {"assessments": (TABLE, "get_risk", "list_risks", "quality.risk", "QRM-{YYYY}-{SEQ:4}")}
    CREATE_PERMISSION = {"assessments": "risk.manage"}

    def setup(self) -> None:
        self._creators["assessments"] = self._create
        for name in ("save", "add_line", "save_line", "remove_line", "after", "submit", "return", "approve", "close", "cancel"):
            self._actions[("assessments", name)] = getattr(self, f"_{name}")

    def children(self, db: Db, kind: str, rec: dict) -> dict[str, list]:
        risk = Risk.model_validate(rec["scales"])
        lines = db.all("risk_lines", record_id=rec["id"])
        for x in lines:
            x["band"] = risk.band(x["score"]).model_dump()
            x["after_band"] = risk.band(x["after_score"]).model_dump() if x["after_score"] else None
        return {"lines": lines, "team": db.all("people_named", ids=rec["team"]), "scales": [rec["scales"]]}

    def scales(self, db: Db, p: Principal) -> dict:
        require(p, self.READ)
        return self._scales(db).model_dump()

    @staticmethod
    def _scales(db: Db) -> Risk:
        return (settings_now(db) or QmsSettings.model_validate(starting_settings())).risk

    def _values(self, db: Db, data: dict) -> dict[str, Any]:
        for person in data["team"]:
            self._person(db, person, "member of the team")
        return {"title": data["title"].strip(), "source": data["source"], "source_ref": (data.get("source_ref") or "").strip() or None, "purpose": data["purpose"].strip(), "scope": data["scope"].strip(),
                "references_used": (data.get("references_used") or "").strip(), "department_id": data.get("department_id"), "team": [str(x) for x in data["team"]]}

    def _create(self, db: Db, p: Principal, data: dict) -> dict:
        out = db.must("create_risk", number=self._number(db, "assessments", data.get("department_id")), scales=json.dumps(self._scales(db).model_dump()), created_by=p.user_id, **self._values(db, data))
        return {"id": out["id"], "number": out["number"]}

    @staticmethod
    def _owner(state: AuthState, rec: dict) -> None:
        require(state.principal, "risk.manage")

    def _save(self, db: Db, state: AuthState, rec: dict, data: dict, pending: Pending) -> dict:
        self._owner(state, rec)
        self._version(rec, data)
        return self._step(db, "save_risk", "Risk assessment edited", record_id=rec["id"], row_version=data["row_version"], conclusion=(data.get("conclusion") or "").strip() or None,
                          communication=(data.get("communication") or "").strip() or None, **self._values(db, data))

    @staticmethod
    def _line_values(data: dict) -> dict:
        return {k: (v.strip() if isinstance(v := data.get(k), str) else v) for k in LINE}

    def _add_line(self, db: Db, state: AuthState, rec: dict, data: dict, pending: Pending) -> dict:
        self._owner(state, rec)
        return db.must("add_risk_line", record_id=rec["id"], **self._line_values(data))

    def _child(self, db: Db, rec: dict, data: dict) -> dict:
        row = next((x for x in db.all("risk_lines", record_id=rec["id"]) if x["id"] == data["child_id"]), None)
        if row is None:
            raise NotFound("The line was not found.")
        return row

    def _save_line(self, db: Db, state: AuthState, rec: dict, data: dict, pending: Pending) -> dict:
        self._owner(state, rec)
        self._child(db, rec, data)
        return self._step(db, "save_risk_line", "Line of the risk assessment edited", child_id=data["child_id"], row_version=data["row_version"], **self._line_values(data))

    def _remove_line(self, db: Db, state: AuthState, rec: dict, data: dict, pending: Pending) -> dict:
        self._owner(state, rec)
        self._child(db, rec, data)
        return self._step(db, "remove_risk_line", "Line taken out of the risk assessment", child_id=data["child_id"], row_version=data["row_version"])

    def _after(self, db: Db, state: AuthState, rec: dict, data: dict, pending: Pending) -> dict:
        self._owner(state, rec)
        self._child(db, rec, data)
        return self._step(db, "score_risk_after", "Scored again after the action", child_id=data["child_id"], row_version=data["row_version"], capa_id=data.get("capa_id"),
                          severity=data["severity"], occurrence=data["occurrence"], detectability=data["detectability"])

    def _content(self, db: Db, rec: dict) -> dict:
        return {"number": rec["number"], "title": rec["title"], "purpose": rec["purpose"], "scope": rec["scope"], "conclusion": rec["conclusion"],
                "lines": [[x[k] if k != "capa_id" else x["capa_number"] for k in LINE] + [x["score"], x["after_score"]] for x in db.all("risk_lines", record_id=rec["id"])]}

    def _signed(self, db: Db, state: AuthState, rec: dict, data: dict, pending: Pending, meaning: str, query: str, why: str) -> dict | None:
        version = self._version(rec, data)
        sig = self._sign(db, state, TABLE, rec["id"], version, meaning, self._content(db, rec), (data.get("comment") or "").strip() or None, data, pending)
        if sig is None:
            return None
        return {**self._step(db, query, why, record_id=rec["id"], row_version=version, signature_id=sig["id"]), "signature": sig}

    def _submit(self, db: Db, state: AuthState, rec: dict, data: dict, pending: Pending) -> dict | None:
        self._owner(state, rec)
        if not (rec["conclusion"] or "").strip():
            raise Invalid("Write the conclusion before sending the assessment for approval.", code="bad_record")
        return self._signed(db, state, rec, data, pending, "authored", "submit_risk", "Risk assessment sent for approval")

    def _return(self, db: Db, state: AuthState, rec: dict, data: dict, pending: Pending) -> dict:
        require(state.principal, "risk.approve")
        return self._step(db, "return_risk", need_reason(data.get("reason")), record_id=rec["id"], row_version=self._version(rec, data))

    def _approve(self, db: Db, state: AuthState, rec: dict, data: dict, pending: Pending) -> dict | None:
        require(state.principal, "risk.approve")
        return self._signed(db, state, rec, data, pending, "approved", "approve_risk", "Risk assessment approved")

    def _close(self, db: Db, state: AuthState, rec: dict, data: dict, pending: Pending) -> dict | None:
        require(state.principal, "risk.approve")
        return self._signed(db, state, rec, data, pending, "verified", "close_risk", "Actions done and risks scored again")

    def _cancel(self, db: Db, state: AuthState, rec: dict, data: dict, pending: Pending) -> dict:
        self._owner(state, rec)
        return self._step(db, "cancel_risk", need_reason(data.get("reason")), record_id=rec["id"], row_version=self._version(rec, data))

    def tasks(self, db: Db, p: Principal) -> dict:
        rows = db.all("list_risks", open_only=True, search=None) if can(p, "risk.approve") or can(p, "risk.manage") else []
        return {"risks_to_approve": [r for r in rows if r["status"] == "in_review" and can(p, "risk.approve") and r["created_by"] != p.user_id and p.user_id not in r["team"]],
                "risks_to_finish": [r for r in rows if r["status"] == "draft" and r["created_by"] == p.user_id]}

