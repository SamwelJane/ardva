"""Browser test of the Document management screens (documents, signed workflow,
controlled copies, logbook templates, logbooks, entries, verification,
corrections) against an in-memory stand-in API that follows the backend's
contract. The four signatures are given by four people, as the server
requires. Run after the build: python3 e2e/test_documents_ui.py"""

from __future__ import annotations

import json
import sys
import uuid
from pathlib import Path
from urllib.parse import urlparse

import settled  # noqa: F401  (reads wait until the page is at rest)
from playwright.sync_api import Route, sync_playwright

sys.path.insert(0, str(Path(__file__).parent))
from test_foundation_ui import BASE, serve_static  # noqa: E402

results: list[tuple[str, bool, str]] = []
ME = "u1"
PEOPLE = {"u1": "Jane Doe", "u5": "Rita Reviewer", "u6": "Adam Approver", "u7": "Quinn Release"}
NEXT = {"draft": "in_review", "in_review": "in_approval", "in_approval": "approved", "approved": "effective"}
ACTION = {"draft": ("submit", "Submitted for review", "authored", False),
          "in_review": ("review", "Reviewed", "reviewed", False),
          "in_approval": ("approve", "Approved", "approved", False),
          "approved": ("release", "Released for use", "released", False),
          "effective": ("retire", "Retired", "approved", True)}


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))


class DocsApi:
    def __init__(self):
        self.user = ME
        self.asked: list[str] = []
        self.docs: dict[str, dict] = {}
        self.versions: dict[str, dict] = {}
        self.copies: list[dict] = []
        self.templates = [{"id": "t-clean", "code": "CLEAN", "version_no": 1, "name": "Room cleaning log",
                           "purpose": "Production rooms", "status": "draft", "verify_all": False,
                           "columns": [{"key": "temp", "label": "Temperature", "type": "number", "unit": "°C",
                                        "min": 15, "max": 25, "required": True, "critical": True},
                                       {"key": "cleaned", "label": "Cleaned", "type": "boolean"}],
                           "created_by": "u2", "created_by_name": "Designer Two", "created_at": "2027-01-04T08:00:00Z",
                           "row_version": 1}]
        self.logbooks: dict[str, dict] = {}
        self.entries: dict[str, list[dict]] = {}
        self.signatures: list[str] = []
        self.changed: list[dict] = []
        self.missing_header: list[str] = []

    def me(self):
        perms = ["docs.read", "docs.author", "docs.review", "docs.approve", "docs.release", "docs.copies",
                 "logbook.design", "logbook.approve", "logbook.manage", "logbook.enter", "logbook.verify", "users.read"]
        return {"stage": "done", "user": {"id": self.user, "username": PEOPLE[self.user].lower().replace(" ", "."), "full_name": PEOPLE[self.user]},
                "tenant": {"id": "t1", "code": "ALPHA", "name": "Demo Company Alpha", "hosting": "cloud",
                           "industry": "pharma", "time_zone": "Africa/Nairobi", "is_demo": True},
                "permissions": perms, "modules": [{"code": "documents", "name": "Document management", "sort": 1}],
                "session_idle_minutes": 15, "signature_needs_code": False}

    def version_view(self, v):
        name, label, sig, reason = ACTION.get(v["status"], (None, None, None, False))
        actions = [] if name is None else [{"name": name, "label": label, "signature": sig, "needs_reason": reason}]
        if v["status"] == "in_review":
            actions.append({"name": "return_review", "label": "Returned by the reviewer", "signature": None,
                            "needs_reason": True})
        return {**v, "actions": actions, "editable": v["status"] == "draft"}

    def doc_detail(self, doc_id):
        d = self.docs[doc_id]
        vs = sorted([v for v in self.versions.values() if v["document_id"] == doc_id], key=lambda v: -v["version_no"])
        return {"document": d, "versions": [self.version_view(v) for v in vs],
                "copies": [c for c in self.copies if c["document_id"] == doc_id]}

    def handle(self, route: Route):
        req = route.request
        path, method = urlparse(req.url).path, req.method
        body = json.loads(req.post_data) if req.post_data else {}
        if method != "GET" and req.headers.get("x-ardva-client") != "web":
            self.missing_header.append(path)

        def reply(status, data=None):
            route.fulfill(status=status, content_type="application/json", body="" if data is None else json.dumps(data))

        def error(status, code, message, details=None):
            reply(status, {"error": {"code": code, "message": message, "details": details or {}}})

        parts = path.strip("/").split("/")
        if path == "/api/v1/auth/me":
            return reply(200, self.me())
        if path == "/api/v1/departments":
            return reply(200, [])
        if path == "/api/v1/tasks":
            return reply(200, {"documents_to_sign": [{"version_id": "vx", "document_id": "dx", "number": "SOP-0042",
                                                      "title": "Balance check", "version_no": 3, "status": "in_approval"}],
                               "drafts": [], "templates_to_approve": [], "copies_to_retrieve": [],
                               "entries_to_verify": [{"id": "ex", "seq_no": 4, "logbook_id": "lx", "logbook_number": "LB-00007",
                                                      "title": "Store 1", "entered_by_name": "Operator Three"}],
                               "training": [], "total": 2})
        if path == "/api/v1/documents/summary":
            at = [v["status"] for v in self.versions.values()]
            return reply(200, {"total": len(self.docs), "effective": at.count("effective"), "review_overdue": 0, "review_soon": 0,
                               **{s: at.count(s) for s in ("draft", "in_review", "in_approval", "approved", "released")}})
        if path == "/api/v1/documents" and method == "GET":
            self.asked.append(urlparse(req.url).query)
            return reply(200, [{**d, "effective_version": next((v["version_no"] for v in self.versions.values()
                                                                if v["document_id"] == d["id"] and v["status"] == "effective"), None),
                                "open_version": None, "open_status": None, "review_due_soon": False}
                               for d in self.docs.values()])
        if path == "/api/v1/documents" and method == "POST":
            did, vid = str(uuid.uuid4()), str(uuid.uuid4())
            self.docs[did] = {"id": did, "number": "SOP-0001", "title": body["title"], "group_code": "sop_bmr",
                              "doc_type": body["doc_type"], "department_id": None, "department_name": None,
                              "status": "new", "review_due": None, "review_period_months": 24, "row_version": 1,
                              "created_at": "2027-01-04T08:00:00Z"}
            self.versions[vid] = {"id": vid, "document_id": did, "version_no": 1, "status": "draft", "title": body["title"],
                                  "body": body["body"], "change_summary": body["change_summary"], "author_id": ME,
                                  "author_name": "Jane Doe", "effective_from": None, "effective_at": None,
                                  "ended_at": None, "created_at": "2027-01-04T08:00:00Z", "row_version": 1,
                                  "file_id": None, "signatures": [], "number": "SOP-0001", "document_title": body["title"]}
            return reply(201, {"id": did, "number": "SOP-0001", "version_id": vid})
        if len(parts) == 4 and parts[2] == "documents":
            return reply(200, self.doc_detail(parts[3]))
        if len(parts) == 4 and parts[2] == "document-versions" and method == "GET":
            return reply(200, self.versions[parts[3]])
        if len(parts) == 4 and parts[2] in ("document-versions", "logbook-templates") and method == "PATCH":
            self.changed.append(body)
            kept = {k: v for k, v in body.items() if k not in ("reason", "row_version")}
            target = self.versions[parts[3]] if parts[2] == "document-versions" else next(t for t in self.templates if t["id"] == parts[3])
            target.update(kept, row_version=body["row_version"] + 1)
            return reply(200, {"row_version": target["row_version"]})
        if len(parts) == 5 and parts[2] == "document-versions" and parts[4] == "transition":
            v = self.versions[parts[3]]
            if body.get("row_version") != v["row_version"]:
                return error(409, "stale_version", "Reload.")
            if body["action"].startswith("return"):
                if not body.get("comment"):
                    return error(422, "reason_required", "Give a reason.")
                v["status"] = "draft"
            else:
                if body["signature"]["password"] != "harbour-mango-violet-38":
                    return error(401, "signature_failed", "The password or code is not correct. Nothing was signed.")
                meaning = ACTION[v["status"]][2]
                v["signatures"].append({"meaning": meaning, "signer_user_id": self.user, "signer_name": PEOPLE[self.user],
                                        "signer_username": PEOPLE[self.user].lower().replace(" ", "."), "signed_at": "2027-01-04T09:00:00Z",
                                        "record_version": v["row_version"], "reason": body.get("comment")})
                self.signatures.append(meaning)
                v["status"] = NEXT[v["status"]]
                if v["status"] == "effective":
                    v["effective_at"] = "2027-01-04T09:30:00Z"
                    self.docs[v["document_id"]]["status"] = "effective"
                    self.docs[v["document_id"]]["review_due"] = "2029-01-04"
            v["row_version"] += 1
            return reply(200, {"status": v["status"], "row_version": v["row_version"]})
        if len(parts) == 5 and parts[2] == "document-versions" and parts[4] == "copies":
            v = self.versions[parts[3]]
            n = len([c for c in self.copies if c["version_id"] == v["id"]]) + 1
            self.copies.append({"id": str(uuid.uuid4()), "version_id": v["id"], "document_id": v["document_id"],
                                "version_no": v["version_no"], "version_status": v["status"], "copy_no": n,
                                "holder": body["holder"], "location": body.get("location"), "status": "issued",
                                "issued_at": "2027-01-04T10:00:00Z", "issued_by_name": "Jane Doe", "retrieved_at": None,
                                "retrieved_by_name": None, "row_version": 1, "must_retrieve": False})
            return reply(201, {"id": "c1", "copy_no": n, "label": f"SOP-0001 v{v['version_no']} copy {n}"})
        if path == "/api/v1/logbook-templates" and method == "GET":
            q = urlparse(req.url).query
            ts = [t for t in self.templates if "status=effective" not in q or t["status"] == "effective"]
            return reply(200, ts)
        if len(parts) == 4 and parts[2] == "logbook-templates" and method == "GET":
            t = next(t for t in self.templates if t["id"] == parts[3])
            t = {"header": [], "layout": {}, "instructions": "", **t}
            return reply(200, {"format": t, "versions": [t], "compared_with": None, "changes": [], "before": None, "identity": {"company": {"legal_name": "Demo Company Alpha"}},
                               "signatures": [], "books": [], "can": {"design": True, "approve": t["created_by"] != self.user}})
        if path == "/api/v1/logbook-templates" and method == "POST":
            self.templates.append({"id": str(uuid.uuid4()), "code": body["code"], "version_no": 1, "name": body["name"],
                                   "purpose": body["purpose"], "status": "draft", "verify_all": body["verify_all"],
                                   "columns": body["columns"], "created_by": ME, "created_by_name": "Jane Doe",
                                   "created_at": "2027-01-04T08:00:00Z", "row_version": 1})
            return reply(201, {"id": self.templates[-1]["id"], "version_no": 1, "row_version": 1})
        if len(parts) == 5 and parts[2] == "logbook-templates" and parts[4] == "approve":
            t = next(t for t in self.templates if t["id"] == parts[3])
            t["status"] = "effective"
            self.signatures.append("approved-template")
            return reply(200, {"row_version": 2})
        if path == "/api/v1/logbooks" and method == "GET":
            return reply(200, [{**l, "awaiting": sum(1 for e in self.entries[l["id"]] if e["status"] == "awaiting_verification")}
                               for l in self.logbooks.values()])
        if path == "/api/v1/logbooks" and method == "POST":
            t = next(t for t in self.templates if t["code"] == body["template_code"] and t["status"] == "effective")
            lid = str(uuid.uuid4())
            self.logbooks[lid] = {"id": lid, "number": "LB-00001", "title": body["title"], "status": "open",
                                  "location": body.get("location"), "department_id": None, "department_name": None,
                                  "template_code": t["code"], "template_version": t["version_no"], "template_name": t["name"],
                                  "opened_at": "2027-01-04T10:00:00Z", "row_version": 1, "columns": t["columns"],
                                  "verify_all": False}
            self.entries[lid] = [{"id": "e-other", "seq_no": 1, "values": {"temp": 21, "cleaned": True}, "comment": None,
                                  "status": "awaiting_verification", "needs_verification": True, "entered_by": "u3",
                                  "entered_by_name": "Operator Three", "entered_at": "2027-01-04T10:05:00Z",
                                  "verified_by": None, "verified_by_name": None, "verified_at": None, "corrects_id": None,
                                  "correction_reason": None, "row_version": 1, "corrected_by_seq": None}]
            return reply(201, {"id": lid, "number": "LB-00001"})
        if len(parts) == 4 and parts[2] == "logbooks":
            return reply(200, {"logbook": self.logbooks[parts[3]], "entries": self.entries[parts[3]]})
        if len(parts) == 5 and parts[2] == "logbooks" and parts[4] == "entries":
            entries = self.entries[parts[3]]
            vals = body["values"]
            temp = vals.get("temp")
            if temp is None:
                return error(422, "bad_entry", "Check the highlighted fields.", {"fields": {"temp": "Required."}})
            out_of = temp < 15 or temp > 25
            if out_of and not body.get("comment"):
                return error(422, "bad_entry", "Check the highlighted fields.",
                             {"fields": {"temp": "Outside the limits: add a comment saying what was done."}})
            seq = len(entries) + 1
            entries.append({"id": f"e{seq}", "seq_no": seq, "values": vals, "comment": body.get("comment"),
                            "status": "awaiting_verification", "needs_verification": True, "entered_by": ME,
                            "entered_by_name": "Jane Doe", "entered_at": "2027-01-04T11:00:00Z", "verified_by": None,
                            "verified_by_name": None, "verified_at": None, "corrects_id": body.get("corrects_id"),
                            "correction_reason": body.get("correction_reason"), "row_version": 1,
                            "corrected_by_seq": None})
            if body.get("corrects_id"):
                orig = next(e for e in entries if e["id"] == body["corrects_id"])
                orig["status"] = "corrected"
                orig["corrected_by_seq"] = seq
            return reply(201, {"id": f"e{seq}", "seq_no": seq, "status": "awaiting_verification",
                               "excursions": {"temp": "above_limit"} if out_of else {}})
        if len(parts) == 5 and parts[2] == "logbook-entries" and parts[4] == "verify":
            for entries in self.entries.values():
                for e in entries:
                    if e["id"] == parts[3]:
                        e.update(status="verified", verified_by=ME, verified_by_name="Jane Doe",
                                 verified_at="2027-01-04T12:00:00Z")
            self.signatures.append("verified")
            return reply(200, {"row_version": 2})
        return error(404, "not_found", f"no stand-in for {method} {path}")


def run(viewport, label, shots: Path):
    api = DocsApi()
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport=viewport)
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: m.type == "error" and "Failed to load resource" not in m.text and errors.append(m.text))
        page.route(f"{BASE}/api/**", api.handle)
        page.route(f"{BASE}/**", lambda r: serve_static(r) if "/api/" not in r.request.url else r.fallback())
        page.goto(f"{BASE}/")
        page.get_by_role("heading", name="Waiting for you (2)").wait_for()
        check(f"{label}: home lists what is waiting: a version to approve and an entry to verify",
              page.get_by_text("SOP-0042 Balance check v3").is_visible() and page.get_by_text("to approve").is_visible()
              and page.get_by_text("Verify entry 4 in LB-00007 Store 1").is_visible())
        page.goto(f"{BASE}/modules/documents")
        page.get_by_role("heading", name="Documents", exact=True).wait_for()
        check(f"{label}: documents page opens from the module", True)
        nav = page.get_by_role("navigation", name="Main")
        if label == "desktop":
            check(f"{label}: Document management lists its screens under the sub-module headings",
                  all(nav.get_by_role("link", name=n, exact=True).count() == 1
                      for n in ("SOPs and controlled documents", "Quality manual and site master file", "Logbooks", "Logbook templates"))
                  and all(nav.get_by_text(h, exact=True).count() == 1
                          for h in ("Site documents", "SOPs and batch records", "Protocols and specifications", "Logbooks and records")))
            nav.get_by_role("link", name="Quality manual and site master file").click()
            check(f"{label}: the site documents link opens the documents on that tab",
                  page.get_by_role("tab", name="Site documents").get_attribute("aria-selected") == "true")
            page.goto(f"{BASE}/modules/documents")
            page.get_by_role("heading", name="Documents", exact=True).wait_for()
        check(f"{label}: all documents and the four groups as tabs", page.get_by_role("tab").count() == 5)

        page.get_by_role("button", name="New document").click()
        d = page.get_by_role("dialog")
        d.get_by_role("button", name="Next").click()
        check(f"{label}: a missing title is said at the field", d.get_by_text("Give a title of at least 3 characters.").is_visible()
              and d.get_by_label("Title").get_attribute("aria-invalid") == "true")
        d.get_by_label("Title").fill("Cleaning of the granulation suite")
        d.get_by_role("button", name="Next").click()
        d.get_by_label("Content").fill("1. Remove residues.\n2. Rinse.")
        d.get_by_role("button", name="Next").click()
        check(f"{label}: nothing is stored before the last step", api.docs == {} and d.get_by_text("What happens next").is_visible())
        page.keyboard.press("Escape")
        check(f"{label}: closing asks before typed work is lost", d.get_by_text("Close and lose what you typed?").is_visible())
        d.get_by_role("button", name="Keep editing").click()
        d.get_by_role("button", name="Create draft").click()
        page.get_by_role("heading", name="SOP-0001 Cleaning of the granulation suite").wait_for()
        check(f"{label}: new document opens as draft version 1", page.get_by_text("draft", exact=True).first.is_visible())

        page.get_by_role("button", name="Edit draft").click()
        d = page.get_by_role("dialog")
        d.get_by_label("Change summary").fill("First issue")
        d.get_by_role("button", name="Save draft").click()
        page.get_by_label("Reason").fill("Summary added before review")
        page.get_by_role("dialog").get_by_role("button", name="Save", exact=True).click()
        page.get_by_text("Draft saved.").wait_for()
        page.get_by_role("button", name="Edit draft").count()  # waits until the version has reloaded
        check(f"{label}: a draft is changed with a reason", api.changed[-1]["change_summary"] == "First issue"
              and api.changed[-1]["reason"] == "Summary added before review", str(api.changed))

        for button, expect, person in (("Submit for review", "in review", "u1"), ("Review", "in approval", "u5"),
                                       ("Approve", "approved", "u6"), ("Release", "effective", "u7")):
            if button != "Submit for review":
                page.get_by_text("someone else must").wait_for()
                check(f"{label}: whoever signed a step is not offered to {button.lower()}",
                      page.get_by_role("button", name=button, exact=True).count() == 0)
                api.user = person
                page.reload()
            page.get_by_role("button", name=button, exact=True).click()
            dlg = page.get_by_role("dialog")
            dlg.get_by_text("Meaning of this signature").wait_for()
            if button == "Submit for review":
                check(f"{label}: signature dialog has an optional comment, not a required reason",
                      dlg.get_by_label("Comment").count() == 1)
                dlg.get_by_label("Password").fill("wrong")
                dlg.get_by_role("button", name="Sign").click()
                dlg.get_by_text("Nothing was signed.").wait_for()
                check(f"{label}: wrong password signs nothing", api.signatures == [])
            if button == "Release":
                check(f"{label}: release asks for the effective date", dlg.get_by_label("Effective from").count() == 1)
            dlg.get_by_label("Password").fill("harbour-mango-violet-38")
            dlg.get_by_role("button", name="Sign").click()
            page.get_by_text(f"Status now {expect}.").wait_for()
            check(f"{label}: {button.lower()} moves the version to {expect}", True)
        check(f"{label}: four signatures listed on the version",
              page.locator(".sig-list li").count() == 4 and api.signatures == ["authored", "reviewed", "approved", "released"])
        page.get_by_role("button", name="Issue a copy").click()
        dlg = page.get_by_role("dialog")
        dlg.get_by_label("Holder").fill("Granulation suite")
        dlg.get_by_role("button", name="Issue copy").click()
        page.get_by_text("Issued SOP-0001 v1 copy 1.").wait_for()
        check(f"{label}: controlled copy issued and listed", page.get_by_text("SOP-0001 v1 copy 1").count() >= 1)
        pdf_href = page.get_by_role("link", name="PDF").first.get_attribute("href")
        copy_href = page.get_by_role("link", name="Print copy").get_attribute("href")
        check(f"{label}: effective version has a PDF and the copy prints as a controlled copy",
              pdf_href.endswith("/pdf") and "copy_id=" in copy_href, f"{pdf_href} {copy_href}")
        page.screenshot(path=str(shots / f"{label}-document.png"), full_page=True)

        # ---- templates
        api.user = ME
        page.goto(f"{BASE}/modules/documents/templates")
        page.get_by_role("heading", name="Logbook templates").wait_for()
        page.get_by_role("link", name="CLEAN", exact=True).click()
        page.get_by_role("heading", name="CLEAN version 1").wait_for()
        check(f"{label}: a template made by someone else can be approved", page.get_by_role("button", name="Approve", exact=True).count() == 1)
        page.goto(f"{BASE}/modules/documents/templates")
        page.get_by_role("button", name="New template").click()
        page.get_by_label("Code", exact=True).fill("temp-hum")
        page.get_by_role("tab", name="Title and words").click()
        page.get_by_label("Title", exact=True).fill("Temperature and humidity log")
        page.get_by_role("tab", name="Column").click()
        page.get_by_label("Name of the column").fill("Temperature")
        page.get_by_label("What is written in it").select_option("number")
        page.get_by_label("Lower limit").fill("2")
        page.get_by_label("Upper limit").fill("8")
        check(f"{label}: the page shows the limits while it is drawn", "2–8" in page.locator(".sheet").first.inner_text())
        page.get_by_role("button", name="Create draft").click()
        page.get_by_role("heading", name="TEMP-HUM version 1").wait_for()
        check(f"{label}: own template cannot be approved by its designer", page.get_by_role("button", name="Approve", exact=True).count() == 0)
        page.get_by_role("tab", name="Title and words").click()
        page.get_by_label("Purpose").fill("Storage rooms")
        page.get_by_role("button", name="Save", exact=True).click()
        dlg = page.get_by_role("dialog")
        dlg.get_by_label("Reason").fill("Purpose was missing")
        dlg.get_by_role("button", name="Save", exact=True).click()
        dlg.wait_for(state="hidden")
        check(f"{label}: a template draft is changed with a reason", api.changed[-1].get("purpose") == "Storage rooms"
              and api.changed[-1]["reason"] == "Purpose was missing", str(api.changed[-1]))
        page.screenshot(path=str(shots / f"{label}-logbook-format.png"), full_page=True)
        page.goto(f"{BASE}/logbook-formats/t-clean")
        page.get_by_role("button", name="Approve", exact=True).click()
        dlg = page.get_by_role("dialog")
        dlg.get_by_label("Password").fill("harbour-mango-violet-38")
        dlg.get_by_role("button", name="Sign").click()
        page.get_by_text("Approved. New logbooks use it from now on.").wait_for()
        check(f"{label}: template approved with a signature", "approved-template" in api.signatures)

        # ---- logbook
        page.goto(f"{BASE}/modules/documents/logbooks")
        page.get_by_role("button", name="Open a logbook").click()
        dlg = page.get_by_role("dialog")
        dlg.get_by_label("Template").select_option("CLEAN")
        dlg.get_by_label("Title").fill("Granulation room 2")
        dlg.get_by_role("button", name="Open logbook").click()
        page.get_by_role("heading", name="LB-00001 Granulation room 2").wait_for()
        check(f"{label}: logbook page shows the paper layout with limits",
              "limits 15–25" in page.locator(".paper-table thead").inner_text())
        first = page.locator("tbody tr").first
        check(f"{label}: an entry by someone else can be verified", first.get_by_role("button", name="Verify").count() == 1)
        page.get_by_label("Temperature (required)").fill("28")
        page.get_by_role("button", name="Save entry").click()
        page.locator(".cell .error-text", has_text="Outside the limits").wait_for()
        check(f"{label}: out-of-limit value needs a comment", True)
        page.locator(".entry-row").get_by_label("Comment").fill("Door left open; closed and QA informed")
        page.get_by_role("button", name="Save entry").click()
        page.get_by_text("Entry 2 saved").wait_for()
        mine = page.locator("tbody tr").nth(1)
        check(f"{label}: out-of-limit value is flagged in the book", mine.locator("td.excursion").count() == 1)
        check(f"{label}: own entry has no Verify button", mine.get_by_role("button", name="Verify").count() == 0)
        first.get_by_role("button", name="Verify").click()
        dlg = page.get_by_role("dialog")
        dlg.get_by_label("Password").fill("harbour-mango-violet-38")
        dlg.get_by_role("button", name="Sign").click()
        page.get_by_text("Entry 1 verified.").wait_for()
        check(f"{label}: entry verified with a signature", "verified" in api.signatures)
        mine.get_by_role("button", name="Correct").click()
        page.get_by_label("Temperature (required)").fill("22")
        page.locator(".entry-row").get_by_label("Reason for the correction").fill("Read the wrong thermometer")
        page.get_by_role("button", name="Save correction").click()
        page.get_by_text("Entry 3 saved").wait_for()
        check(f"{label}: corrected entry stays, struck through", page.locator("tr.corrected").count() == 1)
        page.screenshot(path=str(shots / f"{label}-logbook.png"), full_page=True)
        check(f"{label}: every state-changing request carried X-Ardva-Client", api.missing_header == [], str(api.missing_header))
        check(f"{label}: no script errors", errors == [], "; ".join(errors[:3]))
        browser.close()


if __name__ == "__main__":
    shots = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("e2e/screens")
    shots.mkdir(parents=True, exist_ok=True)
    for vp, label in (({"width": 1366, "height": 860}, "desktop"), ({"width": 390, "height": 844}, "phone")):
        try:
            run(vp, label, shots)
        except Exception as exc:
            check(f"{label}: run finished", False, repr(exc)[:400])
    for name, ok, detail in results:
        print(("PASS " if ok else "FAIL ") + name + ("" if ok else f" :: {detail}"))
    failed = sum(1 for _, ok, _ in results if not ok)
    print(f"RESULT {len(results) - failed} passed, {failed} failed")
    sys.exit(1 if failed else 0)
