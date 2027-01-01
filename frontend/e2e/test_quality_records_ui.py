"""Browser test of the quality records screens: a change from proposal through
assessment, a signed approval, the owner's action and the signed review; an
audit with a major finding, its response and its CAPA; a complaint flagged as
an adverse event; and the figures of a management review. Against an
in-memory stand-in API."""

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
    "prop": ("u1", "Proposer One", ["change.propose", "complaint.record", "quality.read"]),
    "spec": ("u2", "Specialist One", ["quality.read", "change.assess", "complaint.investigate", "audit.manage", "capa.manage",
                                      "review.manage"]),
    "head": ("u3", "Head One", ["quality.read", "change.approve", "audit.close"]),
    "owner": ("u4", "Owner One", ["quality.read", "audit.respond"]),
}
INPUTS = {"deviations": {"reported": 3, "critical": 0, "major": 1, "minor": 2, "open": 1, "overdue": 0},
          "capas": {"planned": 2, "overdue": 0, "effective": 1, "not_effective": 0},
          "changes": {"proposed": 1, "closed": 1, "open": 0},
          "complaints": {"received": 1, "confirmed": 0, "adverse_events": 1, "open": 0},
          "recalls": {"real": 0, "mock": 1}, "returns": 1,
          "audits": {"held": 1, "critical_findings": 0, "major_findings": 1, "open_findings": 0},
          "suppliers": {"approved": 2, "review_overdue": 0, "disqualified": 0}, "calculated_at": "2026-12-30T09:00:00Z"}


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))


class Api:
    def __init__(self):
        self.user = "prop"
        self.recs: dict[str, dict] = {}
        self.children: dict[str, list] = {"actions": [], "findings": []}
        self.capas: list[dict] = []
        self.sigs: dict[str, list] = {}
        self.calls: list[tuple[str, dict]] = []
        self.missing_header: list[str] = []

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

        def error(status, code, message, details=None):
            reply(status, {"error": {"code": code, "message": message, "details": details or {}}})

        if method != "GET":
            self.calls.append((path, body))
        parts = path.split("/")
        if path == "/api/v1/auth/me":
            return reply(200, {"stage": "done", "user": {"id": uid, "username": self.user, "full_name": name},
                               "tenant": {"id": "t1", "code": "ALPHA", "name": "Demo Company Alpha", "hosting": "cloud",
                                          "industry": "pharma", "time_zone": "Africa/Nairobi", "is_demo": True},
                               "permissions": perms, "modules": [{"code": "quality", "name": "Quality management", "sort": 2}],
                               "session_idle_minutes": 15, "signature_needs_code": False})
        if path == "/api/v1/tasks":
            t = {}
            ch = self.recs.get("changes")
            if ch and ch["status"] == "approval" and "change.approve" in perms:
                t["changes_to_decide"] = [ch]
            f = [x for x in self.children["findings"] if x["status"] == "open" and x["owner_id"] == uid]
            t["findings_to_answer"] = [{"id": x["id"], "seq": x["seq"], "description": x["description"], "due_date": x["due_date"],
                                        "audit_id": "audits1", "audit_number": "AUD-2026-001", "overdue": False} for x in f]
            return reply(200, {"documents_to_sign": [], "drafts": [], "templates_to_approve": [], "entries_to_verify": [],
                               "copies_to_retrieve": [], "training": [], **t, "total": sum(len(v) for v in t.values())})
        if path == "/api/v1/people-directory":
            return reply(200, [{"id": u, "full_name": n, "job_title": None} for (u, n, _) in USERS.values()])
        if path == "/api/v1/departments":
            return reply(200, [])
        if path == "/api/v1/capas" and method == "POST":
            self.capas.append({"id": "cp1", "number": "CAPA-2026-0001", **body, "owner_name": "Owner One", "status": "open"})
            for x in self.children["findings"]:
                if x["id"] == body["source_id"]:
                    x["capas"] = "CAPA-2026-0001"
            return reply(201, {"id": "cp1", "number": "CAPA-2026-0001"})
        if len(parts) == 5 and parts[3] == "quality":  # list or create
            kind = parts[4]
            if method == "GET":
                return reply(200, [self.recs[kind]] if kind in self.recs else [])
            number = {"changes": "CC-2026-0001", "complaints": "CMP-2026-0001", "audits": "AUD-2026-001", "reviews": "MR-2026-01"}[kind]
            rec = {"id": f"{kind}1", "number": number, "row_version": 1, **body}
            if kind == "changes":
                rec.update(status="proposed", proposed_by=uid, proposed_by_name=name, proposed_at="2026-12-30T08:00:00Z",
                           open_actions=0, risk=None, assessed_by=None)
            elif kind == "complaints":
                rec.update(status="received", adverse_event=body["adverse_event"] or body["category"] == "adverse_event",
                           recorded_by_name=name, overdue=False, classification=None, investigator_id=None)
            elif kind == "audits":
                rec.update(status="planned", open_findings=0, supplier_name=None, department_name=None)
            elif kind == "reviews":
                rec.update(status="draft", inputs=INPUTS, prepared_by=uid, prepared_by_name=name)
            self.recs[kind] = rec
            return reply(201, {"id": rec["id"], "number": number})
        if len(parts) == 6 and parts[3] == "quality":
            kind = parts[4]
            ch = {"changes": {"actions": self.children["actions"]}, "audits": {"findings": self.children["findings"]}}.get(kind, {})
            capas = self.capas if kind in ("audits", "complaints", "reviews") else []
            return reply(200, {"record": self.recs[kind], "children": ch, "capas": capas, "signatures": self.sigs.get(kind, [])})
        if len(parts) == 7 and parts[3] == "quality":
            kind, action = parts[4], parts[6]
            rec = self.recs[kind]
            if "signature" in body:
                if body["signature"]["password"] != PW:
                    return error(401, "signature_failed", "The password or code is not correct. Nothing was signed.")
                self.sigs.setdefault(kind, []).append({"id": f"s{len(self.calls)}", "meaning": {"close": "verified" if kind == "changes" else "approved"}.get(action, "approved"),
                                                       "signer_name": name, "signed_at": "2026-12-30T10:00:00Z", "reason": None})
            if "child_id" not in body and "row_version" in body and body["row_version"] != rec["row_version"]:
                return error(409, "stale", "The record was changed by someone else. Reload it.")
            rec["row_version"] += 1
            if (kind, action) == ("changes", "assess"):
                rec.update(status="approval", assessed_by=uid, assessed_by_name=name, **{k: v for k, v in body.items() if k != "row_version"})
            elif (kind, action) == ("changes", "add_action"):
                self.children["actions"].append({"id": "a1", "seq": 1, "status": "open", "owner_name": "Owner One", "row_version": 1,
                                                 "overdue": False, **body})
            elif (kind, action) == ("changes", "decide"):
                rec.update(status="implementation" if body["approve"] else "rejected", approved_by_name=name)
            elif (kind, action) == ("changes", "action_done"):
                self.children["actions"][0].update(status="done", note=body["note"])
            elif (kind, action) == ("changes", "implemented"):
                if any(a["status"] == "open" for a in self.children["actions"]):
                    return error(409, "actions_open", "Every action is done or cancelled first.")
                rec.update(status="review", implemented_note=body["implemented_note"])
            elif (kind, action) == ("changes", "close"):
                rec.update(status="closed", review_text=body["review_text"], closed_by_name=name)
            elif (kind, action) == ("audits", "report"):
                rec.update(status="reported", summary=body["summary"], conducted_from=body["conducted_from"], conducted_to=body["conducted_to"])
            elif (kind, action) == ("audits", "add_finding"):
                self.children["findings"].append({"id": "f1", "seq": 1, "status": "open", "owner_name": "Owner One", "row_version": 1,
                                                  "overdue": False, "response": None, "close_note": None, "capas": None, **body})
            elif (kind, action) == ("audits", "respond"):
                self.children["findings"][0].update(status="responded", response=body["response"])
            elif (kind, action) == ("audits", "judge"):
                f = self.children["findings"][0]
                if body["accept"] and f["classification"] == "major" and not f["capas"]:
                    return error(409, "capa_needed", "A critical or major finding is closed with a CAPA: plan one first.")
                f.update(status="closed" if body["accept"] else "open", close_note=body["close_note"])
            elif (kind, action) == ("audits", "close"):
                rec.update(status="closed")
            return reply(200, {"row_version": rec["row_version"]})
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

        def dialog_fill(pairs, button="Save"):
            dlg = page.get_by_role("dialog")
            for lab, val in pairs:
                el = dlg.get_by_label(lab, exact=True)
                while el.count() == 0 and dlg.get_by_role("button", name="Continue").count():
                    dlg.get_by_role("button", name="Continue").click()  # a long form asks in steps
                if el.evaluate("e => e.tagName") == "SELECT":
                    el.select_option(val)
                else:
                    el.fill(val)
            while button == "Save" and dlg.get_by_role("button", name="Continue").count():
                dlg.get_by_role("button", name="Continue").click()
            dlg.get_by_role("button", name=button).click()

        def sign():
            dlg = page.get_by_role("dialog")
            dlg.get_by_label("Password").fill(PW)
            dlg.get_by_role("button", name="Sign").click()

        # ---- change control
        as_user("prop", "/modules/quality/changes")
        page.get_by_text("No changes").wait_for()
        page.get_by_role("button", name="Propose a change").click()
        dialog_fill([("Change, in a few words", "Replace tablet press TP-1"), ("Kind of change", "equipment"),
                     ("What will change", "Replace TP-1 with TP-2 on line 1"), ("Why", "TP-1 is at the end of its life")])
        page.get_by_role("heading", name="CC-2026-0001 Replace tablet press TP-1").wait_for()
        check(f"{label}: the proposer cannot assess their own change", page.get_by_role("button", name="Assess the impact").count() == 0)
        as_user("spec", "/quality/changes/changes1")
        page.get_by_role("button", name="Assess the impact").click()
        save = page.get_by_role("dialog").get_by_role("button", name="Save")
        check(f"{label}: the assessment asks every question", save.is_disabled())
        dialog_fill([("Risk", "high"), ("Impact on product, process and validated state", "IQ/OQ/PQ and process validation needed"),
                     ("Needs a regulatory variation or notification", "yes"), ("Needs qualification or validation", "yes"),
                     ("Needs training", "yes")])
        page.get_by_text("Assessment saved").wait_for()
        check(f"{label}: yes/no answers are sent as booleans",
              api.calls[-1][1]["regulatory_impact"] is True and api.calls[-1][1]["documents_affected"] is None)
        page.get_by_role("button", name="Add an action").click()
        dialog_fill([("Action", "Qualify TP-2 (IQ/OQ/PQ)"), ("Owner", "u4")])
        page.get_by_text("Action added.").wait_for()
        as_user("head", "/")
        page.get_by_role("link", name="Decide on change CC-2026-0001 Replace tablet press TP-1").click()
        page.get_by_role("button", name="Approve").click()
        check(f"{label}: approval is a signature", "Nothing is implemented before this approval" in page.get_by_role("dialog").inner_text())
        sign()
        page.get_by_text("Change approved").wait_for()
        as_user("prop", "/quality/changes/changes1")
        page.get_by_role("heading", name="Implementation actions").wait_for()
        check(f"{label}: only the action's owner may record it as done", page.get_by_role("button", name="Record as done").count() == 0)
        as_user("owner", "/quality/changes/changes1")
        page.get_by_role("button", name="Record as done").click()
        dialog_fill([("What was done, with references", "Report QR-22 approved")])
        page.get_by_text("Action recorded as done.").wait_for()
        as_user("prop", "/quality/changes/changes1")
        page.get_by_role("button", name="Record as implemented").click()
        dialog_fill([("How the change was implemented", "Press installed and qualified, report QR-22")])
        page.get_by_text("waiting for the review after the change").wait_for()
        as_user("head", "/quality/changes/changes1")
        page.get_by_role("button", name="Review and close").click()
        dialog_fill([("Did the change achieve its aim without side effects?", "Three batches within limits; no side effects")], "Sign")
        sign()
        page.get_by_text("Change reviewed and closed.").wait_for()
        check(f"{label}: both signatures are listed", page.get_by_text("Reviewed after the change and closed by Head One").count() == 1
              and page.get_by_text("Approved by Head One").count() == 1)
        page.evaluate("window.scrollTo(0,0)")
        page.screenshot(path=str(shots / f"{label}-change.png"), full_page=True)

        # ---- audit with a major finding
        as_user("spec", "/modules/quality/audits")
        page.get_by_role("button", name="Plan an audit").click()
        dlg = page.get_by_role("dialog")
        check(f"{label}: supplier and auditor fields follow the kind", dlg.get_by_label("Lead auditor").count() == 0)
        dialog_fill([("Kind", "inspection"), ("Title", "Authority GMP inspection"), ("Scope", "Full GMP inspection of the site"),
                     ("Auditors or inspectorate", "National medicines authority"), ("Planned for", "2026-12-28")])
        page.get_by_role("button", name="Record the report").click()
        dialog_fill([("Summary", "One major finding on cleaning records")])
        page.get_by_role("button", name="Add a finding").click()
        dialog_fill([("Class", "major"), ("Requirement", "EU GMP Chapter 5.18"),
                     ("Finding", "Cleaning records incomplete for two campaigns"), ("Owner", "u4")])
        page.get_by_text("Finding added.").wait_for()
        as_user("owner", "/")
        page.get_by_role("link", name="Answer finding 1 of AUD-2026-001").click()
        page.get_by_role("button", name="Respond").click()
        dialog_fill([("Cause and what will be done", "Log form unclear; revised and staff retrained")])
        page.get_by_text("Response recorded.").wait_for()
        as_user("spec", "/quality/audits/audits1")
        page.get_by_role("button", name="Accept", exact=True).click()
        dialog_fill([("Why the response is accepted", "Response addresses the cause")])
        page.get_by_text("plan one first").wait_for()
        page.get_by_role("dialog").get_by_role("button", name="Cancel").click()
        page.get_by_role("button", name="Plan a CAPA").click()
        dialog_fill([("Action", "Check the revised log form in use for three campaigns"),
                     ("How its effect will be judged", "Complete records for the next three campaigns")])
        page.get_by_text("CAPA planned.").wait_for()
        capa_call = next(b for pth, b in api.calls if pth == "/api/v1/capas")
        check(f"{label}: the CAPA points to the finding", capa_call["source"] == "audit" and capa_call["source_id"] == "f1"
              and capa_call["source_ref"] == "AUD-2026-001 finding 1" and capa_call["owner_id"] == "u4")
        page.get_by_role("button", name="Accept", exact=True).click()
        dialog_fill([("Why the response is accepted", "Response and CAPA address the cause")])
        page.get_by_text("Finding closed.").wait_for()
        as_user("head", "/quality/audits/audits1")
        page.get_by_role("button", name="Close the audit").click()
        sign()
        page.get_by_text("Audit closed.").wait_for()
        check(f"{label}: the audit is closed with its CAPA listed", page.get_by_text("CAPA-2026-0001").count() >= 1)
        page.evaluate("window.scrollTo(0,0)")
        page.screenshot(path=str(shots / f"{label}-audit.png"), full_page=True)

        # ---- complaint with an adverse event
        as_user("prop", "/modules/quality/complaints")
        page.get_by_role("button", name="Record a complaint").click()
        dialog_fill([("How it came in", "phone"), ("From (organisation or person)", "Pharmacy One"), ("Product", "Product A 500 mg"),
                     ("Kind", "adverse_event"), ("What the complainant reported", "Patient reports a rash after the first dose")])
        page.get_by_role("heading", name="CMP-2026-0001 Product A 500 mg").wait_for()
        check(f"{label}: an adverse event is flagged", page.locator(".page-status").get_by_text("adverse event").count() == 1)
        check(f"{label}: the received time is sent in UTC", api.calls[-1][1]["received_at"].endswith("Z"))

        # ---- management review figures
        as_user("spec", "/modules/quality/reviews")
        page.get_by_role("button", name="Prepare a review").click()
        page.get_by_role("dialog").get_by_role("button", name="Save").click()
        page.get_by_role("heading", name="Figures from the quality records").wait_for()
        text = page.locator(".card").first.inner_text()
        check(f"{label}: review figures are shown from the records",
              "3 reported (0 critical, 1 major, 2 minor)" in text and "1 adverse events" in text and "1 mock recalls" in text, text[:300])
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
