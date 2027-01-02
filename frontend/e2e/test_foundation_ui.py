"""Browser test of the built frontend (dist/) against a stand-in API that keeps
its state in memory and follows the backend's contract (stages, error bodies,
the X-Ardva-Client header). The real API is covered by backend/tests.

Run: python3 e2e/test_foundation_ui.py   (after the build)
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import settled  # noqa: F401  (reads wait until the page is at rest)
from playwright.sync_api import Route, sync_playwright

DIST = Path(__file__).resolve().parents[1] / "dist"
BASE = "http://ardva.test"
results: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    results.append((name, bool(ok), detail))


class FakeApi:
    def __init__(self) -> None:
        self.signed_in = False
        self.stage = "mfa_enrol"
        self.modules = [
            {"code": c, "name": n, "description": d, "sort": i + 1, "enabled": False, "row_version": 1, "updated_at": "2027-01-04T08:00:00Z"}
            for i, (c, n, d) in enumerate([
                ("documents", "Document management", "SOPs, records and e-logbooks"),
                ("quality", "Quality management", "Deviations, CAPA, change control"),
                ("warehouse", "Warehouse, materials and sales", "Materials and stock"),
                ("production", "Production and QC laboratory", "Batch records and QC"),
                ("engineering", "Facility and engineering", "Assets and calibration"),
                ("analytics", "Data analytics", "Dashboards and KPIs"),
                ("training", "Training and personnel", "Training records"),
            ])]
        self.users = [{"id": "u1", "username": "admin.alpha", "full_name": "Alpha Administrator", "email": None,
                       "job_title": None, "department_id": None, "department_name": None, "status": "active",
                       "mfa_enabled": True, "must_change_password": False, "last_sign_in_at": "2027-01-04T08:00:00Z",
                       "row_version": 3, "roles": [{"id": "a1", "role_id": "r1", "role_code": "company_admin",
                                                    "role_name": "Company administrator", "department_id": None,
                                                    "valid_from": "2027-01-04", "valid_to": None}]}]
        self.audit = [{"id": 1, "occurred_at": "2027-01-04T08:00:00Z", "user_id": None, "actor": "Ardva platform: Ops Person",
                       "action": "INSERT", "table_name": "core.app_user", "record_id": "u1",
                       "changes": {"username": {"new": "admin.alpha"}}, "reason": "Company provisioned", "signature_id": None}]
        self.missing_header: list[str] = []
        self.wrong_signatures = 0
        self.changed: list[dict] = []

    def me(self) -> dict:
        return {"stage": self.stage, "user": {"id": "u1", "username": "admin.alpha", "full_name": "Alpha Administrator"},
                "tenant": {"id": "t1", "code": "ALPHA", "name": "Demo Company Alpha", "hosting": "cloud", "industry": "pharma",
                           "time_zone": "Africa/Nairobi", "is_demo": True},
                "permissions": ["users.read", "users.manage", "roles.manage", "departments.manage", "settings.manage",
                                "modules.manage", "numbering.manage", "audit.read", "signatures.read", "support.grant"],
                "modules": [{"code": m["code"], "name": m["name"], "sort": m["sort"]} for m in self.modules if m["enabled"]]
                if self.stage == "done" else [],
                "session_idle_minutes": 15, "signature_needs_code": False}

    def handle(self, route: Route) -> None:
        req = route.request
        url = urlparse(req.url)
        path, method = url.path, req.method
        body = json.loads(req.post_data) if req.post_data else {}
        if method != "GET" and req.headers.get("x-ardva-client") != "web":
            self.missing_header.append(path)

        def reply(status: int, data=None):
            route.fulfill(status=status, content_type="application/json", body="" if data is None else json.dumps(data))

        def error(status: int, code: str, message: str, details=None):
            reply(status, {"error": {"code": code, "message": message, "details": details or {}}})

        if path == "/api/v1/auth/me":
            return reply(200, self.me()) if self.signed_in else error(401, "not_authenticated", "Sign in to continue.")
        if path == "/api/v1/auth/sign-in":
            if body.get("password") != "temporary-1234":
                return error(401, "sign_in_failed", "The company code, user name or password is not correct.")
            self.signed_in = True
            return reply(200, {"stage": self.stage})
        if path == "/api/v1/auth/mfa/enrol/start":
            return reply(200, {"secret": "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP", "uri": "otpauth://totp/Ardva%20Solutions:admin.alpha?secret=JBSWY3DP"})
        if path == "/api/v1/auth/mfa/enrol/confirm":
            if body.get("code") != "123456":
                return error(401, "mfa_failed", "The code is not correct. Check the time on your phone and try again.")
            self.stage = "change_password"
            return reply(200, {"stage": self.stage})
        if path == "/api/v1/auth/password":
            if len(body.get("new_password", "")) < 12:
                return error(422, "password_rules", "The new password does not meet the rules.",
                             {"problems": [{"code": "too_short", "message": "Use at least 12 characters."}]})
            self.stage = "done"
            return reply(200, {"stage": "done"})
        if path == "/api/v1/auth/sign-out":
            self.signed_in = False
            return reply(204)
        if path == "/api/v1/modules" and method == "GET":
            return reply(200, self.modules)
        if path.startswith("/api/v1/modules/") and method == "PUT":
            code = path.rsplit("/", 1)[1]
            m = next(x for x in self.modules if x["code"] == code)
            if body["signature"]["password"] != "copper-river-lantern-74":
                self.wrong_signatures += 1
                return error(401, "signature_failed", "The password or code is not correct. Nothing was signed.")
            m["enabled"] = body["enabled"]
            m["row_version"] += 1
            self.audit.insert(0, {"id": len(self.audit) + 1, "occurred_at": "2027-01-04T09:00:00Z", "user_id": "u1",
                                  "actor": "admin.alpha (Alpha Administrator)", "action": "UPDATE",
                                  "table_name": "core.tenant_module", "record_id": code,
                                  "changes": {"enabled": {"old": False, "new": True}}, "reason": body["reason"],
                                  "signature_id": "s1"})
            return reply(200, {"code": code, "enabled": m["enabled"], "row_version": m["row_version"]})
        if path == "/api/v1/users" and method == "GET":
            q = parse_qs(url.query).get("search", [""])[0].lower()
            return reply(200, [u for u in self.users if q in u["full_name"].lower() or q in u["username"]])
        if path == "/api/v1/users" and method == "POST":
            self.users.append({**self.users[0], "id": f"u{len(self.users) + 1}", "username": body["username"],
                               "full_name": body["full_name"], "mfa_enabled": False, "last_sign_in_at": None,
                               "roles": [], "row_version": 1})
            return reply(201, {"id": "u2", "temporary_password": "abcd-efgh-jkmn-pqrs"})
        if method == "PATCH" and path.startswith(("/api/v1/users/", "/api/v1/roles/")):
            self.changed.append(body)
            for u in self.users:
                if path == f"/api/v1/users/{u['id']}":
                    u.update(full_name=body["full_name"], row_version=u["row_version"] + 1)
            return reply(200, {"row_version": body["row_version"] + 1})
        if path == "/api/v1/users/u2/status":
            self.users[1]["status"] = body["status"]
            return reply(200, {"row_version": body["row_version"] + 1})
        if path == "/api/v1/permissions":
            return reply(200, [{"code": "audit.read", "description": "Read the audit trail"}])
        if path in ("/api/v1/departments", "/api/v1/sites"):
            return reply(200, [])
        if path == "/api/v1/roles":
            return reply(200, [{"id": "r1", "code": "company_admin", "name": "Company administrator", "description": "",
                                "permissions": ["users.manage"], "is_system": True, "active": True, "row_version": 1, "holders": 1},
                               {"id": "r2", "code": "auditor", "name": "Auditor (read only)", "description": "",
                                "permissions": ["audit.read"], "is_system": True, "active": True, "row_version": 1, "holders": 0}])
        if path == "/api/v1/audit":
            return reply(200, self.audit)
        return error(404, "not_found", f"no stand-in for {method} {path}")


def serve_static(route: Route) -> None:
    path = urlparse(route.request.url).path
    file = DIST / path.lstrip("/")
    if path.startswith("/assets/") and file.is_file():
        kind = "text/css" if path.endswith(".css") else "image/svg+xml" if path.endswith(".svg") else "application/javascript"
        route.fulfill(status=200, body=file.read_bytes(), content_type=kind)
    else:
        route.fulfill(status=200, body=(DIST / "index.html").read_bytes(), content_type="text/html")


def run(viewport: dict, label: str, shots: Path) -> None:
    api = FakeApi()
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport=viewport)
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: m.type == "error" and "401" not in m.text and "404" not in m.text
                and errors.append(m.text))
        page.route(f"{BASE}/api/**", api.handle)
        page.route(f"{BASE}/**", lambda r: serve_static(r) if "/api/" not in r.request.url else r.fallback())
        page.goto(f"{BASE}/")

        page.get_by_role("heading", name="Sign in").wait_for()
        check(f"{label}: sign-in page shown when signed out", True)
        page.get_by_label("Company code").fill("alpha")
        check(f"{label}: company code is upper-cased", page.get_by_label("Company code").input_value() == "ALPHA")
        page.get_by_label("User name").fill("admin.alpha")
        page.get_by_label("Password").fill("wrong")
        page.get_by_role("button", name="Sign in").click()
        page.get_by_text("The company code, user name or password is not correct.").wait_for()
        check(f"{label}: wrong password gives the generic message", True)
        check(f"{label}: password field is cleared after a failure", page.get_by_label("Password").input_value() == "")
        page.get_by_label("Password").fill("temporary-1234")
        page.get_by_role("button", name="Sign in").click()

        page.get_by_role("heading", name="Set up your authenticator").wait_for()
        check(f"{label}: set-up key shown in groups", "JBSW Y3DP" in page.locator(".secret").inner_text())
        page.get_by_label("Code").fill("000000")
        page.get_by_role("button", name="Confirm").click()
        page.get_by_text("The code is not correct").wait_for()
        page.get_by_label("Code").fill("123456")
        page.get_by_role("button", name="Confirm").click()

        page.get_by_role("heading", name="Choose a new password").wait_for()
        check(f"{label}: temporary password forces a change", True)
        page.get_by_label("Current password").fill("temporary-1234")
        page.get_by_label("New password", exact=True).fill("short")
        page.get_by_label("New password again").fill("shorter")
        check(f"{label}: mismatch is shown and blocks saving",
              page.get_by_text("The two passwords are different.").is_visible()
              and page.get_by_role("button", name="Save password").is_disabled())
        page.get_by_label("New password", exact=True).fill("copper-river-lantern-74")
        page.get_by_label("New password again").fill("copper-river-lantern-74")
        page.get_by_role("button", name="Save password").click()

        page.get_by_role("heading", name="Welcome, Alpha").wait_for()
        check(f"{label}: home shown after the last sign-in step", True)
        check(f"{label}: demo data is labelled", page.get_by_text("Demo data").first.is_visible() or label == "phone")
        shots.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(shots / f"{label}-home.png"), full_page=True)

        if label == "phone":
            page.get_by_role("button", name="Menu").click()
        nav = page.get_by_role("navigation", name="Main")
        check(f"{label}: no module group before any module is on", nav.get_by_role("button", name="Quality management").count() == 0)
        check(f"{label}: the foundation is not listed as a module", nav.get_by_text("Foundation").count() == 0)
        nav.get_by_role("button", name="Administration").click()
        nav.get_by_role("link", name="Module switches").click()
        page.get_by_role("heading", name="Module switches").wait_for()
        check(f"{label}: seven module switches listed", page.locator("tbody tr").count() == 7)
        page.locator("tr", has_text="Quality management").get_by_role("button", name="Switch on").click()
        dialog = page.get_by_role("dialog")
        dialog.get_by_text("Meaning of this signature").wait_for()
        check(f"{label}: signature dialog names the signer and meaning",
              "Alpha Administrator" in dialog.inner_text() and "Approved" in dialog.inner_text())
        check(f"{label}: Sign stays disabled until reason and password are given",
              dialog.get_by_role("button", name="Sign").is_disabled())
        dialog.get_by_label("Reason").fill("Quality module validated for go-live")
        dialog.get_by_label("Password").fill("not my password")
        dialog.get_by_role("button", name="Sign").click()
        dialog.get_by_text("Nothing was signed.").wait_for()
        check(f"{label}: wrong signature password is refused and cleared",
              dialog.get_by_label("Password").input_value() == "" and api.wrong_signatures == 1)
        dialog.get_by_label("Password").fill("copper-river-lantern-74")
        dialog.get_by_role("button", name="Sign").click()
        page.get_by_text("Quality management is now on. Your signature is recorded.").wait_for()
        check(f"{label}: module switched on after signing", True)
        if label == "phone":
            page.get_by_role("button", name="Menu").click()
        check(f"{label}: the module appears as its own group, Quality management",
              nav.get_by_role("button", name="Quality management").count() == 1
              and nav.get_by_role("button", name="Document management").count() == 0)
        page.screenshot(path=str(shots / f"{label}-modules.png"), full_page=True)

        if label == "phone" and not nav.is_visible():
            page.get_by_role("button", name="Menu").click()
        if nav.get_by_role("link", name="People").count() == 0 or not nav.get_by_role("link", name="People").is_visible():
            nav.get_by_role("button", name="Administration").click()
        nav.get_by_role("link", name="People").click()
        page.get_by_role("heading", name="People").wait_for()
        page.get_by_role("button", name="Add a person").click()
        d = page.get_by_role("dialog")
        d.get_by_label("Full name").fill("Jane Doe")
        d.get_by_label("User name").fill("Jane.Doe")
        check(f"{label}: user name is lower-cased", d.get_by_label("User name").input_value() == "jane.doe")
        d.get_by_role("button", name="Add person").click()
        page.get_by_text("Temporary password:").wait_for()
        check(f"{label}: temporary password shown once after adding", "abcd-efgh-jkmn-pqrs" in page.locator(".banner").inner_text())
        check(f"{label}: new person listed", page.get_by_role("button", name="Jane Doe").count() == 1)

        # Changing a person or a role: the first dialog makes way for the one that asks for the reason.
        page.get_by_role("button", name="Jane Doe").click()
        page.get_by_role("dialog").get_by_role("button", name="Edit details").click()
        d = page.get_by_role("dialog")
        d.get_by_label("Full name").fill("Jane Mary Doe")
        d.get_by_role("button", name="Cancel").click()
        page.get_by_role("dialog").get_by_role("button", name="Edit details").click()
        check(f"{label}: Cancel goes back to the person", page.get_by_role("dialog").get_by_label("Full name").is_visible())
        page.get_by_role("dialog").get_by_label("Full name").fill("Jane Mary Doe")
        page.get_by_role("dialog").get_by_label("Reason").fill("Name as in the passport")
        page.get_by_role("dialog").get_by_role("button", name="Save", exact=True).click()
        page.get_by_role("button", name="Jane Mary Doe").wait_for()
        check(f"{label}: a person's details are changed with a reason", api.changed[-1]["reason"] == "Name as in the passport", str(api.changed))
        page.get_by_role("button", name="Jane Mary Doe").click()
        page.get_by_role("dialog").get_by_role("button", name="Disable", exact=True).click()
        page.get_by_role("dialog").get_by_label("Reason").fill("Left the company")
        page.get_by_role("dialog").get_by_role("button", name="Save", exact=True).click()
        page.locator("tbody").get_by_text("disabled").wait_for()
        check(f"{label}: an account is disabled with a reason", api.users[1]["status"] == "disabled")
        page.get_by_role("button", name="Jane Mary Doe").click()
        page.keyboard.press("Escape")
        check(f"{label}: Escape closes a dialog", page.get_by_role("dialog").count() == 0)
        page.goto(f"{BASE}/admin/roles")
        page.get_by_role("button", name="Auditor (read only)").click()
        page.get_by_role("dialog").get_by_label("Description").fill("Inspectors")
        page.get_by_role("dialog").get_by_role("button", name="Continue").click()
        page.get_by_role("dialog").get_by_label("Reason").fill("Clearer description")
        page.get_by_role("dialog").get_by_role("button", name="Save", exact=True).click()
        page.get_by_role("dialog").wait_for(state="hidden")
        check(f"{label}: a role is changed with a reason", api.changed[-1].get("description") == "Inspectors"
              and api.changed[-1]["reason"] == "Clearer description", str(api.changed[-1]))

        if label == "phone":
            page.get_by_role("button", name="Menu").click()
        nav.get_by_role("button", name="Audit trail").click()
        nav.get_by_role("link", name="Audit trail").click()
        page.get_by_role("heading", name="Audit trail").wait_for()
        text = page.locator("table").inner_text()
        check(f"{label}: audit trail shows reason and old/new values",
              "Quality module validated for go-live" in text and "enabled" in text)
        page.screenshot(path=str(shots / f"{label}-audit.png"), full_page=True)

        page.get_by_role("button", name="Sign out").click() if label != "phone" else page.locator(".topbar .btn-ghost").click()
        page.get_by_role("heading", name="Sign in").wait_for()
        check(f"{label}: sign-out returns to the sign-in page", True)
        check(f"{label}: every state-changing request carried X-Ardva-Client", api.missing_header == [], str(api.missing_header))
        check(f"{label}: no script errors", errors == [], "; ".join(errors[:3]))
        browser.close()


if __name__ == "__main__":
    shots = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("e2e/screens")
    for vp, label in (({"width": 1366, "height": 860}, "desktop"), ({"width": 390, "height": 844}, "phone")):
        try:
            run(vp, label, shots)
        except Exception as exc:  # report and continue with the next size
            check(f"{label}: run finished", False, repr(exc)[:300])
    for name, ok, detail in results:
        print(("PASS " if ok else "FAIL ") + name + ("" if ok else f" :: {detail}"))
    failed = sum(1 for _, ok, _ in results if not ok)
    print(f"RESULT {len(results) - failed} passed, {failed} failed")
    sys.exit(1 if failed else 0)
