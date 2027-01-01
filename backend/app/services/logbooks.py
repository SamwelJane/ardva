"""E-logbooks: templates approved before use, logbooks opened against one
template version, entries that never change, second-person verification with
an electronic signature, and corrections that keep the original entry."""

from __future__ import annotations

import json
import re
import uuid

from app.db.base import Db
from app.domain import logbook_layout, logbook_schema
from app.domain.errors import Conflict, Invalid, NotFound, SegregationOfDuties, StaleVersion
from app.domain.policy import Principal, departments_for, require

from .admin import SignatureService
from .auth import AuthService
from .common import AuthState, Pending, need_reason, reason_text, require_module

MODULE = "documents"


class LogbookService:
    def __init__(self, auth: AuthService, signatures: SignatureService) -> None:
        self.auth = auth
        self.signatures = signatures

    # ---- templates -----------------------------------------------------------
    def templates(self, db: Db, p: Principal, *, status: str | None = None) -> list[dict]:
        require_module(db, MODULE)
        require(p, "docs.read")
        return db.all("list_templates", status=status)

    def create_template(self, db: Db, p: Principal, *, code: str, name: str, purpose: str, columns: list,
                        verify_all: bool, header: list | None = None, library_id: str | None = None, layout: dict | None = None,
                        instructions: str = "", department_id: uuid.UUID | None = None, governing_document_id: uuid.UUID | None = None,
                        form_no: str | None = None, change_reason: str | None = None, quality_change_id: uuid.UUID | None = None,
                        origin: dict | None = None) -> dict:
        require_module(db, MODULE)
        require(p, "logbook.design")
        code = code.strip().upper()
        if not re.fullmatch(r"[A-Z0-9][A-Z0-9-]{1,29}", code):
            raise Invalid("The template code is 2 to 30 capital letters, digits or hyphens.", code="bad_code")
        if db.scalar("template_max_version", code=code):
            raise Conflict("A template with this code exists. Make a new version of it instead.", code="already_exists")
        clean = logbook_schema.validate_columns(columns)
        head = logbook_schema.validate_header(header)
        return db.must("create_template", code=code, version_no=1, name=name.strip(), purpose=purpose.strip(),
                       columns=json.dumps(clean), header=json.dumps(head), library_id=library_id,
                       verify_all=verify_all, created_by=p.user_id, layout=json.dumps(logbook_layout.check(layout, clean, head)),
                       instructions=instructions.strip(), department_id=department_id, governing_document_id=governing_document_id,
                       form_no=(form_no or "").strip() or None, change_reason=change_reason, quality_change_id=quality_change_id,
                       origin=json.dumps(origin or {}, default=str))

    def library(self, db: Db, p: Principal, *, category: str | None = None) -> dict:
        """The 120 standard logbooks, to start a company template from."""
        require_module(db, MODULE)
        require(p, "logbook.design")
        return {"categories": db.all("library_categories"), "logbooks": db.all("library", category=category)}

    def import_from_library(self, db: Db, p: Principal, library_id: str) -> dict:
        require_module(db, MODULE)
        require(p, "logbook.design")
        entry = db.one("library_entry", library_id=library_id)
        if entry is None:
            raise NotFound("That logbook is not in the library.")
        code = "STD-" + library_id.replace(".", "-")
        if db.scalar("template_max_version", code=code):
            raise Conflict("This library logbook is already a template in your company.", code="already_exists")
        return self.create_template(db, p, code=code, name=entry["name"], purpose=entry["purpose"] or "From the standard library",
                                    columns=entry["columns"], verify_all=False, header=entry["header"],
                                    library_id=library_id, layout=entry["layout"] or None, instructions=entry["instructions"],
                                    origin={"library_id": library_id, "library_version": entry["version_no"]})

    def new_template_version(self, db: Db, p: Principal, template_id: uuid.UUID, *, change_reason: str | None = None,
                             quality_change_id: uuid.UUID | None = None) -> dict:
        require_module(db, MODULE)
        require(p, "logbook.design")
        t = db.one("get_template", template_id=template_id)
        if t is None:
            raise NotFound("The template was not found.")
        if db.scalar("template_draft_of", code=t["code"]):
            raise Conflict("A draft of the next version exists already. Work on that one.", code="draft_exists")
        n = db.scalar("template_max_version", code=t["code"]) + 1
        return db.must("create_template", code=t["code"], version_no=n, name=t["name"], purpose=t["purpose"],
                       columns=json.dumps(t["columns"]), header=json.dumps(t["header"]), library_id=t["library_id"],
                       verify_all=t["verify_all"], created_by=p.user_id, layout=json.dumps(t["layout"]), instructions=t["instructions"],
                       department_id=t["department_id"], governing_document_id=t["governing_document_id"], form_no=t["form_no"],
                       change_reason=(change_reason or "").strip() or None, quality_change_id=quality_change_id, origin=json.dumps(t["origin"], default=str))

    def update_template(self, db: Db, p: Principal, template_id: uuid.UUID, *, name: str, purpose: str,
                        columns: list, verify_all: bool, row_version: int, reason: str,
                        header: list | None = None, layout: dict | None = None, instructions: str | None = None,
                        department_id: uuid.UUID | None = None, governing_document_id: uuid.UUID | None = None, form_no: str | None = None,
                        change_reason: str | None = None, quality_change_id: uuid.UUID | None = None) -> dict:
        """A layout or instructions left out (None) stay as they are; an older client does not wipe them."""
        require_module(db, MODULE)
        require(p, "logbook.design")
        clean = logbook_schema.validate_columns(columns)
        head = logbook_schema.validate_header(header)
        now = db.one("get_template", template_id=template_id)
        if now is None:
            raise NotFound("The template was not found.")
        full = layout is not None
        lay = logbook_layout.check(layout if full else now["layout"], clean, head)
        db.set_reason(need_reason(reason))
        out = db.one("update_template", template_id=template_id, name=name.strip(), purpose=purpose.strip(),
                     columns=json.dumps(clean), header=json.dumps(head), verify_all=verify_all, row_version=row_version,
                     layout=json.dumps(lay), instructions=now["instructions"] if instructions is None else instructions.strip(),
                     department_id=department_id if full else now["department_id"],
                     governing_document_id=governing_document_id if full else now["governing_document_id"],
                     form_no=((form_no or "").strip() or None) if full else now["form_no"],
                     change_reason=((change_reason or "").strip() or None) if full else now["change_reason"] or (need_reason(reason) if now["version_no"] > 1 else None),
                     quality_change_id=quality_change_id if full else now["quality_change_id"])
        if out is None:
            if db.one("get_template", template_id=template_id) is None:
                raise NotFound("The template was not found.")
            raise StaleVersion("The template is approved or was changed by someone else. Reload it.")
        return out

    def approve_template(self, db: Db, state: AuthState, template_id: uuid.UUID, *, row_version: int,
                         comment: str | None, password: str, code: str | None, pending: Pending) -> dict | None:
        require_module(db, MODULE)
        p = state.principal
        require(p, "logbook.approve")
        t = db.one("get_template", template_id=template_id)
        if t is None:
            raise NotFound("The template was not found.")
        if t["status"] != "draft" or t["row_version"] != row_version:
            raise StaleVersion("The template is not a draft any more or was changed. Reload it.")
        if t["created_by"] == p.user_id:
            raise SegregationOfDuties("The person who made a template cannot approve it.")
        method = self.auth.check_signature(db, state, password, code, pending)
        if method is None:
            return None
        content = {"record": "logbook.template", "code": t["code"], "version": t["version_no"], "name": t["name"],
                   "columns": t["columns"], "verify_all": t["verify_all"], "header": t["header"], "layout": t["layout"],
                   "instructions": t["instructions"], "governing_document": t["governing_document_id"], "form_no": t["form_no"]}
        signature = self.signatures.sign(db, state, record_table="logbook.template", record_id=str(template_id),
                                         record_version=row_version, meaning="approved", content=content,
                                         reason=comment, auth_method=method)
        db.set_reason(reason_text(f"Template {t['code']} version {t['version_no']} approved", comment))
        settings = db.one("config_current", kind="qms_settings", subject="qms")
        if t["version_no"] > 1 and not (t["change_reason"] or "").strip():
            raise Invalid("The draft does not say why the format changes. The person who made it adds the reason first.", code="change_reason_needed")
        if t["version_no"] > 1 and settings and "form" in settings["content"].get("change_control_for", []):
            change = db.one("quality_change_state", change_id=t["quality_change_id"]) if t["quality_change_id"] else None
            if change is None or change["status"] not in ("implementation", "review", "closed"):
                raise Invalid("Your QMS settings ask for an approved change control behind a new version of a format.", code="change_control_needed")
        db.run("retire_effective_template", code=t["code"], template_id=template_id)
        version = db.scalar("set_template_status", template_id=template_id, status="effective", row_version=row_version)
        db.set_reason(None)
        return {"row_version": version, "signature": signature}

    # ---- logbooks ------------------------------------------------------------
    def logbooks(self, db: Db, p: Principal, *, status: str | None = None) -> list[dict]:
        require_module(db, MODULE)
        scope = departments_for(p, "docs.read")
        if scope is not None and not scope:
            require(p, "docs.read")
        return db.all("list_logbooks", status=status, departments=None if scope is None else sorted(scope))

    def open(self, db: Db, p: Principal, *, template_code: str, title: str, department_id: uuid.UUID | None,
             location: str | None, header_values: dict | None = None, site_id: uuid.UUID | None = None, asset_id: uuid.UUID | None = None,
             keeping: str = "both", continues_id: uuid.UUID | None = None) -> dict:
        require_module(db, MODULE)
        require(p, "logbook.manage", department_id)
        t = db.one("effective_template", code=template_code.strip().upper())
        if t is None:
            raise Invalid("There is no approved template with this code.", code="no_template")
        head = logbook_schema.check_header_values(t["header"], header_values)
        db.run("ensure_numbering", key="logbook.logbook", pattern="LB-{SEQ:5}")
        number = db.scalar("issue_number", key="logbook.logbook", department_id=department_id, site_id=site_id)
        return db.must("open_logbook", number=number, title=title.strip(), template_id=t["id"],
                       department_id=department_id, location=location, header_values=json.dumps(head),
                       opened_by=p.user_id, site_id=site_id, asset_id=asset_id, keeping=keeping, continues_id=continues_id)

    def get(self, db: Db, p: Principal, logbook_id: uuid.UUID) -> dict:
        require_module(db, MODULE)
        lb = db.one("get_logbook", logbook_id=logbook_id)
        if lb is None:
            raise NotFound("The logbook was not found.")
        require(p, "docs.read", lb["department_id"])
        return {"logbook": lb, "entries": db.all("entries_of", logbook_id=logbook_id)}

    def close(self, db: Db, p: Principal, logbook_id: uuid.UUID, *, row_version: int, reason: str) -> None:
        require_module(db, MODULE)
        lb = db.one("get_logbook", logbook_id=logbook_id)
        if lb is None:
            raise NotFound("The logbook was not found.")
        require(p, "logbook.manage", lb["department_id"])
        if db.scalar("open_pages_of", logbook_id=logbook_id):
            raise Conflict("Some paper pages are not checked yet. Finish them before closing the logbook.",
                           code="pages_open")
        waiting = [e for e in db.all("entries_of", logbook_id=logbook_id) if e["status"] == "awaiting_verification"]
        if waiting:
            raise Conflict(f"{len(waiting)} entries still need verification.", code="entries_unverified")
        db.set_reason(need_reason(reason))
        if db.one("close_logbook", logbook_id=logbook_id, closed_by=p.user_id, row_version=row_version) is None:
            raise StaleVersion("The logbook is closed already or was changed. Reload it.")

    # ---- entries ---------------------------------------------------------------
    def add_entry(self, db: Db, p: Principal, logbook_id: uuid.UUID, *, values: dict, comment: str | None,
                  corrects_id: uuid.UUID | None = None, correction_reason: str | None = None) -> dict:
        require_module(db, MODULE)
        lb = db.one("get_logbook", logbook_id=logbook_id)
        if lb is None:
            raise NotFound("The logbook was not found.")
        require(p, "logbook.enter", lb["department_id"])
        if lb["status"] != "open":
            raise Conflict("This logbook is closed.", code="logbook_closed")
        checked = logbook_schema.check_values(lb["columns"], values, verify_all=lb["verify_all"], comment=comment)
        needs = checked.needs_verification
        if corrects_id is not None:
            original = db.one("get_entry", entry_id=corrects_id)
            if original is None or original["logbook_id"] != logbook_id:
                raise NotFound("The entry to correct was not found in this logbook.")
            if original["status"] == "corrected":
                raise Conflict("This entry has been corrected already.", code="already_corrected")
            correction_reason = need_reason(correction_reason)
            needs = needs or original["needs_verification"]
        seq = db.scalar("next_entry_no", logbook_id=logbook_id)
        row = db.must("add_entry", logbook_id=logbook_id, seq_no=seq, values=json.dumps(checked.values),
                      comment=(comment or "").strip() or None, entered_by=p.user_id, needs_verification=needs,
                      status="awaiting_verification" if needs else "recorded", corrects_id=corrects_id,
                      correction_reason=correction_reason)
        if corrects_id is not None:
            db.set_reason(f"Corrected by entry {seq}: {correction_reason}")
            db.scalar("mark_corrected", entry_id=corrects_id)
            db.set_reason(None)
        return {**row, "excursions": checked.excursions}

    def verify_entry(self, db: Db, state: AuthState, entry_id: uuid.UUID, *, row_version: int, password: str,
                     code: str | None, pending: Pending) -> dict | None:
        require_module(db, MODULE)
        p = state.principal
        e = db.one("get_entry", entry_id=entry_id)
        if e is None:
            raise NotFound("The entry was not found.")
        require(p, "logbook.verify", e["department_id"])
        if e["entered_by"] == p.user_id:
            raise SegregationOfDuties("An entry is verified by someone other than the person who made it.")
        if e["source"] == "paper" and db.scalar("paper_page_status", page_id=e["paper_page_id"]) != "checked":
            raise Conflict("Lines of a paper page are checked with the page, against its image.", code="check_with_page")
        if e["status"] != "awaiting_verification" or e["row_version"] != row_version:
            raise StaleVersion("This entry does not need verification any more, or was changed. Reload it.")
        method = self.auth.check_signature(db, state, password, code, pending)
        if method is None:
            return None
        content = {"record": "logbook.entry", "logbook": e["logbook_number"], "entry": e["seq_no"],
                   "values": e["values"], "comment": e["comment"], "entered_by": str(e["entered_by"]),
                   "entered_at": e["entered_at"]}
        signature = self.signatures.sign(db, state, record_table="logbook.entry", record_id=str(entry_id),
                                         record_version=row_version, meaning="verified", content=content,
                                         reason=None, auth_method=method)
        db.set_reason(f"Entry {e['seq_no']} verified")
        version = db.scalar("verify_entry", entry_id=entry_id, verified_by=p.user_id, row_version=row_version)
        db.set_reason(None)
        return {"row_version": version, "signature": signature}

    def awaiting(self, db: Db, p: Principal) -> list[dict]:
        require_module(db, MODULE)
        require(p, "logbook.verify")
        return db.all("awaiting_verification", user_id=p.user_id)
