"""Browser test of training management: my training with a course from assessment to signature; what a person may do and why;
the overview and where its figures lead; both matrices; a programme; assigning; the training impact of a new version; marking;
practical training; my team; checking a certificate; and what a person without the permission is not offered. The stand-in API
answers with what the real one answered for a test company (fixtures/training_api.json)."""

from __future__ import annotations

import copy
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlparse

import settled  # noqa: F401  (reads wait until the page is at rest)
from playwright.sync_api import Route, sync_playwright

sys.path.insert(0, str(Path(__file__).parent))
from test_foundation_ui import BASE, serve_static  # noqa: E402

results: list[tuple[str, bool, str]] = []
PW = "harbour-mango-violet-38"
R, LIST = "/api/v1/training-records", "/modules/training"
RECORDED = json.loads((Path(__file__).parent / "fixtures" / "training_api.json").read_text(encoding="utf-8"))


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))


class Api:
    def __init__(self):
        self.data = copy.deepcopy(RECORDED)
        self.user = "coord.one"
        self.sent: list[tuple[str, dict]] = []
        self.unknown: list[str] = []
        self.missing_header: list[str] = []
        doc = self.get("coord.one", f"{R}/documents")[0]  # a new version of the SOP is on its way
        doc.update(next_version_id="v9", next_version_no=4, next_status="approved", next_change="The label check is done by two people", can_decide=True)

    def get(self, user, path):
        return self.data[user]["get"][path]

    def link(self, user, kind):
        return self.data[user]["links"][kind]

    def last(self, end):
        return next((b for p, b in reversed(self.sent) if p.endswith(end)), None)

    def handle(self, route: Route):
        req, url = route.request, urlparse(route.request.url)
        path, body = url.path, json.loads(req.post_data) if req.post_data else {}

        def reply(status, data=None):
            route.fulfill(status=status, content_type="application/json", body="" if data is None else json.dumps(data))

        if req.method == "GET":
            mine = self.data[self.user]["get"]
            if path == f"{R}/certificate":
                return reply(200, {"number": "TC-2026-00001", "found": {"certificate_no": "TC-2026-00001", "full_name": "Operator A", "code": "GMP-1", "title": "GMP basics", "version_no": 1,
                                                                         "completed_at": "2026-12-31T22:18:00Z", "score": 100, "valid_until": "2027-12-31", "current": True} if "2026" in url.query else None})
            for key in (path + (f"?{url.query}" if url.query else ""), path):
                if key in mine:
                    return reply(200, mine[key])
            if path == f"{R}/needs":
                return reply(200, [])
            alike = next((v for k, v in mine.items() if k.split("?")[0] == path), None)
            if alike is not None:
                return reply(200, alike)
            if path == f"{R}/lookups/job_titles":
                return reply(200, [{"id": "Analyst", "value": "Analyst", "label": "Analyst"}])
            if not any(k.split("?")[0].startswith(path) for d in self.data.values() for k in d["get"]):  # else: asked by the page before, for another person
                self.unknown.append(f"{self.user} {path}")
            return reply(404, {"error": {"code": "not_found", "message": f"no stand-in for {path}", "details": {}}})
        if req.headers.get("x-ardva-client") != "web":
            self.missing_header.append(path)
        self.sent.append((path, body))
        if "signature" in body and body["signature"]["password"] != PW:
            return reply(401, {"error": {"code": "signature_failed", "message": "The password or code is not correct. Nothing was signed.", "details": {}}})
        if self.user == "op.one":
            e = self.get("op.one", f"{R}/enrolments/{self.link('op.one', 'enrolments').split('/')[-1]}")
            if path.endswith("/start"):
                e["running"] = {"id": "t1", "questions": [{"id": "q1", "kind": "single", "text": "What comes first?", "options": ["Wash hands", "Start work"], "points": 1},
                                                          {"id": "q2", "kind": "short", "text": "Why?", "options": [], "points": 1}]}
                return reply(201, {"id": "t1"})
            if path.endswith("/attempts/t1/submit"):
                e.update(running=None, passed=True, attempts=[{"id": "t1", "attempt_no": 1, "status": "marked", "submitted_at": "2027-01-01T08:00:00Z", "score": 100, "passed": True, "wrong": [], "void_reason": None,
                                                              "mark_note": None, "marked_by_name": None}])
                return reply(200, {"status": "marked", "score": 100, "passed": True})
            if path.endswith("/complete"):
                e["enrolment"].update(status="completed", completed_at="2027-01-01T08:05:00Z", certificate_no="TC-2027-00001", score=100)
                return reply(200, {"certificate_no": "TC-2027-00001"})
        if path.endswith("/assign"):
            return reply(200, {"assigned": 2, "already": 1, "not_yours": 0})
        if path.endswith("/links"):
            return reply(201, {"assigned": 4})
        if path.endswith("/impact"):
            self.get("coord.one", f"{R}/documents")[0].update(decision=body["decision"], impact_reason=body["reason"], decided_by_name="Coordinator One", decided_at="2027-01-01T08:00:00Z")
            return reply(200, {"decision": body["decision"]})
        if path.endswith("/mark"):
            return reply(200, {"score": 100, "passed": True})
        return reply(200, {"row_version": 2})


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
        main, dlg = page.locator("main"), page.get_by_role("dialog")

        def go(user, path, heading):
            api.user = user
            page.goto(BASE + path)
            page.get_by_role("heading", name=heading, level=1).wait_for()

        def sign(password=PW):
            dlg.get_by_label("Password").fill(password)
            dlg.get_by_role("button", name="Sign", exact=True).click()

        def fits(what):
            wide = page.evaluate("document.documentElement.scrollWidth - innerWidth")
            check(f"{label}: {what} fits the screen", wide <= 0, f"{wide}px too wide")

        # ---- the person who takes training
        go("op.one", LIST, "My training")
        text = main.inner_text()
        check(f"{label}: my training says why, what to do and by when", all(x in text for x in ("Part of the programme Production GMP", "Study it, assessment, sign", "14 Jan 2027")), text[:300])
        fits("my training")
        page.screenshot(path=str(shots / f"{label}-my-training.png"), full_page=True)
        page.get_by_role("tab", name="What I may do").click()
        page.get_by_text("Calibrate load cells").first.wait_for()
        text = main.inner_text()
        check(f"{label}: the reason beside an authorisation is in words", "GMP-1 (new version to read)" in text and "(updating)" not in text)
        check(f"{label}: the five states are explained apart", all(x in text for x in ("Assigned", "Completed", "Knowledge passed", "Competent", "Authorised", "does not yet allow you")))
        go("op.one", api.link("op.one", "enrolments"), "GMP-1 GMP basics")
        complete = page.get_by_role("button", name="I completed this course")
        check(f"{label}: a course cannot be signed before its assessment is passed", complete.is_disabled())
        page.get_by_role("button", name="Start the assessment").click()
        hand_in = page.get_by_role("button", name="Hand in")
        hand_in.wait_for()
        page.get_by_label("Wash hands").check()
        check(f"{label}: every question is answered before handing in", hand_in.is_disabled())
        page.get_by_label(re.compile("Why")).fill("Hygiene")
        hand_in.click()
        page.get_by_text("Passed with 100%").wait_for()
        check(f"{label}: the answers are sent as chosen and as written", api.last("/submit") == {"answers": {"q1": 0, "q2": "Hygiene"}}, str(api.last("/submit")))
        complete.click()
        sign("wrong")
        dlg.get_by_text("Nothing was signed").wait_for()
        sign()
        page.get_by_text("Your certificate is TC-2027-00001").wait_for()
        check(f"{label}: signing completes the course and names the certificate", page.get_by_role("link", name=re.compile("Certificate TC-2027-00001")).count() == 1)
        go("op.one", api.link("op.one", "authorisations"), re.compile("AUT-2026-00001"))
        check(f"{label}: a trainee is not led to records that are closed to them", main.get_by_role("link", name="CAL-01 v1").count() == 0 and page.get_by_role("button", name="Suspend").count() == 0)
        page.goto(f"{BASE}{LIST}/overview")
        page.get_by_role("heading", name="This screen is not open to you").wait_for()
        check(f"{label}: the overview is closed without a part in training", True)
        go("op.one", f"{LIST}/certificates", "Check a certificate")
        page.get_by_label("Certificate number").fill("TC-2026-00001")
        page.get_by_role("button", name="Check", exact=True).click()
        page.get_by_text("The certificate is real").wait_for()
        page.get_by_label("Certificate number").fill("TC-1999-1")
        page.get_by_role("button", name="Check", exact=True).click()
        page.get_by_text("No certificate has the number").wait_for()
        check(f"{label}: a real certificate is told from one that does not exist", True)

        # ---- the coordinator
        go("coord.one", f"{LIST}/overview", "Training overview")
        text = main.inner_text()
        check(f"{label}: percentages carry their count", "33%" in text and "2 of 6 required" in text)
        fits("the overview")
        page.screenshot(path=str(shots / f"{label}-training-overview.png"), full_page=True)
        page.get_by_role("link", name=re.compile("^Late")).first.click()
        page.get_by_role("heading", name="Training matrix").wait_for()
        check(f"{label}: a figure opens the rows it counts", "state=late" in page.url and page.get_by_role("tab", name=re.compile("Late")).get_attribute("aria-selected") == "true")
        check(f"{label}: only who has late training is listed", "Late Starter" in main.inner_text() and "Operator B" not in page.locator("table").inner_text())
        fits("the training matrix")
        go("coord.one", f"{LIST}/competence", "Competency matrix")
        check(f"{label}: the competency matrix says who may work alone", "in practical training" in main.inner_text() and "not authorised" in main.inner_text())
        go("coord.one", api.link("coord.one", "programmes"), "PRD-GMP Production GMP")
        page.get_by_role("button", name="Add a department").click()
        dlg.get_by_label("Department").select_option(label=dlg.locator("option", has_text="Quality control").first.inner_text())
        dlg.get_by_role("button", name="Add", exact=True).click()
        page.get_by_text("Added. 4 new trainings were assigned.").wait_for()
        check(f"{label}: a department follows a programme", set(api.last("/links")) == {"department_id"}, str(api.last("/links")))
        fits("the programme")
        go("coord.one", f"{LIST}/assign", "Assign training")
        check(f"{label}: nothing is assigned to nobody", page.get_by_role("button", name="Assign", exact=True).is_disabled())
        page.get_by_label("Course").select_option("GMP-1")
        page.locator("select").filter(has=page.locator("option", has_text="Operator A")).first.select_option(label=page.locator("option", has_text="Operator A").first.inner_text())
        page.get_by_role("button", name="Assign", exact=True).click()
        page.get_by_text("2 people were assigned. 1 had it open already.").wait_for()
        sent = api.last("/assign")
        check(f"{label}: assigning sends the course and the people", sent["course_code"] == "GMP-1" and len(sent["user_ids"]) == 1 and sent["department_id"] is None, str(sent))
        go("coord.one", f"{LIST}/documents", "SOP training")
        page.get_by_role("tab", name=re.compile("Impact not decided")).click()
        page.get_by_role("button", name="Decide").click()
        check(f"{label}: the impact shows what changes, and nothing is chosen beforehand", "label check is done by two" in dlg.inner_text() and dlg.locator("input:checked").count() == 0)
        dlg.get_by_label(re.compile("Yes, everybody reads")).check()
        dlg.get_by_label("Reason").fill("The check of labels is new work")
        dlg.get_by_role("button", name="Sign", exact=True).click()
        sign()
        page.get_by_text("The training impact is decided and signed.").wait_for()
        check(f"{label}: the decision is sent with its reason and signature", api.last("/impact")["decision"] == "retrain" and "signature" in api.last("/impact"))
        go("coord.one", api.link("coord.one", "people"), "Late Starter")
        fits("the training file")
        page.get_by_role("button", name="Change the file").click()
        dlg.get_by_label("Employee number").fill("E-77")
        check(f"{label}: a change of the file needs a reason", dlg.get_by_role("button", name="Save").is_disabled())
        dlg.get_by_label("Reason for the change").fill("File opened")
        dlg.get_by_role("button", name="Save").click()
        page.get_by_text("The file is changed.").wait_for()
        sent = next(b for u, b in reversed(api.sent) if "/people/" in u)
        check(f"{label}: the file is changed with its row version", sent["employee_no"] == "E-77" and "row_version" in sent, str(sent))
        go("coord.one", f"{LIST}/calendar", "Training calendar")
        fits("the calendar")
        go("coord.one", f"{LIST}/reports", "Training reports")

        # ---- the trainer and the supervisor
        go("trainer.one", f"{LIST}/marking", "Answers to mark")
        main.get_by_role("link", name="Operator B").click()
        save = page.get_by_role("button", name="Save the marks")
        save.wait_for()
        points = page.get_by_label(re.compile("^Points"))
        points.fill("99")
        check(f"{label}: no more points than the question is worth", save.is_disabled())
        points.fill("2")
        save.click()
        page.get_by_text("Marked: 100%, passed").wait_for()
        check(f"{label}: the marks are sent by question", list(api.last("/mark")["marks"].values()) == [2])
        go("trainer.one", api.link("trainer.one", "practicals"), re.compile("OJT-2026-00002"))
        check(f"{label}: nobody records or assesses their own practical training", all(main.get_by_role("button", name=x, exact=True).count() == 0 for x in ("Record a run", "Assess", "Authorise")))
        check(f"{label}: the steps of practical training are shown", all(x in main.inner_text() for x in ("Supervised and confirmed", "Assessed as competent", "Authorised")))
        go("sup.one", f"{LIST}/team", "My team")
        page.get_by_role("link", name="Raise a training need").click()
        dlg.get_by_label("Because of").wait_for()
        check(f"{label}: a supervisor without a permission can raise a need for their people", True)
        go("sup.one", f"{LIST}/team", "My team")
        text = main.inner_text()
        check(f"{label}: a supervisor sees their person and what is missing", "Operator A" in text and "Operator B" not in text)
        fits("my team")
        page.screenshot(path=str(shots / f"{label}-my-team.png"), full_page=True)

        if not phone:
            go("coord.one", f"{LIST}/overview", "Training overview")
            nav = page.get_by_role("navigation", name="Main")
            for name in ("Programmes", "SOP training", "Authorisations", "Employees", "Training reports"):
                check(f"{label}: the menu has {name}", nav.get_by_role("link", name=name, exact=True).count() == 1)
        check(f"{label}: every page found its data", api.unknown == [], str(sorted(set(api.unknown))[:5]))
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
            check(f"{label}: run finished", False, repr(exc)[:500])
    for name, ok, detail in results:
        print(("PASS " if ok else "FAIL ") + name + ("" if ok else f" :: {detail}"))
    failed = sum(1 for _, ok, _ in results if not ok)
    print(f"RESULT {len(results) - failed} passed, {failed} failed")
    sys.exit(1 if failed else 0)
