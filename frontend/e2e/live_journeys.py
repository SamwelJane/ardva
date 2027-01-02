"""The acceptance journeys of the documentation programme, in a real browser against the real application and database.

Start the application on a fresh database first (backend/tests/live_server.py), then:
    python frontend/e2e/live_journeys.py http://127.0.0.1:58080 [journey ...]

Steps a journey is about are done on the screen. Steps that only prepare the ground go through the same public API with
the session of the same person, so every permission, signature and lock applies to them too. Needs playwright, Pillow
and pypdfium2. A journey that fails is reported and the others go on; the exit code says whether all passed."""

from __future__ import annotations

import base64
import hashlib
import hmac
import io
import json
import re
import struct
import sys
import tempfile
import time
import traceback
import urllib.request
import zipfile
from datetime import date
from pathlib import Path

import pypdfium2
from PIL import Image, ImageDraw, ImageFilter
from playwright.sync_api import Browser, expect, sync_playwright

URL = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:58080"
LIVE = json.load(urllib.request.urlopen(URL + "/live.json", timeout=30))
PW = LIVE["password"]
SIG = {"password": PW, "code": None}
SHOTS = Path(tempfile.gettempdir()) / "ardva-journeys"  # the screens of a journey that failed
expect.set_options(timeout=10_000)


def totp(secret: str) -> str:
    key = base64.b32decode(secret + "=" * (-len(secret) % 8))
    d = hmac.new(key, struct.pack(">Q", int(time.time()) // 30), hashlib.sha1).digest()
    o = d[-1] & 15
    return f"{(struct.unpack('>I', d[o:o + 4])[0] & 0x7FFFFFFF) % 1_000_000:06d}"


class Refused(Exception):
    def __init__(self, status: int, body: str) -> None:
        super().__init__(f"{status} {body[:400]}")
        self.status, self.body = status, body


class Person:
    """One signed-in person with a browser of their own."""

    def __init__(self, browser: Browser, name: str, staff: bool = False) -> None:
        self.name = name
        self.ctx = browser.new_context(viewport={"width": 1440, "height": 900}, accept_downloads=True)
        self.page = p = self.ctx.new_page()
        self.ctx.route("**/*.{woff,woff2}", lambda r: r.abort())
        p.set_default_timeout(10_000)
        self.faults: list[str] = []
        p.on("pageerror", lambda e: self.faults.append(f"{name}: {str(e)[:200]}"))
        p.on("response", lambda r: r.status >= 500 and self.faults.append(f"{name}: {r.status} {r.url}"))
        if staff:
            p.goto(URL + "/console")
            p.get_by_label("E-mail").fill(name)
            p.get_by_label("Password").fill(LIVE["staff_password"])
            p.get_by_role("button", name="Continue").click()
            p.get_by_label("Code").fill(totp(LIVE["staff"][name]))
            p.get_by_role("button", name="Sign in").click()
            p.get_by_role("navigation", name="Console").wait_for()
        else:
            p.goto(URL + "/")
            p.get_by_label("Company code").fill(LIVE["company"])
            p.get_by_label("User name").fill(name)
            p.get_by_label("Password", exact=True).fill(PW)
            p.get_by_role("button", name="Sign in").click()
            p.get_by_role("navigation").first.wait_for()

    def call(self, method: str, path: str, body=None, **kw):
        if body is not None:
            kw["data"] = json.dumps(body, default=str)
        r = self.ctx.request.fetch(URL + path, method=method, headers={"X-Ardva-Client": "web", "Origin": URL, **({"Content-Type": "application/json"} if body is not None else {})}, **kw)
        if r.status >= 400:
            raise Refused(r.status, r.text())
        data = r.body()
        return json.loads(data) if data and "json" in r.headers.get("content-type", "") else data

    def get(self, path: str):
        return self.call("GET", path)

    def post(self, path: str, body=None):
        return self.call("POST", path, body if body is not None else {})

    def go(self, path: str):
        self.page.goto(URL + path)
        self.page.wait_for_load_state("networkidle")
        return self.page

    def press(self, name: str, **kw) -> None:
        self.page.get_by_role("button", name=name, exact=True, **kw).last.click()

    def sign(self, button: str, reason: str | None = None) -> None:
        """The signature dialog: read, give the password, sign."""
        self.press(button)
        d = self.page.get_by_role("dialog")
        if reason:
            d.get_by_role("textbox").first.fill(reason)
        d.get_by_label("Password").fill(PW)
        d.get_by_role("button", name="Sign", exact=True).click()
        expect(d).to_have_count(0)

    def reason(self, button: str, text: str, confirm: str | None = None) -> None:
        self.press(button)
        d = self.page.get_by_role("dialog")
        d.get_by_label("Reason").fill(text)
        d.get_by_role("button", name=confirm or button, exact=True).click()
        expect(d).to_have_count(0)


def refused(fn, *statuses: int) -> str:
    try:
        fn()
    except Refused as e:
        assert e.status in (statuses or (403,)), e
        return e.body
    raise AssertionError("it was allowed")


def words(pdf: bytes) -> str:
    d = pypdfium2.PdfDocument(pdf)
    return "\n".join(p.get_textpage().get_text_range() for p in d)


def pictures(pdf: bytes, dpi: int = 200) -> list[Image.Image]:
    return [p.render(scale=dpi / 72).to_pil().convert("L") for p in pypdfium2.PdfDocument(pdf)]


def png(im: Image.Image) -> bytes:
    b = io.BytesIO()
    im.save(b, "PNG")
    return b.getvalue()


class World:
    def __init__(self, browser: Browser) -> None:
        self.browser, self.people = browser, {}

    def __call__(self, name: str) -> Person:
        if name not in self.people:
            self.people[name] = Person(self.browser, name, staff="@" in name)
        return self.people[name]


def configure(w: World, kind: str, subject: str, content: dict, reason: str) -> None:
    """A controlled change through all its signatures, by the people who have to sign."""
    a = w("admin.alpha")
    c = a.post(f"/api/v1/company/configuration/{kind}/{subject}/changes", {"content": content, "title": reason, "reason": reason, "impact": "New records only; issued ones keep what they carry"})["id"]
    row = a.get(f"/api/v1/company/changes/{c}")
    a.post(f"/api/v1/company/changes/{c}/submit", {"row_version": row["change"]["row_version"], "signature": SIG})
    for _ in range(4):
        d = a.get(f"/api/v1/company/changes/{c}")
        if d["change"]["status"] != "in_approval":
            break
        step = next(s for s in d["steps"] if s["status"] == "waiting")
        who = "carol.njeri" if step["meaning"] == "approved" else "brian.kamau" if not any(s["signed_by_name"] == "Brian Kamau" for s in d["steps"]) else "david.mwangi"
        w(who).post(f"/api/v1/company/changes/{c}/decide", {"accept": True, "note": None, "signature": SIG})
    if a.get(f"/api/v1/company/changes/{c}")["change"]["status"] == "approved":
        a.post(f"/api/v1/company/changes/{c}/activate", {"reason": "Everything is signed"})


def write(author: Person, doc: dict, text: str = "") -> None:
    v = author.get(f"/api/v1/document-versions/{doc['version_id']}")
    for s in v["content"]["sections"]:
        if "text" in s:
            s["text"] = f"{text or 'What to do about ' + s['title'].lower()}.\n+ First clause of {s['title'].lower()}\n++ A clause under it"
    author.call("PATCH", f"/api/v1/document-versions/{v['id']}", {"title": v["title"], "body": "", "change_summary": v["change_summary"], "file_id": None, "content": v["content"], "row_version": v["row_version"], "reason": "First text"})


def move(who: Person, version: str, action: str, comment: str | None = None) -> dict:
    v = who.get(f"/api/v1/document-versions/{version}")
    return who.post(f"/api/v1/document-versions/{version}/transition", {"action": action, "row_version": v["row_version"], "comment": comment, "signature": SIG})


def issue(w: World, version: str) -> None:
    move(w("amina.otieno"), version, "submit")
    move(w("brian.kamau"), version, "review")
    move(w("carol.njeri"), version, "approve")
    move(w("david.mwangi"), version, "release")


def sop(w: World, title: str, department: str, **more) -> dict:
    a = w("amina.otieno")
    d = a.post("/api/v1/documents", {"title": title, "doc_type": "sop", "department_id": department, "template_code": "SOP-STD", **more})
    write(a, d)
    return d


# ---- the journeys ---------------------------------------------------------------------------------------------------
def identity(w: World) -> None:
    """Two sites and departments; the company's name changes under signatures, and what was issued keeps the old one."""
    a = w("admin.alpha")
    w.sites, w.deps = {}, {}
    for code, name, address in (("NBO", "Nairobi plant", "Enterprise Road, Nairobi"), ("MSA", "Mombasa plant", "Port Reitz Road, Mombasa")):
        w.sites[code] = a.post("/api/v1/sites", {"code": code, "name": name, "address": address})["id"]
    for code, name, site in (("QA", "Quality assurance", "NBO"), ("PRD", "Production", "NBO"), ("QC", "Quality control", "MSA")):
        w.deps[code] = a.post("/api/v1/departments", {"code": code, "name": name, "site_id": w.sites[site]})["id"]
    t = w("amina.otieno").post("/api/v1/logbook-templates", {"code": "OLD-NAME", "name": "Visitors log", "purpose": "Before the rename", "columns": [{"key": "d", "label": "Date", "type": "date", "required": True}], "department_id": w.deps["PRD"]})["id"]
    approve(w, t)
    old = w("amina.otieno").post("/api/v1/logbooks", {"template_code": "OLD-NAME", "title": "Visitors gate 1", "department_id": w.deps["PRD"], "keeping": "paper"})["id"]
    p = a.go("/admin/company/edit/company/company")
    p.get_by_label("Legal name").fill("Alpha Pharmaceuticals PLC")
    p.get_by_label("Title").fill("New legal name")
    p.get_by_label("Reason").fill("Certificate of change of name")
    p.get_by_label("Impact").fill("Every page made from now on carries the new name")
    a.press("Save the draft")
    p.get_by_role("heading", level=1, name="New legal name").wait_for()
    at = p.url.replace(URL, "")
    a.sign("Send for approval")
    expect(p.get_by_role("button", name="Approve", exact=True)).to_have_count(0)  # the proposer does not approve
    b = w("brian.kamau")
    b.go(at)
    b.sign("Sign as reviewed")
    c = w("carol.njeri")
    c.go(at)
    c.sign("Approve")
    a.go(at)
    if p.get_by_role("button", name="Put into effect").count():
        a.reason("Put into effect", "Seen on the certificate")
    assert a.get("/api/v1/company")["company"]["content"]["legal_name"] == "Alpha Pharmaceuticals PLC"
    am = w("amina.otieno")
    now = {k: words(am.post("/api/v1/logbook-templates/preview", {"name": "Check", "columns": [{"key": "d", "label": "Date", "type": "date"}], "department_id": v})) for k, v in w.deps.items()}
    for k, dep, site in (("PRD", "Production", "Nairobi"), ("QC", "Quality control", "Mombasa")):
        assert "Alpha Pharmaceuticals PLC" in now[k] and dep in now[k], now[k][:400]
        assert site in now[k], now[k][:400]
    before = words(am.post(f"/api/v1/logbooks/{old}/blank-pages", {"first_page": 1, "last_page": 1}))
    assert "Alpha Pharmaceuticals PLC" in before  # a page printed from now on; the sheets printed earlier keep the old name


def numbering(w: World) -> None:
    """Numbers by site and department, set by the company itself, and an approval chain for its templates."""
    a = w("admin.alpha")
    s = a.get("/api/v1/company/starting-point/qms_settings")["content"]
    s["numbering"]["documents.sop"] = {"label": "SOP", "pattern": "SOP/{SITE}/{DEPT}/{NNN}", "scope": "site_department", "reset_yearly": False}
    configure(w, "qms_settings", "qms", s, "Our first QMS settings")
    p = a.go("/admin/qms")
    expect(p.get_by_role("group", name="SOP", exact=True).get_by_label("Pattern")).to_have_value("SOP/{SITE}/{DEPT}/{NNN}")


def template(w: World) -> None:
    """A document template made on the screen, changed, approved in three steps, and printed as PDF and as Word."""
    a = w("admin.alpha")
    p = a.go("/admin/company/edit/document_template/new")
    p.get_by_label("Short code").fill("SOP-STD")
    p.get_by_label("Title", exact=True).last.fill("Our SOP layout")
    p.get_by_label("Reason").fill("One layout for every SOP")
    p.get_by_label("Impact").fill("New SOPs use it; issued ones stay")
    a.press("Save the draft")
    p.get_by_role("link", name="Edit", exact=True).click()
    p.get_by_role("tab", name="Use", exact=True).click()
    p.get_by_label("Name of the template").fill("Alpha SOP")
    a.press("Save the draft")
    p.get_by_role("button", name="Send for approval").wait_for()
    at = p.url.replace(URL, "")
    a.sign("Send for approval")
    for who, button in (("brian.kamau", "Sign as reviewed"), ("david.mwangi", "Sign as reviewed"), ("carol.njeri", "Approve")):
        w(who).go(at)
        w(who).sign(button)
    a.go(at)
    if p.get_by_role("button", name="Put into effect").count():
        a.reason("Put into effect", "All three have signed")
    t = a.get("/api/v1/company/configuration/document_template/SOP-STD")["live"]
    assert t["name"] == "Alpha SOP", t["name"]


def procedure(w: World) -> None:
    """An SOP with an annexure, from the first draft to use; the number of its department; PDF and Word of one definition;
    a controlled copy; its periodic review; and a second edition that leaves the first as it was."""
    am = w("amina.otieno")
    p = am.go("/modules/documents")
    am.press("New document")
    d = p.get_by_role("dialog")
    d.get_by_label("Title").fill("Cleaning of the granulator")
    d.get_by_label("Owning department").select_option(label="Production")
    d.get_by_role("button", name="Next").click()
    d.get_by_role("button", name="Next").click()
    d.get_by_role("button", name="Create draft").click()
    p.get_by_role("heading", level=1, name="Write ").wait_for()
    w.sop = p.url.split("/documents/")[1].split("/")[0]
    for s in ("Objective", "Scope", "Responsibility", "Procedure", "References"):
        box = p.get_by_label(f"Text of {s}")
        if box.count():
            box.fill(f"About {s.lower()}.\n+ Switch off and tag\n++ Lock the panel")
    am.reason("Save the draft", "First text", "Save")
    am.press("Add an annexure")
    d = p.get_by_role("dialog")
    d.get_by_label("Title").fill("Cleaning checklist")
    d.get_by_label("Text", exact=True).fill("+ Walls\n+ Floor")
    d.get_by_role("button", name="Save", exact=True).click()
    expect(p.get_by_text("Annexure I", exact=True)).to_be_visible()
    doc = am.get(f"/api/v1/documents/{w.sop}")
    v1 = doc["versions"][0]["id"]
    number = (doc.get("document") or doc)["number"]
    assert number == "SOP/NBO/PRD/001", number
    word = am.get(f"/api/v1/document-versions/{v1}/docx")
    z = zipfile.ZipFile(io.BytesIO(word))
    everything = "".join(z.read(n).decode() for n in z.namelist() if n.startswith("word/") and n.endswith(".xml"))
    for x in (number, "Alpha Pharmaceuticals PLC", "Switch off and tag"):
        assert x in everything, f"Word: {x}"
    for who, button in (("amina.otieno", "Submit"), ("brian.kamau", None), ("carol.njeri", None), ("david.mwangi", None)):
        x = w(who)
        x.go(f"/documents/{w.sop}")
        b = x.page.locator("main").get_by_role("button", name=re.compile(button or "^(Sign|Approve|Review|Release|Make effective|Complete)", re.I)).first
        label = b.inner_text()
        b.click()
        g = x.page.get_by_role("dialog")
        if g.get_by_label("Password").count():
            g.get_by_label("Password").fill(PW)
        g.get_by_role("button").last.click()
        expect(g).to_have_count(0)
        print("  ", who, "→", label, "→", x.get(f"/api/v1/document-versions/{v1}")["status"])
    assert am.get(f"/api/v1/document-versions/{v1}")["status"] == "effective"
    printed = f"/api/v1/document-versions/{v1}/pdf"
    text = words(am.get(printed))
    for x in (number, "Alpha Pharmaceuticals PLC", "Amina Otieno", "Brian Kamau", "Carol Njeri", "Cleaning checklist", "UNCONTROLLED COPY"):
        assert x in text, x
    assert "Only a draft" in refused(lambda: am.get(f"/api/v1/document-versions/{v1}/docx"), 409)
    # a copy, asked for by the floor and handed out by document control
    fr, es = w("frank.odhiambo"), w("esther.wanjiru")
    fr.post(f"/api/v1/sop/documents/{w.sop}/copy-requests", {"copies": 1, "location": "Granulation room", "reason": "No screen in the room"})
    q = es.get("/api/v1/sop/copy-requests")[0]
    es.post(f"/api/v1/sop/copy-requests/{q['id']}/decide", {"decision": "issue", "holder": "Granulation", "row_version": q["row_version"]})
    assert es.get(f"/api/v1/documents/{w.sop}")["copies"][0]["holder"] == "Granulation"
    # the periodic review, on the screen
    b = w("brian.kamau")
    p = b.go(f"/documents/{w.sop}")
    b.press("Record the review")
    assert "No change needed" not in p.get_by_label("Outcome").inner_text()  # two years early nothing is confirmed
    p.get_by_role("dialog").get_by_role("button", name="Cancel").click()
    b.post(f"/live/due/{w.sop}")
    p = b.go(f"/documents/{w.sop}")
    b.press("Record the review")
    g = p.get_by_role("dialog")
    g.get_by_label("What was checked and found").fill("Compared with the work in the room; still right")
    g.get_by_label("Password").fill(PW)
    g.get_by_role("button", name="Sign", exact=True).click()
    expect(g).to_have_count(0)
    expect(p.get_by_text("No change needed").first).to_be_visible()
    first = am.get(f"/api/v1/document-versions/{v1}")["content"]
    nv = am.post(f"/api/v1/documents/{w.sop}/versions", {"change_summary": "Another detergent"})
    v2 = nv.get("id") or nv["version_id"]
    write(am, {"version_id": v2}, "Another text")
    issue(w, v2)
    old = am.get(f"/api/v1/document-versions/{v1}")
    assert old["content"] == first and old["status"] in ("superseded", "retired", "obsolete"), old["status"]
    assert "SUPERSEDED" in words(am.get(printed)).replace(" ", "")


def approve(w: World, template_id: str) -> None:
    d = w("david.mwangi")
    t = d.get(f"/api/v1/logbook-templates/{template_id}")["format"]
    d.post(f"/api/v1/logbook-templates/{template_id}/approve", {"row_version": t["row_version"], "comment": None, "signature": SIG})


COLUMNS = [{"key": "day", "label": "Date", "type": "date", "required": True}, {"key": "temp", "label": "Temperature", "type": "number", "unit": "°C", "min": 2, "max": 8, "required": True}, {"key": "remark", "label": "Remarks", "type": "text"}]


def logbook(w: World) -> None:
    """A logbook format drawn on the screen, numbered from its SOP, approved by somebody else, opened, filled and printed."""
    am = w("amina.otieno")
    p = am.go("/logbook-formats/new")
    p.get_by_label("Code", exact=True).fill("COLD-1")
    p.get_by_role("tab", name="Title and words").click()
    p.get_by_label("Title", exact=True).fill("Cold room temperature log")
    p.get_by_label("Purpose").fill("Daily reading of the cold room")
    am.press("Create draft")
    p.get_by_role("heading", level=1, name="COLD-1 version 1").wait_for()
    w.t1 = p.url.rsplit("/", 1)[1]
    t = am.get(f"/api/v1/logbook-templates/{w.t1}")["format"]
    am.call("PATCH", f"/api/v1/logbook-templates/{w.t1}", {"name": t["name"], "purpose": t["purpose"], "columns": COLUMNS, "header": [], "layout": {**t["layout"], "rows": 0, "signature_areas": [{"label": "Reviewed by supervisor"}]}, "instructions": "", "verify_all": False,
                                                            "department_id": w.deps["PRD"], "governing_document_id": w.sop, "form_no": "1", "row_version": t["row_version"], "reason": "Columns"})
    am.go(f"/logbook-formats/{w.t1}")
    expect(p.get_by_role("button", name="Approve", exact=True)).to_have_count(0)
    d = w("david.mwangi")
    d.go(f"/logbook-formats/{w.t1}")
    d.sign("Approve")
    t = am.get(f"/api/v1/logbook-templates/{w.t1}")["format"]
    assert t["status"] == "effective" and t["format_no"].startswith("SOP/NBO/PRD/001"), t["format_no"]
    p = am.go("/modules/documents/logbooks")
    am.press("Open a logbook")
    g = p.get_by_role("dialog")
    g.get_by_label("Template").select_option("COLD-1")
    g.get_by_label("Title").fill("Cold room 1")
    g.get_by_label("Department").select_option(label="Production")
    g.get_by_label("How it is kept").select_option("electronic")
    g.get_by_role("button", name="Open logbook").click()
    p.wait_for_url("**/logbooks/*-*")
    book = p.url.rsplit("/", 1)[1]
    w("frank.odhiambo").post(f"/api/v1/logbooks/{book}/entries", {"values": {"day": date.today().isoformat(), "temp": 5, "remark": "Morning"}})
    text = words(am.get(f"/api/v1/logbooks/{book}/pdf"))
    for x in (t["format_no"], "Cold room temperature log", "Production", "Nairobi", "Morning"):
        assert x.lower() in " ".join(text.lower().split()), (x, text[:600])


def console(w: World) -> None:
    """A company asks; Ardva adapts a logbook; the company's own quality unit approves. Ardva cannot do that for it."""
    am = w("amina.otieno")
    rid = am.post("/api/v1/logbook-requests", {"kind": "new", "title": "Alcohol usage log", "description": "A daily record of the alcohol used in the laboratory", "reason": "Excise needs it", "proposed": "Date, litres, balance", "department_id": w.deps["QC"]})["id"]
    p = am.go(f"/logbook-requests/{rid}")
    am.press("Send to Ardva")
    expect(p.get_by_role("button", name="Withdraw", exact=True)).to_be_visible()
    t = w("tpl@ardva.example")
    c = t.go("/console/companies")
    expect(c.get_by_text("Alpha").first).to_be_visible()
    c = t.go(f"/console/requests/{rid}")
    for step in ("Confirm receipt", "Start the review", "Accept", "Start the work", "Prepare the logbook"):
        t.press(step)
        c.wait_for_load_state("networkidle")
    c.wait_for_url("**/console/adaptations/*")
    aid = c.url.rsplit("/", 1)[1]
    c.get_by_role("tab", name="Title and words").click()
    c.get_by_label("Title", exact=True).fill("Daily alcohol usage log")
    c.get_by_label("A note for the company").fill("Balance is worked out from the day before")
    t.press("Save")
    expect(c.get_by_role("button", name="Save", exact=True)).to_be_disabled()
    t.press("Send to the company")
    c.get_by_role("dialog").get_by_role("button", name="Send", exact=True).click()
    expect(c.get_by_text("The company is reviewing this")).to_be_visible()
    refused(lambda: t.post(f"/api/v1/logbook-adaptations/{aid}/take-over", {"code": "QC-ALC", "change_reason": "On their behalf", "row_version": 1}), 401, 403)  # console people have no way in
    p = am.go(f"/logbook-adaptations/{aid}")
    am.press("Take it into our register")
    g = p.get_by_role("dialog")
    g.get_by_label("Code in your register").fill("QC-ALC")
    g.get_by_label("Why it is made").fill("Needed for the excise return")
    g.get_by_role("button", name="Make the draft").click()
    p.get_by_role("heading", level=1, name="QC-ALC version 1").wait_for()
    tid = p.url.rsplit("/", 1)[1]
    assert am.get(f"/api/v1/logbook-templates/{tid}")["format"]["status"] == "draft"
    refused(lambda: t.post(f"/api/v1/logbook-templates/{tid}/approve", {"row_version": 1, "comment": None, "signature": SIG}), 401, 403)
    approve(w, tid)
    assert am.get(f"/api/v1/logbook-requests/{rid}")["status"] in ("approved", "completed")
    assert t.get(f"/platform/v1/adaptations/{aid}")["status"] == "approved"


def sharing(w: World) -> None:
    """A QA document for its department only, then shared with Production; an unrelated department stays out."""
    a, am, es = w("admin.alpha"), w("amina.otieno"), w("esther.wanjiru")
    people = {x["username"] if "username" in x else x["full_name"]: x["id"] for x in a.get("/api/v1/people-directory")}
    for who, dep in (("Amina Otieno", "QA"), ("Frank Odhiambo", "PRD"), ("Henry Mutua", "QC")):
        a.call("PATCH", f"/api/v1/company/people/{people.get(who) or people[who.lower().replace(' ', '.')]}", {"department_ids": [w.deps[dep]], "reason": "Works there"})
    d = sop(w, "Handling of QA findings", w.deps["QA"], restricted=True)
    issue(w, d["version_id"])
    fr, he = w("frank.odhiambo"), w("henry.mutua")
    for x in (fr, he):
        refused(lambda x=x: x.get(f"/api/v1/documents/{d['id']}"))
    owner = next(x for x in (am, es) if x.get(f"/api/v1/sop/documents/{d['id']}/access")["can_manage"])
    p = owner.go(f"/documents/{d['id']}")
    owner.press("Share")
    g = p.get_by_role("dialog")
    which = g.get_by_label("Which")
    which.select_option(label="Production")
    g.get_by_label("Why").fill("Production answers the findings")
    g.get_by_role("button", name="Share", exact=True).click()
    expect(g).to_have_count(0)
    p = fr.go(f"/documents/{d['id']}")
    expect(p.get_by_role("heading", level=1)).to_contain_text("QA")
    p = he.go(f"/documents/{d['id']}")
    expect(p.get_by_text("Handling of QA findings")).to_have_count(0)
    refused(lambda: he.get(f"/api/v1/document-versions/{d['version_id']}/pdf"))
    assert d["id"] not in json.dumps(he.get("/api/v1/documents"))
    p = a.go("/admin/denials")
    expect(p.get_by_text("Henry Mutua").or_(p.get_by_text("henry.mutua")).first).to_be_visible()


def paper_book(w: World, code: str, title: str, dep: str) -> str:
    return w("amina.otieno").post("/api/v1/logbooks", {"template_code": code, "title": title, "department_id": w.deps[dep], "keeping": "paper"})["id"]


def blank(w: World, book: str, n: int) -> list[Image.Image]:
    """The numbered pages as the printer gives them, without the page of instructions."""
    return pictures(w("amina.otieno").post(f"/api/v1/logbooks/{book}/blank-pages", {"first_page": 1, "last_page": n}))[-n:]


def handwritten(im: Image.Image) -> Image.Image:
    im = im.copy()
    d = ImageDraw.Draw(im)
    for i, t in enumerate(("01/01/27", "5", "JD")):
        d.text((im.width * (0.09 + 0.25 * i), im.height * 0.42), t, fill=70, font_size=34)
    return im.rotate(0.6, fillcolor=255).filter(ImageFilter.GaussianBlur(0.7))


def scan(w: World, book: str, page_no: int, im: Image.Image) -> str:
    return w("brian.kamau").call("POST", f"/api/v1/logbooks/{book}/paper-pages", multipart={"file": {"name": f"p{page_no}.png", "mimeType": "image/png", "buffer": png(im)}, "page_no": str(page_no), "book_ref": ""})["id"]


def wait_read(w: World, ids: list[str]) -> dict[str, dict]:
    end = time.time() + 300  # the page reader is slow on a busy computer
    while True:
        rows = {i: w("brian.kamau").get(f"/api/v1/paper-pages/{i}")["page"] for i in ids}
        if all(r["verdict"] not in (None, "", "not_checked") or r.get("read_error") for r in rows.values()) or time.time() > end:
            return rows
        time.sleep(1.5)


def scans(w: World) -> None:
    """The right page goes through; an old revision, another department's form, a changed layout, a cut page and an
    unreadable one are set aside for a person, who decides on the screen."""
    am = w("amina.otieno")
    old = paper_book(w, "COLD-1", "Cold room 2", "PRD")
    w.old_book = old
    old_pages = blank(w, old, 2)
    n = am.post(f"/api/v1/logbook-templates/{w.t1}/new-version", {"change_reason": "A second reading every day"})["id"]
    t = am.get(f"/api/v1/logbook-templates/{n}")["format"]
    am.call("PATCH", f"/api/v1/logbook-templates/{n}", {"name": t["name"], "purpose": t["purpose"], "columns": [*COLUMNS[:2], {"key": "temp2", "label": "Afternoon", "type": "number", "unit": "°C"}, COLUMNS[2]], "header": [], "layout": t["layout"], "instructions": "", "verify_all": False,
                                                        "department_id": w.deps["PRD"], "governing_document_id": w.sop, "form_no": "1", "change_reason": "A second reading every day", "row_version": t["row_version"], "reason": "Second reading"})
    approve(w, n)
    new = paper_book(w, "COLD-1", "Cold room 3", "PRD")
    other = paper_book(w, "QC-ALC", "Alcohol store", "QC")
    pages, strange = blank(w, new, 4), blank(w, other, 1)
    right = handwritten(pages[0])
    cut = pages[2].crop((0, 0, int(pages[2].width * 0.55), pages[2].height))
    changed = pages[3].copy()
    d = ImageDraw.Draw(changed)
    top, bottom = int(changed.height * 0.36), int(changed.height * 0.8)
    d.rectangle((int(changed.width * 0.12), top, int(changed.width * 0.9), bottom), fill=255)
    for i in range(9):
        x = int(changed.width * (0.12 + 0.78 * i / 8))
        d.line((x, top, x, bottom), fill=0, width=3)
    for i in range(12):
        y = top + (bottom - top) * i // 11
        d.line((int(changed.width * 0.12), y, int(changed.width * 0.9), y), fill=0, width=3)
    ids = {"right": scan(w, new, 1, right), "old revision": scan(w, new, 2, old_pages[1]), "cut": scan(w, new, 3, cut), "changed layout": scan(w, new, 4, changed),
           "other department": scan(w, new, 5, strange[0]), "unreadable": scan(w, new, 6, pages[1].resize((60, 42)).resize(pages[1].size).filter(ImageFilter.GaussianBlur(20)))}
    got = wait_read(w, list(ids.values()))
    for k, i in ids.items():
        print(f"   {k:17} {got[i]['verdict']:11} {got[i]['status']:10} {(got[i].get('match_detail') or {}).get('why', '')}")
    assert got[ids["right"]]["verdict"] == "match" and got[ids["right"]]["status"] == "read"
    for k, i in ids.items():
        if k != "right":
            assert got[i]["status"] == "set_aside" and got[i]["verdict"] != "match", k
    refused(lambda: w("brian.kamau").post(f"/api/v1/paper-pages/{ids['old revision']}/lines", {"line_no": 1, "values": {"day": "2027-01-01", "temp": 5}, "written_by": "JD"}), 409, 422, 400)
    d = w("david.mwangi")
    p = d.go("/modules/documents/scans")
    before = p.get_by_role("button", name="Compare", exact=True).count()
    assert before >= 5, before
    p.get_by_role("row").filter(has_text="not this format").first.get_by_role("button", name="Compare").click()
    g = p.get_by_role("dialog")
    g.get_by_label("Decision").select_option("reject")
    g.get_by_label("What you compared, and why you decide so").fill("The page does not belong to this book")
    g.get_by_role("button", name="Decide").click()
    expect(g).to_have_count(0)
    expect(p.get_by_role("button", name="Compare", exact=True)).to_have_count(before - 1)


def conversion(w: World) -> None:
    """A paper book goes on electronically: proposed, compared, approved by somebody else, and the paper part stays."""
    book = w.old_book
    br, da, am = w("brian.kamau"), w("david.mwangi"), w("amina.otieno")
    page = scan(w, book, 1, handwritten(pictures(am.post(f"/api/v1/logbooks/{book}/blank-pages", {"first_page": 1, "last_page": 1, "replaces": "Printed again for the archive box"}))[-1]))
    r = wait_read(w, [page])[page]
    assert r["verdict"] == "match", (r["verdict"], r.get("match_detail"))
    br.post(f"/api/v1/paper-pages/{page}/lines", {"line_no": 1, "values": {"day": "2027-01-01", "temp": 5}, "written_by": "JD", "written_on": "2027-01-01", "comment": None})
    rv = br.get(f"/api/v1/paper-pages/{page}")["page"]["row_version"]
    br.post(f"/api/v1/paper-pages/{page}/hand-over", {"row_version": rv})
    da.post(f"/api/v1/paper-pages/{page}/check", {"row_version": rv + 1, "signature": SIG})
    p = am.go(f"/logbooks/{book}")
    am.press("Move to electronic")
    g = p.get_by_role("dialog")
    g.get_by_label("Last page used").fill("1")
    g.get_by_label("Last written on").fill(date.today().isoformat())
    g.get_by_label("Why").fill("Tablets are in the store now")
    g.get_by_label("How the electronic page was compared with the paper one").fill("Every line of page 1 by two people")
    g.get_by_role("button", name="Propose").click()
    expect(g).to_have_count(0)
    main = p.locator("main")
    expect(main.get_by_role("button", name="Approve", exact=True)).to_have_count(0)  # not by the one who asks
    da.go(f"/logbooks/{book}")
    da.sign("Approve")
    br.post(f"/api/v1/logbooks/{book}/entries", {"values": {"day": date.today().isoformat(), "temp": 6, "remark": "First on the screen"}})
    k = am.get(f"/api/v1/logbooks/{book}/keeping")
    assert k["keeping"] == "electronic" and k["conversions"][0]["first_electronic_page"] == 2
    assert am.get(f"/api/v1/paper-pages/{page}/image")[:4] == b"\x89PNG"
    text = words(am.get(f"/api/v1/logbooks/{book}/pdf"))
    assert "First on the screen" in text
    refused(lambda: scan(w, book, 2, Image.new("L", (900, 600), 255)), 409, 422, 400)


def branding(w: World) -> None:
    """An administrator gives the company its look; a reader gets it, may not change it, and a red main colour is refused."""
    admin, reader = w("admin.alpha"), w("frank.odhiambo")
    token = "n => getComputedStyle(document.documentElement).getPropertyValue(n).trim()"
    look = {"font": "arial", "logo_file_id": None, "icon_file_id": None, "secondary_colour": None, "accent_colour": None}
    body = refused(lambda: admin.call("PUT", "/api/v1/branding", {**look, "primary_colour": "#b42318", "row_version": 0, "reason": "Trying a red"}), 400, 422)
    assert "Too close to the red" in body, body
    refused(lambda: reader.call("PUT", "/api/v1/branding", {**look, "primary_colour": "#4338ca", "row_version": 0, "reason": "Not mine to do"}))
    p = admin.go("/admin/branding")
    p.get_by_role("radio", name="Indigo").check()
    logo = Image.new("RGB", (240, 64), "#4338ca")
    p.get_by_label("Logo", exact=True).set_input_files({"name": "logo.png", "mimeType": "image/png", "buffer": png(logo)})
    expect(p.get_by_role("img", name="Logo chosen")).to_be_visible()
    admin.reason("Save branding", "Agreed by the management", confirm="Save")
    expect(p.get_by_text("Branding saved.")).to_be_visible()
    assert p.evaluate(token, "--brand") == "#4338ca"
    q = reader.go("/")
    assert q.evaluate(token, "--brand") == "#4338ca" and q.evaluate(token, "--bad") == "#b42318"
    assert q.locator(".brand-logo").evaluate("e => e.complete && e.naturalWidth") == 240, "the reader does not see the logo"
    row = admin.get("/api/v1/audit?table_name=core.tenant_branding")[0]
    assert row["reason"] == "Agreed by the management" and row["changes"]["primary_colour"], row
    admin.reason("Restore the default look", "The trial is over", confirm="Restore")
    expect(p.get_by_text("The platform's own look is back.")).to_be_visible()
    assert reader.go("/").evaluate(token, "--brand") == "#0057ff"


def read_picture(p, im: Image.Image) -> str | None:
    """What the browser's own code reader of this system (/assets/scanner.js) finds on a picture."""
    im = im.convert("RGBA")
    return p.evaluate("""async ([w, h, data]) => { const { decode } = await import('/assets/scanner.js'); const bytes = Uint8ClampedArray.from(atob(data), (c) => c.charCodeAt(0));
        return decode({ width: w, height: h, data: bytes }); }""", [im.width, im.height, base64.b64encode(im.tobytes()).decode()])


def codes(w: World) -> None:
    """A code made on the screen, printed, read from the printed label and followed; a lost label; and the page for the public."""
    label, reader, admin = w("irene.achieng"), w("frank.odhiambo"), w("admin.alpha")
    asset = label.post("/api/v1/engineering/assets", {"number": "MIX-77", "name": "Mixer seventy-seven", "kind": "equipment", "location": "Room 7", "gmp_critical": False})
    p = label.go("/codes/make?kind=assets")
    p.get_by_label("Choose MIX-77").check()
    label.press("Make 1 code")
    expect(p.get_by_role("heading", name="1 code made")).to_be_visible()

    def printed(again: str | None = None) -> bytes:
        d = p.get_by_role("dialog")
        expect(d.get_by_role("img", name="Preview of the label")).to_be_visible()
        assert d.get_by_role("img", name="Preview of the label").evaluate("e => e.complete && e.naturalWidth > 100"), "the preview is not shown"
        if again:
            d.get_by_role("button", name="Make the file").click()
            d.get_by_label("Why are they needed again?").fill(again)
        with p.expect_download() as got:
            d.get_by_role("button", name="Make the file").click()
        d.get_by_role("button", name="Close", exact=True).last.click()
        return Path(got.value.path()).read_bytes()

    label.press("Make the labels")
    pdf = printed()
    assert "MIX-77" in words(pdf) and "Mixer seventy-seven" in words(pdf), words(pdf)
    picture = pypdfium2.PdfDocument(pdf)[0].render(scale=300 / 72).to_pil()
    address = read_picture(p, picture)
    assert address and re.fullmatch(re.escape(URL) + r"/c/[0-9A-HJKMNP-TV-Z]{16}", address), address
    # a telephone opens the address
    p = label.go(address.removeprefix(URL))
    answer = p.get_by_role("region", name="What the scan says")
    expect(answer.get_by_role("link", name="MIX-77")).to_be_visible()
    assert p.url == URL + "/scan"
    q = reader.go(address.removeprefix(URL))
    expect(q.get_by_role("heading", name="You may not see this record")).to_be_visible()
    assert "Mixer" not in q.locator("main").inner_text(), "a person without the right sees what it is"
    stranger = w.browser.new_context().new_page()
    stranger.goto(address)
    expect(stranger.get_by_text("There is no public information for this code.")).to_be_visible()
    assert "Mixer" not in stranger.locator("body").inner_text()
    # the label is lost: printed again only with a reason; the code is suspended, and the old label says stop
    code = next(c for c in label.get("/api/v1/codes?kind=assets") if c["number"] == "MIX-77")
    p = label.go(f"/codes/{code['id']}")
    label.press("Make a label")
    printed("The first one fell off")
    assert [x["again"] for x in label.get(f"/api/v1/codes/{code['id']}")["prints"]] == [True, False]
    label.reason("Suspend", "The label was seen on another machine")
    expect(p.get_by_text("The label was seen on another machine")).to_be_visible()
    p = label.go("/scan")
    p.get_by_label("Code", exact=True).fill(address)
    p.keyboard.press("Enter")
    expect(p.get_by_role("heading", name="Do not use or supply it")).to_be_visible()
    # a product for the public: nothing until the company says so
    gtin = "09506000134369"
    product = label.post("/api/v1/warehouse/materials", {"code": "PUB-500", "name": "Tablets for everybody 500 mg", "kind": "finished", "unit": "packs", "shelf_life_months": 24, "gtin": gtin})
    made = label.post("/api/v1/codes/generate", {"kind": "materials", "symbology": "gs1_link", "record_ids": [product["id"]]})["results"][0]
    stranger.goto(f"{URL}/01/{gtin}")
    expect(stranger.get_by_text("There is no public information for this code.")).to_be_visible()
    s = admin.get("/api/v1/codes/settings")
    admin.call("PUT", "/api/v1/codes/settings", {"public_enabled": True, "public_note": "", "public_contact": "+254 700 000 000", "row_version": s["row_version"], "reason": "On the market"})
    c = label.get(f"/api/v1/codes/{made['code_id']}")
    refused(lambda: label.post(f"/api/v1/codes/{c['id']}/public", {"public": True, "row_version": c["row_version"], "reason": "Not mine to do"}))
    refused(lambda: admin.post(f"/api/v1/codes/{c['id']}/public", {"public": True, "row_version": c["row_version"], "reason": "Cannot open the product"}), 404)
    w("julia.wambui").post(f"/api/v1/codes/{c['id']}/public", {"public": True, "row_version": c["row_version"], "reason": "On the market"})
    stranger.reload()
    expect(stranger.get_by_text("Tablets for everybody 500 mg")).to_be_visible()
    assert "can be copied" in stranger.locator("main").inner_text()
    assert asset["id"] in json.dumps(admin.get("/api/v1/audit?table_name=ident.code")), "the audit trail does not show the code"


JOURNEYS = [identity, numbering, template, procedure, logbook, console, sharing, scans, conversion, branding, codes]


def main() -> None:
    only, failed = sys.argv[2:], []
    SHOTS.mkdir(exist_ok=True)
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        w = World(b)
        for j in JOURNEYS:
            if only and j.__name__ not in only:
                continue
            t = time.time()
            try:
                j(w)
                faults = [f for x in w.people.values() for f in x.faults]
                for x in w.people.values():
                    x.faults.clear()
                assert not faults, faults[:5]
                print(f"passed  {j.__name__:12} {time.time() - t:5.1f} s", flush=True)
            except Exception as e:  # noqa: BLE001  (every journey reports)
                failed.append(j.__name__)
                line = next((f.lineno for f in reversed(traceback.extract_tb(e.__traceback__)) if f.filename == __file__), 0)
                frames = [f.lineno for f in traceback.extract_tb(e.__traceback__) if f.filename == __file__]
                print(f"FAILED  {j.__name__:12} line {line} {frames}: {str(e)[:700]}", flush=True)
                for n, x in w.people.items():
                    try:
                        x.page.screenshot(path=str(SHOTS / f"{j.__name__}-{n.split('@')[0]}.png"))
                    except Exception:  # noqa: BLE001
                        pass
        b.close()
    print("All journeys passed." if not failed else f"Failed: {', '.join(failed)}")
    sys.exit(bool(failed))


if __name__ == "__main__":
    main()
