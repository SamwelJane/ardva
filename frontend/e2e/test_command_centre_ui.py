"""Browser test of the quality command centre on Home, the search across records, the filters of the record lists, the
timeline and history on record pages, and a CAPA on its own page. Desktop, tablet and phone, light and dark, under the
real content security policy, against an in-memory stand-in API. Run after the build:
python3 e2e/test_command_centre_ui.py"""

from __future__ import annotations

import json
import mimetypes
import re
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import settled  # noqa: F401  (reads wait until the page is at rest)
from playwright.sync_api import Route, sync_playwright

sys.path.insert(0, str(Path(__file__).parent))
from test_foundation_ui import BASE, DIST  # noqa: E402

CSP = re.search(r'Content-Security-Policy "([^"]+)"', (Path(__file__).parents[2] / "deploy/nginx/ardva.conf").read_text(encoding="utf-8")).group(1)
PW = "harbour-mango-violet-38"
results: list[tuple[str, bool, str]] = []
MONTHS = [f"2026-{m:02d}" for m in range(1, 13)]
USERS = {
    "qa": ("u2", "QA One", ["quality.read", "deviation.report", "deviation.triage", "capa.manage", "capa.verify", "audit.read", "production.read", "docs.read"]),
    "own": ("u3", "Owner One", ["deviation.report", "deviation.investigate", "files.upload"]),
    "eng": ("u5", "Engineer One", ["eng.read", "calibration.perform", "quality.read"]),
    "op": ("u1", "Operator One", ["deviation.report"]),
}
MODULES = [{"code": c, "name": n} for c, n in (("documents", "Document management"), ("quality", "Quality management"), ("production", "Production and QC laboratory"), ("engineering", "Facility and engineering"))]


def check(name, ok, detail=""):
    results.append((name, bool(ok), str(detail)))


def deviation(i, status, cls, overdue=False, dep="Production"):
    return {"id": f"d{i}", "number": f"DEV-2026-{i:04d}", "title": f"Deviation {i}", "category": "equipment" if i % 2 else "process", "status": status, "classification": cls,
            "batches": [], "reported_at": "2026-12-01T08:00:00Z", "discovered_at": "2026-12-01T07:00:00Z", "due_date": "2026-12-10" if cls else None, "reported_by_name": "Operator One",
            "investigator_name": "Owner One" if cls else None, "department_name": dep, "department_id": "dep1", "investigator_id": "u3" if cls else None, "reported_by": "u1",
            "reported_late": False, "overdue": overdue, "capas": 0, "row_version": 1}


class Api:
    def __init__(self):
        self.user, self.calls, self.asked, self.no_overview, self.no_header = "qa", [], [], False, []
        self.devs = [deviation(1, "reported", None), deviation(2, "investigation", "major", True), deviation(3, "investigation", "critical"), deviation(4, "approval", "minor", dep="Warehouse")]
        self.capa = {"id": "c1", "number": "CAPA-2026-0001", "source": "deviation", "source_ref": None, "source_id": None, "deviation_id": "d2", "deviation_number": "DEV-2026-0002",
                     "deviation_title": "Deviation 2", "deviation_root_cause": "Seal worn, see SOP-0001", "kind": "corrective", "action": "Replace the door seal", "owner_id": "u3", "owner_name": "Owner One",
                     "due_date": "2026-12-20", "effectiveness_due": "2027-03-20", "status": "open", "row_version": 1, "created_at": "2026-12-02T08:00:00Z", "created_by_name": "QA One",
                     "implemented_at": None, "verified_at": None, "verified_by_name": None, "effectiveness_criteria": "No alarm for three months", "implementation": None, "effectiveness_result": None,
                     "cancel_reason": None, "overdue": True, "check_due": False, "evidence_file_id": None, "evidence_name": None}
        self.signatures: list[dict] = []

    def overview(self):
        perms = USERS[self.user][2]
        out = {}
        if "quality.read" in perms:
            counts = dict.fromkeys(("deviations_open deviations_critical deviations_overdue deviations_to_classify deviations_to_approve capas_open capas_overdue capas_to_check capas_check_due changes_open changes_to_assess "
                                    "changes_to_decide complaints_open complaints_overdue audits_upcoming audits_late findings_open findings_overdue suppliers_review_due recalls_open returns_to_decide").split(), 0)
            counts.update(deviations_open=4, deviations_critical=1, deviations_overdue=1, deviations_to_classify=1, deviations_to_approve=1, capas_open=1, capas_overdue=1)
            out["quality"] = {"counts": counts, "deviation_months": [{"month": m, "reported": 2, "minor": 1, "major": 1, "critical": 0, "unclassified": 0} for m in MONTHS],
                              "capa_months": [{"month": m, "implemented": 1, "effective": 1, "not_effective": 0} for m in MONTHS], "open_by_department": [{"label": "Production", "n": 3}, {"label": "Warehouse", "n": 1}], "recurring": []}
        if "production.read" in perms:
            out["production"] = {"counts": dict.fromkeys("batches_planned batches_running batches_to_release samples_testing samples_to_review oos_open oos_to_approve oot_open pulls_overdue".split(), 0)}
        if "eng.read" in perms:
            out["engineering"] = {"counts": {"assets_active": 9, "assets_not_fit": 2, "calibrations_overdue": 1, "work_open": 0, "work_to_verify": 0, "breakdowns_open": 0, "maintenance_overdue": 0, "excursions_open": 0}}
        return out

    def handle(self, route: Route):
        req = route.request
        u = urlparse(req.url)
        path, q, method = u.path, {k: v[0] for k, v in parse_qs(u.query).items()}, req.method
        uid, name, perms = USERS[self.user]
        self.asked.append(path + ("?" + u.query if u.query else ""))

        def reply(status, data=None):
            route.fulfill(status=status, content_type="application/json", body="" if data is None else json.dumps(data))

        if method != "GET":
            if req.headers.get("x-ardva-client") != "web":
                self.no_header.append(path)
            body = json.loads(req.post_data) if (req.headers.get("content-type") or "").startswith("application/json") and req.post_data else {}
            self.calls.append((path, body))
        if path == "/api/v1/auth/me":
            return reply(200, {"stage": "full", "user": {"id": uid, "username": self.user, "full_name": name, "email": None, "job_title": None},
                               "tenant": {"id": "t", "code": "ALPHA", "name": "Demo Company Alpha", "is_demo": True, "time_zone": "Africa/Nairobi", "locale": "en-GB"},
                               "permissions": perms, "modules": MODULES, "signature_needs_code": False, "idle_timeout_minutes": 15})
        if path == "/api/v1/tasks":
            mine = [self.capa] if uid == "u3" and self.capa["status"] == "open" else []
            return reply(200, {"capas_to_do": mine})
        if path == "/api/v1/overview":
            return reply(404, {"error": {"code": "not_found", "message": "Not found"}}) if self.no_overview else reply(200, self.overview())
        if path == "/api/v1/documents/summary":
            return reply(200, {"total": 3, "effective": 2, "draft": 1, "in_review": 0, "in_approval": 0, "approved": 0, "released": 0, "review_overdue": 0, "review_soon": 0})
        if path == "/api/v1/documents":
            return reply(200, [])
        if path == "/api/v1/find":
            w = q.get("words", "").lower()
            rows = [{"kind": "deviations", "id": d["id"], "number": d["number"], "title": d["title"], "status": d["status"]} for d in self.devs] + \
                   [{"kind": "capas", "id": "c1", "number": self.capa["number"], "title": self.capa["action"], "status": self.capa["status"]}]
            return reply(200, [r for r in rows if w in (r["number"] + " " + r["title"]).lower()])
        if path == "/api/v1/deviations/form":
            return reply(200, {"categories": ["equipment", "process"], "investigation_days": {"minor": 30, "major": 30, "critical": 14}, "root_cause_methods": ["five_whys"], "root_cause_categories": ["equipment"]})
        if path == "/api/v1/deviations":
            w = q.get("search", "").lower()
            return reply(200, [d for d in self.devs if w in (d["number"] + d["title"]).lower()])
        if path == "/api/v1/deviations/d2":
            return reply(200, {"deviation": {**self.devs[1], "description": "The door did not close; see SOP-0001 and CAPA-2026-0001.", "location": None, "occurred_at": "2026-12-01T06:00:00Z", "immediate_action": "Stock moved",
                                             "classification_reason": "Product affected", "triaged_by_name": "QA One", "triaged_at": "2026-12-01T09:00:00Z", "root_cause_method": None, "root_cause_category": None, "root_cause": None,
                                             "product_impact": None, "other_batches": None, "conclusion": None, "no_capa_reason": None, "returned_reason": None, "submitted_at": None, "closed_by_name": None, "closed_at": None,
                                             "cancel_reason": None}, "capas": [self.capa], "signatures": []})
        if path == "/api/v1/deviations/d2/reassign":
            self.devs[1].update(classification=body["classification"], due_date=body["due_date"])
            return reply(204)
        if path == "/api/v1/people-directory":
            return reply(200, [{"id": "u3", "full_name": "Owner One", "job_title": None}] + [{"id": f"p{i}", "full_name": f"Person {i:02d}", "job_title": None} for i in range(20)])
        if path == "/api/v1/departments":
            return reply(200, [{"id": "dep1", "name": "Production"}])
        if path == "/api/v1/audit":
            return reply(200, [{"id": 9, "occurred_at": "2026-12-02T08:00:00Z", "user_id": "u2", "actor": "QA One", "action": "INSERT", "table_name": q.get("table_name"), "record_id": q.get("record_id"),
                                "changes": {}, "reason": "Planned from the deviation", "signature_id": None}])
        if path == "/api/v1/capas":
            return reply(200, [self.capa])
        if path == "/api/v1/capas/c1":
            return reply(200, {"capa": self.capa, "signatures": self.signatures})
        if path == "/api/v1/files":
            return reply(201, {"id": "file1", "sha256": "ab", "size_bytes": 3})
        if path == "/api/v1/capas/c1/replan":
            self.capa.update(due_date=body["due_date"], effectiveness_due=body["effectiveness_due"], owner_id=body["owner_id"], row_version=2, overdue=False)
            return reply(204)
        if path == "/api/v1/capas/c1/implement":
            if not self.calls or len([1 for p, _ in self.calls if p.endswith("/implement")]) == 1:  # refused once, so what was typed must still be there
                return reply(409, {"error": {"code": "stale", "message": "The CAPA was changed by someone else. Reload it."}})
            self.capa.update(status="implemented", implementation=body["implementation"], implemented_at="2026-12-15T08:00:00Z", evidence_file_id=body["evidence_file_id"], evidence_name="report.pdf", row_version=3, overdue=False)
            return reply(200, {"row_version": 3})
        if path == "/api/v1/capas/c1/verify":
            self.capa.update(status="not_effective", effectiveness_result=body["result"], verified_at="2026-12-30T08:00:00Z", verified_by_name=name, row_version=4)
            self.signatures.append({"id": "s1", "meaning": "verified", "signer_name": name, "signed_at": "2026-12-30T08:00:00Z", "reason": None})
            return reply(200, {"row_version": 4, "status": "not_effective"})
        return reply(404, {"error": {"code": "not_found", "message": "Not found"}})


def serve(route: Route):
    p = DIST / urlparse(route.request.url).path.lstrip("/")
    p = p if p.is_file() else DIST / "index.html"
    route.fulfill(status=200, content_type=mimetypes.guess_type(p.name)[0] or "application/octet-stream", body=p.read_bytes(), headers={"Content-Security-Policy": CSP})


# Text against the colour really behind it (WCAG 2.2, 1.4.3), buttons without a name (4.1.2) and small targets (2.5.8).
AUDIT = """() => {
  const px = (c) => { const m = c.match(/[\\d.]+/g).map(Number); return c.startsWith('color(srgb') ? [m[0]*255, m[1]*255, m[2]*255, m[3] ?? 1] : [m[0], m[1], m[2], m[3] ?? 1]; };
  const lum = ([r, g, b]) => { const f = (v) => { v /= 255; return v <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4; }; return .2126 * f(r) + .7152 * f(g) + .0722 * f(b); };
  const behind = (e) => { for (let n = e; n; n = n.parentElement) { const c = px(getComputedStyle(n).backgroundColor); if (c[3] > .99) return c; } return [255, 255, 255, 1]; };
  const seen = (e) => { const r = e.getBoundingClientRect(), s = getComputedStyle(e); return r.width > 1 && r.height > 1 && s.visibility !== 'hidden' && !e.closest('.sr-only, svg'); };
  const out = [];
  const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (walk.nextNode()) { const e = walk.currentNode.parentElement; if (!walk.currentNode.data.trim() || !e || !seen(e) || e.closest(':disabled, script, style')) continue;
    const s = getComputedStyle(e), a = lum(px(s.color)), b = lum(behind(e)), ratio = (Math.max(a, b) + .05) / (Math.min(a, b) + .05);
    const big = parseFloat(s.fontSize) >= 24 || (parseFloat(s.fontSize) >= 18.66 && Number(s.fontWeight) >= 700);
    if (ratio < (big ? 3 : 4.5)) out.push('contrast ' + ratio.toFixed(2) + ' ' + walk.currentNode.data.trim().slice(0, 30)); }
  for (const e of document.querySelectorAll('main button, main select, main input:not([type=checkbox]):not([type=file])')) { if (!seen(e)) continue; const r = e.getBoundingClientRect();
    if (!(e.textContent.trim() || e.getAttribute('aria-label') || e.labels?.length)) out.push('no name ' + e.outerHTML.slice(0, 60));
    if (r.height < 24 || r.width < 24) out.push('small ' + Math.round(r.width) + 'x' + Math.round(r.height) + ' ' + e.textContent.slice(0, 30)); }
  return [...new Set(out)].slice(0, 6); }"""


def run(p, viewport, label, shots: Path, dark=False):
    api = Api()
    browser = p.chromium.launch()
    page = browser.new_page(viewport=viewport, color_scheme="dark" if dark else "light")
    errors: list[str] = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: m.type == "error" and "Failed to load resource" not in m.text and errors.append(m.text))
    page.route(f"{BASE}/api/**", api.handle)
    page.route(f"{BASE}/**", lambda r: serve(r) if "/api/" not in r.request.url else r.fallback())
    desktop = viewport["width"] > 900

    def go(user, where):
        api.user = user
        page.goto(f"{BASE}{where}")

    def fits(what):
        page.wait_for_load_state("networkidle")
        side = page.evaluate("document.documentElement.scrollWidth - innerWidth")
        found = page.evaluate(AUDIT)
        check(f"{label}: {what} fits the screen; its text, names and targets pass", side <= 0 and not found, (side, found))

    # ---- Home
    go("qa", "/")
    page.get_by_role("tab", name="Quality").wait_for()
    figure = page.locator("a.figure", has_text="Open deviations")
    check(f"{label}: a figure is the server's count, with what is late in words", "4" in figure.inner_text() and "1 overdue" in figure.inner_text() and "1 critical" in figure.inner_text(), figure.inner_text())
    alerts = page.locator(".attention")
    check(f"{label}: what needs attention is listed, gravest first, and nothing that is zero", [a.split("\n")[-1].strip() for a in alerts.locator("li").all_inner_texts()][:1] == ["critical deviation open"]
          and alerts.locator("li").count() == 3 and "recall" not in alerts.inner_text(), alerts.inner_text())
    check(f"{label}: four charts come from the records; an empty one says so", page.locator(".home-charts .chart-card").count() == 4 and page.get_by_text("Nothing to show for the period.").count() == 1)
    fits("Home")
    page.screenshot(path=str(shots / f"{label}-home.png"), full_page=True)
    page.locator('[data-panel="home-deviations"]').get_by_role("button", name="Show as table").click()
    check(f"{label}: a chart can be read as a table", page.locator('[data-panel="home-deviations"] tbody tr').count() == 12)
    page.get_by_role("tab", name="Production and laboratory").click()
    check(f"{label}: another area shows its own figures", page.locator("a.figure", has_text="Open OOS investigations").count() == 1 and page.locator("a.figure", has_text="Open deviations").count() == 0)
    page.get_by_role("tab", name="Documents").click()
    check(f"{label}: the document figures stay", page.locator("a.figure", has_text="Effective documents").count() == 1)
    alerts.get_by_role("link", name="deviation investigation overdue").click()
    page.get_by_role("link", name="DEV-2026-0002").wait_for()
    check(f"{label}: an alert opens exactly the records it counted", page.locator(".data-table tbody tr").count() == 1 and page.url.endswith("view=late"))

    go("eng", "/")
    page.get_by_role("tab", name="Engineering").wait_for()
    check(f"{label}: an engineer starts with engineering, not with quality", page.get_by_role("tab", name="Engineering").get_attribute("aria-selected") == "true")
    go("op", "/")
    page.get_by_role("heading", name="Waiting for you").wait_for()
    check(f"{label}: an operator without read rights sees no company figures, and can report", page.locator("a.figure").count() == 0 and page.locator(".attention").count() == 0
          and page.get_by_role("link", name="Report a deviation").count() == 1)
    check(f"{label}: no tile leads to a module that is closed to the person", page.get_by_role("link", name="Facility and engineering").count() == 0)
    page.get_by_role("link", name="Report a deviation").click()
    page.get_by_role("dialog").get_by_role("heading", name="Report a deviation").wait_for()
    check(f"{label}: the quick action opens the form at once", page.get_by_role("list", name="Steps of this form").locator("li").count() == 4)
    fits("the report form")
    page.get_by_role("dialog").get_by_role("button", name="Cancel").click()
    api.no_overview = True
    go("qa", "/")
    page.locator("a.figure", has_text="Effective documents").wait_for()
    check(f"{label}: without the overview Home still works", page.locator(".banner-danger").count() == 0)
    api.no_overview = False

    # ---- filters of a list
    go("qa", "/modules/quality")
    rows = page.locator(".data-table tbody tr")
    rows.first.wait_for()
    tally = page.get_by_role("group", name="Deviations by status")
    check(f"{label}: the list counts its records by status", [t.replace("\n", " ") for t in tally.get_by_role("button").all_inner_texts()] == ["All 4", "to classify 1", "under investigation 2", "awaiting approval 1", "overdue 1"], tally.inner_text())
    tally.get_by_role("button", name="under investigation").click()
    check(f"{label}: pressing one shows only those", rows.count() == 2 and tally.get_by_role("button", name="under investigation").get_attribute("aria-pressed") == "true")
    if not desktop:
        page.get_by_role("button", name="Filters", exact=True).click()
    page.get_by_label("Class", exact=True).select_option("critical")
    check(f"{label}: filters combine and stand in the address", rows.count() == 1 and "status=investigation" in page.url and "f_class=critical" in page.url, page.url)
    page.reload()
    rows.first.wait_for()
    check(f"{label}: a filtered list can be bookmarked", rows.count() == 1)
    page.get_by_role("button", name="Clear filters").click()
    check(f"{label}: clearing brings the whole list back", rows.count() == 4 and "f_class" not in page.url)
    page.get_by_label("Search", exact=True).fill("zzz")
    page.get_by_role("heading", name='No deviations match "zzz"').wait_for()
    page.get_by_role("button", name="Clear the search").click()
    rows.first.wait_for()
    fits("the list")

    few, api.devs = api.devs, [deviation(i, "investigation", "major", i % 2 == 0) for i in range(1, 501)]
    page.goto(f"{BASE}/modules/quality?view=late")
    rows.first.wait_for()
    check(f"{label}: a filter on a list the server cut says that others may exist", page.get_by_text("Only 500 records were loaded").count() == 1)
    api.devs = few

    # ---- search over records
    if not desktop:
        page.get_by_role("button", name="Find a document, record or screen").click()
    box = page.get_by_role("combobox", name="Find a document, record or screen")
    box.fill("door seal")
    page.get_by_role("option", name="CAPA-2026-0001").wait_for()
    page.keyboard.press("Enter")
    page.get_by_role("heading", name="Search", exact=True).wait_for()
    check(f"{label}: Enter lists everything found, with its kind and state", page.locator(".found-list li").count() == 1 and "CAPA" in page.locator(".found-list").inner_text() and page.url.endswith("words=door+seal"), page.url)
    page.goto(f"{BASE}/find?number=DEV-2026-0002")
    page.get_by_role("heading", name="DEV-2026-0002 Deviation 2").wait_for()
    check(f"{label}: a number opens its record at once", page.url.endswith("/deviations/d2"))
    page.goto(f"{BASE}/find?number=DEV-2020-0009")
    check(f"{label}: a number that cannot be opened is explained", page.get_by_text("No record you may read has this number").count() == 1)

    # ---- a record: where it stands, links, reassigning, history
    go("qa", "/deviations/d2")
    steps = page.get_by_role("list", name="Steps of this record").locator("li")
    steps.first.wait_for()
    check(f"{label}: the timeline says who did what and for whom it waits", steps.count() == 4 and "QA One" in steps.nth(1).inner_text() and steps.nth(2).get_attribute("aria-current") == "step" and "with Owner One" in steps.nth(2).inner_text())
    check(f"{label}: numbers in the text are links, the text is as written", page.locator("#report").get_by_role("link", name="CAPA-2026-0001").count() == 1 and "The door did not close; see SOP-0001 and CAPA-2026-0001." in page.locator("#report").inner_text())
    page.get_by_role("button", name="Reassign").click()
    dlg = page.get_by_role("dialog")
    dlg.get_by_label("Narrow the list: Investigator").fill("person 07")
    check(f"{label}: a long list of people is narrowed by typing, the choice made is kept", dlg.get_by_label("Investigator", exact=True).locator("option").count() == 3 and dlg.get_by_label("Investigator", exact=True).input_value() == "u3")
    dlg.get_by_label("Classification").select_option("critical")
    check(f"{label}: reassigning needs a reason", dlg.get_by_role("button", name="Reassign").is_disabled())
    dlg.get_by_label("Reason").fill("A released batch is affected")
    dlg.get_by_role("button", name="Reassign").click()
    page.get_by_text("Reassigned.").wait_for()
    check(f"{label}: the reason and the version read go with it", api.calls[-1][1]["reason"] == "A released batch is affected" and api.calls[-1][1]["row_version"] == 1)
    page.get_by_role("navigation", name="On this page").get_by_role("button", name="Activity history").click()
    page.get_by_role("button", name="Show the history").click()
    page.get_by_text("Reason: Planned from the deviation").wait_for()
    check(f"{label}: the history is this record's audit trail", any(a.startswith("/api/v1/audit?table_name=quality.deviation&record_id=d2") for a in api.asked))
    fits("the deviation")

    # ---- a CAPA on its own page
    go("own", "/tasks")
    row = page.locator(".task-list li", has_text="CAPA-2026-0001")
    row.wait_for()
    check(f"{label}: a task names its module and how late it is", "Quality management · CAPAs" in row.inner_text() and "overdue" in row.inner_text(), row.inner_text())
    page.get_by_role("link", name="Do CAPA-2026-0001: Replace the door seal").click()
    page.get_by_role("heading", name="CAPA-2026-0001", exact=True).wait_for()
    check(f"{label}: the task opens the CAPA itself", page.url.endswith("/capas/c1"))
    check(f"{label}: its owner cannot change the plan or cancel it", page.get_by_role("button", name="Change the plan").count() == 0 and page.get_by_role("button", name="Cancel this CAPA").count() == 0)
    check(f"{label}: history is offered only to those who may read the audit trail", page.get_by_text("Activity history").count() == 0)
    go("qa", "/capas/c1")
    page.get_by_role("button", name="Change the plan").click()
    dlg = page.get_by_role("dialog")
    dlg.get_by_label("Effectiveness check on").fill("2026-12-01")
    dlg.get_by_label("Reason").fill("The part comes later")
    check(f"{label}: a check before the due date is refused on the form", dlg.get_by_role("button", name="Save").is_disabled() and dlg.locator(".field-error").count() == 1)
    dlg.get_by_label("Due", exact=True).fill("2027-01-20")
    dlg.get_by_label("Effectiveness check on").fill("2027-04-20")
    dlg.get_by_role("button", name="Save").click()
    page.get_by_text("The plan is changed.").wait_for()
    check(f"{label}: the new dates show", page.get_by_text("20 Jan 2027").count() >= 1)
    check(f"{label}: QA who is not the owner cannot record it as done", page.get_by_role("button", name="Record as done").count() == 0)
    go("own", "/capas/c1")
    page.get_by_role("button", name="Record as done").click()
    dlg = page.get_by_role("dialog")
    dlg.get_by_label("What was done").fill("Seal replaced, work order WO-118")
    dlg.locator("input[type=file]").set_input_files({"name": "report.pdf", "mimeType": "application/pdf", "buffer": b"%PDF"})
    dlg.get_by_role("button", name="Save").click()
    dlg.get_by_text("The CAPA was changed by someone else").wait_for()
    check(f"{label}: a refusal is shown in the form and nothing typed is lost", dlg.get_by_label("What was done").input_value() == "Seal replaced, work order WO-118")
    dlg.get_by_role("button", name="Save").dblclick()
    page.get_by_text("CAPA-2026-0001 recorded as done.").wait_for()
    sent = [b for a, b in api.calls if a.endswith("/implement")]
    check(f"{label}: the evidence goes with it, sent once, and a double press saves once", len(sent) == 2 and sent[-1]["evidence_file_id"] == "file1" and len([1 for a, _ in api.calls if a == "/api/v1/files"]) == 1, (len(sent), sent[-1]))
    check(f"{label}: the owner is told someone else checks it", page.get_by_text("Someone other than you, the owner").count() == 1 and page.get_by_role("button", name="Check effectiveness").count() == 0)
    go("qa", "/capas/c1")
    page.get_by_role("button", name="Check effectiveness").click()
    dlg = page.get_by_role("dialog")
    check(f"{label}: an early check is pointed out", dlg.get_by_text("The check is planned for 20 Apr 2027").count() == 1)
    dlg.get_by_label("Did it work?").select_option("no")
    dlg.get_by_label("What showed it").fill("The alarm went off again in the second week")
    dlg.get_by_role("button", name="Sign").click()
    dlg = page.get_by_role("dialog")
    dlg.get_by_label("Password").fill(PW)
    dlg.get_by_role("button", name="Sign").click()
    page.get_by_text("CAPA-2026-0001 recorded as not effective.").wait_for()
    check(f"{label}: a CAPA that did not work says what follows, and is signed", page.get_by_text("This CAPA did not work. Plan a new one").count() == 1 and page.get_by_text("Effectiveness checked by QA One").count() == 1)
    fits("the CAPA")
    page.screenshot(path=str(shots / f"{label}-capa.png"), full_page=True)
    check(f"{label}: every state-changing request carried X-Ardva-Client", api.no_header == [], api.no_header)
    check(f"{label}: no script errors", errors == [], "; ".join(errors[:3]))
    browser.close()


if __name__ == "__main__":
    shots = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("e2e/screens")
    shots.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        for size, name, dark in (((1366, 860), "desktop", False), ((820, 1100), "tablet", False), ((390, 844), "phone", True)):
            try:
                run(pw, {"width": size[0], "height": size[1]}, name, shots, dark)
            except Exception as exc:
                check(f"{name}: run finished", False, repr(exc)[:500])
    for name, ok, detail in results:
        print(("PASS " if ok else "FAIL ") + name + ("" if ok else f" :: {detail}"))
    failed = sum(1 for _, ok, _ in results if not ok)
    print(f"RESULT {len(results) - failed} passed, {failed} failed")
    sys.exit(1 if failed else 0)
