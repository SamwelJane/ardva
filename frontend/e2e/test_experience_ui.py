"""Browser test of the parts every screen shares and of reading documents: the menu, breadcrumbs, the search box, my
tasks and reminders, the register's filters and pages, the version viewer (states, PDF under the real content security
policy, comparison), attaching a file, the audit trail filters, and what the screens say when the server fails.
Against an in-memory stand-in API that follows the backend's contract. Run after the build:
python3 e2e/test_experience_ui.py"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import settled  # noqa: F401  (reads wait until the page is at rest)
from playwright.sync_api import Route, sync_playwright

sys.path.insert(0, str(Path(__file__).parent))
from test_foundation_ui import BASE, DIST  # noqa: E402

CSP = re.search(r'Content-Security-Policy "([^"]+)"', (Path(__file__).parents[2] / "deploy/nginx/ardva.conf").read_text(encoding="utf-8")).group(1)
results: list[tuple[str, bool, str]] = []


def check(name, ok, detail=""):
    results.append((name, bool(ok), str(detail)))


def small_pdf(pages: int) -> bytes:
    """A real PDF with one line of text on each page."""
    kids = " ".join(f"{4 + 2 * i} 0 R" for i in range(pages))
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", f"<< /Type /Pages /Kids [{kids}] /Count {pages} >>",
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    for i in range(pages):
        text = f"BT /F1 24 Tf 72 700 Td (Controlled page {i + 1}) Tj ET"
        objs += [f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 3 0 R >> >> /Contents {5 + 2 * i} 0 R >>",
                 f"<< /Length {len(text)} >>\nstream\n{text}\nendstream"]
    out, at = b"%PDF-1.4\n", []
    for n, o in enumerate(objs, 1):
        at.append(len(out))
        out += f"{n} 0 obj\n{o}\nendobj\n".encode()
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode() + b"".join(f"{a:010d} 00000 n \n".encode() for a in at)
    return out + f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF".encode()


def version(n, status, body, **more):
    return {"id": f"v{n}", "document_id": "d1", "version_no": n, "status": status, "title": "Line clearance", "body": body, "change_summary": f"Change {n}",
            "author_id": "u2", "author_name": "Wanda Writer", "effective_from": None, "effective_at": f"2026-0{n}-10T06:00:00Z" if status in ("effective", "superseded") else None,
            "ended_at": "2026-02-10T06:00:00Z" if status == "superseded" else None, "created_at": f"2026-0{n}-01T06:00:00Z", "row_version": 1, "file_id": None,
            "file_name": None, "file_sha256": None, "signatures": [], "number": "SOP-0001", "document_title": "Line clearance", "actions": [], "editable": False,
            "returned": None, **more}


class Api:
    def __init__(self):
        self.perms = ["docs.read", "docs.author", "docs.review", "files.upload", "audit.read", "users.read"]
        self.fail: set[str] = set()
        self.asked: list[str] = []
        self.posts: list[tuple[str, dict]] = []
        self.uploads = 0
        self.refuse_create = 0
        self.docs = [{"id": f"d{i}", "number": f"SOP-{i:04d}", "title": f"Procedure {i}" if i > 1 else "Line clearance", "group_code": "sop_bmr", "doc_type": "sop",
                      "department_id": "dep1", "department_name": "Production", "status": "retired" if i == 60 else "effective", "review_due": "2026-01-01" if i == 2 else "2030-01-01",
                      "review_period_months": 24, "row_version": 1, "created_at": "2026-01-01T06:00:00Z", "effective_version": None if i == 60 else 2,
                      "open_version": 3 if i == 1 else None, "open_status": "in_review" if i == 1 else None, "effective_at": "2026-02-10T06:00:00Z",
                      "changed_at": "2026-02-10T06:00:00Z", "review_due_soon": i == 2, "review_overdue": i == 2} for i in range(1, 61)]
        self.versions = [
            version(3, "in_review", "1 PURPOSE\nClear the line.\n\n2 PROCEDURE\n- Remove all labels.\n- Sign the log.",
                    signatures=[{"meaning": "authored", "signer_user_id": "u2", "signer_name": "Wanda Writer", "signer_username": "wanda", "signed_at": "2026-03-02T06:00:00Z", "record_version": 1, "reason": None}],
                    actions=[{"name": "review", "label": "Reviewed", "signature": "reviewed", "needs_reason": False},
                             {"name": "return_review", "label": "Returned by the reviewer", "signature": None, "needs_reason": True}]),
            version(2, "effective", "", file_id="f1", file_name="clearance.pdf", file_sha256="ab" * 32),
            version(1, "superseded", "1 PURPOSE\nClear the line.\n\n2 PROCEDURE\n- Remove labels.")]

    def handle(self, route: Route):
        req = route.request
        url = urlparse(req.url)
        path, q = url.path, {k: v[0] for k, v in parse_qs(url.query).items()}
        self.asked.append(f"{req.method} {path}?{url.query}")

        def reply(status, data=None):
            route.fulfill(status=status, content_type="application/json", body="" if data is None else json.dumps(data))

        if path in self.fail:
            return reply(500, {"error": {"code": "internal", "message": "Something went wrong on the server.", "details": {}}})
        if path == "/api/v1/auth/me":
            return reply(200, {"stage": "done", "user": {"id": "u1", "username": "tess", "full_name": "Tess Tester"},
                               "tenant": {"id": "t1", "code": "ALPHA", "name": "Demo Company Alpha", "hosting": "cloud", "industry": "pharma",
                                          "time_zone": "Africa/Nairobi", "is_demo": True}, "permissions": self.perms,
                               "modules": [{"code": "documents", "name": "Document management", "sort": 1}, {"code": "training", "name": "Training and personnel", "sort": 7}],
                               "session_idle_minutes": 15, "signature_needs_code": False})
        if path == "/api/v1/departments":
            return reply(200, [{"id": "dep1", "code": "PRD", "name": "Production", "site_id": "s1", "active": True}])
        if path == "/api/v1/people-directory":
            return reply(200, [{"id": "u2", "full_name": "Wanda Writer", "job_title": None}])
        if path == "/api/v1/tasks":
            return reply(200, {"documents_to_sign": [{"version_id": "v3", "document_id": "d1", "number": "SOP-0001", "title": "Line clearance", "version_no": 3, "status": "in_review"}],
                               "drafts": [{"version_id": "v9", "document_id": "d5", "number": "SOP-0005", "title": "Procedure 5", "version_no": 3, "returned_reason": "Step 4 has no limit"}],
                               "templates_to_approve": [], "entries_to_verify": [], "copies_to_retrieve": [],
                               "training": [{"id": "a1", "number": "SOP-0003", "title": "Procedure 3", "version_no": 2, "due_date": "2026-01-05", "overdue": True}],
                               "qualifications_expiring": [], "effectiveness_checks": [], "visitors_on_site": [], "total": 3})
        if path == "/api/v1/documents/summary":
            return reply(200, {"total": 60, "effective": 59, "draft": 0, "in_review": 1, "in_approval": 0, "approved": 0, "released": 0, "review_overdue": 1, "review_soon": 1})
        if path == "/api/v1/documents" and req.method == "GET":
            found = [d for d in self.docs if q.get("search", "").lower() in f"{d['number']} {d['title']} {d['department_name']}".lower()
                     and (q.get("state") != "retired" or d["status"] == "retired") and (q.get("state") != "overdue" or d["review_overdue"])
                     and (not q.get("group") or q["group"] == d["group_code"])]
            found.sort(key=lambda d: d["number"], reverse=q.get("descending") == "true")
            at, n = int(q.get("offset", 0)), int(q.get("limit", 100))
            return reply(200, [{**d, "total_count": len(found)} for d in found[at:at + n]])
        if path == "/api/v1/documents":
            if self.refuse_create:
                self.refuse_create -= 1
                return reply(503, {"error": {"code": "unavailable", "message": "The server is busy. Try again.", "details": {}}})
            self.posts.append((path, json.loads(req.post_data)))
            return reply(201, {"id": "d1", "number": "SOP-0001", "version_id": "v3"})
        if path == "/api/v1/files":
            self.uploads += 1
            return reply(201, {"id": "f9", "original_name": "plan.pdf"})
        if path == "/api/v1/files/f1":
            return route.fulfill(status=200, content_type="application/pdf", body=small_pdf(3))
        if path == "/api/v1/documents/d1":
            return reply(200, {"document": self.docs[0], "versions": self.versions, "copies": []})
        if path.startswith("/api/v1/document-versions/") and path.endswith("/transition"):
            self.posts.append((path, json.loads(req.post_data)))
            self.versions[0].update(status="draft", actions=[], signatures=self.versions[0]["signatures"],
                                    returned={"occurred_at": "2026-03-03T06:00:00Z", "actor": "Tess Tester", "reason": self.posts[-1][1]["comment"]})
            return reply(200, {"status": "draft", "row_version": 2})
        if path.startswith("/api/v1/document-versions/"):
            return reply(200, next(v for v in self.versions if v["id"] == path.split("/")[-1]))
        if path == "/api/v1/audit":
            return reply(200, [{"id": 7, "occurred_at": "2026-03-02T06:00:00Z", "user_id": "u2", "actor": "Wanda Writer", "action": q.get("action", "UPDATE"),
                                "table_name": "docs.document_version", "record_id": "v3", "changes": {"change_summary": {"old": "First", "new": "Second"}},
                                "reason": "Clearer words", "signature_id": None}])
        return reply(404, {"error": {"code": "not_found", "message": f"no stand-in for {req.method} {path}", "details": {}}})


def serve(route: Route):
    """The built files, with the headers of the web server that customers run."""
    path = urlparse(route.request.url).path
    file = DIST / path.lstrip("/")
    asset = path.startswith("/assets/") and file.is_file()
    kind = "text/html" if not asset else "text/css" if path.endswith(".css") else "image/svg+xml" if path.endswith(".svg") else "application/javascript"
    route.fulfill(status=200, body=(file if asset else DIST / "index.html").read_bytes(), headers={"Content-Type": kind, "Content-Security-Policy": CSP})


def run(viewport, label, shots: Path):
    api = Api()
    desktop = label == "desktop"
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport=viewport)
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: m.type == "error" and "Failed to load resource" not in m.text and errors.append(m.text))
        page.route(f"{BASE}/api/**", api.handle)
        page.route(f"{BASE}/**", lambda r: serve(r) if "/api/" not in r.request.url else r.fallback())
        side = lambda: page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")  # noqa: E731

        # ---- home, reminders, my tasks
        page.goto(f"{BASE}/")
        page.get_by_role("heading", name="Waiting for you (3)").wait_for()
        fig = page.get_by_role("link", name="Periodic review overdue")
        check(f"{label}: home counts the documents and the figure opens the records behind it", "1" in fig.inner_text() and "state=overdue" in fig.get_attribute("href"))
        page.get_by_role("button", name="Reminders: 2").click()
        panel = page.locator(".pop-panel")
        check(f"{label}: reminders hold what is overdue and what was returned, with its reason",
              "Procedure 3" in panel.inner_text() and "overdue" in panel.inner_text() and "Step 4 has no limit" in panel.inner_text())
        page.keyboard.press("Escape")
        check(f"{label}: Escape closes the panel and the keyboard stays on its button", panel.count() == 0
              and page.evaluate("document.activeElement.textContent").startswith("Reminders: 2"))
        page.goto(f"{BASE}/tasks")
        page.get_by_role("tab", name="Overdue").click()
        check(f"{label}: my tasks shows only the overdue ones when asked", page.locator(".task-list li").count() == 1)
        page.get_by_role("tab", name="Returned to you").click()
        check(f"{label}: a returned draft says why", page.get_by_text("Step 4 has no limit").is_visible())
        api.fail.add("/api/v1/tasks")
        page.goto(f"{BASE}/")
        page.get_by_text("Your tasks could not be loaded.").wait_for()
        check(f"{label}: tasks that cannot be loaded are not shown as nothing to do", page.get_by_text("Nothing is waiting for you").count() == 0)
        api.fail.clear()

        # ---- the menu
        if desktop:
            page.get_by_role("button", name="Show icons only").click()
            check(f"{label}: the menu can show icons only and keeps its names for screen readers", page.locator(".sidebar").bounding_box()["width"] < 80
                  and page.get_by_role("button", name="Document management").count() == 1)
            page.reload()
            check(f"{label}: the choice is kept", page.locator(".sidebar").bounding_box()["width"] < 80)
            page.get_by_role("button", name="Document management").click()
            check(f"{label}: choosing a module opens the menu again", page.locator(".sidebar").bounding_box()["width"] > 200)
        else:
            page.get_by_role("button", name="Menu").click()
            check(f"{label}: the menu opens over the page with its names", page.get_by_role("navigation", name="Main").get_by_role("link", name="My tasks").is_visible())
            page.get_by_role("button", name="Menu").click()
            page.get_by_role("button", name="Find a document, record or screen").click()

        # ---- the search box
        box = page.get_by_role("combobox", name="Find a document, record or screen")
        if desktop:
            page.keyboard.press("/")
            check(f"{label}: the / key goes to the search box", page.evaluate("document.activeElement.getAttribute('role')") == "combobox")
        box.fill("line clear")
        page.get_by_role("option", name="SOP-0001").wait_for()
        page.keyboard.press("ArrowDown")
        page.keyboard.press("Enter")
        page.get_by_role("heading", name="SOP-0001 Line clearance").wait_for()
        check(f"{label}: a document is found and opened by keyboard alone", page.url.endswith("/documents/d1"))

        # ---- the register
        page.goto(f"{BASE}/modules/documents")
        rows = page.locator(".register tbody tr")
        rows.first.wait_for()
        check(f"{label}: the register asks for one page, not the whole repository", rows.count() == 25 and any("limit=25" in a for a in api.asked))
        check(f"{label}: it says how many there are", page.get_by_text("1 to 25 of 60 records").is_visible())
        check(f"{label}: nothing is off the side of the screen", side() <= 0, side())
        page.get_by_role("button", name="Next").click()
        page.get_by_text("26 to 50 of 60 records").wait_for()
        check(f"{label}: the page is kept in the address", "page=2" in page.url)
        page.get_by_label("Search", exact=True).fill("procedure 7")
        page.get_by_text("1 record", exact=True).wait_for()
        check(f"{label}: a search starts at its first page and can be shared", "page=" not in page.url and "search=procedure" in page.url)
        page.get_by_role("button", name=re.compile("Remove the filter")).click()
        page.get_by_text("1 to 25 of 60 records").wait_for()
        if not desktop:
            page.get_by_role("button", name="Filters").click()
        page.get_by_label("Status").select_option("retired")
        page.get_by_text("1 record", exact=True).wait_for()
        check(f"{label}: the status filter shows the retired document as retired", "retired" in rows.first.inner_text())
        page.get_by_role("button", name="Clear all filters").click()
        page.get_by_text("1 to 25 of 60 records").wait_for()
        page.get_by_label("Search", exact=True).fill("nothing like this")
        page.get_by_role("heading", name="No document matches these filters").wait_for()
        check(f"{label}: an empty result offers the way back", page.get_by_role("button", name="Clear all filters").count() == 2)
        if desktop:
            page.goto(f"{BASE}/modules/documents")
            page.get_by_role("button", name="Number").click()
            page.get_by_role("link", name="SOP-0060").wait_for()
            check(f"{label}: a column sorts and says so", page.get_by_role("columnheader", name="Number").get_attribute("aria-sort") == "descending")
        api.fail.add("/api/v1/documents")
        page.goto(f"{BASE}/modules/documents")
        page.get_by_text("Something went wrong on the server.").first.wait_for()
        check(f"{label}: a register that fails says so and does not look empty", page.get_by_text("No documents in this group yet").count() == 0)
        api.fail.clear()

        # ---- a document
        page.goto(f"{BASE}/documents/d1")
        page.get_by_role("heading", name="SOP-0001 Line clearance").wait_for()
        state = page.locator(".doc-state")
        check(f"{label}: a reviewer lands on the version to review, marked not for use", "in review" in state.inner_text() and "IN REVIEW - NOT FOR USE" in page.locator(".doc-stamp").inner_text())
        check(f"{label}: the page says another version is in use", page.get_by_text("Version 2 is the one in use.").is_visible())
        check(f"{label}: breadcrumbs lead back by group and type", page.get_by_role("navigation", name="Breadcrumb").inner_text().replace("\n", " ").split()[-1] == "SOP-0001"
              and page.get_by_role("navigation", name="Breadcrumb").get_by_role("link").count() == 4)
        steps = page.get_by_role("list", name="Steps of version 3").get_by_role("listitem")
        check(f"{label}: the steps show who signed and who is next", "Wanda Writer" in steps.nth(0).inner_text() and "waiting for a document reviewer" in steps.nth(1).inner_text())
        page.get_by_label("Compare with another version").select_option("1")
        page.locator(".diff").wait_for()
        diff = page.locator(".diff").inner_text()
        check(f"{label}: two versions are compared line by line, in words too", "2 lines added, 1 removed" in diff and page.locator(".diff-removed").inner_text().endswith("Remove labels."), diff)
        page.screenshot(path=str(shots / f"{label}-compare.png"), full_page=True)
        prints = [a for a in api.asked if a.split("?")[0].endswith("/pdf")]
        check(f"{label}: reading does not call the print, which is recorded", prints == [], prints)
        page.get_by_role("button", name="Show the version in use").click()
        page.get_by_text("Page 1 of 3").wait_for()
        ink = page.wait_for_function("""() => { const c = document.querySelector('.pdf-page canvas'); if (!c || !c.width) return false;
            const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data; for (let i = 0; i < d.length; i += 4) if (d[i + 3] && d[i] < 100) return true; return false; }""")
        check(f"{label}: an attached PDF is drawn on the page under the real security policy", bool(ink))
        page.wait_for_function("() => document.querySelector('.pdf-page .sr-only').textContent.includes('Controlled page 1')")
        check(f"{label}: its words are there for screen readers", True)
        page.get_by_role("button", name="Next page").click()
        page.get_by_text("Page 2 of 3").wait_for()
        page.wait_for_function("() => document.querySelector('.doc-scroll').scrollTop > 200")
        check(f"{label}: the page buttons move through the PDF", True)
        page.get_by_role("button", name="Larger").click()
        check(f"{label}: the text can be made larger", page.get_by_text("115%").is_visible())
        page.get_by_role("button", name="Version 1", exact=True).click()
        page.get_by_text("Version 1: superseded.").wait_for()
        check(f"{label}: a superseded version is marked across its text and cannot be printed", "SUPERSEDED" in page.locator(".doc-stamp").inner_text() and page.get_by_role("link", name="PDF", exact=True).count() == 0)
        dots = page.locator(".step.done").count(), page.locator(".step.unsigned").count()
        check(f"{label}: steps without a recorded signature are not ticked as signed", dots == (1, 4), dots)
        check(f"{label}: the document page fits the screen", side() <= 0, side())
        page.goto(f"{BASE}/documents/d1")
        page.get_by_role("button", name="Returned by the reviewer").or_(page.get_by_role("button", name=re.compile("^(Return|Send back)"))).first.click()
        page.get_by_role("dialog").get_by_label("Reason").fill("Add the limit to step 2")
        page.get_by_role("dialog").locator(".dialog-foot .btn-primary").click()
        page.get_by_text("Sent back for changes").wait_for()
        check(f"{label}: a returned version shows its reason on the document", page.locator(".flow").get_by_text("Add the limit to step 2").is_visible() and api.posts[-1][1]["comment"] == "Add the limit to step 2")

        # ---- a new document with a file; the first save is refused
        page.goto(f"{BASE}/modules/documents?new=1")
        d = page.get_by_role("dialog")
        d.get_by_label("Title").wait_for()
        check(f"{label}: the form starts in its first field", page.evaluate("document.activeElement.closest('.field').querySelector('label').textContent") == "Title")
        d.get_by_label("Title").fill("Packing plan")
        d.get_by_role("button", name="Next").click()
        d.locator("input[type=file]").set_input_files({"name": "plan.pdf", "mimeType": "application/pdf", "buffer": small_pdf(1)})
        d.get_by_role("button", name="Next").click()
        check(f"{label}: a chosen file is not sent before the last step", api.uploads == 0 and "plan.pdf" in d.inner_text())
        api.refuse_create = 1
        d.get_by_role("button", name="Create draft").click()
        d.get_by_text("The server is busy. Try again.").wait_for()
        check(f"{label}: a refused save is said and the work is kept", "Packing plan" in d.inner_text() and api.posts[-1][0] != "/api/v1/documents")
        d.get_by_role("button", name="Create draft").click()
        page.get_by_role("heading", name="SOP-0001 Line clearance").wait_for()
        check(f"{label}: trying again sends the document but not the file twice", api.uploads == 1 and api.posts[-1][1]["file_id"] == "f9")

        # ---- the audit trail
        page.goto(f"{BASE}/audit?table=docs.document_version&record=v3")
        table = page.get_by_role("table", name="Audit trail")
        table.wait_for()
        check(f"{label}: a record opens its own audit trail", any("table_name=docs.document_version" in a and "record_id=v3" in a for a in api.asked))
        check(f"{label}: the trail speaks plainly and keeps old and new values", all(w in table.inner_text() for w in ("Changed", "Document version", "change summary", "First", "Second", "Clearer words")), table.inner_text())
        page.get_by_label("Person").select_option("u2")
        page.get_by_label("From", exact=True).fill("2026-03-02")
        page.get_by_label("To", exact=True).fill("2026-03-02")
        table.count()
        last = [a for a in api.asked if "/audit?" in a][-1]
        check(f"{label}: person and whole days in the company's time zone are asked for", "user_id=u2" in last and "2026-03-01T21" in last and "2026-03-02T21" in last, last)
        check(f"{label}: the audit trail offers no way to change or delete an event", page.locator("main").get_by_role("button", name=re.compile("delete|edit|remove", re.I)).count() == 0)

        # ---- only what is permitted
        api.perms = ["docs.read"]
        page.goto(f"{BASE}/modules/documents")
        rows.first.wait_for()
        check(f"{label}: a reader is not offered a new document", page.get_by_role("button", name="New document").count() == 0)
        page.goto(f"{BASE}/modules/documents?new=1")
        rows.first.wait_for()
        check(f"{label}: nor through the address", page.get_by_role("dialog").count() == 0)
        page.goto(f"{BASE}/documents/d1?version=1")
        page.locator(".doc-state").wait_for()
        page.goto(f"{BASE}/modules/training/matrix")
        page.get_by_role("heading", name="This screen is not open to you").wait_for()
        check(f"{label}: a screen outside the person's roles says so", True)
        page.goto(f"{BASE}/documents/d1?version=1")
        page.locator(".doc-state").wait_for()
        check(f"{label}: nor a link to the audit trail", page.get_by_role("link", name="Audit trail of this version").count() == 0)
        check(f"{label}: no script errors and nothing against the security policy", errors == [], "; ".join(errors[:3]))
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
