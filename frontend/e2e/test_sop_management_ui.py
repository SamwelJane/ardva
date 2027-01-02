"""Browser test of SOP management: the overview of the coverage register and what its figures open, the register by topic and
by SOP with its filters, the panel of a line with the signed decisions, the regulations with a recorded check, the impact
assessment up to its change request and signature, the SOPs by department, and what the page of an SOP shows about coverage,
training and quality events. The stand-in API keeps the rules of the real one that the screens depend on."""

from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import settled  # noqa: F401  (reads wait until the page is at rest)
from playwright.sync_api import Route, sync_playwright

sys.path.insert(0, str(Path(__file__).parent))
from test_foundation_ui import BASE, serve_static  # noqa: E402

results: list[tuple[str, bool, str]] = []
PW = "harbour-mango-violet-38"
REG, REF, DEP = "/modules/documents/coverage", "/modules/documents/references", "/modules/documents/departments"
STATES = ("none", "being_written", "covered", "not_applicable")
DEPARTMENTS = [("dq", "QA", "Quality Assurance"), ("dp", "PR", "Production"), ("dl", "QC", "Quality Control"), ("dw", "WH", "Warehouse")]
REFS = [("EU-GMP-4", "EudraLex Volume 4, Part I, Chapter 4", "Documentation", "European Commission", "guideline"), ("EU-ANNEX-11", "EudraLex Volume 4, Annex 11", "Computerised systems", "European Commission", "guideline"),
        ("WHO-TRS-986-2", "WHO TRS 986, Annex 2", "Good manufacturing practices", "World Health Organization", "guideline"), ("WHO", "WHO", "World Health Organization", "World Health Organization", "body")]
# code, title, topic, department, stage, references, document
LINES = [("QA-001", "Writing and control of SOPs", "REQ-001", "dq", "effective", ["EU-GMP-4", "WHO"], "SOP-0001"), ("QA-002", "Good documentation practice", "REQ-001", "dq", "to_confirm", ["EU-GMP-4"], "SOP-0002"),
         ("QA-003", "Periodic review of SOPs", "REQ-002", "dq", "draft", ["EU-GMP-4"], "SOP-0003"), ("PR-001", "Line clearance", "REQ-003", "dp", "released", ["WHO-TRS-986-2"], "SOP-0004"), ("PR-002", "Cleaning of equipment", "REQ-004", "dp", "required", ["WHO-TRS-986-2"], None),
         ("PR-003", "Sterile filtration", "REQ-005", "dp", "not_applicable", ["WHO-TRS-986-2"], None), ("QC-001", "Sampling of starting materials", "REQ-006", "dl", "obsolete", ["EU-GMP-4"], "SOP-0005"), ("WH-001", "Receipt of materials", "REQ-007", "dw", "effective", ["EU-ANNEX-11"], "SOP-0006")]
STATE_OF = {"effective": "covered", "to_confirm": "being_written", "draft": "being_written", "released": "being_written", "required": "none", "obsolete": "none", "not_applicable": "not_applicable", "not_created": "none"}


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))


def tally(rows):
    n = {s: sum(r["state"] == s for r in rows) for s in STATES}
    apply = len(rows) - n["not_applicable"]
    return {**n, "total": len(rows), "applicable": apply, "percent": n["covered"] * 1000 // apply / 10 if apply else None}


class Api:
    def __init__(self):
        self.manage, self.sent, self.unknown, self.missing_header = True, [], [], []
        self.checks, self.impact, self.items, self.events, self.decisions = [], None, [], [], {}
        names = {d[0]: d[2] for d in DEPARTMENTS}
        self.rows = []
        for i, (code, title, topic, dept, stage, refs, number) in enumerate(LINES):
            used = stage in ("effective", "to_confirm")
            self.rows.append({"id": f"l{i}", "code": code, "title": title, "area": "Documentation" if dept == "dq" else "Operations", "basis": ", ".join(refs), "catalogue_code": code, "topic_code": topic, "reference_codes": [], "references": [{"code": x, "clause": "4.1" if x == "EU-GMP-4" else None} for x in refs],
                              "site_id": None, "site_name": None, "department_id": dept, "department_name": names[dept], "department_shown": names[dept], "library_department": names[dept], "site_wide": code == "QA-001", "shared_names": ["Production"] if code == "QA-001" else [], "owner_id": None, "owner_name": None,
                              "target_date": "2026-11-01" if code == "PR-002" else None, "state": STATE_OF[stage], "stage": stage, "decision_id": f"x{i}" if stage in ("effective", "not_applicable") else None, "decision_kind": "not_applicable" if stage == "not_applicable" else "document" if stage == "effective" else None,
                              "decision_basis": "signed" if stage in ("effective", "not_applicable") else None, "decision_reason": "Covers it in full" if stage == "effective" else "No sterile manufacture here" if stage == "not_applicable" else None, "decided_at": "2026-12-01T08:00:00Z" if stage in ("effective", "not_applicable") else None, "decided_by_name": "Quinn Release", "decision_row_version": 1,
                              "document_id": f"d{i}" if number else None, "document_number": number, "document_title": title if number else None, "document_status": None if not number else "retired" if stage == "obsolete" else "effective" if used else "new", "document_hidden": False, "effective_version": 1 if used else None, "effective_edition": None,
                              "effective_at": "2026-10-01T08:00:00Z" if used else None, "open_version": 1 if stage in ("draft", "released") else None, "open_status": stage if stage in ("draft", "released") else None, "planned_from": "2027-02-01" if stage == "released" else None, "review_due": "2026-12-15" if code == "WH-001" else "2028-10-01" if used else None, "review_overdue": code == "WH-001",
                              "late": code == "PR-002", "impacts_open": 0, "changed_at": "2026-12-01T08:00:00Z", "row_version": 1})

    def row(self, i):
        return next(r for r in self.rows if r["id"] == i)

    def coverage(self):
        topics = []
        for t in sorted({r["topic_code"] for r in self.rows}):
            mine = [r for r in self.rows if r["topic_code"] == t]
            live = [r for r in mine if r["state"] != "not_applicable"]
            topics.append({"code": t, "title": f"Topic of {mine[0]['title'].lower()}", "area": mine[0]["area"], "basis": mine[0]["basis"], "state": next((s for s in ("none", "being_written", "covered") if any(r["state"] == s for r in live)), "not_applicable"),
                           "sops": len(mine), "sops_applicable": len(live), "sops_covered": sum(r["state"] == "covered" for r in live)})
        departments = [{"name": n, "code": c, "department_id": i, **tally([r for r in self.rows if r["department_id"] == i]), "review_overdue": sum(r["review_overdue"] for r in self.rows if r["department_id"] == i), "impacts_open": 0} for i, c, n in DEPARTMENTS]
        count = lambda f: sum(bool(f(r)) for r in self.rows)  # noqa: E731
        return {"rows": self.rows, "topics": topics, "departments": departments, "topic_totals": tally(topics), "sop_totals": tally(self.rows), "references": [{"code": r["code"], "title": r["title"], "reference_no": r["reference_no"], "authority": r["authority"]} for r in self.refs()],
                "attention": {"to_confirm": count(lambda r: r["stage"] == "to_confirm"), "retired": count(lambda r: r["stage"] == "obsolete"), "late": count(lambda r: r["late"]), "review_overdue": count(lambda r: r["review_overdue"]), "unassigned": count(lambda r: r["stage"] == "required"), "unsigned": 0,
                              "impacts_open": int(bool(self.impact and self.impact["status"] == "open")), "references_unchecked": sum(r["state"] == "pending" for r in self.refs())}, "recent": [], "can_manage": self.manage, "note": "Covered means a signed decision and a version in use."}

    def refs(self):
        out = []
        for code, no, title, authority, kind in REFS:
            last = self.checks[0] if self.checks and code == "EU-GMP-4" else None
            out.append({"code": code, "title": title, "authority": authority, "reference_no": no, "kind": kind, "issuer_url": "https://issuer.test", "status": last and last["status"], "state": "body_only" if kind == "body" else last["status"] if last else "pending", "version_label": last and last["version_label"], "published_on": None, "effective_on": None,
                        "source_url": last and last["source_url"], "checked_at": last and last["checked_at"], "checked_by_name": last and "Quinn Release", "in_force_version": None, "impact_id": "m1" if self.impact and code == "EU-GMP-4" and self.impact["status"] == "open" else None, "impact_number": "RIA-2027-001" if self.impact and code == "EU-GMP-4" else None,
                        "topics": 2, "library_sops": 4, "register_lines": sum(any(x["code"] == code for x in r["references"]) and r["state"] != "not_applicable" for r in self.rows)})
        return out

    def handle(self, route: Route):
        req, url = route.request, urlparse(route.request.url)
        path, body, q = url.path, json.loads(req.post_data) if req.post_data else {}, parse_qs(url.query)

        def reply(status, data=None):
            route.fulfill(status=status, content_type="application/json", body="" if data is None else json.dumps(data))

        if req.method != "GET":
            if req.headers.get("x-ardva-client") != "web":
                self.missing_header.append(path)
            self.sent.append((path, body))
            if path == "/api/v1/documents":
                return reply(201, {"id": "d1"})
            if "signature" in body and body["signature"] and body["signature"]["password"] != PW:
                return reply(403, {"error": {"code": "signature_failed", "message": "The password is not right. Nothing was signed."}})
            return self.write(path, body, reply)
        perms = ["docs.read", "quality.read", "training.read", "audit.read"] + (["docs.manage", "docs.author", "change.propose", "deviation.report"] if self.manage else [])
        simple = {"/api/v1/auth/me": {"stage": "done", "user": {"id": "u1", "username": "quinn", "full_name": "Quinn Release"}, "tenant": {"id": "t", "code": "ALPHA", "name": "Demo Company Alpha (test)", "hosting": "cloud", "industry": "pharma", "time_zone": "Africa/Nairobi", "is_demo": True}, "permissions": perms,
                                       "modules": [{"code": c, "name": n, "sort": i} for i, (c, n) in enumerate((("documents", "Document management"), ("quality", "Quality management"), ("training", "Training and personnel")))], "session_idle_minutes": 30, "signature_needs_code": False},
                  "/api/v1/tasks": {"coverage_to_confirm": [{"id": r["id"], "code": r["code"], "title": r["title"], "document_number": r["document_number"]} for r in self.rows if r["stage"] == "to_confirm"], "impacts_to_close": [], "total": 1}, "/api/v1/departments": [{"id": i, "code": c, "name": n, "active": True} for i, c, n in DEPARTMENTS], "/api/v1/people-directory": [{"id": "u2", "full_name": "Amina Author"}], "/api/v1/sites": [],
                  "/api/v1/sop/coverage": self.coverage(), "/api/v1/sop/options": {"templates": [{"code": "SOP-STD", "name": "Standard SOP", "version_no": 1, "doc_types": ["sop"], "department_ids": []}], "review": {"period_months": 24, "period_by_type": {}}}, "/api/v1/sop/references": {"rows": self.refs(), "impacts": [self.impact] if self.impact else [], "can_manage": self.manage, "citations": {"topics": 8, "sops": 9}},
                  "/api/v1/sop/catalogue": {"titles": [{"code": "EN-001", "title": "Calibration", "area": "Engineering", "basis": "", "owner_name": "Engineering", "applies_when": "", "adopted": False}], "operations": {"sterile": "Sterile manufacture", "cs": "Controlled substances"}}}
        if path == "/api/v1/sop/options":
            time.sleep(1.5)  # a slow line: nobody may get past it into a draft without the company's template
        if path in simple:
            return reply(200, simple[path])
        if path == "/api/v1/documents":
            words = (q.get("search") or [""])[0].lower()
            return reply(200, [{"id": r["document_id"], "number": r["document_number"], "title": r["title"], "status": r["document_status"], "effective_version": r["effective_version"], "open_status": r["open_status"]} for r in self.rows if r["document_id"] and words in f"{r['document_number']} {r['title']}".lower()])
        if path.startswith("/api/v1/sop/coverage/"):
            r = self.row(path.split("/")[-1])
            return reply(200, {"line": r, "topic": {"code": r["topic_code"], "title": "The topic", "area": r["area"], "basis": r["basis"]}, "references": [{**g, "clause": x["clause"]} for g in self.refs() for x in r["references"] if x["code"] == g["code"]], "decisions": self.decisions.get(r["id"], []), "impacts": [], "can_manage": self.manage})
        if path.startswith("/api/v1/sop/references/"):
            code = path.split("/")[-1]
            return reply(200, {"reference": next(r for r in self.refs() if r["code"] == code), "checks": self.checks if code == "EU-GMP-4" else [], "lines": [{**r, "clause": "4.1", "may_read": True} for r in self.rows if any(x["code"] == code for x in r["references"])], "impacts": [self.impact] if self.impact and code == "EU-GMP-4" else [], "can_manage": self.manage})
        if path == "/api/v1/sop/impacts/m1":
            return reply(200, {"impact": self.impact, "items": self.items, "signatures": [], "can": {"manage": self.manage, "propose": True, "see_changes": True}})
        if path == "/api/v1/sop/department-sops":
            return reply(200, {"my_department": "dq", "rows": [{"id": r["document_id"], "number": r["document_number"], "title": r["title"], "status": r["document_status"], "department_id": r["department_id"], "department_name": r["department_name"], "site_wide": r["site_wide"], "restricted": False, "review_due": r["review_due"], "review_overdue": r["review_overdue"],
                                                                "shared_with": ["dp"] if r["code"] == "QA-001" else [], "effective_version": r["effective_version"], "effective_at": r["effective_at"], "open_version": r["open_version"], "open_status": r["open_status"], "planned_from": r["planned_from"], "author_name": "Amina Author", "step_label": None, "step_person": None, "step_due": None,
                                                                "lines": [f"{r['code']} {r['title']}"], "in_library": True, "to_confirm": r["stage"] == "to_confirm"} for r in self.rows if r["document_id"]]})
        if path == "/api/v1/sop/copy-requests":
            return reply(200, [])
        if re.fullmatch(r"/api/v1/sop/documents/d\d+/reviews", path):
            return reply(200, {"reviews": [], "extensions": []})
        if re.fullmatch(r"/api/v1/sop/documents/d\d+/access", path):
            return reply(200, {"restricted": False, "site_wide": False, "site_id": None, "row_version": 1, "shares": [], "can_manage": False})
        if re.fullmatch(r"/api/v1/sop/documents/d\d+/context", path):
            r = next(x for x in self.rows if x["document_id"] == path.split("/")[-2])
            return reply(200, {"lines": [r], "references": [{**self.refs()[0], "clause": "4.1"}], "can_link": True, "can_report": True, "can_manage": self.manage, "events": self.events,
                               "training": {"mine": None, "numbers": {"version_no": 1, "assigned": 12, "completed": 9, "waiting": 3, "overdue": 1, "curricula": 1}, "waiting": [{"full_name": "Omar Operator", "due_date": "2026-12-20", "overdue": True}], "activities": [{"id": "a1", "number": "ACT-001", "title": "Writing SOPs", "competent": 5, "authorised": 4}], "scoped": False}})
        if re.fullmatch(r"/api/v1/documents/d\d+", path):
            r = next(x for x in self.rows if x["document_id"] == path.split("/")[-1])
            sign = [{"meaning": m, "signer_name": n, "signed_at": "2026-09-20T08:00:00Z", "reason": None} for m, n in (("authored", "Amina Author"), ("reviewed", "Rita Reviewer"), ("approved", "Adam Approver"), ("released", "Quinn Release"))]
            return reply(200, {"document": {"id": r["document_id"], "number": r["document_number"], "title": r["title"], "group_code": "sop_bmr", "doc_type": "sop", "department_id": "dq", "department_name": r["department_name"], "status": "effective", "review_due": r["review_due"], "review_period_months": 24, "created_at": "2026-09-01T08:00:00Z"}, "copies": [],
                               "versions": [{"id": "v1", "version_no": 1, "status": "effective", "author_id": "u2", "author_name": "Amina Author", "change_summary": "First issue", "created_at": "2026-09-01T08:00:00Z", "effective_at": r["effective_at"], "effective_from": None, "ended_at": None, "row_version": 1, "editable": False, "actions": [], "signatures": sign, "returned": None, "steps": []}]})
        if path == "/api/v1/document-versions/v1":
            return reply(200, {"id": "v1", "version_no": 1, "title": "Good documentation practice", "body": "# Objective\nRecords are clear.", "status": "effective", "number": "SOP-0002", "file_id": None, "file_name": None, "change_summary": "First issue", "row_version": 1})
        self.unknown.append(path)
        return reply(404, {"error": {"code": "not_found", "message": "Not found"}})

    def write(self, path, body, reply):
        now = "2027-01-01T08:00:00Z"
        if m := re.fullmatch(r"/api/v1/sop/coverage/(l\d+)/decisions", path):
            r = self.row(m[1])
            covers = body["kind"] == "document"
            r.update(decision_id=f"n{len(self.sent)}", decision_kind=body["kind"], decision_basis="signed", decision_reason=body["reason"], decided_at=now, state="covered" if covers else "not_applicable", stage="effective" if covers else "not_applicable")
            self.decisions.setdefault(r["id"], []).insert(0, {"id": r["decision_id"], "kind": body["kind"], "document_id": body["document_id"], "document_number": r["document_number"], "reason": body["reason"], "basis": "signed", "decided_by_name": "Quinn Release", "decided_at": now, "status": "open", "end_reason": None, "ended_by_name": None, "ended_at": None})
            return reply(201, {"id": r["decision_id"], "state": r["state"]})
        if m := re.fullmatch(r"/api/v1/sop/decisions/(\w+)/end", path):
            r = next(x for x in self.rows if x["decision_id"] == m[1])
            self.decisions[r["id"]][0].update(status="ended", end_reason=body["reason"], ended_by_name="Quinn Release", ended_at=now)
            r.update(decision_id=None, decision_kind=None, decision_basis=None, state="being_written", stage="to_confirm")
            return reply(200, {"row_version": 2})
        if path == "/api/v1/sop/coverage/adopt":
            if not body["signature"]:
                return reply(422, {"error": {"code": "signature_required", "message": "Needs your signature.", "details": {"not_applicable": 1}}})
            return reply(201, {"added": 1, "not_applicable": 1})
        if path == "/api/v1/sop/references/EU-GMP-4/checks":
            self.checks.insert(0, {**body, "id": "c1", "checked_at": now, "checked_by_name": "Quinn Release", "impact_id": "m1", "impact_number": "RIA-2027-001"})
            hit = [r for r in self.rows if any(x["code"] == "EU-GMP-4" for x in r["references"])]
            self.impact = {"id": "m1", "number": "RIA-2027-001", "reference_code": "EU-GMP-4", "title": "Documentation", "reference_no": REFS[0][1], "authority": "European Commission", "old_version": None, "new_version": body["version_label"], "status": "open", "opened_by_name": "Quinn Release", "opened_at": now, "conclusion": None, "closed_by_name": None, "closed_at": None, "row_version": 1,
                           "check_status": body["status"], "effective_on": None, "published_on": None, "source_url": body["source_url"], "check_note": body["note"], "lines": len(hit), "decided": 0, "to_revise": 0}
            self.items = [{"id": f"i{r['id']}", "requirement_id": r["id"], "code": r["code"], "title": r["title"], "department_name": r["department_name"], "state": r["state"], "stage": r["stage"], "document_id": r["document_id"], "document_number": r["document_number"], "version_no": r["effective_version"], "version_now": r["effective_version"], "open_status": None, "revised": False,
                           "decision": None, "rationale": None, "decided_by_name": None, "decided_at": None, "change_id": None, "change_number": None, "change_status": None, "row_version": 1} for r in hit]
            return reply(201, {"id": "c1", "impact_id": "m1", "impact_number": "RIA-2027-001"})
        if path == "/api/v1/sop/impacts/m1/decide":
            for i in self.items:
                if i["id"] in [x["id"] for x in body["items"]]:
                    i.update(decision=body["decision"], rationale=body["rationale"], decided_by_name="Quinn Release", decided_at=now, row_version=2)
            self.impact.update(decided=sum(bool(i["decision"]) for i in self.items), to_revise=sum(i["decision"] == "revise" for i in self.items))
            return reply(200, {"decided": len(body["items"])})
        if path == "/api/v1/sop/impacts/m1/change":
            for i in self.items:
                if i["id"] in body["item_ids"]:
                    i.update(change_id="q1", change_number="CC-2027-0001", change_status="proposed")
            return reply(200, {"id": "q1", "number": "CC-2027-0001"})
        if path == "/api/v1/sop/impacts/m1/close":
            self.impact.update(status="closed", conclusion=body["conclusion"], closed_by_name="Quinn Release", closed_at=now)
            return reply(200, {"row_version": 2})
        if m := re.fullmatch(r"/api/v1/sop/documents/d\d+/events", path):
            self.events.append({"link_id": "e1", "kind": "deviations", "record_id": "dv1", "number": body["number"], "title": "Entry without a date", "status": "reported", "note": body["note"], "linked_by_name": "Quinn Release", "at": now})
            return reply(201, {"id": "e1"})
        self.unknown.append(path)
        return reply(404, {"error": {"code": "not_found", "message": "Not found"}})


def run(viewport: dict, label: str, shots: Path) -> None:
    api, phone = Api(), viewport["width"] < 700
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport=viewport)
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: m.type == "error" and "403" not in m.text and "422" not in m.text and errors.append(m.text))
        page.route(f"{BASE}/api/**", api.handle)
        page.route(f"{BASE}/**", lambda r: serve_static(r) if "/api/" not in r.request.url else r.fallback())
        main, dlg = page.get_by_role("main"), page.get_by_role("dialog")

        def go(path, heading):
            page.goto(f"{BASE}{path}")
            main.get_by_role("heading", name=heading, level=1).wait_for()
            over = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
            check(f"{label}: {path.split('/')[-1][:30]} fits the screen", over <= 1, f"{over}px too wide")

        def shot(name, full=True):
            page.screenshot(path=str(shots / f"{label}-sop-{name}.png"), full_page=full)

        def sign(reason=None, field="Reason", password=PW):
            if reason:
                dlg.last.get_by_label(field, exact=True).fill(reason)
            dlg.last.get_by_label("Password").fill(password)
            dlg.last.get_by_role("button", name="Sign", exact=True).click()

        # ---- overview
        go(REG, "SOP coverage register")
        head = page.get_by_role("region", name="Coverage", exact=True).inner_text()
        check(f"{label}: the overview counts topics that apply", "1 of 6 required topics" in head and "16.6%" in head, head)
        page.get_by_role("button", name="By SOP", exact=True).click()
        head = page.get_by_role("region", name="Coverage", exact=True).inner_text()
        check(f"{label}: and SOPs, and only those in use and decided", "2 of 7 SOPs" in head and "28.5%" in head, head)
        check(f"{label}: every state says what it means", main.get_by_text("Left out of the percentage").count() == 1 and main.get_by_text("It does not count as covered").count() == 1)
        shot("overview")
        main.get_by_role("button", name="SOPs in use that no signed decision confirms yet").click()
        table = page.get_by_role("table", name="Required SOPs")
        check(f"{label}: an open point opens the SOPs it counts", table.get_by_role("row").filter(has_text="QA-002").count() == 1 and table.get_by_role("row").filter(has_text="QA-001").count() == 0)

        # ---- a signed decision
        table.get_by_role("button", name="Good documentation practice").click()
        dlg.get_by_role("heading", name="To do").wait_for()
        check(f"{label}: the panel stands in the address", "line=l1" in page.url)
        check(f"{label}: a document in use without a decision is not covered", "Being written" in dlg.inner_text() and "In use, to be confirmed" in dlg.inner_text())
        shot("line", False)
        dlg.get_by_role("button", name="Confirm the SOP").click()
        sign("Covers it in full", "Why this document covers it", "wrong-password")
        dlg.last.get_by_text("Nothing was signed").wait_for()
        check(f"{label}: a wrong password signs nothing", api.row("l1")["state"] == "being_written")
        sign()
        dlg.get_by_text("The decision is signed.").wait_for()
        sent = next(b for u, b in reversed(api.sent) if u.endswith("/decisions"))
        check(f"{label}: the decision names the document and the reason", sent["document_id"] == "d1" and sent["reason"] == "Covers it in full" and sent["kind"] == "document")
        check(f"{label}: it stands in the history and cannot be edited there", "Covered by SOP-0002" in dlg.inner_text() and dlg.get_by_role("button", name=re.compile("Edit|Delete")).count() == 0)
        dlg.get_by_role("button", name="End the decision").click()
        sign("Another SOP replaces it", "Why it ends")
        dlg.get_by_text("The decision has ended.").wait_for()
        check(f"{label}: an ended decision stays, with the reason", "Another SOP replaces it" in dlg.inner_text())
        dlg.get_by_role("button", name="Close", exact=True).first.click()

        # ---- the register
        go(f"{REG}?tab=register&by=sop", "SOP coverage register")
        page.get_by_label("Search", exact=True).fill("annex 11")
        page.wait_for_url(re.compile("search=annex"))
        check(f"{label}: the search finds a reference", table.get_by_role("row").filter(has_text="WH-001").count() == 1 and table.get_by_role("row").filter(has_text="QA-001").count() == 0)
        page.get_by_role("button", name="Clear all filters").first.click()
        if phone:
            page.get_by_role("button", name="Filters").click()
        page.get_by_label("Status", exact=True).select_option("not_applicable")
        check(f"{label}: the status filter", table.get_by_role("row").filter(has_text="PR-003").count() == 1 and table.get_by_role("row").filter(has_text="PR-001").count() == 0)
        page.get_by_role("button", name="Clear all filters").first.click()
        main.get_by_text("Columns", exact=True).click()
        page.get_by_label("Who sees to it").check()
        check(f"{label}: a chosen column is added and kept in the address", "cols=" in page.url and "owner" in page.url)
        shot("register")
        page.get_by_role("button", name=re.compile("^Required topics")).click()
        page.get_by_role("table", name="Required topics").get_by_role("button", name=re.compile("writing and control")).click()
        check(f"{label}: a topic is as far as its least advanced SOP", "Being written" in dlg.inner_text() and "QA-001" in dlg.inner_text() and "QA-002" in dlg.inner_text())
        check(f"{label}: the register can be exported by those who keep it", page.get_by_role("link", name="Export").get_attribute("href") == "/api/v1/sop/coverage/export")

        # ---- taking from the library: what does not apply is signed
        go(REG, "SOP coverage register")
        page.get_by_role("button", name="Take from the library").click()
        dlg.get_by_role("button", name="Take them all").click()
        dlg.get_by_text("They come in as not applicable").wait_for()
        sign()
        page.get_by_text("1 required SOPs were added").wait_for()
        check(f"{label}: SOPs marked as not applicable are signed for", api.sent[-1][1]["signature"] == {"password": PW})

        # ---- regulations
        go(REF, "Regulatory references")
        check(f"{label}: nothing claims to be verified before somebody checked", main.get_by_role("button", name=re.compile("Pending verification 3")).count() == 1 and main.get_by_role("button", name=re.compile("In force 0")).is_disabled())
        shot("references")
        go(f"{REF}/EU-GMP-4", REFS[0][1])
        page.get_by_role("button", name="Record a check").click()
        record = dlg.get_by_role("button", name="Record it")
        dlg.get_by_label("What you found").select_option("newer_version")
        dlg.get_by_label("The newer version or its date").fill("Revision 2027")
        check(f"{label}: a check needs its source and what was looked at", record.is_disabled())
        dlg.get_by_label("Where you found it").fill("https://issuer.test/ch4")
        dlg.get_by_label("What you looked at, and what changed").fill("Hybrid records are added")
        check(f"{label}: it says what it will open, and that no SOP changes", "No SOP changes by itself" in dlg.inner_text())
        record.click()
        main.get_by_role("link", name="RIA-2027-001").first.click()
        main.get_by_role("heading", name=re.compile("RIA-2027-001"), level=1).wait_for()

        # ---- impact
        close = page.get_by_role("button", name="Close the assessment")
        check(f"{label}: the assessment cannot be closed while SOPs wait", close.is_disabled())
        page.get_by_label("Choose QA-001").check()
        page.get_by_role("button", name="To be revised").click()
        dlg.get_by_label("Why").fill("Hybrid records are missing")
        dlg.get_by_role("button", name="Save the decision").click()
        page.get_by_text("1 SOP decided.").wait_for()
        page.get_by_label("Show", exact=True).select_option("waiting")
        page.get_by_role("button", name=re.compile("^Choose all")).click()
        page.get_by_role("button", name="No change needed").click()
        dlg.get_by_label("Why").fill("They do not speak of records")
        dlg.get_by_role("button", name="Save the decision").click()
        page.get_by_text("3 SOPs decided.").wait_for()
        page.get_by_label("Show", exact=True).select_option("")
        shot("impact")
        page.get_by_label("Choose QA-001").check()
        page.get_by_role("button", name="Change request…").click()
        check(f"{label}: the change request starts from the assessment", "RIA-2027-001" in dlg.get_by_label("Why").input_value())
        dlg.get_by_role("button", name="Raise it").click()
        main.get_by_role("link", name="CC-2027-0001").wait_for()
        check(f"{label}: and leads to change control", main.get_by_role("link", name="CC-2027-0001").get_attribute("href") == "/quality/changes/q1")
        close.click()
        sign("One SOP is revised under change control", "Conclusion")
        main.get_by_text("Closed and signed").wait_for()
        check(f"{label}: a closed assessment offers no more decisions", main.get_by_role("button", name="To be revised").count() == 0)

        # ---- departments
        go(DEP, "SOPs of Quality Assurance")
        sops = page.get_by_role("table", name="SOPs")
        check(f"{label}: the page opens on the person's own department", sops.get_by_role("row").filter(has_text="SOP-0001").count() == 1 and sops.get_by_role("row").filter(has_text="SOP-0006").count() == 0)
        page.get_by_label("Department", exact=True).select_option("dp")
        check(f"{label}: a shared SOP is one record, seen from both departments", sops.get_by_role("row").filter(has_text="SOP-0001").count() == 1)
        page.get_by_label("Department", exact=True).select_option("all")
        page.get_by_role("tab", name=re.compile("^Retired")).click()
        check(f"{label}: retired SOPs stand apart", sops.get_by_role("row").filter(has_text="SOP-0005").count() == 1 and sops.get_by_role("row").filter(has_text="SOP-0001").count() == 0)
        page.get_by_role("tab", name=re.compile("^All in use")).click()
        shot("departments")

        # ---- the page of an SOP
        go("/documents/d1", re.compile("SOP-0002"))
        side = page.get_by_role("complementary", name="About this document")
        side.get_by_role("heading", name="Training", exact=True).wait_for()
        text = side.inner_text()
        check(f"{label}: approval and effectiveness stand apart", "Approved" in text and "by Adam Approver" in text and "Effective" in text)
        check(f"{label}: training, competency and authorisation stand apart", all(x in text for x in ("Completed", "Competency demonstrated", "Authorised today", "not yet competency")))
        side.get_by_role("button", name="Link an event").click()
        dlg.get_by_label("Number").fill("DEV-2026-0004")
        dlg.get_by_label("How it concerns this document").fill("The SOP was not followed")
        dlg.get_by_role("button", name="Link it").click()
        check(f"{label}: a linked deviation opens in quality management", side.get_by_role("link", name="DEV-2026-0004").get_attribute("href") == "/deviations/dv1")
        shot("document")

        # ---- a new SOP from a line of the register, by somebody faster than the line
        go(f"{REG}?tab=register&by=sop&line={next(r['id'] for r in api.rows if r['code'] == 'PR-002')}", "SOP coverage register")
        dlg.get_by_role("button", name="Write it").click()
        for name in ("Next", "Next", "Create draft"):
            dlg.last.get_by_role("button", name=name, exact=True).click()
        page.wait_for_timeout(500)
        made = next((b for p, b in api.sent if p == "/api/v1/documents"), {})
        check(f"{label}: a draft waits for the company's template and carries the required SOP", made.get("template_code") == "SOP-STD" and bool(made.get("requirement_id")), str(made))

        # ---- a reader
        api.manage = False
        go(f"{REG}?tab=register&by=sop&line=l1", "SOP coverage register")
        dlg.get_by_role("heading", name="Decision history").wait_for()
        check(f"{label}: a reader sees the register and decides nothing", all(page.get_by_role("button", name=n).count() == 0 for n in ("Confirm the SOP", "Does not apply", "Change details", "Take from the library", "Add a required SOP")) and page.get_by_role("link", name="Export").count() == 0)
        check(f"{label}: every page found its data", api.unknown == [], str(sorted(set(api.unknown))))
        check(f"{label}: every state-changing request carried X-Ardva-Client", api.missing_header == [], str(api.missing_header))
        check(f"{label}: no script errors", [e for e in errors if "404" not in e] == [], "; ".join(errors[:3]))
        browser.close()


if __name__ == "__main__":
    shots = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("e2e/screens")
    shots.mkdir(parents=True, exist_ok=True)
    for vp, label in (({"width": 1366, "height": 860}, "desktop"), ({"width": 390, "height": 844}, "phone")):
        if len(sys.argv) > 2 and sys.argv[2] != label:
            continue
        try:
            run(vp, label, shots)
        except Exception as exc:
            check(f"{label}: run finished", False, repr(exc)[:900])
    for name, ok, detail in results:
        print(("PASS " if ok else "FAIL ") + name + ("" if ok else f" :: {detail}"))
    failed = sum(1 for _, ok, _ in results if not ok)
    print(f"RESULT {len(results) - failed} passed, {failed} failed")
    sys.exit(1 if failed else 0)
