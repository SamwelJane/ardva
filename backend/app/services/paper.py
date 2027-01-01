"""Pages of paper logbooks brought into the electronic logbook.

1. A transcriber uploads a scan of the page (the true copy, kept with its SHA-256).
2. The worker reads it with the text reader and stores what it proposes per line.
3. The transcriber types every line as a paper entry, using the proposal as a
   start, and hands the page over.
4. A second person compares the entries with the image: returns the page with a
   reason, or signs that the page is checked, which verifies its entries.

Paper entries share the logbook's numbering with electronic entries; each keeps
its page and line, and the name or initials written on the paper.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import logging
import uuid
from typing import Any, Protocol

from app.db.base import Db
from app.domain import logbook_schema, page_reading
from app.domain.logbook_layout import Layout
from app.domain.page_match import Expected, LayoutMatcher, PageMatch, PageMatcher
from app.domain.errors import Conflict, Invalid, NotFound, SegregationOfDuties, StaleVersion
from app.domain.policy import Principal, require

from .admin import SignatureService
from .audit_files import FileService, Storage
from .auth import AuthService
from .common import AuthState, Pending, log, need_reason, require_module

MODULE = "documents"
PAGE_TYPES = {"image/png", "image/jpeg", "image/tiff"}
logger = logging.getLogger("ardva.paper")


class Reader(Protocol):
    @property
    def engine(self) -> str: ...

    def read(self, data: bytes, content_type: str) -> str: ...


class PaperPageService:
    def __init__(self, auth: AuthService, signatures: SignatureService, files: FileService,
                 matcher: PageMatcher | None = None) -> None:
        self.matcher: PageMatcher = matcher or LayoutMatcher()  # another page checker can take its place here
        self.auth = auth
        self.signatures = signatures
        self.files = files

    def _page(self, db: Db, page_id: uuid.UUID) -> dict:
        page = db.one("get_paper_page", page_id=page_id)
        if page is None:
            raise NotFound("The page was not found.")
        return page

    # ---- upload --------------------------------------------------------------------
    def upload(self, db: Db, state: AuthState, logbook_id: uuid.UUID, *, book_ref: str, page_no: int, data: bytes,
               name: str, content_type: str) -> dict:
        require_module(db, MODULE)
        lb = db.one("get_logbook", logbook_id=logbook_id)
        if lb is None:
            raise NotFound("The logbook was not found.")
        require(state.principal, "logbook.transcribe", lb["department_id"])
        if lb["status"] != "open":
            raise Conflict("Pages are added to an open logbook.", code="logbook_closed")
        if content_type not in PAGE_TYPES:
            raise Invalid("Scan the page as a PNG, JPEG or TIFF image.", code="bad_type")
        if not 1 <= page_no <= 100000:
            raise Invalid("The page number is from 1 to 100000.", code="bad_page_no")
        stored = self.files.upload(db, state, data=data, name=name, content_type=content_type)
        row = db.must("create_paper_page", logbook_id=logbook_id, book_ref=book_ref.strip()[:60], page_no=page_no,
                      file_id=stored["id"], uploaded_by=state.principal.user_id)
        return {"id": row["id"], "status": row["status"], "sha256": stored["sha256"]}

    def pages(self, db: Db, p: Principal, logbook_id: uuid.UUID) -> list[dict]:
        require_module(db, MODULE)
        lb = db.one("get_logbook", logbook_id=logbook_id)
        if lb is None:
            raise NotFound("The logbook was not found.")
        require(p, "docs.read", lb["department_id"])
        return db.all("paper_pages_of", logbook_id=logbook_id)

    def get(self, db: Db, p: Principal, page_id: uuid.UUID) -> dict:
        require_module(db, MODULE)
        page = self._page(db, page_id)
        require(p, "docs.read", page["department_id"])
        lb = db.must("get_logbook", logbook_id=page["logbook_id"])
        lines = db.all("paper_lines_of", page_id=page_id)
        for line in lines:
            line["unsure"] = [k for k, c in (line["confidence"] or {}).items() if float(c) < page_reading.LOW_CONFIDENCE]
        return {"page": page, "columns": lb["columns"], "lines": lines,
                "entries": db.all("paper_entries_of", page_id=page_id)}

    # ---- is it the right form (worker) and what to do when it is not (a person) -----------------------
    def _match(self, page: dict, data: bytes, reader: Reader, words: list[page_reading.Line]) -> PageMatch | None:
        """None when the format has no approved printed layout to compare with."""
        if not page["layout"] or not page["layout"].get("verify_scans"):
            return None
        from app.output.logbook_page import geometry
        layout = Layout.model_validate(page["layout"])
        identify = getattr(reader, "identify", None)
        extra = page_reading.parse_tsv(identify(data, page["content_type"])) if identify else []
        return self.matcher.compare(data, [*words, *extra], Expected(
            sheets=geometry(layout, page["columns"]), title=page["template_name"], format_no=page["format_no"] or "",
            revision=str(page["template_version"]), logbook_no=page["logbook_number"]))

    def set_aside(self, db: Db, p: Principal) -> list[dict]:
        require_module(db, MODULE)
        require(p, "logbook.convert")
        return db.all("pages_set_aside")

    def decide_set_aside(self, db: Db, p: Principal, page_id: uuid.UUID, *, action: str, note: str, row_version: int,
                         logbook_id: uuid.UUID | None = None, page_no: int | None = None) -> dict:
        """Accept the page after comparing it, reject it, or file it in the book it belongs to. The picture is kept in
        every case; a page filed elsewhere is read and checked again there."""
        require_module(db, MODULE)
        page = self._page(db, page_id)
        require(p, "logbook.convert", page["department_id"])
        if page["status"] != "set_aside" or page["row_version"] != row_version:
            raise StaleVersion("The page is not waiting for a decision, or was changed. Reload it.")
        if page["uploaded_by"] == p.user_id:
            raise SegregationOfDuties("A page that was set aside is decided by someone other than the person who uploaded it.")
        note = need_reason(note)
        moved = None
        if action == "move":
            other = db.one("get_logbook", logbook_id=logbook_id) if logbook_id else None
            if other is None or other["id"] == page["logbook_id"]:
                raise Invalid("Choose the logbook the page belongs to.", code="bad_logbook")
            moved = db.must("create_paper_page", logbook_id=other["id"], book_ref=page["book_ref"], page_no=page_no or page["page_no"],
                            file_id=page["file_id"], uploaded_by=p.user_id)["id"]
        db.set_reason(note)
        out = db.scalar("decide_set_aside", page_id=page_id, status="read" if action == "accept" else "rejected", note=note, moved_to_id=moved, row_version=row_version)
        db.set_reason(None)
        if out is None:
            raise StaleVersion("The page was changed. Reload it.")
        return {"row_version": out, "moved_to_id": moved}

    # ---- reading (worker) -------------------------------------------------------------
    def read_queued(self, db: Db, storage: Storage, reader: Reader, *, limit: int = 20) -> int:
        """Reads the pages waiting in this company. A reading problem never
        blocks the page: it is recorded and the page is transcribed from the image."""
        done = 0
        for page in db.all("queued_pages", limit=limit):
            lines: list[page_reading.ProposedRow] = []
            text, confidence, error = "", None, None
            match: PageMatch | None = None
            try:
                engine = reader.engine
            except Exception as exc:  # the reader is not installed
                engine, error = "none", f"{exc}. Transcribe the page from the image."
            if error is None:
                try:
                    data = storage.get(page["storage_key"])
                    if hashlib.sha256(data).hexdigest() != page["sha256"]:
                        log(db, "FILE_INTEGRITY_FAILED", table="core.file_object", record=page["id"])
                        raise ValueError("The stored image does not match its checksum. Quality assurance must look at it")
                    words = page_reading.parse_tsv(reader.read(data, page["content_type"]))
                    text = "\n".join(line.text for line in words)
                    confidence = page_reading.mean_confidence(words)
                    lines = page_reading.propose_rows(words, page["columns"])
                    match = self._match(page, data, reader, words)
                except Exception as exc:  # recorded on the page, never lost
                    logger.warning("page %s could not be read: %s", page["id"], exc)
                    error = str(exc)[:500]
            for row in lines:
                db.scalar("add_paper_line", page_id=page["id"], line_no=row.line_no, raw_text=row.raw_text[:2000],
                          proposed=json.dumps(row.values, default=str),
                          confidence=json.dumps({k: round(v, 1) for k, v in row.confidence.items()}))
            aside = match is not None and match.verdict != "match"
            db.set_reason("Set aside: not clearly a page of the approved format" if aside else
                          "Page read by the text reader" if error is None else "Page could not be read")
            db.scalar("mark_page_read", page_id=page["id"], read_engine=engine, read_text=text[:20000] or None,
                      status="set_aside" if aside else "read", verdict=match.verdict if match else "not_checked", match_score=match.score if match else None,
                      match_detail=json.dumps(match.detail if match else {}), match_engine=self.matcher.engine if match else None,
                      read_confidence=confidence, read_error=error)
            db.set_reason(None)
            done += 1
        return done

    # ---- transcription --------------------------------------------------------------------
    def transcribe(self, db: Db, p: Principal, page_id: uuid.UUID, *, line_no: int, values: dict[str, Any],
                   written_by: str, written_on: dt.date | None, comment: str | None,
                   corrects_id: uuid.UUID | None = None, correction_reason: str | None = None) -> dict:
        """One line of the page as a paper entry. A correction (after a return,
        or a mistake found later) is a new entry for the same line."""
        require_module(db, MODULE)
        page = self._page(db, page_id)
        require(p, "logbook.transcribe", page["department_id"])
        if page["logbook_status"] != "open":
            raise Conflict("This logbook is closed.", code="logbook_closed")
        if corrects_id is None and page["status"] != "read":
            raise Conflict("Lines are added while the page is being transcribed.", code="page_not_open")
        if not written_by.strip():
            raise Invalid("Copy the name or initials written on the line.", code="bad_entry",
                          details={"fields": {"written_by": "Required."}})
        lb = db.must("get_logbook", logbook_id=page["logbook_id"])
        checked = logbook_schema.check_values(lb["columns"], values, verify_all=True, comment=comment)
        if corrects_id is not None:
            original = db.one("get_entry", entry_id=corrects_id)
            if original is None or original["paper_page_id"] != page_id:
                raise NotFound("The line to correct was not found on this page.")
            if original["status"] == "corrected":
                raise Conflict("This line has been corrected already.", code="already_corrected")
            line_no = original["paper_line"]
            correction_reason = need_reason(correction_reason)
        seq = db.scalar("next_entry_no", logbook_id=page["logbook_id"])
        row = db.must("add_paper_entry", logbook_id=page["logbook_id"], seq_no=seq, values=json.dumps(checked.values),
                      comment=(comment or "").strip() or None, entered_by=p.user_id, corrects_id=corrects_id,
                      correction_reason=correction_reason, page_id=page_id, paper_line=line_no,
                      written_on=written_on, written_by=written_by.strip()[:120])
        if corrects_id is not None:
            db.set_reason(f"Corrected by entry {seq}: {correction_reason}")
            db.scalar("mark_corrected", entry_id=corrects_id)
            db.set_reason(None)
        return {**row, "excursions": checked.excursions}

    def hand_over(self, db: Db, p: Principal, page_id: uuid.UUID, *, row_version: int, blank: bool = False) -> None:
        require_module(db, MODULE)
        page = self._page(db, page_id)
        require(p, "logbook.transcribe", page["department_id"])
        if page["status"] != "read":
            raise Conflict("Only a page being transcribed can be handed over.", code="page_not_open")
        if not db.all("paper_entries_of", page_id=page_id) and not blank:
            raise Invalid("No lines are transcribed. Confirm the page is blank to hand it over.", code="page_empty")
        db.set_reason("Blank page handed over for checking" if blank else "Page handed over for checking")
        out = db.scalar("hand_over_page", page_id=page_id, transcribed_by=p.user_id, row_version=row_version)
        db.set_reason(None)
        if out is None:
            raise StaleVersion("The page was changed. Reload it.")

    # ---- the check ------------------------------------------------------------------------------
    def return_page(self, db: Db, p: Principal, page_id: uuid.UUID, *, row_version: int, reason: str) -> None:
        require_module(db, MODULE)
        page = self._page(db, page_id)
        require(p, "logbook.verify", page["department_id"])
        if page["transcribed_by"] == p.user_id:
            raise SegregationOfDuties("The transcriber does not check their own page.")
        reason = need_reason(reason)
        db.set_reason(reason)
        out = db.scalar("return_page", page_id=page_id, reason=reason, row_version=row_version)
        db.set_reason(None)
        if out is None:
            raise StaleVersion("The page is not waiting for a check, or was changed. Reload it.")

    def check(self, db: Db, state: AuthState, page_id: uuid.UUID, *, row_version: int, password: str,
              code: str | None, pending: Pending) -> dict | None:
        """The checker signs that every entry matches the page image."""
        require_module(db, MODULE)
        p = state.principal
        page = self._page(db, page_id)
        require(p, "logbook.verify", page["department_id"])
        if page["status"] != "transcribed" or page["row_version"] != row_version:
            raise StaleVersion("The page is not waiting for a check, or was changed. Reload it.")
        entries = db.all("paper_entries_of", page_id=page_id)
        if page["transcribed_by"] == p.user_id or any(e["entered_by"] == p.user_id for e in entries):
            raise SegregationOfDuties("A page is checked by someone who did not transcribe any of it.")
        method = self.auth.check_signature(db, state, password, code, pending)
        if method is None:
            return None
        content = {"record": "logbook.paper_page", "logbook": page["logbook_number"], "book": page["book_ref"],
                   "page": page["page_no"], "image_sha256": page["file_sha256"],
                   "entries": [{"seq": e["seq_no"], "line": e["paper_line"], "values": e["values"],
                                "written_by": e["written_by"], "status": e["status"]} for e in entries]}
        signature = self.signatures.sign(db, state, record_table="logbook.paper_page", record_id=str(page_id),
                                         record_version=row_version, meaning="verified", content=content,
                                         reason=None, auth_method=method)
        db.set_reason(f"Page {page['page_no']} checked against the image")
        verified = db.all("verify_paper_entries", page_id=page_id, verified_by=p.user_id)
        version = db.scalar("check_page", page_id=page_id, checked_by=p.user_id, signature_id=signature["id"],
                            row_version=row_version)
        db.set_reason(None)
        return {"row_version": version, "entries_verified": len(verified), "signature": signature}
