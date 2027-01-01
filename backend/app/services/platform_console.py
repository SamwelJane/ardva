"""What Ardva staff do in the console: companies, agreements, the logbook library, requests from companies and the
adaptation of a logbook for one company.

Staff configure and propose. They read how a company is set up, never what it records, and they approve nothing for a
company: an adaptation goes to the company, whose own quality unit takes it over and approves it (see
logbook_requests.py). The database enforces both (db/sql/0039).
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import uuid
from typing import Any

from app.db.base import Db
from app.domain.errors import Conflict, Forbidden, Invalid, NotFound, StaleVersion
from app.domain.logbook_compare import compare
from app.output.format_sample import checked, sample_page
from app.security import passwords, totp
from app.security.tokens import SecretBox

from .audit_files import FileService
from .platform import PlatformService, Staff

ROLES = {"super_admin": "Super administrator", "operations": "Operations administrator", "templates": "Logbook and template administrator", "support": "Support", "consultant": "Consultant"}
MANAGE = ("super_admin", "operations")
LIBRARY = ("super_admin", "operations", "templates")
ADAPT = ("super_admin", "operations", "templates", "consultant")
# What Ardva may do with a request, and what the step is called in its history.
STEPS = {"received": "Received by Ardva", "under_review": "Under review", "info_requested": "More information asked", "accepted": "Accepted", "rejected": "Refused",
         "in_development": "In development", "completed": "Completed"}
FORMAT = ("name", "purpose", "header", "columns", "layout", "instructions")


def allow(staff: Staff, roles: tuple[str, ...]) -> None:
    if staff.role not in roles:
        raise Forbidden(f"Your role ({ROLES[staff.role]}) does not include this.", code="not_allowed")


def stale(value: Any, what: str) -> Any:
    if value is None:
        raise StaleVersion(f"The {what} was changed or is at another step. Reload it.")
    return value


def format_of(data: dict) -> dict:
    c = checked(data)
    return {"name": data["name"].strip(), "purpose": (data.get("purpose") or "").strip(), "instructions": (data.get("instructions") or "").strip(), **c}


def jsons(f: dict) -> dict:
    return {k: json.dumps(v) if k in ("header", "columns", "layout") else v for k, v in f.items()}


class ConsoleService:
    def __init__(self, platform: PlatformService, files: FileService, box: SecretBox, issuer: str) -> None:
        self.platform = platform
        self.files = files
        self.box = box
        self.issuer = issuer

    def _log(self, db: Db, staff: Staff, action: str, target: str | None, tenant_id: uuid.UUID | None = None, **details: Any) -> None:
        self.platform._event(db, staff.staff_id, staff.full_name, action, target, details, tenant_id=tenant_id)

    # ---- overview and companies -----------------------------------------------------------------------
    def overview(self, db: Db, staff: Staff) -> dict:
        companies = {str(t["id"]): t for t in db.all("list_tenants")}
        figures = db.all("company_figures")
        real = {k for k, t in companies.items() if not t["is_demo"]}
        by_status = {s: sum(1 for k in real if companies[k]["status"] == s) for s in ("active", "suspended", "closed")}
        mine = [f for f in figures if str(f["tenant_id"]) in real]
        return {"companies": len(real), "demo_companies": len(companies) - len(real), "by_status": by_status,
                # A company is still being set up until somebody other than Ardva has signed in to it.
                "onboarding": [{"id": f["tenant_id"], "name": companies[str(f["tenant_id"])]["name"]} for f in mine if f["last_sign_in"] is None and companies[str(f["tenant_id"])]["status"] == "active"],
                "sites": sum(f["sites"] for f in mine), "people": sum(f["people"] for f in mine), "modules": sum(f["modules"] for f in mine),
                "formats": sum(f["formats"] for f in mine), "books": sum(f["books"] for f in mine),
                "counts": db.must("console_counts"), "agreements_ending": db.all("console_agreements_ending"),
                "requests": db.all("console_requests", tenant_id=None, open_only=True)[:10], "events": db.all("console_events", tenant_id=None, before_id=None, n=12)}

    def companies(self, db: Db, staff: Staff) -> list[dict]:
        figures = {f["tenant_id"]: f for f in db.all("company_figures")}
        none = {"people": 0, "modules": 0, "formats": 0, "books": 0, "sites": 0, "last_sign_in": None}
        return [{**t, **{k: v for k, v in (figures.get(t["id"]) or none).items() if k != "tenant_id"}} for t in db.all("list_tenants")]

    def _company(self, db: Db, tenant_id: uuid.UUID) -> dict:
        t = db.one("console_company", tenant_id=tenant_id)
        if t is None:
            raise NotFound("The company was not found, or you are not assigned to it.")
        return t

    def company(self, db: Db, staff: Staff, tenant_id: uuid.UUID) -> dict:
        """Everything on a company's page. Looking is recorded too; the company can see it."""
        t = self._company(db, tenant_id)
        setup = db.must("company_setup", tenant_id=tenant_id)["setup"]
        self._log(db, staff, "COMPANY_VIEWED", t["code"], tenant_id)
        rights = {e["module_code"]: e for e in db.all("entitlements", tenant_id=tenant_id)}
        for m in setup["modules"]:
            m["entitlement"] = rights.get(m["code"])
        return {**t, "setup": setup, "agreements": db.all("agreements", tenant_id=tenant_id), "consultants": db.all("staff_companies", tenant_id=tenant_id),
                "requests": db.all("console_requests", tenant_id=tenant_id, open_only=False), "adaptations": db.all("adaptations", tenant_id=tenant_id, request_id=None),
                "may_manage": staff.role in MANAGE, "may_adapt": staff.role in ADAPT}

    def activity(self, db: Db, staff: Staff, tenant_id: uuid.UUID) -> list[dict]:
        self._company(db, tenant_id)
        return db.all("company_activity", tenant_id=tenant_id)

    def save_agreement(self, db: Db, staff: Staff, tenant_id: uuid.UUID, data: dict, agreement_id: uuid.UUID | None = None) -> dict:
        allow(staff, MANAGE)
        self._company(db, tenant_id)
        row = {k: data[k] for k in ("number", "title", "kind", "starts_on", "ends_on", "signed_by_company", "kept_at", "notes", "status")}
        if row["ends_on"] and row["ends_on"] < row["starts_on"]:
            raise Invalid("The agreement ends before it starts.", details={"fields": {"ends_on": "Not before the start."}})
        if agreement_id is None:
            agreement_id = db.scalar("add_agreement", tenant_id=tenant_id, staff_id=staff.staff_id, **row)
        else:
            stale(db.scalar("update_agreement", tenant_id=tenant_id, agreement_id=agreement_id, row_version=data["row_version"], **row), "agreement")
        self._log(db, staff, "AGREEMENT_SAVED", row["number"], tenant_id, status=row["status"], ends_on=row["ends_on"])
        return {"id": agreement_id}

    def set_entitlement(self, db: Db, staff: Staff, tenant_id: uuid.UUID, module_code: str, *, allowed: bool, until: dt.date | None, agreement_id: uuid.UUID | None, reason: str) -> dict:
        allow(staff, MANAGE)
        self._company(db, tenant_id)
        if module_code not in {m["code"] for m in db.all("module_use")}:
            raise NotFound("There is no such module.")
        if agreement_id and agreement_id not in {a["id"] for a in db.all("agreements", tenant_id=tenant_id)}:
            raise Invalid("That agreement is not with this company.")
        db.must("set_entitlement", tenant_id=tenant_id, module_code=module_code, allowed=allowed, until=until, agreement_id=agreement_id, reason=reason.strip(), staff_id=staff.staff_id)
        self._log(db, staff, "ENTITLEMENT_SET", module_code, tenant_id, allowed=allowed, until=until, reason=reason.strip())
        return {"ok": True}

    def modules(self, db: Db, staff: Staff) -> dict:
        """Which company has which module. The switch itself is the company's, signed by its administrator."""
        rights = {(e["tenant_id"], e["module_code"]): e for e in db.all("entitlements", tenant_id=None)}
        rows = []
        for t in db.all("list_tenants"):
            on = {m["code"]: m["enabled"] for m in db.must("company_setup", tenant_id=t["id"])["setup"]["modules"]}
            rows.append({"id": t["id"], "name": t["name"], "code": t["code"], "is_demo": t["is_demo"], "modules": {k: {"on": v, "allowed": (rights.get((t["id"], k)) or {"allowed": True})["allowed"],
                         "until": (rights.get((t["id"], k)) or {"until": None})["until"]} for k, v in on.items()}})
        return {"modules": db.all("module_use"), "companies": rows}

    # ---- people ---------------------------------------------------------------------------------------
    def people(self, db: Db, staff: Staff) -> dict:
        allow(staff, MANAGE)
        return {"roles": ROLES, "staff": db.all("staff_list"), "assignments": db.all("staff_companies", tenant_id=None), "may_change": staff.role == "super_admin", "me": staff.staff_id}

    def names(self, db: Db, staff: Staff) -> list[dict]:
        return db.all("staff_names")

    def _credentials(self, db: Db, staff_id: uuid.UUID, email: str) -> dict:
        """A first password and an authenticator secret, shown once to the super administrator who made them."""
        password, secret = passwords.temporary_password(), totp.new_secret()
        db.run("staff_set_password", staff_id=staff_id, password_hash=passwords.hash_password(password), must_change=True)
        db.run("staff_set_secret", staff_id=staff_id, secret=self.box.seal(secret, context=f"staff:{staff_id}"))
        db.run("staff_revoke_all", staff_id=staff_id, keep=None)
        return {"id": staff_id, "temporary_password": password, "authenticator": totp.provisioning_uri(secret, account=email, issuer=f"{self.issuer} platform")}

    def add_staff(self, db: Db, staff: Staff, *, email: str, full_name: str, role: str) -> dict:
        allow(staff, ("super_admin",))
        if role not in ROLES:
            raise Invalid("Unknown role.")
        new = db.scalar("add_staff", email=email.strip(), full_name=full_name.strip(), role=role, password_hash=passwords.DUMMY_HASH, staff_id=staff.staff_id)
        self._log(db, staff, "STAFF_CREATED", email, role=role)
        return self._credentials(db, new, email.strip().lower())

    def change_staff(self, db: Db, staff: Staff, staff_id: uuid.UUID, *, full_name: str, role: str, status: str, reason: str, row_version: int) -> dict:
        allow(staff, ("super_admin",))
        old = db.one("get_staff", staff_id=staff_id)
        if old is None:
            raise NotFound("The member of staff was not found.")
        out = stale(db.one("update_staff", staff_id=staff_id, full_name=full_name.strip(), role=role, status=status, row_version=row_version), "account")
        if status == "disabled":
            db.run("staff_revoke_all", staff_id=staff_id, keep=None)
        self._log(db, staff, "STAFF_CHANGED", old["email"], before={"role": old["role"], "status": old["status"]}, after={"role": role, "status": status}, reason=reason.strip())
        return {"row_version": out["row_version"]}

    def reset_staff(self, db: Db, staff: Staff, staff_id: uuid.UUID, *, reason: str) -> dict:
        allow(staff, ("super_admin",))
        old = db.one("get_staff", staff_id=staff_id)
        if old is None or old["status"] == "disabled":
            raise NotFound("The member of staff was not found or is disabled.")
        if staff_id == staff.staff_id:
            raise Conflict("Change your own password under your name; another super administrator resets your authenticator.")
        self._log(db, staff, "STAFF_RESET", old["email"], reason=reason.strip())
        return self._credentials(db, staff_id, old["email"])

    def change_password(self, db: Db, staff: Staff, *, current: str, new: str) -> None:
        row = db.must("get_staff", staff_id=staff.staff_id)
        if not passwords.verify_password(current, row["password_hash"]):
            raise Forbidden("The current password is not correct.", code="wrong_password")
        problems = passwords.check_password_rules(new, min_length=14, username=row["email"].split("@")[0], full_name=row["full_name"])
        if problems or new == current:
            raise Invalid(problems[0].message if problems else "Choose a password you have not used before.", code="weak_password")
        db.run("staff_set_password", staff_id=staff.staff_id, password_hash=passwords.hash_password(new), must_change=False)
        db.run("staff_revoke_all", staff_id=staff.staff_id, keep=staff.session_id)
        self._log(db, staff, "STAFF_PASSWORD_CHANGED", None)

    def assign(self, db: Db, staff: Staff, tenant_id: uuid.UUID, *, staff_id: uuid.UUID, purpose: str, starts_on: dt.date, ends_on: dt.date) -> dict:
        allow(staff, MANAGE)
        t = self._company(db, tenant_id)
        if ends_on < starts_on or ends_on > starts_on + dt.timedelta(days=366):
            raise Invalid("An assignment lasts up to a year and ends after it starts.", details={"fields": {"ends_on": "Within a year of the start."}})
        out = db.scalar("assign_company", staff_id=staff_id, tenant_id=tenant_id, purpose=purpose.strip(), starts_on=starts_on, ends_on=ends_on, by=staff.staff_id)
        self._log(db, staff, "CONSULTANT_ASSIGNED", t["code"], tenant_id, staff_id=staff_id, purpose=purpose.strip(), ends_on=ends_on)
        return {"id": out}

    def end_assignment(self, db: Db, staff: Staff, assignment_id: uuid.UUID) -> None:
        allow(staff, MANAGE)
        row = stale(db.one("end_staff_company", assignment_id=assignment_id), "assignment")
        self._log(db, staff, "CONSULTANT_ENDED", None, row["tenant_id"], staff_id=row["staff_id"])

    # ---- library --------------------------------------------------------------------------------------
    def library(self, db: Db, staff: Staff) -> dict:
        rows = sorted(db.all("console_library"), key=lambda r: [int(x) for x in r["id"].split(".")])
        return {"categories": db.all("console_categories"), "logbooks": rows, "may_change": staff.role in LIBRARY}

    def library_item(self, db: Db, staff: Staff, library_id: str) -> dict:
        versions = db.all("library_versions", library_id=library_id)
        if not versions:
            raise NotFound("That logbook is not in the library.")
        for v, older in zip(versions, [*versions[1:], None]):
            v["changes"] = compare({**older, **checked(older)}, {**v, **checked(v)}) if older else []
        return {"library_id": library_id, "versions": versions, "may_change": staff.role in LIBRARY, "me": staff.staff_id}

    def _library_values(self, data: dict) -> dict:
        return {**jsons(format_of(data)), "category": data["category"], "department": (data.get("department") or "").strip(), "governing_sop": (data.get("governing_sop") or "").strip(), "change_note": data["change_note"].strip()}

    def draft_library(self, db: Db, staff: Staff, data: dict, library_id: str | None) -> dict:
        allow(staff, LIBRARY)
        if library_id is None:
            if data["category"] not in {c["code"] for c in db.all("console_categories")}:
                raise Invalid("Choose a category.", details={"fields": {"category": "Choose one."}})
            library_id = db.scalar("next_library_id", category=data["category"])
        elif not db.all("library_versions", library_id=library_id):
            raise NotFound("That logbook is not in the library.")
        out = db.must("add_library_version", library_id=library_id, staff_id=staff.staff_id, **self._library_values(data))
        self._log(db, staff, "LIBRARY_DRAFTED", f"{library_id} v{out['version_no']}")
        return out

    def save_library(self, db: Db, staff: Staff, version_id: uuid.UUID, data: dict) -> dict:
        allow(staff, LIBRARY)
        return {"row_version": stale(db.scalar("save_library_version", version_id=version_id, row_version=data["row_version"], **self._library_values(data)), "library version")}

    def move_library(self, db: Db, staff: Staff, version_id: uuid.UUID, *, status: str, note: str | None, row_version: int) -> dict:
        allow(staff, LIBRARY)
        v = db.one("library_version", version_id=version_id)
        if v is None:
            raise NotFound("The library version was not found.")
        if status in ("draft", "withdrawn") and len((note or "").strip()) < 5:
            raise Invalid("Say why.", code="reason_required", details={"fields": {"note": "The reason."}})
        if status == "published" and v["status"] == "in_review":
            db.run("retire_library_version", library_id=v["library_id"])
        out = stale(db.scalar("move_library_version", version_id=version_id, status=status, note=(note or "").strip() or None, row_version=row_version), "library version")
        self._log(db, staff, f"LIBRARY_{status.upper()}", f"{v['library_id']} v{v['version_no']}", note=note)
        return {"row_version": out}

    # ---- requests ---------------------------------------------------------------------------------------
    def requests(self, db: Db, staff: Staff, *, open_only: bool) -> list[dict]:
        return db.all("console_requests", tenant_id=None, open_only=open_only)

    def _request(self, db: Db, request_id: uuid.UUID) -> dict:
        r = db.one("console_request", request_id=request_id)
        if r is None:
            raise NotFound("The request was not found.")
        return r

    def request(self, db: Db, staff: Staff, request_id: uuid.UUID) -> dict:
        r = self._request(db, request_id)
        files = []
        for f in r["attachments"]:
            row = db.one("shared_file", tenant_id=r["tenant_id"], file_id=f)
            if row:
                files.append({"id": f, "name": row["original_name"], "content_type": row["content_type"]})
        return {**r, "files": files, "events": db.all("request_events", request_id=request_id), "adaptations": db.all("adaptations", tenant_id=None, request_id=request_id), "may_work": staff.role in ADAPT}

    def _said(self, db: Db, staff: Staff, r: dict, action: str, *, to: str | None = None, message: str | None = None, internal: bool = False) -> None:
        db.run("add_request_event", tenant_id=r["tenant_id"], request_id=r["id"], side="ardva", actor=staff.full_name, staff_id=staff.staff_id, user_id=None, action=action,
               from_status=r["status"] if to else None, to_status=to, message=(message or "").strip() or None, internal=internal)

    def step(self, db: Db, staff: Staff, request_id: uuid.UUID, *, status: str, message: str | None, row_version: int) -> dict:
        allow(staff, ADAPT)
        if status not in STEPS:
            raise Invalid("That step is the company's to take." if status in ("approved", "awaiting_change_control") else "Send the adaptation to the company; the request follows.", code="not_allowed")
        r = self._request(db, request_id)
        if status in ("info_requested", "rejected") and len((message or "").strip()) < 5:
            raise Invalid("Write to the company what is needed, or why not.", code="reason_required", details={"fields": {"message": "The company reads this."}})
        out = stale(db.scalar("move_request", request_id=request_id, status=status, reason=(message or "").strip() if status == "rejected" else None, template_id=None, row_version=row_version), "request")
        self._said(db, staff, r, STEPS[status], to=status, message=message)
        self._log(db, staff, "REQUEST_MOVED", r["number"], r["tenant_id"], status=status)
        return {"row_version": out}

    def say(self, db: Db, staff: Staff, request_id: uuid.UUID, *, message: str, internal: bool) -> None:
        self._said(db, staff, self._request(db, request_id), "Note" if internal else "Message", message=message, internal=internal)

    def plan(self, db: Db, staff: Staff, request_id: uuid.UUID, *, assigned_to: uuid.UUID | None, due_on: dt.date | None, row_version: int) -> dict:
        allow(staff, ADAPT)
        r = self._request(db, request_id)
        out = stale(db.scalar("plan_request", request_id=request_id, assigned_to=assigned_to, due_on=due_on, row_version=row_version), "request")
        who = next((n["full_name"] for n in db.all("staff_names") if n["id"] == assigned_to), "nobody")
        self._said(db, staff, r, "Planned", message=f"Given to {who}" + (f", due {due_on}" if due_on else ""), internal=True)
        return {"row_version": out}

    def file(self, db: Db, staff: Staff, request_id: uuid.UUID, file_id: uuid.UUID) -> tuple[dict, bytes]:
        r = self._request(db, request_id)
        if file_id not in r["attachments"]:
            raise NotFound("The file is not with this request.")
        meta = db.one("shared_file", tenant_id=r["tenant_id"], file_id=file_id)
        data = self._read(meta)
        if meta is None or data is None:
            raise NotFound("The file could not be read.")
        self._log(db, staff, "REQUEST_FILE_OPENED", meta["original_name"], r["tenant_id"], request=r["number"])
        return meta, data

    def _read(self, meta: dict | None) -> bytes | None:
        if meta is None:
            return None
        try:
            data = self.files.storage.get(meta["storage_key"])
        except Exception:  # not in the store; a preview is never held up by a missing picture
            return None
        return data if hashlib.sha256(data).hexdigest() == meta["sha256"] else None

    # ---- adaptations ------------------------------------------------------------------------------------
    def start_adaptation(self, db: Db, staff: Staff, *, tenant_id: uuid.UUID, request_id: uuid.UUID | None, library_id: str | None, template_code: str | None,
                         site_id: uuid.UUID | None = None, department_id: uuid.UUID | None = None) -> dict:
        """Opens the workspace from a library logbook or from the company's own approved format, in the company's identity."""
        allow(staff, ADAPT)
        t = self._company(db, tenant_id)
        before: list[dict] = []
        if request_id:
            r = self._request(db, request_id)
            if r["tenant_id"] != tenant_id or r["status"] != "in_development":
                raise Conflict("A request is worked on once it is accepted and in development.", code="wrong_step")
            site_id, department_id = site_id or r["site_id"], department_id or r["department_id"]
            library_id, template_code = library_id or r["library_id"], template_code or r["template_code"]
            before = db.all("adaptations", tenant_id=tenant_id, request_id=request_id)
        version = None
        if before:  # the next round starts from what the company sent back
            prev = db.must("adaptation", adaptation_id=before[0]["id"])
            start, original, library_id, template_code, version = {k: prev[k] for k in FORMAT}, prev["original"], prev["library_id"], prev["template_code"], prev["library_version"]
        else:
            if template_code:
                own = db.must("company_template", tenant_id=tenant_id, code=template_code)["format"]
                if own is None:
                    raise NotFound("The company has no approved format with that code.")
                start, library_id = {k: own[k] for k in FORMAT}, own["library_id"]
                original = {**start, "from": f"{own['format_no'] or template_code} v{own['version_no']}"}
            elif library_id:
                v = next((x for x in db.all("library_versions", library_id=library_id) if x["status"] == "published"), None)
                if v is None:
                    raise NotFound("That logbook is not published in the library.")
                start, version = {k: v[k] for k in FORMAT}, v["version_no"]
                original = {**start, "from": f"Library {library_id} v{version}"}
            else:
                start = {"name": "New logbook", "purpose": "", "header": [], "columns": [{"key": "date", "label": "Date", "type": "date", "required": True, "critical": False}], "layout": {}, "instructions": ""}
                original = {**start, "from": "An empty page"}
        start = {**start, **checked(start)}
        if not before:  # the page as it prints, so that only what Ardva changes counts as a change
            original = {**start, "from": original["from"]}
        identity = db.must("company_identity", tenant_id=tenant_id, site_id=site_id, department_id=department_id)["identity"]
        new = db.scalar("add_adaptation", tenant_id=tenant_id, request_id=request_id, library_id=library_id, library_version=version, template_code=template_code, round=len(before) + 1, **jsons(start),
                        original=json.dumps(original), identity=json.dumps(identity), staff_id=staff.staff_id, staff_name=staff.full_name)
        self._log(db, staff, "ADAPTATION_STARTED", original.get("from"), tenant_id, company=t["code"])
        return {"id": new}

    def _adaptation(self, db: Db, adaptation_id: uuid.UUID) -> dict:
        a = db.one("adaptation", adaptation_id=adaptation_id)
        if a is None:
            raise NotFound("The adaptation was not found.")
        return a

    def adaptation(self, db: Db, staff: Staff, adaptation_id: uuid.UUID) -> dict:
        a = self._adaptation(db, adaptation_id)
        return {**a, "changes": compare(a["original"], a), "may_work": staff.role in ADAPT}

    def save_adaptation(self, db: Db, staff: Staff, adaptation_id: uuid.UUID, data: dict) -> dict:
        allow(staff, ADAPT)
        out = stale(db.scalar("save_adaptation", adaptation_id=adaptation_id, row_version=data["row_version"], note=(data.get("note") or "").strip(), **jsons(format_of(data))), "adaptation")
        return {"row_version": out}

    def send_adaptation(self, db: Db, staff: Staff, adaptation_id: uuid.UUID, *, row_version: int, message: str | None) -> dict:
        allow(staff, ADAPT)
        a = self._adaptation(db, adaptation_id)
        out = stale(db.scalar("send_adaptation", adaptation_id=adaptation_id, status="submitted", staff_name=staff.full_name, row_version=row_version), "adaptation")
        if a["request_id"]:
            stale(db.scalar("move_request", request_id=a["request_id"], status="ready_for_company", reason=None, template_id=None, row_version=a["request_version"]), "request")
            self._said(db, staff, {"id": a["request_id"], "tenant_id": a["tenant_id"], "status": a["request_status"]}, "Sent to the company for review", to="ready_for_company", message=message)
        self._log(db, staff, "ADAPTATION_SENT", a["name"], a["tenant_id"], round=a["round"])
        return {"row_version": out}

    def drop_adaptation(self, db: Db, staff: Staff, adaptation_id: uuid.UUID, *, row_version: int, reason: str) -> None:
        """Takes back a draft, or something sent that the company has not decided on."""
        allow(staff, ADAPT)
        a = self._adaptation(db, adaptation_id)
        stale(db.scalar("send_adaptation", adaptation_id=adaptation_id, status="replaced", staff_name=a["submitted_by_name"], row_version=row_version), "adaptation")
        if a["request_id"] and a["status"] == "submitted":
            stale(db.scalar("move_request", request_id=a["request_id"], status="in_development", reason=None, template_id=None, row_version=a["request_version"]), "request")
            self._said(db, staff, {"id": a["request_id"], "tenant_id": a["tenant_id"], "status": a["request_status"]}, "Taken back by Ardva", to="in_development", message=reason)
        self._log(db, staff, "ADAPTATION_TAKEN_BACK", a["name"], a["tenant_id"], reason=reason.strip())

    def preview(self, db: Db, staff: Staff, data: dict) -> bytes:
        """The page as the company's printer would make it, from what is on the screen; nothing is stored."""
        identity: dict = {"company": {"legal_name": "Company name", "registered_address": "Registered address"}}
        logo = None
        if data.get("adaptation_id"):
            a = self._adaptation(db, data["adaptation_id"])
            identity = a["identity"]
            logo = self._logo(db, a["tenant_id"], identity)
        return sample_page(data, identity, logo=logo)

    def _logo(self, db: Db, tenant_id: uuid.UUID, identity: dict) -> bytes | None:
        file_id = (identity.get("company") or {}).get("logo_file_id")
        current = (db.must("company_identity", tenant_id=tenant_id, site_id=None, department_id=None)["identity"].get("company") or {}).get("logo_file_id")
        if not file_id or file_id != current:
            return None
        return self._read(db.one("shared_file", tenant_id=tenant_id, file_id=file_id))

    # ---- reports and administration ---------------------------------------------------------------------------
    def reports(self, db: Db, staff: Staff) -> dict:
        """Figures counted now from the console's own records; nothing is estimated."""
        rows = db.all("console_requests", tenant_id=None, open_only=False)
        ads = db.all("adaptations", tenant_id=None, request_id=None)
        by = lambda key: {v: sum(1 for r in rows if r[key] == v) for v in sorted({r[key] for r in rows})}  # noqa: E731
        decided = [a for a in ads if a["status"] in ("approved", "rejected")]
        first = [a for a in ads if a["status"] == "approved" and a["round"] == 1]
        days = sorted((a["decided_at"] - a["submitted_at"]).days for a in decided if a["submitted_at"] and a["decided_at"])
        return {"requests_by_status": by("status"), "requests_by_kind": by("kind"), "requests_by_company": by("company"), "requests": len(rows),
                "adaptations": len(ads), "adaptations_approved": sum(a["status"] == "approved" for a in ads), "approved_first_time": len(first), "adaptations_refused": sum(a["status"] == "rejected" for a in ads),
                "median_days_with_company": days[len(days) // 2] if days else None,
                "library": [r for r in db.all("console_library") if r["companies"]], "companies": self.companies(db, staff)}

    def events(self, db: Db, staff: Staff, *, before_id: int | None) -> list[dict]:
        return db.all("console_events", tenant_id=None, before_id=before_id, n=100)
