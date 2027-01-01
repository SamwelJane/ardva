"""Browser test of the intelligence, statistics, forecast and data quality screens and the analytics menu, on a desktop and
a phone. The stand-in API answers with real answers of the server on demo data (fixtures/intelligence.json), so a changed
answer shape shows here when the fixture is taken again."""

from __future__ import annotations

import copy
import datetime as dt
import json
import re
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import settled  # noqa: F401  (reads wait until the page is at rest)
from playwright.sync_api import Route, sync_playwright

sys.path.insert(0, str(Path(__file__).parent))
from test_foundation_ui import BASE, serve_static  # noqa: E402

results: list[tuple[str, bool, str]] = []
PW = "harbour-mango-violet-38"
DATA = json.loads((Path(__file__).parent / "fixtures" / "intelligence.json").read_text(encoding="utf8"))
DATA["operations"]["can_import"] = True
READ = ["analytics.read", "quality.read"]
USERS = {"dir": ("u1", "Director One", READ), "head": ("u2", "Head of QA One", [*READ, "kpi.target"]),
         "owner": ("u3", "System Owner One", [*READ, "system.manage", "integration.manage", "integration.import"])}
A = "/api/v1/analytics"
M = "/modules/analytics"


def check(name, ok, detail=""):
    results.append((name, bool(ok), str(detail)[:400]))


class Api:
    def __init__(self):
        self.user, self.data = "dir", copy.deepcopy(DATA)
        self.calls: list[tuple[str, dict]] = []
        self.asked: list[tuple[str, dict]] = []
        self.missing_header: list[str] = []
        self.unknown: list[str] = []

    def handle(self, route: Route):
        req, d = route.request, self.data
        url = urlparse(req.url)
        path, method, q = url.path, req.method, {k: v[0] for k, v in parse_qs(url.query).items()}
        body = json.loads(req.post_data) if req.post_data else {}
        if method != "GET":
            self.calls.append((path, body))
            if req.headers.get("x-ardva-client") != "web":
                self.missing_header.append(path)
        self.asked.append((path, q))
        uid, name, perms = USERS[self.user]

        def reply(data, status=200):
            route.fulfill(status=status, content_type="application/json", body=json.dumps(data))

        def refuse(status, code, message, fields=None):
            reply({"error": {"code": code, "message": message, "details": {"fields": fields} if fields else {}}}, status)

        if path == "/api/v1/auth/me":
            return reply({"stage": "done", "user": {"id": uid, "username": self.user, "full_name": name},
                          "tenant": {"id": "t1", "code": "ALPHA", "name": "Demo Company Alpha", "hosting": "cloud", "industry": "pharma", "time_zone": "Africa/Nairobi", "is_demo": True},
                          "permissions": perms, "modules": [{"code": "quality", "name": "Quality management", "sort": 2}, {"code": "analytics", "name": "Data analytics", "sort": 6}],
                          "session_idle_minutes": 15, "signature_needs_code": False})
        if path == "/api/v1/tasks":
            return reply({"documents_to_sign": [], "drafts": [], "templates_to_approve": [], "entries_to_verify": [], "copies_to_retrieve": [], "training": [], "total": 0})
        plain = {f"{A}/home": "home", f"{A}/insights": "insights", f"{A}/scorecard": "scorecard", f"{A}/analysis/options": "options", f"{A}/analysis": "analysis", f"{A}/analysis/pareto": "pareto",
                 f"{A}/data/quality": "quality", f"{A}/data/sources": "sources", f"{A}/data/operations": "operations", f"{A}/report-calendar": "calendar"}
        if method == "GET" and path in plain:
            return reply(d[plain[path]])
        if path == f"{A}/forecasts":
            return reply({**d["forecasts"], "kpi": d["forecasts"]["kpi"] if q.get("kpi") else None})
        if path == f"{A}/ask":
            return reply(d["ask"] if "CAPA" in body["question"] else d["ask_kpi"] if "closure" in body["question"] else {**d["ask"], "lists": [], "suggestions": []})
        if path == f"{A}/views":
            view = {"id": f"v{len(self.calls)}", "target": body["target"], "label": body.get("label")}
            if body["kind"] == "kpi":
                d["home"]["pins"][body["target"]] = view["id"]
                d["home"]["pinned"].append(next(k for k in d["home"]["headline"] if k["id"] == body["target"]))
            else:
                d["home"]["views"].append(view)
            return reply({"id": view["id"]})
        if path.startswith(f"{A}/views/") and path.endswith("/remove"):
            vid = path.split("/")[-2]
            gone = [k for k, v in d["home"]["pins"].items() if v == vid]
            d["home"]["pins"] = {k: v for k, v in d["home"]["pins"].items() if v != vid}
            d["home"]["pinned"] = [k for k in d["home"]["pinned"] if k["id"] not in gone]
            d["home"]["views"] = [v for v in d["home"]["views"] if v["id"] != vid]
            return reply({})
        if path == f"{A}/kpis/KPI-19/governance":
            if method == "GET":
                return reply(d["governance"])
            if body["signature"]["password"] != PW:
                return refuse(401, "signature_failed", "The password is not correct. Nothing was signed.")
            if body["critical_value"] is not None and body["critical_value"] > 90:
                return refuse(422, "bad_definition", "Check the values.", {"critical_value": "It must be below the target."})
            d["governance"]["versions"].insert(0, {**d["governance"]["versions"][0], "id": "n1", "version_no": 3, "purpose": body["purpose"], "warning_value": body["warning_value"],
                                                   "critical_value": body["critical_value"], "reason": body["reason"], "approved_by_name": name})
            return reply({"version": 3})
        if path == f"{A}/kpis/KPI-19":
            k = next(x for x in d["scorecard"]["kpis"] if x["id"] == "KPI-19")
            pts = [{**p, "kpi": "KPI-19", "note": None, "source": "records"} for p in d["ask_kpi"]["answer"]["points"]]
            return reply({"kpi": {**k, "chart": "Line + target", "note": None}, "value": {**pts[-1], "records": [], "previous": {"month": pts[-2]["month"], "value": pts[-2]["value"]}},
                          "series": pts, "history": [], "by_department": True})
        if path.startswith(f"{A}/data/sources/"):
            s = next(x for x in d["sources"]["sources"] if x["source"] == path.split("/")[-1])
            s |= {"owner": next(p["full_name"] for p in d["sources"]["people"] if p["id"] == body["owner_id"]), "owner_id": body["owner_id"], "max_age_days": body["max_age_days"], "note": body["note"],
                  "state": "fresh", "version": 1, "agreed_at": "2026-12-31T08:00:00Z", "agreed_by": name}
            return reply({"source": s["source"], "version": 1})
        if path == "/api/v1/governance/imports":
            return reply([] if method == "GET" else {"id": "i9"})
        if path == "/api/v1/governance/imports/i9":
            return reply({"record": {"id": "i9", "number": "IMP-2026-0009", "status": "done", "source": "erp_orders", "file_name": "orders.csv", "imported_by_name": name, "imported_at": "2026-12-31T08:00:00Z",
                                     "rows_total": 2, "rows_imported": 1, "rows_rejected": 1, "sha256": "ab" * 32},
                          "children": {"rejected": [{"line": 3, "reason": "This order is already in the system as DSP-2026-0001.", "row": {"order_ref": "SO-1"}}]}, "capas": [], "signatures": []})
        if path == "/api/v1/reports/reports":
            return reply([])
        self.unknown.append(f"{method} {path}")
        return refuse(404, "not_found", f"no stand-in for {method} {path}")


def run(viewport, label, shots: Path):
    api = Api()
    phone = viewport["width"] < 600
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport=viewport, accept_downloads=True)
        page.clock.set_fixed_time(dt.datetime(2026, 12, 31, 12, tzinfo=dt.timezone.utc))
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: m.type == "error" and "Failed to load resource" not in m.text and errors.append(m.text))
        page.route(f"{BASE}/api/**", api.handle)
        page.route(f"{BASE}/**", lambda r: serve_static(r) if "/api/" not in r.request.url else r.fallback())
        main = page.locator("main")

        def to(where, title, user=None):
            api.user = user or api.user
            page.goto(f"{BASE}{where}")
            page.get_by_role("heading", name=title, exact=True, level=1).wait_for()
            page.locator(".loading").first.wait_for(state="detached")

        def fits(what, shot=None):
            wide = page.evaluate("[document.documentElement.scrollWidth, innerWidth]")
            check(f"{label}: {what} fits the screen without scrolling sideways", wide[0] <= wide[1], wide)
            codes = sorted(set(re.findall(r"KPI-\d+", page.locator("body").inner_text())))
            check(f"{label}: {what} shows names, never KPI codes", not codes, codes)
            if shot:
                page.screenshot(path=str(shots / f"{label}-intel-{shot}.png"), full_page=True)

        def said(what, *texts):
            seen = main.inner_text()
            missing = [t for t in texts if t not in seen]
            check(f"{label}: {what}", not missing, f"missing {missing}")

        # ---- the home page
        to(M, "Intelligence home", "dir")
        page.locator(".insight").first.wait_for()
        said("the home page shows freshness, state counts and what changed", "Worked out 31 Dec 2026", "Last record change", "On target", "Below target", "What changed since Oct 26", "No longer on target:")
        strip = [int(x) for x in page.locator(".tier-strip .figure-value").all_inner_texts()]
        check(f"{label}: the state counts are the server's and cover every KPI", strip == [DATA["home"]["totals"][t] for t in ("on_target", "at_risk", "below_target", "critical", "no_data")] and sum(strip) == 63, strip)
        none = page.locator(".headline", has_text="PM compliance").inner_text()
        check(f"{label}: a KPI without a figure says No data, never zero", "No data" in none and "0%" not in none, none)
        check(f"{label}: an indicator carries value, state, target and change in words", all(t in page.locator(".headline", has_text="On-time deviation closure").inner_text() for t in ("100%", "On target", "At least 90% (+10 points)", "Same as Oct 26")))
        spark = page.locator(".headline", has_text="On-time deviation closure").locator("svg.spark").get_attribute("aria-label")
        check(f"{label}: the small line says its range in words", "12 months from" in spark and "lowest 0" in spark, spark)
        check(f"{label}: findings say what kind they are and which rule found them", page.locator(".insight").first.get_by_text("Calculated finding").count() == 1 and page.get_by_text("Recorded event").count() >= 1
              and "At least 3 breakdown work orders on the same equipment." in page.locator(".insight").first.inner_text())
        page.get_by_role("button", name="Pin On-time deviation closure").click()
        page.get_by_role("heading", name="My pins").wait_for()
        check(f"{label}: a pin is saved on the server and shows first", api.calls[-1] == (f"{A}/views", {"kind": "kpi", "target": "KPI-19"}) and page.get_by_role("button", name="Unpin On-time deviation closure").count() == 2, api.calls[-1:])
        page.get_by_role("button", name="Unpin On-time deviation closure").first.click()
        page.get_by_role("heading", name="My pins").wait_for(state="detached")
        check(f"{label}: a pin can be taken away", api.calls[-1][0].endswith("/remove"))
        fits("the home page", "home")
        page.get_by_label("Department", exact=True).select_option(index=1)
        page.wait_for_url("**department=**")
        page.locator(".insight").first.wait_for()
        dep = DATA["home"]["departments"][0]["id"]
        check(f"{label}: the department goes to the server, with the figures and the findings", all(any(a == f"{A}/{x}" and b.get("department") == dep for a, b in api.asked) for x in ("home", "insights")))
        check(f"{label}: the export keeps the filters", f"department={dep}" in page.get_by_role("link", name="Scorecard (CSV)").get_attribute("href"))

        # ---- findings and questions
        to(f"{M}/insights?month=2026-11", "Findings")
        said("the findings page explains its three kinds and says no generative AI is used", "Recorded event", "Projection", "No generative AI is used", "chance finding", "stays with you")
        page.get_by_label("Kind").select_option("event")
        page.wait_for_url("**kind=event**")
        check(f"{label}: findings are narrowed by kind", page.locator(".insight").count() == sum(i["kind"] == "event" for i in DATA["insights"]["insights"]))
        page.locator(".insight summary").first.click()
        check(f"{label}: a finding opens its records", page.locator(".insight details a").first.get_attribute("href").startswith("/engineering/assets/"))
        fits("the findings page")
        to(f"{M}/ask", "Ask a question")
        page.get_by_label("Your question").fill("on-time deviation closure last month")
        page.get_by_role("button", name="Ask", exact=True).click()
        page.locator(".answer").wait_for()
        said("an answer gives value, period, target and source", "100%", "Nov 26", "At least 90%", "Source: On-time deviation closure", "Open the records behind this figure")
        page.get_by_role("button", name="Which CAPAs are overdue?").click()
        page.get_by_role("heading", name="Overdue CAPA").wait_for()
        said("an empty list is said, not left blank", "None now.")
        page.get_by_label("Your question").fill("what is the weather")
        page.get_by_label("Your question").press("Enter")
        page.get_by_text("No KPI or list matches this question").wait_for()
        said("an unknown question gets no made-up answer", "Nothing is guessed.")
        fits("the question page", "ask")

        # ---- the catalogue
        to(f"{M}/kpis?month=2026-11", "KPI catalogue")
        page.get_by_role("link", name="Equipment utilisation").wait_for()
        said("the catalogue shows value, state, target and owner", "Not measured yet:", "Head of QA One", "Definition version 2", "None agreed", "No data")
        page.get_by_label("State").select_option("below_target")
        page.wait_for_url("**state=below_target**")
        check(f"{label}: the catalogue is narrowed by state", main.locator('a[href^="/analytics/kpis/"]').count() == sum(k["tier"] == "below_target" for k in DATA["scorecard"]["kpis"]))
        fits("the catalogue", "catalogue")

        # ---- what is agreed about a KPI
        to("/analytics/kpis/KPI-19?month=2026-11", "On-time deviation closure", "dir")
        page.get_by_role("heading", name="What is agreed about this KPI").wait_for()
        said("a KPI shows its agreed definition and where it comes from", "Shows whether investigations finish in time", "warning 95%, critical 70%", "quality.deviation", "Calculation fingerprint")
        check(f"{label}: a reader cannot agree a definition", page.get_by_role("button", name="Agree a new version").count() == 0)
        to("/analytics/kpis/KPI-19?month=2026-11", "On-time deviation closure", "head")
        page.get_by_role("button", name="Agree a new version").click()
        box = page.get_by_role("dialog")
        check(f"{label}: agreeing a definition needs a reason", box.get_by_role("button", name="Sign").is_disabled())
        box.get_by_label("Critical value").fill("99")
        box.get_by_label("Reason").fill("Agreed at the management review of December")
        box.get_by_role("button", name="Sign").click()
        page.get_by_role("dialog").get_by_label("Password").fill(PW)
        page.get_by_role("dialog").get_by_role("button", name="Sign").click()
        page.get_by_text("It must be below the target.").wait_for()
        check(f"{label}: a refused value comes back to the form, with what was typed", box.get_by_label("Reason").input_value() == "Agreed at the management review of December")
        box.get_by_label("Critical value").fill("75")
        box.get_by_role("button", name="Sign").click()
        page.get_by_role("dialog").get_by_label("Password").fill(PW)
        page.get_by_role("dialog").get_by_role("button", name="Sign").click()
        page.get_by_text("Definition agreed.").wait_for()
        page.get_by_text("critical 75%").first.wait_for()
        sent = api.calls[-1][1]
        check(f"{label}: the new version is sent signed and shown, the old ones stay", sent["critical_value"] == 75 and sent["signature"]["password"] == PW and page.get_by_text("Earlier versions").count() == 1, sent)
        fits("the KPI page", "kpi")

        # ---- statistics
        to(f"{M}/statistics", "Statistical analysis", "dir")
        page.get_by_label("Series").last.select_option("kpi:KPI-19")
        page.wait_for_url("**series=kpi%3AKPI-19**")
        page.locator(".trend-chart").wait_for()
        said("an analysis gives its readings in words, with what is left out", "3 points broke a run rule", "No trend can be shown", "percentage points", "left out, not counted as zero", "do not look normally distributed")
        check(f"{label}: the control chart marks its signals", page.locator(".trend-chart .point-flag").count() == 3)
        ticks = page.locator(".trend-chart .tick").all_text_contents()
        check(f"{label}: the axis of a percentage ends at 100", "100" in ticks and "120" not in ticks and "-20" not in ticks, ticks)
        check(f"{label}: the histogram holds every value once", sum(b["n"] for b in DATA["analysis"]["shape"]["bins"]) == 12 and page.locator(".analysis-card", has_text="Spread of the values").locator("rect.fill-c1").count() == len(DATA["analysis"]["shape"]["bins"]))
        page.locator(".analysis-card", has_text="Spread of the values").locator("rect[tabindex]").first.focus()
        check(f"{label}: the keyboard shows a bar's figures", "3 months" in page.locator(".analysis-card .tip").first.text_content())
        page.get_by_text("What this assumes").first.click()
        check(f"{label}: each reading names its assumptions", page.locator(".analysis-card details[open] li").first.is_visible())
        fits("the analysis", "statistics")
        page.get_by_role("button", name="Save this view").click()
        page.get_by_role("dialog").get_by_label("Name").fill("Closure on time")
        page.get_by_role("dialog").get_by_role("button", name="Save").click()
        page.get_by_text("Saved. You find it on the Intelligence home page.").wait_for()
        check(f"{label}: a saved view keeps the choices, not the figures", api.calls[-1][1]["target"].startswith(f"{M}/statistics?series=") and set(api.calls[-1][1]) == {"kind", "target", "label"}, api.calls[-1])
        page.get_by_role("tab", name="Pareto").click()
        page.get_by_role("heading", name="Deviations by kind").wait_for()
        rows = DATA["pareto"]["rows"]
        check(f"{label}: the Pareto chart prints counts with the running share", f"{rows[0]['value']:g} · {rows[0]['cumulative']:.0f}% in all" in main.locator(".panel-chart svg").first.text_content(), main.locator(".panel-chart svg").first.text_content())
        page.get_by_text("The figures", exact=True).click()
        check(f"{label}: the Pareto figures are in a table too", main.locator("tbody tr").count() == len(rows))
        fits("the Pareto chart")

        # ---- forecasts
        to(f"{M}/forecasts?kpi=KPI-19", "Forecasts")
        page.get_by_role("heading", name="On-time deviation closure").wait_for()
        said("a forecast says it is not for GMP decisions, its range and what is missing", "For planning, not for GMP decisions.", "They are not in your AI register", "likely between", "No projection. A forecast needs at least 10 months", "Too few to say")
        chart = page.locator(".forecast-chart").first
        check(f"{label}: projected months are hollow points with a range, apart from the record", chart.locator(".ahead").count() == 3 and chart.locator(".point.partial").count() == 3 and chart.get_by_text("Projected").count() == 1)
        page.get_by_text("Method and figures").first.click()
        said("a forecast shows how well its method did", "the average miss was", "for repeating the last value")
        fits("the forecasts", "forecasts")

        # ---- data quality, sources, operations
        to(f"{M}/data-quality", "Data quality and sources")
        page.get_by_text("checks found something").wait_for()
        said("a check says what it found and which KPIs it weakens", "Deviations without a place", "74", "Repeat deviation rate", "never count as repeats")
        page.get_by_text("The first 3").click()
        check(f"{label}: a check lists its records", page.locator(".check-card details a").first.get_attribute("href").startswith("/deviations/"))
        page.get_by_role("tab", name="Sources").click()
        page.get_by_role("link", name="Quality records").wait_for()
        check(f"{label}: a reader sees the owners but cannot set them", "Head of QA One" in main.inner_text() and page.get_by_role("button", name="Set the owner of Batch records").count() == 0)
        fits("the sources", "sources")
        to(f"{M}/data-quality?tab=sources", "Data quality and sources", "owner")
        page.get_by_role("button", name="Set the owner of Batch records").click()
        box = page.get_by_role("dialog")
        box.get_by_label("Owner").last.select_option(index=1)
        box.get_by_label("A change is expected at least every").fill("3")
        box.get_by_label("Reason").fill("Agreed with production")
        box.get_by_role("button", name="Save").click()
        page.get_by_text("Batch records: saved.").wait_for()
        check(f"{label}: a source's owner and age limit are saved with a reason", api.calls[-1][0].endswith("/data/sources/prod") and api.calls[-1][1]["max_age_days"] == 3 and api.calls[-1][1]["reason"] == "Agreed with production", api.calls[-1])
        to(f"{M}/operations", "Data operations")
        page.get_by_role("link", name="IMP-2026-0002").wait_for()
        said("operations shows rejected rows, messages given up on and keys about to end", "already in the system are refused", "1 of 2", "12 days left", "Messages given up on (1)")
        check(f"{label}: the rejected rows can be downloaded", page.get_by_role("link", name="Rejected rows").first.get_attribute("href").endswith("/rejected"))
        fits("data operations", "operations")

        # ---- importing a file chosen from the computer
        page.get_by_role("link", name="Import a file").click()
        box = page.get_by_role("dialog")
        box.get_by_label("Choose a CSV file").set_input_files({"name": "orders.csv", "mimeType": "text/csv", "buffer": "\ufefforder_ref,quantity\nSO-1,5\n".encode()})
        page.wait_for_function("document.querySelector('dialog textarea').value !== ''")
        check(f"{label}: a chosen file fills the name and the text, without its byte mark", box.get_by_label("File name").input_value() == "orders.csv" and box.get_by_label("File contents").input_value() == "order_ref,quantity\nSO-1,5\n")
        box.get_by_label("Choose a CSV file").set_input_files({"name": "book.xlsx", "mimeType": "application/zip", "buffer": b"PK\x03\x04\xff\xfe\x80"})
        box.get_by_text("This is not a UTF-8 text file").wait_for()
        check(f"{label}: a file that is not text is refused with what to do", box.get_by_label("File name").input_value() == "orders.csv")
        box.locator("select").first.select_option(index=1)
        box.get_by_role("button", name="Save").click()
        page.wait_for_url("**/governance/imports/i9")
        page.get_by_role("heading", name="Correct and import again").wait_for()
        check(f"{label}: an import with rejected rows says how to correct them", page.get_by_role("link", name="Rejected rows (CSV)").get_attribute("href") == f"{A}/data/imports/i9/rejected")

        # ---- the report calendar
        to(f"{M}/reports", "Numbered reports")
        page.get_by_role("heading", name="Which periods have their report").wait_for()
        check(f"{label}: the calendar shows which months have their report", page.locator(".calendar-strip li").count() == 13 and page.get_by_role("link", name="RPT-512-2026-10").count() == 1 and page.locator(".calendar-strip").get_by_text("No report").count() == 12)
        fits("the reports page")

        # ---- the menu
        nav = page.get_by_role("navigation", name="Main")
        if phone:
            page.get_by_role("button", name="Menu").click()
        fold = nav.get_by_role("button", name="Operational analytics")
        shut = nav.get_by_role("button", name="Validation and data integrity")
        check(f"{label}: long menu sections open and close", fold.get_attribute("aria-expanded") == "true" and shut.get_attribute("aria-expanded") == "false" and nav.get_by_role("link", name="Validation protocols").count() == 0)
        fold.click()
        shut.focus()
        shut.press("Enter")
        nav.get_by_role("link", name="Validation protocols").wait_for()
        page.reload()
        page.get_by_role("heading", name="Numbered reports", exact=True, level=1).wait_for()
        if phone:
            page.get_by_role("button", name="Menu").click()
        nav.get_by_role("link", name="Validation protocols").wait_for()
        check(f"{label}: the menu remembers what was open", nav.get_by_role("button", name="Operational analytics").get_attribute("aria-expanded") == "false" and nav.get_by_role("link", name="Reliability").count() == 0)
        check(f"{label}: the page's own place stays visible and marked", nav.get_by_role("link", name="Numbered reports").get_attribute("aria-current") == "page")
        nav.get_by_role("button", name="Performance management").click()
        check(f"{label}: a closed section still shows where you are", nav.get_by_role("link", name="Numbered reports").is_visible() and nav.get_by_role("link", name="KPI catalogue").count() == 0)

        check(f"{label}: every state-changing request carried X-Ardva-Client", api.missing_header == [], api.missing_header)
        check(f"{label}: nothing asked for an address the server does not have", api.unknown == [], api.unknown)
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
