"""Browser test of validation testing: the validation lead prepares a PQ from the client pack template, QA
approves it, the tester executes a script step by step (a failed step, its test deviation, the signed run), QA
closes the deviation and the protocol. Against an in-memory stand-in API."""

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
USERS = {"lead": ("u1", "Validation Lead One", ["analytics.read", "val.author"]),
         "qa": ("u2", "QA Governance One", ["analytics.read", "val.approve"]),
         "tester": ("u3", "Tester One", ["analytics.read", "val.execute"])}
STEPS = [{"seq": 1, "action": "Report a deviation", "expected": "It gets a number"},
         {"seq": 2, "action": "Close it as QA", "expected": "Closed with a signature"}]


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))


class Api:
    def __init__(self):
        self.user = "lead"
        self.protocol: dict | None = None
        self.scripts: list[dict] = []
        self.runs: list[dict] = []
        self.steps: dict[str, list[dict]] = {}
        self.devs: list[dict] = []
        self.sigs: list[dict] = []
        self.calls: list[tuple[str, dict]] = []

    def run_rec(self, rid):
        r = next(x for x in self.runs if x["id"] == rid)
        sc = self.scripts[0]
        return {**r, "protocol_id": "p1", "protocol_number": "PQ-2026-001", "protocol_title": self.protocol["title"], "script_seq": 1,
                "script_title": sc["title"], "objective": sc["objective"], "prerequisites": None, "steps": STEPS, "tester_name": "Tester One",
                "number": f"PQ-2026-001 script 1 run {r['run_no']}"}

    def handle(self, route: Route):
        req = route.request
        path, method = urlparse(req.url).path, req.method
        body = json.loads(req.post_data) if req.post_data else {}
        uid, name, perms = USERS[self.user]

        def reply(status, data=None):
            route.fulfill(status=status, content_type="application/json", body="" if data is None else json.dumps(data))

        def signed(meaning):
            if body["signature"]["password"] != PW:
                reply(401, {"error": {"code": "signature_failed", "message": "The password is not correct. Nothing was signed.", "details": {}}})
                return False
            self.sigs.append({"id": f"s{len(self.sigs)}", "meaning": meaning, "signer_name": name, "signed_at": "2026-12-31T10:00:00Z", "reason": None})
            return True

        if method != "GET":
            self.calls.append((path, body))
        if path == "/api/v1/auth/me":
            return reply(200, {"stage": "done", "user": {"id": uid, "username": self.user, "full_name": name},
                               "tenant": {"id": "t1", "code": "ALPHA", "name": "Demo Company Alpha", "hosting": "cloud",
                                          "industry": "pharma", "time_zone": "Africa/Nairobi", "is_demo": True},
                               "permissions": perms, "modules": [{"code": "analytics", "name": "Data analytics", "sort": 6}],
                               "session_idle_minutes": 15, "signature_needs_code": False})
        if path == "/api/v1/tasks":
            return reply(200, {"total": 0})
        if path in ("/api/v1/people-directory", "/api/v1/departments", "/api/v1/quality/suppliers"):
            return reply(200, [])
        if path == "/api/v1/validation/protocols" and method == "GET":
            return reply(200, [{**self.protocol, "scripts": len(self.scripts), "open_deviations": sum(d["status"] == "open" for d in self.devs)}] if self.protocol else [])
        if path == "/api/v1/validation/protocols":
            self.protocol = {"id": "p1", "number": "PQ-2026-001", "kind": "PQ", "title": "Deviations, CAPA and change control", "purpose": "Show quality events handled",
                             "scope": "Deviation to closure", "acceptance": "Every step meets its expected result", "template_code": body.get("template_code"),
                             "template_version": "1.0", "status": "draft", "result": None, "conclusion": None, "author_id": "u1", "author_name": "Validation Lead One",
                             "created_at": "2026-12-31T08:00:00Z", "row_version": 1}
            self.scripts = [{"id": "s1", "seq": 1, "title": "Deviation to closure", "objective": "Reported, investigated, closed", "requirement_refs": ["URS-058"],
                             "risk": "H", "prerequisites": None, "steps": STEPS, "last_status": None, "runs": 0, "row_version": 1}]
            return reply(201, {"id": "p1", "number": "PQ-2026-001"})
        if path == "/api/v1/validation/protocols/p1" and method == "GET":
            runs = [{**x, "script_id": "s1", "script_seq": 1, "script_title": "Deviation to closure", "tester_name": "Tester One"} for x in self.runs]
            devs = [{**d, "script_seq": 1, "run_no": next(x["run_no"] for x in self.runs if x["id"] == d["run_id"])} for d in self.devs]
            last = [x["status"] for x in self.runs if x["status"] != "invalidated"]
            return reply(200, {"record": self.protocol, "children": {"scripts": [{**self.scripts[0], "last_status": last[-1] if last else None}], "runs": runs, "deviations": devs},
                               "capas": [], "signatures": [s for s in self.sigs if s.get("on") == "p1"]})
        if path == "/api/v1/validation/protocols/p1/approve":
            if not signed("approved"):
                return
            self.sigs[-1]["on"] = "p1"
            self.protocol.update(status="approved", row_version=self.protocol["row_version"] + 1)
            return reply(200, {"row_version": self.protocol["row_version"]})
        if path == "/api/v1/validation/protocols/p1/start_run":
            rid = f"r{len(self.runs) + 1}"
            self.runs.append({"id": rid, "run_no": len(self.runs) + 1, "status": "in_progress", "environment": body["environment"], "tester_id": "u3",
                              "started_at": "2026-12-31T09:00:00Z", "invalidate_reason": None, "row_version": 1})
            self.steps[rid] = []
            return reply(200, {"id": rid, "run_no": len(self.runs)})
        if path == "/api/v1/validation/protocols/p1/close":
            if not signed("approved"):
                return
            self.sigs[-1]["on"] = "p1"
            self.protocol.update(status="closed", result=body["result"], conclusion=body["conclusion"], row_version=self.protocol["row_version"] + 1)
            return reply(200, {"row_version": self.protocol["row_version"]})
        parts = path.split("/")
        if len(parts) == 6 and parts[4] == "runs":
            rid = parts[5]
            done = {s["step_seq"]: s for s in self.steps[rid]}
            steps = [{**st, **({"actual": done[st["seq"]]["actual"], "result": done[st["seq"]]["result"], "recorded_at": "2026-12-31T09:05:00Z"} if st["seq"] in done else {})}
                     for st in STEPS]
            return reply(200, {"record": self.run_rec(rid), "children": {"steps": steps, "deviations": [d for d in self.devs if d["run_id"] == rid]},
                               "capas": [], "signatures": []})
        if len(parts) == 7 and parts[4] == "runs":
            rid, action = parts[5], parts[6]
            run = next(x for x in self.runs if x["id"] == rid)
            if action == "record_step":
                self.steps[rid].append(body)
                return reply(200, {"id": "x"})
            if action == "raise_deviation":
                self.devs.append({"id": f"d{len(self.devs) + 1}", "number": f"TD-PQ-2026-001-0{len(self.devs) + 1}", "run_id": rid, "step_seq": body["step_seq"],
                                  "description": body["description"], "classification": body["classification"], "status": "open", "raised_by": "u3",
                                  "retest_required": None, "resolution": None})
                return reply(200, {"id": "d1"})
            if action == "complete":
                if not signed("executed"):
                    return
                run.update(status="failed" if any(s["result"] == "fail" for s in self.steps[rid]) else "passed", row_version=run["row_version"] + 1)
                return reply(200, {"row_version": run["row_version"], "status": run["status"]})
        if len(parts) == 6 and parts[4] == "test_deviations":
            d = self.devs[0]
            return reply(200, {"record": {**d, "protocol_number": "PQ-2026-001", "protocol_title": self.protocol["title"], "script_seq": 1, "script_title": "Deviation to closure",
                                          "run_no": 1, "step": STEPS[d["step_seq"] - 1], "actual": "Close button missing", "raised_by_name": "Tester One",
                                          "impact": d.get("impact"), "root_cause": d.get("root_cause"), "quality_deviation": None, "row_version": d.get("row_version", 1)},
                               "children": {}, "capas": [], "signatures": []})
        if len(parts) == 7 and parts[4] == "test_deviations" and parts[6] == "close":
            if not signed("approved"):
                return
            self.devs[0].update(status="closed", impact=body["impact"], root_cause=body["root_cause"], resolution=body["resolution"],
                                retest_required=body["retest_required"], row_version=2)
            return reply(200, {"row_version": 2})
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

        def sign():
            dlg = page.get_by_role("dialog")
            dlg.get_by_label("Password").fill(PW)
            dlg.get_by_role("button", name="Sign").click()

        as_user("lead", "/modules/analytics/protocols")
        page.get_by_role("button", name="Prepare a protocol").click()
        dlg = page.get_by_role("dialog")
        dlg.get_by_label("Start from").select_option("PQ-QMS")
        check(f"{label}: a template needs no title of its own", dlg.get_by_label("Title", exact=True).count() == 0)
        dlg.get_by_label("Start from").select_option("")
        check(f"{label}: a blank protocol asks for its purpose and acceptance", dlg.get_by_label("Acceptance criteria").count() == 1)
        dlg.get_by_label("Start from").select_option("PQ-QMS")
        dlg.get_by_role("button", name="Save").click()
        page.get_by_role("heading", name="Deviations, CAPA and change control").wait_for()
        check(f"{label}: only the template is sent", api.calls[-1][1] == {"template_code": "PQ-QMS"}, str(api.calls[-1]))
        sc = page.locator('[data-script="1"]')
        check(f"{label}: each script shows its steps and expected results", "It gets a number" in sc.inner_text() and "URS-058" in sc.inner_text())
        check(f"{label}: the author cannot approve", page.get_by_role("button", name="Approve for execution").count() == 0)
        as_user("qa", "/validation/protocols/p1")
        page.get_by_role("button", name="Approve for execution").click()
        sign()
        page.get_by_text("Protocol approved; testers can execute it.").wait_for()
        as_user("tester", "/validation/protocols/p1")
        page.get_by_role("button", name="Start a run").click()
        page.get_by_role("dialog").get_by_role("button", name="Start").click()
        page.get_by_role("heading", name="PQ-2026-001 script 1, run 1").wait_for()
        check(f"{label}: the run opens at step 1", "Step 1: Report a deviation" in page.locator(".record-step").inner_text())
        page.get_by_label("Actual result").fill("DEV-2026-0001 given")
        page.get_by_role("button", name="Record step 1").click()
        page.get_by_text("Step 1 recorded.").wait_for()
        page.get_by_label("Actual result").fill("Close button missing for QA")
        page.get_by_label("Result", exact=True).select_option("fail")
        page.get_by_role("button", name="Record step 2").click()
        page.get_by_text("Step 2 recorded.").wait_for()
        check(f"{label}: a failed step needs its test deviation before signing", page.get_by_role("button", name="Sign the run as executed").count() == 0
              and "Raise a test deviation for step 2" in page.locator("main").inner_text())
        page.get_by_role("button", name="Raise test deviation").click()
        dlg = page.get_by_role("dialog")
        dlg.get_by_label("What happened").fill("QA role could not close the deviation")
        dlg.get_by_label("Classification").select_option("major")
        dlg.get_by_role("button", name="Raise").click()
        page.get_by_text("Test deviation raised.").wait_for()
        page.get_by_role("button", name="Sign the run as executed").click()
        sign()
        page.get_by_text("Run signed as executed.").wait_for()
        steps = page.locator("table.run-steps").inner_text()
        check(f"{label}: the run shows each step's actual result and the deviation", "DEV-2026-0001 given" in steps and "Fail" in steps and "TD-PQ-2026-001-01" in steps, steps)
        check(f"{label}: the steps are sent in order with their results", [c[1].get("result") for c in api.calls if c[0].endswith("record_step")] == ["pass", "fail"])
        page.screenshot(path=str(shots / f"{label}-validation-run.png"), full_page=True)
        as_user("tester", "/validation/test_deviations/d1")
        page.get_by_role("heading", name="QA role could not close the deviation").wait_for()
        check(f"{label}: the person who raised it cannot close it", page.get_by_role("button", name="Close").count() == 0)
        as_user("qa", "/validation/test_deviations/d1")
        page.get_by_role("button", name="Close", exact=True).click()
        dlg = page.get_by_role("dialog")
        dlg.get_by_label("Impact").fill("No product impact")
        dlg.get_by_label("Cause").fill("Role set-up at the site")
        dlg.get_by_label("Resolution").fill("Permission added; not retested by decision of QA")
        dlg.get_by_label("Retest needed").select_option("no")
        dlg.get_by_role("button", name="Sign").click()
        sign()
        page.get_by_text("Test deviation closed.").wait_for()
        check(f"{label}: the closure is sent with the retest decision", api.calls[-1][1]["retest_required"] is False)
        as_user("qa", "/validation/protocols/p1")
        page.get_by_role("button", name="Close with the result").click()
        dlg = page.get_by_role("dialog")
        dlg.get_by_label("Result").select_option("accepted")
        dlg.get_by_label("Conclusion").fill("Accepted: the failure was a role set-up, corrected and accepted by QA")
        dlg.get_by_role("button", name="Sign").click()
        sign()
        page.get_by_text("Protocol closed.").wait_for()
        check(f"{label}: the protocol shows its result and the report link", "Result: accepted" in page.locator("main").inner_text()
              and page.get_by_role("link", name="Download the report (PDF/A)").get_attribute("href") == "/api/v1/validation/protocols/p1/report")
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
