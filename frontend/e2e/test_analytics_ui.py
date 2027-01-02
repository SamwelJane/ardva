"""Browser test of the dashboards and KPI pages: tiles with value, target, state (icon and word), change and
"x of y"; charts to the agreed standards (0 to 100% for rates, whole steps from zero for counts, titled axes,
months with the year, gaps marked "No data", a table view, a month opening its records); a KPI page with its
calculation, records and a signed target change; and a KPI not measured yet showing why. Against an
in-memory stand-in API whose figures are fixed in this file."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import settled  # noqa: F401  (reads wait until the page is at rest)
from playwright.sync_api import Route, sync_playwright

sys.path.insert(0, str(Path(__file__).parent))
from test_foundation_ui import BASE, serve_static  # noqa: E402

results: list[tuple[str, bool, str]] = []
PW = "harbour-mango-violet-38"
USERS = {"dir": ("u1", "Director One", ["analytics.read"]), "head": ("u2", "Head of QA One", ["analytics.read", "kpi.target"])}
MONTHS = [f"2026-{m:02d}" for m in range(1, 13)]
RATE = [92, 95, 85, 80, 88, 93, 96, 97, None, 94, 95, 90]  # KPI-19 on-time closure, a gap in September
COUNT = [3, 5, 4, 2, 6, 1, 0, 3, 2, 4, 5, 7]  # KPI-46 batch-linked deviations


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))


def info(kid, name, unit, chart, target, not_measured=None):
    return {"id": kid, "name": name, "calculation": f"How {kid} is worked out", "unit": unit, "measured": "Month", "chart": chart,
            "note": None, "not_measured": not_measured, "dashboards": ["Exec", "QA"], "module": "quality", "target": target}


class Api:
    def __init__(self):
        self.user = "dir"
        self.target = {"kind": "min", "value": 90, "reason": None, "standard": True, "set_by_name": None}
        self.calls: list[tuple[str, dict]] = []
        self.missing_header: list[str] = []
        self.history: list[dict] = []

    dashboard_queries: list = []

    def points(self, values, kid, to="2026-11"):
        out = []
        for m, v in zip(MONTHS, values):
            if m > to:
                break
            den = 20 if v is not None else None
            out.append({"kpi": kid, "month": m, "value": v, "numerator": round(v * den / 100) if v is not None and kid == "KPI-19" else None,
                        "denominator": den if kid == "KPI-19" else None, "partial": False, "state": "met" if v and v >= 90 else "not_met",
                        "state_note": None if v is not None else "Nothing due in the period.", "note": None, "source": "records"})
        return out[-12:]

    def handle(self, route: Route):
        req = route.request
        url = urlparse(req.url)
        path, method = url.path, req.method
        q = parse_qs(url.query)
        body = json.loads(req.post_data) if req.post_data else {}
        if method != "GET" and req.headers.get("x-ardva-client") != "web":
            self.missing_header.append(path)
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
            return reply(200, {"documents_to_sign": [], "drafts": [], "templates_to_approve": [], "entries_to_verify": [],
                               "copies_to_retrieve": [], "training": [], "total": 0})
        k19 = info("KPI-19", "On-time deviation closure", "%", "Line + target", self.target)
        k46 = info("KPI-46", "Process deviation frequency", "events", "Monthly bars", {"kind": "falling", "value": None, "standard": True})
        k47 = info("KPI-47", "Equipment utilisation", "%", "Line", {"kind": "rising", "value": None, "standard": True},
                   "A line status board (hours in use) is not kept yet.")
        month = q.get("month", ["2026-11"])[0]
        if path == "/api/v1/analytics/dashboards/executive":
            self.dashboard_queries.append(q)
            dep = q.get("department", [None])[0]
            p19, p46 = self.points(RATE, "KPI-19", month), self.points(COUNT, "KPI-46", month)
            if dep:  # one department: KPI-19's records carry a department, so it has its own figure
                p19 = [{**x, "value": 50.0 if x["value"] is not None else None, "numerator": 1, "denominator": 2} for x in p19]
            nm = {"kpi": "KPI-47", "month": month, "value": None, "numerator": None, "denominator": None, "partial": False,
                  "state": "not_measured", "state_note": k47["not_measured"]}
            months = [x["month"] for x in p19]
            spec = q.get("spec", ["SP-PCM"])[0]
            return reply(200, {"code": "executive", "title": "Executive intelligence", "month": month, "department": dep,
                               "tiles": [{**k19, "value": p19[-1], "previous": p19[-2], "by_department": True},
                                         {**k46, "value": {**p46[-1], "state": "not_met"}, "previous": p46[-2], "by_department": False},
                                         {**k47, "value": nm, "previous": nm, "by_department": False}],
                               "charts": [{"kpi": k19, "points": p19}, {"kpi": k46, "points": p46}, {"kpi": k47, "points": []}],
                               "panels": [
                                   {"name": "scorecard", "kind": "stacked_h", "title": "KPI scorecard by area", "unit": "KPIs", "period": month,
                                    "categories": ["Quality", "Engineering"],
                                    "series": [{"name": "Met", "tone": "good", "values": [7, 3]}, {"name": "Not met", "tone": "critical", "values": [2, 4]},
                                               {"name": "Nothing due", "tone": "neutral", "values": [1, 0]}]},
                                   {"name": "deviations_raised_closed", "kind": "grouped", "title": "Deviations raised and closed", "unit": "deviations",
                                    "period": "12 months", "months": True, "categories": months,
                                    "series": [{"name": "Raised", "values": [4, 6, 5, 9, 7, 6, 5, 4, 6, 3, 2, 5][:len(months)]},
                                               {"name": "Closed", "values": [3, 5, 6, 4, 5, 7, 6, 5, 5, 4, 3, 4][:len(months)]}]},
                                   {"name": "deviations_by_department", "kind": "ranked", "title": "Deviations by department", "unit": "deviations",
                                    "period": "12 months", "categories": ["Packing (demo)", "Production (demo)", "QC laboratory (demo)"],
                                    "series": [{"name": "deviations", "values": [6, 21, 9]}]},
                                   {"name": "control_chart", "kind": "control", "title": f"Control chart: {spec}, Assay", "unit": "%", "period": "last 100 results",
                                    "options": [{"code": "SP-PCM", "subject": "Product P (demo)", "test_key": "assay", "test_name": "Assay", "unit": "%"},
                                                {"code": "SP-IBU", "subject": "Product I (demo)", "test_key": "assay", "test_name": "Assay", "unit": "%"}],
                                    "selected": {"code": spec, "test_key": "assay"}, "labels": [f"B{i}" for i in range(1, 11)],
                                    "values": [99.8, 100.1, 99.6, 100.3, 99.9, 100.0, 100.2, 99.7, 100.1, 103.9], "lsl": 95, "usl": 105,
                                    "summary": {"centre": 99.97, "ucl": 100.9, "lcl": 99.0, "cpk": 1.2, "ppk": 1.1, "n": 10, "baseline": 9,
                                                "min_points": 8, "flags": {"9": [1]}}}],
                               "attention": [{"title": "Open critical deviations", "records": [{"rid": "d7", "ref": "DEV-2026-0007", "kind": "deviations",
                                                                                                "detail": "Label mix-up on the packing line (demo)"}]},
                                             {"title": "Overdue CAPA", "records": []}],
                               "departments": [{"id": "dep-pack", "name": "Packing (demo)", "site": None}]})
        if path == "/api/v1/analytics/kpis/KPI-19" and method == "GET":
            pts = self.points(RATE, "KPI-19", month)
            cur = {**pts[-1], "state": "met" if (pts[-1]["value"] or 0) >= (self.target["value"] or 0) else "not_met",
                   "records": [{"rid": f"d{i}", "ref": f"DEV-2026-{i:04d}", "kind": "deviations", "in_num": i <= 18, "in_den": True, "amount": None}
                               for i in range(1, 21)], "previous": {"month": pts[-2]["month"], "value": pts[-2]["value"]}}
            return reply(200, {"kpi": {**k19, "target": self.target}, "value": cur, "series": pts, "history": self.history})
        if path == "/api/v1/analytics/kpis/KPI-19/target":
            if body["signature"]["password"] != PW:
                return reply(401, {"error": {"code": "signature_failed", "message": "The password is not correct. Nothing was signed.", "details": {}}})
            self.target = {"kind": body["kind"], "value": body["value"], "reason": body["reason"], "standard": False, "set_by_name": name}
            self.history.insert(0, {"id": "t1", "kind": body["kind"], "value": body["value"], "reason": body["reason"],
                                    "set_at": "2026-12-30T10:00:00Z", "set_by_name": name})
            return reply(200, {"kpi": "KPI-19"})
        if path == "/api/v1/analytics/kpis/KPI-19/governance":
            return reply(200, {"kpi": "KPI-19", "versions": [], "thresholds_fit": True, "target_then": [], "fingerprint": "ab12", "people": [], "departments": [],
                               "lineage": {"tables": ["quality.deviation"], "functions": [], "sources": [{"code": "quality", "name": "Quality records", "link": "/modules/quality"}]}})
        if path == "/api/v1/analytics/scorecard":
            def card(k, value, tier):
                return {"variance": None, "area": "Quality", "available": value is not None, "higher_is_better": True, "value": value, "numerator": None, "denominator": None, "partial": False, "state": "", "tier": tier,
                        "state_note": None, "previous": {"month": "2026-10", "value": None, "state": "", "tier": "no_data"}, "owner": None, "owner_department": None, "purpose": None, "version": None,
                        "warning": None, "critical": None, "definition_changed": False, "thresholds_fit": True, "by_department": True, **k}
            return reply(200, {"month": "2026-11", "areas": ["Quality"], "departments": [], "kpis": [card(k19, 95, "on_target"), card(k46, 5, "below_target"), card(k47, None, "no_data")]})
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

        as_user("dir", "/modules/analytics/executive?month=2026-11")
        page.get_by_role("heading", name="Executive intelligence").wait_for()
        tile = page.locator(".kpi-tile").first
        t = tile.text_content()
        check(f"{label}: a tile shows value, x of y, state word, target and change", "95%" in t and "19 of 20" in t and "Met" in t
              and "at least 90%" in t and "Up 1 point on Oct 26, better" in t, t)
        nm = page.locator(".kpi-tile").nth(2).text_content()
        check(f"{label}: a KPI not measured yet says why", "Not measured yet" in nm and "status board" in nm, nm)
        charts = page.locator(".chart-card:not(.panel-chart)")
        rate = charts.nth(0).locator("svg")
        check(f"{label}: a rate axis runs 0 to 100%", rate.get_by_text("0%", exact=True).count() == 1 and rate.get_by_text("100%", exact=True).count() == 1)
        check(f"{label}: axes are titled with their unit", rate.get_by_text("Share of records (%)").count() == 1)
        check(f"{label}: months carry the year", rate.get_by_text("2026", exact=True).count() == 1 and rate.get_by_text("Jan", exact=True).count() == 1)
        check(f"{label}: a month with no figure is a marked gap", rate.get_by_text("No data").count() == 1)
        check(f"{label}: the target line is labelled", rate.get_by_text("Target 90%").count() == 1)
        bars = charts.nth(1).locator("svg")
        ticks = [bars.locator("text.tick").nth(i).text_content() for i in range(bars.locator("text.tick").count())]
        nums = [x for x in ticks if x.isdigit() and len(x) < 3]
        check(f"{label}: a count axis starts at zero in whole steps", nums[:1] == ["0"] and all(int(b) - int(a) == int(nums[1]) - int(nums[0])
              for a, b in zip(nums, nums[1:])) and "8" in nums, str(nums))
        check(f"{label}: counts are drawn as bars", bars.locator("rect.bar").count() == 11)
        check(f"{label}: a count axis is titled as a count", bars.get_by_text("Events (count)").count() == 1)
        charts.nth(1).get_by_role("button", name="Show as table").click()
        check(f"{label}: the table view holds the same values", charts.nth(1).locator("tbody tr").count() == 11
              and "5 events" in charts.nth(1).locator("tbody tr").last.inner_text())
        need = page.locator("section.card").last
        check(f"{label}: needs attention lists the records themselves, linked", need.get_by_role("link", name="DEV-2026-0007").get_attribute("href") == "/deviations/d7"
              and "Label mix-up" in need.inner_text() and "Overdue CAPA (0)" in need.inner_text(), need.inner_text())
        sc = page.locator('[data-panel="scorecard"]')
        check(f"{label}: the scorecard shows each area with met, not met and nothing due", sc.locator("text.row-label").count() == 2
              and [sc.locator(".legend li").nth(i).text_content() for i in range(3)] == ["Met", "Not met", "Nothing due"]
              and sc.locator("path.fill-good").count() == 2 and sc.locator("path.fill-critical").count() == 2, sc.inner_text())
        check(f"{label}: scorecard rows end with the area's total", sc.locator("text.value-label").nth(0).text_content() == "10")
        rc = page.locator('[data-panel="deviations_raised_closed"]')
        check(f"{label}: raised and closed are grouped bars with a legend and a counted axis",
              rc.locator("path.fill-c1").count() == 11 and rc.locator("path.fill-c2").count() == 11 and rc.get_by_text("Deviations (count)").count() == 1
              and rc.locator(".legend").inner_text().split() == ["Raised", "Closed"], rc.inner_text()[:200])
        rc.locator("rect[tabindex]").nth(3).hover()
        check(f"{label}: hovering a month shows both values", "Raised: 9" in rc.locator(".tip").text_content() and "Closed: 4" in rc.locator(".tip").text_content())
        rc.get_by_role("button", name="Show as table").click()
        check(f"{label}: the panel's table holds the same values", rc.locator("tbody tr").count() == 11 and rc.locator("tbody tr").nth(3).inner_text().split()[-2:] == ["9", "4"])
        rk = page.locator('[data-panel="deviations_by_department"]')
        check(f"{label}: ranked bars are largest first", [rk.locator("text.row-label").nth(i).text_content() for i in range(3)]
              == ["Production (demo)", "QC laboratory (demo)", "Packing (demo)"])
        cc = page.locator('[data-panel="control_chart"]')
        check(f"{label}: the control chart marks the rule break and its limits", cc.locator(".point-flag").count() == 1
              and cc.get_by_text("UCL 100.9").count() == 1 and cc.get_by_text("USL 105").count() == 1 and "Cpk 1.2" in cc.inner_text())
        cc.get_by_label("Product and test").select_option("SP-IBU|assay")
        page.locator('[data-panel="control_chart"] h2', has_text="SP-IBU").wait_for()
        check(f"{label}: choosing a product and test asks for its results", api.dashboard_queries[-1].get("spec") == ["SP-IBU"]
              and api.dashboard_queries[-1].get("test") == ["assay"])
        page.screenshot(path=str(shots / f"{label}-dashboard.png"), full_page=True)
        page.get_by_label("Department", exact=True).select_option("dep-pack")
        page.get_by_text("50%").first.wait_for()
        check(f"{label}: the department filter is sent and changes the figures", api.dashboard_queries[-1].get("department") == ["dep-pack"]
              and "1 of 2" in page.locator(".kpi-tile").first.text_content())
        check(f"{label}: figures without departments are marked as site figures", "Site figure" in page.locator(".kpi-tile").nth(1).text_content()
              and "Site figure" not in page.locator(".kpi-tile").first.text_content())
        check(f"{label}: a tile opens the KPI for the same department", "department=dep-pack" in page.locator(".kpi-tile").first.get_attribute("href"))
        page.get_by_label("Department", exact=True).select_option("")
        page.get_by_text("19 of 20").first.wait_for()
        rate.get_by_role("button", name="Aug 26: 97%", exact=False).click()
        page.wait_for_url("**/analytics/kpis/KPI-19?month=2026-08")
        page.get_by_role("heading", name="On-time deviation closure").wait_for()
        check(f"{label}: a month opens the KPI for that month", "97%" in page.locator(".kpi-summary").inner_text())
        check(f"{label}: the KPI page lists the records it counts", page.get_by_role("link", name="DEV-2026-0001").count() == 1
              and page.get_by_text("18 of 20 records counted.").count() == 1)
        check(f"{label}: a director does not change targets", page.get_by_role("button", name="Change the target").count() == 0)
        as_user("head", "/analytics/kpis/KPI-19?month=2026-11")
        page.get_by_role("button", name="Change the target").click()
        dlg = page.get_by_role("dialog")
        dlg.get_by_label("Value (%)").fill("95")
        check(f"{label}: a target change needs a reason", dlg.get_by_role("button", name="Sign").is_disabled())
        dlg.get_by_label("Reason").fill("Agreed at the management review of December")
        dlg.get_by_role("button", name="Sign").click()
        page.get_by_role("dialog").get_by_label("Password").fill(PW)
        page.get_by_role("dialog").get_by_role("button", name="Sign").click()
        page.get_by_text("Target changed.").wait_for()
        sent = api.calls[-1][1]
        check(f"{label}: the new target is sent with its reason and signature", sent["value"] == 95 and sent["kind"] == "min"
              and sent["signature"]["password"] == PW, str(sent))
        check(f"{label}: the target history shows who changed it and why", page.get_by_text("Agreed at the management review of December").count() >= 1
              and "Met" in page.locator(".kpi-summary").inner_text() and "set by Head of QA One" in page.locator("section.card").nth(1).inner_text())
        as_user("dir", "/modules/analytics/kpis")
        page.get_by_role("link", name="Equipment utilisation").wait_for()
        check(f"{label}: the catalogue marks what is not measured yet", page.get_by_text("Not measured yet: A line status board").count() == 1)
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
