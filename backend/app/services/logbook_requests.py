"""The company's side of a logbook request: asking Ardva for a logbook, answering questions, and deciding on what Ardva
prepared. Taking an adaptation over makes a draft format in the company's own register; it goes into use only when the
company's quality unit approves that draft in the usual way (services/logbooks.py approve_template)."""

from __future__ import annotations

import json
import uuid
from typing import Any

from app.db.base import Db
from app.domain.errors import Conflict, Forbidden, Invalid, NotFound, StaleVersion
from app.domain.logbook_compare import compare
from app.domain.policy import Principal, can, require
from app.output.format_sample import checked, sample_page

from .audit_files import FileService
from .common import log, require_module
from .logbook_formats import logo_of
from .logbooks import LogbookService

MODULE = "documents"
FIELDS = ("kind", "title", "description", "reason", "proposed", "justification", "site_id", "department_id", "procedure", "keeping", "priority", "needed_by", "library_id", "template_code")
OPEN = ("draft", "submitted", "received", "under_review", "info_requested", "accepted")


class LogbookRequestService:
    MODULE = MODULE

    def __init__(self, logbooks: LogbookService, files: FileService) -> None:
        self.logbooks = logbooks
        self.files = files

    @staticmethod
    def _see(db: Db, p: Principal) -> None:
        require_module(db, MODULE)
        if not any(can(p, x) for x in ("logbook.request", "logbook.design", "logbook.approve")):
            require(p, "logbook.request")

    def list(self, db: Db, p: Principal) -> dict:
        self._see(db, p)
        return {"requests": db.all("my_requests"), "adaptations": db.all("my_adaptations"), "may_request": can(p, "logbook.request"), "may_design": can(p, "logbook.design")}

    def _get(self, db: Db, request_id: uuid.UUID) -> dict:
        r = db.one("my_request", request_id=request_id)
        if r is None:
            raise NotFound("The request was not found.")
        return r

    def get(self, db: Db, p: Principal, request_id: uuid.UUID) -> dict:
        self._see(db, p)
        r = self._get(db, request_id)
        r.pop("assigned_to", None)
        return {**r, "files": db.all("request_files", ids=r["attachments"]), "events": db.all("request_events", request_id=request_id),
                "adaptations": [a for a in db.all("my_adaptations") if a["request_id"] == request_id], "may_request": can(p, "logbook.request"), "may_design": can(p, "logbook.design")}

    def _values(self, db: Db, data: dict) -> dict:
        row: dict[str, Any] = {k: (v.strip() if isinstance(v := data.get(k), str) else v) for k in FIELDS}
        site = next((s for s in db.all("org_sites") if s["id"] == row["site_id"]), None)
        dept = next((d for d in db.all("org_departments") if d["id"] == row["department_id"]), None)
        if (row["site_id"] and site is None) or (row["department_id"] and dept is None):
            raise Invalid("The site or department was not found.")
        if row["kind"] not in ("new", "department", "site", "other") and not row["template_code"]:
            raise Invalid("Name the logbook format this is about.", details={"fields": {"template_code": "Choose the format to change."}})
        if row["template_code"] and db.one("effective_template", code=row["template_code"]) is None:
            raise Invalid("There is no approved format with that code.", details={"fields": {"template_code": "Choose an approved format."}})
        if row["library_id"] and db.one("library_entry", library_id=row["library_id"]) is None:
            raise Invalid("That logbook is not in the standard library.", details={"fields": {"library_id": "Choose one from the library."}})
        if row["priority"] == "urgent" and len(row["justification"] or "") < 5:
            raise Invalid("Say why this is urgent.", details={"fields": {"justification": "Needed for an urgent request."}})
        ids = list(dict.fromkeys(data.get("attachments") or []))
        if len(db.all("request_files", ids=ids)) != len(ids) or not all(db.scalar("may_read_file", file_id=i) for i in ids):
            raise Invalid("A file you attached was not found.")
        return {**row, "proposed": row["proposed"] or "", "justification": row["justification"] or "", "procedure": row["procedure"] or "", "template_code": row["template_code"] or None, "library_id": row["library_id"] or None,
                "site": site["name"] if site else "", "department": dept["name"] if dept else "", "attachments": ids}

    def _said(self, db: Db, p: Principal, r: dict, action: str, *, to: str | None = None, message: str | None = None) -> None:
        db.run("add_request_event", tenant_id=r["tenant_id"], request_id=r["id"], side="company", actor=p.full_name, staff_id=None, user_id=p.user_id, action=action, from_status=r["status"] if to else None,
               to_status=to, message=(message or "").strip() or None, internal=False)

    def create(self, db: Db, p: Principal, data: dict) -> dict:
        require_module(db, MODULE)
        require(p, "logbook.request")
        out = db.must("add_request", user_id=p.user_id, user_name=p.full_name, **self._values(db, data))
        log(db, "LOGBOOK_REQUEST_CREATED", table="platform.logbook_request", record=out["id"], details={"number": out["number"]})
        return out

    def save(self, db: Db, p: Principal, request_id: uuid.UUID, data: dict) -> dict:
        require(p, "logbook.request")
        self._get(db, request_id)
        out = db.scalar("save_request", request_id=request_id, row_version=data["row_version"], **self._values(db, data))
        if out is None:
            raise StaleVersion("The request was changed by someone else. Reload it.")
        log(db, "LOGBOOK_REQUEST_CHANGED", table="platform.logbook_request", record=request_id)
        return {"row_version": out}

    def _move(self, db: Db, p: Principal, r: dict, status: str, action: str, *, message: str | None = None, reason: str | None = None, template_id: uuid.UUID | None = None, row_version: int | None = None) -> int:
        out = db.scalar("move_request", request_id=r["id"], status=status, reason=reason, template_id=template_id, row_version=row_version or r["row_version"])
        if out is None:
            raise StaleVersion("The request was changed by someone else. Reload it.")
        self._said(db, p, r, action, to=status, message=message)
        log(db, "LOGBOOK_REQUEST_MOVED", table="platform.logbook_request", record=r["id"], details={"number": r["number"], "from": r["status"], "to": status}, reason=reason)
        return out

    def step(self, db: Db, p: Principal, request_id: uuid.UUID, *, action: str, message: str | None, row_version: int) -> dict:
        """submit, answer (to a question of Ardva), withdraw, complete."""
        require_module(db, MODULE)
        require(p, "logbook.request")
        r = self._get(db, request_id)
        if action == "submit":
            out = self._move(db, p, r, "submitted", "Sent to Ardva", message=message, row_version=row_version)
        elif action == "answer":
            if len((message or "").strip()) < 3:
                raise Invalid("Write the answer.", details={"fields": {"message": "Ardva reads this."}})
            out = self._move(db, p, r, "under_review", "Answered", message=message, row_version=row_version)
        elif action == "withdraw":
            if r["status"] not in OPEN:
                raise Conflict("A request is withdrawn before the work on it starts. Decide on the adaptation instead.", code="wrong_step")
            if len((message or "").strip()) < 5:
                raise Invalid("Say why it is withdrawn.", code="reason_required", details={"fields": {"message": "The reason."}})
            out = self._move(db, p, r, "rejected", "Withdrawn by the company", message=message, reason=f"Withdrawn: {(message or '').strip()}", row_version=row_version)
        else:
            out = self._move(db, p, r, "completed", "Closed by the company", message=message, row_version=row_version)
        return {"row_version": out}

    def say(self, db: Db, p: Principal, request_id: uuid.UUID, *, message: str) -> None:
        require_module(db, MODULE)
        require(p, "logbook.request")
        self._said(db, p, self._get(db, request_id), "Message", message=message)

    # ---- what Ardva prepared ------------------------------------------------------------------------------
    def _adaptation(self, db: Db, adaptation_id: uuid.UUID) -> dict:
        a = db.one("adaptation", adaptation_id=adaptation_id)
        if a is None:
            raise NotFound("The adaptation was not found.")
        return a

    def adaptation(self, db: Db, p: Principal, adaptation_id: uuid.UUID) -> dict:
        self._see(db, p)
        a = self._adaptation(db, adaptation_id)
        own = db.one("effective_template", code=a["template_code"]) if a["template_code"] else None
        draft = db.one("get_template", template_id=a["template_id"]) if a["template_id"] else None
        return {**a, "changes": compare(a["original"], a), "in_use": {"code": own["code"], "version_no": own["version_no"], "changes": compare({**own, **checked(own)}, a)} if own else None,
                "template": {"id": draft["id"], "code": draft["code"], "version_no": draft["version_no"], "status": draft["status"]} if draft else None,
                "may_take_over": can(p, "logbook.design"), "may_refuse": can(p, "logbook.request") or can(p, "logbook.approve")}

    def page(self, db: Db, p: Principal, adaptation_id: uuid.UUID) -> bytes:
        self._see(db, p)
        a = self._adaptation(db, adaptation_id)
        return sample_page(a, a["identity"], logo=logo_of(db, self.files, a["identity"]), mark="PROPOSED BY ARDVA - NOT APPROVED" if a["status"] != "approved" else "SPECIMEN", watermark="PROPOSED" if a["status"] != "approved" else "SPECIMEN")

    def take_over(self, db: Db, p: Principal, adaptation_id: uuid.UUID, *, code: str | None, department_id: uuid.UUID | None, governing_document_id: uuid.UUID | None, form_no: str | None, verify_all: bool,
                  change_reason: str, quality_change_id: uuid.UUID | None, row_version: int) -> dict:
        """Makes it a draft format of the company, under the company's own code, change reason and change control."""
        require_module(db, MODULE)
        require(p, "logbook.design")
        a = self._adaptation(db, adaptation_id)
        if a["status"] != "submitted":
            raise Conflict("The adaptation was decided already, or taken back.", code="wrong_step")
        code = (a["template_code"] or code or "").strip().upper()
        if not code:
            raise Invalid("Give the format a code.", details={"fields": {"code": "For example QC-ALC."}})
        origin = {"adaptation_id": str(adaptation_id), "library_id": a["library_id"], "library_version": a["library_version"], "prepared_by": a["created_by_name"], "from": a["original"].get("from")}
        common = {"name": a["name"], "purpose": a["purpose"], "columns": a["columns"], "header": a["header"], "layout": a["layout"], "instructions": a["instructions"], "verify_all": verify_all, "department_id": department_id,
                  "governing_document_id": governing_document_id, "form_no": form_no, "change_reason": change_reason, "quality_change_id": quality_change_id}
        last = db.one("last_template", code=code)
        if last is None:
            t = self.logbooks.create_template(db, p, code=code, library_id=a["library_id"], origin=origin, **common)
        else:
            if not a["template_code"] and last["status"] != "draft":
                raise Conflict("A format with this code is in your register. Choose another code.", code="already_exists")
            if last["status"] == "draft" and (last["origin"] or {}).get("adaptation_id") is None:
                raise Conflict("Somebody is working on a draft of this format. Finish or approve that one first.", code="draft_exists")
            draft = last if last["status"] == "draft" else {**self.logbooks.new_template_version(db, p, last["id"], change_reason=change_reason)}
            draft = db.must("get_template", template_id=draft["id"])
            self.logbooks.update_template(db, p, draft["id"], row_version=draft["row_version"], reason=change_reason, **common)
            db.run("set_template_origin", template_id=draft["id"], origin=json.dumps(origin))
            t = draft
        out = db.scalar("decide_adaptation", adaptation_id=adaptation_id, status="taken_over", by_name=p.full_name, reason=None, template_id=t["id"], row_version=row_version)
        if out is None:
            raise StaleVersion("The adaptation was changed. Reload it.")
        if a["request_id"]:
            self._move(db, p, self._get(db, a["request_id"]), "awaiting_change_control", "Taken into the company's register", message=f"Draft {code} waits for the approval of the company's quality unit.", template_id=t["id"])
        log(db, "ADAPTATION_TAKEN_OVER", table="logbook.template", record=t["id"], details={"code": code, "from": origin["from"], "prepared_by": a["created_by_name"]}, reason=change_reason)
        return {"template_id": t["id"], "code": code}

    def refuse(self, db: Db, p: Principal, adaptation_id: uuid.UUID, *, reason: str, again: bool, row_version: int) -> None:
        """Sends it back with what has to be different, or ends the request."""
        require_module(db, MODULE)
        if not (can(p, "logbook.request") or can(p, "logbook.approve")):
            raise Forbidden("You cannot decide on adaptations.")
        a = self._adaptation(db, adaptation_id)
        if db.scalar("decide_adaptation", adaptation_id=adaptation_id, status="rejected", by_name=p.full_name, reason=reason.strip(), template_id=None, row_version=row_version) is None:
            raise StaleVersion("The adaptation was changed. Reload it.")
        if a["request_id"]:
            self._move(db, p, self._get(db, a["request_id"]), "in_development" if again else "rejected", "Sent back to Ardva" if again else "Refused by the company", message=reason, reason=None if again else reason.strip())
        log(db, "ADAPTATION_REFUSED", table="platform.adaptation", record=adaptation_id, details={"again": again}, reason=reason.strip())

    def arrangements(self, db: Db, p: Principal) -> dict:
        """What the company agreed with Ardva, and what Ardva staff did to its set-up."""
        require(p, "settings.manage")
        return {"agreements": db.all("my_agreements"), "modules": db.all("my_entitlements"), "activity": db.all("ardva_activity")}

    def tasks(self, db: Db, p: Principal) -> dict:
        if not (can(p, "logbook.request") or can(p, "logbook.design")):
            return {}
        return {"adaptations_to_decide": [a for a in db.all("my_adaptations") if a["status"] == "submitted"], "requests_to_answer": [r for r in db.all("my_requests") if r["status"] == "info_requested"]}
