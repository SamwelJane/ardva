"""Browser test of the third part of facility and engineering: the overview and where its figures lead; the calendar; the work
board; utilities; reports; scanning; procedures; a planned job with its permit, checklist, hours and impact assessment; forms that
arrive filled from another page; and what a person without the permission is not offered. Against an in-memory stand-in API."""

from __future__ import annotations

import datetime as dt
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
E = "/api/v1/engineering"
USERS = {
    "plan": ("u1", "Planner One", ["eng.read", "asset.manage", "maintenance.request", "maintenance.plan"]),
    "tech": ("u2", "Technician One", ["eng.read", "maintenance.request", "maintenance.perform", "calibration.perform"]),
    "sup": ("u3", "Supervisor One", ["eng.read", "maintenance.verify", "permit.issue", "calibration.review"]),
    "val": ("u4", "Validation One", ["eng.read", "qualification.manage"]),
    "qa": ("u5", "QA One", ["eng.read", "qualification.approve"]),
    "look": ("u6", "Reader One", ["eng.read"]),
}
TODAY = dt.datetime.now(dt.timezone(dt.timedelta(hours=3))).date()  # the company of the stand-in is in Nairobi
DAY = dt.timedelta(days=1)
NOW = dt.datetime.now(dt.timezone.utc).isoformat()
COUNTS = {"assets": 28, "not_fit": 2, "out_of_service": 0, "critical_not_fit": 1, "critical": 24, "under_maintenance": 1, "awaiting_release": 0, "utilities": 1, "utilities_not_fit": 0,
          "calibration_overdue": 1, "calibration_soon": 3, "calibrated": 24, "not_qualified": 1, "qualification_soon": 0, "not_rated": 5, "no_area": 28, "calibrations_to_review": 0,
          "qualifications_to_approve": 0, "impacts_to_assess": 1, "impacts_late": 0, "impacts_to_close": 0, "maintenance_overdue": 1, "maintenance_soon": 7, "work_open": 3, "breakdowns": 1, "work_to_plan": 1,
          "on_hold": 1, "work_to_verify": 0, "work_overdue": 1, "backlog_hours": 6.5, "excursions": 2, "excursions_late": 0, "cleaning_overdue": 0, "cleanings_to_check": 0, "points_due": 0, "pest_overdue": 0,
          "waste_stored": 1, "certificates_late": 0, "permits_open": 0, "permits_over": 0, "standards": 1, "standards_expiring": 1, "areas": 2}
ASSET = {"id": "a1", "number": "FBD-01", "name": "Fluid bed dryer (demo)", "kind": "equipment", "location": "Granulation 1", "department_id": None, "manufacturer": "Maker One", "model": None, "serial_no": "GR-1",
         "gmp_critical": True, "calibration_days": 180, "status": "active", "row_version": 1, "area_id": None, "parent_id": None, "owner_id": None, "supplier_id": None, "criticality": None, "criticality_basis": None,
         "calibration_due": str(TODAY + 100 * DAY), "qualified_until": str(TODAY + 300 * DAY), "qualification": "qualified", "fit_for_use": True, "blocks": [], "warnings": ["maintenance_overdue"], "condition": "attention"}
OUT = {**ASSET, "id": "a2", "number": "DIS-01", "name": "Dissolution tester (demo)", "fit_for_use": False, "blocks": ["qualification_expired"], "warnings": [], "condition": "not_fit", "qualification": "expired"}
WORK = {"id": "w1", "number": "WO-2026-00001", "asset_id": "a1", "asset_number": "FBD-01", "asset_name": ASSET["name"], "gmp_critical": True, "criticality": None, "location": "Granulation 1", "kind": "preventive",
        "description": "Filter bag check", "plan_task": "Filter bag check", "plan_kind": "maintenance", "plan_document_id": None, "priority": "normal", "requested_by": "u1", "requested_by_name": "Planner One", "requested_at": NOW,
        "status": "open", "stage": "to_plan", "assigned_to": None, "assigned_to_name": None, "planned_at": None, "planned_on": None, "due_on": None, "planned_hours": None, "permit_needed": True, "on_hold": False,
        "hold_reason": None, "gmp_impact": None, "labour_hours": 0, "overdue": False, "impact_id": None, "contractor_id": None, "row_version": 1}
POINT = {"id": "p1", "number": "EM-0010", "name": "Compressed air dew point", "area": "Compression", "kind": "air_quality", "unit": "C", "asset_id": "a3", "alert_low": None, "alert_high": -45, "action_low": None,
         "action_high": -40, "value": -28, "level": "action", "source": "manual", "sampled_at": "2026-12-28T09:55:00+00:00", "overdue": False, "open_excursions": 1}


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))


class Api:
    def __init__(self):
        self.user = "plan"
        self.calls: list[tuple[str, dict]] = []
        self.missing_header: list[str] = []
        self.unknown: list[str] = []
        self.work = dict(WORK)
        self.checks: list[dict] = []
        self.labour: list[dict] = []
        self.permit: dict | None = None
        self.impact: dict | None = None
        self.links: list[dict] = []
        self.areas: list[dict] = []

    def handle(self, route: Route):
        req = route.request
        url = urlparse(req.url)
        path, method, q = url.path, req.method, parse_qs(url.query)
        body = json.loads(req.post_data) if req.post_data else {}
        uid, name, perms = USERS[self.user]

        def reply(status, data=None):
            route.fulfill(status=status, content_type="application/json", body="" if data is None else json.dumps(data, default=str))

        def error(status, code, message, field=None):
            reply(status, {"error": {"code": code, "message": message, "details": {"fields": {field: message}} if field else {}}})

        if method != "GET":
            self.calls.append((path, body))
            if req.headers.get("x-ardva-client") != "web":
                self.missing_header.append(path)
            if body.get("signature") and body["signature"]["password"] != PW:
                return error(401, "signature_failed", "The password or code is not correct. Nothing was signed.")
        if path == "/api/v1/auth/me":
            return reply(200, {"stage": "done", "user": {"id": uid, "username": self.user, "full_name": name},
                               "tenant": {"id": "t1", "code": "ALPHA", "name": "Demo Company Alpha", "hosting": "cloud", "industry": "pharma", "time_zone": "Africa/Nairobi", "is_demo": True},
                               "permissions": perms, "modules": [{"code": "documents", "name": "Document management", "sort": 1}, {"code": "engineering", "name": "Facility and engineering", "sort": 5}],
                               "session_idle_minutes": 15, "signature_needs_code": False})
        if path in ("/api/v1/people-directory", "/api/v1/departments"):
            return reply(200, [])
        if path == "/api/v1/overview":
            return error(404, "not_found", "the figures of the home page are not part of this test")
        if path == "/api/v1/tasks":
            t = {}
            if "permit.issue" in perms and self.permit and self.permit["status"] == "requested":
                t["permits_to_issue"] = [self.permit]
            if "qualification.manage" in perms and self.impact and self.impact["status"] == "open":
                t["impacts_to_assess"] = [self.impact]
            return reply(200, {**t, "total": sum(len(v) for v in t.values())})
        if path == "/api/v1/codes/scan":
            hit = body["code"].upper() == "FBD-01"
            return reply(200, {"outcome": "ok" if hit else "unknown", "text": body["code"], "read": {"kind": "plain", "parts": [], "number": None}, "findings": [], "pack": None, "code": None, "earlier": None, "note": None,
                               "scanned_at": "2027-01-01T08:00:00Z", "records": [{"kind": "assets", "kind_label": "Equipment", "id": "a1", "number": "FBD-01", "title": ASSET["name"], "status": None, "facts": [], "findings": [],
                                                                                "actions": [{"label": "Report a breakdown", "to": "/modules/engineering/work_orders?new=1&p_asset_number=FBD-01"}]}] if hit else []})
        rest = path.removeprefix(E + "/").split("/")
        if method == "GET" and path.startswith(E) and (out := self.read(rest, q)) is not None:
            return reply(200, out)
        if method == "POST" and path.startswith(E) and (out := self.write(rest, body, uid, name, error)) is not None:
            return reply(201 if len(rest) == 1 else 200, out) if out else None
        self.unknown.append(f"{method} {path}")
        return error(404, "not_found", f"no stand-in for {method} {path}")

    def read(self, rest, q):
        a = {**ASSET, "blocks": ["impact_to_assess"], "warnings": [], "condition": "awaiting_release", "fit_for_use": False} if self.impact and self.impact["status"] != "closed" else ASSET
        match rest:
            case ["overview"]:
                return {"counts": COUNTS, "attention": [OUT], "next": [{"kind": "maintenance", "record": "assets", "id": "a1", "ref": "FBD-01", "title": "Filter bag check", "on_date": TODAY + DAY, "late": False}],
                        "next_total": 9, "months": [{"month": f"2026-{m:02d}", "raised": m, "finished": m, "breakdowns": 1} for m in range(1, 13)]}
            case ["calendar"]:
                self.asked = q
                day = [{"kind": "calibration", "record": "assets", "id": f"c{i}", "ref": f"BAL-{i:02d}", "title": f"Calibrate balance {i}", "on_date": TODAY, "late": False} for i in range(6)]
                return {"items": [*day, {"kind": "work", "record": "work_orders", "id": "w1", "ref": WORK["number"], "title": "FBD-01: Filter bag check", "on_date": TODAY, "late": False}],
                        "late": [{"kind": "qualification", "record": "assets", "id": "a2", "ref": "DIS-01", "title": "Requalify", "on_date": TODAY - 90 * DAY, "late": True}]}
            case ["utilities"]:
                return {"utilities": [{"id": "a3", "number": "ACP-01", "name": "Air compressor (demo)", "location": "Plant room", "gmp_critical": True, "criticality": "high", "blocks": [], "warnings": ["excursion_open"],
                                       "condition": "attention", "points": [POINT]}], "other_points": []}
            case ["reports"]:
                return [{"code": "assets", "title": "Asset status", "basis": "current", "period": False}, {"code": "performance", "title": "Equipment performance", "basis": "past", "period": True},
                        {"code": "forecast", "title": "Chance of a breakdown", "basis": "forecast", "period": False}]
            case ["reports", code]:
                rows = {"assets": [{"_kind": "assets", "_id": "a2", "number": "DIS-01", "criticality": "high", "gmp_critical": True, "not_fit_because": "qualification_expired"}],
                        "performance": [{"_kind": "assets", "_id": "a1", "number": "FBD-01", "breakdowns": 2, "mtbf_days": "61.5"}],
                        "forecast": [{"_kind": "assets", "_id": "a1", "number": "FBD-01", "chance_in_30_days_pct": "41"}]}[code]
                period = code == "performance"
                return {"title": code.capitalize(), "basis": {"assets": "current", "performance": "past", "forecast": "forecast"}[code], "rows": rows, "date_from": "2026-01-01" if period else None, "date_to": "2026-12-31" if period else None,
                        "basis_text": "An estimate from five or more breakdowns, not a promise." if code == "forecast" else "Counted from the records."}
            case ["procedures"]:
                return self.links
            case ["lookups", which]:
                return {"assets": [{"id": "a1", "value": "FBD-01", "label": "FBD-01 Fluid bed dryer (demo)"}], "technicians": [{"id": "u2", "value": "u2", "label": "Technician One"}],
                        "documents": [{"id": "d1", "value": "d1", "label": "SOP-ENG-001 Preventive maintenance (demo)"}],
                        "areas": [{"id": x["id"], "value": x["id"], "label": f"{x['number']} {x['name']}"} for x in self.areas]}.get(which, [])
            case ["assets"]:
                return [a, OUT]
            case ["work_orders"]:
                return [self.work, {**WORK, "id": "w2", "number": "WO-2026-00002", "kind": "breakdown", "stage": "in_progress", "status": "in_progress", "priority": "urgent", "overdue": True, "assigned_to": "u9", "assigned_to_name": "Technician Two"},
                        {**WORK, "id": "w3", "number": "WO-2026-00003", "stage": "on_hold", "on_hold": True, "hold_reason": "Waiting for a seal"}]
            case ["areas"]:
                return self.areas
            case ["permits"]:
                return [self.permit] if self.permit else []
            case ["impacts"]:
                return [self.impact] if self.impact else []
            case ["points" | "standards" | "calibrations" | "qualifications" | "cleanings" | "stations" | "waste"]:
                return []
            case ["areas", rid]:
                return self.record(next(x for x in self.areas if x["id"] == rid), {"inside": [], "assets": [], "points": [], "documents": []})
            case ["assets", _]:
                return self.record(a, {"plans": [], "calibrations": [], "qualifications": [], "work": [], "cleaning": [], "components": [], "monitoring": [], "impacts": [], "requirements": [], "parts": [], "documents": []})
            case ["work_orders", _]:
                return self.record(self.work, {"checks": self.checks, "labour": self.labour, "permits": [self.permit] if self.permit else []}, "verified" if self.work["status"] == "verified" else None)
            case ["permits", _]:
                return self.record(self.permit, {"isolations": [{"id": f"i{n}", "seq": n + 1, **x} for n, x in enumerate(self.permit["isolations"])]}, "approved" if self.permit["status"] != "requested" else None)
            case ["impacts", _]:
                return self.record(self.impact, {"batches_made": []}, "approved" if self.impact["status"] == "closed" else None)
        return None

    @staticmethod
    def record(rec, children, signed=None):
        return {"record": rec, "children": children, "capas": [], "signatures": [{"id": "s1", "meaning": signed, "signer_name": "Signer One", "signed_at": NOW, "reason": None}] if signed else []}

    def write(self, rest, body, uid, name, error):
        w = self.work
        match rest:
            case ["areas"]:
                self.areas.append({"id": f"r{len(self.areas) + 1}", "number": body["code"].upper(), "name": body["name"], "kind": body["kind"], "grade": body["grade"], "path": body["name"], "parent_id": body["parent_id"],
                                   "active": True, "status": "active", "assets": 0, "assets_not_fit": 0, "row_version": 1})
                return {"id": self.areas[-1]["id"], "number": self.areas[-1]["number"]}
            case ["permits"]:
                if body["kind"] == "isolation" and not body["isolations"]:
                    return error(422, "bad_record", "Name every point that is isolated.", "isolations") or {}
                self.permit = {"id": "pt1", "number": "PTW-2026-0001", "status": "requested", "work_number": w["number"], "work_order_id": "w1", "work_description": w["description"], "asset_number": "FBD-01", "asset_name": ASSET["name"],
                               "location": "Granulation 1", "requested_by": uid, "requested_by_name": name, "requested_at": NOW, "overdue": False, "row_version": 1, **body}
                return {"id": "pt1", "number": "PTW-2026-0001"}
            case ["procedures"]:
                self.links.append({"id": "l1", "subject": body["subject"], "document_id": body["document_id"], "number": "SOP-ENG-001", "title": "Preventive maintenance (demo)", "version_no": 2})
                return {"id": "l1"}
            case ["work_orders", _, "plan"]:
                w.update(body, assigned_to_name="Technician One", planned_at=NOW, planned_by="u1", planned_by_name=name, stage="planned")
                self.checks = [{"id": f"k{i}", "seq": i, "item": x, "result": None, "remark": None, "done_by_name": None, "done_at": None} for i, x in enumerate(["Bags whole", "Earth clip fitted"], 1)]
            case ["work_orders", _, "start"]:
                w.update(status="in_progress", stage="in_progress", started_at=NOW)
            case ["work_orders", _, "check"]:
                next(k for k in self.checks if k["id"] == body["child_id"]).update(result=body["result"], remark=body.get("remark"), done_by_name=name)
            case ["work_orders", _, "check_rest"]:
                for k in self.checks:
                    if not k["result"]:
                        k.update(result="ok", done_by_name=name)
            case ["work_orders", _, "add_labour"]:
                self.labour.append({"id": "h1", "who": name, "outside": False, "worked_on": body["worked_on"], "hours": body["hours"], "note": None, "recorded_by_name": name})
            case ["work_orders", _, "complete"]:
                w.update(status="done", stage="done", performed_by=uid, performed_by_name=name, completed_at=NOW, work_done=body["work_done"], gmp_impact=body["gmp_impact"])
            case ["work_orders", _, "verify"]:
                w.update(status="verified", stage="verified", verified_by=uid, verified_by_name=name, verified_at=NOW, impact_id="im1", impact_number="IMP-2026-0001", impact_status="open")
                self.impact = {"id": "im1", "number": "IMP-2026-0001", "asset_id": "a1", "asset_number": "FBD-01", "asset_name": ASSET["name"], "source": "work", "source_ref": w["number"], "description": w["work_done"], "event_on": str(TODAY),
                               "status": "open", "conclusion": None, "blocks_use": True, "raised_at": NOW, "raised_by_name": name, "assessed_by": None, "overdue": False, "batches": [], "row_version": 1}
            case ["permits", _, "issue"]:
                self.permit.update(status="issued", issued_by_name=name, issued_at=NOW)
            case ["permits", _, "close"]:
                self.permit.update(status="closed", closed_by_name=name, closed_at=NOW, close_note=body["close_note"])
            case ["impacts", _, "assess"]:
                self.impact.update(status="assessed", assessment=body["assessment"], conclusion=body["conclusion"], assessed_by=uid, assessed_by_name=name, assessed_at=NOW)
            case ["impacts", _, "close"]:
                self.impact.update(status="closed", closed_by_name=name, closed_at=NOW)
            case _:
                return None
        return {"row_version": 2}


# One h1; no heading level left out; every control and link has a name; nothing wider than the screen.
SOUND = """() => { const out = [], main = document.querySelector('main') ?? document.body, seen = (e) => e.getClientRects().length > 0;
  const heads = [...main.querySelectorAll('h1,h2,h3,h4')].filter(seen).map((h) => Number(h.tagName[1]));
  if (heads.filter((x) => x === 1).length !== 1) out.push('h1: ' + heads); heads.forEach((x, i) => { if (i && x > heads[i - 1] + 1) out.push('heading level left out: ' + heads); });
  for (const e of main.querySelectorAll('button,a,input,select,textarea')) { if (!seen(e)) continue;
    const name = e.getAttribute('aria-label') || e.getAttribute('aria-labelledby') || (e.labels && e.labels.length ? e.labels[0].textContent : '') || e.textContent; if (!name.trim()) out.push('no name: ' + e.outerHTML.slice(0, 120)); }
  if (document.documentElement.scrollWidth > innerWidth) out.push('wider than the screen: ' + document.documentElement.scrollWidth); return out; }"""


def run(viewport, label, shots: Path):
    api = Api()
    phone = label == "phone"
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport=viewport)
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: m.type == "error" and "Failed to load resource" not in m.text and errors.append(m.text))
        page.route(f"{BASE}/api/**", api.handle)
        page.route(f"{BASE}/**", lambda r: serve_static(r) if "/api/" not in r.request.url else r.fallback())
        main = page.locator("main")

        def as_user(u, where):
            api.user = u
            page.goto(f"{BASE}{where}")
            page.get_by_role("heading", level=1).wait_for()

        def sound(name):
            bad = page.evaluate(SOUND)
            check(f"{label}: {name}: headings in order, every control named, no sideways scrolling", bad == [], "; ".join(bad[:4]))

        def fill(scope, pairs):
            for lab, val in pairs:
                el = scope.get_by_label(lab, exact=True)
                while el.count() == 0 and scope.get_by_role("button", name="Continue").count():
                    scope.get_by_role("button", name="Continue").click()
                el.select_option(val) if el.evaluate("e => e.tagName") == "SELECT" else el.fill(val)

        def step(button, pairs, done, sign=False):
            page.get_by_role("button", name=button, exact=True).first.click()
            dlg = page.get_by_role("dialog")
            if pairs:
                fill(dlg, pairs)
                dlg.get_by_role("button", name="Save").click()
            if sign:
                dlg.get_by_label("Password").fill(PW)
                dlg.get_by_role("button", name="Sign").click()
            page.get_by_text(done).first.wait_for()

        # ---- overview: figures lead to the records they count
        as_user("plan", "/modules/engineering")
        main.get_by_role("heading", name="Engineering overview").wait_for()
        main.get_by_text("Look at these first").first.wait_for()
        text = main.inner_text()
        check(f"{label}: the overview says what still completes the register", "28 assets have no registered area" in text and "5 GMP-critical assets have no criticality rating" in text)
        check(f"{label}: it says why an asset is not fit", "DIS-01" in text and "qualification expired" in text.lower(), text)
        sound("overview")
        page.screenshot(path=str(shots / f"{label}-overview.png"), full_page=True)
        main.get_by_role("region", name="May it be used?").get_by_role("link", name="Assets not fit for use").click()
        page.wait_for_url("**/engineering/assets?*fit_for_use=false*")
        page.get_by_text("DIS-01").first.wait_for()
        check(f"{label}: the figure opens only the assets it counts", main.get_by_text("DIS-01").count() >= 1 and main.get_by_text("FBD-01").count() == 0)
        as_user("look", "/modules/engineering")
        main.get_by_text("Look at these first").first.wait_for()
        check(f"{label}: a reader is not offered what they may not do", main.get_by_role("link", name="Report a breakdown or request work").count() == 0 and "no registered area" not in main.inner_text() and main.get_by_text("Work to plan").count() == 0)

        # ---- calendar
        as_user("plan", "/modules/engineering/calendar")
        main.get_by_role("link", name="BAL-00").wait_for()
        first = dt.date.fromisoformat(api.asked["date_from"][0])
        last = dt.date.fromisoformat(api.asked["date_to"][0])
        check(f"{label}: the calendar asks for whole weeks around the month", first.weekday() == 0 and last.weekday() == 6 and first <= TODAY.replace(day=1), f"{first} {last}")
        check(f"{label}: a full day is shortened and says by how much", main.get_by_role("link", name="BAL-05").count() == 0 and main.get_by_text("3 more", exact=True).count() == 1)
        main.get_by_text("3 more", exact=True).click()
        check(f"{label}: and opens", main.get_by_role("link", name="BAL-05").count() == 1)
        main.get_by_text("1 late").click()
        check(f"{label}: what is late from before is listed", main.get_by_role("link", name="DIS-01").is_visible())
        sound("calendar")
        page.screenshot(path=str(shots / f"{label}-calendar.png"), full_page=True)
        main.get_by_label("Kind").select_option("work")
        check(f"{label}: one kind can be shown alone", main.get_by_role("link", name="BAL-00").count() == 0 and main.get_by_role("link", name=WORK["number"]).count() == 1)
        page.get_by_role("button", name="Later month").click()
        page.wait_for_url("**month=*")
        following = (TODAY.replace(day=28) + 5 * DAY).strftime("%Y-%m")
        check(f"{label}: the month and the kind stay in the address", f"month={following}" in page.url and "kind=work" in page.url, page.url)

        # ---- board
        page.goto(f"{BASE}/modules/engineering/board")
        main.get_by_role("link", name="WO-2026-00003").wait_for()
        column = lambda n: main.get_by_role("region", name=n)  # noqa: E731
        check(f"{label}: each job stands where it is", column("To plan").get_by_text("WO-2026-00001").count() == 1 and column("On hold").get_by_text("Waiting for a seal").count() == 1 and column("In progress").get_by_text("overdue").count() == 1)
        sound("board")
        main.get_by_label("Technician").select_option("none")
        check(f"{label}: the board shows the work of one person or of no one", main.get_by_text("WO-2026-00002").count() == 0 and main.get_by_text("WO-2026-00001").count() == 1)

        # ---- utilities, reports, scanning, procedures
        page.goto(f"{BASE}/modules/engineering/utilities")
        main.get_by_role("link", name="EM-0010").wait_for()
        text = main.inner_text()
        check(f"{label}: utilities say how the readings came and that they are not live", "not a live feed" in text and "-28 C" in text and "at most -40" in text and "entered by hand" in text.lower(), text)
        sound("utilities")
        page.goto(f"{BASE}/modules/engineering/reports")
        main.get_by_role("link", name="DIS-01").wait_for()
        check(f"{label}: a report says what it rests on and gives a file", main.get_by_text("as it stands now").count() == 1 and "/reports/assets?format=csv" in (main.get_by_role("link", name="Download for a spreadsheet").get_attribute("href") or ""))
        check(f"{label}: codes are shown as words", "qualification_expired" not in main.inner_text(), main.inner_text())
        main.get_by_label("Report", exact=True).select_option("performance")
        main.get_by_label("From", exact=True).wait_for()
        main.get_by_label("Report", exact=True).select_option("forecast")
        main.get_by_text("not a promise").wait_for()
        check(f"{label}: an estimate is marked as one", main.get_by_text("forecast", exact=True).count() >= 1)
        sound("reports")
        page.goto(f"{BASE}/modules/engineering/scan")
        main.get_by_label("Code").fill("NOPE-1")
        page.keyboard.press("Enter")
        main.get_by_text("No record has this number").wait_for()
        main.get_by_label("Code").fill("fbd-01")
        page.keyboard.press("Enter")
        main.get_by_role("link", name="FBD-01").wait_for()
        sound("scan")
        main.get_by_role("link", name="Report a breakdown").click()
        dlg = page.get_by_role("dialog")
        dlg.wait_for()
        check(f"{label}: the form arrives with the asset that was scanned", dlg.get_by_label("Asset number", exact=True).input_value() == "FBD-01")
        dlg.get_by_role("button", name="Cancel").click()
        check(f"{label}: closing the form leaves the list as it was", "p_asset_number" not in page.url and "new=1" not in page.url, page.url)
        page.goto(f"{BASE}/modules/engineering/procedures")
        main.get_by_role("combobox", name="Procedure").select_option("d1")
        main.get_by_role("button", name="Link", exact=True).click()
        main.get_by_role("link", name="SOP-ENG-001").wait_for()
        check(f"{label}: a procedure is linked, not copied", main.get_by_role("link", name="SOP-ENG-001").get_attribute("href") == "/documents/d1" and main.get_by_text("version 2").count() == 1)
        sound("procedures")

        # ---- areas
        page.goto(f"{BASE}/modules/engineering/areas")
        main.get_by_role("button", name="Add an area").click()
        fill(page.get_by_role("dialog"), [("Code", "S1"), ("Name", "Main site"), ("Kind", "site")])
        check(f"{label}: a site is not asked what it stands in", page.get_by_role("dialog").get_by_label("Inside", exact=True).count() == 0)
        page.get_by_role("dialog").get_by_role("button", name="Save").click()
        page.get_by_role("heading", name="S1 Main site").wait_for()
        page.goto(f"{BASE}/modules/engineering/areas?new=1")
        fill(page.get_by_role("dialog"), [("Code", "R1"), ("Name", "Granulation 1"), ("Kind", "room"), ("Inside", "r1"), ("Cleanroom grade (optional)", "D")])
        page.get_by_role("dialog").get_by_role("button", name="Save").click()
        page.get_by_role("heading", name="R1 Granulation 1").wait_for()
        check(f"{label}: a room is saved inside its site", api.areas[1]["parent_id"] == "r1" and api.areas[1]["grade"] == "D")

        # ---- a planned job with its permit
        job = "/engineering/work_orders/w1"
        as_user("plan", job)
        step("Plan and assign", [("Technician (optional)", "u2"), ("Due (optional)", str(TODAY))], "Work planned.")
        check(f"{label}: the planner does not start it", page.get_by_role("button", name="Start the work").count() == 0)
        as_user("tech", job)
        check(f"{label}: without a permit the page says so and offers no start", page.get_by_role("button", name="Start the work").count() == 0 and page.get_by_text("waiting for a permit to work").count() == 1)
        page.get_by_role("link", name="Ask for a permit to work").click()
        dlg = page.get_by_role("dialog")
        fill(dlg, [("Kind of work", "isolation")])
        check(f"{label}: the permit knows its work order", dlg.get_by_label("Work order", exact=True).input_value() == WORK["number"])
        fill(dlg, [("Hazards", "The fan starts by itself"), ("Precautions", "Isolate, lock, try to start")])
        dlg.get_by_role("button", name="Add a point").click()
        fill(dlg.get_by_role("group", name="Point 1"), [("What is isolated", "Main switch Q1"), ("How", "Off, locked, tagged"), ("Lock or tag number (optional)", "L-7")])
        dlg.get_by_role("button", name="Continue").click()
        dlg.get_by_role("button", name="Save").click()
        page.get_by_role("heading", name="PTW-2026-0001").wait_for()
        check(f"{label}: who asks for a permit does not issue it", page.get_by_role("button", name="Issue").count() == 0)
        as_user("sup", "/")
        page.get_by_role("link", name="PTW-2026-0001").first.click()
        step("Issue", [], "Permit issued.", sign=True)
        sound("permit")
        page.goto(f"{BASE}/modules/engineering/permits")
        main.get_by_text("PTW-2026-0001").first.wait_for()
        check(f"{label}: the time of a permit is shown in the time of the company", "UTC" not in main.inner_text() and ("GMT+3" in main.inner_text() or "EAT" in main.inner_text()), main.inner_text()[-400:])
        as_user("tech", job)
        step("Start the work", [], "Work started.")
        step("Not in order", [("What was found", "Bag 3 torn, replaced")], "Recorded.")
        step("The rest is in order", [], "The rest of the checklist is answered.")
        step("Record hours", [("Hours", "2.5")], "Hours recorded.")
        sound("work order")
        page.screenshot(path=str(shots / f"{label}-work-order.png"), full_page=True)
        as_user("sup", "/engineering/permits/pt1")
        step("Close", [("Are all people, tools and locks clear?", "yes"), ("How the place was left", "Clean, locks removed")], "Permit closed.")
        as_user("tech", job)
        step("Record as done", [("Work done", "Bags checked, bag 3 replaced"), ("Does the work affect GMP (validated state, product contact, calibration)?", "yes")], "Work recorded; someone else verifies it.")

        # ---- work that affects GMP does not give the asset back before its impact is assessed
        as_user("sup", job)
        page.get_by_role("button", name="Verify and return to service").click()
        check(f"{label}: the signature says the asset still waits for its assessment", "stays out of use until its impact assessment is closed" in page.get_by_role("dialog").inner_text(), page.get_by_role("dialog").inner_text())
        page.get_by_role("dialog").get_by_label("Password").fill(PW)
        page.get_by_role("dialog").get_by_role("button", name="Sign").click()
        page.get_by_text("Work verified. The asset is not fit for use until the impact assessment is closed.").wait_for()
        page.goto(f"{BASE}/engineering/assets/a1")
        check(f"{label}: and the asset says it too", page.get_by_text("Not fit for use: impact not assessed yet.").count() == 1)
        sound("asset")
        as_user("val", "/")
        page.get_by_role("link", name="IMP-2026-0001").first.click()
        step("Assess the impact", [("Effect on the qualified state and on product", "Same type and part number; no change"), ("Conclusion", "no_effect")], "Impact assessed; QA closes it.")
        check(f"{label}: who assesses does not close", page.get_by_role("button", name="Close", exact=True).count() == 0)
        as_user("qa", "/engineering/impacts/im1")
        step("Close", [], "Impact assessment closed.", sign=True)
        sound("impact assessment")
        page.goto(f"{BASE}/engineering/assets/a1")
        check(f"{label}: closed, the asset may be used again", page.get_by_text("Not fit for use").count() == 0 and page.get_by_text("fit for use").count() >= 1)

        check(f"{label}: the menu {'opens over the page' if phone else 'stands beside the page'} with the engineering groups",
              all(page.locator("nav").get_by_text(g).count() >= 1 for g in ("Calibration and qualification", "Facilities and utilities", "Hygiene and waste")))
        check(f"{label}: every state-changing request carried X-Ardva-Client", api.missing_header == [], str(api.missing_header))
        check(f"{label}: nothing was asked that the stand-in does not know", api.unknown == [], str(api.unknown[:5]))
        check(f"{label}: no script errors", errors == [], "; ".join(errors[:3]))
        browser.close()


if __name__ == "__main__":
    shots = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("e2e/screens")
    shots.mkdir(parents=True, exist_ok=True)
    for vp, label in (({"width": 1366, "height": 860}, "desktop"), ({"width": 390, "height": 844}, "phone")):
        try:
            run(vp, label, shots)
        except Exception as exc:
            check(f"{label}: run finished", False, repr(exc)[:600])
    for name, ok, detail in results:
        print(("PASS " if ok else "FAIL ") + name + ("" if ok else f" :: {detail}"))
    failed = sum(1 for _, ok, _ in results if not ok)
    print(f"RESULT {len(results) - failed} passed, {failed} failed")
    sys.exit(1 if failed else 0)
