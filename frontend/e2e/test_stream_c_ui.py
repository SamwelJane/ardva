"""Browser test of the warehouse, production and QC laboratory screens: a master
batch record written with its steps and approved by a second person; a
controlled delivery received, witnessed and released by QA; a batch from line
clearance through steps in order, an out-of-limits value that needs a
deviation, second-person verification and signed release; a specification and
a sample whose result opens an OOS investigation that QA closes; and an order
picked first-expiry-first and shipped. Against an in-memory stand-in API."""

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
READ = ["production.read", "stock.read"]
USERS = {
    "op": ("u1", "Operator One", READ + ["mbr.author", "batch.execute", "batch.verify", "stock.receive", "stock.move", "stock.count",
                                         "sample.manage", "result.enter", "oos.investigate", "dispatch.manage", "spec.author"]),
    "sup": ("u2", "Supervisor One", READ + ["mbr.approve", "batch.verify", "controlled.witness", "result.review"]),
    "qa": ("u3", "QA One", READ + ["lot.release", "batch.release", "oos.approve"]),
}
MEANING = {"approve": "approved", "release": "released", "verify_clearance": "verified", "verify_step": "verified",
           "witness": "witnessed", "review": "reviewed", "reject": "rejected", "block": "rejected"}


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))


class Api:
    def __init__(self):
        self.user = "op"
        self.recs: dict[str, dict[str, dict]] = {}
        self.movements: list[dict] = []
        self.steps: list[dict] = []
        self.results: list[dict] = []
        self.lines: list[dict] = []
        self.sigs: dict[str, list] = {}
        self.calls: list[tuple[str, dict]] = []
        self.missing_header: list[str] = []

    def all(self, kind):
        return list(self.recs.get(kind, {}).values())

    def children(self, kind, rec):
        if kind == "lots":
            return {"movements": [m for m in self.movements if m["lot_id"] == rec["id"]], "counts": [], "dispatched": []}
        if kind == "dispatches":
            return {"lines": self.lines}
        if kind == "mbrs":
            return {"steps": rec["steps"]}
        if kind == "specs":
            return {"tests": rec["tests"]}
        if kind == "batches":
            return {"steps": self.steps, "samples": [{"id": s["id"], "number": s["number"], "status": s["status"]} for s in self.all("samples")]}
        if kind == "samples":
            tests = [{**t, "limits": f"{t['min']:g} to {t['max']:g} {t['unit']}",
                      "result": next((r for r in self.results if r["test_key"] == t["key"] and r["status"] == "valid"), None)}
                     for t in rec["tests"]]
            return {"tests": tests, "results": self.results}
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
                               "permissions": perms, "modules": [{"code": "warehouse", "name": "Warehouse", "sort": 3},
                                                                 {"code": "production", "name": "Production and QC laboratory", "sort": 4}],
                               "session_idle_minutes": 15, "signature_needs_code": False})
        if path == "/api/v1/tasks":
            t: dict[str, list] = {}
            if "lot.release" in perms:
                t["lots_to_release"] = [{"id": l["id"], "number": l["number"], "material_name": l["material_name"]}
                                        for l in self.all("lots") if l["status"] == "quarantine" and l["received_by"] != uid]
            if "controlled.witness" in perms:
                t["movements_to_witness"] = [{"id": m["id"], "kind": m["kind"], "lot_id": m["lot_id"], "lot_number": "LOT-2026-00001",
                                              "material_name": "Morphine sulfate (demo)", "by_name": m["by_name"]}
                                             for m in self.movements if m["needs_witness"] and not m["witnessed_at"] and m["by_id"] != uid]
            if "mbr.approve" in perms:
                t["mbrs_to_approve"] = [m for m in self.all("mbrs") if m["status"] == "draft" and m["author_id"] != uid]
                t["specs_to_approve"] = [m for m in self.all("specs") if m["status"] == "draft" and m["author_id"] != uid]
            if "batch.release" in perms:
                t["batches_to_release"] = [b for b in self.all("batches") if b["status"] == "completed"]
            if "oos.approve" in perms:
                t["oos_to_approve"] = [o for o in self.all("oos") if o["status"] == "approval"]
            return reply(200, {"documents_to_sign": [], "drafts": [], "templates_to_approve": [], "entries_to_verify": [],
                               "copies_to_retrieve": [], "training": [], **t, "total": sum(len(v) for v in t.values())})
        if path == "/api/v1/people-directory":
            return reply(200, [{"id": u, "full_name": n, "job_title": None} for (u, n, _) in USERS.values()])
        if path == "/api/v1/departments":
            return reply(200, [])
        if path.startswith("/api/v1/warehouse/lookups/"):
            codes = {"materials": ["MOR-API", "TAB-500-FP"], "products": ["TAB-500-FP"]}.get(parts[5], [])  # no locations: they are typed
            return reply(200, [{"id": c, "value": c, "label": c} for c in codes])
        if path.startswith("/api/v1/production/lookups/"):  # as the API answers them: approved records only
            rows = {"mbrs": [(m["id"], m["code"], f"{m['number']} {m['product']}") for m in self.all("mbrs") if m["status"] == "approved"],
                    "specs": [(s["id"], s["code"], f"{s['number']} {s['subject']}") for s in self.all("specs") if s["status"] == "approved"],
                    "batches": [(b["id"], b["number"], f"{b['number']} {b['product']}") for b in self.all("batches")]}.get(parts[5], [])
            return reply(200, [{"id": i, "value": v, "label": lab} for i, v, lab in rows])
        if len(parts) >= 5 and parts[3] in ("warehouse", "production"):
            kind = parts[4]
            if len(parts) == 5 and method == "GET":
                return reply(200, self.all(kind))
            if len(parts) == 5:
                return self.create(kind, body, uid, name, reply, error)
            rec = self.recs[kind][parts[5]]
            if len(parts) == 6:
                return reply(200, {"record": rec, "children": self.children(kind, rec), "capas": [], "signatures": self.sigs.get(rec["id"], [])})
            return self.act(kind, rec, parts[6], body, uid, name, reply, error)
        return error(404, "not_found", f"no stand-in for {method} {path}")

    def create(self, kind, body, uid, name, reply, error):
        n = len(self.recs.get(kind, {})) + 1
        rid = f"{kind}{n}"
        rec = {"id": rid, "row_version": 1, **body}
        if kind == "mbrs":
            rec.update(number=f"{body['code']} v1", status="draft", author_id=uid, author_name=name, steps_count=len(body["steps"]),
                       steps=[{**s, "seq": i + 1, "critical": s["critical"] or s["kind"] == "material"} for i, s in enumerate(body["steps"])])
        elif kind == "specs":
            rec.update(number=f"{body['code']} v1", status="draft", author_id=uid, author_name=name, tests_count=len(body["tests"]),
                       tests=[{**t, "min": float(t["min"]), "max": float(t["max"]), "key": t["name"].lower()} for t in body["tests"]])
        elif kind == "lots":
            rec.update(number=f"LOT-2026-{n:05d}", status="quarantine", material_code=body["material_code"], material_name="Morphine sulfate (demo)",
                       unit="kg", controlled=True, balance=body["received_qty"], reserved=0, available=body["received_qty"], still_out=0, expiry_date="2028-12-31", expired=False, received_by=uid,
                       received_by_name=name, received_at="2026-12-30T07:00:00Z")
            self.movements.append({"id": "mv1", "lot_id": rid, "kind": "receipt", "quantity": body["received_qty"], "balance_after": body["received_qty"],
                                   "at": "2026-12-30T07:00:00Z", "by_id": uid, "by_name": name, "needs_witness": True, "witnessed_at": None,
                                   "reference": body["delivery_note"], "reason": None})
        elif kind == "batches":
            mbr = next((m for m in self.all("mbrs") if m["code"] == body["mbr_code"] and m["status"] == "approved"), None)
            if not mbr:
                return error(422, "no_approved_mbr", "There is no approved master batch record with this code.", "mbr_code")
            rec.update(number=f"B2026-{n:04d}", status="planned", product=mbr["product"], mbr_number=mbr["number"], unit=mbr["unit"],
                       planned_qty=body["planned_qty"] or mbr["batch_size"], steps_total=len(mbr["steps"]), steps_done=0, deviations=[],
                       clearance_by=None, completed_by=None, yield_qty=None)
            self.steps = [{"id": f"st{s['seq']}", "seq": s["seq"], "instruction": s["instruction"], "kind": s["kind"], "unit": s.get("unit"),
                           "min_value": s.get("min") and float(s["min"]), "max_value": s.get("max") and float(s["max"]), "material_code": s.get("material_code"), "target_qty": s.get("qty"),
                           "critical": s["critical"], "status": "pending", "value": None, "lot_number": None, "within_limits": None,
                           "deviation_ref": None, "performed_by": None, "performed_by_name": None, "verified_by_name": None, "row_version": 1}
                          for s in mbr["steps"]]
        elif kind == "samples":
            spec = next(s for s in self.all("specs") if s["code"] == body["spec_code"] and s["status"] == "approved")
            rec.update(number=f"S-2026-{n:05d}", status="testing", spec_number=spec["number"], tests=spec["tests"], out_of_spec=0, open_oos=0,
                       sampled_at="2026-12-30T11:00:00Z", sampled_by_name=name)
        elif kind == "dispatches":
            rec.update(number=f"DSP-2026-{n:05d}", status="open", material_name="Product A 500 mg tablets (demo)", unit="packs", picked=0)
        self.recs.setdefault(kind, {})[rid] = rec
        return reply(201, {"id": rid, "number": rec["number"]})

    def act(self, kind, rec, action, body, uid, name, reply, error):
        if "signature" in body:
            if body["signature"]["password"] != PW:
                return error(401, "signature_failed", "The password or code is not correct. Nothing was signed.")
            meaning = "rejected" if body.get("release") is False or body.get("approve") is False else MEANING.get(action, "approved")
            self.sigs.setdefault(rec["id"], []).append({"id": f"s{len(self.calls)}", "meaning": meaning, "signer_name": USERS[self.user][1],
                                                        "signed_at": "2026-12-30T10:00:00Z", "reason": None})
        if "child_id" not in body and "row_version" in body and body["row_version"] != rec["row_version"]:
            return error(409, "stale", "The record was changed by someone else. Reload it.")
        rec["row_version"] += 1
        step = next((s for s in self.steps if s["id"] == body.get("child_id")), None)
        if (kind, action) in (("mbrs", "approve"), ("specs", "approve")):
            rec.update(status="approved", approved_by_name=name)
        elif (kind, action) == ("lots", "release"):
            rec.update(status="released", decided_by_name=name, release_basis=body.get("note"))
        elif (kind, action) == ("lots", "witness"):
            self.movements[0].update(witnessed_at="2026-12-30T08:00:00Z", witness_name=name)
        elif (kind, action) == ("batches", "clearance"):
            rec.update(clearance_by=uid, clearance_by_name=name, clearance_note=body["clearance_note"])
        elif (kind, action) == ("batches", "verify_clearance"):
            rec.update(status="in_progress", clearance_verified_by_name=name)
        elif (kind, action) == ("batches", "record_step"):
            if step["kind"] == "value":
                ok = step["min_value"] <= float(body["value"]) <= step["max_value"]
                if not ok and not body.get("deviation_ref"):
                    return error(422, "deviation_needed", "A value outside the limits needs a deviation number.", "deviation_ref")
                step["within_limits"] = ok
            if step["kind"] == "check" and not body["confirmed"]:
                return error(422, "not_confirmed", "Confirm the step was done as written.", "confirmed")
            step.update(status="done", value=body.get("value"), lot_number=body.get("lot_number"), deviation_ref=body.get("deviation_ref"),
                        performed_by=uid, performed_by_name=name)
            rec["steps_done"] += 1
        elif (kind, action) == ("batches", "verify_step"):
            step.update(status="verified", verified_by_name=name)
        elif (kind, action) == ("batches", "complete"):
            rec.update(status="completed", yield_qty=body["yield_qty"], completed_by=uid, completed_by_name=name)
        elif (kind, action) == ("batches", "release"):
            rec.update(status="released" if body["release"] else "rejected", release_note=body["release_note"], released_by_name=name)
        elif (kind, action) == ("samples", "enter_result"):
            t = next(x for x in rec["tests"] if x["key"] == body["test_key"])
            within = t["min"] <= float(body["value"]) <= t["max"]
            r = {"id": f"r{len(self.results) + 1}", "test_key": t["key"], "test_name": t["name"], "value": body["value"], "text_value": None,
                 "within_spec": within, "status": "valid", "entered_by": uid, "entered_by_name": name, "oos_number": None}
            self.results.append(r)
            if not within:
                r["oos_number"] = "OOS-2026-001"
                rec.update(out_of_spec=1, open_oos=1)
                self.recs.setdefault("oos", {})["oos1"] = {
                    "id": "oos1", "number": "OOS-2026-001", "row_version": 1, "status": "phase1", "sample_number": rec["number"],
                    "source_ref": rec["source_ref"], "spec_number": rec["spec_number"], "test_key": t["key"], "value": body["value"],
                    "analyst_id": uid, "analyst_name": name, "investigator_id": None, "outcome": None, "assignable_cause": None}
        elif (kind, action) == ("oos", "phase1"):
            rec.update(status="approval" if body["assignable_cause"] else "phase2", phase1=body["phase1"], assignable_cause=body["assignable_cause"],
                       outcome="invalidated" if body["assignable_cause"] else None, conclusion=body.get("conclusion"),
                       investigator_id=uid, investigator_name=name)
        elif (kind, action) == ("oos", "approve"):
            rec.update(status="closed", approved_by_name=name)
            self.results[0].update(status="invalidated", invalidated_reason="OOS-2026-001: laboratory error")
            sample = self.recs["samples"]["samples1"]
            sample.update(out_of_spec=0, open_oos=0)
        elif (kind, action) == ("dispatches", "pick"):
            self.lines = [{"id": "dl1", "lot_number": "LOT-2026-00002", "expiry_date": "2028-06-30", "quantity": rec["quantity"]}]
            rec["picked"] = rec["quantity"]
        elif (kind, action) == ("dispatches", "ship"):
            rec.update(status="shipped", shipped_at="2026-12-30T15:00:00Z", shipped_by_name=name)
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
                elif el.get_attribute("type") == "checkbox":
                    el.check()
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

        # ---- master batch record with its steps
        as_user("op", "/modules/production/mbrs")
        nav = page.locator("nav, .sidebar").first
        if label == "phone":
            page.get_by_role("button", name="Menu").click()
        nav.get_by_role("link", name="Master batch records").wait_for()
        check(f"{label}: with document management off, master batch records stay listed under production",
              nav.get_by_role("button", name="Document management").count() == 0
              and nav.get_by_text("Production management", exact=True).is_visible()
              and nav.get_by_role("link", name="Master batch records").count() == 1)
        check(f"{label}: the sidebar lists the production screens under their sub-modules",
              nav.get_by_role("link", name="Batch records and release").count() == 1
              and nav.get_by_role("link", name="OOS investigations").count() == 1
              and nav.get_by_text("QC laboratory", exact=True).is_visible())
        nav.get_by_role("button", name="Warehouse").click()
        check(f"{label}: the warehouse lists its lots",
              nav.get_by_role("link", name="Lots: quarantine, release and issue").count() == 1)
        if label == "phone":
            page.get_by_role("button", name="Menu").click()
        page.get_by_role("button", name="Write a master record").click()
        dlg = page.get_by_role("dialog")
        fill(dlg, [("Code", "TAB-500"), ("Product", "Product A 500 mg tablets (demo)"), ("Batch size", "1000")])
        dlg.get_by_role("button", name="Continue").click()
        dlg.get_by_role("button", name="Continue").click()
        check(f"{label}: a master record needs at least one step", dlg.get_by_role("button", name="Add a step").is_visible())
        for _ in range(3):
            dlg.get_by_role("button", name="Add a step").click()
        fill(dlg.get_by_role("group", name="Step 1"), [("Instruction", "Line set-up checked against the record"),
                                                       ("Critical: verified by a second person", "yes")])
        fill(dlg.get_by_role("group", name="Step 2"), [("Instruction", "Dispense the active substance"), ("Kind", "material")])
        fill(dlg.get_by_role("group", name="Step 2"), [("Unit (optional)", "kg"), ("Material code", "MOR-API"), ("Quantity (optional)", "5")])
        fill(dlg.get_by_role("group", name="Step 3"), [("Instruction", "Tablet hardness"), ("Kind", "value")])
        fill(dlg.get_by_role("group", name="Step 3"), [("Unit (optional)", "N"), ("Lower limit (optional)", "80"), ("Upper limit (optional)", "120")])
        check(f"{label}: a dispensing step has no critical box (it is always verified)",
              dlg.get_by_role("group", name="Step 2").get_by_label("Critical: verified by a second person").count() == 0)
        page.screenshot(path=str(shots / f"{label}-mbr-steps.png"))
        for _ in range(2):
            dlg.get_by_role("button", name="Continue").click()
        dlg.get_by_role("button", name="Save").click()
        page.get_by_role("heading", name="TAB-500 v1 Product A 500 mg tablets (demo)").wait_for()
        page.screenshot(path=str(shots / f"{label}-mbr.png"), full_page=True)
        sent = next(b for pth, b in api.calls if pth == "/api/v1/production/mbrs")
        # numbers travel as decimal strings, so 0.1 stays exactly 0.1; the API parses them
        check(f"{label}: steps are sent as a typed list", sent["steps"][0]["critical"] is True and sent["steps"][1]["qty"] == "5"
              and sent["steps"][1]["critical"] is False and sent["steps"][2]["min"] == "80" and sent["steps"][0]["unit"] is None, str(sent["steps"]))
        check(f"{label}: the author cannot approve their own master record", page.get_by_role("button", name="Approve").count() == 0)
        as_user("sup", "/")
        page.get_by_role("link", name="Approve master batch record TAB-500 v1 Product A 500 mg tablets (demo)").click()
        page.get_by_role("button", name="Approve").click()
        sign()
        page.get_by_text("Approved; the previous version is retired.").wait_for()

        # ---- a controlled delivery: received, witnessed, released by QA
        as_user("op", "/modules/warehouse/lots")
        page.get_by_role("button", name="Receive a delivery").click()
        page.get_by_role("option", name="MOR-API").wait_for(state="attached")
        dialog_fill([("Material", "MOR-API"), ("Supplier (optional)", "Supplier One (demo)"),
                     ("Quantity received", "20"), ("Quarantine location", "Q-01"), ("Delivery note (optional)", "DN-1")])
        page.get_by_role("heading", name="LOT-2026-00001 Morphine sulfate (demo)").wait_for()
        check(f"{label}: the receiver cannot release their own delivery", page.get_by_role("button", name="Release").count() == 0)
        check(f"{label}: a controlled movement waits for a witness", page.get_by_text("waiting").count() >= 1)
        as_user("sup", "/")
        page.get_by_role("link", name="Witness the receipt of Morphine sulfate (demo), lot LOT-2026-00001, by Operator One").click()
        page.get_by_role("button", name="Witness").click()
        check(f"{label}: witnessing is a signature", "controlled substance" in page.get_by_role("dialog").inner_text())
        sign()
        page.get_by_text("Movement witnessed.").wait_for()
        as_user("qa", "/")
        page.get_by_role("link", name="Decide on lot LOT-2026-00001 Morphine sulfate (demo)").click()
        page.get_by_role("button", name="Release", exact=True).click()
        dialog_fill([("Basis (e.g. certificate of analysis reviewed) (optional)", "CoA reviewed; QC sample approved")], "Sign")
        sign()
        page.get_by_text("Lot released.").wait_for()
        check(f"{label}: release and witness are listed as signatures",
              page.get_by_text("Released by QA One").count() == 1 and page.get_by_text("Witnessed by Supervisor One").count() == 1)

        # ---- a batch from line clearance to release
        as_user("op", "/modules/production/batches")
        page.get_by_role("button", name="Start a batch").click()
        dialog_fill([("Master record", "TAB-500")])
        page.get_by_role("heading", name="B2026-0001 Product A 500 mg tablets (demo)").wait_for()
        page.get_by_role("button", name="Record line clearance").click()
        dialog_fill([("What was checked (previous product, documents, labels, cleanliness)", "No previous product or labels; room clean")])
        page.get_by_text("Line clearance recorded").wait_for()
        check(f"{label}: line clearance is verified by a second person",
              page.get_by_role("button", name="Verify line clearance and start").count() == 0)
        as_user("sup", "/production/batches/batches1")
        page.get_by_role("button", name="Verify line clearance and start").click()
        sign()
        page.get_by_text("the batch has started").wait_for()
        as_user("op", "/production/batches/batches1")
        page.get_by_role("heading", name="Steps").wait_for()
        check(f"{label}: steps are recorded in order", page.get_by_role("button", name="Record", exact=True).count() == 1)
        page.get_by_role("button", name="Record", exact=True).click()
        dialog_fill([("Done as written", "yes")])
        page.get_by_text("Step recorded.").wait_for()
        page.get_by_role("button", name="Record", exact=True).click()
        dialog_fill([("Quantity dispensed (kg) (optional)", "5"), ("Lot of MOR-API", "LOT-2026-00001")])
        page.get_by_text("Step recorded.").wait_for()
        page.get_by_role("button", name="Record", exact=True).click()
        dlg = page.get_by_role("dialog")
        check(f"{label}: the limits are shown while recording", "Limits 80 to 120" in dlg.inner_text())
        dialog_fill([("Value (N)", "135")])
        dlg.get_by_text("A value outside the limits needs a deviation number.").first.wait_for()
        dialog_fill([("Deviation number (optional)", "DEV-2026-0001")])
        page.get_by_text("Step recorded.").wait_for()
        page.get_by_text("outside 80 to 120").wait_for()
        check(f"{label}: an out-of-limits value is marked with its deviation", page.get_by_text("outside 80 to 120").count() == 1
              and page.get_by_text("DEV-2026-0001").count() == 1)
        check(f"{label}: the batch cannot be completed before critical steps are verified",
              page.get_by_role("button", name="Complete the batch").count() == 0)
        check(f"{label}: nobody verifies their own step", page.get_by_role("button", name="Verify", exact=True).count() == 0)
        as_user("sup", "/production/batches/batches1")
        page.get_by_role("heading", name="Steps").wait_for()
        check(f"{label}: both critical steps wait for verification", page.get_by_role("button", name="Verify", exact=True).count() == 2)
        for _ in range(2):
            page.get_by_role("button", name="Verify", exact=True).first.click()
            sign()
            page.get_by_text("Step verified.").wait_for()
        as_user("op", "/production/batches/batches1")
        page.get_by_role("button", name="Complete the batch").click()
        dialog_fill([("Yield", "980")])
        page.get_by_text("Batch completed; waiting for QA.").wait_for()
        check(f"{label}: the yield is sent exactly", api.calls[-1][1]["yield_qty"] == "980" and api.calls[-1][1]["deviations"] in (None, []))
        as_user("qa", "/")
        page.get_by_role("link", name="Release batch B2026-0001 Product A 500 mg tablets (demo)").click()
        page.get_by_role("button", name="Release", exact=True).click()
        dialog_fill([("Basis", "Record complete; DEV-2026-0001 closed; QC approved")], "Sign")
        check(f"{label}: release names the certification", "the record is complete" in page.get_by_role("dialog").inner_text())
        sign()
        page.get_by_text("Batch released.").wait_for()
        check(f"{label}: every batch signature is listed", page.get_by_text("Verified by Supervisor One").count() == 3
              and page.get_by_text("Released by QA One").count() == 1)
        page.evaluate("window.scrollTo(0,0)")
        page.screenshot(path=str(shots / f"{label}-batch.png"), full_page=True)

        # ---- specification, sample, OOS
        as_user("op", "/modules/production/specs")
        page.get_by_role("button", name="Write a specification").click()
        dlg = page.get_by_role("dialog")
        fill(dlg, [("Code", "SPEC-TAB"), ("For (material or product)", "Product A 500 mg tablets (demo)")])
        dlg.get_by_role("button", name="Add a test").click()
        fill(dlg.get_by_role("group", name="Test 1"), [("Test", "Assay"), ("Unit (optional)", "%"), ("Lower limit (optional)", "95"),
                                                       ("Upper limit (optional)", "105")])
        dlg.get_by_role("button", name="Save").click()
        page.get_by_role("heading", name="SPEC-TAB v1 Product A 500 mg tablets (demo)").wait_for()
        as_user("sup", "/")
        page.get_by_role("link", name="Approve specification SPEC-TAB v1 Product A 500 mg tablets (demo)").click()
        page.get_by_role("button", name="Approve").click()
        sign()
        page.get_by_text("Approved; the previous version is retired.").wait_for()
        as_user("op", "/modules/production/samples")
        page.get_by_role("button", name="Register a sample").click()
        dialog_fill([("Specification", "SPEC-TAB"), ("Sample of", "batch"), ("Batch", "B2026-0001")])
        page.get_by_role("heading", name="Tests").wait_for()
        page.get_by_role("button", name="Enter result").click()
        check(f"{label}: the result form shows the limits", "Limits 95 to 105 %" in page.get_by_role("dialog").inner_text())
        dialog_fill([("Assay (%)", "92")])
        page.get_by_text("Result entered.").wait_for()
        check(f"{label}: the out-of-specification result is marked", page.get_by_text("out of specification").count() >= 1
              and page.get_by_text("OOS-2026-001").count() >= 1)
        check(f"{label}: the result is sent against its test", {k: v for k, v in api.calls[-1][1].items() if v is not None} == {"value": "92", "test_key": "assay"}, str(api.calls[-1][1]))
        as_user("op", "/production/oos/oos1")
        page.get_by_role("button", name="Record phase I").click()
        dialog_fill([("Laboratory investigation (calculations, method, equipment, standards)", "Dilution error found in the worksheet"),
                     ("An assignable laboratory error was found", "yes"),
                     ("Conclusion (optional)", "Laboratory error; result invalid, retest")])
        page.get_by_text("Phase I recorded.").wait_for()
        check(f"{label}: the analyst cannot approve the outcome", page.get_by_role("button", name="Approve the outcome").count() == 0)
        as_user("qa", "/")
        page.get_by_role("link", name="Approve the outcome of OOS-2026-001").click()
        page.get_by_role("button", name="Approve the outcome").click()
        check(f"{label}: approving an invalidation says the test is repeated", "test repeated" in page.get_by_role("dialog").inner_text())
        sign()
        page.get_by_text("Outcome approved.").wait_for()
        as_user("op", "/production/samples/samples1")
        page.get_by_role("heading", name="All results, including invalidated").wait_for()
        check(f"{label}: the invalidated result stays on the record", page.get_by_text("OOS-2026-001: laboratory error").count() == 1
              and page.get_by_role("button", name="Enter result").count() == 1)

        # ---- an order picked and shipped
        as_user("op", "/modules/warehouse/dispatches")
        page.get_by_role("button", name="Enter an order").click()
        page.get_by_role("option", name="TAB-500-FP").wait_for(state="attached")
        dialog_fill([("Customer", "Customer One (demo)"), ("Product", "TAB-500-FP"), ("Quantity", "100")])
        page.get_by_role("button", name="Pick").click()
        page.get_by_text("Picked first expiry, first out.").wait_for()
        page.get_by_role("button", name="Ship").click()
        dialog_fill([("Carrier (optional)", "Carrier One (demo)")])
        page.get_by_text("Shipped.").wait_for()
        check(f"{label}: the picked lot is shown", page.get_by_text("LOT-2026-00002").count() == 1)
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
