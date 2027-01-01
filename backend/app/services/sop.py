"""SOP management around the document register: who may read a document, its
annexures, copy requests and receipts, periodic review and its extension, the
quarterly review of the index, specimen signatures, the coverage register and
the standard forms. The database checks every rule again."""

from __future__ import annotations

import datetime as dt
import uuid
from typing import Any

from app.db.base import Db
from app.domain import document_content as text
from app.domain.company_config import Review, Template
from app.domain.errors import Conflict, Forbidden, Invalid, NotFound, StaleVersion
from app.domain.policy import Principal, can, departments_for, require

from .admin import SignatureService
from .auth import AuthService
from .common import AuthState, Pending, need_reason, require_module
from .configuration import settings_now
from .documents import DocumentService, readable

MODULE = "documents"
STALE = "The record was changed by someone else, or is already decided. Reload it."
OPERATIONS = {"sterile": "Sterile manufacture", "cs": "Controlled substances", "serial": "Serialisation"}
COVERAGE = ("required", "not_created", "draft", "under_review", "awaiting_approval", "approved", "effective", "under_revision", "obsolete", "not_applicable")


def add_months(day: dt.date, n: int) -> dt.date:
    y, m = divmod(day.month - 1 + n, 12)
    year, month = day.year + y, m + 1
    last = (dt.date(year + month // 12, month % 12 + 1, 1) - dt.timedelta(days=1)).day
    return dt.date(year, month, min(day.day, last))


class SopService:
    MODULE = MODULE

    def __init__(self, auth: AuthService, signatures: SignatureService, documents: DocumentService) -> None:
        self.auth = auth
        self.signatures = signatures
        self.documents = documents

    # ---- helpers ------------------------------------------------------------------------------------
    def _doc(self, db: Db, p: Principal, document_id: uuid.UUID) -> dict:
        require_module(db, MODULE)
        doc = db.one("get_document", document_id=document_id)
        if doc is None:
            raise NotFound("The document was not found.")
        readable(db, p, document_id)
        return doc

    @staticmethod
    def _scope(p: Principal) -> list | None:
        scope = departments_for(p, "docs.read")
        if scope is not None and not scope:
            raise Forbidden("You do not have permission to read documents.", details={"permission": "docs.read"})
        return None if scope is None else sorted(scope)

    @staticmethod
    def _done(row: Any, why: str = STALE) -> dict:
        if row is None:
            raise StaleVersion(why)
        return {"row_version": row}

    def _sign(self, db: Db, state: AuthState, table: str, record_id: Any, version: int, meaning: str, content: dict, signature: dict, pending: Pending,
              reason: str | None = None) -> dict | None:
        method = self.auth.check_signature(db, state, signature.get("password", ""), signature.get("code"), pending)
        if method is None:
            return None
        return self.signatures.sign(db, state, record_table=table, record_id=str(record_id), record_version=version, meaning=meaning,
                                    content={"record": table, **content}, reason=reason, auth_method=method)

    def options(self, db: Db, p: Principal) -> dict:
        """What the screens offer when a document is written: approved templates, the review rules and the editions."""
        require_module(db, MODULE)
        self._scope(p)
        s = settings_now(db)
        return {"templates": [{"code": t["subject"], "version_no": t["version_no"], **{k: t["content"][k] for k in ("name", "description", "doc_types", "department_ids", "extra_sections")},
                               "sections": t["content"]["sections"]} for t in db.all("config_all_current", kind="document_template")],
                "review": (s.review if s else Review()).model_dump(), "edition": s.editions.model_dump() if s else None,
                "chains": [c.model_dump(mode="json") for c in s.document_chains] if s else [], "annexure_label": s.forms.annexure_label if s else "roman",
                "can": {"manage": can(p, "docs.manage"), "copies": can(p, "docs.copies"), "author": can(p, "docs.author") or bool(departments_for(p, "docs.author"))}}

    # ---- access ---------------------------------------------------------------------------------------
    def access(self, db: Db, p: Principal, document_id: uuid.UUID) -> dict:
        doc = self._doc(db, p, document_id)
        return {"restricted": doc["restricted"], "site_wide": doc["site_wide"], "site_id": doc["site_id"], "row_version": doc["row_version"],
                "shares": db.all("document_access", document_id=document_id), "can_manage": can(p, "docs.manage", doc["department_id"])}

    def set_scope(self, db: Db, p: Principal, document_id: uuid.UUID, *, restricted: bool, site_wide: bool, site_id: uuid.UUID | None, row_version: int, reason: str) -> dict:
        doc = self._doc(db, p, document_id)
        require(p, "docs.manage", doc["department_id"])
        if restricted and doc["department_id"] is None:
            raise Invalid("A restricted document belongs to a department.", code="bad_scope")
        if restricted and site_wide:
            raise Invalid("A document is either restricted or for the whole site.", code="bad_scope")
        db.set_reason(need_reason(reason))
        out = db.scalar("set_document_scope", document_id=document_id, restricted=restricted, site_wide=site_wide, site_id=site_id, row_version=row_version)
        db.set_reason(None)
        return self._done(out)

    def share(self, db: Db, p: Principal, document_id: uuid.UUID, *, kind: str, target: str, reason: str) -> dict:
        doc = self._doc(db, p, document_id)
        require(p, "docs.manage", doc["department_id"])
        params: dict[str, Any] = {"department_id": None, "site_id": None, "user_id": None, "role_code": None}
        if kind == "role":
            if not any(r["code"] == target for r in db.all("list_roles")):
                raise Invalid("Choose a role of your company.", code="bad_role")
            params["role_code"] = target
        else:
            try:
                params[f"{kind}_id"] = key = uuid.UUID(target)
            except ValueError:
                raise Invalid("Choose who may read the document.", code="bad_target") from None
            if kind == "user" and db.one("active_user", user_id=key) is None:
                raise Invalid("Choose an active person.", code="bad_person")
        if any(a["active"] and a["kind"] == kind and str(a[f"{kind}_id" if kind != "role" else "role_code"]) == target for a in db.all("document_access", document_id=document_id)):
            raise Conflict("The document is already shared with them.", code="already_shared")
        why = need_reason(reason)
        db.set_reason(why)
        out = db.must("grant_access", document_id=document_id, kind=kind, reason=why, **params)
        db.set_reason(None)
        return out

    def unshare(self, db: Db, p: Principal, document_id: uuid.UUID, access_id: uuid.UUID, reason: str) -> None:
        doc = self._doc(db, p, document_id)
        require(p, "docs.manage", doc["department_id"])
        db.set_reason(need_reason(reason))
        if db.scalar("end_access", access_id=access_id, document_id=document_id) is None:
            raise StaleVersion("This access has already ended.")
        db.set_reason(None)

    # ---- annexures ---------------------------------------------------------------------------------------
    def _draft(self, db: Db, p: Principal, version_id: uuid.UUID) -> dict:
        require_module(db, MODULE)
        v = db.one("get_version", version_id=version_id)
        if v is None:
            raise NotFound("The version was not found.")
        readable(db, p, v["document_id"])
        require(p, "docs.author", v["department_id"])
        if v["status"] != "draft":
            raise Conflict("Annexures change only while the version is a draft.", code="version_locked")
        return v

    def _annexure(self, db: Db, data: dict) -> dict:
        kind = data["kind"]
        out = {"title": data["title"].strip(), "kind": kind, "body": data.get("body") or "" if kind == "text" else "", "file_id": data.get("file_id") if kind == "file" else None,
               "form_code": data.get("form_code") if kind == "form" else None, "template_code": data.get("template_code") if kind == "logbook" else None}
        if kind == "file" and (out["file_id"] is None or db.one("get_file", file_id=out["file_id"]) is None):
            raise Invalid("Attach the file of the annexure.", code="bad_annexure")
        if kind == "form" and not any(f["code"] == out["form_code"] and f["content"] for f in db.all("standard_forms")):
            raise Invalid("Choose a form your company has approved.", code="bad_annexure")
        if kind == "logbook" and not any(t["code"] == out["template_code"] and t["status"] == "approved" for t in db.all("list_templates", status=None)):
            raise Invalid("Choose an approved logbook format.", code="bad_annexure")
        if kind == "text" and not out["body"].strip():
            raise Invalid("Write the annexure.", code="bad_annexure")
        return out

    def add_annexure(self, db: Db, p: Principal, version_id: uuid.UUID, data: dict) -> dict:
        self._draft(db, p, version_id)
        n = len(db.all("annexures", version_id=version_id)) + 1
        s = settings_now(db)
        return db.must("add_annexure", version_id=version_id, seq=n, label=text.annexure_label(s.forms.annexure_label if s else "roman", n), **self._annexure(db, data))

    def update_annexure(self, db: Db, p: Principal, version_id: uuid.UUID, annexure_id: uuid.UUID, data: dict) -> dict:
        self._draft(db, p, version_id)
        db.set_reason("Annexure edited in the draft")
        out = db.scalar("update_annexure", annexure_id=annexure_id, version_id=version_id, row_version=data["row_version"], **self._annexure(db, data))
        db.set_reason(None)
        return self._done(out)

    def order_annexures(self, db: Db, p: Principal, version_id: uuid.UUID, ids: list[uuid.UUID], remove: uuid.UUID | None = None) -> list[dict]:
        """The annexures in a new order, renumbered from the first one. One can be taken out at the same time."""
        self._draft(db, p, version_id)
        rows = {a["id"]: a for a in db.all("annexures", version_id=version_id)}
        if remove is not None:
            if remove not in rows:
                raise NotFound("The annexure was not found.")
            db.set_reason("Annexure taken out of the draft")
            self._done(db.scalar("remove_annexure", annexure_id=remove, version_id=version_id, row_version=rows.pop(remove)["row_version"]))
            ids = [i for i in ids if i != remove] or list(rows)
        if sorted(map(str, ids)) != sorted(map(str, rows)):
            raise Invalid("Give every annexure of the draft once.", code="bad_order")
        s = settings_now(db)
        style = s.forms.annexure_label if s else "roman"
        db.set_reason("Annexures put in order")
        for base in (50, 0):  # through free places first: two annexures never share one
            for i, key in enumerate(ids, 1):
                db.run("move_annexure", annexure_id=key, seq=base + i, label=text.annexure_label(style, i))
        db.set_reason(None)
        return db.all("annexures", version_id=version_id)

    # ---- comparing versions ---------------------------------------------------------------------------------
    def compare(self, db: Db, p: Principal, document_id: uuid.UUID, older: int, newer: int) -> dict:
        self._doc(db, p, document_id)
        ids = {v["version_no"]: v["id"] for v in db.all("versions_of", document_id=document_id)}
        if older not in ids or newer not in ids:
            raise NotFound("That version was not found.")
        a, b = (db.must("get_version", version_id=ids[n]) for n in (older, newer))
        if a["content"] and b["content"]:
            sections = text.compare(a["content"], b["content"])
        else:
            la, lb = ([x for x in v["body"].split("\n") if x.strip()] for v in (a, b))
            sections = [{"title": "Text", "state": "same" if la == lb else "changed", "before": la, "after": lb}]
        names = {n: [(x["label"], x["title"]) for x in db.all("annexures", version_id=ids[n])] for n in (older, newer)}
        facts = [{"field": f, "before": a[k], "after": b[k]} for f, k in (("Title", "title"), ("Edition", "edition"), ("Template", "template_code"), ("Template version", "template_version")) if a[k] != b[k]]
        return {"older": older, "newer": newer, "facts": facts, "sections": sections, "annexures": {"before": names[older], "after": names[newer]}, "change_summary": b["change_summary"]}

    # ---- copies ------------------------------------------------------------------------------------------------
    def copy_requests(self, db: Db, p: Principal, *, document_id: uuid.UUID | None = None, open_only: bool = False) -> list[dict]:
        require_module(db, MODULE)
        self._scope(p)
        return db.all("copy_requests", document_id=document_id, open_only=open_only, everyone=can(p, "docs.copies"))

    def request_copies(self, db: Db, p: Principal, document_id: uuid.UUID, *, copies: int, location: str, reason: str, department_id: uuid.UUID | None,
                       lost_copy_id: uuid.UUID | None, deviation_number: str | None) -> dict:
        doc = self._doc(db, p, document_id)
        if doc["status"] != "effective":
            raise Conflict("Copies are made only of an effective document.", code="not_effective")
        deviation = db.scalar("deviation_by_number", number=deviation_number.strip()) if deviation_number else None
        if deviation_number and deviation is None:
            raise Invalid("The deviation was not found.", code="bad_deviation", details={"fields": {"deviation_number": "Not found."}})
        if lost_copy_id is not None:
            copy = db.one("get_copy", copy_id=lost_copy_id)
            if copy is None or copy["document_id"] != document_id:
                raise Invalid("The lost copy is not a copy of this document.", code="bad_copy")
            if deviation is None:
                raise Invalid("A lost controlled copy is a deviation. Give its number.", code="deviation_needed", details={"fields": {"deviation_number": "Needed for a lost copy."}})
        db.run("ensure_numbering", key="documents.copy_request", pattern="CPR-{YYYY}-{SEQ:4}")
        return db.must("create_copy_request", number=db.scalar("issue_number", key="documents.copy_request", department_id=doc["department_id"], site_id=doc["site_id"]), document_id=document_id,
                       copies=copies, department_id=department_id, location=location.strip(), reason=reason.strip(), lost_copy_id=lost_copy_id, deviation_id=deviation)

    def decide_copies(self, db: Db, p: Principal, request_id: uuid.UUID, *, decision: str, note: str | None, holder: str | None, row_version: int) -> dict:
        require_module(db, MODULE)
        r = db.one("copy_request", request_id=request_id)
        if r is None:
            raise NotFound("The request was not found.")
        if decision == "withdrawn":
            if r["requested_by"] != p.user_id:
                raise Forbidden("The person who asked withdraws the request.")
        else:
            require(p, "docs.copies", r["owner_department_id"])
        status = {"issue": "issued", "refuse": "refused", "withdrawn": "withdrawn"}[decision]
        db.set_reason((note or "").strip() or f"{r['number']} {status}")
        self._done(db.scalar("decide_copy_request", request_id=request_id, status=status, note=(note or "").strip() or None, row_version=row_version))
        made = []
        if status == "issued":
            version = next((v for v in db.all("versions_of", document_id=r["document_id"]) if v["status"] == "effective"), None)
            if version is None:
                raise Conflict("The document has no effective version any more.", code="not_effective")
            for _ in range(r["copies"]):
                made.append(self.documents.issue_copy(db, p, version["id"], holder=(holder or r["location"]).strip(), location=r["location"], department_id=r["department_id"], request_id=request_id))
        db.set_reason(None)
        return {"status": status, "copies": made}

    def copies(self, db: Db, p: Principal, *, document_id: uuid.UUID | None, open_only: bool) -> list[dict]:
        require_module(db, MODULE)
        return db.all("copy_register", document_id=document_id, open_only=open_only, departments=self._scope(p))

    def copy_step(self, db: Db, p: Principal, copy_id: uuid.UUID, step: str, *, row_version: int, reason: str | None) -> dict:
        require_module(db, MODULE)
        c = db.one("get_copy", copy_id=copy_id)
        if c is None:
            raise NotFound("The copy was not found.")
        doc = self._doc(db, p, c["document_id"])
        if step == "receive":
            if c["issued_by"] == p.user_id:
                raise Forbidden("The person who receives the copy confirms it, not the one who issued it.")
            db.set_reason("Copy received")
            out = db.scalar("receive_copy", copy_id=copy_id, row_version=row_version)
        else:
            require(p, "docs.copies", doc["department_id"])
            db.set_reason(need_reason(reason))
            out = db.scalar("destroy_copy", copy_id=copy_id, row_version=row_version)
        db.set_reason(None)
        return self._done(out)

    # ---- periodic review ---------------------------------------------------------------------------------------------
    def reviews(self, db: Db, p: Principal) -> dict:
        require_module(db, MODULE)
        s = settings_now(db)
        rules = s.review if s else Review()
        return {"rules": rules.model_dump(), "due": db.all("reviews_due", within_days=max(rules.window_days, 30), departments=self._scope(p)),
                "extensions": [e for e in db.all("extensions", document_id=None, open_only=True) if can(p, "docs.read", e["department_id"])],
                "can": {"review": can(p, "docs.review") or bool(departments_for(p, "docs.review")), "approve": can(p, "docs.approve") or bool(departments_for(p, "docs.approve"))}}

    def review_history(self, db: Db, p: Principal, document_id: uuid.UUID) -> dict:
        doc = self._doc(db, p, document_id)
        s = settings_now(db)
        window = (s.review if s else Review()).window_days
        return {"opens_on": doc["review_due"] and doc["review_due"] - dt.timedelta(days=window), "today": db.must("tenant_facts")["today"],
                "reviews": db.all("periodic_reviews", document_id=document_id), "extensions": db.all("extensions", document_id=document_id, open_only=False)}

    def _effective(self, db: Db, document_id: uuid.UUID) -> dict:
        v = next((v for v in db.all("versions_of", document_id=document_id) if v["status"] == "effective"), None)
        if v is None:
            raise Conflict("Only an effective document is reviewed.", code="not_effective")
        return v

    def review(self, db: Db, state: AuthState, document_id: uuid.UUID, *, outcome: str, findings: str, row_version: int, signature: dict, pending: Pending) -> dict | None:
        p = state.principal
        doc = self._doc(db, p, document_id)
        require(p, "docs.review", doc["department_id"])
        v = self._effective(db, document_id)
        if doc["row_version"] != row_version:
            raise StaleVersion("The document was changed by someone else. Reload it.")
        s = settings_now(db)
        rules = s.review if s else Review(period_months=doc["review_period_months"])
        today = db.must("tenant_facts")["today"]
        if doc["review_due"] and today < doc["review_due"] - dt.timedelta(days=rules.window_days) and outcome == "no_change":
            raise Conflict(f"The review opens {rules.window_days} days before it is due on {doc['review_due']:%d %b %Y}.", code="too_early")
        next_due = add_months(today, doc["review_period_months"]) if outcome == "no_change" else None
        sig = self._sign(db, state, "docs.document", document_id, row_version, "reviewed",
                         {"document": doc["number"], "version": v["version_no"], "outcome": outcome, "findings": findings.strip(), "next_due": str(next_due or "")}, signature, pending)
        if sig is None:
            return None
        out = db.must("add_periodic_review", document_id=document_id, version_id=v["id"], outcome=outcome, findings=findings.strip(), was_due=doc["review_due"], next_due=next_due, signature_id=sig["id"])
        if next_due:
            db.set_reason("Periodic review: no change needed")
            db.scalar("set_review_due", document_id=document_id, review_due=next_due)
            db.set_reason(None)
        return {**out, "next_due": next_due}

    def ask_extension(self, db: Db, p: Principal, document_id: uuid.UUID, *, new_due: dt.date, reason: str) -> dict:
        doc = self._doc(db, p, document_id)
        if not (can(p, "docs.author", doc["department_id"]) or can(p, "docs.review", doc["department_id"]) or can(p, "docs.manage", doc["department_id"])):
            require(p, "docs.author", doc["department_id"])
        v = self._effective(db, document_id)
        if doc["review_due"] is None or new_due <= doc["review_due"]:
            raise Invalid("The new date is after the present review date.", code="bad_date")
        return db.must("add_extension", document_id=document_id, version_id=v["id"], cycle_start=db.scalar("review_cycle_start", document_id=document_id), old_due=doc["review_due"],
                       new_due=new_due, reason=reason.strip())

    def decide_extension(self, db: Db, state: AuthState, extension_id: uuid.UUID, *, accept: bool, note: str | None, row_version: int, signature: dict, pending: Pending) -> dict | None:
        require_module(db, MODULE)
        e = db.one("extension", extension_id=extension_id)
        if e is None:
            raise NotFound("The request was not found.")
        require(state.principal, "docs.approve", e["department_id"])
        if e["requested_by"] == state.principal.user_id:
            raise Forbidden("The person who asks does not decide the extension.")
        sig = self._sign(db, state, "docs.review_extension", extension_id, row_version, "approved" if accept else "rejected",
                         {"document": e["document_number"], "old_due": str(e["old_due"]), "new_due": str(e["new_due"]), "reason": e["reason"]}, signature, pending, (note or "").strip() or None)
        if sig is None:
            return None
        db.set_reason((note or "").strip() or "Extension of the review date approved")
        out = self._done(db.scalar("decide_extension", extension_id=extension_id, status="approved" if accept else "refused", note=(note or "").strip() or None, signature_id=sig["id"], row_version=row_version))
        if accept:
            db.scalar("set_review_due", document_id=e["document_id"], review_due=e["new_due"])
        db.set_reason(None)
        return out

    # ---- review of the index ----------------------------------------------------------------------------------------------
    def index(self, db: Db, p: Principal, *, doc_type: str | None) -> list[dict]:
        require_module(db, MODULE)
        return db.all("master_index", doc_type=doc_type, departments=self._scope(p))

    def index_reviews(self, db: Db, p: Principal) -> dict:
        require_module(db, MODULE)
        self._scope(p)
        s = settings_now(db)
        months = (s.review if s else Review()).index_review_months
        rows = db.all("index_reviews")
        last = next((r for r in rows if r["status"] == "completed"), None)
        return {"reviews": rows, "every_months": months, "next_due": add_months(last["period_end"], months) if last else None, "can_manage": can(p, "docs.manage")}

    def index_review(self, db: Db, p: Principal, review_id: uuid.UUID) -> dict:
        require_module(db, MODULE)
        require(p, "docs.manage")
        r = next((x for x in db.all("index_reviews") if x["id"] == review_id), None)
        if r is None:
            raise NotFound("The review was not found.")
        return {"review": r, "items": db.all("index_review_items", review_id=review_id),
                "signatures": db.all("signatures_for_record", record_table="docs.index_review", record_id=str(review_id))}

    def open_index_review(self, db: Db, p: Principal) -> dict:
        require_module(db, MODULE)
        require(p, "docs.manage")
        s = settings_now(db)
        today = db.must("tenant_facts")["today"]
        rows = db.all("index_reviews")
        if any(r["status"] == "open" for r in rows):
            raise Conflict("A review of the index is already open.", code="review_open")
        start = rows[0]["period_end"] if rows else add_months(today, -(s.review if s else Review()).index_review_months)
        if start >= today:
            raise Conflict("The index was reviewed up to today already.", code="too_early")
        db.run("ensure_numbering", key="documents.index_review", pattern="IDX-{YYYY}-{SEQ:2}")
        out = db.must("open_index_review", number=db.scalar("issue_number", key="documents.index_review", department_id=None, site_id=None), period_start=start, period_end=today)
        db.run("fill_index_review", review_id=out["id"])
        return out

    def check_index(self, db: Db, p: Principal, review_id: uuid.UUID, *, item_id: uuid.UUID | None, finding: str, note: str | None, row_version: int | None, rest: list[uuid.UUID] | None) -> dict:
        require_module(db, MODULE)
        require(p, "docs.manage")
        db.set_reason((note or "").strip() or "Line of the index checked")
        if rest is not None:  # several lines the reviewer has looked at, all correct
            db.run("check_index_rest", review_id=review_id, item_ids=rest)
            out: dict = {"checked": len(rest)}
        else:
            out = self._done(db.scalar("check_index_item", item_id=item_id, review_id=review_id, finding=finding, note=(note or "").strip() or None, row_version=row_version))
        db.set_reason(None)
        return out

    def complete_index_review(self, db: Db, state: AuthState, review_id: uuid.UUID, *, conclusion: str, row_version: int, signature: dict, pending: Pending) -> dict | None:
        require_module(db, MODULE)
        require(state.principal, "docs.manage")
        items = db.all("index_review_items", review_id=review_id)
        left = sum(i["finding"] is None for i in items)
        if left:
            raise Conflict(f"{left} lines of the index are not checked yet.", code="lines_open")
        sig = self._sign(db, state, "docs.index_review", review_id, row_version, "reviewed",
                         {"items": [[i["number"], i["edition"], i["finding"], i["note"]] for i in items], "conclusion": conclusion.strip()}, signature, pending)
        if sig is None:
            return None
        db.set_reason("Review of the index completed")
        out = self._done(db.scalar("complete_index_review", review_id=review_id, conclusion=conclusion.strip(), signature_id=sig["id"], row_version=row_version))
        db.set_reason(None)
        return out

    # ---- specimen signatures ----------------------------------------------------------------------------------------------------
    def specimens(self, db: Db, p: Principal, *, history: bool = False) -> dict:
        require_module(db, MODULE)
        everyone = can(p, "docs.manage") or can(p, "docs.release") or can(p, "audit.read")
        return {"specimens": db.all("specimens", history=history and everyone, user_id=None if everyone else p.user_id), "me": str(p.user_id), "can_verify": can(p, "docs.manage")}

    def give_specimen(self, db: Db, p: Principal, *, initials: str, file_id: uuid.UUID | None) -> dict:
        require_module(db, MODULE)
        if file_id is not None:
            f = db.one("get_file", file_id=file_id)
            if f is None or f["content_type"] not in ("image/png", "image/jpeg"):
                raise Invalid("The specimen is a PNG or JPEG picture.", code="bad_file")
        others = db.all("specimens", history=False, user_id=None)
        if any(s["initials"].upper() == initials.strip().upper() and s["user_id"] != p.user_id for s in others):
            raise Conflict("Someone else already signs with these initials.", code="initials_taken", details={"fields": {"initials": "Already taken."}})
        db.set_reason("New specimen signature")
        db.run("replace_specimen")
        out = db.must("add_specimen", initials=initials.strip(), file_id=file_id)
        db.set_reason(None)
        return out

    def verify_specimen(self, db: Db, p: Principal, specimen_id: uuid.UUID, row_version: int) -> dict:
        require_module(db, MODULE)
        require(p, "docs.manage")
        db.set_reason("Specimen signature compared with the person and confirmed")
        out = self._done(db.scalar("verify_specimen", specimen_id=specimen_id, row_version=row_version))
        db.set_reason(None)
        return out

    # ---- coverage --------------------------------------------------------------------------------------------------------------------
    def coverage(self, db: Db, p: Principal, *, state: str | None = None, department_id: uuid.UUID | None = None, site_id: uuid.UUID | None = None, search: str | None = None) -> dict:
        require_module(db, MODULE)
        self._scope(p)
        rows = db.all("coverage", state=None, department_id=department_id, site_id=site_id, search=(search or "").strip() or None)
        needed = [r for r in rows if r["coverage"] != "not_applicable"]
        done = ("effective", "under_revision")

        def tally(items: list[dict]) -> dict:
            return {"needed": len(items), "effective": sum(r["coverage"] in done for r in items), "late": sum(r["late"] for r in items)}

        def by(key: str, label: str) -> list[dict]:
            names = sorted({r[key] or label for r in needed})
            return [{"name": n, **tally([r for r in needed if (r[key] or label) == n])} for n in names]

        return {"rows": [r for r in rows if state is None or r["coverage"] == state], "counts": {k: sum(r["coverage"] == k for r in rows) for k in COVERAGE}, "total": tally(needed),
                "by_department": by("department_name", "No department yet"), "by_site": by("site_name", "Whole company"), "by_area": by("area", ""), "can_manage": can(p, "docs.manage"),
                "note": "Counts of documents against your own list. They do not show compliance with GMP: that needs inspection and validation."}

    def catalogue(self, db: Db, p: Principal) -> dict:
        require_module(db, MODULE)
        self._scope(p)
        return {"titles": db.all("catalogue"), "operations": OPERATIONS}

    def adopt(self, db: Db, p: Principal, *, codes: list[str] | None, operations: list[str], site_id: uuid.UUID | None) -> dict:
        require_module(db, MODULE)
        require(p, "docs.manage")
        return {"added": len(db.all("adopt_catalogue", codes=codes, operations=operations, site_id=site_id))}

    def add_requirement(self, db: Db, p: Principal, data: dict) -> dict:
        require_module(db, MODULE)
        require(p, "docs.manage")
        if any(r["code"].lower() == data["code"].strip().lower() and r["site_id"] == data["site_id"] for r in db.all("coverage", state=None, department_id=None, site_id=None, search=data["code"].strip())):
            raise Conflict("This code is already in the register.", code="duplicate", details={"fields": {"code": "Already used."}})
        return db.must("add_sop_requirement", **{**data, "code": data["code"].strip(), "title": data["title"].strip()})

    def update_requirement(self, db: Db, p: Principal, requirement_id: uuid.UUID, data: dict) -> dict:
        require_module(db, MODULE)
        require(p, "docs.manage")
        row = db.one("sop_requirement", requirement_id=requirement_id)
        if row is None:
            raise NotFound("The requirement was not found.")
        if data["document_id"] is not None:
            self._doc(db, p, data["document_id"])
        if not data["applicable"]:
            if len((data["not_applicable_reason"] or "").strip()) < 5:
                raise Invalid("Say why it does not apply to your company.", code="reason_required", details={"fields": {"not_applicable_reason": "Needed."}})
        else:
            data["not_applicable_reason"] = None
        reason = need_reason(data.pop("reason"))
        db.set_reason(reason)
        out = self._done(db.scalar("update_sop_requirement", requirement_id=requirement_id, **data))
        db.set_reason(None)
        return out

    def template_of(self, db: Db, code: str) -> Template:
        row = next((t for t in db.all("config_all_current", kind="document_template") if t["subject"] == code), None)
        if row is None:
            raise NotFound("The template was not found, or is not approved yet.")
        return Template.model_validate(row["content"])

    # ---- tasks ---------------------------------------------------------------------------------------------------------------------------
    def tasks(self, db: Db, p: Principal) -> dict:
        out: dict[str, list] = {"copies_requested": [], "reviews_due": [], "extensions_to_decide": []}
        if can(p, "docs.copies"):
            out["copies_requested"] = [r for r in db.all("copy_requests", document_id=None, open_only=True, everyone=True) if r["requested_by"] != p.user_id]
        if can(p, "docs.review") or departments_for(p, "docs.review"):
            out["reviews_due"] = [d for d in db.all("reviews_due", within_days=30, departments=None) if can(p, "docs.review", d["department_id"]) and d["open_status"] is None][:50]
        if can(p, "docs.approve") or departments_for(p, "docs.approve"):
            out["extensions_to_decide"] = [e for e in db.all("extensions", document_id=None, open_only=True) if can(p, "docs.approve", e["department_id"]) and e["requested_by"] != p.user_id]
        return out
