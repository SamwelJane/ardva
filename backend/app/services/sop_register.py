"""The SOP coverage register: which procedures the company needs, the signed decisions on what covers each, the
regulations behind them, and what a change of a regulation means for the SOPs. The database checks every rule again
(db/sql/0041_sop_experience.sql)."""

from __future__ import annotations

import csv
import io
import json
import uuid
from typing import Any

from app.db.base import Db
from app.domain.errors import Conflict, Forbidden, Invalid, NotFound, StaleVersion
from app.domain.policy import Principal, can, departments_for, require

from .admin import SignatureService
from .auth import AuthService
from .common import AuthState, Pending, need_reason, require_module
from .documents import readable
from .quality_records import QualityRecordsService

MODULE = "documents"
STALE = "The record was changed by someone else, or is already decided. Reload it."
OPERATIONS = {"sterile": "Sterile manufacture", "cs": "Controlled substances", "serial": "Serialisation"}
NOT_RUN = {"sterile": "No sterile manufacture at this company", "cs": "No controlled substances at this company", "serial": "No serialisation at this company"}
STATES = ("none", "being_written", "covered", "not_applicable")
HIDDEN = ("document_number", "document_title", "document_id")
NOTE = ("Covered means: a signed decision names the document, and a version of it is in use today. The percentage is covered lines out of the lines that apply; lines "
        "marked not applicable are left out. It counts documents. It does not show compliance with GMP: that takes inspection.")


def percent(covered: int, applicable: int) -> float | None:
    """Rounded down, so 100 is only ever shown when every line is covered."""
    return None if applicable == 0 else covered * 1000 // applicable / 10


def tally(rows: list[dict]) -> dict:
    n = {s: sum(r["state"] == s for r in rows) for s in STATES}
    applicable = len(rows) - n["not_applicable"]
    return {**n, "total": len(rows), "applicable": applicable, "percent": percent(n["covered"], applicable)}


def topic_state(lines: list[dict]) -> str:
    """A required topic is as far as the least advanced of its SOPs that apply: one missing SOP leaves the topic open."""
    states = {r["state"] for r in lines} - {"not_applicable"}
    if not lines:
        return "none"
    return next((s for s in ("none", "being_written", "covered") if s in states), "not_applicable")


class SopRegisterService:
    MODULE = MODULE

    def __init__(self, auth: AuthService, signatures: SignatureService, quality: QualityRecordsService) -> None:
        self.auth = auth
        self.signatures = signatures
        self.quality = quality

    # ---- helpers ------------------------------------------------------------------------------------
    @staticmethod
    def _reader(db: Db, p: Principal) -> list | None:
        """The departments whose documents the person may read; None for all."""
        require_module(db, MODULE)
        scope = departments_for(p, "docs.read")
        if scope is not None and not scope:
            raise Forbidden("You do not have permission to read documents.", details={"permission": "docs.read"})
        return None if scope is None else sorted(scope)

    @staticmethod
    def _keeper(db: Db, p: Principal) -> None:
        require_module(db, MODULE)
        require(p, "docs.manage")

    def _check(self, db: Db, state: AuthState, signature: dict, pending: Pending) -> str | None:
        return self.auth.check_signature(db, state, signature.get("password", ""), signature.get("code"), pending)

    def _sign(self, db: Db, state: AuthState, method: str, table: str, record_id: Any, version: int, content: dict, reason: str) -> Any:
        return self.signatures.sign(db, state, record_table=table, record_id=str(record_id), record_version=version, meaning="approved",
                                    content={"record": table, **content}, reason=reason, auth_method=method)["id"]

    def _rows(self, db: Db, scope: list | None, requirement_id: uuid.UUID | None = None) -> list[dict]:
        rows = db.all("coverage_lines", departments=scope, requirement_id=requirement_id)
        refs: dict[Any, list] = {}
        for x in db.all("coverage_references", requirement_id=requirement_id):
            refs.setdefault(x["requirement_id"], []).append({"code": x["reference_code"], "clause": x["clause"]})
        for r in rows:
            r["references"] = refs.get(r["id"], [])
            r["document_hidden"] = r["document_id"] is not None and not r["may_read"]
            if r["document_hidden"]:  # that the line is covered is no secret; by which document is
                r.update(dict.fromkeys(HIDDEN))
                r["decision_reason"] = None
        return rows

    def _line(self, db: Db, scope: list | None, requirement_id: uuid.UUID) -> dict:
        row = next(iter(self._rows(db, scope, requirement_id)), None)
        if row is None:
            raise NotFound("The line of the register was not found.")
        return row

    # ---- the register -------------------------------------------------------------------------------------
    def coverage(self, db: Db, p: Principal) -> dict:
        scope = self._reader(db, p)
        rows = self._rows(db, scope)
        by_topic: dict[str, list[dict]] = {}
        for r in rows:
            if r["topic_code"]:
                by_topic.setdefault(r["topic_code"], []).append(r)
        topics = []
        for t in db.all("sop_topics"):
            lines = by_topic.get(t["code"], [])
            apply = [r for r in lines if r["state"] != "not_applicable"]
            topics.append({**t, "state": topic_state(lines), "sops": len(lines), "sops_applicable": len(apply), "sops_covered": sum(r["state"] == "covered" for r in apply)})
        departments: dict[str, dict] = {}
        for d in db.all("sop_departments"):  # the standard departments are shown even while nothing is in them
            departments[d["name"]] = {"name": d["name"], "code": d["code"], "department_id": None, "lines": []}
        for r in rows:
            name = r["library_department"] or r["department_name"] or "No department yet"
            if r["department_name"] and r["department_code"] != r["library_department_code"]:
                name = r["department_name"]  # the company gave the line to another department
            d = departments.setdefault(name, {"name": name, "code": None, "department_id": None, "lines": []})
            d["department_id"] = d["department_id"] or r["department_id"]
            d["lines"].append(r)
            r["department_shown"] = name
        by_department = [{**{k: v for k, v in d.items() if k != "lines"}, **tally(d["lines"]), "review_overdue": sum(r["review_overdue"] for r in d["lines"]),
                          "impacts_open": sum(r["impacts_open"] > 0 for r in d["lines"])} for d in departments.values()]
        regulations = db.all("regulations", code=None)
        documents = [g for g in regulations if g["kind"] not in ("body", "company")]
        return {
            "rows": rows, "topics": topics, "departments": by_department,
            "topic_totals": tally(topics), "sop_totals": tally(rows),
            "references": [{k: g[k] for k in ("code", "title", "reference_no", "authority", "kind")} for g in regulations],
            "attention": {
                "to_confirm": sum(r["stage"] == "to_confirm" for r in rows), "retired": sum(r["stage"] == "obsolete" for r in rows), "late": sum(r["late"] for r in rows),
                "review_overdue": sum(r["review_overdue"] for r in rows), "unassigned": sum(r["stage"] == "required" for r in rows),
                "unsigned": sum(r["decision_basis"] == "carried_over" for r in rows), "impacts_open": sum(g["impact_id"] is not None for g in regulations),
                "references_unchecked": sum(g["status"] is None for g in documents)},
            "recent": db.all("coverage_decisions", departments=scope, requirement_id=None, limit=8),
            "can_manage": can(p, "docs.manage"), "note": NOTE}

    def line(self, db: Db, p: Principal, requirement_id: uuid.UUID) -> dict:
        scope = self._reader(db, p)
        row = self._line(db, scope, requirement_id)
        cited = {x["code"]: x["clause"] for x in row["references"]}
        refs = [{**{k: g[k] for k in ("code", "title", "reference_no", "authority", "kind", "status", "version_label", "impact_id")}, "clause": cited[g["code"]]}
                for g in db.all("regulations", code=None) if g["code"] in cited]
        topic = next((t for t in db.all("sop_topics") if t["code"] == row["topic_code"]), None)
        return {"line": row, "topic": topic, "references": refs, "decisions": db.all("coverage_decisions", departments=scope, requirement_id=requirement_id, limit=100),
                "impacts": db.all("impact_items", departments=scope, impact_id=None, requirement_id=requirement_id), "can_manage": can(p, "docs.manage")}

    def export(self, db: Db, p: Principal) -> str:
        """The register as a spreadsheet, for those who keep it. That it was taken out is in the audit trail."""
        self._keeper(db, p)
        rows = self._rows(db, self._reader(db, p))
        names = {g["code"]: g["reference_no"] for g in db.all("regulations", code=None)}
        columns = ["Topic", "SOP code", "Title", "Area", "Regulatory basis", "Department", "Shared with", "State", "Stage", "Document", "Version in use", "Effective", "Review due", "Responsible", "Wanted by",
                   "Decision", "Decided by", "Decided"]
        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow(columns)
        for r in rows:
            basis = "; ".join(names[x["code"]] + (f" {x['clause']}" if x["clause"] else "") for x in r["references"]) or r["basis"]
            line = [r["topic_code"], r["code"], r["title"], r["area"], basis, r["department_name"] or r["library_department"], ", ".join(r["shared_names"]), r["state"].replace("_", " "), r["stage"].replace("_", " "),
                    "(not open to you)" if r["document_hidden"] else r["document_number"], r["effective_version"], str(r["effective_at"] or "")[:10], r["review_due"], r["owner_name"], r["target_date"],
                    r["decision_reason"], r["decided_by_name"] or ("carried over, not signed" if r["decision_basis"] == "carried_over" else None), str(r["decided_at"] or "")[:10]]
            writer.writerow([f"'{c}" if isinstance(c, str) and c.startswith(("=", "+", "-", "@", "\t", "\r")) else c for c in line])  # no formulas  # nosemgrep: csv-writer-injection
        db.scalar("log_event", action="EXPORT", table_name="docs.sop_requirement", record_id="register", details=json.dumps({"lines": len(rows)}), reason=None)
        return out.getvalue()

    def catalogue(self, db: Db, p: Principal) -> dict:
        self._reader(db, p)
        return {"titles": db.all("catalogue"), "operations": OPERATIONS}

    def adopt(self, db: Db, state: AuthState, *, codes: list[str] | None, operations: list[str], site_id: uuid.UUID | None, signature: dict | None, pending: Pending) -> dict | None:
        """Takes library SOPs into the register. Those for work the company does not do are decided as not applicable, so that needs a signature."""
        self._keeper(db, state.principal)
        skip = {t["code"]: NOT_RUN[t["applies_when"]] for t in db.all("catalogue") if (codes is None or t["code"] in codes) and t["applies_when"] and t["applies_when"] not in operations}
        method = None
        if skip:
            if not signature:
                raise Invalid(f"{len(skip)} of these would be marked as not applying to your company. That decision needs your signature.", code="signature_required", details={"not_applicable": len(skip)})
            method = self._check(db, state, signature, pending)
            if method is None:
                return None
        added = db.all("adopt_catalogue", codes=codes, site_id=site_id)
        marked = 0
        for row in added:
            if row["catalogue_code"] in skip and method:
                self._decide(db, state, method, row["id"], row["code"], "not_applicable", None, skip[row["catalogue_code"]])
                marked += 1
        return {"added": len(added), "not_applicable": marked}

    @staticmethod
    def _references(db: Db, codes: list[str]) -> list[str]:
        known = {g["code"] for g in db.all("regulations", code=None)}
        if set(codes) - known:
            raise Invalid("Choose references from the list.", code="bad_reference")
        return sorted(set(codes))

    def add_line(self, db: Db, p: Principal, data: dict) -> dict:
        self._keeper(db, p)
        code = data["code"].strip()
        if any(r["code"].lower() == code.lower() and r["site_id"] == data["site_id"] for r in db.all("coverage_lines", departments=None, requirement_id=None)):
            raise Conflict("This code is already in the register.", code="duplicate", details={"fields": {"code": "Already used."}})
        return db.must("add_sop_requirement", **{**data, "code": code, "title": data["title"].strip(), "reference_codes": self._references(db, data["reference_codes"])})

    def update_line(self, db: Db, p: Principal, requirement_id: uuid.UUID, data: dict) -> dict:
        """Title, department, person and date. What covers the line, and whether it applies, is a signed decision."""
        self._keeper(db, p)
        row = self._line(db, None, requirement_id)
        data["reference_codes"] = self._references(db, data["reference_codes"]) if row["catalogue_code"] is None else []
        db.set_reason(need_reason(data.pop("reason")))
        out = db.scalar("update_sop_requirement", requirement_id=requirement_id, **{**data, "title": data["title"].strip()})
        db.set_reason(None)
        if out is None:
            raise StaleVersion(STALE)
        return {"row_version": out}

    # ---- decisions --------------------------------------------------------------------------------------------
    def _decide(self, db: Db, state: AuthState, method: str, requirement_id: Any, code: str, kind: str, document_id: Any, reason: str) -> Any:
        new = uuid.uuid4()
        signature_id = self._sign(db, state, method, "docs.sop_decision", new, 1, {"requirement": str(requirement_id), "code": code, "kind": kind, "document": str(document_id) if document_id else None, "reason": reason}, reason)
        db.set_reason(reason)
        db.must("add_sop_decision", decision_id=new, requirement_id=requirement_id, kind=kind, document_id=document_id, reason=reason, signature_id=signature_id)
        db.set_reason(None)
        return new

    def decide(self, db: Db, state: AuthState, requirement_id: uuid.UUID, *, kind: str, document_id: uuid.UUID | None, reason: str, signature: dict, pending: Pending) -> dict | None:
        p = state.principal
        self._keeper(db, p)
        row = db.one("coverage_line_lock", requirement_id=requirement_id)
        if row is None:
            raise NotFound("The line of the register was not found.")
        if row["decision_id"] is not None:
            raise Conflict("This SOP already has a decision. End it first, with a reason.", code="decision_open")
        reason = need_reason(reason)
        if len(reason) < 5:
            raise Invalid("Give the reason for the decision, in at least 5 characters.", code="reason_required", details={"fields": {"reason": "At least 5 characters."}})
        if kind == "document":
            if document_id is None:
                raise Invalid("Choose the document that covers this SOP.", code="bad_document", details={"fields": {"document_id": "Needed."}})
            doc = db.one("get_document", document_id=document_id)
            if doc is None:
                raise NotFound("The document was not found.")
            readable(db, p, document_id)
            if doc["status"] == "retired":
                raise Conflict("A retired document cannot cover a required SOP.", code="document_retired")
        elif document_id is not None:
            raise Invalid("A line that does not apply has no document.", code="bad_document")
        method = self._check(db, state, signature, pending)
        if method is None:
            return None
        out = self._decide(db, state, method, requirement_id, row["code"], kind, document_id, reason)
        return {"id": out, "state": self._line(db, None, requirement_id)["state"]}

    def end_decision(self, db: Db, state: AuthState, decision_id: uuid.UUID, *, reason: str, row_version: int, signature: dict, pending: Pending) -> dict | None:
        self._keeper(db, state.principal)
        row = db.one("sop_decision", decision_id=decision_id)
        if row is None:
            raise NotFound("The decision was not found.")
        if row["status"] != "open" or row["row_version"] != row_version:
            raise StaleVersion(STALE)
        reason = need_reason(reason)
        if len(reason) < 5:
            raise Invalid("Say why the decision ends, in at least 5 characters.", code="reason_required", details={"fields": {"reason": "At least 5 characters."}})
        method = self._check(db, state, signature, pending)
        if method is None:
            return None
        signature_id = self._sign(db, state, method, "docs.sop_decision", decision_id, 2, {"code": row["code"], "ended": True, "reason": reason}, reason)
        db.set_reason(reason)
        out = db.scalar("end_sop_decision", decision_id=decision_id, reason=reason, signature_id=signature_id, row_version=row_version)
        db.set_reason(None)
        if out is None:
            raise StaleVersion(STALE)
        return {"row_version": out}

    # ---- regulations -------------------------------------------------------------------------------------------
    @staticmethod
    def _shown(g: dict) -> dict:
        """The state a person sees: what the company found at its last check, or that nobody has checked yet."""
        return {**g, "state": {"body": "body_only", "company": "company_document"}.get(g["kind"]) or g["status"] or "pending"}

    def regulations(self, db: Db, p: Principal) -> dict:
        self._reader(db, p)
        rows = [self._shown(g) for g in db.all("regulations", code=None)]
        return {"rows": rows, "impacts": db.all("impacts", impact_id=None, code=None), "can_manage": can(p, "docs.manage"),
                "citations": {"topics": sum(g["topics"] for g in rows), "sops": sum(g["library_sops"] for g in rows)}}

    def _regulation(self, db: Db, code: str) -> dict:
        row = db.one("regulations", code=code)
        if row is None:
            raise NotFound("The reference was not found.")
        return row

    def regulation(self, db: Db, p: Principal, code: str) -> dict:
        scope = self._reader(db, p)
        return {"reference": self._shown(self._regulation(db, code)), "checks": db.all("regulation_checks", code=code), "lines": db.all("regulation_lines", code=code, departments=scope),
                "impacts": db.all("impacts", impact_id=None, code=code), "can_manage": can(p, "docs.manage")}

    def check_regulation(self, db: Db, p: Principal, code: str, *, status: str, version_label: str | None, note: str, **data: Any) -> dict:
        """Records what a person found at the source. Another version than the one in force opens an impact assessment; no SOP changes by itself."""
        self._keeper(db, p)
        before = self._regulation(db, code)
        if before["kind"] in ("body", "company"):
            raise Invalid("This line names an authority or a company rule, not a document with versions.", code="no_versions")
        label = (version_label or "").strip() or None
        if label is None and status != "revision_in_progress":
            raise Invalid("Give the version or date of the edition you found.", code="bad_version", details={"fields": {"version_label": "Needed."}})
        db.set_reason(need_reason(note))
        check = db.must("add_regulation_check", code=code, status=status, version_label=label, note=note.strip(), **data)["id"]
        old, out = before["in_force_version"], {"id": check, "impact_id": None, "impact_number": None}
        changed = status in ("newer_version", "superseded") or (status == "in_force" and old is not None and old != label)
        if changed and not any(m["new_version"] == label for m in db.all("impacts", impact_id=None, code=code)):
            db.run("ensure_numbering", key="documents.regulation_impact", pattern="RIA-{YYYY}-{SEQ:3}")
            m = db.must("open_impact", number=db.scalar("issue_number", key="documents.regulation_impact", department_id=None, site_id=None), code=code, check_id=check, old_version=old, new_version=label)
            db.run("fill_impact", impact_id=m["id"], code=code)
            out.update(impact_id=m["id"], impact_number=m["number"])
        db.set_reason(None)
        return out

    # ---- impact assessments ------------------------------------------------------------------------------------
    def _impact(self, db: Db, impact_id: uuid.UUID) -> dict:
        row = db.one("impacts", impact_id=impact_id, code=None)
        if row is None:
            raise NotFound("The impact assessment was not found.")
        return row

    def impact(self, db: Db, p: Principal, impact_id: uuid.UUID) -> dict:
        scope = self._reader(db, p)
        modules = {m["code"] for m in db.all("enabled_modules")}
        return {"impact": self._impact(db, impact_id), "items": db.all("impact_items", departments=scope, impact_id=impact_id, requirement_id=None),
                "signatures": db.all("signatures_for_record", record_table="docs.regulation_impact", record_id=str(impact_id)),
                "can": {"manage": can(p, "docs.manage"), "propose": "quality" in modules and can(p, "change.propose"), "see_changes": "quality" in modules and can(p, "quality.read")}}

    def decide_impact(self, db: Db, p: Principal, impact_id: uuid.UUID, *, items: list[dict], decision: str, rationale: str) -> dict:
        self._keeper(db, p)
        if self._impact(db, impact_id)["status"] != "open":
            raise Conflict("The assessment is closed.", code="impact_closed")
        rationale = need_reason(rationale)
        db.set_reason(rationale)
        for i in items:
            if db.scalar("decide_impact_item", impact_id=impact_id, item_id=i["id"], row_version=i["row_version"], decision=decision, rationale=rationale) is None:
                raise StaleVersion(STALE)
        db.set_reason(None)
        return {"decided": len(items)}

    def change_for_impact(self, db: Db, p: Principal, impact_id: uuid.UUID, *, item_ids: list[uuid.UUID], number: str | None, proposal: dict | None) -> dict:
        """Raises a change request in the eQMS for SOPs that must be revised, or names one that exists. The change is assessed and approved there."""
        self._keeper(db, p)
        m = self._impact(db, impact_id)
        if m["status"] != "open":
            raise Conflict("The assessment is closed.", code="impact_closed")
        if number:
            require_module(db, "quality")
            change = db.one("change_by_number", number=number.strip())
            if change is None:
                raise Invalid("No change request has that number.", code="bad_link", details={"fields": {"number": "Not found."}})
            if change["status"] in ("closed", "rejected"):
                raise Conflict(f"{change['number']} is {change['status']}. Name an open change request.", code="change_closed")
        elif proposal:
            change = self.quality.create(db, p, "changes", {**proposal, "change_type": "document"})
        else:
            raise Invalid("Describe the change, or name the change request.", code="bad_link")
        db.set_reason(f"Change request for {m['number']}")
        linked = db.all("link_impact_change", impact_id=impact_id, item_ids=[str(i) for i in item_ids], change_id=change["id"])
        db.set_reason(None)
        if len(linked) != len(set(item_ids)):
            raise Conflict("A change is raised for SOPs marked for revision that have none yet. Reload the assessment.", code="bad_items")
        return {"id": change["id"], "number": change["number"]}

    def close_impact(self, db: Db, state: AuthState, impact_id: uuid.UUID, *, conclusion: str, row_version: int, signature: dict, pending: Pending) -> dict | None:
        self._keeper(db, state.principal)
        m = self._impact(db, impact_id)
        if m["status"] != "open" or m["row_version"] != row_version:
            raise StaleVersion(STALE)
        if m["decided"] < m["lines"]:
            raise Conflict(f"{m['lines'] - m['decided']} SOPs still need a decision.", code="undecided")
        conclusion = conclusion.strip()
        method = self._check(db, state, signature, pending)
        if method is None:
            return None
        signature_id = self._sign(db, state, method, "docs.regulation_impact", impact_id, row_version, {"number": m["number"], "new_version": m["new_version"], "conclusion": conclusion}, conclusion[:500])
        db.set_reason(conclusion[:500])
        out = db.scalar("regulation_close_impact", impact_id=impact_id, conclusion=conclusion, signature_id=signature_id, row_version=row_version)
        db.set_reason(None)
        if out is None:
            raise StaleVersion(STALE)
        return {"row_version": out}

    # ---- the SOPs of the departments ------------------------------------------------------------------------------
    def department_sops(self, db: Db, p: Principal) -> dict:
        scope = self._reader(db, p)
        return {"rows": db.all("department_sops", departments=scope), "my_department": db.scalar("my_department"), "can_author": can(p, "docs.author") or bool(departments_for(p, "docs.author"))}

    # ---- the page of one document -----------------------------------------------------------------------------------
    def context(self, db: Db, p: Principal, document_id: uuid.UUID) -> dict:
        """What stands around a document: the lines it answers, the regulations, training on it and quality events about it."""
        self._reader(db, p)
        if db.one("get_document", document_id=document_id) is None:
            raise NotFound("The document was not found.")
        readable(db, p, document_id)
        modules = {m["code"] for m in db.all("enabled_modules")}
        out: dict[str, Any] = {"lines": db.all("document_lines", document_id=document_id), "references": db.all("document_references", document_id=document_id), "training": None, "events": None,
                               "can_link": self._may_link(p), "can_report": "quality" in modules and can(p, "deviation.report"), "can_manage": can(p, "docs.manage")}
        if "training" in modules:
            seen = departments_for(p, "training.read")
            out["training"] = {"mine": db.one("document_training_mine", document_id=document_id), "numbers": None, "waiting": [], "activities": []}
            if seen is None or seen:
                depts = None if seen is None else sorted(seen)
                out["training"].update(numbers=db.one("document_training", document_id=document_id, scope=depts), waiting=db.all("document_training_waiting", document_id=document_id, scope=depts),
                                       activities=db.all("document_activities", document_id=document_id) if seen is None else [], scoped=seen is not None)
        if "quality" in modules and can(p, "quality.read"):
            out["events"] = db.all("document_events", document_id=document_id)
        return out

    @staticmethod
    def _may_link(p: Principal) -> bool:
        return can(p, "quality.read") and (can(p, "docs.manage") or can(p, "docs.author") or can(p, "docs.review"))

    def link_event(self, db: Db, p: Principal, document_id: uuid.UUID, *, number: str, note: str) -> dict:
        self._reader(db, p)
        require_module(db, "quality")
        readable(db, p, document_id)
        if not self._may_link(p):
            raise Forbidden("Linking a quality event needs the right to read quality records and to work on documents.", details={"permission": "quality.read"})
        hit = db.one("quality_event_by_number", number=number.strip())
        if hit is None:
            raise Invalid("No deviation, CAPA or change request has that number.", code="bad_link", details={"fields": {"number": "Not found."}})
        db.set_reason(need_reason(note))
        out = db.must("add_document_event", document_id=document_id, note=note.strip(), **{f: hit["id"] if hit["field"] == f else None for f in ("deviation_id", "capa_id", "change_id")})
        db.set_reason(None)
        return out

    def unlink_event(self, db: Db, p: Principal, document_id: uuid.UUID, link_id: uuid.UUID, reason: str) -> None:
        self._reader(db, p)
        readable(db, p, document_id)
        if not self._may_link(p):
            raise Forbidden("Taking off a link needs the right to read quality records and to work on documents.", details={"permission": "quality.read"})
        db.set_reason(need_reason(reason))
        if db.scalar("end_document_event", document_id=document_id, link_id=link_id) is None:
            raise StaleVersion(STALE)
        db.set_reason(None)

    # ---- tasks ---------------------------------------------------------------------------------------------------------
    def tasks(self, db: Db, p: Principal) -> dict:
        if not can(p, "docs.manage"):
            return {"coverage_to_confirm": [], "impacts_to_close": []}
        lines = db.all("coverage_lines", departments=None, requirement_id=None)
        return {"coverage_to_confirm": [{k: r[k] for k in ("id", "code", "title", "document_number")} for r in lines if r["stage"] == "to_confirm"][:50],
                "impacts_to_close": [{k: m[k] for k in ("id", "number", "reference_no", "new_version", "lines", "decided")} for m in db.all("impacts", impact_id=None, code=None) if m["status"] == "open"]}
