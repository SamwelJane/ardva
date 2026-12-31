"""Browser test of deviations and CAPAs: report, classify and assign, plan a CAPA,
investigate and submit, approve and close with a signature, record the CAPA as
done and check its effectiveness. Against an in-memory stand-in API."""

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
USERS = {
    "op": ("u1", "Operator One", ["deviation.report"]),
    "qa": ("u2", "QA One", ["quality.read", "deviation.report", "deviation.triage", "capa.manage", "capa.verify"]),
    "inv": ("u3", "Investigator One", ["quality.read", "deviation.report", "deviation.investigate"]),
    "appr": ("u4", "Approver One", ["quality.read", "deviation.approve"]),
}
FORM = {"categories": ["equipment", "process", "material"], "investigation_days": {"minor": 30, "major": 30, "critical": 15},
        "root_cause_methods": ["five_whys", "fishbone"], "root_cause_categories": ["equipment", "human_error"]}


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))


class Api:
    def __init__(self):
        self.user = "op"
        self.dev: dict | None = None
        self.capas: list[dict] = []
        self.sigs: list[dict] = []
        self.calls: list[tuple[str, dict]] = []
        self.missing_header: list[str] = []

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

        def error(status, code, message, details=None):
            reply(status, {"error": {"code": code, "message": message, "details": details or {}}})

        if method != "GET":
            self.calls.append((path, body))
        d = self.dev
        if path == "/api/v1/auth/me":
            return reply(200, {"stage": "done", "user": {"id": uid, "username": self.user, "full_name": name},
                               "tenant": {"id": "t1", "code": "ALPHA", "name": "Demo Company Alpha", "hosting": "cloud",
                                          "industry": "pharma", "time_zone": "Africa/Nairobi", "is_demo": True},
                               "permissions": perms, "modules": [{"code": "quality", "name": "Quality management", "sort": 2}],
                               "session_idle_minutes": 15, "signature_needs_code": False})
        if path == "/api/v1/tasks":
            t = {"deviations_to_triage": [], "investigations": [], "deviations_to_approve": [], "capas_to_do": [],
                 "capas_to_verify": []}
            if d and d["status"] == "reported" and "deviation.triage" in perms:
                t["deviations_to_triage"] = [{**d}]
            if d and d["status"] == "approval" and "deviation.approve" in perms:
                t["deviations_to_approve"] = [{**d}]
            t["capas_to_do"] = [c for c in self.capas if c["owner_id"] == uid and c["status"] == "open"]
            return reply(200, {"documents_to_sign": [], "drafts": [], "templates_to_approve": [], "entries_to_verify": [],
                               "copies_to_retrieve": [], "training": [], **t, "total": sum(len(v) for v in t.values())})
        if path == "/api/v1/deviations/form":
            return reply(200, FORM)
        if path == "/api/v1/departments":
            return reply(200, [{"id": "dep1", "code": "WH", "name": "Warehouse", "site_id": None, "active": True, "row_version": 1}])
        if path == "/api/v1/people-directory":
            return reply(200, [{"id": u, "full_name": n, "job_title": None} for (u, n, _) in USERS.values()])
        if path == "/api/v1/deviations" and method == "GET":
            return reply(200, [d] if d else [])
        if path == "/api/v1/deviations" and method == "POST":
            self.dev = {"id": "dv1", "number": "DEV-2026-0001", "status": "reported", "classification": None, "row_version": 1,
                        "reported_by": uid, "reported_by_name": name, "reported_at": "2026-12-30T08:00:00Z",
                        "investigator_id": None, "investigator_name": None, "due_date": None, "department_name": "Warehouse",
                        "reported_late": False, "overdue": False, "capas": 0, "triaged_by_name": None,
                        "classification_reason": None, "root_cause_method": None, "root_cause_category": None,
                        "root_cause": None, "product_impact": None, "other_batches": None, "conclusion": None,
                        "no_capa_reason": None, "returned_reason": None, "closed_by_name": None, "closed_at": None,
                        "cancel_reason": None, **{k: body[k] for k in ("title", "description", "category", "location",
                                                                     "occurred_at", "discovered_at", "immediate_action",
                                                                     "department_id")},
                        "batches": [b.upper() for b in body["batches"]]}
            return reply(201, {"id": "dv1", "number": "DEV-2026-0001"})
        if path == "/api/v1/deviations/dv1":
            return reply(200, {"deviation": d, "capas": self.capas, "signatures": self.sigs})
        if path == "/api/v1/deviations/dv1/triage":
            inv = USERS["inv"]
            d.update(status="investigation", classification=body["classification"], classification_reason=body["reason"],
                     investigator_id=body["investigator_id"], investigator_name=inv[1] if body["investigator_id"] == inv[0] else "?",
                     due_date=body["due_date"], triaged_by_name=name, row_version=d["row_version"] + 1)
            return reply(200, {"row_version": d["row_version"], "due_date": body["due_date"]})
        if path == "/api/v1/capas" and method == "POST":
            self.capas.append({"id": "c1", "number": "CAPA-2026-0001", "source": "deviation", "deviation_id": "dv1",
                               "deviation_number": d["number"], "kind": body["kind"], "action": body["action"],
                               "owner_id": body["owner_id"], "owner_name": "Investigator One", "due_date": body["due_date"],
                               "effectiveness_due": body["effectiveness_due"], "status": "open", "row_version": 1,
                               "implemented_at": None, "verified_at": None, "verified_by_name": None,
                               "effectiveness_criteria": body["effectiveness_criteria"], "implementation": None,
                               "effectiveness_result": None, "cancel_reason": None, "overdue": False, "check_due": False})
            return reply(201, {"id": "c1", "number": "CAPA-2026-0001"})
        if path == "/api/v1/deviations/dv1/investigation":
            d.update({k: body[k] for k in ("root_cause_method", "root_cause_category", "root_cause", "product_impact",
                                           "other_batches", "conclusion", "no_capa_reason")}, row_version=d["row_version"] + 1)
            return reply(200, {"row_version": d["row_version"]})
        if path == "/api/v1/deviations/dv1/submit":
            missing = [k for k in ("root_cause", "product_impact", "other_batches", "conclusion") if not d[k]]
            if missing:
                return error(422, "investigation_incomplete", "Complete the investigation before submitting it.",
                             {"fields": {k: "Required." for k in missing}})
            d.update(status="approval", row_version=d["row_version"] + 1)
            return reply(200, {"row_version": d["row_version"]})
        if path == "/api/v1/deviations/dv1/close":
            if body["signature"]["password"] != PW:
                return error(401, "signature_failed", "The password or code is not correct. Nothing was signed.")
            d.update(status="closed", closed_by_name=name, row_version=d["row_version"] + 1)
            self.sigs.append({"id": "s1", "meaning": "approved", "signer_name": name, "signer_username": self.user,
                              "signer_user_id": uid, "signed_at": "2026-12-30T12:00:00Z", "record_version": 4,
                              "reason": body.get("comment")})
            return reply(200, {"row_version": d["row_version"]})
        if path == "/api/v1/capas" and method == "GET":
            mine = q.get("mine") == ["true"]
            return reply(200, [c for c in self.capas if not mine or c["owner_id"] == uid])
        if path == "/api/v1/capas/c1/implement":
            self.capas[0].update(status="implemented", implementation=body["implementation"], row_version=2)
            return reply(200, {"row_version": 2})
        if path == "/api/v1/capas/c1/verify":
            self.capas[0].update(status="effective" if body["effective"] else "not_effective",
                                 effectiveness_result=body["result"], verified_by_name=name, row_version=3)
            return reply(200, {"row_version": 3, "status": self.capas[0]["status"]})
        return error(404, "not_found", f"no stand-in for {method} {path}")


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

        # ---- the operator reports
        as_user("op", "/modules/quality")
        page.get_by_text("No open deviations").wait_for()
        page.get_by_role("button", name="Report a deviation").click()
        dlg = page.get_by_role("dialog")
        dlg.get_by_role("button", name="Continue").click()
        check(f"{label}: a step says what it still needs, field by field", dlg.locator(".field-error").count() == 3)
        dlg.get_by_label("What happened, in a few words").fill("Cold room 1 above 8 °C")
        dlg.get_by_label("Description").fill("Cold room 1 read 9.4 °C for two hours overnight")
        dlg.get_by_label("Kind").select_option("equipment")
        dlg.get_by_role("button", name="Continue").click()
        dlg.get_by_label("Department").select_option("dep1")
        dlg.get_by_label("Batches affected").fill("b1001, B1002")
        dlg.get_by_role("button", name="Back").click()
        check(f"{label}: going back keeps what was typed", dlg.get_by_label("Kind").input_value() == "equipment")
        dlg.get_by_role("button", name="Continue").click()
        dlg.get_by_role("button", name="Continue").click()
        dlg.get_by_role("button", name="Continue").click()
        check(f"{label}: cannot report without the immediate action", dlg.locator(".field-error").count() == 1 and dlg.get_by_role("button", name="Report").count() == 0)
        dlg.get_by_label("What was done straight away").fill("Stock quarantined and moved to cold room 2")
        dlg.get_by_role("button", name="Continue").click()
        check(f"{label}: the whole report is shown before it is sent", all(t in dlg.inner_text() for t in ("Cold room 1 above 8 °C", "b1001, B1002", "Stock quarantined")) and api.calls == [])
        dlg.get_by_role("button", name="Report").click()
        page.get_by_role("heading", name="DEV-2026-0001 Cold room 1 above 8 °C").wait_for()
        check(f"{label}: the report is sent with its batches and times",
              api.calls[0][1]["batches"] == ["b1001", "B1002"] and api.calls[0][1]["occurred_at"].endswith("Z"))
        check(f"{label}: a reporter cannot classify", page.get_by_role("heading", name="Classify and assign").count() == 0)

        # ---- QA classifies, assigns and plans a CAPA
        as_user("qa", "/")
        page.get_by_role("link", name="Classify DEV-2026-0001 Cold room 1 above 8 °C").click()
        page.get_by_role("heading", name="Classify and assign").wait_for()
        page.get_by_label("Classification", exact=True).select_option("major")
        check(f"{label}: the due date follows the classification", page.get_by_label("Investigation due").input_value() != "")
        page.get_by_label("Investigator").select_option("u3")
        page.get_by_label("Why this classification").fill("Two released batches stored out of range")
        page.get_by_role("button", name="Classify and assign").click()
        page.get_by_text("Classified and assigned to the investigator.").wait_for()
        page.get_by_role("button", name="Plan a CAPA").click()
        dlg = page.get_by_role("dialog")
        dlg.get_by_label("Action").fill("Replace the door seal of cold room 1")
        dlg.get_by_label("How its effect will be judged").fill("No temperature excursion or door alarm for three months")
        dlg.get_by_role("button", name="Plan").click()
        page.get_by_text("CAPA planned.").wait_for()
        check(f"{label}: the CAPA is planned with the investigator as owner",
              next(b for pth, b in api.calls if pth == "/api/v1/capas")["owner_id"] == "u3")

        # ---- the investigator investigates
        as_user("inv", "/deviations/dv1")
        page.get_by_role("heading", name="Investigation").wait_for()
        page.get_by_role("button", name="Submit for approval").click()
        page.get_by_text("Complete the investigation before submitting it.").wait_for()
        check(f"{label}: missing fields are pointed out", page.locator(".field-error").count() >= 3)
        page.get_by_label("How the root cause was found").select_option("five_whys")
        page.get_by_label("Kind of root cause").select_option("equipment")
        page.get_by_label("Root cause", exact=True).fill("Door seal worn; the door did not close fully after loading")
        page.get_by_label("Impact on the product").fill("Stability data cover 2 h at up to 25 °C; no impact")
        page.get_by_label("Other batches or products affected").fill("No other batches were in the room")
        page.get_by_label("Conclusion").fill("No impact on quality")
        page.get_by_role("button", name="Submit for approval").click()
        page.get_by_text("Investigation submitted for approval.").wait_for()
        check(f"{label}: the investigation is saved before it is submitted",
              [pth for pth, _ in api.calls][-2:] == ["/api/v1/deviations/dv1/investigation", "/api/v1/deviations/dv1/submit"])
        page.screenshot(path=str(shots / f"{label}-deviation.png"), full_page=True)

        # ---- the approver closes with a signature
        as_user("appr", "/")
        page.get_by_role("link", name="Approve the investigation of DEV-2026-0001 Cold room 1 above 8 °C").click()
        page.get_by_role("button", name="Approve and close").click()
        dlg = page.get_by_role("dialog")
        check(f"{label}: the signature names the root cause and CAPAs", "CAPA-2026-0001" in dlg.inner_text())
        dlg.get_by_label("Password").fill(PW)
        dlg.get_by_role("button", name="Sign").click()
        page.get_by_text("DEV-2026-0001 is closed.").wait_for()
        check(f"{label}: closed with the approval signature shown", page.get_by_text("Approved and closed by Approver One").count() == 1)

        # ---- the CAPA is done, then checked
        as_user("inv", "/modules/quality/capas")
        page.get_by_role("button", name="Record as done").click()
        dlg = page.get_by_role("dialog")
        dlg.get_by_label("What was done").fill("Seal replaced by engineering, work order WO-118")
        dlg.get_by_role("button", name="Save").click()
        page.get_by_text("CAPA-2026-0001 recorded as done.").wait_for()
        check(f"{label}: the owner cannot check their own CAPA", page.get_by_role("button", name="Check effectiveness").count() == 0)
        as_user("qa", "/modules/quality/capas")
        page.get_by_role("button", name="Check effectiveness").click()
        dlg = page.get_by_role("dialog")
        dlg.get_by_label("Did it work?").select_option("yes")
        dlg.get_by_label("What showed it").fill("No excursion or door alarm in the three months after")
        dlg.get_by_role("button", name="Sign").click()
        dlg = page.get_by_role("dialog")
        dlg.get_by_label("Password").fill(PW)
        dlg.get_by_role("button", name="Sign").click()
        page.get_by_text("CAPA-2026-0001 recorded as effective.").wait_for()
        check(f"{label}: CAPA verified effective", api.capas[0]["status"] == "effective")
        page.screenshot(path=str(shots / f"{label}-capas.png"), full_page=True)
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
