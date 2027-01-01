"""PDF and Word output, the company document layout, printing records."""

from __future__ import annotations

import datetime as dt
import hashlib
import uuid

from app.db.base import Db
from app.domain.errors import Conflict, Forbidden, NotFound, StaleVersion
from app.domain.policy import Principal, can, require
from app.output.pdfa import LABEL as PDFA_LABEL
from app.output.render import Layout, certificate_pdf, copy_status, version_docx, version_pdf

from .common import log, need_reason, require_module
from .training import TrainingService


class OutputService:
    def layout(self, db: Db) -> Layout:
        db.run("ensure_layout")
        row = db.must("get_layout")
        return Layout(row["display_name"], row["address"], row["footer_text"], row["time_zone"])

    def get_layout(self, db: Db, p: Principal) -> dict:
        require_module(db, "documents")
        db.run("ensure_layout")
        return db.must("get_layout")

    def update_layout(self, db: Db, p: Principal, *, display_name: str, address: str, footer_text: str,
                      row_version: int, reason: str) -> dict:
        require_module(db, "documents")
        require(p, "settings.manage")
        db.run("ensure_layout")
        db.set_reason(need_reason(reason))
        out = db.one("update_layout", display_name=display_name.strip(), address=address.strip(),
                     footer_text=footer_text.strip(), row_version=row_version)
        if out is None:
            raise StaleVersion("The layout was changed by someone else. Reload it.")
        return out

    def _printer(self, db: Db, p: Principal) -> str:
        return f"{p.full_name} ({p.username})"

    def version_pdf(self, db: Db, p: Principal, version_id: uuid.UUID, *, copy_id: uuid.UUID | None = None) -> tuple[str, bytes]:
        require_module(db, "documents")
        v = db.one("get_version", version_id=version_id)
        if v is None:
            raise NotFound("The version was not found.")
        require(p, "docs.read", v["department_id"])
        copy = None
        if copy_id is not None:
            require(p, "docs.copies", v["department_id"])
            copy = db.one("copy_for_print", copy_id=copy_id)
            if copy is None or copy["version_id"] != version_id:
                raise NotFound("The controlled copy was not found for this version.")
            if copy["status"] != "issued" or v["status"] != "effective":
                raise Conflict("Only an issued copy of the effective version can be printed.", code="copy_not_printable")
        elif v["status"] != "effective" and not (can(p, "docs.author", v["department_id"]) or
                                                 can(p, "docs.review", v["department_id"]) or
                                                 can(p, "docs.approve", v["department_id"]) or
                                                 can(p, "docs.release", v["department_id"])):
            raise Forbidden("Only the effective version can be printed.", code="not_effective")
        layout = self.layout(db)
        now = dt.datetime.now(dt.timezone.utc)
        status = copy_status(version_status=v["status"], copy_no=copy["copy_no"] if copy else None,
                             holder=copy["holder"] if copy else None, printed_at=now, time_zone=layout.time_zone)
        signatures = db.all("version_signatures", record_id=str(version_id))
        pdf = version_pdf(layout=layout, version=v, signatures=signatures, status=status,
                          printed_by=self._printer(db, p), printed_at=now)
        log(db, "DOCUMENT_PRINTED", table="docs.document_version", record=version_id,
            details={"number": v["number"], "version": v["version_no"], "kind": status.kind,
                     "copy_no": copy["copy_no"] if copy else None, "pages_label": status.label,
                     "format": PDFA_LABEL, "sha256": hashlib.sha256(pdf).hexdigest()})
        return f"{v['number']}-v{v['version_no']}-{status.kind}.pdf", pdf

    def version_docx(self, db: Db, p: Principal, version_id: uuid.UUID) -> tuple[str, bytes]:
        require_module(db, "documents")
        v = db.one("get_version", version_id=version_id)
        if v is None:
            raise NotFound("The version was not found.")
        require(p, "docs.author", v["department_id"])
        if v["status"] != "draft":
            raise Conflict("Only a draft can be exported to Word, to work on it.", code="not_draft")
        now = dt.datetime.now(dt.timezone.utc)
        data = version_docx(layout=self.layout(db), version=v, exported_by=self._printer(db, p), exported_at=now)
        log(db, "DOCUMENT_EXPORTED", table="docs.document_version", record=version_id,
            details={"number": v["number"], "version": v["version_no"], "format": "docx"})
        return f"{v['number']}-v{v['version_no']}-draft.docx", data

    def certificate(self, db: Db, p: Principal, assignment_id: uuid.UUID) -> tuple[str, bytes]:
        require_module(db, "training")
        a = db.one("get_training_assignment", assignment_id=assignment_id)
        if a is None or not TrainingService.may_see(db, p, a["user_id"]):
            raise NotFound("The training record was not found.")
        if a["status"] != "completed":
            raise Conflict("The training is not completed.", code="not_completed")
        trainee = db.must("user_names", user_id=a["user_id"])
        signature = db.must("signature_by_id", signature_id=a["signature_id"])
        now = dt.datetime.now(dt.timezone.utc)
        pdf = certificate_pdf(layout=self.layout(db), trainee=f"{trainee['full_name']} ({trainee['username']})",
                              assignment=a, signature=signature, printed_by=self._printer(db, p), printed_at=now)
        log(db, "TRAINING_RECORD_PRINTED", table="training.assignment", record=assignment_id,
            details={"format": PDFA_LABEL, "sha256": hashlib.sha256(pdf).hexdigest()})
        return f"training-{a['number']}-v{a['version_no']}-{trainee['username']}.pdf", pdf

    def course_certificate(self, db: Db, p: Principal, enrolment_id: uuid.UUID) -> tuple[str, bytes]:
        """The certificate of a completed course. It says what was completed, and that it is not an authorisation."""
        require_module(db, "training")
        e = db.one("get_enrolment", enrolment_id=enrolment_id)
        if e is None or not TrainingService.may_see(db, p, e["user_id"]):
            raise NotFound("The training record was not found.")
        if e["status"] != "completed":
            raise Conflict("The training is not completed.", code="not_completed")
        trainee = db.must("user_names", user_id=e["user_id"])
        now = dt.datetime.now(dt.timezone.utc)
        pdf = certificate_pdf(layout=self.layout(db), trainee=f"{trainee['full_name']} ({trainee['username']})",
                              assignment={"number": e["code"], "document_title": e["title"], "version_no": e["version_no"], "score": e["score"],
                                          "certificate_no": e["certificate_no"], "course": True},
                              signature=db.must("signature_by_id", signature_id=e["signature_id"]), printed_by=self._printer(db, p), printed_at=now)
        log(db, "TRAINING_RECORD_PRINTED", table="training.enrolment", record=enrolment_id,
            details={"format": PDFA_LABEL, "sha256": hashlib.sha256(pdf).hexdigest()})
        return f"certificate-{e['certificate_no']}-{trainee['username']}.pdf", pdf
