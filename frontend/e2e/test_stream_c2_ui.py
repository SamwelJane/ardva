"""Browser test of stream C, second part: the methods register; a stability
protocol with out-of-trend limits, approved, pulled and its OOT assessed and
closed; the process trends chart with a rule break, its table view and
capability; serial numbers commissioned and decommissioned and a pack checked;
and a recall filled from the shipments. Against an in-memory stand-in API."""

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
READ = ["production.read", "stock.read", "quality.read"]
USERS = {
    "qc": ("u1", "QC Reviewer One", READ + ["method.author", "stability.manage", "oot.assess", "sample.manage", "serial.manage",
                                           "recall.manage"]),
    "qa": ("u2", "QA One", READ + ["mbr.approve", "oos.approve"]),
}
GTIN = "09506000134352"
VALUES = [10, 12, 11, 13, 12, 11, 10, 12, 16.5]


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))


class Api:
    def __init__(self):
        self.user = "qc"
        self.recs: dict[str, dict] = {}
        self.sigs: dict[str, list] = {}
        self.calls: list[tuple[str, dict]] = []
        self.missing_header: list[str] = []
        self.pulls: list[dict] = []
        self.serials = [{"id": f"sn{i}", "serial": s, "status": "commissioned", "reason": None, "dispatch_number": None}
                        for i, s in enumerate(["ABCDEFGH2345", "BCDEFGHJ3456"])]
        self.contacts: list[dict] = []
        self.recs["lots"] = {"id": "lots1", "number": "LOT-2026-00007", "row_version": 1, "status": "released", "material_code": "TAB-FP",
                             "material_name": "Tablets 500 mg, 30 (demo)", "unit": "packs", "controlled": False, "gtin": GTIN,
                             "balance": 5, "received_qty": 5, "expiry_date": "2028-12-31", "expired": False, "location": "FG-01",
                             "received_by": "u9", "received_by_name": "Store One", "received_at": "2026-12-30T07:00:00Z"}
        self.recs["recalls"] = {"id": "recalls1", "number": "RCL-2026-001", "row_version": 1, "status": "proposed", "product": "Tablets (demo)",
                                "batches": ["B2026-0001"], "recall_class": "III", "recall_level": "pharmacy", "is_mock": True,
                                "reason": "Precaution after an out-of-trend result", "proposed_by": "u9", "proposed_by_name": "QA Specialist",
                                "proposed_at": "2026-12-30T07:00:00Z"}

    def children(self, kind, rec):
        if kind == "methods":
            return {"specs": []}
        if kind == "studies":
            return {"pulls": self.pulls, "results": [], "oot": [o for o in [self.recs.get("oot")] if o]}
        if kind == "lots":
            c = [{"total": len(self.serials), "commissioned": sum(s["status"] == "commissioned" for s in self.serials),
                  "shipped": 0, "decommissioned": sum(s["status"] == "decommissioned" for s in self.serials)}]
            return {"movements": [], "counts": [], "dispatched": [], "serial_counts": c, "serials": self.serials}
        if kind == "recalls":
            return {"contacts": self.contacts}
        return {}

    def handle(self, route: Route):
        req = route.request
        url = urlparse(req.url)
        path, method = url.path, req.method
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
                               "permissions": perms, "modules": [{"code": "quality", "name": "Quality management", "sort": 2},
                                                                 {"code": "warehouse", "name": "Warehouse", "sort": 3},
                                                                 {"code": "production", "name": "Production and QC laboratory", "sort": 4}],
                               "session_idle_minutes": 15, "signature_needs_code": False})
        if path == "/api/v1/tasks":
            t: dict[str, list] = {}
            if "stability.manage" in perms:
                t["pulls_due"] = [{"id": p["id"], "month": p["month"], "due_date": p["due_date"], "study_id": "studies1",
                                   "study_number": "STB-2026-001", "product": "Tablets (demo)", "overdue": True}
                                  for p in self.pulls if not p["sample_id"]][:1]
            if "oot.assess" in perms:
                t["oot_to_assess"] = [o for o in [self.recs.get("oot")] if o and o["status"] == "open"]
            if "mbr.approve" in perms:
                t["methods_to_approve"] = [m for m in [self.recs.get("methods")] if m and m["status"] == "draft"]
                t["studies_to_approve"] = [m for m in [self.recs.get("studies")] if m and m["status"] == "draft"]
            if "oos.approve" in perms:
                t["oot_to_close"] = [o for o in [self.recs.get("oot")] if o and o["status"] == "assessed"]
            return reply(200, {"documents_to_sign": [], "drafts": [], "templates_to_approve": [], "entries_to_verify": [],
                               "copies_to_retrieve": [], "training": [], **t, "total": sum(len(v) for v in t.values())})
        if path in ("/api/v1/people-directory", "/api/v1/departments"):
            return reply(200, [])
        if path == "/api/v1/quality/suppliers":
            return reply(200, [])
        if path == "/api/v1/production/trends":
            return reply(200, [{"code": "TAB-W", "product": "Tablets (demo)", "seq": 1, "instruction": "Tablet hardness", "unit": "N",
                                "min": "6", "max": "18"}])
        if path == "/api/v1/production/trends/TAB-W/1":
            pts = [{"number": f"B2026-{i + 1:04d}", "value": str(v), "within_limits": True, "rules": [1] if v == 16.5 else []}
                   for i, v in enumerate(VALUES)]
            # figures as the API works them out for these values (tests/test_statistics.py)
            return reply(200, {"n": 9, "baseline": 8, "centre": 11.375, "sigma": 1.2665, "ucl": 15.17, "lcl": 7.576, "cpk": 1.23,
                               "ppk": 1.003, "lsl": 6, "usl": 18, "min_points": 8, "points": pts})
        if path.startswith("/api/v1/production/lookups/"):
            return reply(200, [{"id": "spec1", "value": "SPEC-TAB", "label": "SPEC-TAB v1 Tablets"}] if parts[5] == "specs" else [])
        if path.startswith("/api/v1/warehouse/lookups/"):
            return reply(200, [])
        if path == "/api/v1/warehouse/verify":
            q = parse_qs(url.query)
            s = next((x for x in self.serials if x["serial"] == q["serial"][0].upper()), None)
            if s is None:
                return reply(200, {"found": False, "verdict": "unknown", "message": "No pack has this GTIN and serial number."})
            bad = s["status"] == "decommissioned"
            return reply(200, {"found": True, "verdict": "do_not_supply" if bad else "ok", "status": s["status"],
                               "message": "Do not supply: the pack was decommissioned." if bad else "The pack is in the records, and nothing in them speaks against supplying it.",
                               "product": "Tablets 500 mg, 30 (demo)", "lot_number": "LOT-2026-00007", "expiry_date": "2028-12-31"})
        if len(parts) >= 5 and parts[3] in ("production", "warehouse", "quality"):
            kind = parts[4]
            if len(parts) == 5 and method == "GET":
                return reply(200, [self.recs[kind]] if kind in self.recs else [])
            if len(parts) == 5:
                return self.create(kind, body, uid, name, reply)
            rec = self.recs[kind]
            if len(parts) == 6:
                return reply(200, {"record": rec, "children": self.children(kind, rec), "capas": [], "signatures": self.sigs.get(kind, [])})
            return self.act(kind, rec, parts[6], body, uid, name, reply, error)
        return error(404, "not_found", f"no stand-in for {method} {path}")

    def create(self, kind, body, uid, name, reply):
        rec = {"id": f"{kind}1", "row_version": 1, **body}
        if kind == "methods":
            rec.update(number=f"{body['code']} v1", status="draft", author_id=uid, author_name=name, review_overdue=False)
        elif kind == "studies":
            rec.update(number="STB-2026-001", status="draft", author_id=uid, author_name=name, spec_number="SPEC-TAB v1",
                       timepoints=[int(m) for m in body["timepoints"]], pulled=0, points=0, next_due=None, open_oot=0)
        self.recs[kind] = rec
        return reply(201, {"id": rec["id"], "number": rec["number"]})

    def act(self, kind, rec, action, body, uid, name, reply, error):
        if "signature" in body:
            if body["signature"]["password"] != PW:
                return error(401, "signature_failed", "The password or code is not correct. Nothing was signed.")
            self.sigs.setdefault(kind, []).append({"id": f"s{len(self.calls)}", "meaning": "approved", "signer_name": name,
                                                   "signed_at": "2026-12-30T10:00:00Z", "reason": None})
        if "child_id" not in body and "row_version" in body and body["row_version"] != rec["row_version"]:
            return error(409, "stale", "The record was changed by someone else. Reload it.")
        rec["row_version"] += 1
        if (kind, action) == ("methods", "approve"):
            rec.update(status="approved", approved_by_name=name)
        elif (kind, action) == ("studies", "approve"):
            rec.update(status="active", approved_by_name=name)
            self.pulls = [{"id": f"p{m}", "month": m, "due_date": f"2026-{1 + m:02d}-15", "sample_id": None, "sample_number": None,
                           "sample_status": None, "overdue": m < 6, "row_version": 1} for m in rec["timepoints"]]
        elif (kind, action) == ("studies", "pull"):
            p = next(x for x in self.pulls if x["id"] == body["child_id"])
            p.update(sample_id="samples9", sample_number="S-2026-00009", sample_status="testing", pulled_by_name=name)
            self.recs["oot"] = {"id": "oot1", "number": "OOT-2026-001", "row_version": 1, "status": "open", "source": "stability",
                                "subject": "STB-2026-001 month 3: Assay", "value": "97.6", "rule": "change_from_initial",
                                "detail": "Changed by -2.8 from the initial 100.4; the protocol allows 2.", "opened_at": "2026-12-30T11:00:00Z",
                                "study_number": "STB-2026-001", "sample_id": "samples9", "sample_number": "S-2026-00009", "batch_id": None,
                                "assessed_by": None}
        elif (kind, action) == ("oot", "assess"):
            if body["action"] == "deviation" and not body.get("deviation_ref"):
                return error(422, "deviation_needed", "Give the deviation number.", "deviation_ref")
            rec.update(status="assessed", assessed_by=uid, assessed_by_name=name, assessment=body["assessment"], action=body["action"],
                       deviation_ref=body.get("deviation_ref"))
        elif (kind, action) == ("oot", "close"):
            rec.update(status="closed", closed_by_name=name)
        elif (kind, action) == ("lots", "commission"):
            for i in range(int(body["count"])):
                self.serials.append({"id": f"snx{i}", "serial": f"CDEFGHJK{4567 + i}", "status": "commissioned", "reason": None,
                                     "dispatch_number": None})
            return reply(200, {"commissioned": int(body["count"])})
        elif (kind, action) == ("lots", "decommission"):
            s = next(x for x in self.serials if x["serial"] == body["serial"])
            s.update(status="decommissioned", reason=body["reason"])
        elif (kind, action) == ("recalls", "fill_from_shipments"):
            self.contacts.append({"id": "c1", "customer": "Pharmacy One (demo)", "batch": "B2026-0001", "quantity_supplied": 4,
                                  "notified_at": None, "quantity_returned": None, "row_version": 1})
            return reply(200, {"added": 1, "shipments": 1})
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
                if el.evaluate("e => e.tagName") == "SELECT":
                    el.select_option(val)
                else:
                    el.fill(val)

        def dialog_fill(pairs, button="Save"):
            dlg = page.get_by_role("dialog")
            fill(dlg, pairs)
            dlg.get_by_role("button", name=button).click()

        def sign():
            dlg = page.get_by_role("dialog")
            dlg.get_by_label("Password").fill(PW)
            dlg.get_by_role("button", name="Sign").click()

        # ---- methods register
        as_user("qc", "/modules/production/methods")
        page.get_by_role("button", name="Add a method").click()
        dlg = page.get_by_role("dialog")
        fill(dlg, [("Code", "HPLC-01"), ("Title", "Assay by HPLC"), ("Technique", "hplc"), ("Basis", "compendial")])
        check(f"{label}: a compendial method asks no validation date", dlg.get_by_label("Validated, verified or transferred on").count() == 0)
        fill(dlg, [("Basis", "validated"), ("Reference (monograph or report)", "Validation report VR-001"),
                   ("Validated, verified or transferred on", "2026-12-01"), ("Review due", "2028-12-01")])
        dlg.get_by_role("button", name="Save").click()
        page.get_by_role("heading", name="HPLC-01 v1 Assay by HPLC").wait_for()
        check(f"{label}: the author cannot approve their method", page.get_by_role("button", name="Approve").count() == 0)
        as_user("qa", "/")
        page.get_by_role("link", name="Approve method HPLC-01 v1 Assay by HPLC").click()
        page.get_by_role("button", name="Approve").click()
        sign()
        page.get_by_text("Method approved; the previous version is retired.").wait_for()

        # ---- stability protocol
        as_user("qc", "/modules/production/studies")
        page.get_by_role("button", name="Write a protocol").click()
        dlg = page.get_by_role("dialog")
        fill(dlg, [("Product", "Tablets (demo)"), ("Batch", "B2026-0001"), ("Specification", "SPEC-TAB"), ("Study", "long_term"),
                   ("Storage condition", "25C_60RH"), ("Placed on stability", "2026-01-15"), ("Time points (months)", "0, 3, 6")])
        dlg.get_by_role("button", name="Add a limit").click()
        fill(dlg.get_by_role("group", name="Limit 1"), [("Test (as in the specification)", "Assay"), ("Largest change", "2")])
        dlg.get_by_role("button", name="Save").click()
        page.get_by_role("heading", name="STB-2026-001 Tablets (demo), B2026-0001").wait_for()
        sent = next(b for pth, b in api.calls if pth == "/api/v1/production/studies")
        check(f"{label}: the protocol is sent with its limits by test", sent["oot_limits"] == {"assay": "2"}
              and sent["timepoints"] == ["0", "3", "6"] and "oot" not in sent, str(sent))
        as_user("qa", "/")
        page.get_by_role("link", name="Approve stability protocol STB-2026-001 Tablets (demo) B2026-0001").click()
        page.get_by_role("button", name="Approve the protocol").click()
        check(f"{label}: the approval names the condition", "25 °C / 60% RH" in page.get_by_role("dialog").inner_text())
        sign()
        page.get_by_text("Protocol approved; the time points are scheduled.").wait_for()
        as_user("qc", "/")
        page.get_by_role("link", name="Pull month 0 of STB-2026-001 Tablets (demo)").click()
        page.get_by_role("heading", name="Time points").wait_for()
        check(f"{label}: an unpulled time point past due is marked", page.get_by_text("overdue").count() >= 1)
        page.get_by_role("button", name="Pull the sample").first.click()
        page.get_by_text("Sample pulled; enter its results on the sample.").wait_for()
        check(f"{label}: the pull is sent for its time point only", api.calls[-1][1] == {"child_id": "p0"}, str(api.calls[-1][1]))
        page.get_by_role("link", name="S-2026-00009").wait_for()

        # ---- out-of-trend: assessed by QC, closed by QA
        as_user("qc", "/")
        page.get_by_role("link", name="Assess OOT-2026-001: STB-2026-001 month 3: Assay").click()
        page.get_by_text("Changed by -2.8 from the initial 100.4").wait_for()
        page.get_by_role("button", name="Assess").click()
        dlg = page.get_by_role("dialog")
        check(f"{label}: the deviation number is asked only for a deviation", dlg.get_by_label("Deviation number", exact=True).count() == 0)
        fill(dlg, [("Cause and significance", "Degradation faster than at the earlier points"), ("What follows", "deviation")])
        check(f"{label}: a deviation outcome needs its number", page.get_by_role("dialog").get_by_role("button", name="Save").is_disabled())
        dialog_fill([("Deviation number", "DEV-2026-0012")])
        page.get_by_text("Assessment recorded; QA closes it.").wait_for()
        check(f"{label}: the assessor does not close", page.get_by_role("button", name="Close", exact=True).count() == 0)
        as_user("qa", "/")
        page.get_by_role("link", name="Close OOT-2026-001: STB-2026-001 month 3: Assay").click()
        page.get_by_role("button", name="Close", exact=True).click()
        sign()
        page.get_by_text("Out-of-trend record closed.").wait_for()

        # ---- process trends
        as_user("qc", "/modules/production/trends")
        page.locator(".trend-chart svg").wait_for()
        svg = page.locator(".trend-chart svg")
        check(f"{label}: the chart draws every batch", svg.locator("circle.point").count() == 8 and svg.locator("rect.point-flag").count() == 1)
        check(f"{label}: the rule break is labelled, not colour alone", svg.get_by_text("Rule 1").count() == 1)
        check(f"{label}: specification and control limits are labelled", all(svg.get_by_text(t).count() == 1
              for t in ("USL 18", "LSL 6", "UCL 15.17", "LCL 7.576", "Centre 11.38")))
        check(f"{label}: the axes carry their titles", svg.get_by_text("Value (N)").count() == 1
              and svg.get_by_text("Batch, in the order made").count() == 1)
        check(f"{label}: capability is shown", page.get_by_text("1.23 / 1.00").count() == 1)
        page.screenshot(path=str(shots / f"{label}-trends.png"), full_page=True)
        page.get_by_role("button", name="Show as a table").click()
        rows = page.locator("table tbody tr")
        check(f"{label}: the table view holds the same figures", rows.count() == 9 and "One point beyond 3σ" in rows.nth(8).inner_text())

        # ---- serial numbers and the pack check
        as_user("qc", "/warehouse/lots/lots1")
        page.get_by_role("heading", name="Packs").wait_for()
        page.get_by_role("button", name="Commission serial numbers").click()
        dialog_fill([("Number of packs", "2")])
        page.get_by_text("Serial numbers commissioned.").wait_for()
        check(f"{label}: the count is sent", api.calls[-1][1] == {"count": "2"}, str(api.calls[-1][1]))
        page.get_by_role("button", name="Decommission").first.click()
        dialog_fill([("Why (damaged, sample, destroyed)", "Damaged pack")])
        page.get_by_text("Pack decommissioned.").wait_for()
        check(f"{label}: the pack's serial is sent", api.calls[-1] == ("/api/v1/warehouse/lots/lots1/decommission",
                                                                      {"serial": "ABCDEFGH2345", "reason": "Damaged pack"}), str(api.calls[-1]))
        as_user("qc", "/modules/warehouse/verify")
        page.get_by_label("GTIN").fill(GTIN)
        page.get_by_label("Serial number").fill("abcdefgh2345")
        page.get_by_role("button", name="Check").click()
        page.locator(".banner-danger").wait_for()
        check(f"{label}: a decommissioned pack is not to be supplied", "Do not supply" in page.locator(".banner-danger").inner_text()
              and "decommissioned" in page.locator(".banner-danger").inner_text())
        page.get_by_label("Serial number").fill("BCDEFGHJ3456")
        page.get_by_role("button", name="Check").click()
        page.get_by_text("Recognised", exact=True).wait_for()

        # ---- recall filled from shipments
        as_user("qc", "/quality/recalls/recalls1")
        page.get_by_role("button", name="Add customers from shipments").click()
        page.get_by_text("Customers who received the batches were added.").wait_for()
        check(f"{label}: the customer from the shipment is listed", page.get_by_text("Pharmacy One (demo)").count() == 1)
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
