"""Printed logbook pages, the review of formats when their procedure changes, and the change of a book from paper to
electronic keeping."""

from __future__ import annotations

import datetime as dt
import hashlib
import uuid
from typing import Any
from zoneinfo import ZoneInfo

from app.db.base import Db
from app.domain import logbook_layout, logbook_schema
from app.domain.errors import Conflict, Invalid, NotFound, SegregationOfDuties, StaleVersion
from app.domain.logbook_compare import compare
from app.domain.logbook_layout import Layout
from app.domain.policy import Principal, can, departments_for, require
from app.output.logbook_page import Book, Row, blank_pages, filled_pages

from .admin import SignatureService
from .audit_files import FileService
from .auth import AuthService
from .common import AuthState, Pending, log, need_reason, require_module

MODULE = "documents"


def logo_of(db: Db, files: FileService, identity: dict) -> bytes | None:
    """The picture named in an identity, or None: a page is never held up by a missing logo."""
    file_id = (identity.get("company") or {}).get("logo_file_id")
    if not file_id:
        return None
    row = db.one("get_file", file_id=file_id)
    if row is None:
        return None
    try:
        data = files.storage.get(row["storage_key"])
    except Exception:  # not in the store; the page is printed with the name only
        return None
    return data if hashlib.sha256(data).hexdigest() == row["sha256"] else None


class LogbookFormatService:
    MODULE = MODULE

    def __init__(self, auth: AuthService, signatures: SignatureService, files: FileService) -> None:
        self.auth = auth
        self.signatures = signatures
        self.files = files

    # ---- helpers ------------------------------------------------------------------------------
    @staticmethod
    def _logbook(db: Db, logbook_id: uuid.UUID) -> dict:
        lb = db.one("get_logbook", logbook_id=logbook_id)
        if lb is None:
            raise NotFound("The logbook was not found.")
        return lb

    @staticmethod
    def _now(db: Db) -> tuple[dt.datetime, ZoneInfo]:
        return dt.datetime.now(dt.timezone.utc), ZoneInfo(db.must("tenant_facts")["time_zone"])

    @staticmethod
    def _layout(row: dict) -> Layout:
        return Layout.model_validate(row["layout"] or logbook_layout.check(Layout().model_dump(), row["columns"], row["header"]))

    def _book(self, db: Db, lb: dict, identities: list[dict], *, mark: str, printed: str, watermark: str = "") -> Book:
        opened = lb["opened_at"].astimezone(ZoneInfo(db.must("tenant_facts")["time_zone"]))
        head = lb["header_values"] or {}
        values = {**head, "logbook_no": lb["number"], "book_no": str(lb["book_no"]), "department": lb["department_name"] or "", "location": lb["location"] or head.get("location", ""),
                  "equipment": lb["asset_name"] or head.get("equipment", ""), "equipment_no": lb["asset_number"] or head.get("equipment_no", ""), "opened_on": f"{opened:%Y-%m-%d}"}
        effective = lb["template_effective_at"]
        name = lb["template_name"]  # the scan check looks for it on the page
        title = name if lb["title"].strip().lower() in ("", name.lower()) else f"{name}: {lb['title']}"
        return Book(title=title, layout=self._layout(lb), columns=lb["columns"], header=lb["header"], identities=identities, values=values,
                    format_no=lb["format_no"] or f"{lb['template_code']} v{lb['template_version']}", revision=str(lb["template_version"]),
                    effective=f"{effective:%Y-%m-%d}" if effective else "", instructions=lb["instructions"], logo=logo_of(db, self.files, identities[-1]),
                    mark=mark, watermark=watermark, printed=printed)

    # ---- previews: the real page, marked as a preview --------------------------------------------
    def preview(self, db: Db, p: Principal, data: dict[str, Any]) -> bytes:
        """The page a template would print, from what is on the designer's screen; nothing is stored."""
        require_module(db, MODULE)
        if not (can(p, "logbook.design") or can(p, "logbook.approve")):
            require(p, "logbook.design")
        columns = logbook_schema.validate_columns(data["columns"])
        header = logbook_schema.validate_header(data.get("header"))
        layout = Layout.model_validate(logbook_layout.check(data.get("layout") or Layout().model_dump(), columns, header))
        identity = db.must("identity_now", site_id=None, department_id=data.get("department_id"))["identity"]
        dep = (identity.get("department") or {}).get("name", "")
        sample = {"logbook_no": "(number)", "book_no": "1", "department": dep}
        book = Book(title=data.get("name") or "Untitled logbook", layout=layout, columns=columns, header=header, identities=[identity], values=sample,
                    format_no=data.get("format_no") or "(given at approval)", revision=str(data.get("version_no") or 1), instructions=data.get("instructions") or "",
                    logo=logo_of(db, self.files, identity), mark="PREVIEW - NOT FOR USE", watermark="PREVIEW")
        return blank_pages(book, 1, 1)

    def detail(self, db: Db, p: Principal, template_id: uuid.UUID) -> dict:
        """One version of a format, every version of it, what differs from the one before, and what hangs on it."""
        require_module(db, MODULE)
        require(p, "docs.read")
        every = db.all("list_templates", status=None)
        t = next((x for x in every if x["id"] == template_id), None)
        if t is None:
            raise NotFound("The template was not found.")
        versions = [x for x in every if x["code"] == t["code"]]
        older = next((x for x in versions if x["version_no"] < t["version_no"]), None)
        if older:
            older["layout"] = self._layout(older).model_dump()
        t["layout"] = self._layout(t).model_dump()
        scope = departments_for(p, "docs.read")
        return {"format": t, "versions": [{k: x[k] for k in ("id", "version_no", "status", "format_no", "change_reason", "created_by_name", "created_at", "effective_at", "ended_at", "governing_number", "governing_version")} for x in versions],
                "compared_with": older["version_no"] if older else None, "changes": compare(older, t) if older else [], "before": {k: older[k] for k in ("name", "purpose", "header", "columns", "layout", "instructions")} if older else None,
                "identity": db.must("identity_now", site_id=None, department_id=t["department_id"])["identity"], "signatures": db.all("signatures_for_record", record_table="logbook.template", record_id=str(template_id)),
                "books": [{k: b[k] for k in ("id", "number", "title", "status", "template_version")} for b in db.all("list_logbooks", status=None, departments=None if scope is None else sorted(scope)) if b["template_code"] == t["code"]],
                "can": {"design": can(p, "logbook.design"), "approve": can(p, "logbook.approve") and t["created_by"] != p.user_id}}

    def template_pdf(self, db: Db, p: Principal, template_id: uuid.UUID) -> tuple[str, bytes]:
        require_module(db, MODULE)
        require(p, "docs.read")
        t = db.one("template_print", template_id=template_id)
        if t is None:
            raise NotFound("The template was not found.")
        identity = db.must("identity_now", site_id=None, department_id=t["department_id"])["identity"]
        word = {"draft": "DRAFT - NOT FOR USE", "effective": "SPECIMEN - pages for use are printed from an open logbook", "retired": "SUPERSEDED FORMAT"}[t["status"]]
        book = Book(title=t["name"], layout=self._layout(t), columns=t["columns"], header=t["header"], identities=[identity], values={"book_no": "", "logbook_no": ""},
                    format_no=t["format_no"] or f"{t['code']} v{t['version_no']}", revision=str(t["version_no"]), instructions=t["instructions"],
                    effective=f"{t['effective_at']:%Y-%m-%d}" if t["effective_at"] else "", logo=logo_of(db, self.files, identity), mark=word,
                    watermark="DRAFT" if t["status"] == "draft" else "SPECIMEN" if t["status"] == "effective" else "SUPERSEDED")
        return f"{t['code']}-v{t['version_no']}.pdf", blank_pages(book, 1, 1)

    # ---- pages for use ---------------------------------------------------------------------------------
    def print_blank(self, db: Db, p: Principal, logbook_id: uuid.UUID, *, first_page: int, last_page: int, replaces: str | None) -> tuple[str, bytes]:
        """Numbered blank pages of a paper book. Every run is recorded: which pages, by whom, and why again."""
        require_module(db, MODULE)
        lb = self._logbook(db, logbook_id)
        require(p, "logbook.manage", lb["department_id"])
        if lb["keeping"] == "electronic" or lb["status"] != "open":
            raise Conflict("Blank pages are printed for an open book that is kept on paper.", code="not_paper")
        if not 1 <= first_page <= last_page <= first_page + 199:
            raise Invalid("Print 1 to 200 pages at a time.", code="bad_pages")
        db.must("add_print_run", logbook_id=logbook_id, first_page=first_page, last_page=last_page, replaces=(replaces or "").strip() or None)
        now, zone = self._now(db)
        identities = [x["identity"] for x in db.all("identity_periods", logbook_id=logbook_id)] or [lb["identity"] or db.must("identity_now", site_id=None, department_id=lb["department_id"])["identity"]]
        book = self._book(db, lb, identities[-1:], mark=f"CONTROLLED PAGES {first_page} to {last_page}" + (" - REPRINT" if replaces else ""),
                          printed=f"Printed by {p.full_name} ({p.username}) on {now.astimezone(zone):%Y-%m-%d %H:%M %Z}")
        pdf = blank_pages(book, first_page, last_page, with_instructions=first_page == 1)
        log(db, "LOGBOOK_PAGES_PRINTED", table="logbook.logbook", record=logbook_id, details={"number": lb["number"], "first": first_page, "last": last_page, "sha256": hashlib.sha256(pdf).hexdigest()})
        return f"{lb['number'].replace('/', '-')}-pages-{first_page}-{last_page}.pdf", pdf

    def print_book(self, db: Db, p: Principal, logbook_id: uuid.UUID) -> tuple[str, bytes]:
        """The entries of a book on pages of its approved format. Corrected lines stay visible, struck through."""
        require_module(db, MODULE)
        lb = self._logbook(db, logbook_id)
        require(p, "docs.read", lb["department_id"])
        now, zone = self._now(db)
        first = lb["identity"] or db.must("identity_now", site_id=lb["site_id"], department_id=lb["department_id"])["identity"]
        periods = db.all("identity_periods", logbook_id=logbook_id)
        identities = [first, *(x["identity"] for x in periods)]
        starts = [x["starts_at"] for x in periods]
        kinds = {c["key"]: c for c in lb["columns"]}

        def show(k: str, v: Any) -> str:
            if v is None:
                return ""
            if kinds[k]["type"] == "boolean":
                return "Yes" if v else "No"
            return str(v)

        rows = []
        for e in db.all("entries_of", logbook_id=logbook_id):
            at = e["entered_at"].astimezone(zone)
            notes = [x for x in (e["comment"], f"Corrects line {next((o['seq_no'] for o in db.all('entries_of', logbook_id=logbook_id) if o['id'] == e['corrects_id']), '')}: {e['correction_reason']}" if e["corrects_id"] else "",
                                 f"Corrected by line {e['corrected_by_seq']}." if e["corrected_by_seq"] else "",
                                 f"From paper page {e['page_no']}, line {e['paper_line']}, written by {e['written_by']}" + (f" on {e['written_on']}" if e["written_on"] else "") if e["source"] == "paper" else "") if x]
            rows.append(Row(cells={k: show(k, v) for k, v in e["values"].items() if k in kinds}, number=str(e["seq_no"]), entered=f"{e['entered_by_name']} {at:%Y-%m-%d %H:%M}",
                            verified=f"{e['verified_by_name']} {e['verified_at'].astimezone(zone):%Y-%m-%d %H:%M}" if e["verified_at"] else "Waiting" if e["status"] == "awaiting_verification" else "",
                            note=" · ".join(notes), struck=e["status"] == "corrected", identity=sum(1 for s in starts if s <= e["entered_at"])))
        book = self._book(db, lb, identities, mark=f"PRINT OF THE ELECTRONIC RECORD - {'closed' if lb['status'] == 'closed' else 'book still open'}",
                          printed=f"Printed by {p.full_name} ({p.username}) on {now.astimezone(zone):%Y-%m-%d %H:%M %Z}. The electronic record is the original.")
        pdf = filled_pages(book, rows)
        log(db, "LOGBOOK_PRINTED", table="logbook.logbook", record=logbook_id, details={"number": lb["number"], "entries": len(rows), "sha256": hashlib.sha256(pdf).hexdigest()})
        return f"{lb['number'].replace('/', '-')}.pdf", pdf

    # ---- formats under a procedure that changed -----------------------------------------------------------
    def reviews(self, db: Db, p: Principal, *, open_only: bool) -> list[dict]:
        require_module(db, MODULE)
        require(p, "docs.read")
        return db.all("format_reviews", open_only=open_only)

    def decide_review(self, db: Db, p: Principal, review_id: uuid.UUID, *, status: str, note: str, row_version: int) -> dict:
        require_module(db, MODULE)
        if not (can(p, "logbook.approve") or can(p, "docs.approve")):
            require(p, "logbook.approve")
        db.set_reason(need_reason(note))
        out = db.scalar("decide_format_review", review_id=review_id, status=status, note=note.strip(), row_version=row_version)
        db.set_reason(None)
        if out is None:
            raise StaleVersion("The review was decided already or was changed. Reload it.")
        return {"row_version": out}

    # ---- from paper to electronic --------------------------------------------------------------------------
    def keeping(self, db: Db, p: Principal, logbook_id: uuid.UUID) -> dict:
        lb = self._logbook(db, logbook_id)
        require(p, "docs.read", lb["department_id"])
        return {"keeping": lb["keeping"], "conversions": db.all("conversion_of", logbook_id=logbook_id), "print_runs": db.all("print_runs", logbook_id=logbook_id)}

    def propose_conversion(self, db: Db, p: Principal, logbook_id: uuid.UUID, data: dict) -> dict:
        require_module(db, MODULE)
        lb = self._logbook(db, logbook_id)
        require(p, "logbook.manage", lb["department_id"])
        return db.must("create_conversion", logbook_id=logbook_id, paper_book_ref=data["paper_book_ref"].strip(), last_paper_page=data["last_paper_page"],
                       last_paper_on=data["last_paper_on"], reason=need_reason(data["reason"]), evidence=data["evidence"].strip())

    def decide_conversion(self, db: Db, state: AuthState, conversion_id: uuid.UUID, *, accept: bool, note: str | None, signature: dict, pending: Pending) -> dict | None:
        require_module(db, MODULE)
        c = db.one("get_conversion", conversion_id=conversion_id)
        if c is None:
            raise NotFound("The conversion was not found.")
        require(state.principal, "logbook.convert", c["department_id"])
        if c["proposed_by"] == state.principal.user_id:
            raise SegregationOfDuties("Quality assurance, not the person who proposed it, decides a conversion.")
        if not accept and len((note or "").strip()) < 5:
            raise Invalid("Say why the conversion is rejected.", code="reason_required", details={"fields": {"note": "The reason."}})
        method = self.auth.check_signature(db, state, signature["password"], signature.get("code"), pending)
        if method is None:
            return None
        sig = self.signatures.sign(db, state, record_table="logbook.conversion", record_id=str(conversion_id), record_version=c["row_version"] + 1, meaning="approved" if accept else "rejected",
                                   content={"record": "logbook.conversion", "logbook": c["logbook_number"], "last_paper_page": c["last_paper_page"], "last_paper_on": c["last_paper_on"]}, reason=note, auth_method=method)
        db.set_reason(note or f"Electronic keeping approved from page {c['first_electronic_page']}")
        out = db.scalar("decide_conversion", conversion_id=conversion_id, status="approved" if accept else "rejected", note=(note or "").strip() or None, signature_id=sig["id"])
        db.set_reason(None)
        if out is None:
            raise StaleVersion("The conversion was decided already. Reload it.")
        return {"status": "approved" if accept else "rejected", "signature": sig}

    def tasks(self, db: Db, p: Principal) -> dict:
        out: dict[str, list] = {"pages_set_aside": [], "conversions_to_decide": [], "formats_to_review": []}
        if can(p, "logbook.convert"):
            out["pages_set_aside"] = [x for x in db.all("pages_set_aside") if x["mine"]]
            out["conversions_to_decide"] = db.all("conversions_open")
        if can(p, "logbook.approve") or can(p, "docs.approve"):
            out["formats_to_review"] = db.all("format_reviews", open_only=True)
        return out
