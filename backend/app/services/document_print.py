"""From a stored version to the page model of output/document_page.py."""

from __future__ import annotations

import datetime as dt
from typing import Any
from zoneinfo import ZoneInfo

from app.db.base import Db
from app.domain import document_content as text
from app.domain.company_config import QmsSettings, Template, starting_settings
from app.domain.document_workflow import DOCUMENT_TYPES
from app.domain.signatures import MEANING_TEXT
from app.output.document_page import Annex, Doc, Sign, sign_rows, stamp

from .audit_files import FileService
from .configuration import settings_now
from .logbook_formats import logo_of

ROUND = {0: "authored", 1: "reviewed", 2: "approved", 3: "released"}  # the signature of each step without a chain
TYPE_NAME = {"sop": "Standard operating procedure", "bmr": "Batch manufacturing record"}


def day(at: dt.datetime | dt.date | None, zone: str) -> str:
    if at is None:
        return ""
    return (at.astimezone(ZoneInfo(zone)) if isinstance(at, dt.datetime) else at).strftime("%d %b %Y")


def type_name(code: str) -> str:
    return TYPE_NAME.get(code) or code.replace("_", " ").capitalize() if code in DOCUMENT_TYPES else code


def company_values(identity: dict) -> dict[str, str]:
    co, site, dep = identity.get("company") or {}, identity.get("site") or {}, identity.get("department") or {}
    name = (co.get("trading_name") if co.get("print_name") == "trading" else "") or co.get("legal_name") or ""
    return {"company": name, "site": site.get("name") or "", "address": " ".join((site.get("address") or co.get("registered_address") or "").split()), "department": dep.get("name") or ""}


def version_doc(db: Db, files: FileService | None, v: dict, *, zone: str, printed: str, mark: str | None = None, mark_text: str = "", watermark: str = "",
                guidance: bool = False) -> Doc:
    t = Template.model_validate(v["template"])
    settings = settings_now(db) or QmsSettings.model_validate(starting_settings())
    # An issued version is printed with the company details it was issued with, whatever they are today.
    identity = v["identity"] or db.scalar("identity_for", site_id=v["site_id"], department_id=v["department_id"])
    signatures = db.all("current_round_signatures", record_id=str(v["id"]))
    steps = [s for s in db.all("version_steps", version_id=v["id"]) if s["round"] == v["step_round"]] if v["step_round"] else []
    signs = []
    for r in t.signature_rows:
        sig = None
        if r.step == 0:
            sig = next((s for s in signatures if s["meaning"] == "authored"), None)
        elif steps:
            step = next((s for s in steps if s["seq"] == r.step), None)
            sig = next((s for s in signatures if step and s["id"] == step["signature_id"]), None)
        else:
            sig = next((s for s in signatures if s["meaning"] == ROUND.get(r.step)), None)
        signs.append(Sign(r.label, sig["signer_name"], stamp(sig["signed_at"], zone), MEANING_TEXT.get(sig["meaning"], sig["meaning"]).removesuffix(" by")) if sig else Sign(r.label))
    history = db.all("revision_history", document_id=v["document_id"], version_no=v["version_no"])
    before = next((h for h in reversed(history) if h["version_no"] < v["version_no"]), None)
    annexures = db.all("annexures", version_id=v["id"])
    forms = {f["code"]: f for f in db.all("standard_forms")} if any(a["kind"] == "form" for a in annexures) else {}

    def note(a: dict) -> str:
        if a["kind"] == "file":
            return f"Attached file: {a['file_name']} (SHA-256 {(a['file_sha256'] or '')[:16]}\u2026). It is printed from the file."
        if a["kind"] == "form":
            f = forms.get(a["form_code"])
            return f"Controlled form {(f or {}).get('content', {}).get('format_no') or a['form_code']}: {(f or {}).get('title', '')}. It is printed from the register of forms."
        return f"Controlled logbook format {a['template_code']}." if a["kind"] == "logbook" else ""

    edition = v["edition"] or str(v["version_no"])
    effective = v["effective_at"] or (v["effective_from"] if v["status"] in ("released", "effective") else None)
    values = {**company_values(identity), "title": v["title"], "number": v["number"], "edition": edition, "effective": day(effective, zone) or "On approval",
              "review": day(v["review_due"], zone) if v["status"] == "effective" else "", "supersedes": (before["edition"] or str(before["version_no"])) if before else "None",
              "type": type_name(v["doc_type"]), "template": f"{v['template_code']} v{v['template_version']}"}
    auto: dict[str, Any] = {
        "revision_history": ([t.edition_label, "Effective", "Change", "Change control"],
                             [[h["edition"] or str(h["version_no"]), day(h["effective_at"], zone), h["change_summary"], h["change_number"] or ""] for h in history]),
        "annexures": (["Annexure", "Title", "Kind"], [[a["label"], a["title"], {"text": "In this document", "file": "Attached file", "form": "Controlled form", "logbook": "Logbook format"}[a["kind"]]] for a in annexures]),
        "distribution": (["Copy", "Holder", "Location", "Issued"], [[str(c["copy_no"]), c["holder"], c["location"] or "", day(c["issued_at"], zone)] for c in db.all("list_copies", document_id=v["document_id"]) if c["version_id"] == v["id"]])}
    return Doc(t, values, text.parts(t, v["content"] or {"sections": []}, auto), signs,
               [Annex(a["label"], a["title"], text.lines_of(a["body"], ""), note(a)) for a in annexures], sign_rows(signatures, zone),
               logo_of(db, files, identity) if files and t.header.logo != "none" else None, settings.mark(mark) if mark else None, mark_text, watermark, printed, guidance)


def sample_doc(db: Db, files: FileService | None, t: Template, printed: str) -> Doc:
    """What a template looks like before any document uses it: its own guidance stands in the sections."""
    identity = db.scalar("identity_for", site_id=None, department_id=None)
    content = {"sections": [{"title": s.title, **({"rows": []} if s.kind in text.TABLES else {"text": s.guidance or "Text of this section."})} for s in t.sections]}
    empty = {"revision_history": ([t.edition_label, "Effective", "Change"], [["", "", ""]]), "annexures": (["Annexure", "Title"], [["Annexure I", ""]]),
             "distribution": (["Copy", "Holder", "Location"], [["", "", ""]])}
    values = {**company_values(identity), "title": "Title of the document", "number": "NUMBER", "edition": "000", "effective": "DD Mon YYYY", "review": "DD Mon YYYY",
              "supersedes": "None", "department": "Department", "type": type_name(t.doc_types[0]), "template": t.name}
    return Doc(t, values, text.parts(t, content, empty), [Sign(r.label) for r in t.signature_rows], [], [], logo_of(db, files, identity) if files and t.header.logo != "none" else None,
               None, "", "PREVIEW", printed)
