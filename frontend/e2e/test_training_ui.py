"""Browser test of the training screens (my training, assessment, read-and-
understood signature, programmes) and the standard logbook library,
against an in-memory stand-in API. Run after the build."""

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


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))


class Api:
    def __init__(self):
        self.assignment = {"id": "a1", "status": "assigned", "due_date": "2027-01-10", "assigned_at": "2027-01-04T08:00:00Z",
                           "completed_at": None, "score": None, "row_version": 1, "source": "curriculum",
                           "number": "SOP-0001", "title": "Gowning for grade C areas", "version_no": 2, "version_id": "v2",
                           "document_id": "d1", "overdue": False, "questions": 2, "user_id": "u1",
                           "body": "1. Wash hands.\n2. Put on the coverall.\n3. Face mask.", "change_summary": "Face mask added",
                           "document_title": "Gowning for grade C areas"}
        self.curricula = []
        self.imported: list[str] = []
        self.attempts: list[float] = []
        self.missing_header: list[str] = []

    def handle(self, route: Route):
        req = route.request
        url = urlparse(req.url)
        path, method = url.path, req.method
        body = json.loads(req.post_data) if req.post_data else {}
        if method != "GET" and req.headers.get("x-ardva-client") != "web":
            self.missing_header.append(path)

        def reply(status, data=None):
            route.fulfill(status=status, content_type="application/json", body="" if data is None else json.dumps(data))

        def error(status, code, message, details=None):
            reply(status, {"error": {"code": code, "message": message, "details": details or {}}})

        if path == "/api/v1/auth/me":
            return reply(200, {"stage": "done", "user": {"id": "u1", "username": "operator.one", "full_name": "Operator One"},
                               "tenant": {"id": "t1", "code": "ALPHA", "name": "Demo Company Alpha", "hosting": "cloud",
                                          "industry": "pharma", "time_zone": "Africa/Nairobi", "is_demo": True},
                               "permissions": ["docs.read", "training.read", "training.manage", "training.assess", "logbook.design"],
                               "modules": [{"code": "documents", "name": "Document management", "sort": 1},
                                           {"code": "training", "name": "Training and personnel", "sort": 7}],
                               "session_idle_minutes": 15, "signature_needs_code": False})
        if path == "/api/v1/training-records/workspace":
            a = {**self.assignment, "kind": "document", "programme": "Production operators", "source_ref": None}
            return reply(200, {"person": {"full_name": "Operator One"}, "open": [a] if a["status"] == "assigned" else [], "total": {"required": 1, "held": 0, "late": 0, "open": 1, "pct": 0},
                               "sessions": [], "practicals": [], "competence": [], "qualifications": [], "leads": False})
        if path == "/api/v1/tasks":
            return reply(200, {"total": 0})
        if path == "/api/v1/training/assignments/a1":
            return reply(200, {"assignment": self.assignment, "pass_mark": 80,
                               "questions": [{"id": "q1", "text": "What do you do first?", "options": ["Put on the coverall", "Wash hands"]},
                                             {"id": "q2", "text": "Which area is this for?", "options": ["Grade A", "Grade C"]}]})
        if path == "/api/v1/training/assignments/a1/complete":
            right = body["answers"] == {"q1": 1, "q2": 1}
            score = 100.0 if right else 50.0
            self.attempts.append(score)
            if not right:
                return error(422, "assessment_failed", "You scored 50%. 80% is needed. Read the document again and retry.",
                             {"score": 50.0, "pass_mark": 80})
            if body["signature"]["password"] != PW:
                return error(401, "signature_failed", "The password or code is not correct. Nothing was signed.")
            self.assignment.update(status="completed", completed_at="2027-01-04T10:00:00Z", score=100.0, row_version=2)
            return reply(200, {"completed_at": "2027-01-04T10:00:00Z", "score": 100.0})
        if path == "/api/v1/training/curricula" and method == "GET":
            return reply(200, self.curricula)
        if path == "/api/v1/training/curricula" and method == "POST":
            self.curricula.append({"id": "c1", "code": body["code"], "name": body["name"], "description": body["description"],
                                   "due_days": body["due_days"], "active": True, "row_version": 1, "roles": [], "documents": [], "kind": "role", "objectives": None,
                                   "refresher_months": None, "effectiveness_days": body["effectiveness_days"], "audience": [], "courses": [], "activities": [], "people": 0, "progress": []})
            return reply(201, {"id": "c1", "row_version": 1})
        if path == "/api/v1/training-records/programmes/c1":
            return reply(200, self.curricula[0])
        if path == "/api/v1/training-records/lookups/documents":
            return reply(200, [{"id": "d1", "value": "SOP-0001", "label": "SOP-0001 Gowning for grade C areas"}])
        if path == "/api/v1/training/curricula/c1/links":
            c = self.curricula[0]
            if body.get("role_id"):
                c["roles"].append({"link_id": "l1", "role_id": body["role_id"], "role_name": "Production operator"})
                return reply(201, {"assigned": 0})
            c["documents"].append({"link_id": "l2", "document_id": body["document_id"], "number": "SOP-0001",
                                   "title": "Gowning for grade C areas"})
            return reply(201, {"assigned": 3})
        if path == "/api/v1/training-records/lookups/roles":
            return reply(200, [{"id": "r9", "value": "operator", "label": "Production operator"}])
        if path == "/api/v1/roles":
            return reply(200, [{"id": "r9", "code": "operator", "name": "Production operator", "description": "",
                                "permissions": [], "is_system": False, "active": True, "row_version": 1, "holders": 3}])
        if path == "/api/v1/documents":
            return reply(200, [{"id": "d1", "number": "SOP-0001", "title": "Gowning for grade C areas", "status": "effective",
                                "group_code": "sop_bmr", "doc_type": "sop", "department_id": None, "department_name": None,
                                "review_due": "2029-01-04", "review_period_months": 24, "row_version": 1,
                                "effective_version": 2, "effective_at": None, "open_version_id": None, "open_version": None,
                                "open_status": None, "review_due_soon": False}])
        if path == "/api/v1/logbook-templates":
            return reply(200, [])
        if path == "/api/v1/logbook-library":
            cat = parse_qs(url.query).get("category", ["1"])[0]
            logbooks = [{"id": f"{cat}.1", "category": cat, "category_name": "Production and manufacturing",
                         "name": "Equipment usage log", "header": [{"key": "equipment", "label": "Equipment name and ID"}],
                         "columns": [{"key": "date", "label": "Date", "type": "date"},
                                     {"key": "batch_no", "label": "Batch no.", "type": "text"}],
                         "imported_as": "STD-1-1" if "1.1" in self.imported else None}]
            return reply(200, {"categories": [{"code": "1", "name": "Production and manufacturing", "logbooks": 17},
                                              {"code": "2", "name": "Engineering and maintenance", "logbooks": 10}],
                               "logbooks": logbooks})
        if path.startswith("/api/v1/logbook-library/") and path.endswith("/import"):
            self.imported.append(path.split("/")[4])
            return reply(201, {"id": "t1", "version_no": 1, "row_version": 1})
        if path == "/api/v1/logbook-templates/t1":
            t = {"id": "t1", "code": "STD-1-1", "version_no": 1, "name": "Equipment usage log", "purpose": "", "status": "draft", "verify_all": False, "header": [], "layout": {}, "instructions": "",
                 "columns": [{"key": "date", "label": "Date", "type": "date"}], "created_by": "u1", "created_by_name": "Jane Doe", "created_at": "2027-01-04T08:00:00Z", "row_version": 1}
            return reply(200, {"format": t, "versions": [t], "compared_with": None, "changes": [], "before": None, "identity": {}, "signatures": [], "books": [], "can": {"design": True, "approve": False}})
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

        page.goto(f"{BASE}/modules/training")
        page.get_by_role("heading", name="My training").wait_for()
        page.get_by_role("link", name="SOP-0001 Gowning for grade C areas").click()
        page.get_by_role("heading", name="SOP-0001 Gowning for grade C areas").wait_for()
        check(f"{label}: the document text is shown to read", "Face mask" in page.locator(".doc-body").inner_text())
        confirm = page.get_by_role("button", name="I have read and understood this document")
        check(f"{label}: cannot confirm before answering every question", confirm.is_disabled())
        page.get_by_label("Put on the coverall").check()
        page.get_by_label("Grade C").check()
        confirm.click()
        dlg = page.get_by_role("dialog")
        check(f"{label}: signature meaning is read and understood", "Read and understood" in dlg.inner_text())
        dlg.get_by_label("Password").fill(PW)
        dlg.get_by_role("button", name="Sign").click()
        page.get_by_text("You scored 50%").wait_for()
        check(f"{label}: a failed assessment is shown with the score and the answers are cleared",
              not page.get_by_label("Put on the coverall").is_checked() and api.attempts == [50.0])
        page.get_by_label("Wash hands").check()
        page.get_by_label("Grade C").check()
        confirm.click()
        dlg = page.get_by_role("dialog")
        dlg.get_by_label("Password").fill(PW)
        dlg.get_by_role("button", name="Sign").click()
        page.get_by_text("Training completed with 100%").wait_for()
        check(f"{label}: training completed after passing and signing", api.assignment["status"] == "completed")
        page.screenshot(path=str(shots / f"{label}-training.png"), full_page=True)

        page.goto(f"{BASE}/modules/training/curricula")
        page.get_by_role("button", name="New programme").click()
        dlg = page.get_by_role("dialog")
        dlg.get_by_label("Code").fill("prd-ops")
        dlg.get_by_label("Name", exact=True).fill("Production operators")
        dlg.get_by_role("button", name="Create").click()
        page.get_by_role("heading", name="PRD-OPS Production operators").wait_for()
        page.get_by_role("button", name="Add a role").click()
        page.get_by_role("dialog").get_by_label("Role").select_option("r9")
        page.get_by_role("dialog").get_by_role("button", name="Add", exact=True).click()
        page.get_by_text("Added. 0 new trainings were assigned.").wait_for()
        page.get_by_role("button", name="Add a document").click()
        page.get_by_role("dialog").get_by_label("Document").select_option("d1")
        page.get_by_role("dialog").get_by_role("button", name="Add").click()
        page.get_by_text("Added. 3 new trainings were assigned.").wait_for()
        check(f"{label}: a programme takes a role and a document and reports new assignments", True)

        page.goto(f"{BASE}/modules/documents/templates")
        page.get_by_role("button", name="Standard library").click()
        dlg = page.get_by_role("dialog")
        dlg.get_by_role("button", name="Equipment usage log").click()
        check(f"{label}: library logbook can be previewed as paper", "Batch no." in dlg.locator(".sheet").first.inner_text())
        dlg.get_by_role("button", name="Add", exact=True).click()
        page.get_by_role("heading", name="STD-1-1 version 1").wait_for()
        check(f"{label}: library logbook added as a draft template", api.imported == ["1.1"])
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
