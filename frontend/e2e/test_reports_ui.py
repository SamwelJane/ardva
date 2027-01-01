"""Browser test of numbered reports: prepare RPT-512 for a month, see the figures it holds and the PDF/A link,
then three people sign it in order (prepared, reviewed, approved); each sees only their own step. Against an
in-memory stand-in API."""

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
USERS = {"author": ("u1", "Report Author One", ["analytics.read", "report.prepare"]),
         "reviewer": ("u2", "Report Reviewer One", ["analytics.read", "report.review"]),
         "approver": ("u3", "Report Approver One", ["analytics.read", "report.approve"])}
MEANING = {"prepare": "authored", "review": "reviewed", "approve": "approved"}
NEXT = {"prepare": ("prepared", "prepared_by"), "review": ("reviewed", "reviewed_by"), "approve": ("approved", "approved_by")}


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))


class Api:
    def __init__(self):
        self.user = "author"
        self.rec: dict | None = None
        self.sigs: list[dict] = []
        self.calls: list[tuple[str, dict]] = []

    def handle(self, route: Route):
        req = route.request
        path, method = urlparse(req.url).path, req.method
        body = json.loads(req.post_data) if req.post_data else {}
        uid, name, perms = USERS[self.user]

        def reply(status, data=None):
            route.fulfill(status=status, content_type="application/json", body="" if data is None else json.dumps(data))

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
            return reply(200, {"total": 0})
        if path in ("/api/v1/people-directory", "/api/v1/departments", "/api/v1/quality/suppliers"):
            return reply(200, [])
        if path == "/api/v1/reports/reports" and method == "GET":
            return reply(200, [self.rec] if self.rec else [])
        if path == "/api/v1/reports/reports":
            pts = lambda v, n, d, st: [{"month": "2026-11", "value": v, "numerator": n, "denominator": d, "state": st, "state_note": None}]  # noqa: E731
            self.rec = {"id": "r1", "number": f"RPT-512-{body['to_month']}-R1", "code": body["code"], "title": "Monthly QMS performance report",
                        "period_start": "2026-11-01", "period_end": "2026-11-30", "revision": 1, "status": "draft", "created_by": "u1",
                        "created_by_name": "Report Author One", "created_at": "2026-12-30T08:00:00Z", "content_sha256": "c0" * 32,
                        "prepared_by": None, "reviewed_by": None, "review_note": None, "withdrawn_reason": None, "row_version": 1,
                        "content": {"months": ["2026-11"], "scorecard": [{"area": "Quality", "met": 7, "not_met": 2, "nothing_due": 1}],
                                    "kpis": [{"id": "KPI-19", "name": "On-time deviation closure", "unit": "%", "not_measured": None, "points": pts(95, 19, 20, "met")},
                                             {"id": "KPI-46", "name": "Process deviation frequency", "unit": "events", "not_measured": None, "points": pts(5, None, None, "not_met")}]}}
            return reply(201, {"id": "r1", "number": self.rec["number"]})
        if len(parts) == 6 and parts[4] == "reports":
            return reply(200, {"record": self.rec, "children": {}, "capas": [], "signatures": self.sigs})
        if len(parts) == 7 and parts[4] == "reports":
            action = parts[6]
            if action in MEANING:
                if body["signature"]["password"] != PW:
                    return reply(401, {"error": {"code": "signature_failed", "message": "The password is not correct. Nothing was signed.", "details": {}}})
                self.sigs.append({"id": f"s{len(self.sigs)}", "meaning": MEANING[action], "signer_name": name, "signed_at": "2026-12-30T10:00:00Z",
                                  "reason": body.get("note")})
                status, who = NEXT[action]
                self.rec.update(status=status, **{who: uid}, row_version=self.rec["row_version"] + 1)
                if action == "review":
                    self.rec["review_note"] = body.get("note")
            return reply(200, {"row_version": self.rec["row_version"]})
        return reply(404, {"error": {"code": "not_found", "message": f"no stand-in for {method} {path}", "details": {}}})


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

        def sign():
            dlg = page.get_by_role("dialog")
            dlg.get_by_label("Password").fill(PW)
            dlg.get_by_role("button", name="Sign").click()

        as_user("author", "/modules/analytics/reports")
        page.get_by_role("button", name="Prepare a report").click()
        dlg = page.get_by_role("dialog")
        check(f"{label}: the from month is asked only for the management review pack", dlg.get_by_label("From month (YYYY-MM)", exact=True).count() == 0)
        dlg.get_by_label("Report", exact=True).select_option("RPT-515")
        check(f"{label}: the management review pack asks for its first month", dlg.get_by_label("From month (YYYY-MM)", exact=True).count() == 1)
        dlg.get_by_label("Report", exact=True).select_option("RPT-512")
        dlg.get_by_label("Month (YYYY-MM)", exact=True).fill("2026-11")
        dlg.get_by_role("button", name="Save").click()
        page.get_by_role("heading", name="RPT-512-2026-11-R1 Monthly QMS performance report").wait_for()
        check(f"{label}: only the code and month are sent", api.calls[-1][1] == {"code": "RPT-512", "to_month": "2026-11", "from_month": None}, str(api.calls[-1]))
        kp = page.locator("table.report-kpis").inner_text()
        check(f"{label}: the report shows the figures it holds", "On-time deviation closure" in kp and "KPI-" not in kp and "95%" in kp and "19 of 20" in kp and "Not met" in kp, kp)
        check(f"{label}: the PDF/A is drawn from the saved report", page.get_by_role("link", name="Download PDF/A").get_attribute("href") == "/api/v1/reports/reports/r1/pdf")
        check(f"{label}: the author cannot review", page.get_by_role("button", name="Review", exact=True).count() == 0)
        page.get_by_role("button", name="Sign as prepared").click()
        sign()
        page.get_by_text("Signed as prepared; a reviewer checks it next.").wait_for()
        as_user("reviewer", "/governance/reports/r1")
        page.get_by_role("button", name="Review", exact=True).click()
        dlg = page.get_by_role("dialog")
        dlg.get_by_label("Review note (optional)").fill("Figures checked against the dashboards")
        dlg.get_by_role("button", name="Sign").click()
        sign()
        page.get_by_text("Reviewed; a third person approves it.").wait_for()
        check(f"{label}: the reviewer cannot approve", page.get_by_role("button", name="Approve", exact=True).count() == 0)
        as_user("approver", "/governance/reports/r1")
        page.get_by_role("button", name="Approve", exact=True).click()
        sign()
        page.get_by_text("Report approved.").wait_for()
        body = page.locator("main").inner_text()
        check(f"{label}: the report is approved with three signatures in order", "approved" in body and body.find("Prepared") < body.find("Reviewed") < body.rfind("Approved")
              and [m["meaning"] for m in api.sigs] == ["authored", "reviewed", "approved"], body[:400])
        check(f"{label}: the review note is kept", "Figures checked against the dashboards" in body)
        page.screenshot(path=str(shots / f"{label}-report.png"), full_page=True)
        as_user("author", "/modules/analytics/reports")
        page.get_by_role("link", name="RPT-512-2026-11-R1").wait_for()
        check(f"{label}: the list shows the report and its state", "approved" in page.locator("main").inner_text())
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
