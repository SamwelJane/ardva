"""Browser test of the classification in the menu: with all seven modules on, each module is its own group, in the
design's order, with its screens under the design's headings; a screen whose records live in another module is listed
where the design puts it; the group of the page you are on is the open one. Against an in-memory stand-in API."""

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
ORDER = ["Document management", "Quality management", "Warehouse, materials and sales", "Production and QC laboratory",
         "Facility and engineering", "Data analytics", "Training and personnel"]
CODES = ["documents", "quality", "warehouse", "production", "engineering", "analytics", "training"]
HEADINGS = {
    "Document management": ["Site documents", "SOPs and batch records", "Protocols and specifications", "Logbooks and records"],
    "Quality management": ["Events and change", "Market and product"],
    "Warehouse, materials and sales": ["Overview", "Warehouse", "Materials", "Inventory", "Procurement and suppliers", "Sales", "Reports and settings"],
    "Production and QC laboratory": ["Overview", "Production management", "QC laboratory", "Laboratory resources", "Performance"],
    "Facility and engineering": ["Overview", "Equipment", "Calibration and qualification", "Maintenance", "Facilities and utilities", "Hygiene and waste", "Reports and procedures"],
    "Data analytics": ["Intelligence", "Operational analytics", "Performance management", "AI and advanced analytics", "Validation and data integrity", "Data and integrations"],
    "Training and personnel": ["Overview", "Training management", "GMP training", "Competency management", "Assessments and effectiveness", "Employee training records",
                               "Reports and analytics", "People on site"],
}
PERMS = ["users.read", "audit.read", "deviation.report", "quality.read", "stock.read", "production.read", "eng.read",
         "analytics.read", "integration.manage", "training.read", "visitors.manage", "docs.read"]


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))


def handle(route: Route):
    path = urlparse(route.request.url).path
    if path == "/api/v1/auth/me":
        body = {"stage": "done", "user": {"id": "u1", "username": "qa", "full_name": "QA Head One"},
                "tenant": {"id": "t1", "code": "ALPHA", "name": "Demo Company Alpha", "hosting": "cloud",
                           "industry": "pharma", "time_zone": "Africa/Nairobi", "is_demo": True},
                "permissions": PERMS, "modules": [{"code": c, "name": n, "sort": i + 1} for i, (c, n) in enumerate(zip(CODES, ORDER))],
                "session_idle_minutes": 15, "signature_needs_code": False}
    elif path == "/api/v1/tasks":
        body = {"total": 0}
    else:
        body = []
    route.fulfill(status=200, content_type="application/json", body=json.dumps(body))


def run(viewport, label, shots: Path):
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport=viewport)
        page.route(f"{BASE}/api/**", handle)
        page.route(f"{BASE}/**", lambda r: serve_static(r) if "/api/" not in r.request.url else r.fallback())
        nav = page.get_by_role("navigation", name="Main")

        def open_menu():
            if label == "phone" and not nav.is_visible():
                page.get_by_role("button", name="Menu").click()

        page.goto(f"{BASE}/modules/documents")
        page.get_by_role("heading", name="Documents", exact=True).wait_for()
        open_menu()
        heads = [t.strip() for t in nav.locator(".nav-group-head").all_inner_texts()]
        heads = [h.rstrip("▾▸").strip() for h in heads]
        check(f"{label}: the seven modules in the design's order, then Codes and labels, Administration and Audit trail",
              heads == ORDER + ["Codes and labels", "Administration", "Audit trail"], str(heads))
        check(f"{label}: the foundation is not listed as a module", "Foundation" not in heads and "Modules" not in heads)
        check(f"{label}: the page's module is the open group",
              nav.get_by_role("button", name="Document management").get_attribute("aria-expanded") == "true")
        if label == "desktop":
            page.screenshot(path=str(shots / "desktop-modules-menu.png"))
        for module, wanted in HEADINGS.items():
            button = nav.get_by_role("button", name=module, exact=True)
            if button.get_attribute("aria-expanded") != "true":
                button.click()
            group = nav.locator(f"#nav-{CODES[ORDER.index(module)]}")
            got = [t.strip() for t in group.locator(".nav-section-head").all_inner_texts()]
            check(f"{label}: {module} lists its screens under its menu headings", got == wanted, str(got))
        check(f"{label}: one group open at a time",
              sum(nav.get_by_role("button", name=m, exact=True).get_attribute("aria-expanded") == "true" for m in ORDER) == 1)
        check(f"{label}: a screen names the sub-modules it carries",
              nav.get_by_role("link", name="Visitors and contractors").get_attribute("title") == "7.11 Visitors, contractors and site access")

        for where, module, why in (("/modules/production/mbrs", "Production and QC laboratory", "master batch records, listed in two modules, open in the one that keeps them"),
                                   ("/modules/quality/suppliers", "Warehouse, materials and sales", "suppliers sit under Warehouse"),
                                   ("/modules/quality/reviews", "Data analytics", "management reviews sit under Data analytics"),
                                   ("/modules/production/trends", "Production and QC laboratory", "process trends, listed in two modules, open in the one that keeps them"),
                                   ("/modules/engineering/points", "Facility and engineering", "monitoring sits under Facility and engineering")):
            page.goto(f"{BASE}{where}")
            page.locator("main h1").first.wait_for()
            open_menu()
            check(f"{label}: {why}", nav.get_by_role("button", name=module, exact=True).get_attribute("aria-expanded") == "true")

        page.goto(f"{BASE}/modules/documents")
        page.get_by_role("heading", name="Documents", exact=True).wait_for()
        open_menu()
        nav.get_by_role("link", name="Protocols and test procedures").click()
        page.get_by_role("tab", name="Protocols, specifications, work instructions and testing procedures").wait_for()
        check(f"{label}: a document group in the menu opens that group's tab",
              page.get_by_role("tab", name="Protocols, specifications, work instructions and testing procedures").get_attribute("aria-selected") == "true")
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
