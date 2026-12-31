"""Browser test of paper logbook pages: upload a scan, type the lines the reader
proposed (and one it missed), hand over, and a second person returns or signs
the page. Against an in-memory stand-in API. Run after the build."""

from __future__ import annotations

import io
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
COLUMNS = [{"key": "date", "label": "Date", "type": "date", "required": True},
           {"key": "temp", "label": "Temperature", "type": "number", "unit": "°C", "min": 2, "max": 8},
           {"key": "start_time", "label": "Start time", "type": "time"},
           {"key": "end_time", "label": "End time", "type": "time"},
           {"key": "total", "label": "Total", "type": "calc", "unit": "min",
            "calc": {"op": "duration", "from": "start_time", "to": "end_time"}}]
USERS = {"scribe": ("u1", "Scribe One", ["docs.read", "files.upload", "logbook.transcribe", "logbook.enter"]),
         "checker": ("u2", "Checker One", ["docs.read", "logbook.verify"])}


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))


def png() -> bytes:
    from PIL import Image, ImageDraw

    im = Image.new("L", (800, 300), 255)
    d = ImageDraw.Draw(im)
    d.text((20, 20), "Date   Temperature   Start   End   Initials", fill=0)
    d.text((20, 80), "02/01/2026   4.2   08:15   10:45   JK", fill=0)
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


class Api:
    def __init__(self):
        self.user = "scribe"
        self.page = None
        self.entries: list[dict] = []
        self.posted: list[dict] = []
        self.uploads: list[str] = []
        self.signed = 0
        self.returned: list[str] = []
        self.missing_header: list[str] = []
        self.image = png()

    def page_row(self):
        p = self.page
        return {**{k: p[k] for k in ("id", "book_ref", "page_no", "status", "uploaded_at", "uploaded_by_name", "read_at",
                                     "read_error", "read_confidence", "transcribed_at", "transcribed_by_name",
                                     "returned_reason", "checked_at", "checked_by_name", "row_version")},
                "lines_proposed": 2, "lines_transcribed": len([e for e in self.entries if not e["corrects_id"]])}

    def handle(self, route: Route):
        req = route.request
        url = urlparse(req.url)
        path, method = url.path, req.method
        body = json.loads(req.post_data) if "json" in (req.headers.get("content-type") or "") and req.post_data_buffer else {}
        if method != "GET" and req.headers.get("x-ardva-client") != "web":
            self.missing_header.append(path)
        uid, name, perms = USERS[self.user]

        def reply(status, data=None):
            route.fulfill(status=status, content_type="application/json", body="" if data is None else json.dumps(data))

        def error(status, code, message, details=None):
            reply(status, {"error": {"code": code, "message": message, "details": details or {}}})

        if path == "/api/v1/auth/me":
            return reply(200, {"stage": "done", "user": {"id": uid, "username": self.user, "full_name": name},
                               "tenant": {"id": "t1", "code": "ALPHA", "name": "Demo Company Alpha", "hosting": "cloud",
                                          "industry": "pharma", "time_zone": "Africa/Nairobi", "is_demo": True},
                               "permissions": perms, "modules": [{"code": "documents", "name": "Document management", "sort": 1}],
                               "session_idle_minutes": 15, "signature_needs_code": False})
        if path == "/api/v1/tasks":
            to_check = [{"id": "pg1", "book_ref": "Book 1", "page_no": 1, "logbook_id": "lb1", "logbook_number": "LB-00001",
                         "title": "Cold room 1", "transcribed_by_name": "Scribe One"}] \
                if self.page and self.page["status"] == "transcribed" and self.user == "checker" else []
            return reply(200, {"documents_to_sign": [], "drafts": [], "templates_to_approve": [], "entries_to_verify": [],
                               "copies_to_retrieve": [], "training": [], "pages_to_check": to_check,
                               "pages_to_transcribe": [], "total": len(to_check)})
        if path == "/api/v1/logbooks/lb1":
            ents = [{**e, "source": "paper", "paper_page_id": "pg1", "book_ref": "Book 1", "page_no": 1,
                     "needs_verification": True, "verified_by": None, "verified_at": None, "corrected_by_seq": None}
                    for e in self.entries]
            return reply(200, {"logbook": {"id": "lb1", "number": "LB-00001", "title": "Cold room 1", "status": "open",
                                           "location": None, "department_id": None, "department_name": None,
                                           "template_code": "COLD", "template_version": 1, "template_name": "Cold room log",
                                           "opened_at": "2026-12-01T08:00:00Z", "row_version": 1, "columns": COLUMNS,
                                           "verify_all": False, "header": [], "header_values": {}}, "entries": ents})
        if path == "/api/v1/logbooks/lb1/paper-pages" and method == "GET":
            return reply(200, [self.page_row()] if self.page else [])
        if path == "/api/v1/logbooks/lb1/paper-pages":
            raw = req.post_data_buffer or b""
            self.uploads.append("png" if b"\x89PNG" in raw else "other")
            self.page = {"id": "pg1", "book_ref": "Book 1", "page_no": 1, "status": "read", "uploaded_at": "2026-12-30T08:00:00Z",
                         "uploaded_by_name": "Scribe One", "uploaded_by": "u1", "read_at": "2026-12-30T08:01:00Z",
                         "read_error": None, "read_confidence": 88.4, "read_engine": "tesseract 5.3.4", "read_text": "",
                         "transcribed_at": None, "transcribed_by": None, "transcribed_by_name": None, "returned_reason": None,
                         "checked_at": None, "checked_by": None, "checked_by_name": None, "row_version": 2,
                         "logbook_id": "lb1", "logbook_number": "LB-00001", "logbook_title": "Cold room 1",
                         "logbook_status": "open", "file_sha256": "ab" * 32, "file_name": "book1-p1.png"}
            return reply(201, {"id": "pg1", "status": "queued", "sha256": "ab" * 32})
        if path == "/api/v1/paper-pages/pg1/image":
            return route.fulfill(status=200, content_type="image/png", body=self.image)
        if path == "/api/v1/paper-pages/pg1":
            lines = [{"line_no": 1, "raw_text": "02/01/2026 4.2 08:15 10:45 JK",
                      "proposed": {"date": "2026-01-02", "temp": 4.2, "start_time": "08:15", "end_time": "10:45", "_written_by": "JK"},
                      "confidence": {"date": 95, "temp": 91, "start_time": 93, "end_time": 92, "_written_by": 90}, "unsure": []},
                     {"line_no": 2, "raw_text": "03/01/2026 9.? 22:15 01:45 AM",
                      "proposed": {"date": "2026-01-03", "temp": None, "start_time": "22:15", "end_time": "01:45", "_written_by": "AM"},
                      "confidence": {"date": 94, "temp": 0, "start_time": 92, "end_time": 91, "_written_by": 85}, "unsure": ["temp"]}]
            return reply(200, {"page": self.page, "columns": COLUMNS, "lines": lines, "entries": self.entries})
        if path == "/api/v1/paper-pages/pg1/lines":
            self.posted.append(body)
            v = body["values"]
            if "total" in v:
                return error(422, "bad_entry", "Check the highlighted fields.", {"fields": {"total": "Calculated by the system."}})
            if v.get("temp") is not None and not 2 <= v["temp"] <= 8 and not body.get("comment"):
                return error(422, "bad_entry", "Check the highlighted fields.",
                             {"fields": {"temp": "Outside the limits: add a comment saying what was done."}})
            seq = len(self.entries) + 1
            total = 150 if body["line_no"] == 1 else 210 if v.get("end_time") else None
            self.entries.append({"id": f"e{seq}", "seq_no": seq, "paper_line": body["line_no"],
                                 "values": {**v, **({"total": total} if total else {})}, "comment": body.get("comment"),
                                 "status": "awaiting_verification", "written_on": body.get("written_on"),
                                 "written_by": body["written_by"], "entered_by": "u1", "entered_by_name": "Scribe One",
                                 "entered_at": "2026-12-30T09:00:00Z", "corrects_id": body.get("corrects_id"),
                                 "correction_reason": body.get("correction_reason"), "row_version": 1, "verified_by_name": None})
            return reply(201, {"id": f"e{seq}", "seq_no": seq, "status": "awaiting_verification", "excursions": {}})
        if path == "/api/v1/paper-pages/pg1/hand-over":
            self.page.update(status="transcribed", transcribed_by="u1", transcribed_by_name="Scribe One",
                             returned_reason=None, row_version=self.page["row_version"] + 1)
            return reply(204)
        if path == "/api/v1/paper-pages/pg1/return":
            self.returned.append(body["reason"])
            self.page.update(status="read", returned_reason=body["reason"], row_version=self.page["row_version"] + 1)
            return reply(204)
        if path == "/api/v1/paper-pages/pg1/check":
            if body["signature"]["password"] != PW:
                return error(401, "signature_failed", "The password or code is not correct. Nothing was signed.")
            self.signed += 1
            for e in self.entries:
                e.update(status="verified", verified_by_name="Checker One")
            self.page.update(status="checked", checked_by="u2", checked_by_name="Checker One",
                             checked_at="2026-12-30T10:00:00Z", row_version=self.page["row_version"] + 1)
            return reply(200, {"row_version": self.page["row_version"], "entries_verified": len(self.entries)})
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

        # ---- upload on the logbook page
        page.goto(f"{BASE}/logbooks/lb1")
        page.get_by_role("heading", name="Paper pages").wait_for()
        page.get_by_role("button", name="Upload a page").click()
        dlg = page.get_by_role("dialog")
        dlg.get_by_label("Book").fill("Book 1")
        dlg.get_by_label("Page number").fill("1")
        check(f"{label}: upload waits for a scan", dlg.get_by_role("button", name="Upload").is_disabled())
        dlg.get_by_label("Scan of the page").set_input_files(files=[{"name": "book1-p1.png", "mimeType": "image/png",
                                                                      "buffer": api.image}])
        dlg.get_by_role("button", name="Upload").click()
        page.get_by_text("Book 1, page 1 uploaded.").wait_for()
        check(f"{label}: the scan is sent as an image", api.uploads == ["png"], str(api.uploads))
        page.get_by_role("link", name="Book 1, page 1").click()

        # ---- the page screen
        page.get_by_role("heading", name="LB-00001: Book 1, page 1").wait_for()
        img = page.get_by_role("img", name="Scan of Book 1, page 1")
        img.wait_for()
        page.wait_for_function("() => document.querySelector('.page-scroll img').naturalWidth > 0")
        check(f"{label}: the scanned image is shown beside the lines", True)
        check(f"{label}: the reader and its confidence are named", page.get_by_text("Read by tesseract 5.3.4, average confidence 88%").count() == 1)
        check(f"{label}: a hard-to-read value is marked to check", page.locator(".proposal dd.unsure").count() == 1)
        page.locator("li", has_text="Line 1").get_by_role("button", name="Type this line").click()
        dlg = page.get_by_role("dialog")
        check(f"{label}: the proposal fills the form", dlg.get_by_label("Date (required)").input_value() == "2026-01-02"
              and dlg.get_by_label("Written by (name or initials on the page)").input_value() == "JK")
        check(f"{label}: the calculated column is worked out in the form", "150" in dlg.get_by_label("Total (calculated)").inner_text())
        dlg.get_by_role("button", name="Save line").click()
        page.get_by_text("Line 1 saved.").wait_for()
        check(f"{label}: only typed values are sent, with the writer and date",
              api.posted[0] == {"line_no": 1, "values": {"date": "2026-01-02", "temp": 4.2, "start_time": "08:15", "end_time": "10:45"},
                                "written_by": "JK", "written_on": "2026-01-02", "comment": None, "corrects_id": None,
                                "correction_reason": None}, json.dumps(api.posted[0]))
        page.locator("li", has_text="Line 2").get_by_role("button", name="Type this line").click()
        dlg = page.get_by_role("dialog")
        dlg.get_by_label("Temperature", exact=True).fill("9.1")
        dlg.get_by_role("button", name="Save line").click()
        dlg.get_by_text("Outside the limits").wait_for()
        check(f"{label}: an out-of-limit value needs the comment from the page", len(api.entries) == 1)
        dlg.get_by_label("Comment").fill("Page says: door left open, QA told")
        dlg.get_by_role("button", name="Save line").click()
        page.get_by_text("Line 2 saved.").wait_for()
        page.get_by_role("button", name="Hand over for checking").click()
        page.get_by_text("The page is handed over for checking.").wait_for()
        check(f"{label}: the transcriber waits for someone else", page.get_by_text("Waiting for someone else to check this page.").count() == 1
              and page.get_by_role("button", name="Sign: the page is checked").count() == 0)
        page.screenshot(path=str(shots / f"{label}-paper-page.png"), full_page=True)

        # ---- the checker
        api.user = "checker"
        page.goto(f"{BASE}/")
        page.get_by_role("link", name="Check paper page Book 1 p.1 of LB-00001 Cold room 1").click()
        page.get_by_role("button", name="Return to the transcriber").click()
        dlg = page.get_by_role("dialog")
        dlg.get_by_label("Reason").fill("Line 3 is missing")
        dlg.get_by_role("button", name="Return").click()
        page.get_by_text("The page is returned with your reason.").wait_for()
        check(f"{label}: the checker can return the page with a reason", api.returned == ["Line 3 is missing"])
        api.page.update(status="transcribed")  # the transcriber adds line 3 and hands over again (not shown)
        page.reload()
        page.get_by_role("button", name="Sign: the page is checked").click()
        dlg = page.get_by_role("dialog")
        check(f"{label}: the check signature says what is confirmed", "match the scanned page Book 1, page 1" in dlg.inner_text())
        dlg.get_by_label("Password").fill(PW)
        dlg.get_by_role("button", name="Sign").click()
        page.get_by_text("Page checked. 2 lines verified against the image.").wait_for()
        check(f"{label}: page checked with one signature", api.signed == 1)
        page.screenshot(path=str(shots / f"{label}-paper-checked.png"), full_page=True)

        # ---- provenance in the logbook
        page.get_by_role("link", name="Back to the logbook").click()
        page.get_by_role("link", name="Paper Book 1 p.1 line 2").wait_for()
        check(f"{label}: each paper entry shows its page, line and writer",
              page.get_by_text("written by AM on 2026-01-03").count() == 1)
        check(f"{label}: paper entries are not verified one by one", page.get_by_role("button", name="Verify").count() == 0)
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
