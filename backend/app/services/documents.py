"""Document management: documents in four groups, versions through review,
approval and release with electronic signatures, effective dates, periodic
review and controlled copies."""

from __future__ import annotations

import datetime as dt
import uuid
from typing import Any

from app.db.base import Db
from app.domain.document_workflow import DOCUMENT_TYPES, STEP_MEANINGS, VERSION_WORKFLOW
from app.domain.errors import Conflict, Forbidden, Invalid, NotFound, SegregationOfDuties, StaleVersion
from app.domain.policy import Principal, can, departments_for, require

from .admin import SignatureService
from .auth import AuthService
from .common import AuthState, Pending, need_reason, reason_text, require_module

MODULE = "documents"
SYSTEM = "System (effective-date activation)"


class DocumentService:
    def __init__(self, auth: AuthService, signatures: SignatureService) -> None:
        self.auth = auth
        self.signatures = signatures
        # Called with (db, version_id) when a version becomes effective (training assignments).
        self.on_effective: list = []

    # ---- reading ---------------------------------------------------------
    def list(self, db: Db, p: Principal, *, group_code: str | None = None, search: str | None = None,
             due_only: bool = False, limit: int = 100, offset: int = 0, state: str | None = None,
             doc_type: str | None = None, department_id: uuid.UUID | None = None, in_content: bool = False,
             sort: str = "number", descending: bool = False) -> list[dict]:
        require_module(db, MODULE)
        scope = departments_for(p, "docs.read")
        if scope is not None and not scope:
            raise Forbidden("You do not have permission to read documents.", details={"permission": "docs.read"})
        self.activate_due(db, p.user_id)
        return db.all("list_documents", group_code=group_code, search=(search or "").strip() or None,
                      departments=None if scope is None else sorted(scope), due_only=due_only,
                      state=state, doc_type=doc_type, department_id=department_id, in_content=in_content,
                      sort=sort, descending=descending,
                      limit=max(1, min(int(limit), 200)), offset=max(0, int(offset)))

    def summary(self, db: Db, p: Principal) -> dict:
        """Counts of documents by where they stand, for the same documents as the list."""
        require_module(db, MODULE)
        scope = departments_for(p, "docs.read")
        if scope is not None and not scope:
            raise Forbidden("You do not have permission to read documents.", details={"permission": "docs.read"})
        self.activate_due(db, p.user_id)
        return db.must("documents_summary", departments=None if scope is None else sorted(scope))

    def get(self, db: Db, p: Principal, document_id: uuid.UUID) -> dict:
        require_module(db, MODULE)
        self.activate_due(db, p.user_id)
        doc = db.one("get_document", document_id=document_id)
        if doc is None:
            raise NotFound("The document was not found.")
        require(p, "docs.read", doc["department_id"])
        versions = db.all("versions_of", document_id=document_id)
        for v in versions:
            v["signatures"] = db.all("version_signatures", record_id=str(v["id"]))
            v["actions"] = [{"name": t.name, "label": t.label, "signature": t.signature,
                             "needs_reason": t.requires_reason}
                            for t in VERSION_WORKFLOW.available(v["status"], p, doc["department_id"])]
            v["editable"] = v["status"] == "draft" and can(p, "docs.author", doc["department_id"])
            # Why a draft came back: for the people who take part in its steps.
            v["returned"] = db.one("last_return", record_id=str(v["id"])) if v["status"] == "draft" and any(
                can(p, x, doc["department_id"]) for x in ("docs.author", "docs.review", "docs.approve", "docs.release")) else None
        return {"document": doc, "versions": versions, "copies": db.all("list_copies", document_id=document_id)}

    def version(self, db: Db, p: Principal, version_id: uuid.UUID) -> dict:
        require_module(db, MODULE)
        v = db.one("get_version", version_id=version_id)
        if v is None:
            raise NotFound("The version was not found.")
        require(p, "docs.read", v["department_id"])
        v["signatures"] = db.all("version_signatures", record_id=str(version_id))
        return v

    # ---- writing ---------------------------------------------------------
    def create(self, db: Db, p: Principal, *, title: str, doc_type: str, department_id: uuid.UUID | None,
               review_period_months: int, body: str, change_summary: str, file_id: uuid.UUID | None) -> dict:
        require_module(db, MODULE)
        if doc_type not in DOCUMENT_TYPES:
            raise Invalid("Unknown document type.", code="bad_type")
        require(p, "docs.author", department_id)
        group, prefix = DOCUMENT_TYPES[doc_type]
        key = f"documents.{doc_type}"
        db.run("ensure_numbering", key=key, pattern=f"{prefix}-{{SEQ:4}}")
        number = db.scalar("next_number", key=key)
        doc = db.must("create_document", number=number, title=title.strip(), group_code=group, doc_type=doc_type,
                      department_id=department_id, review_period_months=review_period_months, created_by=p.user_id)
        version = db.must("create_version", document_id=doc["id"], version_no=1, title=title.strip(), body=body,
                          file_id=file_id, change_summary=change_summary.strip(), author_id=p.user_id)
        return {"id": doc["id"], "number": doc["number"], "version_id": version["id"]}

    def new_version(self, db: Db, p: Principal, document_id: uuid.UUID, *, change_summary: str) -> dict:
        require_module(db, MODULE)
        doc = db.one("get_document", document_id=document_id)
        if doc is None:
            raise NotFound("The document was not found.")
        require(p, "docs.author", doc["department_id"])
        if doc["status"] == "retired":
            raise Conflict("A retired document cannot have a new version.", code="document_retired")
        versions = db.all("versions_of", document_id=document_id)
        if any(v["status"] in ("draft", "in_review", "in_approval", "approved", "released") for v in versions):
            raise Conflict("This document already has a version in progress.", code="version_in_progress")
        current = next((v for v in versions if v["status"] == "effective"), None)
        base = db.must("get_version", version_id=current["id"]) if current else None
        n = db.scalar("max_version_no", document_id=document_id) + 1
        return db.must("create_version", document_id=document_id, version_no=n,
                       title=base["title"] if base else doc["title"], body=base["body"] if base else "",
                       file_id=base["file_id"] if base else None, change_summary=change_summary.strip(),
                       author_id=p.user_id)

    def update_draft(self, db: Db, p: Principal, version_id: uuid.UUID, *, title: str, body: str,
                     file_id: uuid.UUID | None, change_summary: str, row_version: int, reason: str) -> dict:
        require_module(db, MODULE)
        v = db.one("get_version", version_id=version_id)
        if v is None:
            raise NotFound("The version was not found.")
        require(p, "docs.author", v["department_id"])
        if v["status"] != "draft":
            raise Conflict("Only a draft can be edited. Return the version to draft first.", code="version_locked")
        db.set_reason(need_reason(reason))
        out = db.one("update_draft", version_id=version_id, title=title.strip(), body=body, file_id=file_id,
                     change_summary=change_summary.strip(), row_version=row_version)
        if out is None:
            raise StaleVersion("Someone else changed this draft. Reload it and try again.")
        return out

    def content(self, v: dict) -> dict[str, Any]:
        """What a signature on a version covers."""
        return {"record": "docs.document_version", "document": v["number"], "version": v["version_no"],
                "title": v["title"], "body": v["body"], "file_sha256": v.get("file_sha256"),
                "change_summary": v["change_summary"]}

    def transition(self, db: Db, state: AuthState, version_id: uuid.UUID, action: str, *, row_version: int,
                   comment: str | None, password: str | None, code: str | None, effective_from: dt.date | None,
                   pending: Pending) -> dict | None:
        require_module(db, MODULE)
        p = state.principal
        if db.one("lock_version", version_id=version_id) is None:
            raise NotFound("The version was not found.")
        v = db.must("get_version", version_id=version_id)
        if v["row_version"] != row_version:
            raise StaleVersion("This version was changed by someone else. Reload it and try again.")
        if action == "submit" and not (v["body"].strip() or v["file_id"]):
            raise Invalid("Write the content or attach the document file before submitting.", code="no_content")
        plan = VERSION_WORKFLOW.plan(state=v["status"], transition_name=action, principal=p,
                                     record=v, reason=comment, department_id=v["department_id"])
        if action in ("review", "approve", "release"):
            signed = db.all("version_signatures", record_id=str(version_id))
            mine = {s["meaning"] for s in signed if s["signer_user_id"] == p.user_id}
            if mine & set(STEP_MEANINGS):
                raise SegregationOfDuties("You have already signed another step of this version. "
                                          "Each step is signed by a different person.")
            if any(s["meaning"] == "authored" and s["signer_user_id"] == p.user_id for s in signed):
                verb = {"review": "review", "approve": "approve", "release": "release"}[action]
                raise SegregationOfDuties(f"The author of a version cannot {verb} it.")
        start = effective_from or dt.date.today()
        if action == "release" and start < dt.date.today():
            raise Invalid("The effective date cannot be in the past.", code="bad_date")

        signature = None
        if plan.signature_meaning:
            method = self.auth.check_signature(db, state, password or "", code, pending)
            if method is None:
                return None
            signature = self.signatures.sign(db, state, record_table="docs.document_version", record_id=str(version_id),
                                             record_version=v["row_version"], meaning=plan.signature_meaning,
                                             content=self.content(v), reason=plan.reason, auth_method=method)
        db.set_reason(reason_text(plan.transition.label, plan.reason))
        new_row = db.scalar("set_version_status", version_id=version_id, status=plan.to_state,
                            effective_from=start if action == "release" else None, row_version=row_version)
        if action == "retire":
            db.run("document_retired", document_id=v["document_id"])
        if action == "release" and start <= dt.date.today():
            self._activate(db, version_id)
        db.set_reason(None)
        return {"status": "effective" if action == "release" and start <= dt.date.today() else plan.to_state,
                "row_version": new_row, "signature": signature}

    def _activate(self, db: Db, version_id: uuid.UUID) -> None:
        v = db.must("get_version", version_id=version_id)
        db.set_reason(f"Version {v['version_no']} became effective")
        db.run("supersede_effective", document_id=v["document_id"], version_id=version_id)
        db.scalar("make_effective", version_id=version_id)
        db.run("document_effective", document_id=v["document_id"], title=v["title"])
        for hook in self.on_effective:
            hook(db, version_id)

    def activate_due(self, db: Db, restore_user: uuid.UUID | None = None) -> int:
        """Versions released for a date that has come. The worker queue runs this
        nightly from P3; until then it also runs when documents are read."""
        due = db.all("due_for_activation")
        if not due:
            return 0
        db.set_actor(user_id=None, actor=SYSTEM)
        for row in due:
            self._activate(db, row["id"])
        db.set_reason(None)
        db.set_actor(user_id=restore_user, actor=None if restore_user else SYSTEM)
        return len(due)

    # ---- controlled copies ---------------------------------------------------
    def issue_copy(self, db: Db, p: Principal, version_id: uuid.UUID, *, holder: str, location: str | None) -> dict:
        require_module(db, MODULE)
        v = db.one("get_version", version_id=version_id)
        if v is None:
            raise NotFound("The version was not found.")
        require(p, "docs.copies", v["department_id"])
        if v["status"] != "effective":
            raise Conflict("Controlled copies are issued only of the effective version.", code="not_effective")
        n = db.scalar("next_copy_no", version_id=version_id)
        row = db.must("issue_copy", version_id=version_id, copy_no=n, holder=holder.strip(), location=location,
                      issued_by=p.user_id)
        return {"id": row["id"], "copy_no": row["copy_no"], "label": f"{v['number']} v{v['version_no']} copy {n}"}

    def retrieve_copy(self, db: Db, p: Principal, copy_id: uuid.UUID, *, lost: bool, row_version: int,
                      reason: str) -> None:
        require_module(db, MODULE)
        copy = db.one("get_copy", copy_id=copy_id)
        if copy is None:
            raise NotFound("The copy was not found.")
        doc = db.must("get_document", document_id=copy["document_id"])
        require(p, "docs.copies", doc["department_id"])
        db.set_reason(need_reason(reason))
        if db.one("retrieve_copy", copy_id=copy_id, status="lost" if lost else "retrieved", retrieved_by=p.user_id,
                  row_version=row_version) is None:
            raise StaleVersion("This copy was already retrieved or changed. Reload and try again.")
