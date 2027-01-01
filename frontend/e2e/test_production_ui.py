"""Browser test of production and the QC laboratory: the overview with its three areas; the schedule; an order that its author
cannot approve; a batch record from weighing to a corrected entry; a sample with a calculated result and one out of
specification; reagents, instruments, reports and rules. The stand-in API answers with what the real server gave for the
records of the database test (fixtures/production.json)."""

from __future__ import annotations

import copy
import datetime as dt
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlparse

import settled  # noqa: F401  (reads wait until the page is at rest)
from playwright.sync_api import Route, sync_playwright

sys.path.insert(0, str(Path(__file__).parent))
from test_foundation_ui import BASE, serve_static  # noqa: E402
from test_supply_ui import A11Y  # noqa: E402

results: list[tuple[str, bool, str]] = []
PW = "harbour-mango-violet-38"
REAL = json.loads((Path(__file__).parent / "fixtures" / "production.json").read_text(encoding="utf-8"))
NOW = "2027-01-01T08:00:00Z"
ORDER, BATCH, SAMPLE, REAGENT = (REAL["records"][k]["record"]["id"] for k in ("order", "batch", "sample", "reagent"))
LINE = REAL["schedule"]["lines"][0]["id"]
USERS = {
    "planner": (REAL["records"]["order"]["record"]["created_by"], "Planner One", ["production.read", "plan.manage"]),
    "boss": (REAL["records"]["order"]["record"]["approved_by"], "Production Manager One", ["production.read", "plan.approve", "batch.review", "production.settings", "eng.read"]),
    "operator": (REAL["records"]["batch"]["record"]["clearance_by"], "Operator One", ["production.read", "batch.execute"]),
    "supervisor": (REAL["records"]["batch"]["record"]["clearance_verified_by"], "Supervisor One", ["production.read", "batch.verify"]),
    "qa": ("u-qa", "QA One", ["production.read", "batch.release"]),
    "analyst": (REAL["records"]["sample"]["record"]["sampled_by"], "Analyst One", ["production.read", "sample.manage", "result.enter", "reagent.manage"]),
    "analyst2": ("u-an2", "Analyst Two", ["production.read", "result.enter"]),
    "labboss": ("u-lab", "Laboratory Manager One", ["production.read", "sample.assign", "result.review", "reagent.approve"]),
}
PEOPLE = [{"id": i, "full_name": n, "job_title": None} for i, n, _ in USERS.values()]
CALC = {"key": "content", "name": "Content", "unit": "%", "min": 98.0, "max": 102.0, "method": "Titration", "calc": "titration", "decimals": 1, "instrument": True}


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))


def running_batch() -> dict:
    """The completed batch as it stood during its third step."""
    d = copy.deepcopy(REAL["records"]["batch"])
    d["record"].update(status="in_progress", yield_qty=None, yield_pct=None, completed_by=None, completed_by_name=None, completed_at=None, reviewed_by=None, reviewed_by_name=None,
                       reviewed_at=None, review_note=None, review_signature=None, deviations=[])
    empty = {"value": None, "status": "pending", "within_limits": None, "deviation_ref": None, "performed_by": None, "performed_by_name": None, "performed_at": None, "confirmed": None}
    c = d["children"]
    c["steps"][1].update(value=15, original_value=None)
    c["steps"][2].update(empty, readings_taken=1)
    c["steps"][3].update(empty)
    c["readings"], c["corrections"] = c["readings"][:1], []
    c["reconciliations"] = []
    d["signatures"] = d["signatures"][:2]
    return d


def new_batch() -> dict:
    """The same batch before its first step was recorded."""
    d = running_batch()
    for s in d["children"]["steps"]:
        s.update(status="pending", value=None, lot_number=None, performed_by=None, performed_by_name=None, verified_by=None, verified_by_name=None, dispensed=None, within_limits=None, readings_taken=0)
    d["children"].update(dispensings=[], readings=[])
    return d


def calculated_sample() -> dict:
    """A sample with one result out of specification and one calculated test still open."""
    d = copy.deepcopy(REAL["records"]["sample"])
    d["children"]["tests"].append({**CALC, "id": "content", "limits": "98 to 102 %", "assigned_to": None, "assigned_to_name": None, "test_due_on": None, "result": None})
    return d


class Api:
    def __init__(self):
        self.user = "planner"
        self.modules = ["quality", "warehouse", "production", "engineering"]
        self.calls: list[tuple[str, dict]] = []
        self.missing_header: list[str] = []
        self.unknown: list[str] = []
        self.batch, self.sample = running_batch(), calculated_sample()
        self.order = copy.deepcopy(REAL["records"]["order"])
        self.order["record"].update(status="draft", approved_by=None, approved_by_name=None, approved_at=None, planned=0, released=0)
        self.order["children"]["batches"] = []
        self.reagent = copy.deepcopy(REAL["records"]["reagent"])
        self.reagent["record"].update(status="waiting", approved_by=None, approved_by_name=None)
        self.reagent["signatures"] = []
        self.rules = dict(REAL["settings"])
        self.conflicts: list[str] = []

    def handle(self, route: Route):
        req = route.request
        path, method = urlparse(req.url).path, req.method
        body = json.loads(req.post_data) if req.post_data else {}
        uid, name, perms = USERS[self.user]

        def reply(status, data=None):
            route.fulfill(status=status, content_type="application/json", body="" if data is None else json.dumps(data))

        def error(status, code, message, field=None):
            reply(status, {"error": {"code": code, "message": message, "details": {"fields": {field: message}} if field else {}}})

        if method != "GET":
            self.calls.append((path, body))
            if req.headers.get("x-ardva-client") != "web":
                self.missing_header.append(path)
            if "signature" in body and body["signature"]["password"] != PW:
                return error(401, "signature_failed", "The password or code is not correct. Nothing was signed.")
        if path == "/api/v1/auth/me":
            return reply(200, {"stage": "done", "user": {"id": uid, "username": self.user, "full_name": name},
                               "tenant": {"id": "t1", "code": "ALPHA", "name": "Demo Company Alpha", "hosting": "cloud", "industry": "pharma", "time_zone": "Africa/Nairobi", "is_demo": True},
                               "permissions": perms, "modules": [{"code": m, "name": {"production": "Production and QC laboratory"}.get(m, m.capitalize()), "sort": i} for i, m in enumerate(self.modules)],
                               "session_idle_minutes": 15, "signature_needs_code": False})
        if path == "/api/v1/people-directory":
            return reply(200, PEOPLE)
        if path == "/api/v1/departments":
            return reply(200, [])
        if path == "/api/v1/tasks":
            return reply(200, {"total": 0})
        base = "/api/v1/production"
        tail = path[len(base) + 1:]
        if method == "GET":
            if tail in ("overview", "schedule", "instruments", "reports"):
                return reply(200, REAL[tail])
            if tail == "settings":
                return reply(200, self.rules)
            if tail == "procedures":
                return reply(200, [])
            if tail == "stability-schedule":
                return reply(200, {"date_from": "2026-12-02", "date_to": "2027-06-30", "pulls": [
                    {"id": "p1", "study_id": "st1", "study_number": "STB-2026-0001", "product": "Tablets 500 mg", "batch_ref": "B2026-0009", "study_type": "long_term", "condition": "30C65RH", "month": 3,
                     "due_date": "2026-12-20", "overdue": True, "sample_id": None, "sample_number": None, "sample_status": None}]})
            if tail.startswith("reports/"):
                return reply(200, {**REAL["report"], "code": tail[8:]})
            if tail.startswith("lookups/"):
                return reply(200, REAL["lookups"].get(tail[8:], []))
            if tail in REAL["lists"]:
                return reply(200, REAL["lists"][tail])
            for key, ident, rec in (("orders", ORDER, self.order), ("batches", BATCH, self.batch), ("samples", SAMPLE, self.sample), ("reagents", REAGENT, self.reagent)):
                if tail == f"{key}/{ident}":
                    return reply(200, rec)
        elif tail in ("orders", "reagents"):
            return reply(201, {"id": ORDER if tail == "orders" else REAGENT, "number": "NEW"})
        elif tail == "settings":
            self.rules = {k: body[k] for k in self.rules} | {"row_version": self.rules["row_version"] + 1}
            return reply(200, self.rules)
        elif tail == f"orders/{ORDER}/approve":
            self.order["record"].update(status="approved", row_version=3)
            return reply(200, {"row_version": 3})
        elif tail.endswith("/plan"):
            return reply(200, {"row_version": 9, "conflicts": self.conflicts})
        elif tail == f"reagents/{REAGENT}/decide":
            self.reagent["record"].update(status="approved")
            return reply(200, {"row_version": 2})
        elif tail.startswith(f"batches/{BATCH}/"):
            return self.on_batch(tail.rsplit("/", 1)[1], body, uid, name, reply, error)
        elif tail.startswith(f"samples/{SAMPLE}/"):
            act, tests = tail.rsplit("/", 1)[1], self.sample["children"]["tests"]
            if act == "assign":
                for t in tests:
                    if not t["result"]:
                        t.update(assigned_to=body["assigned_to"], assigned_to_name=next(p["full_name"] for p in PEOPLE if p["id"] == body["assigned_to"]))
            elif act == "enter_result":
                t = next(t for t in tests if t["key"] == body["test_key"])
                t["result"] = {**tests[0]["result"], "id": "r2", "test_key": t["key"], "test_name": t["name"], "value": 100.2, "within_spec": True, "replicates": None, "rsd": None, "calculation": "titration",
                               "inputs": {k: float(v) for k, v in body["inputs"].items()}, "entered_by": uid, "entered_by_name": name, "oos_number": None, "oos_id": None, "asset_number": "BAL-1", "asset_name": "Balance one"}
                self.sample["children"]["results"].append(t["result"])
            return reply(200, {"row_version": 1})
        self.unknown.append(f"{method} {path}")
        return error(404, "not_found", f"no stand-in for {method} {path}")

    def on_batch(self, act, body, uid, name, reply, error):
        rec, c = self.batch["record"], self.batch["children"]
        step = next((s for s in c["steps"] if s["id"] == body.get("child_id")), None)
        if act == "dispense":
            if not body.get("quantity") and not body.get("gross"):
                return error(422, "bad_record", "Give the net quantity, or gross and tare.", "quantity")
            step["dispensed"] = 12
        elif act == "reading":
            step["readings_taken"] += 1
        elif act == "record_step":
            step.update(status="done", value=551, performed_by=uid, performed_by_name=name, performed_at=NOW, within_limits=True)
        elif act == "correct_step":
            step["correction_open"] = True
            c["corrections"].append({"id": "c1", "seq": step["seq"], "instruction": step["instruction"], "unit": step["unit"], "old_value": step["value"], "new_value": float(body["new_value"]), "reason": body["reason"],
                                     "deviation_ref": None, "status": "requested", "requested_by": uid, "requested_by_name": name, "requested_at": NOW, "decided_by_name": None, "decided_at": None})
        elif act == "decide_correction":
            x = c["corrections"][0]
            x.update(status="approved", decided_by_name=name, decided_at=NOW)
            c["steps"][1].update(value=x["new_value"], original_value=x["old_value"], correction_open=False)
        elif act == "hold":
            rec.update(hold_reason=body["reason"], held_by=uid, held_by_name=name, held_at=NOW, on_hold=True)
        elif act == "lift_hold":
            rec.update(hold_reason=None, held_by=None, on_hold=False)
        return reply(200, {"row_version": rec["row_version"]})


def run(viewport, label, shots: Path):
    api = Api()
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport=viewport)
        page.clock.set_fixed_time(dt.datetime(2027, 1, 1, 9, 0, tzinfo=dt.UTC))
        page.set_default_timeout(15000)
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: m.type == "error" and "Failed to load resource" not in m.text and errors.append(m.text))
        page.route(f"{BASE}/api/**", api.handle)
        page.route(f"{BASE}/**", lambda r: serve_static(r) if "/api/" not in r.request.url else r.fallback())
        main, dlg = page.locator("main"), page.get_by_role("dialog")
        listing = "/modules/production"

        def as_user(u, where, heading):
            api.user = u
            page.goto(f"{BASE}{where}")
            page.get_by_role("heading", name=heading, level=1).wait_for()

        def looked_at(what):
            page.wait_for_load_state("networkidle")
            bad = page.evaluate(A11Y)
            check(f"{label}: {what} has names, headings and width in order", bad == [], "; ".join(bad[:4]))
            page.screenshot(path=str(shots / f"{label}-production-{what.replace(' ', '-')}.png"), full_page=True)

        def pick(scope, field, option):
            box = scope.get_by_label(field, exact=True)
            if box.evaluate("e => e.tagName") == "SELECT":
                return box.select_option(label=option)
            box.fill(option.split()[0])
            page.get_by_role("option", name=option).click()

        def press(name, scope=None):
            (scope or main).get_by_role("button", name=name, exact=True).first.click()

        def sign(done, word=PW):
            dlg.get_by_label("Password").fill(word)
            dlg.get_by_role("button", name="Sign", exact=True).click()
            page.get_by_text(done).first.wait_for()

        def save(done):
            press("Save", dlg)
            page.get_by_text(done).first.wait_for()

        def row(section, text):
            return main.locator("section.card", has=page.get_by_role("heading", name=section, exact=True)).locator("tbody tr", has_text=text)

        def buttons(name):
            return main.get_by_role("button", name=name, exact=True).count()

        # ---- overview: three areas; figures and quick actions
        as_user("operator", listing, "Production and QC overview")
        page.get_by_role("region", name="QC laboratory", exact=True).wait_for()
        check(f"{label}: production, laboratory and what holds up both stand apart", all(page.get_by_role("region", name=n, exact=True).count() == 1 for n in ("Production", "QC laboratory", "What holds up both")))
        quick = page.get_by_role("group", name="Quick actions").inner_text()
        check(f"{label}: an operator is offered a batch but no order", "Start a batch" in quick and "production order" not in quick, quick)
        check(f"{label}: an instrument not fit for use says so in words", "do not use" in main.inner_text())
        looked_at("overview")
        page.get_by_role("link", name=re.compile("^Waiting for a QA decision")).click()
        page.wait_for_url("**/modules/production/batches?status=completed")
        page.get_by_role("link", name="B2026-0001").first.wait_for()
        check(f"{label}: the figure opens the batches it counted", page.get_by_role("link", name="B2026-0009").count() == 0 and page.get_by_role("link", name="B2026-0007").count() >= 1)
        api.modules = ["quality", "production"]
        as_user("operator", listing, "Production and QC overview")
        page.get_by_role("region", name="QC laboratory", exact=True).wait_for()
        seen = main.inner_text()
        check(f"{label}: without warehouse and engineering their figures are left out", "short of material" not in seen and "Instruments not fit" not in seen, seen[:300])
        as_user("operator", f"{listing}/instruments", "Laboratory instruments")
        check(f"{label}: instruments say that engineering is off", page.get_by_text("The engineering module is off").count() == 1)
        api.modules = ["quality", "warehouse", "production", "engineering"]

        # ---- schedule
        as_user("operator", f"{listing}/schedule", "Production schedule")
        page.get_by_role("region", name=re.compile("^Schedule from")).wait_for()
        check(f"{label}: who may not plan can open a batch but not move it", page.get_by_role("button", name=re.compile("change the plan|^Move")).count() == 0 and page.get_by_role("link", name=re.compile("^B2026-0002, ")).count() == 1)
        as_user("planner", f"{listing}/schedule", "Production schedule")
        bar = page.get_by_role("button", name=re.compile("^B2026-0002, .*change the plan$"))
        bar.wait_for()
        check(f"{label}: a finished batch cannot be moved", page.get_by_role("button", name=re.compile("^B2026-0001, ")).count() == 0)
        looked_at("schedule")
        bar.click()
        dlg.get_by_label("Last day", exact=True).fill("2027-01-09")
        check(f"{label}: a changed plan needs its reason", dlg.get_by_role("button", name="Save").is_disabled())
        dlg.get_by_label("Why the plan changes", exact=True).fill("Material arrives later")
        api.conflicts = ["B2026-0009"]
        save("on the same line and days as B2026-0009")
        sent = api.calls[-1][1]
        check(f"{label}: the plan is sent with its reason and version", sent["reason"] == "Material arrives later" and sent["planned_end"] == "2027-01-09" and sent["line_id"] == LINE and "row_version" in sent, str(sent))
        check(f"{label}: two batches on one line is a warning, not a success", page.locator(".banner-warning", has_text="same line").count() == 1)

        # ---- an order: written, and approved by someone else
        as_user("planner", f"{listing}/orders?new=1", "Production orders")
        pick(dlg, "Product (master record)", "TAB Tablets 500 mg (1000 packs)")
        dlg.get_by_label("Quantity to make", exact=True).fill("200")
        dlg.get_by_label("Needed by", exact=True).fill("2027-01-21")
        pick(dlg, "Priority", "High")
        press("Save", dlg)
        page.get_by_role("heading", name="MO-2026-0003").first.wait_for()
        sent = next(b for pth, b in api.calls if pth.endswith("/production/orders"))
        check(f"{label}: the order names the master record", sent["mbr_code"] == "TAB" and sent["quantity"] == "200" and sent["priority"] == "high", str(sent))
        check(f"{label}: nobody approves their own order, and it takes no batch yet", buttons("Approve") == 0 and buttons("Add a batch") == 0)
        as_user("boss", f"/production/orders/{ORDER}", re.compile("MO-2026-0003"))
        press("Approve")
        page.get_by_text("Order approved; batches can be planned.").wait_for()
        as_user("planner", f"/production/orders/{ORDER}", re.compile("MO-2026-0003"))
        press("Add a batch")
        check(f"{label}: what is still to plan is filled in", dlg.get_by_label("Planned quantity", exact=True).input_value() == "200")
        press("Cancel", dlg)

        # ---- a batch before its first step: weighing
        api.batch = new_batch()
        as_user("operator", f"/production/batches/{BATCH}", re.compile("B2026-0001"))
        check(f"{label}: only the next step can be recorded", buttons("Record") == 1 and row("Steps", "Dispense the active").get_by_role("button", name="Record").count() == 1)
        press("Weigh a lot")
        dlg.get_by_label("Lot of API", exact=True).fill("LOT-2026-00001")
        press("Save", dlg)
        dlg.get_by_text("Give the net quantity, or gross and tare.").first.wait_for()
        dlg.get_by_label("Gross weight (kg) (optional)", exact=True).fill("13")
        dlg.get_by_label("Tare (kg) (optional)", exact=True).fill("1")
        save("Lot weighed and taken from stock.")
        sent = api.calls[-1][1]
        check(f"{label}: gross and tare are sent, the net is not made up", sent["gross"] == "13" and sent["tare"] == "1" and not sent.get("quantity") and sent["child_id"], str(sent))
        check(f"{label}: what is weighed so far is shown", "12 kg weighed so far" in row("Steps", "Dispense the active").inner_text())

        # ---- a batch under way: readings, a correction, a hold
        api.batch = running_batch()
        as_user("operator", f"/production/batches/{BATCH}", re.compile("B2026-0001"))
        weight = row("Steps", "Tablet weight")
        check(f"{label}: a step waits for its readings", weight.get_by_role("button", name="Record", exact=True).count() == 0 and "1 of 2 readings" in weight.inner_text(), weight.inner_text())
        check(f"{label}: the batch is not completed while steps are open", buttons("Complete the batch") == 0)
        press("Take a reading")
        dlg.get_by_label("Measured (mg)", exact=True).fill("550 552 551")
        save("Reading recorded.")
        check(f"{label}: each unit measured is sent", api.calls[-1][1]["units"] == ["550", "552", "551"], str(api.calls[-1]))
        check(f"{label}: then the step can be recorded", weight.get_by_role("button", name="Record", exact=True).count() == 1)
        press("Correct")
        check(f"{label}: the entry on record is named before it is corrected", "15 kN is on record and stays visible" in dlg.inner_text())
        dlg.get_by_label("Right value", exact=True).fill("15.5")
        dlg.get_by_label("Reason", exact=True).fill("Read from the wrong line")
        save("Correction asked for; a second person decides.")
        force = row("Steps", "Compression force")
        check(f"{label}: the first value counts until someone decides", "15 kN" in force.inner_text() and "correction waiting" in force.inner_text())
        check(f"{label}: nobody decides on their own correction", buttons("Approve") == 0 and buttons("Refuse") == 0)
        looked_at("batch")
        as_user("supervisor", f"/production/batches/{BATCH}", re.compile("B2026-0001"))
        press("Approve")
        sign("Nothing was signed", "wrong")
        sign("Correction approved; both values are kept.")
        check(f"{label}: the decision is signed", api.calls[-1][1]["approve"] is True and api.calls[-1][1]["child_id"] == "c1", str(api.calls[-1][1].keys()))
        check(f"{label}: both values stay visible", "15.5 kN" in force.inner_text() and "first entered 15" in force.inner_text(), force.inner_text())
        press("Put on hold")
        dlg.get_by_label("Reason", exact=True).fill("Press stopped")
        save("Batch on hold")
        check(f"{label}: a hold is said with its reason, and its setter cannot lift it", "Press stopped" in main.inner_text() and buttons("Lift the hold") == 0)
        as_user("operator", f"/production/batches/{BATCH}", re.compile("B2026-0001"))
        page.get_by_text("Press stopped").first.wait_for()
        check(f"{label}: nothing is recorded during a hold", buttons("Record") + buttons("Take a reading") + buttons("Correct") == 0)
        as_user("qa", f"/production/batches/{BATCH}", re.compile("B2026-0001"))
        press("Lift the hold")
        dlg.get_by_label("Why work may go on", exact=True).fill("Press repaired")
        save("Hold lifted.")

        # ---- the finished record: who decides, and what was signed
        api.batch = copy.deepcopy(REAL["records"]["batch"])
        for user in ("operator", "supervisor", "boss"):
            as_user(user, f"/production/batches/{BATCH}", re.compile("B2026-0001"))
            page.get_by_role("heading", name="Signatures").wait_for()
            check(f"{label}: production ({user}) cannot release", buttons("Release") == 0 and buttons("Reject") == 0)
        as_user("qa", f"/production/batches/{BATCH}", re.compile("B2026-0001"))
        page.get_by_role("heading", name="Signatures").wait_for()
        check(f"{label}: QA can release or reject", buttons("Release") == 1 and buttons("Reject") == 1)
        signed = page.locator("#signatures").inner_text()
        check(f"{label}: every signature says what it was for", all(x in signed for x in ("step 1", "correction of step 2", "reconciliation of Tablets")), signed)
        check(f"{label}: the yield is shown with how it was worked out", "490 ÷ 500 planned × 100" in main.inner_text())
        check(f"{label}: the record prints", page.get_by_role("link", name="Batch record (PDF)").get_attribute("href") == f"/api/v1/production/batches/{BATCH}/print")
        looked_at("finished batch")

        # ---- a sample: assignment, a calculated result, one out of specification
        as_user("labboss", f"/production/samples/{SAMPLE}", re.compile("S-2026-00005"))
        press("Assign all open tests")
        pick(dlg, "Analyst", "Analyst Two")
        save("Tests assigned.")
        check(f"{label}: the assignment names the analyst", api.calls[-1][1]["assigned_to"] == "u-an2", str(api.calls[-1]))
        as_user("analyst", f"/production/samples/{SAMPLE}", re.compile("S-2026-00005"))
        check(f"{label}: a test given to someone else is not offered", buttons("Enter result") == 0)
        check(f"{label}: a result out of specification cannot be corrected away", buttons("Correct") == 0 and "OOS-2026-001" in main.inner_text())
        as_user("analyst2", f"/production/samples/{SAMPLE}", re.compile("S-2026-00005"))
        press("Enter result")
        check(f"{label}: the formula is shown before the figures are entered", "(volume − blank) × factor × mg per ml ÷ sample weight × 100" in dlg.inner_text())
        for field, value in (("Volume used (ml)", "20.1"), ("Blank (ml)", "0.1"), ("Factor of the solution", "1.002"), ("Equivalence (mg per ml)", "15"), ("Sample weight (mg)", "300")):
            dlg.get_by_label(field, exact=True).fill(value)
        pick(dlg, "Instrument (optional)", "BAL-1 Balance one")
        press("Add one", dlg)
        pick(dlg, "Reagent or standard", "LR-2026-0002 Sodium hydroxide 0.1 M (1.002 factor)")
        page.screenshot(path=str(shots / f"{label}-production-result.png"))
        save("Result entered.")
        sent = api.calls[-1][1]
        check(f"{label}: raw figures go to the server, not a result", sent["inputs"] == {"sample_volume": "20.1", "blank_volume": "0.1", "factor": "1.002", "mg_per_ml": "15", "sample_mg": "300"} and "value" not in sent, str(sent))
        check(f"{label}: reagents are sent by their record", sent["reagents"] == [REAGENT] and sent["test_key"] == "content", str(sent))
        check(f"{label}: the result keeps the figures it came from", "sample volume 20.1" in main.inner_text())
        check(f"{label}: the analyst does not review", buttons("Approve") == 0)
        looked_at("sample")

        # ---- reagents
        as_user("analyst", f"{listing}/reagents?new=1", "Reagents and standards")
        pick(dlg, "Kind", "Reagent")
        check(f"{label}: a plain reagent is not asked for a potency", dlg.get_by_label("Potency or factor", exact=True).count() == 0)
        pick(dlg, "Kind", "Volumetric solution")
        check(f"{label}: a volumetric solution is", dlg.get_by_label("Potency or factor", exact=True).count() == 1)
        press("Cancel", dlg)
        as_user("analyst", f"/production/reagents/{REAGENT}", re.compile("LR-2026-0002"))
        check(f"{label}: nobody approves their own reagent", buttons("Approve for use") == 0)
        as_user("labboss", f"/production/reagents/{REAGENT}", re.compile("LR-2026-0002"))
        press("Approve for use")
        if dlg.get_by_label("Password").count() == 0:
            dlg.get_by_role("button", name=re.compile("Sign|Continue|Save")).click()
        sign("Approved for use.")
        looked_at("reagent")

        # ---- instruments, stability, reports, rules
        as_user("boss", f"{listing}/instruments?fit=no", "Laboratory instruments")
        page.get_by_role("link", name="BAL-2").wait_for()
        check(f"{label}: the address filters the instruments", page.get_by_role("link", name="BAL-1").count() == 0)
        check(f"{label}: an instrument opens in the engineering register", page.get_by_role("link", name="BAL-2").get_attribute("href").startswith("/engineering/assets/"))
        looked_at("instruments")
        as_user("analyst", f"{listing}/stability", "Stability schedule")
        check(f"{label}: an overdue time point leads to its study", "overdue" in main.locator("tbody").inner_text() and page.get_by_role("link", name="STB-2026-0001").get_attribute("href") == "/production/studies/st1")
        looked_at("stability")
        as_user("boss", f"{listing}/reports?report=yield", "Production and laboratory reports")
        page.get_by_role("link", name="B2026-0001").first.wait_for()
        check(f"{label}: the file is of the same report", "/api/v1/production/reports/yield?" in page.get_by_role("link", name="Download for a spreadsheet").get_attribute("href"))
        looked_at("report")
        as_user("operator", f"{listing}/procedures", "Procedures and settings")
        check(f"{label}: only some may change the rules", buttons("Change") == 0)
        as_user("boss", f"{listing}/procedures", "Procedures and settings")
        press("Change")
        dlg.get_by_label("Every measured result names its instrument").check()
        check(f"{label}: a change of rules needs its reason", dlg.get_by_role("button", name="Save").is_disabled())
        dlg.get_by_label("Reason", exact=True).fill("Agreed with QA")
        save("Settings saved.")
        check(f"{label}: the rules are sent with their reason", api.calls[-1][1]["require_result_instrument"] is True and api.calls[-1][1]["reason"] == "Agreed with QA", str(api.calls[-1]))
        looked_at("settings")

        check(f"{label}: every state-changing request carried X-Ardva-Client", api.missing_header == [], str(api.missing_header))
        check(f"{label}: the pages ask for nothing unknown", api.unknown == [], str(sorted(set(api.unknown))))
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
