"""Browser test of a company's branding: the settings page (ready-made sets, own colours with the contrast measured while
they are chosen, font, logo, icon, preview, save with a reason, restore), what the whole page takes from it and what it
never takes (the colours of a state), that it goes with the session and that another company does not get it, who may open
it, and the drill-downs of the charts and dashboards. Desktop and phone, under the real content security policy, against an
in-memory stand-in API. Run after the build: python3 e2e/test_branding_ui.py"""

from __future__ import annotations

import base64
import json
import mimetypes
import re
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import settled  # noqa: F401  (reads wait until the page is at rest)
from playwright.sync_api import Route, sync_playwright

sys.path.insert(0, str(Path(__file__).parent))
from test_command_centre_ui import AUDIT, CSP, MODULES, deviation  # noqa: E402
from test_foundation_ui import BASE, DIST  # noqa: E402

results: list[tuple[str, bool, str]] = []
PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")
NONE = {"primary_colour": None, "secondary_colour": None, "accent_colour": None, "font": "system", "logo_file_id": None, "icon_file_id": None}
ADMIN = ["settings.manage", "users.read", "roles.manage", "quality.read", "analytics.read", "docs.read"]
TOKEN = "(n) => getComputedStyle(document.documentElement).getPropertyValue(n).trim()"
STATES = ["--good", "--good-soft", "--warn", "--warn-soft", "--bad", "--bad-soft", "--info", "--info-soft", "--chart-good", "--chart-bad", "--chart-warn"]


def check(name, ok, detail=""):
    results.append((name, bool(ok), str(detail)))


class Api:
    def __init__(self):
        self.company, self.perms, self.signed_in = "ALPHA", list(ADMIN), True
        self.looks = {"ALPHA": None, "BETA": None}
        self.calls, self.asked = [], []
        self.devs = [deviation(1, "reported", None), deviation(2, "investigation", "major", True, dep="Production"), deviation(3, "cancelled", "minor"), deviation(4, "closed", "minor", dep="Warehouse")]
        self.devs[3]["reported_at"] = "2026-10-31T22:30:00Z"  # 1 November in Nairobi
        self.devs[0]["department_name"] = None

    def handle(self, route: Route):
        req, u = route.request, urlparse(route.request.url)
        path, q, method = u.path, {k: v[0] for k, v in parse_qs(u.query).items()}, route.request.method
        self.asked.append(path + ("?" + u.query if u.query else ""))

        def reply(status, data=None):
            route.fulfill(status=status, content_type="application/json", body="" if data is None else json.dumps(data))
        if method != "GET":
            body = json.loads(req.post_data) if (req.headers.get("content-type") or "").startswith("application/json") and req.post_data else {}
            self.calls.append((method, path, body, req.headers.get("x-ardva-client")))
        look = self.looks[self.company]
        if path == "/api/v1/auth/sign-out":
            self.signed_in = False
            return reply(204)
        if path == "/api/v1/auth/me":
            if not self.signed_in:
                return reply(401, {"error": {"code": "not_authenticated", "message": "Sign in."}})
            return reply(200, {"stage": "done", "user": {"id": "u1", "username": "admin", "full_name": "Admin One"}, "tenant": {"id": self.company, "code": self.company, "name": f"Demo Company {self.company.title()}",
                               "is_demo": False, "time_zone": "Africa/Nairobi", "hosting": "cloud", "industry": "pharma"}, "permissions": self.perms, "modules": [*MODULES, {"code": "analytics", "name": "Data analytics"}],
                               "signature_needs_code": False, "session_idle_minutes": 15, "branding": look and {k: look[k] for k in NONE}})
        if path == "/api/v1/branding":
            if "settings.manage" not in self.perms:
                return reply(403, {"error": {"code": "forbidden", "message": "You may not do this."}})
            if method == "PUT":
                self.looks[self.company] = {**{k: body[k] for k in NONE}, "row_version": body["row_version"] + 1, "updated_at": "2027-01-01T08:00:00Z", "updated_by_name": "Admin One"}
            return reply(200, self.looks[self.company] or {**NONE, "row_version": 0, "updated_at": None, "updated_by_name": None})
        if path == "/api/v1/files" and method == "POST":
            return reply(201, {"id": f"pic{len(self.calls)}"})
        if path.startswith("/api/v1/files/pic"):
            return route.fulfill(status=200, content_type="image/png", body=PNG)
        if path == "/api/v1/documents/summary":
            return reply(200, {"total": 9, "effective": 8, "draft": 1, "in_review": 0, "in_approval": 0, "approved": 0, "released": 0, "retired": 0, "review_overdue": 1, "review_soon": 0})
        if path == "/api/v1/overview":
            counts = dict.fromkeys(("deviations_open deviations_critical deviations_overdue deviations_to_classify deviations_to_approve capas_open capas_overdue capas_to_check capas_check_due changes_open changes_to_assess "
                                    "changes_to_decide complaints_open complaints_overdue audits_upcoming audits_late findings_open findings_overdue suppliers_review_due recalls_open returns_to_decide").split(), 0)
            months = [{"month": m, "reported": n, "minor": n, "major": 0, "critical": 0, "unclassified": 0} for m, n in (("2026-10", 0), ("2026-11", 1), ("2026-12", 2))]
            return reply(200, {"quality": {"counts": {**counts, "deviations_open": 2}, "deviation_months": months, "capa_months": [{"month": "2026-12", "implemented": 1, "effective": 1, "not_effective": 0}],
                                           "open_by_department": [{"label": "No department", "n": 1}, {"label": "Production", "n": 1}], "recurring": [{"category": "process", "root_cause_category": "equipment", "n": 2}]}})
        if path == "/api/v1/deviations":
            return reply(200, [d for d in self.devs if q.get("open_only") != "true" or d["status"] in ("reported", "investigation", "approval")])
        if path == "/api/v1/analytics/dashboards/quality":
            def tile(i, name, kind, now, before, state, unit="%"):
                v = {"kpi": i, "month": q["month"], "numerator": None, "denominator": None, "partial": False, "state_note": None, "note": None, "source": "records"}
                return {"id": i, "name": name, "calculation": "x", "unit": unit, "measured": "monthly", "chart": "line", "note": None, "not_measured": None, "dashboards": [], "by_department": True,
                        "target": {"kind": kind, "value": 90, "reason": None, "standard": True, "set_by_name": None}, "value": {**v, "value": now, "state": state}, "previous": {**v, "month": "2026-11", "value": before, "state": "met"}}
            return reply(200, {"code": "quality", "title": "Quality assurance", "month": q["month"], "department": q.get("department"), "charts": [], "panels": [], "attention": [],
                               "departments": [{"id": "dep1", "name": "Production", "site": None}],
                               "tiles": [tile("KPI-1", "Closed on time", "min", 92.0, 80.5, "met"), tile("KPI-2", "Repeat deviations", "max", 12, 10, "not_met", "deviations"), tile("KPI-3", "Same again", "min", 95, 95, "met")]})
        if path.startswith("/api/v1/analytics/kpis/"):
            return reply(404, {"error": {"code": "not_found", "message": "Not found"}})
        if path in ("/api/v1/tasks",):
            return reply(200, {})
        if path == "/api/v1/roles":
            return reply(200, [{"id": f"r{i}", "code": f"role{i}", "name": f"Role {i:02d}", "description": "Cleans rooms" if i == 28 else "", "permissions": [f"p{n}.read" for n in range(8)], "is_system": True, "active": True, "holders": i, "row_version": 1} for i in range(30)])
        if path in ("/api/v1/permissions", "/api/v1/roles/sync", "/api/v1/documents", "/api/v1/departments"):
            return reply(200, [])
        return reply(404, {"error": {"code": "not_found", "message": "Not found"}})


def serve(route: Route):
    p = DIST / urlparse(route.request.url).path.lstrip("/")
    p = p if p.is_file() else DIST / "index.html"
    route.fulfill(status=200, content_type=mimetypes.guess_type(p.name)[0] or "application/octet-stream", body=p.read_bytes(), headers={"Content-Security-Policy": CSP})


def run(pw, size, label, shots: Path):
    api, errors = Api(), []
    browser = pw.chromium.launch()
    page = browser.new_context(viewport=size).new_page()
    page.set_default_timeout(12_000)
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" and "status of 40" not in m.text else None)
    page.route(f"{BASE}/**", serve)
    page.route(f"{BASE}/api/**", api.handle)
    token = lambda n: page.evaluate(TOKEN, n)  # noqa: E731

    def go(path):
        page.goto(BASE + path)
        page.get_by_role("heading", level=1).wait_for()

    def sound(where):
        wide = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
        check(f"{label}: {where} fits the width", wide <= 0, wide)
        bad = page.evaluate(AUDIT)
        check(f"{label}: {where} can be read, and every control has a name and a fair size", not bad, bad[:6])

    def save(reason="Agreed by the management"):
        page.get_by_role("button", name="Save branding").click()
        page.get_by_role("dialog").get_by_label("Reason").fill(reason)
        page.get_by_role("dialog").get_by_role("button", name="Save").click()
        page.get_by_text("Branding saved.").wait_for()

    # ---- the platform's own look
    go("/")
    check(f"{label}: without a choice the platform's look is electric blue, black and white", [token(n) for n in ("--brand", "--nav", "--bg")] == ["#0057ff", "#0b0d12", "#ffffff"])
    check(f"{label}: the tab has the platform's icon", (page.locator('link[rel="icon"]').get_attribute("href") or "").startswith("data:image/svg"))
    states = {n: token(n) for n in STATES}
    go("/admin/branding")
    sound("the branding page")
    button = page.get_by_role("button", name="Save branding")
    check(f"{label}: nothing to save and nothing to restore at the start", button.is_disabled() and page.get_by_role("button", name="Restore the default look").is_disabled())
    check(f"{label}: the default set is marked as chosen", page.get_by_role("radio", name=re.compile("Electric blue")).is_checked())

    # ---- every ready-made set passes its own checks and only the preview changes
    for name in ("Ocean", "Navy", "Teal", "Indigo", "Plum", "Graphite"):
        page.get_by_role("radio", name=name).check()
        check(f"{label}: {name} passes every check", page.locator(".contrast .chip-good").count() == 4 and button.is_enabled())
    page.get_by_role("radio", name="Plum").check()
    check(f"{label}: the preview takes the choice, the rest of the page waits", page.locator(".pv").evaluate("e => getComputedStyle(e).getPropertyValue('--brand').trim()") == "#86198f" and token("--brand") == "#0057ff")
    page.get_by_role("button", name="Undo my changes").click()
    check(f"{label}: changes can be undone", page.get_by_role("radio", name=re.compile("Electric blue")).is_checked() and button.is_disabled())

    # ---- colours that cannot be used
    main = page.get_by_role("textbox", name="Main colour", exact=True)
    for colour, word in (("#ffd400", "Too light"), ("#b42318", "Too close to the red")):
        main.fill(colour)
        check(f"{label}: {colour} as main colour is refused with the reason", word in page.locator(".error-text").first.inner_text() and button.is_disabled())
    main.fill("#12")
    check(f"{label}: half a colour is asked to be finished", "six figures" in page.locator(".error-text").first.inner_text() and button.is_disabled())
    main.fill("0F6B6B")
    check(f"{label}: a colour may be typed without # and in capitals", main.input_value() == "#0f6b6b" and button.is_enabled())
    check(f"{label}: an accent left open shows that it follows the main colour", page.get_by_role("textbox", name="Accent colour", exact=True).input_value() == "#0f6b6b")
    check(f"{label}: the results of the contrast check are all in sight", page.locator(".contrast tbody tr .chip").last.evaluate("e => e.getBoundingClientRect().right <= e.closest('.card').getBoundingClientRect().right"))
    page.get_by_role("textbox", name="Menu colour", exact=True).fill("#8899aa")
    check(f"{label}: a light menu colour is refused", button.is_disabled())
    page.get_by_role("textbox", name="Menu colour", exact=True).fill("#0b2b2a")

    # ---- logo, icon and font, then save
    page.get_by_label("Logo", exact=True).set_input_files({"name": "logo.png", "mimeType": "image/png", "buffer": PNG})
    page.get_by_role("img", name="Logo chosen").wait_for()
    page.get_by_label("Browser icon", exact=True).set_input_files({"name": "icon.png", "mimeType": "image/png", "buffer": PNG})
    page.get_by_role("img", name="Browser icon chosen").wait_for()
    page.get_by_label("Font of the screens").select_option("verdana")
    page.screenshot(path=str(shots / f"{label}-branding.png"), full_page=True)
    save()
    sent = [c for c in api.calls if c[0] == "PUT"][-1]
    check(f"{label}: the whole choice is sent once, with the version and the reason", sent[2]["primary_colour"] == "#0f6b6b" and sent[2]["secondary_colour"] == "#0b2b2a" and sent[2]["font"] == "verdana" and sent[2]["row_version"] == 0
          and sent[2]["reason"] == "Agreed by the management" and sent[3] == "web", sent)
    check(f"{label}: the whole page takes the saved look at once", token("--brand") == "#0f6b6b" and token("--nav") == "#0b2b2a" and "Verdana" in page.evaluate("getComputedStyle(document.body).fontFamily"))
    check(f"{label}: the logo stands in the top bar and the icon on the tab", page.locator(".topbar .brand-logo").get_attribute("src") == f"/api/v1/files/{sent[2]['logo_file_id']}"
          and (page.locator('link[rel="icon"]').get_attribute("href") or "").endswith(sent[2]["icon_file_id"]))
    check(f"{label}: no colour of a state has changed", {n: token(n) for n in STATES} == states)
    check(f"{label}: a main colour that was not checked beside the chart colours leaves the charts alone", token("--chart-1") == "#0057ff")
    for path, where in (("/", "Home in the company's look"), ("/modules/quality", "a register in the company's look"), ("/modules/analytics/quality", "a dashboard in the company's look"), ("/admin/branding", "the saved branding page")):
        go(path)
        sound(where)
    page.screenshot(path=str(shots / f"{label}-branding-saved.png"), full_page=True)

    # ---- another company, signing out, the default
    api.company = "BETA"
    go("/")
    check(f"{label}: another company has its own look, not this one", token("--brand") == "#0057ff" and page.locator(".brand-logo").count() == 0 and page.get_by_role("img", name="Ardva Solutions, home").evaluate("e => e.complete && e.naturalWidth > 0"))
    api.company = "ALPHA"
    go("/")
    check(f"{label}: back in the first company its look is back", token("--brand") == "#0f6b6b")
    page.get_by_role("button", name="Sign out").click()
    page.get_by_label("Company code").wait_for()
    check(f"{label}: after signing out nothing of the company's look is left", token("--brand") == "#0057ff" and token("--nav") == "#0b0d12" and (page.locator('link[rel="icon"]').get_attribute("href") or "").startswith("data:"))
    api.signed_in = True
    go("/admin/branding")
    page.get_by_role("button", name="Restore the default look").click()
    page.get_by_role("dialog").get_by_label("Reason").fill("Trial over")
    page.get_by_role("dialog").get_by_role("button", name="Restore").click()
    page.get_by_text("The platform's own look is back.").wait_for()
    last = [c for c in api.calls if c[0] == "PUT"][-1][2]
    check(f"{label}: restoring sends the empty choice with its reason", {k: last[k] for k in NONE} == NONE and last["reason"] == "Trial over" and last["row_version"] == 1, last)
    check(f"{label}: the platform's look is on the page again", token("--brand") == "#0057ff" and page.locator(".brand-logo").count() == 0)

    # ---- who may
    api.perms = [p for p in ADMIN if p != "settings.manage"]
    before = len(api.asked)
    go("/admin/branding")
    check(f"{label}: without the permission there is no page, no menu item and no request", page.get_by_role("radio").count() == 0 and not any("/api/v1/branding" in a for a in api.asked[before:]) and page.locator('.sidebar a[href="/admin/branding"]').count() == 0)
    api.perms = [p for p in ADMIN if p != "docs.read"]
    before = len(api.asked)
    go("/admin/company")
    check(f"{label}: an administrator without the configuration permission reads what to do, and no closed door is tried", page.get_by_text("Your role cannot open this yet").count() == 1 and page.get_by_role("link", name="Open Roles").count() == 1
          and not any("/api/v1/company" in a for a in api.asked[before:]))
    check(f"{label}: documents are not offered to somebody who may not read them", page.locator('.sidebar a[href="/modules/documents/logbooks"], .sidebar a[href="/modules/documents/coverage"]').count() == 0)
    api.perms = list(ADMIN)

    # ---- from a chart to its records
    go("/")
    check(f"{label}: an overdue document review is named under Needs attention", page.locator(".attention", has_text="1 document past its periodic review").count() == 1)
    bar = page.get_by_role("link", name=re.compile("^Nov 26"))
    check(f"{label}: months with records can be opened, an empty month cannot", bar.count() == 1 and page.get_by_role("link", name=re.compile("^Oct 26")).count() == 0)
    bar.focus()
    page.keyboard.press("Enter")
    page.get_by_role("heading", name="Deviations", level=1).wait_for()
    check(f"{label}: a month opens exactly its deviations, by the company's clock", page.locator(".data-table tbody tr").count() == 1 and "DEV-2026-0004" in page.locator(".data-table tbody").inner_text(), page.url)
    go("/")
    page.get_by_role("link", name=re.compile("^Dec 26")).click()
    page.get_by_role("heading", name="Deviations", level=1).wait_for()
    check(f"{label}: cancelled deviations are left out, as in the chart", page.locator(".data-table tbody tr").count() == 2 and "DEV-2026-0003" not in page.locator(".data-table tbody").inner_text())
    page.get_by_role("button", name="Clear filters").click()
    check(f"{label}: clearing the filters shows them all", page.locator(".data-table tbody tr").count() == 4)
    go("/")
    page.get_by_role("link", name=re.compile("^No department")).click()
    page.get_by_role("heading", name="Deviations", level=1).wait_for()
    check(f"{label}: the bar without a department opens that one", page.locator(".data-table tbody tr").count() == 1 and "DEV-2026-0001" in page.locator(".data-table tbody").inner_text())
    go("/")
    check(f"{label}: a chart without an exact list does not pretend to have one", page.locator('[data-panel="home-recurring"] .opens').count() == 0 and page.locator('[data-panel="home-recurring"] .opens-hint').count() == 0)

    # ---- dashboards
    go("/modules/analytics/quality")
    text = page.locator(".kpi-tiles").inner_text()
    check(f"{label}: a change is in points and says which way is better", "Up 11.5 points on Nov 26, better" in text and "Up 2 deviations on Nov 26, worse" in text and "Same as Nov 26" in text, text)
    page.get_by_role("button", name=re.compile("Not met")).click()
    page.get_by_label("Department").select_option("dep1")
    check(f"{label}: figures can be narrowed to those that missed their target", page.locator(".kpi-tile").count() == 1 and "Repeat deviations" in page.locator(".kpi-tile").inner_text())
    page.locator(".kpi-tile").click()
    page.wait_for_url("**/analytics/kpis/**")
    page.go_back()
    page.locator(".kpi-tile").wait_for()
    check(f"{label}: Back keeps the department and the result chosen", page.get_by_label("Department").input_value() == "dep1" and page.locator(".kpi-tile").count() == 1, page.url)
    page.get_by_role("button", name=re.compile("^Back to")).click()
    check(f"{label}: one press takes the choices off", page.locator(".kpi-tile").count() == 3 and "?" not in page.url, page.url)
    # ---- a long list: a search of its own, and long cells folded
    go("/admin/roles")
    check(f"{label}: a long cell shows the first words and says how many more", "and 5 more" in page.locator(".data-table tbody tr").first.inner_text())
    page.get_by_role("searchbox", name="Search in this list").fill("cleans")
    check(f"{label}: a long list can be searched, also in what is on another page", page.locator(".data-table tbody tr").count() == 1 and "Role 28" in page.locator(".data-table tbody").inner_text())
    page.get_by_role("searchbox", name="Search in this list").fill("nothing like it")
    page.get_by_role("button", name="Clear the search").click()
    check(f"{label}: no match says so, and one press clears it", page.locator(".data-table tbody tr").count() == 25)
    sound("the roles page")
    check(f"{label}: every change carried X-Ardva-Client", all(c[3] == "web" for c in api.calls))
    check(f"{label}: no script errors and nothing blocked by the content security policy", errors == [], "; ".join(errors[:3]))
    browser.close()


if __name__ == "__main__":
    shots = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("e2e/screens")
    shots.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        for size, name in (((1366, 860), "desktop"), ((390, 844), "phone")):
            if sys.argv[2:] and name not in sys.argv[2:]:  # one size alone, so that the two can run side by side
                continue
            try:
                run(pw, {"width": size[0], "height": size[1]}, name, shots)
            except Exception as exc:
                check(f"{name}: run finished", False, repr(exc)[:600])
    for name, ok, detail in results:
        print(("PASS " if ok else "FAIL ") + name + ("" if ok else f" :: {detail}"))
    failed = sum(1 for _, ok, _ in results if not ok)
    print(f"RESULT {len(results) - failed} passed, {failed} failed")
    sys.exit(1 if failed else 0)
