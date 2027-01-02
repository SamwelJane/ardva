"""Document management: documents in four groups, versions through review,
approval and release with electronic signatures, effective dates, periodic
review and controlled copies."""

from __future__ import annotations

import datetime as dt
import json
import uuid
from typing import Any

from app.db.base import Db
from app.domain import document_content as text
from app.domain.company_config import Chain, QmsSettings, Template
from app.domain.document_workflow import DOCUMENT_TYPES, STEP_MEANINGS, VERSION_WORKFLOW
from app.domain.errors import Conflict, Forbidden, Invalid, NotFound, SegregationOfDuties, StaleVersion
from app.domain.policy import Principal, can, departments_for, require

from .admin import SignatureService
from .auth import AuthService
from .configuration import effective, settings_now
from .common import AuthState, Pending, need_reason, reason_text, require_module

MODULE = "documents"
SYSTEM = "System (effective-date activation)"


NO_ACCESS = "You do not have access to this document. Ask the document controller if you need it."


def readable(db: Db, p: Principal, document_id: Any) -> None:
    """Refuses a person who may not read this document: by department, sharing and restriction."""
    scope = departments_for(p, "docs.read")
    if scope is not None and not scope:
        raise Forbidden("You do not have permission to read documents.", details={"permission": "docs.read"})
    if not db.scalar("may_read_document", document_id=document_id, user_id=p.user_id, departments=None if scope is None else sorted(scope)):
        raise Forbidden(NO_ACCESS, details={"document": str(document_id)})


def edition_label(settings: QmsSettings | None, version_no: int) -> str | None:
    return str(version_no - 1 + settings.editions.first).zfill(settings.editions.digits) if settings else None


def chain_for(settings: QmsSettings | None, doc: dict) -> Chain | None:
    """The first approval chain that fits the type, department and site; None keeps the standard review and approval."""
    for c in settings.document_chains if settings else ():
        if (not c.doc_types or doc["doc_type"] in c.doc_types) and (not c.department_ids or str(doc["department_id"]) in c.department_ids) \
                and (not c.site_ids or str(doc["site_id"]) in c.site_ids):
            return c
    return None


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
        readable(db, p, document_id)
        versions = db.all("versions_of", document_id=document_id)
        for v in versions:
            v["signatures"] = db.all("version_signatures", record_id=str(v["id"]))
            v["steps"] = db.all("version_steps", version_id=v["id"])
            now = next((s for s in v["steps"] if s["round"] == v["step_round"] and s["status"] == "waiting"), None)
            v["actions"] = [{"name": t.name, "label": t.label, "signature": t.signature,
                             "needs_reason": t.requires_reason}
                            for t in VERSION_WORKFLOW.available(v["status"], p, doc["department_id"])
                            if now is None or now["mine"] or t.name not in ("review", "approve")]
            if now is not None:  # the button says what the step of the chain is called
                for a in v["actions"]:
                    a["label"] = now["label"] if a["name"] in ("review", "approve") else a["label"]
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
        readable(db, p, v["document_id"])
        v["signatures"] = db.all("version_signatures", record_id=str(version_id))
        v["steps"] = db.all("version_steps", version_id=version_id)
        v["annexures"] = db.all("annexures", version_id=version_id)
        if v["template"]:
            v["missing"] = text.missing(Template.model_validate(v["template"]), v["content"] or {"sections": []})
        return v

    # ---- writing ---------------------------------------------------------
    def create(self, db: Db, p: Principal, *, title: str, doc_type: str, department_id: uuid.UUID | None,
               review_period_months: int, body: str, change_summary: str, file_id: uuid.UUID | None,
               template_code: str | None = None, content: dict | None = None, site_id: uuid.UUID | None = None,
               site_wide: bool = False, restricted: bool = False, requirement_id: uuid.UUID | None = None) -> dict:
        require_module(db, MODULE)
        if doc_type not in DOCUMENT_TYPES:
            raise Invalid("Unknown document type.", code="bad_type")
        require(p, "docs.author", department_id)
        if site_id is None and department_id is not None:
            site_id = (db.one("get_department", department_id=department_id) or {}).get("site_id")
        if restricted and department_id is None:
            raise Invalid("A restricted document belongs to a department.", code="bad_scope", details={"fields": {"department_id": "Choose the owner."}})
        settings = settings_now(db)
        values = self._laid_out(db, template_code, content, doc_type, department_id)
        group, prefix = DOCUMENT_TYPES[doc_type]
        key = f"documents.{doc_type}"
        db.run("ensure_numbering", key=key, pattern=f"{prefix}-{{SEQ:4}}")
        number = db.scalar("issue_number", key=key, department_id=department_id, site_id=site_id)
        doc = db.must("create_document", number=number, title=title.strip(), group_code=group, doc_type=doc_type,
                      department_id=department_id, review_period_months=review_period_months, created_by=p.user_id,
                      site_id=site_id, site_wide=site_wide, restricted=restricted)
        version = db.must("create_version", document_id=doc["id"], version_no=1, title=title.strip(), **{"body": body, **values},
                          file_id=file_id, change_summary=change_summary.strip(), author_id=p.user_id,
                          edition=edition_label(settings, 1), quality_change_id=None)
        if requirement_id is not None:
            db.set_reason(f"{doc['number']} written for this requirement")
            if db.scalar("link_sop_requirement", requirement_id=requirement_id, document_id=doc["id"]) is None:
                raise Conflict("This line of the coverage register already has a document or a decision.", code="requirement_taken")
            db.set_reason(None)
        return {"id": doc["id"], "number": doc["number"], "version_id": version["id"]}

    def _laid_out(self, db: Db, template_code: str | None, content: dict | None, doc_type: str, department_id: Any) -> dict[str, Any]:
        """Template, content and its plain text for a version; empty for a document without a template."""
        if not template_code:
            return {"template_id": None, "content": None}
        row = effective(db, "document_template", template_code)
        if row is None:
            raise Invalid("The template was not found, or is not approved yet.", code="bad_template")
        t = Template.model_validate(row["content"])
        if doc_type not in t.doc_types or (t.department_ids and str(department_id) not in t.department_ids):
            raise Invalid("This template is not for this type of document or this department.", code="bad_template")
        kept = text.clean(t, content) if content else text.blank(t)
        return {"template_id": row["id"], "content": json.dumps(kept), "body": text.flatten(t, kept)}

    def new_version(self, db: Db, p: Principal, document_id: uuid.UUID, *, change_summary: str, template_code: str | None = None,
                    quality_change_id: uuid.UUID | None = None) -> dict:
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
        values: dict[str, Any] = {"template_id": None, "content": None}
        code = template_code or (base["template_code"] if base else None)
        if code:  # the newest approved version of the template; sections it no longer has stay as the author's own
            row = effective(db, "document_template", code)
            kept = self._carry(Template.model_validate(row["content"]), base) if row and base else None
            values = self._laid_out(db, code, kept, doc["doc_type"], doc["department_id"])
        out = db.must("create_version", document_id=document_id, version_no=n,
                      title=base["title"] if base else doc["title"], **{"body": base["body"] if base else "", **values},
                      file_id=base["file_id"] if base else None, change_summary=change_summary.strip(),
                      author_id=p.user_id, edition=edition_label(settings_now(db), n), quality_change_id=quality_change_id)
        if base:
            db.run("copy_annexures", from_version=base["id"], to_version=out["id"])
        return out

    @staticmethod
    def _carry(t: Template, base: dict) -> dict | None:
        if not base["content"]:
            return None
        have = {s["title"].lower(): s for s in base["content"]["sections"]}
        known = [s.title.lower() for s in t.sections]
        rows = [{**have.get(s.title.lower(), {}), "title": s.title} for s in t.sections if s.required or s.title.lower() in have]
        extra = [s for k, s in have.items() if k not in known and (s.get("text") or s.get("rows"))]
        return {"sections": rows + [{"title": s["title"], "text": s.get("text") or "\n".join(" | ".join(r) for r in s.get("rows", []))} for s in extra]}

    def update_draft(self, db: Db, p: Principal, version_id: uuid.UUID, *, title: str, body: str,
                     file_id: uuid.UUID | None, change_summary: str, row_version: int, reason: str,
                     content: dict | None = None, template_code: str | None = None, quality_change_id: uuid.UUID | None = None) -> dict:
        require_module(db, MODULE)
        v = db.one("get_version", version_id=version_id)
        if v is None:
            raise NotFound("The version was not found.")
        require(p, "docs.author", v["department_id"])
        if v["status"] != "draft":
            raise Conflict("Only a draft can be edited. Return the version to draft first.", code="version_locked")
        values: dict[str, Any] = {"template_id": v["template_id"], "content": None}
        if template_code and template_code != v["template_code"]:
            values = self._laid_out(db, template_code, content, v["doc_type"], v["department_id"])
        elif v["template_id"]:  # the draft keeps the version of the template it was started with
            t = Template.model_validate(v["template"])
            kept = text.clean(t, content) if content else v["content"]
            values |= {"content": json.dumps(kept), "body": text.flatten(t, kept)}
        db.set_reason(need_reason(reason))
        out = db.one("update_draft", version_id=version_id, title=title.strip(), **{"body": body, **values}, file_id=file_id,
                     change_summary=change_summary.strip(), quality_change_id=quality_change_id, row_version=row_version)
        if out is None:
            raise StaleVersion("Someone else changed this draft. Reload it and try again.")
        return out

    def content(self, v: dict) -> dict[str, Any]:
        """What a signature on a version covers."""
        out = {"record": "docs.document_version", "document": v["number"], "version": v["version_no"],
               "title": v["title"], "body": v["body"], "file_sha256": v.get("file_sha256"),
               "change_summary": v["change_summary"]}
        if v.get("content"):
            out |= {"content": v["content"], "template": f"{v['template_code']} v{v['template_version']}"}
        if v.get("annexures"):
            out["annexures"] = [{k: a[k] for k in ("label", "title", "kind", "body", "file_sha256", "form_code", "template_code")} for a in v["annexures"]]
        return out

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
        v["annexures"] = db.all("annexures", version_id=version_id)
        steps = [s for s in db.all("version_steps", version_id=version_id) if s["round"] == v["step_round"]]
        step = next((s for s in steps if s["status"] == "waiting"), None)
        if action == "submit":
            if v["template"] and not v["file_id"]:
                lost = text.missing(Template.model_validate(v["template"]), v["content"] or {})
                if lost:
                    raise Invalid(f"Write the section '{lost[0]}' before submitting.", code="no_content", details={"sections": lost})
            elif not (v["body"].strip() or v["file_id"]):
                raise Invalid("Write the content or attach the document file before submitting.", code="no_content")
        if action in ("review", "approve") and step is not None and not step["mine"]:
            raise Forbidden(f"The step '{step['label']}' is for {step['person_name'] or 'someone with the role ' + step['role_code'] if step['role_code'] or step['user_id'] else 'another person'}.")
        plan = VERSION_WORKFLOW.plan(state=v["status"], transition_name=action, principal=p,
                                     record=v, reason=comment, department_id=v["department_id"])
        if action in ("review", "approve", "release"):
            signed = db.all("version_signatures", record_id=str(version_id))
            # A version that was sent back and submitted again is signed afresh: only the signatures since then count.
            since = max((s["signed_at"] for s in signed if s["meaning"] == "authored"), default=None)
            signed = [s for s in signed if since is None or s["signed_at"] >= since]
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
        to_state, step_round = plan.to_state, None
        db.set_reason(reason_text(step["label"] if step and action in ("review", "approve") else plan.transition.label, plan.reason))
        if action == "submit":
            to_state, step_round = self._start_chain(db, v, plan.to_state)
        elif step is not None and action in ("review", "approve"):
            db.must("sign_version_step", step_id=step["id"], signature_id=signature["id"] if signature else None)
            later = [s for s in steps if s["seq"] > step["seq"]]
            to_state = "approved" if not later else self._state_of(later[0]["meaning"])
            if later:
                db.run("start_version_step", step_id=later[0]["id"])
        elif action.startswith("return"):
            db.run("cancel_version_steps", version_id=version_id)
        new_row = db.scalar("set_version_status", version_id=version_id, status=to_state, step_round=step_round,
                            effective_from=start if action == "release" else None, row_version=row_version)
        if action == "retire":
            db.run("document_retired", document_id=v["document_id"])
        if action == "release" and start <= dt.date.today():
            self._activate(db, version_id)
        db.set_reason(None)
        return {"status": "effective" if action == "release" and start <= dt.date.today() else to_state,
                "row_version": new_row, "signature": signature}

    @staticmethod
    def _state_of(meaning: str) -> str:
        return "in_review" if meaning == "reviewed" else "in_approval"

    def _start_chain(self, db: Db, v: dict, standard: str) -> tuple[str, int | None]:
        """Copies the approval chain that applies today, so a later change of the settings leaves this submission alone."""
        chain = chain_for(settings_now(db), v)
        if chain is None:
            return standard, None
        head = db.must("get_document", document_id=v["document_id"])["department_head_id"]
        n = v["step_round"] + 1
        for i, s in enumerate(chain.steps, 1):
            person = uuid.UUID(s.user_id) if s.user_id else None
            if s.department_head:
                if head is None:
                    raise Invalid(f"The step '{s.label}' is for the head of the department, and this department has none. Set the head first.", code="no_head")
                person = head
            db.must("add_version_step", version_id=v["id"], round=n, seq=i, label=s.label, meaning=s.meaning, role_code=s.role, user_id=person, due_days=s.due_days,
                    due_date=dt.date.today() + dt.timedelta(days=s.due_days) if i == 1 and s.due_days else None)
        return self._state_of(chain.steps[0].meaning), n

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

    def escalate_late_steps(self, db: Db) -> int:
        """Marks an approval step past its date, once. The mark sends the event 'approval.overdue' to the company's own
        webhooks and notification rules; the head of the department sees the step in the task list."""
        late = db.all("overdue_version_steps")
        for s in late:
            db.set_reason(f"'{s['label']}' of {s['number']} was due on {s['due_date']:%d %b %Y}")
            db.scalar("escalate_version_step", step_id=s["id"])
        if late:
            db.set_reason(None)
        return len(late)

    # ---- controlled copies ---------------------------------------------------
    def issue_copy(self, db: Db, p: Principal, version_id: uuid.UUID, *, holder: str, location: str | None,
                   department_id: uuid.UUID | None = None, request_id: uuid.UUID | None = None) -> dict:
        require_module(db, MODULE)
        v = db.one("get_version", version_id=version_id)
        if v is None:
            raise NotFound("The version was not found.")
        require(p, "docs.copies", v["department_id"])
        if v["status"] != "effective":
            raise Conflict("Controlled copies are issued only of the effective version.", code="not_effective")
        n = db.scalar("next_copy_no", version_id=version_id)
        row = db.must("issue_copy", version_id=version_id, copy_no=n, holder=holder.strip(), location=location,
                      issued_by=p.user_id, department_id=department_id, request_id=request_id)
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
                  note=reason.strip(), row_version=row_version) is None:
            raise StaleVersion("This copy was already retrieved or changed. Reload and try again.")
