"""Browser test of single sign-on and the mobile number: the settings, linking one's own account, signing in with it,
the ways it can fail, unlinking, and entering a person's mobile number. The API and the company's directory are
stand-ins; the real API and the token checks are covered by backend/tests/test_sso.py.

Run: python3 e2e/test_sso_ui.py   (after the build)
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
DIRECTORY = "https://directory.example"
results: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    results.append((name, bool(ok), detail))


class FakeApi:
    def __init__(self) -> None:
        self.signed_in, self.linked, self.flow = True, False, ""
        self.settings = {"issuer": "", "client_id": "", "has_secret": False, "trust_mfa": False, "enabled": False,
                         "row_version": 0, "redirect_uri": f"{BASE}/sso/callback"}
        self.sent: list[tuple[str, str, dict]] = []
        self.missing_header: list[str] = []
        person = {"email": None, "job_title": None, "department_id": None, "department_name": None, "status": "active",
                  "mfa_enabled": True, "must_change_password": False, "last_sign_in_at": None, "row_version": 1, "roles": []}
        self.users = [{**person, "id": "u1", "username": "admin.alpha", "full_name": "Alpha Administrator", "mobile": None, "sso_linked": False},
                      {**person, "id": "u2", "username": "jane.doe", "full_name": "Jane Doe", "mobile": None, "sso_linked": True}]

    def handle(self, route: Route) -> None:
        req = route.request
        path, method = urlparse(req.url).path, req.method
        body = json.loads(req.post_data) if req.post_data else {}
        if method != "GET":
            self.sent.append((method, path, body))
            if req.headers.get("x-ardva-client") != "web":
                self.missing_header.append(path)

        def reply(status: int, data=None):
            route.fulfill(status=status, content_type="application/json", body="" if data is None else json.dumps(data))

        def error(status: int, code: str, message: str):
            reply(status, {"error": {"code": code, "message": message, "details": {}}})

        if path == "/api/v1/auth/me":
            if not self.signed_in:
                return error(401, "not_authenticated", "Sign in to continue.")
            return reply(200, {"stage": "done", "user": {"id": "u1", "username": "admin.alpha", "full_name": "Alpha Administrator"},
                               "tenant": {"id": "t1", "code": "ALPHA", "name": "Demo Company Alpha", "hosting": "cloud", "industry": "pharma",
                                          "time_zone": "Africa/Nairobi", "is_demo": True},
                               "permissions": ["users.read", "users.manage", "settings.manage"], "modules": [],
                               "session_idle_minutes": 15, "signature_needs_code": False})
        if path == "/api/v1/auth/sign-out":
            self.signed_in = False
            return reply(204)
        if path == "/api/v1/settings/sso":
            if method == "PUT":
                self.settings.update({k: body[k] for k in ("issuer", "client_id", "trust_mfa", "enabled")},
                                     has_secret=bool(body["client_secret"]) or self.settings["has_secret"],
                                     row_version=self.settings["row_version"] + 1)
            return reply(200, self.settings)
        if path == "/api/v1/auth/sso/link" and method == "GET":
            return reply(200, {"offered": self.settings["enabled"], "issuer": self.settings["issuer"] or None, "linked": self.linked,
                               "linked_at": "2027-01-04T09:00:00Z" if self.linked else None})
        if path == "/api/v1/auth/sso/link":
            if body["password"] != "copper-river-lantern-74":
                return error(422, "wrong_password", "Your password is not correct.")
            self.flow = "link"
            return reply(200, {"url": f"{DIRECTORY}/authorize?state=state-link"})
        if path == "/api/v1/auth/sso/start":
            if body["company_code"] != "ALPHA":
                return error(401, "sign_in_failed", "Your company has not set up this way of signing in.")
            self.flow = "sign-in"
            return reply(200, {"url": f"{DIRECTORY}/authorize?state=state-sign-in"})
        if path == "/api/v1/auth/sso/complete":
            flow, self.flow = self.flow, ""  # a code works once
            if not flow or body["state"] != f"state-{flow}":
                return error(401, "sign_in_failed", "Signing in with your company account did not work.")
            if flow == "link":
                self.linked = True
            self.signed_in = True
            return reply(200, {"stage": "done", "linked": flow == "link"})
        if path == "/api/v1/users":
            return reply(200, self.users)
        if path == "/api/v1/users/u2/mobile":
            if body["mobile"] and not body["mobile"].startswith("+"):
                return error(422, "invalid", "Write the number with the country code, e.g. +254700000000.")
            self.users[1]["mobile"] = body["mobile"]
            return reply(204)
        if path == "/api/v1/users/u2/sso/unlink":
            self.users[1]["sso_linked"] = False
            return reply(204)
        if path in ("/api/v1/departments", "/api/v1/sites", "/api/v1/roles", "/api/v1/tasks"):
            return reply(200, [])
        return error(404, "not_found", f"no stand-in for {method} {path}")

    def last(self, path: str) -> dict:
        return next(b for _, p, b in reversed(self.sent) if p == path)


def serve_static(route: Route) -> None:
    path = urlparse(route.request.url).path
    file = DIST / path.lstrip("/")
    if path.startswith("/assets/") and file.is_file():
        route.fulfill(status=200, body=file.read_bytes(), content_type="text/css" if path.endswith(".css") else "image/svg+xml" if path.endswith(".svg") else "application/javascript")
    else:
        route.fulfill(status=200, body=(DIST / "index.html").read_bytes(), content_type="text/html")


def run(viewport: dict, label: str, shots: Path) -> None:
    api = FakeApi()
    refuse = {"on": False}

    def directory(route: Route) -> None:  # the company's sign-in page, answering at once
        state = parse_qs(urlparse(route.request.url).query)["state"][0]
        back = "error=access_denied" if refuse["on"] else "code=code-1"
        route.fulfill(status=200, content_type="text/html", body=f"<script>location.replace('{BASE}/sso/callback?{back}&state={state}')</script>")

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport=viewport)
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: m.type == "error" and not any(c in m.text for c in ("401", "404", "422")) and errors.append(m.text))
        page.route(f"{BASE}/api/**", api.handle)
        page.route(f"{BASE}/**", lambda r: serve_static(r) if "/api/" not in r.request.url else r.fallback())
        page.route(f"{DIRECTORY}/**", directory)
        shots.mkdir(parents=True, exist_ok=True)

        def shot(name: str) -> None:
            page.screenshot(path=str(shots / f"{label}-{name}.png"), full_page=True)

        def give_reason(text: str, button: str) -> None:
            d = page.get_by_role("dialog")
            d.get_by_label("Reason").fill(text)
            d.get_by_role("button", name=button).click()

        # not offered until the company sets it up
        page.goto(f"{BASE}/profile/company-account")
        page.get_by_text("Your company has not set up this way of signing in.").wait_for()
        check(f"{label}: linking is not offered before the company sets it up", page.get_by_label("Your password here").count() == 0)

        # the settings
        page.goto(f"{BASE}/admin/sso")
        page.get_by_role("heading", name="Single sign-on").wait_for()
        check(f"{label}: the redirect address to register is shown", page.get_by_text(f"{BASE}/sso/callback").is_visible())
        save = page.get_by_role("button", name="Save settings")
        check(f"{label}: nothing to save without an issuer and client", save.is_disabled())
        page.get_by_label("Issuer").fill(f"{DIRECTORY}/v2.0")
        page.get_by_label("Client ID").fill("ardva-app")
        page.get_by_label("Client secret").fill("directory-secret")
        page.get_by_label("People can sign in with their company account").check()
        save.click()
        give_reason("Directory agreed with IT", "Save")
        page.get_by_text("Settings saved.").wait_for()
        sent = api.last("/api/v1/settings/sso")
        check(f"{label}: settings saved with the reason", sent["enabled"] and sent["client_secret"] == "directory-secret"
              and sent["reason"] == "Directory agreed with IT" and sent["trust_mfa"] is False, str(sent))
        check(f"{label}: the secret is not shown again", page.get_by_label("Client secret").input_value() == ""
              and page.get_by_text("One is stored. Leave empty to keep it.").is_visible())
        shot("sso-settings")

        # linking one's own account
        page.goto(f"{BASE}/profile/company-account")
        page.get_by_text("directory.example").wait_for()
        page.get_by_label("Your password here").fill("wrong")
        page.get_by_role("button", name="Link my company account").click()
        page.get_by_text("Your password is not correct.").wait_for()
        check(f"{label}: linking needs the password of this system", not api.linked and page.get_by_label("Your password here").input_value() == "")
        page.get_by_label("Your password here").fill("copper-river-lantern-74")
        page.get_by_role("button", name="Link my company account").click()
        page.get_by_text("Your company account is linked.").wait_for()
        check(f"{label}: back from the directory the account is linked", page.get_by_text("Linked since").is_visible())
        check(f"{label}: the code is not left in the address", "code=" not in page.url, page.url)
        shot("sso-linked")

        # signing in with it
        page.get_by_role("button", name="Sign out").click() if label != "phone" else page.locator(".topbar .btn-ghost").click()
        page.get_by_role("tab", name="Company account").click()
        check(f"{label}: no password is asked", page.get_by_label("Password").count() == 0 and page.get_by_label("User name").count() == 0)
        page.get_by_label("Company code").fill("beta")
        page.get_by_role("button", name="Continue").click()
        page.get_by_text("Your company has not set up this way of signing in.").wait_for()
        refuse["on"] = True
        page.get_by_label("Company code").fill("alpha")
        page.get_by_role("button", name="Continue").click()
        page.get_by_text("did not let you in, or you cancelled").wait_for()
        check(f"{label}: a refusal by the directory is explained on the sign-in page", page.get_by_role("heading", name="Sign in").is_visible())
        refuse["on"] = False
        page.get_by_role("tab", name="Company account").click()
        page.get_by_label("Company code").fill("alpha")
        shot("sso-sign-in")
        page.get_by_role("button", name="Continue").click()
        page.get_by_role("heading", name="Welcome, Alpha").wait_for()
        check(f"{label}: signed in with the company account", "code=" not in page.url, page.url)
        api.signed_in = False
        page.goto(f"{BASE}/sso/callback?code=code-1&state=state-sign-in")
        page.get_by_text("Signing in with your company account did not work.").wait_for()
        check(f"{label}: an old return address signs nobody in", page.get_by_role("heading", name="Sign in").is_visible())

        # a person's mobile number, and unlinking
        api.signed_in = True
        page.goto(f"{BASE}/admin/people")
        page.get_by_role("button", name="Jane Doe").click()
        d = page.get_by_role("dialog")
        check(f"{label}: no mobile number yet", "—" in d.locator("dl").inner_text())
        d.get_by_role("button", name="Mobile number").click()
        page.get_by_role("dialog").get_by_label("Mobile number").fill("0700000000")
        give_reason("Asked for SMS notices", "Save")
        page.get_by_text("Write the number with the country code").first.wait_for()
        check(f"{label}: a number without the country code is refused", api.users[1]["mobile"] is None)
        page.get_by_role("dialog").get_by_label("Mobile number").fill("+254700000000")
        shot("mobile-number")
        page.get_by_role("dialog").get_by_role("button", name="Save", exact=True).click()
        page.get_by_text("Mobile number saved for Jane Doe.").wait_for()
        page.get_by_role("button", name="Jane Doe").count()  # waits until the list has reloaded
        check(f"{label}: the mobile number is saved with the reason", api.last("/api/v1/users/u2/mobile")
              == {"mobile": "+254700000000", "reason": "Asked for SMS notices"}, str(api.last("/api/v1/users/u2/mobile")))
        page.get_by_role("button", name="Jane Doe").click()
        d = page.get_by_role("dialog")
        check(f"{label}: the person's details show the number", "+254700000000" in d.locator("dl").inner_text())
        d.get_by_role("button", name="Unlink company account").click()
        give_reason("Left the directory", "Save")
        page.get_by_text("Jane Doe's company account is unlinked.").wait_for()
        page.get_by_role("button", name="Jane Doe").count()  # waits until the list has reloaded
        page.get_by_role("button", name="Jane Doe").click()
        check(f"{label}: an administrator can unlink the account", "Not linked" in page.get_by_role("dialog").locator("dl").inner_text())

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
