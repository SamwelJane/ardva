"""Browser test of the integrations page: make an API key (shown once, then only its prefix), add a webhook
(HTTPS only; its signing secret shown once), add an SMS rule, see what was sent, revoke a key with a reason.
Against an in-memory stand-in API."""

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
USERS = {"ops": ("u1", "Integration Operator One", ["analytics.read", "integration.manage", "users.read"])}
KEY = "ak_abcdefghij_" + "s" * 43


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))


class Api:
    def __init__(self):
        self.user = "ops"
        self.keys: list[dict] = []
        self.hooks: list[dict] = []
        self.rules: list[dict] = []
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
        if path == "/api/v1/auth/me":
            return reply(200, {"stage": "done", "user": {"id": uid, "username": self.user, "full_name": name},
                               "tenant": {"id": "t1", "code": "ALPHA", "name": "Demo Company Alpha", "hosting": "cloud",
                                          "industry": "pharma", "time_zone": "Africa/Nairobi", "is_demo": True},
                               "permissions": perms, "modules": [{"code": "analytics", "name": "Data analytics", "sort": 6}],
                               "session_idle_minutes": 15, "signature_needs_code": False})
        if path == "/api/v1/tasks":
            return reply(200, {"total": 0})
        if path == "/api/v1/roles":
            return reply(200, [{"id": "r1", "code": "qa_officer", "name": "QA officer"}])
        if path == "/api/v1/integrations/keys" and method == "GET":
            return reply(200, self.keys)
        if path == "/api/v1/integrations/keys":
            self.keys.append({"id": "k1", "name": body["name"], "prefix": "abcdefghij", "scopes": body["scopes"], "expires_on": body["expires_on"],
                              "usable": True, "revoked_at": None, "revoke_reason": None, "last_used_at": None, "calls_30_days": 0,
                              "row_version": 1, "created_by_name": name})
            return reply(201, {"id": "k1", "key": KEY})
        if path == "/api/v1/integrations/keys/k1/revoke":
            self.keys[0].update(usable=False, revoked_at="2026-12-30T10:00:00Z", revoke_reason=body["reason"])
            return reply(200, {"row_version": 2})
        if path == "/api/v1/integrations/webhooks" and method == "GET":
            return reply(200, self.hooks)
        if path == "/api/v1/integrations/webhooks":
            if not body["url"].startswith("https://"):
                return reply(422, {"error": {"code": "bad_url", "message": "Webhooks go to an HTTPS address.", "details": {}}})
            self.hooks.append({"id": "h1", "name": body["name"], "url": body["url"], "events": body["events"], "active": True, "pending": 0, "dead": 0, "row_version": 1})
            return reply(201, {"id": "h1", "secret": "f" * 64})
        if path == "/api/v1/integrations/webhooks/h1/test":
            self.hooks[0]["pending"] += 1
            return reply(200, {"outbox_id": "o9"})
        if path == "/api/v1/integrations/rules" and method == "GET":
            return reply(200, self.rules)
        if path == "/api/v1/integrations/rules":
            self.rules.append({"id": "n1", "event": body["event"], "channel": body["channel"], "role_code": body["role_code"], "role_name": "QA officer",
                               "active": True, "row_version": 1})
            return reply(201, {"id": "n1"})
        if path == "/api/v1/integrations/outbox":
            return reply(200, [{"id": "o1", "channel": "sms", "target": "+254700000002", "event": "deviation.critical", "status": "pending", "attempts": 2,
                                "last_error": "RuntimeError: gateway down", "created_at": "2026-12-30T09:00:00Z"},
                               {"id": "o2", "channel": "webhook", "target": "Client ERP", "event": "deviation.closed", "status": "sent", "attempts": 1,
                                "last_error": None, "created_at": "2026-12-30T08:00:00Z"}])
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
        page.goto(f"{BASE}/modules/analytics/integrations")
        page.get_by_role("heading", name="Integrations").wait_for()
        page.get_by_role("button", name="Make a key").click()
        dlg = page.get_by_role("dialog")
        dlg.get_by_label("Name", exact=True).fill("Client BI")
        check(f"{label}: a key needs what it may read and a reason", dlg.get_by_role("button", name="Save").is_disabled())
        dlg.get_by_label("KPIs").check()
        dlg.get_by_label("Reason", exact=True).fill("Client dashboard")
        dlg.get_by_role("button", name="Save").click()
        page.get_by_text("API key, shown once:").wait_for()
        sent = api.calls[-1][1]
        check(f"{label}: the key's scopes, expiry and reason are sent", sent["scopes"] == ["kpis.read"] and sent["reason"] == "Client dashboard"
              and len(sent["expires_on"]) == 10, str(sent))
        check(f"{label}: the key is shown once in full", page.locator("code.one-time").text_content() == KEY)
        page.get_by_role("button", name="I have copied it").click()
        check(f"{label}: afterwards only its prefix shows", KEY not in page.locator("main").inner_text() and "ak_abcdefghij_…" in page.locator("table.api-keys").inner_text())
        page.get_by_role("button", name="Add a webhook").click()
        dlg = page.get_by_role("dialog")
        dlg.get_by_label("Name", exact=True).fill("Client ERP")
        dlg.get_by_label("Address (https://)").fill("http://erp.example/hook")
        dlg.get_by_label("Deviation closed").check()
        dlg.get_by_label("Reason", exact=True).fill("Client asked")
        check(f"{label}: a webhook address must be HTTPS", dlg.get_by_role("button", name="Save").is_disabled())
        dlg.get_by_label("Address (https://)").fill("https://erp.example/hook")
        dlg.get_by_role("button", name="Save").click()
        page.get_by_text("Signing secret, shown once:").wait_for()
        page.get_by_role("button", name="I have copied it").click()
        page.get_by_role("button", name="Send a test").click()
        page.get_by_text("Test message queued for Client ERP.").wait_for()
        page.get_by_role("button", name="Add a rule").click()
        dlg = page.get_by_role("dialog")
        dlg.get_by_label("Channel").select_option("sms")
        dlg.get_by_label("To the people holding").select_option("qa_officer")
        dlg.get_by_label("Reason", exact=True).fill("QA hears of critical deviations at once")
        dlg.get_by_role("button", name="Save").click()
        page.get_by_text("Notification rule added.").wait_for()
        check(f"{label}: the rule reads as a sentence", "Deviation classified critical → SMS to QA officer" in page.locator("main").inner_text())
        out = page.locator("table.outbox").inner_text()
        check(f"{label}: what was sent and what waits, with the reason", "SMS +254700000002" in out and "2 tries: RuntimeError: gateway down" in out and "sent" in out, out)
        page.screenshot(path=str(shots / f"{label}-integrations.png"), full_page=True)
        page.get_by_role("button", name="Revoke").click()
        page.get_by_role("dialog").get_by_label("Reason").fill("Contract ended")
        page.get_by_role("dialog").get_by_role("button", name="Revoke").click()
        page.get_by_text("Key revoked.").wait_for()
        check(f"{label}: a revoked key shows why", "revoked: Contract ended" in page.locator("table.api-keys").inner_text())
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
