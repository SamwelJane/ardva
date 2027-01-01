"""Company configuration under control: identity of the company, its sites and
departments, QMS settings, document templates and adopted forms.

Every version is made by an approved change (core.config_change): proposed with
before and after values, a reason and an impact assessment; signed step by step
by different people; put into effect on or after its date. The database checks
every rule again and is the only place that writes a version."""

from __future__ import annotations

import datetime as dt
import json
import uuid
from typing import Any

from app.db.base import Db
from app.domain import company_config as cfg
from app.domain.errors import Forbidden, Invalid, NotFound, StaleVersion
from app.domain.numbering import format_number, validate_pattern
from app.domain.policy import Principal, can, require

from .admin import SignatureService
from .auth import AuthService
from .common import AuthState, Pending, need_reason, require_module

LABELS = {"company": "Company identity", "site": "Site", "department": "Department", "qms_settings": "QMS settings",
          "document_template": "Document template", "form": "Standard form"}
SINGLE = {"company": "company", "qms_settings": "qms"}
# The numbers a company usually sets: label and the pattern used until its settings say otherwise.
NUMBER_KEYS: dict[str, tuple[str, str]] = {
    "logbook.logbook": ("Logbook", "LB-{SEQ:5}"), "documents.sop": ("SOP", "SOP-{SEQ:4}"), "documents.policy": ("Policy", "POL-{SEQ:4}"),
    "documents.work_instruction": ("Work instruction", "WI-{SEQ:4}"), "documents.form": ("Form", "FRM-{SEQ:4}"), "documents.protocol": ("Protocol", "PRT-{SEQ:4}"),
    "documents.report": ("Report", "RPT-{SEQ:4}"), "quality.change": ("Change control", "CC-{YYYY}-{SEQ:4}"),
    "quality.deviation": ("Deviation", "DEV-{YYYY}-{SEQ:4}"), "quality.capa": ("CAPA", "CAPA-{YYYY}-{SEQ:4}"),
    "quality.complaint": ("Market complaint", "CMP-{YYYY}-{SEQ:4}"), "quality.recall": ("Recall", "RCL-{YYYY}-{SEQ:3}"),
    "quality.return": ("Goods returned", "RET-{YYYY}-{SEQ:4}"), "quality.audit": ("Audit or self-inspection", "AUD-{YYYY}-{SEQ:3}"),
    "quality.risk": ("Quality risk assessment", "QRM-{YYYY}-{SEQ:4}"),
}


def effective(db: Db, kind: str, subject: str) -> dict | None:
    return db.one("config_current", kind=kind, subject=subject)


def settings_now(db: Db) -> cfg.QmsSettings | None:
    row = effective(db, "qms_settings", "qms")
    return cfg.QmsSettings.model_validate(row["content"]) if row else None


class ConfigurationService:
    def __init__(self, auth: AuthService, signatures: SignatureService) -> None:
        self.auth = auth
        self.signatures = signatures

    # ---- reading --------------------------------------------------------------------------------
    @staticmethod
    def _see(p: Principal) -> None:
        if not any(can(p, x) for x in ("config.read", "config.propose", "config.review", "config.approve")):
            require(p, "config.read")

    def overview(self, db: Db, p: Principal) -> dict:
        self._see(p)
        company = effective(db, "company", "company")
        facts = db.must("tenant_facts")
        return {"company": company, "tenant": facts, "sites": db.all("org_sites"), "departments": db.all("org_departments"),
                "settings": effective(db, "qms_settings", "qms"), "open_changes": db.all("config_changes", kind=None, subject=None, open_only=True),
                "can": {x: can(p, f"config.{x}") for x in ("propose", "review", "approve")}}

    def current(self, db: Db, p: Principal, kind: str, subject: str) -> dict:
        self._see(p)
        subject = self._subject(db, kind, subject, new_ok=True)
        return {"kind": kind, "subject": subject, "label": LABELS[kind], "current": effective(db, kind, subject),
                "live": self._live(db, kind, subject), "versions": db.all("config_versions", kind=kind, subject=subject),
                "changes": db.all("config_changes", kind=kind, subject=subject, open_only=False)}

    def list_current(self, db: Db, p: Principal, kind: str) -> list[dict]:
        self._see(p)
        self._known(kind)
        return db.all("config_all_current", kind=kind)

    def compare(self, db: Db, p: Principal, kind: str, subject: str, older: int, newer: int) -> dict:
        self._see(p)
        a, b = (db.one("config_version_no", kind=kind, subject=subject, version_no=n) for n in (older, newer))
        if a is None or b is None:
            raise NotFound("That version was not found.")
        return {"older": a, "newer": b, "differences": cfg.differences(a["content"], b["content"])}

    def changes(self, db: Db, p: Principal, *, kind: str | None, open_only: bool) -> list[dict]:
        self._see(p)
        return db.all("config_changes", kind=kind, subject=None, open_only=open_only)

    def change(self, db: Db, p: Principal, change_id: uuid.UUID) -> dict:
        self._see(p)
        rec = self._change(db, change_id)
        return {"change": rec, "label": LABELS[rec["kind"]], "steps": db.all("config_steps", change_id=change_id),
                "differences": cfg.differences(rec["before"], rec["after"]),
                "signatures": db.all("signatures_for_record", record_table="core.config_change", record_id=str(change_id)),
                "mine": rec["created_by"] == p.user_id}

    def starting_point(self, db: Db, p: Principal, kind: str) -> dict:
        """What a first proposal can begin from. It applies to nobody until it is approved."""
        self._see(p)
        if kind == "qms_settings":
            have = {r["key"]: r for r in db.all("numbering_rows")}
            rows = {k: {"label": label, "pattern": have[k]["pattern"] if k in have else pattern,
                        "reset_yearly": have[k]["reset_yearly"] if k in have else False, "scope": have[k]["scope"] if k in have else "company"}
                    for k, (label, pattern) in NUMBER_KEYS.items()}
            for r in rows.values():  # an older row may restart yearly without the year in it
                r["reset_yearly"] = r["reset_yearly"] and "{YY" in str(r["pattern"])
            return {"content": cfg.starting_settings(rows)}
        if kind == "document_template":
            return {"layouts": cfg.ready_made(), "header_fields": cfg.HEADER_FIELDS, "footer_fields": cfg.FOOTER_FIELDS, "section_kinds": list(cfg.SECTION_KINDS)}
        if kind == "company":
            return {"content": self._live(db, "company", "company")}
        raise NotFound("There is no starting point for this.")

    def preview_number(self, db: Db, p: Principal, *, pattern: str, reset_yearly: bool, scope: str) -> dict:
        self._see(p)
        validate_pattern(pattern, reset_yearly=reset_yearly, scope=scope)
        facts = db.must("tenant_facts")
        dept = next((d for d in db.all("org_departments") if d["active"]), None)
        site = next((s for s in db.all("org_sites") if s["active"] and (dept is None or dept["site_id"] in (None, s["id"]))), None)
        return {"examples": [format_number(pattern, n, facts["today"], co=facts["code"], site=site["code"] if site else "SITE",
                                           dept=dept["code"] if dept else "DEPT") for n in (1, 2, 27)]}

    # ---- subjects ----------------------------------------------------------------------------------------
    @staticmethod
    def _known(kind: str) -> None:
        if kind not in cfg.KINDS:
            raise NotFound("There is no such kind of configuration.")

    def _subject(self, db: Db, kind: str, subject: str, *, new_ok: bool = False) -> str:
        self._known(kind)
        if kind in SINGLE:
            return SINGLE[kind]
        if kind in ("site", "department"):
            try:
                key = uuid.UUID(subject)
            except ValueError:
                raise NotFound("The record was not found.") from None
            row = db.one("site_row", site_id=key) if kind == "site" else db.one("get_department", department_id=key)
            if row is None:
                raise NotFound(f"The {kind} was not found.")
            return str(key)
        if not (subject and len(subject) <= 60 and all(c.isalnum() or c in "-_." for c in subject)):
            raise Invalid("Give the template or form a short code: letters, digits, - and _.", code="bad_subject")
        return subject

    def _live(self, db: Db, kind: str, subject: str) -> dict:
        """The values in use now, in the shape of a version: the version itself, or the live row before the first one."""
        row = effective(db, kind, subject)
        if row:
            return row["content"]
        if kind == "company":
            return cfg.check("company", {"legal_name": db.must("tenant_facts")["name"]})
        if kind == "site":
            s = db.must("site_row", site_id=uuid.UUID(subject))
            return {k: s[k] for k in ("code", "name", "address", "postal_address", "phone", "email", "licences")}
        if kind == "department":
            d = db.must("get_department", department_id=uuid.UUID(subject))
            return {"code": d["code"], "name": d["name"]}
        return {}

    def _affected(self, db: Db, kind: str, subject: str, after: dict) -> dict:
        if kind in ("company", "site", "department"):
            return db.must("config_affected", department_id=uuid.UUID(subject) if kind == "department" else None,
                           site_id=uuid.UUID(subject) if kind == "site" else None)
        if kind == "qms_settings":
            old = {r["key"]: r for r in db.all("numbering_rows")}
            return {"numbering": [k for k, r in after.get("numbering", {}).items()
                                  if k not in old or (old[k]["pattern"], old[k]["reset_yearly"], old[k]["scope"]) != (r["pattern"], r["reset_yearly"], r["scope"])]}
        return {}

    def _change(self, db: Db, change_id: uuid.UUID) -> dict:
        rec = db.one("config_change", change_id=change_id)
        if rec is None:
            raise NotFound("The change was not found.")
        return rec

    # ---- proposing ------------------------------------------------------------------------------------------
    def _values(self, db: Db, kind: str, subject: str, data: dict) -> dict[str, Any]:
        base = effective(db, kind, subject)
        before = self._live(db, kind, subject)
        after = cfg.check(kind, data["content"])
        if not cfg.differences(before, after):
            raise Invalid("Nothing is different from what is in effect now.", code="no_change")
        if kind == "company" and after["logo_file_id"]:
            f = db.one("get_file", file_id=after["logo_file_id"])
            if f is None or f["content_type"] not in ("image/png", "image/jpeg"):
                raise Invalid("The logo is a PNG or JPEG picture uploaded here.", code="bad_logo")
        if kind == "form":
            after = self._form_number(db, after, base["version_no"] + 1 if base else 1)
        for sid in {after.get("main_site_id")} if kind == "company" else ():
            if sid and db.one("site_row", site_id=uuid.UUID(sid)) is None:
                raise Invalid("The main site was not found.", code="bad_site")
        effective_on = data.get("effective_on") or db.must("tenant_facts")["today"]
        return {"title": (data.get("title") or f"{LABELS[kind]}: change").strip()[:160], "base_version": base["version_no"] if base else 0,
                "before": json.dumps(before, default=str), "after": json.dumps(after, default=str), "reason": need_reason(data.get("reason")),
                "impact": (data.get("impact") or "").strip() or None, "affected": json.dumps(self._affected(db, kind, subject, after), default=str),
                "effective_on": effective_on, "quality_change_id": data.get("quality_change_id")}

    @staticmethod
    def _form_number(db: Db, after: dict, version_no: int) -> dict:
        """The controlled format number of a form comes from its governing procedure, by the pattern in the QMS settings."""
        if not after["document_id"]:
            return after
        doc = db.one("get_document", document_id=uuid.UUID(after["document_id"]))
        if doc is None or doc["status"] == "retired":
            raise Invalid("The governing procedure was not found, or is retired.", code="bad_document", details={"fields": {"document_id": "Choose another one."}})
        if not after["form_no"]:
            raise Invalid("Give the number of the form within its procedure.", code="bad_configuration", details={"fields": {"form_no": "For example 1.4"}})
        pattern = (settings_now(db) or cfg.QmsSettings.model_validate(cfg.starting_settings())).forms.format_no
        number = pattern.replace("{SOP}", doc["number"]).replace("{F}", after["form_no"]).replace("{V}", str(version_no))
        return {**after, "version": version_no, "format_no": number}

    def _may_propose(self, p: Principal) -> None:
        if not (can(p, "config.propose") or can(p, "settings.manage")):
            require(p, "config.propose")

    def propose(self, db: Db, p: Principal, kind: str, subject: str, data: dict) -> dict:
        self._may_propose(p)
        if kind == "document_template":
            require_module(db, "documents")
        subject = self._subject(db, kind, subject)
        values = self._values(db, kind, subject, data)
        db.run("ensure_numbering", key="config.change", pattern="CFG-{YYYY}-{SEQ:4}")
        return db.must("create_config_change", number=db.scalar("next_number", key="config.change"), kind=kind, subject=subject, **values)

    def update(self, db: Db, p: Principal, change_id: uuid.UUID, data: dict) -> dict:
        self._may_propose(p)
        rec = self._change(db, change_id)
        if rec["created_by"] != p.user_id:
            raise Forbidden("The person who proposed the change edits it.")
        db.set_reason("Draft of a configuration change edited")
        out = db.scalar("update_config_change", change_id=change_id, row_version=data["row_version"], **self._values(db, rec["kind"], rec["subject"], data))
        db.set_reason(None)
        if out is None:
            raise StaleVersion("The change was altered by someone else, or was already sent for approval. Reload it.")
        return {"row_version": out}

    def _steps(self, db: Db, rec: dict) -> list[cfg.Step]:
        settings = settings_now(db)
        if settings is None:
            settings = cfg.QmsSettings.model_validate(cfg.starting_settings())
        if rec["kind"] in settings.change_control_for and rec["base_version"] > 0:
            if rec["quality_change_id"] is None:
                raise Invalid("Your QMS settings ask for an approved change control behind this change. Choose it in the draft.", code="change_control_needed")
        return settings.template_steps if rec["kind"] == "document_template" else settings.configuration_steps

    def submit(self, db: Db, state: AuthState, change_id: uuid.UUID, *, row_version: int, signature: dict, pending: Pending) -> dict | None:
        self._may_propose(state.principal)
        rec = self._change(db, change_id)
        if rec["row_version"] != row_version or rec["status"] != "draft":
            raise StaleVersion("The change was altered by someone else. Reload it.")
        if len((rec["impact"] or "").strip()) < 10:
            raise Invalid("Write the impact assessment before sending the change for approval.", code="impact_needed", details={"fields": {"impact": "What this changes, and for whom."}})
        base = effective(db, rec["kind"], rec["subject"])
        if (base["version_no"] if base else 0) != rec["base_version"]:
            raise StaleVersion("Another version came into effect since this was written. Open the draft and save it again to compare with it.")
        steps = self._steps(db, rec)
        method = self.auth.check_signature(db, state, signature["password"], signature.get("code"), pending)
        if method is None:
            return None
        today = db.must("tenant_facts")["today"]
        for i, s in enumerate(steps, 1):
            person = uuid.UUID(s.user_id) if s.user_id else None
            if s.department_head and rec["kind"] == "department":
                person = next((d["head_id"] for d in db.all("org_departments") if str(d["id"]) == rec["subject"]), None) or person
            db.must("add_config_step", change_id=change_id, step_no=i, label=s.label, meaning=s.meaning, role_code=s.role, user_id=person,
                    due_on=today + dt.timedelta(days=s.due_days) if s.due_days else None)
        sig = self.signatures.sign(db, state, record_table="core.config_change", record_id=str(change_id), record_version=row_version + 1, meaning="authored",
                                   content={"record": "core.config_change", "number": rec["number"], "after": rec["after"]}, reason=rec["reason"], auth_method=method)
        db.set_reason(f"Sent for approval: {rec['reason']}")
        out = db.scalar("submit_config_change", change_id=change_id, row_version=row_version, signature_id=sig["id"])
        db.set_reason(None)
        if out is None:
            raise StaleVersion("The change was altered by someone else. Reload it.")
        return {"row_version": out, "signature": sig}

    # ---- deciding ----------------------------------------------------------------------------------------------
    def decide(self, db: Db, state: AuthState, change_id: uuid.UUID, *, accept: bool, note: str | None, signature: dict, pending: Pending) -> dict | None:
        rec = self._change(db, change_id)
        if rec["status"] != "in_approval":
            raise Invalid("The change is not waiting for a signature.", code="wrong_step")
        step = next((s for s in db.all("config_steps", change_id=change_id) if s["status"] == "waiting"), None)
        if step is None or not step["mine"]:
            raise Forbidden("This step is for another person or role.")
        note = (note or "").strip() or None
        if not accept and (note is None or len(note) < 5):
            raise Invalid("Say why the change is refused.", code="reason_required", details={"fields": {"note": "The reason."}})
        method = self.auth.check_signature(db, state, signature["password"], signature.get("code"), pending)
        if method is None:
            return None
        meaning = step["meaning"] if accept else "rejected"
        sig = self.signatures.sign(db, state, record_table="core.config_step", record_id=str(step["id"]), record_version=step["row_version"] + 1, meaning=meaning,
                                   content={"record": "core.config_change", "number": rec["number"], "step": step["label"], "after": rec["after"]}, reason=note, auth_method=method)
        db.set_reason(note or f"{step['label']}: {rec['title']}")
        if db.scalar("sign_config_step", step_id=step["id"], status="signed" if accept else "refused", signature_id=sig["id"], note=note) is None:
            raise StaleVersion("The step was signed by someone else. Reload it.")
        status = "in_approval"
        if not accept:
            status = "rejected"
        elif all(s["status"] == "signed" for s in db.all("config_steps", change_id=change_id)):
            status = "approved"
        if status != "in_approval":
            db.scalar("set_config_status", change_id=change_id, status=status, decided_reason=note, from_status=["in_approval"])
        db.set_reason(None)
        return {"status": status, "signature": sig}

    def withdraw(self, db: Db, p: Principal, change_id: uuid.UUID, reason: str) -> dict:
        rec = self._change(db, change_id)
        if rec["created_by"] != p.user_id and not can(p, "config.approve"):
            raise Forbidden("The person who proposed the change, or an approver, withdraws it.")
        reason = need_reason(reason)
        db.set_reason(reason)
        if db.scalar("set_config_status", change_id=change_id, status="withdrawn", decided_reason=reason, from_status=["draft", "in_approval", "approved"]) is None:
            raise Invalid("The change is already decided.", code="wrong_step")
        db.set_reason(None)
        return {"status": "withdrawn"}

    def activate(self, db: Db, p: Principal, change_id: uuid.UUID, note: str) -> dict:
        if not (can(p, "config.approve") or can(p, "config.propose")):
            require(p, "config.approve")
        rec = self._change(db, change_id)
        db.set_reason(f"{rec['number']}: {need_reason(note)}")
        version = db.scalar("activate_config", change_id=change_id, note=note)
        db.set_reason(None)
        return {"status": "effective", "version_no": version}

    def tasks(self, db: Db, p: Principal) -> dict:
        return {"configuration_to_sign": db.all("config_tasks") if can(p, "config.review") or can(p, "config.approve") else []}


class OrganisationService:
    """Areas, sub-departments, heads, people in several departments, and deputies."""

    def structure(self, db: Db, p: Principal) -> dict:
        return {"sites": db.all("org_sites"), "departments": db.all("org_departments"), "areas": db.all("org_areas"),
                "can_manage": can(p, "departments.manage")}

    def place_department(self, db: Db, p: Principal, department_id: uuid.UUID, data: dict) -> dict:
        require(p, "departments.manage")
        if data.get("head_id") and db.one("active_user", user_id=data["head_id"]) is None:
            raise Invalid("Choose an active person as the head.", code="bad_person")
        db.set_reason(need_reason(data["reason"]))
        out = db.scalar("set_department_place", department_id=department_id, parent_id=data["parent_id"], head_id=data["head_id"], site_id=data["site_id"],
                        active=data["active"], row_version=data["row_version"])
        db.set_reason(None)
        if out is None:
            raise StaleVersion("Someone else changed this department. Reload it and try again.")
        return {"row_version": out}

    def link_area(self, db: Db, p: Principal, area_id: uuid.UUID, site_id: uuid.UUID | None, reason: str) -> dict:
        require(p, "departments.manage")
        db.set_reason(need_reason(reason))
        out = db.scalar("set_area_site", area_id=area_id, site_id=site_id)
        db.set_reason(None)
        if out is None:
            raise Invalid("Only the top area, a site, is linked to a company site.", code="bad_area")
        return {"row_version": out}

    def person(self, db: Db, p: Principal, user_id: uuid.UUID) -> dict:
        require(p, "users.read")
        return {"departments": db.all("person_departments", user_id=user_id)}

    def set_person(self, db: Db, p: Principal, user_id: uuid.UUID, *, department_ids: list[uuid.UUID], cadre: str | None, reason: str) -> dict:
        require(p, "users.manage")
        db.set_reason(need_reason(reason))
        have = {r["department_id"] for r in db.all("person_departments", user_id=user_id)}
        for d in set(department_ids) | have:
            db.run("set_person_department", user_id=user_id, department_id=d, active=d in set(department_ids))
        db.run("set_person_cadre", user_id=user_id, cadre=(cadre or "").strip() or None)
        db.set_reason(None)
        return self.person(db, p, user_id)

    # ---- deputies ------------------------------------------------------------------------------------------
    def deputies(self, db: Db, p: Principal) -> dict:
        return {"rows": db.all("delegations", everyone=can(p, "users.manage") or can(p, "audit.read")), "delegable": db.all("delegable", user_id=p.user_id),
                "acting_for": db.all("delegation_acting_for"), "me": p.user_id}

    def delegable(self, db: Db, p: Principal, user_id: uuid.UUID) -> list[dict]:
        if user_id != p.user_id:
            require(p, "users.manage")
        return db.all("delegable", user_id=user_id)

    def name_deputy(self, db: Db, p: Principal, data: dict) -> dict:
        principal = data.get("principal_id") or p.user_id
        if principal != p.user_id:
            require(p, "users.manage")
        return db.must("create_delegation", principal_id=principal, deputy_id=data["deputy_id"], permissions=data["permissions"], starts_on=data["starts_on"],
                       ends_on=data["ends_on"], reason=need_reason(data["reason"]))

    def answer(self, db: Db, p: Principal, delegation_id: uuid.UUID, *, status: str, row_version: int, reason: str | None) -> dict:
        db.set_reason(need_reason(reason) if status == "revoked" else f"Deputy {status}")
        out = db.scalar("set_delegation", delegation_id=delegation_id, status=status, reason=reason if status == "revoked" else None, row_version=row_version)
        db.set_reason(None)
        if out is None:
            raise StaleVersion("The deputy record was changed. Reload it.")
        return {"row_version": out}

    def denials(self, db: Db, p: Principal) -> list[dict]:
        require(p, "audit.read")
        return db.all("access_denials")
