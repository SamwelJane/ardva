"""PDF and Word output, the company document layout, printing records."""

from __future__ import annotations

import datetime as dt
import hashlib
import uuid

from app.db.base import Db
from app.domain.errors import Conflict, Forbidden, NotFound, StaleVersion
from app.domain.policy import Principal, can, require
from app.output.pdfa import LABEL as PDFA_LABEL
from app.domain import company_config as cfg
from app.output.document_page import document_docx, document_pdf
from app.output.render import Layout, certificate_pdf, copy_status, version_docx, version_pdf

from .audit_files import FileService
from .common import log, need_reason, require_module
from .document_print import company_values, sample_doc, version_doc
from .documents import readable
from .training import TrainingService


class OutputService:
    def __init__(self, files: FileService | None = None) -> None:
        self.files = files  # where a company logo is read from

    @staticmethod
    def _approved(db: Db) -> dict[str, str] | None:
        """Name and address from the identity the company approved, or None while it has not approved one."""
        identity = db.scalar("identity_for", site_id=None, department_id=None)
        return company_values(identity) if identity["company"]["version_no"] else None

    def layout(self, db: Db, version: dict | None = None) -> Layout:
        """The head of a print that has no template of its own. It carries the approved identity; an issued version carries
        the one it was issued with, and one issued before there was an approved identity keeps the layout of that time."""
        db.run("ensure_layout")
        row = db.must("get_layout")
        name, address = row["display_name"], row["address"]
        if version and version["status"] in ("effective", "released", "superseded", "retired"):
            given = version["identity"] if version["identity"] and version["identity"]["company"].get("version_no") else None
            values = company_values(given) if given else None
        else:
            values = self._approved(db)
        if values:
            name, address = values["company"], values["address"]
        return Layout(name, address, row["footer_text"], row["time_zone"])

    def get_layout(self, db: Db, p: Principal) -> dict:
        require_module(db, "documents")
        db.run("ensure_layout")
        values = self._approved(db)
        row = db.must("get_layout")
        return {**row, "controlled": bool(values), **({"display_name": values["company"], "address": values["address"]} if values else {})}

    def update_layout(self, db: Db, p: Principal, *, display_name: str, address: str, footer_text: str,
                      row_version: int, reason: str) -> dict:
        require_module(db, "documents")
        require(p, "settings.manage")
        db.run("ensure_layout")
        db.set_reason(need_reason(reason))
        values, now = self._approved(db), db.must("get_layout")
        if values:  # only the footer is still set here; what older prints carry stays as it was
            if (display_name.strip(), address.strip()) not in ((values["company"], values["address"]), (now["display_name"], now["address"])):
                raise Conflict("The name and address are part of the approved company identity. Propose the change under Company identity.", code="controlled_change")
            display_name, address = now["display_name"], now["address"]
        out = db.one("update_layout", display_name=display_name.strip(), address=address.strip(),
                     footer_text=footer_text.strip(), row_version=row_version)
        if out is None:
            raise StaleVersion("The layout was changed by someone else. Reload it.")
        return out

    def _printer(self, db: Db, p: Principal) -> str:
        return f"{p.full_name} ({p.username})"

    def version_pdf(self, db: Db, p: Principal, version_id: uuid.UUID, *, copy_id: uuid.UUID | None = None, master: bool = False) -> tuple[str, bytes]:
        require_module(db, "documents")
        v = db.one("get_version", version_id=version_id)
        if v is None:
            raise NotFound("The version was not found.")
        readable(db, p, v["document_id"])
        if master:
            require(p, "docs.copies", v["department_id"])
            if v["status"] != "effective" or v["template"] is None:
                raise Conflict("The master copy is printed from the effective version of a document made with a template.", code="not_effective")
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
        layout = self.layout(db, v)
        now = dt.datetime.now(dt.timezone.utc)
        status = copy_status(version_status=v["status"], copy_no=copy["copy_no"] if copy else None,
                             holder=copy["holder"] if copy else None, printed_at=now, time_zone=layout.time_zone)
        signatures = db.all("version_signatures", record_id=str(version_id))
        if v["template"]:
            old = v["status"] in ("superseded", "retired")
            mark = "superseded" if old else "master" if master else status.kind if status.kind != "draft" else None
            words = f"No. {copy['copy_no']} \u00b7 {copy['holder']}{', ' + copy['location'] if copy['location'] and copy['location'] != copy['holder'] else ''}" if copy \
                else status.label.split(" - ", 1)[1].capitalize() if mark == "uncontrolled" else ""
            pdf = document_pdf(version_doc(db, self.files, v, zone=layout.time_zone, printed=self._printed(layout, p, now), mark=mark, mark_text=words,
                                           watermark="" if mark else "DRAFT - NOT FOR USE"))
        else:
            pdf = version_pdf(layout=layout, version=v, signatures=signatures, status=status,
                              printed_by=self._printer(db, p), printed_at=now)
        log(db, "DOCUMENT_PRINTED", table="docs.document_version", record=version_id,
            details={"number": v["number"], "version": v["version_no"], "kind": "master" if master else status.kind,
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
        layout = self.layout(db, v)
        if v["template"]:
            data = document_docx(version_doc(db, self.files, v, zone=layout.time_zone, printed=self._printed(layout, p, now), watermark="DRAFT - NOT FOR USE", guidance=True))
        else:
            data = version_docx(layout=layout, version=v, exported_by=self._printer(db, p), exported_at=now)
        log(db, "DOCUMENT_EXPORTED", table="docs.document_version", record=version_id,
            details={"number": v["number"], "version": v["version_no"], "format": "docx"})
        return f"{v['number']}-v{v['version_no']}-draft.docx", data

    def _printed(self, layout: Layout, p: Principal, now: dt.datetime) -> str:
        from zoneinfo import ZoneInfo

        local = now.astimezone(ZoneInfo(layout.time_zone))
        return f"Printed by {p.full_name} ({p.username}) on {local:%d %b %Y %H:%M} {local.tzname()}"

    def template_preview(self, db: Db, p: Principal, content: dict, *, word: bool = False) -> bytes:
        """The page a template gives, while it is being designed. Nothing is stored."""
        if not any(can(p, x) for x in ("config.read", "config.propose", "docs.author")):
            require(p, "config.read")
        t = cfg.Template.model_validate(cfg.check("document_template", content))
        doc = sample_doc(db, self.files, t, self._printed(self.layout(db), p, dt.datetime.now(dt.timezone.utc)))
        return document_docx(doc) if word else document_pdf(doc)

    def draft_preview(self, db: Db, p: Principal, version_id: uuid.UUID, *, title: str, content: dict) -> bytes:
        """A draft as it would print with the text on the screen, before it is saved."""
        from app.domain import document_content

        require_module(db, "documents")
        v = db.one("get_version", version_id=version_id)
        if v is None:
            raise NotFound("The version was not found.")
        readable(db, p, v["document_id"])
        require(p, "docs.author", v["department_id"])
        if not v["template"]:
            raise Conflict("This draft has no template.", code="no_template")
        layout = self.layout(db)
        v |= {"title": title.strip() or v["title"], "content": document_content.clean(cfg.Template.model_validate(v["template"]), content)}
        return document_pdf(version_doc(db, self.files, v, zone=layout.time_zone, printed=self._printed(layout, p, dt.datetime.now(dt.timezone.utc)), watermark="DRAFT - NOT FOR USE", guidance=True))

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
