"""Browser test of the engineering screens: an asset registered and shown not
fit for use until calibrated; a calibration with its readings, out of
tolerance with its deviation, reviewed with a signature; a PQ with its
validity approved by QA; preventive work raised from a plan, done and
verified; a breakdown reported and returned to service with a signature; and
the reliability table. Against an in-memory stand-in API."""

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
USERS = {
    "plan": ("u1", "Planner One", ["eng.read", "asset.manage", "maintenance.request"]),
    "tech": ("u2", "Technician One", ["eng.read", "maintenance.request", "maintenance.perform", "calibration.perform", "qualification.manage"]),
    "sup": ("u3", "Supervisor One", ["eng.read", "maintenance.request", "maintenance.verify", "calibration.review", "qualification.approve",
                                     "em.close", "cleaning.verify"]),
    "micro": ("u4", "Microbiologist One", ["eng.read", "em.manage", "em.assess", "em.record", "cleaning.record", "waste.manage"]),
}


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))


class Api:
    def __init__(self):
        self.user = "plan"
        self.recs: dict[str, dict] = {}
        self.plans: list[dict] = []
        self.sigs: dict[str, list] = {}
        self.calls: list[tuple[str, dict]] = []
        self.missing_header: list[str] = []
        self.results: list[dict] = []

    def handle(self, route: Route):
        req = route.request
        path, method = urlparse(req.url).path, req.method
        body = json.loads(req.post_data) if req.post_data else {}
        if method != "GET" and req.headers.get("x-ardva-client") != "web":
            self.missing_header.append(path)
        uid, name, perms = USERS[self.user]

        def reply(status, data=None):
            route.fulfill(status=status, content_type="application/json", body="" if data is None else json.dumps(data))

        def error(status, code, message, field=None):
            reply(status, {"error": {"code": code, "message": message, "details": {"fields": {field: message}} if field else {}}})

        if method != "GET":
            self.calls.append((path, body))
        parts = path.split("/")
        if path == "/api/v1/auth/me":
            return reply(200, {"stage": "done", "user": {"id": uid, "username": self.user, "full_name": name},
                               "tenant": {"id": "t1", "code": "ALPHA", "name": "Demo Company Alpha", "hosting": "cloud",
                                          "industry": "pharma", "time_zone": "Africa/Nairobi", "is_demo": True},
                               "permissions": perms, "modules": [{"code": "engineering", "name": "Facility and engineering", "sort": 5}],
                               "session_idle_minutes": 15, "signature_needs_code": False})
        if path == "/api/v1/tasks":
            t: dict[str, list] = {}
            a = self.recs.get("assets")
            if "calibration.perform" in perms and a and not a.get("calibration_due"):
                t["calibrations_due"] = [{"id": a["id"], "number": a["number"], "name": a["name"], "due": None}]
            c = self.recs.get("calibrations")
            if "calibration.review" in perms and c and c["status"] == "recorded":
                t["calibrations_to_review"] = [c]
            w = self.recs.get("work_orders")
            if "maintenance.verify" in perms and w and w["status"] == "done":
                t["work_to_verify"] = [w]
            return reply(200, {"documents_to_sign": [], "drafts": [], "templates_to_approve": [], "entries_to_verify": [],
                               "copies_to_retrieve": [], "training": [], **t, "total": sum(len(v) for v in t.values())})
        if path in ("/api/v1/people-directory", "/api/v1/departments", "/api/v1/quality/suppliers"):
            return reply(200, [])
        if path == "/api/v1/engineering/reliability":
            return reply(200, [{"asset_id": "assets1", "number": "TP-01", "name": "Tablet press", "failures": 6, "downtime_hours": 31.5,
                                "mtbf_hours": 1454.8, "mttr_hours": 5.25, "availability": 0.9964, "method": "weibull_mrr",
                                "weibull_shape": 2.1, "weibull_scale_hours": 1620.4}])
        if len(parts) >= 5 and parts[3] == "engineering":
            kind = parts[4]
            if kind == "lookups":
                return reply(200, [])  # nothing registered to choose from: numbers are typed
            if len(parts) == 5 and method == "GET":
                return reply(200, [self.recs[kind]] if kind in self.recs else [])
            if len(parts) == 5:
                return self.create(kind, body, uid, name, reply, error)
            rec = self.recs[kind]
            if len(parts) == 6:
                ch = {"assets": {"plans": self.plans, "calibrations": [], "qualifications": [], "work": []},
                      "calibrations": {"points": [{**p, "seq": i + 1} for i, p in enumerate(rec.get("points", []))]},
                      "points": {"results": list(reversed(self.results)),
                                 "trend": [{"n": len(self.results), "points": [{"label": r["sampled_at"], "value": r["value"], "level": r["level"],
                                                                                "rules": [1] if r["value"] > 6 else []} for r in self.results]}]}}.get(kind, {})
                return reply(200, {"record": rec, "children": ch, "capas": [], "signatures": self.sigs.get(kind, [])})
            return self.act(kind, rec, parts[6], body, uid, name, reply, error)
        return error(404, "not_found", f"no stand-in for {method} {path}")

    def create(self, kind, body, uid, name, reply, error):
        rec = {"id": f"{kind}1", "row_version": 1, **body}
        if kind == "assets":
            rec.update(number=body["number"].upper(), status="active", fit_for_use=False, calibration_due=None, qualification="not_qualified",
                       qualified_until=None, calibration_days=int(body["calibration_days"]) if body["calibration_days"] else None)
        elif kind == "calibrations":
            pts = [{k: (float(v) if k in ("nominal", "as_found", "as_left", "tolerance") and v is not None else v) for k, v in p.items()}
                   for p in body["points"]]
            out = any(abs(p["as_found"] - p["nominal"]) > p["tolerance"] for p in pts)
            if out and not body.get("deviation_ref"):
                return error(422, "deviation_needed", "Out of tolerance as found: give the deviation number.", "deviation_ref")
            rec.update(number="CAL-2026-00001", points=pts, result="out_of_tolerance" if out else "pass", as_left_ok=True, status="recorded",
                       performed_by=uid, performed_by_name=name, asset_name="Tablet press", asset_number=body["asset_number"].upper())
        elif kind == "qualifications":
            rec.update(number="QUAL-2026-001", status="draft", author_id=uid, author_name=name, asset_name="Tablet press",
                       asset_number=body["asset_number"].upper())
        elif kind == "points":
            rec.update(number=body["code"].upper(), code=body["code"].upper(), status="active", active=True)
        elif kind == "cleanings":
            rec.update(number="CLN-2026-00001", status="done", done_by=uid, done_by_name=name, done_at="2026-12-30T07:00:00Z",
                       asset_number="TP-01", asset_name="Tablet press")
        elif kind == "waste":
            rec.update(number="WST-2026-0001", status="stored", recorded_by_name=name, recorded_at="2026-12-30T07:00:00Z")
        elif kind == "work_orders":
            rec.update(number="WO-2026-00002", status="open", gmp_critical=True, asset_name="Tablet press", asset_number="TP-01",
                       requested_by_name=name, requested_at="2026-12-30T08:00:00Z")
        self.recs[kind] = rec
        return reply(201, {"id": rec["id"], "number": rec["number"]})

    def act(self, kind, rec, action, body, uid, name, reply, error):
        if "signature" in body and body["signature"]:
            if body["signature"]["password"] != PW:
                return error(401, "signature_failed", "The password or code is not correct. Nothing was signed.")
            self.sigs.setdefault(kind, []).append({"id": f"s{len(self.calls)}", "meaning": "verified" if action == "verify" else "approved",
                                                   "signer_name": name, "signed_at": "2026-12-30T10:00:00Z", "reason": None})
        rec["row_version"] += 1
        if (kind, action) == ("assets", "add_plan"):
            self.plans.append({"id": "pm1", "task": body["task"], "interval_days": int(body["interval_days"]), "next_due": body["next_due"],
                               "active": True, "open_work": None, "overdue": False, "row_version": 1})
        elif (kind, action) == ("assets", "raise_pm"):
            self.plans[0]["open_work"] = "WO-2026-00001"
            return reply(201, {"id": "wo-pm", "number": "WO-2026-00001"})
        elif (kind, action) == ("calibrations", "review"):
            rec.update(status="approved" if body["approve"] else "rejected", reviewed_by_name=name)
            a = self.recs["assets"]
            a.update(calibration_due="2027-06-28", fit_for_use=True)
        elif (kind, action) == ("qualifications", "decide"):
            rec.update(status="approved", approved_by_name=name)
        elif (kind, action) == ("points", "record"):
            v = float(body["value"])
            level = "action" if v > float(rec["action_high"]) else "alert" if rec.get("alert_high") and v > float(rec["alert_high"]) else "within"
            self.results.append({"id": f"r{len(self.results)}", "sampled_at": f"2026-12-{10 + len(self.results):02d}T08:00:00Z", "value": v,
                                 "level": level, "excursion": "none" if level == "within" else "open", "entered_by_name": name,
                                 "assessed_by": None, "row_version": 1})
            return reply(201, {"id": self.results[-1]["id"], "level": level})
        elif (kind, action) == ("points", "assess"):
            r = next(x for x in self.results if x["id"] == body["child_id"])
            if r["level"] == "action" and not body.get("deviation_ref"):
                return error(422, "deviation_needed", "Give the deviation number.", "deviation_ref")
            r.update(excursion="assessed", assessed_by=uid, assessment=body["assessment"], deviation_ref=body["deviation_ref"])
        elif (kind, action) == ("points", "close"):
            next(x for x in self.results if x["id"] == body["child_id"]).update(excursion="closed")
        elif (kind, action) == ("cleanings", "check"):
            rec.update(status="checked" if body["clean"] else "failed", checked_by_name=name, clean_until="2027-01-02T10:00:00Z", expired=False)
        elif (kind, action) == ("waste", "hand_over"):
            if rec["category"] != "general" and not body.get("consignment_note"):
                return error(422, "consignment_needed", "This waste leaves with its consignment note.", "consignment_note")
            rec.update(status="handed_over", contractor=body["contractor"], consignment_note=body["consignment_note"])
        elif (kind, action) == ("waste", "close"):
            rec.update(status="closed", certificate_ref=body["certificate_ref"])
        elif (kind, action) == ("work_orders", "start"):
            rec.update(status="in_progress", assigned_to_name=name)
        elif (kind, action) == ("work_orders", "complete"):
            if body.get("gmp_impact") is None:
                return error(422, "bad_record", "Say whether the work affects GMP.", "gmp_impact")
            rec.update(status="done", performed_by=uid, performed_by_name=name, work_done=body["work_done"], failure_cause=body["failure_cause"],
                       gmp_impact=body["gmp_impact"])
        elif (kind, action) == ("work_orders", "verify"):
            if not body.get("signature"):
                return error(422, "signature_needed", "Returning a GMP-critical asset to service needs a signature.")
            rec.update(status="verified", verified_by_name=name, downtime_hours=5.1)
        return reply(200, {"row_version": rec["row_version"]})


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

        def fill(scope, pairs):
            for lab, val in pairs:
                el = scope.get_by_label(lab, exact=True)
                while el.count() == 0 and scope.get_by_role("button", name="Continue").count():
                    scope.get_by_role("button", name="Continue").click()  # a long form asks in steps
                if el.evaluate("e => e.tagName") == "SELECT":
                    el.select_option(val)
                else:
                    el.fill(val)

        def dialog_fill(pairs, button="Save"):
            dlg = page.get_by_role("dialog")
            fill(dlg, pairs)
            while button == "Save" and dlg.get_by_role("button", name="Continue").count():
                dlg.get_by_role("button", name="Continue").click()
            dlg.get_by_role("button", name=button).click()

        def sign():
            dlg = page.get_by_role("dialog")
            dlg.get_by_label("Password").fill(PW)
            dlg.get_by_role("button", name="Sign").click()

        # ---- asset and its plan
        as_user("plan", "/modules/engineering/assets")
        page.get_by_role("button", name="Register an asset").click()
        dialog_fill([("Asset number", "tp-01"), ("Name", "Tablet press"), ("Kind", "equipment"), ("Location", "Compression 1"),
                     ("GMP-critical (affects product quality; needs qualification)", "yes"), ("Calibration interval (days) (optional)", "180")])
        page.get_by_role("heading", name="TP-01 Tablet press").wait_for()
        sent = next(b for pth, b in api.calls if pth == "/api/v1/engineering/assets")
        check(f"{label}: GMP-critical is sent as a yes/no", sent["gmp_critical"] is True and sent["calibration_days"] == "180", str(sent))
        check(f"{label}: an uncalibrated asset is shown not fit for use", page.get_by_text("Not fit for use: see calibration").count() == 1)
        page.get_by_role("button", name="Add a plan").click()
        dialog_fill([("Task", "Lubricate and check punches"), ("Every (days)", "30")])
        page.get_by_text("Maintenance planned.").wait_for()
        page.get_by_role("button", name="Raise the work order").click()
        page.get_by_text("Work order raised.").wait_for()
        check(f"{label}: the plan shows its open work", page.get_by_text("WO-2026-00001").count() == 1)

        # ---- calibration out of tolerance, reviewed
        as_user("tech", "/")
        page.get_by_role("link", name="Calibrate TP-01 Tablet press: never calibrated").wait_for()
        page.goto(f"{BASE}/modules/engineering/calibrations")
        page.get_by_role("button", name="Record a calibration").click()
        dlg = page.get_by_role("dialog")
        fill(dlg, [("Asset number", "TP-01"), ("Reference standard and certificate", "Force gauge FG-2, certificate 2026-10")])
        dlg.get_by_role("button", name="Add a point").click()
        fill(dlg.get_by_role("group", name="Point 1"), [("Nominal", "100"), ("As found", "100.6"), ("Tolerance (±)", "0.5"),
                                                         ("As left (after adjustment) (optional)", "100.1")])
        dlg.get_by_role("button", name="Save").click()
        dlg.get_by_text("Out of tolerance as found: give the deviation number.").first.wait_for()
        fill(dlg, [("Deviation number (optional)", "DEV-2026-0040")])
        dlg.get_by_role("button", name="Save").click()
        page.get_by_role("heading", name="CAL-2026-00001 TP-01 Tablet press").wait_for()
        check(f"{label}: the out-of-tolerance reading is marked", page.get_by_text("Out of tolerance as found: impact assessed under DEV-2026-0040.").count() == 1
              and page.locator("td .chip-bad").count() >= 1)
        check(f"{label}: the technician does not review", page.get_by_role("button", name="Approve").count() == 0)
        as_user("sup", "/")
        page.get_by_role("link", name="Review calibration CAL-2026-00001 of TP-01 by Technician One").click()
        page.get_by_role("button", name="Approve").click()
        sign()
        page.get_by_text("Calibration approved.").wait_for()

        # ---- PQ with its validity
        as_user("tech", "/modules/engineering/qualifications")
        page.get_by_role("button", name="Record a qualification").click()
        dlg = page.get_by_role("dialog")
        fill(dlg, [("Asset number", "TP-01"), ("Stage", "iq")])
        check(f"{label}: an IQ has no validity date", dlg.get_by_label("Valid until", exact=True).count() == 0)
        fill(dlg, [("Stage", "pq"), ("Protocol", "PQP-TP-01"), ("Report", "PQR-TP-01"), ("Executed on", "2026-12-20"), ("Outcome", "pass"),
                   ("Valid until", "2027-12-20"), ("Summary of the results", "Three consecutive batches met every criterion")])
        dlg.get_by_role("button", name="Save").click()
        page.get_by_role("heading", name="QUAL-2026-001 PQ of TP-01 Tablet press").wait_for()
        as_user("sup", "/engineering/qualifications/qualifications1")
        page.get_by_role("button", name="Approve").click()
        check(f"{label}: approval names the stage and report", "PQ of TP-01 (pass), report PQR-TP-01" in page.get_by_role("dialog").inner_text())
        sign()
        page.get_by_text("Qualification approved.").wait_for()

        # ---- breakdown, returned to service with a signature
        as_user("plan", "/modules/engineering/work_orders")
        page.get_by_role("button", name="Report a breakdown or request work").click()
        dlg = page.get_by_role("dialog")
        fill(dlg, [("Asset number", "TP-01"), ("Kind", "breakdown"), ("When it failed", "2026-12-30T06:30"),
                   ("What is wrong or needed", "Press stopped with a feeder fault"), ("Priority", "urgent")])
        dlg.get_by_role("button", name="Save").click()
        page.get_by_role("heading", name="WO-2026-00002 TP-01 Tablet press").wait_for()
        sent = next(b for pth, b in api.calls if pth == "/api/v1/engineering/work_orders")
        check(f"{label}: the failure time is sent in UTC", sent["failed_at"].endswith("Z") and sent["change_ref"] is None, str(sent))
        as_user("tech", "/engineering/work_orders/work_orders1")
        page.get_by_role("button", name="Start the work").click()
        page.get_by_text("Work started.").wait_for()
        page.get_by_role("button", name="Record as done").click()
        dialog_fill([("Work done", "Replaced the feeder motor; guard refitted"), ("Cause of the failure (optional)", "Worn motor bearing"),
                     ("Does the work affect GMP (validated state, product contact, calibration)?", "no")])
        page.get_by_text("Work recorded; someone else verifies it.").wait_for()
        check(f"{label}: the technician does not verify", page.get_by_role("button", name="Verify and return to service").count() == 0)
        as_user("sup", "/")
        page.get_by_role("link", name="Verify WO-2026-00002 on TP-01").click()
        page.get_by_role("button", name="Verify and return to service").click()
        check(f"{label}: a GMP-critical asset is returned to service with a signature", "return it to GMP use" in page.get_by_role("dialog").inner_text())
        sign()
        page.get_by_text("Work verified; the asset is back in service.").wait_for()
        page.evaluate("window.scrollTo(0,0)")
        page.screenshot(path=str(shots / f"{label}-work-order.png"), full_page=True)

        # ---- monitoring and an excursion
        as_user("micro", "/modules/engineering/points")
        page.get_by_role("button", name="Set up a point").click()
        dlg = page.get_by_role("dialog")
        fill(dlg, [("Code", "B1-SP-01"), ("What is measured where", "Settle plate at the filling needles"), ("Area or room", "Room B1"),
                   ("Grade", "B"), ("Measurement", "viable"), ("Unit", "CFU/4 h"), ("Limits", "upper")])
        check(f"{label}: only upper limits are asked for an upper-limit point", dlg.get_by_label("Lower action limit", exact=True).count() == 0)
        fill(dlg, [("Upper alert limit (optional)", "3"), ("Upper action limit", "5")])
        dlg.get_by_role("button", name="Continue").click()
        check(f"{label}: the entries are shown before they are saved", "Settle plate at the filling needles" in dlg.inner_text() and "Grade B" in dlg.inner_text())
        dlg.get_by_role("button", name="Save").click()
        page.get_by_role("heading", name="B1-SP-01 Settle plate at the filling needles").wait_for()
        for v in ["1", "0", "7"]:
            page.get_by_role("button", name="Record a reading").click()
            dialog_fill([("Reading", v)])
            page.get_by_text("Reading recorded.").wait_for()
        page.locator(".trend-chart svg").wait_for()
        check(f"{label}: the trend shows the limits", page.locator(".trend-chart").get_by_text("Action 5").count() == 1)
        check(f"{label}: the action reading is marked", page.get_by_text("action", exact=True).count() >= 1)
        page.get_by_role("button", name="Assess").click()
        dlg = page.get_by_role("dialog")
        fill(dlg, [("Cause and impact on product", "Operator intervention at the needles; isolate identified")])
        check(f"{label}: an action excursion needs its deviation", dlg.get_by_role("button", name="Save").is_disabled())
        dialog_fill([("Deviation number", "DEV-2026-0050")])
        page.get_by_text("Excursion assessed; QA closes it.").wait_for()
        check(f"{label}: the assessor does not close", page.get_by_role("button", name="Close", exact=True).count() == 0)
        as_user("sup", "/engineering/points/points1")
        page.get_by_role("button", name="Close", exact=True).click()
        sign()
        page.get_by_text("Excursion closed.").wait_for()
        page.screenshot(path=str(shots / f"{label}-monitoring.png"), full_page=True)

        # ---- cleaning and waste
        as_user("micro", "/modules/engineering/cleanings")
        page.get_by_role("button", name="Record cleaning").click()
        dlg = page.get_by_role("dialog")
        fill(dlg, [("Equipment or room (asset number)", "TP-01"), ("Cleaning", "change_over")])
        check(f"{label}: a change-over asks the previous product", dlg.get_by_label("Previous product", exact=True).count() == 1)
        dialog_fill([("Previous product", "Product A (demo)"), ("SOP", "SOP-ENG-010"), ("Clean hold time (hours)", "72")])
        page.get_by_role("heading", name="CLN-2026-00001 TP-01 Tablet press").wait_for()
        check(f"{label}: the cleaner does not check their cleaning", page.get_by_role("button", name="Visibly clean").count() == 0)
        as_user("sup", "/engineering/cleanings/cleanings1")
        page.get_by_role("button", name="Visibly clean").click()
        page.get_by_text("Cleaning checked; the hold time has started.").wait_for()
        as_user("micro", "/modules/engineering/waste")
        page.get_by_role("button", name="Record waste").click()
        dialog_fill([("Category", "pharmaceutical"), ("What it is", "Rejected tablets (demo)"), ("Quantity", "25"), ("Unit", "kg"),
                     ("Stored at", "Waste store")])
        page.get_by_role("button", name="Hand to the contractor").click()
        dialog_fill([("Licensed contractor", "Licensed Waste One (demo)")])
        page.get_by_role("dialog").get_by_text("This waste leaves with its consignment note.").first.wait_for()
        dialog_fill([("Consignment note (optional)", "CN-7781")])
        page.get_by_text("Handed over.").wait_for()
        page.get_by_role("button", name="Record the certificate").click()
        dialog_fill([("Destruction or disposal certificate (optional)", "DC-2026-114")])
        page.get_by_text("Waste record closed.").wait_for()

        # ---- reliability
        as_user("sup", "/modules/engineering/reliability")
        row = page.locator("table tbody tr").first
        row.wait_for()
        text = row.inner_text()
        check(f"{label}: reliability shows MTBF, MTTR, availability and the failure pattern",
              "1454.8" in text and "5.25" in text and "99.64%" in text and "wear-out" in text, text)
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
