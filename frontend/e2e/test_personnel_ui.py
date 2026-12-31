"""Browser test of qualifications, the visitor log, training effectiveness
checks and calculated logbook columns, against an in-memory stand-in API.
Run after the build."""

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
ME = "u1"
QUESTIONS = {"fever": "Do you have a fever?", "stomach": "Diarrhoea or vomiting?", "skin": "Open wound or rash?",
             "respiratory": "Cough or cold?", "contact": "Contact with infectious disease?"}
AREAS = {"office": "Offices only", "non_gmp": "Non-GMP areas", "gmp": "GMP areas", "clean": "Clean rooms (graded areas)"}
COLUMNS = [{"key": "start_time", "label": "Start time", "type": "time"},
           {"key": "end_time", "label": "End time", "type": "time"},
           {"key": "total_time", "label": "Total time", "type": "calc", "unit": "min",
            "calc": {"op": "duration", "from": "start_time", "to": "end_time"}, "max": 180}]


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))


class Api:
    def __init__(self):
        self.types: list[dict] = []
        self.quals: list[dict] = []
        self.visits: list[dict] = []
        self.checks = [{"id": "k1", "assignment_id": "a1", "user_id": "u2", "full_name": "Operator Two", "number": "SOP-0001",
                        "title": "Aseptic behaviour", "version_no": 1, "due_date": "2027-02-03", "status": "pending",
                        "observation": None, "checked_at": None, "checked_by_name": None, "retraining_id": None,
                        "row_version": 1, "due": True}]
        self.entries: list[dict] = []
        self.sent_values: list[dict] = []
        self.signed: list[str] = []
        self.missing_header: list[str] = []

    def handle(self, route: Route):
        req = route.request
        url = urlparse(req.url)
        path, method = url.path, req.method
        q = parse_qs(url.query)
        body = json.loads(req.post_data) if req.post_data else {}
        if method != "GET" and req.headers.get("x-ardva-client") != "web":
            self.missing_header.append(path)

        def reply(status, data=None):
            route.fulfill(status=status, content_type="application/json", body="" if data is None else json.dumps(data))

        def error(status, code, message, details=None):
            reply(status, {"error": {"code": code, "message": message, "details": details or {}}})

        if path == "/api/v1/auth/me":
            return reply(200, {"stage": "done", "user": {"id": ME, "username": "qa.one", "full_name": "QA One"},
                               "tenant": {"id": "t1", "code": "ALPHA", "name": "Demo Company Alpha", "hosting": "cloud",
                                          "industry": "pharma", "time_zone": "Africa/Nairobi", "is_demo": True},
                               "permissions": ["docs.read", "training.read", "training.manage", "training.qualify",
                                               "training.effect", "visitors.manage", "logbook.read", "logbook.enter",
                                               "logbook.design"],
                               "modules": [{"code": "documents", "name": "Document management", "sort": 1},
                                           {"code": "training", "name": "Training and personnel", "sort": 7}],
                               "session_idle_minutes": 15, "signature_needs_code": False})
        if path == "/api/v1/tasks":
            return reply(200, {"documents_to_sign": [], "drafts": [], "templates_to_approve": [], "entries_to_verify": [],
                               "copies_to_retrieve": [], "training": [],
                               "qualifications_expiring": [{"id": "q9", "code": "GOWN-B", "type_name": "Grade B gowning",
                                                            "valid_until": "2027-02-01", "expired": False}],
                               "effectiveness_checks": [{"id": "k1", "full_name": "Operator Two", "number": "SOP-0001",
                                                         "version_no": 1, "due_date": "2027-02-03"}],
                               "visitors_on_site": [], "total": 2})
        if path == "/api/v1/people-directory":
            return reply(200, [{"id": ME, "full_name": "QA One", "job_title": "QA officer", "department_name": None},
                               {"id": "u2", "full_name": "Operator Two", "job_title": "Operator", "department_name": None}])
        if path == "/api/v1/qualification-types" and method == "GET":
            return reply(200, self.types)
        if path == "/api/v1/qualification-types":
            self.types.append({"id": "qt1", "code": body["code"], "name": body["name"], "description": body["description"],
                               "valid_months": body["valid_months"], "document_id": None, "document_number": None,
                               "active": True, "row_version": 1})
            return reply(201, {"id": "qt1"})
        if path == "/api/v1/qualifications" and method == "GET":
            cur = q.get("current_only") != ["false"]
            return reply(200, [x for x in self.quals if not cur or x["status"] == "active"])
        if path == "/api/v1/qualifications":
            if body["user_id"] == ME:
                return error(409, "segregation_of_duties", "An assessor cannot qualify themselves.")
            if body["signature"]["password"] != PW:
                return error(401, "signature_failed", "The password or code is not correct. Nothing was signed.")
            self.signed.append("qualified")
            self.quals.append({"id": "q1", "user_id": body["user_id"], "full_name": "Operator Two", "code": "GOWN-B",
                               "type_name": "Grade B gowning", "status": "active", "granted_at": "2027-01-04T09:00:00Z",
                               "valid_until": "2027-07-04", "assessor_name": "QA One", "evidence": body["evidence"],
                               "revoked_reason": None, "row_version": 1, "expired": False, "expiring": False})
            return reply(201, {"id": "q1", "valid_until": "2027-07-04"})
        if path == "/api/v1/qualifications/q1/revoke":
            self.quals[0].update(status="revoked", revoked_reason=body["reason"])
            return reply(204)
        if path == "/api/v1/visits/form":
            return reply(200, {"health_questions": QUESTIONS, "areas": AREAS})
        if path == "/api/v1/visits" and method == "GET":
            on = q.get("on_site") != ["false"]
            return reply(200, [v for v in self.visits if not on or v["departed_at"] is None])
        if path == "/api/v1/visits":
            if body["areas"] in ("gmp", "clean") and any(body["health_answers"].values()):
                return error(422, "health_refused", "Not allowed in GMP areas.")
            self.visits.append({"id": "v1", "visitor_name": body["visitor_name"], "organisation": body["organisation"],
                                "purpose": body["purpose"], "host_name": "Operator Two", "areas": body["areas"],
                                "badge_no": body["badge_no"], "health_ok": True, "briefing_given": body["briefing_given"],
                                "arrived_at": "2027-01-04T09:00:00Z", "departed_at": None, "signed_in_by_name": "QA One",
                                "signed_out_by_name": None})
            return reply(201, {"id": "v1", "arrived_at": "2027-01-04T09:00:00Z"})
        if path == "/api/v1/visits/v1/sign-out":
            self.visits[0].update(departed_at="2027-01-04T11:00:00Z", signed_out_by_name="QA One")
            return reply(200, {"departed_at": "2027-01-04T11:00:00Z"})
        if path == "/api/v1/effectiveness-checks" and method == "GET":
            pend = q.get("pending_only") != ["false"]
            return reply(200, [c for c in self.checks if not pend or c["status"] == "pending"])
        if path == "/api/v1/effectiveness-checks/k1":
            self.signed.append("verified")
            status = "effective" if body["effective"] else "not_effective"
            self.checks[0].update(status=status, observation=body["observation"], checked_by_name="QA One",
                                  checked_at="2027-02-03T10:00:00Z", retraining_id=None if body["effective"] else "a2")
            return reply(200, {"status": status, "retraining_id": self.checks[0]["retraining_id"]})
        if path == "/api/v1/logbook-templates" and method == "GET":
            return reply(200, [])
        if path == "/api/v1/logbooks/lb1":
            return reply(200, {"logbook": {"id": "lb1", "number": "LB-00001", "title": "Granulator 1", "status": "open",
                                           "location": None, "department_id": None, "department_name": None,
                                           "template_code": "STD-1-1", "template_version": 1,
                                           "template_name": "Equipment usage log", "opened_at": "2027-01-04T08:00:00Z",
                                           "row_version": 1, "columns": COLUMNS, "verify_all": False, "header": [],
                                           "header_values": {}},
                               "entries": self.entries})
        if path == "/api/v1/logbooks/lb1/entries":
            self.sent_values.append(body["values"])
            if "total_time" in body["values"]:
                return error(422, "bad_entry", "Check the highlighted fields.",
                             {"fields": {"total_time": "Calculated by the system; do not type it."}})
            seq = len(self.entries) + 1
            self.entries.append({"id": f"e{seq}", "seq_no": seq, "values": {**body["values"], "total_time": 210},
                                 "comment": body.get("comment"), "status": "recorded", "needs_verification": False,
                                 "entered_by": ME, "entered_by_name": "QA One", "entered_at": "2027-01-04T11:00:00Z",
                                 "verified_by": None, "verified_by_name": None, "verified_at": None, "corrects_id": None,
                                 "correction_reason": None, "row_version": 1, "corrected_by_seq": None})
            return reply(201, {"id": f"e{seq}", "seq_no": seq, "status": "recorded", "excursions": {"total_time": "above_limit"}})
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

        # ---- home: the new waiting items
        page.goto(f"{BASE}/")
        page.get_by_text("Waiting for you (2)").wait_for()
        check(f"{label}: home lists an expiring qualification and a due effectiveness check",
              page.get_by_text("Your Grade B gowning qualification expires 2027-02-01").count() == 1
              and page.get_by_text("Check training of Operator Two on SOP-0001 v1").count() == 1)

        # ---- qualifications
        page.goto(f"{BASE}/modules/training/qualifications")
        page.get_by_role("heading", name="Qualifications", exact=True).wait_for()
        check(f"{label}: cannot qualify before a qualification type exists",
              page.get_by_role("button", name="Qualify a person").is_disabled())
        page.get_by_role("button", name="New qualification type").click()
        dlg = page.get_by_role("dialog")
        dlg.get_by_label("Code").fill("gown-b")
        dlg.get_by_label("Name").fill("Grade B gowning")
        dlg.get_by_label("Valid for (months)").fill("6")
        dlg.get_by_role("button", name="Create").click()
        page.get_by_text("valid 6 months").wait_for()
        page.get_by_role("button", name="Qualify a person").click()
        dlg = page.get_by_role("dialog")
        people = dlg.get_by_label("Person").locator("option").all_inner_texts()
        check(f"{label}: the assessor is not offered as the person to qualify", not any("QA One" in x for x in people), str(people))
        dlg.get_by_label("Person").select_option("u2")
        dlg.get_by_label("Qualification").select_option("qt1")
        dlg.get_by_label("What you observed").fill("Gowning observed; glove prints 0 CFU")
        dlg.get_by_role("button", name="Sign").click()
        dlg = page.get_by_role("dialog")
        check(f"{label}: signature meaning is assessed and qualified", "Assessed and qualified" in dlg.inner_text())
        dlg.get_by_label("Password").fill(PW)
        dlg.get_by_role("button", name="Sign").click()
        page.get_by_text("Operator Two is qualified for Grade B gowning until 2027-07-04.").wait_for()
        check(f"{label}: qualification shown with its assessor and status",
              "QA One" in page.locator("table").inner_text() and "qualified" in page.locator("table").inner_text())
        page.screenshot(path=str(shots / f"{label}-qualifications.png"), full_page=True)
        page.locator("tr", has_text="Operator Two").get_by_role("button", name="Revoke").click()
        dlg = page.get_by_role("dialog")
        dlg.get_by_label("Reason").fill("Glove print failed on a routine check")
        dlg.get_by_role("button", name="Revoke").click()
        page.get_by_text("No qualifications yet").wait_for()
        page.get_by_label("Show replaced and revoked qualifications").check()
        page.get_by_text("Revoked: Glove print failed").wait_for()
        check(f"{label}: revoked qualification stays visible with its reason", True)

        # ---- visitors
        page.goto(f"{BASE}/modules/training/visitors")
        page.get_by_text("No visitors on site").wait_for()
        page.get_by_role("button", name="Sign a visitor in").click()
        dlg = page.get_by_role("dialog")
        dlg.get_by_label("Visitor's name").fill("Visitor One")
        dlg.get_by_label("Organisation").fill("Supplier Ltd")
        dlg.get_by_label("Purpose of the visit").fill("Supplier audit")
        dlg.get_by_label("Host").select_option("u2")
        dlg.get_by_label("Areas the visitor will enter").select_option("clean")
        for k, qtext in QUESTIONS.items():
            dlg.get_by_role("radiogroup", name=qtext).get_by_label("Yes" if k == "fever" else "No").check()
        sign_in = dlg.get_by_role("button", name="Sign in")
        check(f"{label}: a visitor with a health concern cannot be signed into clean rooms",
              sign_in.is_disabled() and dlg.get_by_text("may not enter GMP or clean areas").count() == 1)
        dlg.get_by_role("radiogroup", name=QUESTIONS["fever"]).get_by_label("No").check()
        check(f"{label}: the briefing is needed before clean rooms", sign_in.is_disabled())
        dlg.get_by_label("Hygiene and gowning briefing given").check()
        sign_in.click()
        page.get_by_text("Visitor One is signed in.").wait_for()
        check(f"{label}: visitor on site with their area", "Clean rooms" in page.locator("table").inner_text())
        page.screenshot(path=str(shots / f"{label}-visitors.png"), full_page=True)
        page.get_by_role("button", name="Sign out Visitor One").click()
        page.get_by_text("Visitor One is signed out.").wait_for()
        page.get_by_label("Show a past day").check()
        page.get_by_label("Day", exact=True).fill("2027-01-04")
        page.locator("tr", has_text="Visitor One").wait_for()
        check(f"{label}: the day's log keeps who signed the visitor out", "by QA One" in page.locator("table").inner_text())

        # ---- effectiveness
        page.goto(f"{BASE}/modules/training/effectiveness")
        page.get_by_role("button", name="Record the check").click()
        dlg = page.get_by_role("dialog")
        dlg.get_by_label("Was the training effective?").select_option("no")
        dlg.get_by_label("What you observed").fill("Blocked first air during the media fill")
        check(f"{label}: retraining is explained before signing", dlg.get_by_text("assigned the same version again").count() == 1)
        dlg.get_by_role("button", name="Sign").click()
        dlg = page.get_by_role("dialog")
        dlg.get_by_label("Password").fill(PW)
        dlg.get_by_role("button", name="Sign").click()
        page.get_by_text("has been assigned retraining on SOP-0001").wait_for()
        check(f"{label}: effectiveness check signed and retraining reported", api.signed == ["qualified", "verified"])

        # ---- calculated column in a logbook
        page.goto(f"{BASE}/logbooks/lb1")
        page.get_by_role("heading", name="LB-00001 Granulator 1").wait_for()
        check(f"{label}: header shows the formula of the calculated column",
              "= End time − Start time" in page.locator(".paper-table thead").inner_text())
        page.get_by_label("Start time").fill("22:15")
        page.get_by_label("End time").fill("01:45")
        out = page.get_by_label("Total time (calculated)")
        check(f"{label}: the value is worked out while typing, past midnight", out.inner_text().strip() == "210", out.inner_text())
        check(f"{label}: a result over its limit is flagged before saving", "excursion" in (out.get_attribute("class") or ""))
        page.get_by_label("Comment").fill("Long run; approved by the supervisor")
        page.get_by_role("button", name="Save entry").click()
        page.get_by_text("Entry 1 saved").wait_for()
        check(f"{label}: the calculated value is not sent; the server stores it",
              api.sent_values == [{"start_time": "22:15", "end_time": "01:45"}], str(api.sent_values))
        page.screenshot(path=str(shots / f"{label}-calc-logbook.png"), full_page=True)

        # ---- calculated column in the template designer
        page.goto(f"{BASE}/modules/documents/templates")
        page.get_by_role("button", name="New template").click()
        dlg = page.get_by_role("dialog")
        dlg.get_by_label("Label").fill("Gross weight")
        dlg.get_by_label("Type").select_option("number")
        dlg.get_by_role("button", name="Add a column").click()
        dlg.get_by_label("Label").nth(1).fill("Tare")
        dlg.get_by_label("Type").nth(1).select_option("number")
        dlg.get_by_role("button", name="Add a column").click()
        dlg.get_by_label("Label").nth(2).fill("Net")
        dlg.get_by_label("Type").nth(2).select_option("calc")
        dlg.get_by_label("From").select_option("gross_weight")
        dlg.get_by_label("Take away").select_option("tare")
        check(f"{label}: designer preview shows the calculated column's formula",
              "= Gross weight − Tare" in dlg.locator(".paper").inner_text())
        check(f"{label}: a calculated column cannot be marked required", dlg.locator("fieldset.column-editor").nth(2)
              .get_by_label("Required").count() == 0)
        page.screenshot(path=str(shots / f"{label}-calc-designer.png"), full_page=True)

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
