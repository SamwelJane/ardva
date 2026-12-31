"""Browser test of migration loads: paste a CSV of deviations, see the rejected row, rehearse and read the
reconciliation, QA approves with a signature (not the person who prepared it), then load. Against an in-memory
stand-in API."""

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
USERS = {"lead": ("u1", "Migration Lead One", ["analytics.read", "migration.run"]),
         "qa": ("u2", "QA Governance One", ["analytics.read", "migration.approve"])}
CSV = "number,title,reported_by\nLEG-1,Label roll mix-up,lead.one\nLEG-2,Unknown,someone.gone\n"


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))


class Api:
    def __init__(self):
        self.user = "lead"
        self.rec: dict | None = None
        self.sigs: list[dict] = []
        self.calls: list[tuple[str, dict]] = []

    def report(self, live):
        return {"table": "quality.deviation", "rows": 1, "rejected": 1, "before": 0, "after": 1 if live else 1, "loaded": 1, "live": live,
                "source_sha256": "ab" * 32, "loaded_sha256": "ab" * 32, "mismatches": [], "foreign_keys": [], "reconciled": True}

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
        if path == "/api/v1/migration/runs" and method == "GET":
            return reply(200, [self.rec] if self.rec else [])
        if path == "/api/v1/migration/runs":
            self.rec = {"id": "m1", "number": "MIG-2026-0001", "kind": body["kind"], "kind_title": "Deviations", "table_name": "quality.deviation",
                        "source_system": body["source_system"], "file_name": body["file_name"], "file_sha256": "f0" * 32, "rows_sha256": "e0" * 32,
                        "rows_count": 1, "rejected_count": 1, "demo": False, "status": "prepared", "created_by": "u1",
                        "created_by_name": "Migration Lead One", "created_at": "2026-12-30T08:00:00Z", "rehearsal": None, "load_report": None,
                        "approved_by_name": None, "row_version": 1}
            return reply(201, {"id": "m1", "number": "MIG-2026-0001"})
        if len(parts) == 6 and parts[4] == "runs":
            return reply(200, {"record": self.rec, "children": {"rejected": [{"line": 3, "reason": "No user 'someone.gone' in this company.", "row": {}}]},
                               "capas": [], "signatures": self.sigs})
        if len(parts) == 7 and parts[4] == "runs":
            action = parts[6]
            self.rec["row_version"] += 1
            if action == "rehearse":
                self.rec.update(status="rehearsed", rehearsal=self.report(False))
            elif action == "approve":
                if body["signature"]["password"] != PW:
                    return reply(401, {"error": {"code": "signature_failed", "message": "The password is not correct. Nothing was signed.", "details": {}}})
                self.sigs.append({"id": "s1", "meaning": "approved", "signer_name": name, "signed_at": "2026-12-30T10:00:00Z", "reason": None})
                self.rec.update(status="approved", approved_by_name=name)
            elif action == "load":
                self.rec.update(status="loaded", load_report=self.report(True))
            return reply(200, {"report": self.rec.get("load_report") or self.rec.get("rehearsal"), "row_version": self.rec["row_version"]})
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

        as_user("lead", "/modules/analytics/runs")
        page.get_by_role("button", name="Prepare a load").click()
        dlg = page.get_by_role("dialog")
        dlg.get_by_label("Record type", exact=True).select_option("deviations")
        dlg.get_by_label("Earlier system", exact=True).fill("Legacy QMS")
        dlg.get_by_label("File name", exact=True).fill("deviations.csv")
        dlg.get_by_label("File contents (CSV)", exact=True).fill(CSV)
        dlg.get_by_role("button", name="Save").click()
        page.get_by_role("heading", name="Deviations from Legacy QMS").wait_for()
        check(f"{label}: the file is sent as pasted", api.calls[-1][1]["content"].strip() == CSV.strip() and api.calls[-1][1]["kind"] == "deviations", repr(api.calls[-1][1]))
        check(f"{label}: the rejected row is listed with its reason", page.get_by_text("No user 'someone.gone' in this company.").count() == 1)
        check(f"{label}: nothing is loaded before a rehearsal", page.get_by_role("button", name="Load", exact=True).count() == 0
              and "Not run yet." in page.locator("main").inner_text())
        page.get_by_role("button", name="Rehearse").click()
        page.get_by_text("Rehearsed: the load was undone and the report kept.").wait_for()
        body = page.locator("main").inner_text()
        check(f"{label}: the rehearsal report shows counts, checksums and fields", "loaded, then undone" in body and "(same)" in body
              and "Fields that differ" in body, body[:500])
        check(f"{label}: the person who prepared it cannot approve", page.get_by_role("button", name="Approve for loading").count() == 0)
        as_user("qa", "/governance/runs/m1")
        page.get_by_role("button", name="Approve for loading").click()
        dlg = page.get_by_role("dialog")
        dlg.get_by_label("Password").fill(PW)
        dlg.get_by_role("button", name="Sign").click()
        page.get_by_text("Approved for loading.").wait_for()
        check(f"{label}: QA cannot run the load", page.get_by_role("button", name="Load", exact=True).count() == 0)
        as_user("lead", "/governance/runs/m1")
        page.get_by_role("button", name="Load", exact=True).click()
        page.get_by_text("Loaded and reconciled.").wait_for()
        check(f"{label}: the live load report is shown", page.get_by_role("heading", name="Live load").count() == 1
              and [c[0].rsplit("/", 1)[-1] for c in api.calls[1:]] == ["rehearse", "approve", "load"], str(api.calls))
        page.screenshot(path=str(shots / f"{label}-migration.png"), full_page=True)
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
