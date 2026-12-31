"""Browser test of the governance screens: a computerised system with its periodic review approved by QA, an
ALCOA+ assessment sent as nine scores, an audit trail review signed with its deviation; an AI model registered
for GMP use, validated and approved with a signature; and a file import showing its SHA-256 and rejected
rows. Against an in-memory stand-in API."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from urllib.parse import urlparse

import settled  # noqa: F401  (reads wait until the page is at rest)
from playwright.sync_api import Route, sync_playwright

sys.path.insert(0, str(Path(__file__).parent))
from test_foundation_ui import BASE, serve_static  # noqa: E402

results: list[tuple[str, bool, str]] = []
PW = "harbour-mango-violet-38"
USERS = {"lead": ("u1", "Validation Lead One", ["analytics.read", "system.manage", "di.review", "ai.manage", "integration.import"]),
         "qa": ("u2", "QA Governance One", ["analytics.read", "gov.approve"])}


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))


class Api:
    def __init__(self):
        self.user = "lead"
        self.recs: dict[str, dict] = {}
        self.kids: dict[str, list] = {"reviews": [], "at_reviews": [], "alcoa": [], "monitoring": [], "rejected": []}
        self.sigs: dict[str, list] = {}
        self.calls: list[tuple[str, dict]] = []
        self.missing_header: list[str] = []

    def handle(self, route: Route):
        req = route.request
        path, method = urlparse(req.url).path, req.method
        body = json.loads(req.post_data) if req.post_data else {}
        if method != "GET" and req.headers.get("x-ardva-client") != "web":
            self.missing_header.append(path)
        uid, name, perms = USERS[self.user]

        def reply(status, data=None):
            route.fulfill(status=status, content_type="application/json", body="" if data is None else json.dumps(data))

        def error(status, code, message, field=None):
            reply(status, {"error": {"code": code, "message": message, "details": {"fields": {field: message}} if field else {}}})

        if method != "GET":
            self.calls.append((path, body))
        parts = path.split("/")
        if path == "/api/v1/auth/me":
            return reply(200, {"stage": "done", "user": {"id": uid, "username": self.user, "full_name": name},
                               "tenant": {"id": "t1", "code": "ALPHA", "name": "Demo Company Alpha", "hosting": "cloud",
                                          "industry": "pharma", "time_zone": "Africa/Nairobi", "is_demo": True},
                               "permissions": perms, "modules": [{"code": "analytics", "name": "Data analytics", "sort": 6}],
                               "session_idle_minutes": 15, "signature_needs_code": False})
        if path == "/api/v1/tasks":
            t = {}
            if "gov.approve" in perms:
                t["governance_to_approve"] = [{"id": "systems1", "child_id": r["id"], "number": "LIMS", "name": "Laboratory system",
                                               "what": "periodic review", "by_name": "Validation Lead One"}
                                              for r in self.kids["reviews"] if r["status"] == "recorded"]
            return reply(200, {"documents_to_sign": [], "drafts": [], "templates_to_approve": [], "entries_to_verify": [],
                               "copies_to_retrieve": [], "training": [], **t, "total": sum(len(v) for v in t.values())})
        if path == "/api/v1/people-directory":
            return reply(200, [{"id": u, "full_name": n, "job_title": None} for (u, n, _) in USERS.values()])
        if path in ("/api/v1/departments", "/api/v1/quality/suppliers"):
            return reply(200, [])
        if len(parts) >= 5 and parts[3] == "governance":
            kind = parts[4]
            if len(parts) == 5 and method == "GET":
                return reply(200, [self.recs[kind]] if kind in self.recs else [])
            if len(parts) == 5:
                rec = {"id": f"{kind}1", "row_version": 1, **body}
                if kind == "systems":
                    rec.update(number=body["code"].upper(), status="active", owner_name="Validation Lead One", next_review="2027-01-15", review_overdue=False)
                elif kind == "models":
                    rec.update(number=f"{body['code']} v{body['version']}", status="draft", owner_id=uid, owner_name=name, validation_ref=None)
                elif kind == "imports":
                    rec.update(number="IMP-2026-0001", status="done", sha256="ab" * 32, rows_total=3, rows_imported=2, rows_rejected=1,
                               imported_by_name=name, imported_at="2026-12-30T09:00:00Z")
                    self.kids["rejected"] = [{"line": 4, "reason": "No monitoring point in use has this code.", "row": {"point": "NOPE"}}]
                self.recs[kind] = rec
                return reply(201, {"id": rec["id"], "number": rec["number"]})
            rec = self.recs[kind]
            if len(parts) == 6:
                ch = {"systems": {k: self.kids[k] for k in ("reviews", "at_reviews", "alcoa")}, "models": {"monitoring": self.kids["monitoring"]},
                      "imports": {"rejected": self.kids["rejected"]}}.get(kind, {})
                return reply(200, {"record": rec, "children": ch, "capas": [], "signatures": self.sigs.get(kind, [])})
            action = parts[6]
            if "signature" in body:
                if body["signature"]["password"] != PW:
                    return error(401, "signature_failed", "The password is not correct. Nothing was signed.")
                self.sigs.setdefault(kind, []).append({"id": f"s{len(self.calls)}", "meaning": "reviewed" if action == "record_at_review" else "approved",
                                                       "signer_name": name, "signed_at": "2026-12-30T10:00:00Z", "reason": None})
            rec["row_version"] += 1
            if action == "add_review":
                self.kids["reviews"].append({"id": "rv1", "status": "recorded", "reviewed_by": uid, "reviewed_by_name": name, **body, "row_version": 1})
            elif action == "approve_review":
                self.kids["reviews"][0].update(status="approved", approved_by_name=name)
            elif action == "add_alcoa":
                self.kids["alcoa"].append({"id": "al1", "status": "recorded", "assessed_by": uid, **body, "row_version": 1})
            elif action == "plan_at_review":
                self.kids["at_reviews"].append({"id": "at1", "status": "due", **body, "overdue": False, "row_version": 1})
            elif action == "record_at_review":
                if body["outcome"] == "issues_found" and not body.get("deviation_ref"):
                    return error(422, "deviation_needed", "Issues found are a deviation: give its number.", "deviation_ref")
                self.kids["at_reviews"][0].update(status="done", reviewed_by_name=name, **{k: v for k, v in body.items() if k != "signature"})
            elif action == "validation":
                rec.update(validation_ref=body["validation_ref"], validated_on=body["validated_on"])
            elif action == "approve":
                if rec["gmp_use"] and not rec.get("validation_ref"):
                    return error(409, "validation_needed", "A model in a GMP use is validated first.")
                rec.update(status="in_use", approved_by_name=name)
            return reply(200, {"row_version": rec["row_version"]})
        return error(404, "not_found", f"no stand-in for {method} {path}")


def run(viewport, label, shots: Path):
    api = Api()
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport=viewport)
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: m.type == "error" and "Failed to load resource" not in m.text and errors.append(m.text))
        page.route(f"{BASE}/api/**", api.handle)
        page.route(f"{BASE}/**", lambda r: serve_static(r) if "/api/" not in r.request.url else r.fallback())

        def as_user(u, where):
            api.user = u
            page.goto(f"{BASE}{where}")

        def fill(scope, pairs):
            for lab, val in pairs:
                el = scope.get_by_label(lab, exact=True)
                if el.evaluate("e => e.tagName") == "SELECT":
                    el.select_option(val)
                else:
                    el.fill(val)

        def dialog_fill(pairs, button="Save"):
            dlg = page.get_by_role("dialog")
            fill(dlg, pairs)
            dlg.get_by_role("button", name=button).click()

        def sign():
            dlg = page.get_by_role("dialog")
            dlg.get_by_label("Password").fill(PW)
            dlg.get_by_role("button", name="Sign").click()

        as_user("lead", "/modules/analytics/systems")
        page.get_by_role("button", name="Register a system").click()
        dlg = page.get_by_role("dialog")
        fill(dlg, [("Code", "lims"), ("Name", "Laboratory system"), ("GAMP category", "4"), ("System owner", "u1")])
        check(f"{label}: the audit trail interval is asked only for a GxP system", dlg.get_by_label("Audit trail review every (months)").count() == 0)
        fill(dlg, [("GxP system (holds or controls GMP data)", "yes"), ("Validated on (optional)", "2025-11-01")])
        dlg.get_by_role("button", name="Save").click()
        page.get_by_role("heading", name="LIMS Laboratory system").wait_for()
        sent = next(b for pth, b in api.calls if pth == "/api/v1/governance/systems")
        check(f"{label}: the category is sent as a number and GxP as yes/no", sent["gamp_category"] == 4 and sent["gxp"] is True
              and sent["at_review_months"] == "3", str(sent))
        page.get_by_role("button", name="Record a periodic review").click()
        dialog_fill([("Outcome", "remains_validated"), ("What was reviewed (changes, incidents, access, backups, audit trail)", "Changes, incidents, access and backups reviewed")])
        page.get_by_text("Periodic review recorded; QA approves it.").wait_for()
        check(f"{label}: the reviewer does not approve their review", page.get_by_role("button", name="Approve").count() == 0)
        page.get_by_role("button", name="Record an ALCOA+ assessment").click()
        dlg = page.get_by_role("dialog")
        fill(dlg, [("Contemporaneous", "partly"), ("Actions for what is not fully met (optional)", "Bench timers synchronised to the server clock")])
        dlg.get_by_role("button", name="Save").click()
        page.get_by_text("ALCOA+ assessment recorded; QA approves it.").wait_for()
        sent = api.calls[-1][1]
        check(f"{label}: the nine ALCOA+ scores are sent together", len(sent["scores"]) == 9 and sent["scores"]["contemporaneous"] == "partly"
              and "score_legible" not in sent, str(sent)[:200])
        page.get_by_role("button", name="Plan an audit trail review").click()
        dialog_fill([("Entries from", "2026-09-01"), ("Entries to", "2026-11-30")])
        page.get_by_text("Audit trail review planned.").wait_for()
        page.get_by_role("button", name="Record the review").click()
        fill(page.get_by_role("dialog"), [("Outcome", "issues_found"), ("What was reviewed and found", "A shared login on one bench")])
        check(f"{label}: issues found need their deviation", page.get_by_role("dialog").get_by_role("button", name="Sign").is_disabled())
        dialog_fill([("Deviation number", "DEV-2026-0060")], "Sign")
        sign()
        page.get_by_text("Audit trail review recorded.").wait_for()
        as_user("qa", "/")
        page.get_by_role("link", name="Approve the periodic review of LIMS Laboratory system by Validation Lead One").click()
        page.get_by_role("button", name="Approve").first.click()
        sign()
        page.get_by_text("Periodic review approved.").wait_for()
        page.screenshot(path=str(shots / f"{label}-system.png"), full_page=True)

        # ---- AI register
        as_user("lead", "/modules/analytics/models")
        page.get_by_role("button", name="Register a model").click()
        dialog_fill([("Code", "OCR"), ("Version", "1.0"), ("Name", "Page reader"), ("Intended use", "Reads handwritten logbook pages for transcription"),
                     ("Used in a GMP decision", "yes"), ("Learns in use (not fixed)", "no"), ("A person reviews every output", "yes"),
                     ("Performance measure", "field accuracy"), ("Acceptance threshold", "0.95")])
        page.get_by_role("heading", name="OCR v1.0 Page reader").wait_for()
        page.get_by_role("button", name="Record the validation").click()
        dialog_fill([("Validation report", "VR-OCR-1.0")])
        page.get_by_text("Validation recorded.").wait_for()
        check(f"{label}: the owner does not approve their model", page.get_by_role("button", name="Approve for use").count() == 0)
        as_user("qa", "/governance/models/models1")
        page.get_by_role("button", name="Approve for use").click()
        sign()
        page.get_by_text("Model approved for use.").wait_for()

        # ---- import
        as_user("lead", "/modules/analytics/imports")
        page.get_by_role("button", name="Import a file").click()
        dialog_fill([("From", "bms_alarms"), ("File name", "alarms.csv"),
                     ("File contents (CSV)", "timestamp,point,value\n2026-12-30T08:00:00+03:00,R1-T,26.1\n2026-12-30T09:00:00+03:00,R1-T,24.5\n2026-12-30T09:00:00+03:00,NOPE,20")])
        page.get_by_role("heading", name="IMP-2026-0001 alarms.csv").wait_for()
        check(f"{label}: the import shows its SHA-256 and rejected rows", page.get_by_text("ab" * 32).count() == 1
              and page.get_by_text("No monitoring point in use has this code.").count() == 1)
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
