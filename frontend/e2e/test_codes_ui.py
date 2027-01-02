"""Browser test of codes and labels: scanning by reader, by typing and through the browser's camera (a film of real symbols);
what a scan may claim; scans without a connection; making codes for hundreds of records; printing and printing again; the life
of a code; templates; and the page for people without an account. Against an in-memory stand-in API."""

from __future__ import annotations

import base64
import json
import re
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import settled  # noqa: F401  (reads wait until the page is at rest)
from PIL import Image
from playwright.sync_api import Route, sync_playwright

sys.path.insert(0, str(Path(__file__).parent))
from test_foundation_ui import DIST  # noqa: E402
from test_supply_ui import A11Y  # noqa: E402

BASE = "https://ardva.test"  # a browser gives the camera only to a secure page
FIX = Path(__file__).parent / "fixtures"
results: list[tuple[str, bool, str]] = []
CODE = "11111111-1111-4111-8111-111111111111"
NEW = "22222222-2222-4222-8222-222222222222"
TOKEN = "7K3MW9PQ2XTR5HJD"
PACK = "(01)09506000134352(17)281231(10)LOT7(21)ABC123"
USERS = {"label": ("u1", "Label One", ["code.read", "code.generate", "asset.manage", "eng.read", "stock.read"]),
         "chief": ("u2", "Chief One", ["code.read", "code.generate", "code.control", "code.settings", "eng.read", "stock.read"]),
         "worker": ("u3", "Worker One", ["eng.read", "maintenance.request"])}
FIELDS = [{"code": "name", "label": "Name", "changes": False}, {"code": "serial_no", "label": "Serial number", "changes": False}, {"code": "area", "label": "Area", "changes": True}]
KINDS = [{"code": "assets", "label": "Equipment", "plural": "Equipment", "fields": FIELDS, "usual": ["name", "serial_no"], "symbologies": ["qr", "code128"], "public": False},
         {"code": "lots", "label": "Lot", "plural": "Lots", "fields": FIELDS[:1], "usual": ["name"], "symbologies": ["qr", "gs1_datamatrix", "gs1_128", "code128"], "public": True}]
SYMBOLS = [{"code": c, "label": n, "linear": b, "gs1": g} for c, n, b, g in (("qr", "QR code", False, False), ("gs1_datamatrix", "GS1 DataMatrix", False, True), ("gs1_128", "GS1-128", True, True), ("code128", "Code 128", True, False))]
MANY = [{"id": f"00000000-0000-4000-8000-{i:012d}", "number": f"EQ-{i:03d}", "title": f"Pump {i} (demo)", "status": "active", "gtin": None, "batch": None, "expiry_date": None, "codes": []} for i in range(1, 251)]


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))


def film(path: Path, picture: Path) -> Path:
    """A camera's view of a printed code, as the film Chromium plays instead of a camera (Y4M: grey, with neutral colour)."""
    w, h = 1280, 720
    code = Image.open(picture).convert("L")
    k = min(1100 / code.width, 420 / code.height)  # as large as a person would hold it
    code = code.resize((round(code.width * k), round(code.height * k)), Image.Resampling.BICUBIC).rotate(3, expand=True, fillcolor=255, resample=Image.Resampling.BICUBIC)
    view = Image.new("L", (w, h), 150)
    view.paste(code, ((w - code.width) // 2, (h - code.height) // 2))
    frame = b"FRAME\n" + view.tobytes() + b"\x80" * (w * h // 2)
    path.write_bytes(f"YUV4MPEG2 W{w} H{h} F10:1 Ip A1:1 C420\n".encode() + frame * 5)
    return path


def answer(outcome, records=(), **more):
    return {"outcome": outcome, "text": "", "read": {"kind": "plain", "parts": [], "number": None}, "findings": [], "records": list(records), "pack": None, "code": None, "earlier": None,
            "scanned_at": "2027-01-01T08:00:00Z", "note": "A code can be copied: this says what the records hold, not that the item is authentic.", **more}


ASSET = {"kind": "assets", "kind_label": "Equipment", "id": "a1", "number": "FBD-01", "title": "Fluid bed dryer (demo)", "status": "in_use", "facts": [{"label": "Area", "value": "Granulation"}], "findings": [],
         "actions": [{"label": "Report a breakdown", "to": "/modules/engineering/work_orders?new=1&p_asset_number=FBD-01"}]}
LOT = {"kind": "lots", "kind_label": "Lot", "id": "l7", "number": "LOT-2026-00007", "title": "Tablets 500 mg (demo)", "status": "released", "facts": [{"label": "Batch", "value": "LOT7"}], "findings": [], "actions": []}


class Api:
    def __init__(self):
        self.user = "label"
        self.signed_in = True
        self.offline = False
        self.calls: list[tuple[str, dict]] = []
        self.unknown: list[str] = []
        self.missing_header: list[str] = []
        self.have: set[str] = set()
        self.printed = False
        self.code = {"id": CODE, "kind": "assets", "record_id": "a1", "symbology": "qr", "content": f"https://ardva.example/c/{TOKEN}", "number": "FBD-01", "title": "Fluid bed dryer (demo)", "status": "active",
                     "status_reason": None, "status_at": "2027-01-01T08:00:00Z", "status_by_name": None, "public": False, "created_at": "2027-01-01T08:00:00Z", "created_by_name": "Label One", "row_version": 1, "labels": 0,
                     "last_printed": None, "scans": 1, "last_scan": "2027-01-01T09:00:00Z", "symbology_name": "QR code", "symbol": {"modules": [29, 29], "least_module_mm": .33, "least_width_mm": 12.2, "quiet_zone": 4},
                     "out_of_date": None, "replaced_by": None, "prints": [], "scans_": []}
        self.templates: list[dict] = []
        self.setting = {"public_enabled": False, "public_note": "", "public_contact": "", "row_version": 0, "updated_at": None, "updated_by_name": None}

    def scan(self, text: str) -> dict:
        if TOKEN in text or text.upper() == "FBD-01":
            return answer("attention", [ASSET], findings=[{"level": "attention", "code": "calibration", "text": "The calibration is due on 5 January 2027."}], code={"id": CODE, "status": "active", "symbology": "qr"} if TOKEN in text else None)
        if "09506000134352" in text:
            parts = [{"ai": "01", "name": "GTIN", "value": "09506000134352"}, {"ai": "10", "name": "Batch or lot", "value": "LOT7"}]
            return answer("stop", [LOT], findings=[{"level": "stop", "code": "recalled", "text": "Do not supply: this batch is recalled (RCL-2026-0001)."}], read={"kind": "gs1", "parts": parts, "number": None})
        return answer("unknown", text=text)

    def handle(self, route: Route):
        req = route.request
        url = urlparse(req.url)
        path, method, q = url.path, req.method, parse_qs(url.query)
        body = json.loads(req.post_data) if req.post_data else {}
        uid, name, perms = USERS[self.user]
        if self.offline:
            return route.abort("internetdisconnected")

        def reply(status, data=None):
            route.fulfill(status=status, content_type="application/json", body="" if data is None else json.dumps(data))

        if method != "GET":
            self.calls.append((path, body))
            if req.headers.get("x-ardva-client") != "web":
                self.missing_header.append(path)
        if path == "/api/v1/auth/me":
            if not self.signed_in:
                return reply(401, {"error": {"code": "not_signed_in", "message": "Sign in."}})
            return reply(200, {"stage": "done", "user": {"id": uid, "username": self.user, "full_name": name}, "permissions": perms, "session_idle_minutes": 15, "signature_needs_code": False,
                               "tenant": {"id": "t1", "code": "ALPHA", "name": "Demo Company Alpha", "hosting": "cloud", "industry": "pharma", "time_zone": "Africa/Nairobi", "is_demo": True},
                               "modules": [{"code": "warehouse", "name": "Warehouse", "sort": 3}, {"code": "engineering", "name": "Engineering", "sort": 4}]})
        if path == "/api/v1/tasks":
            return reply(200, {"total": 0})
        if path == "/api/v1/public/code":
            return reply(200, {"known": True, "state": "recalled", "company": "Demo Company Alpha", "message": "This batch is recalled. Do not use it; take it back to where you got it.", "rows": [{"label": "Batch", "value": "LOT7"}, {"label": "Expiry date", "value": "2028-12-31"}],
                               "contact": "+255 700 000 000", "company_note": "", "note": "A code can be copied: this page does not prove that the pack is genuine."})
        base = "/api/v1/codes"
        rest = path.removeprefix(base).strip("/").split("/")
        if not path.startswith(base):
            self.unknown.append(f"{method} {path}") if method != "GET" else None
            return reply(200, [])
        may = {a: f"code.{a}" in perms for a in ("read", "generate", "control", "settings")}
        match rest:
            case ["scan"]:
                return reply(200, self.scan(body["code"]))
            case ["catalogue"]:
                return reply(200, {"kinds": KINDS, "symbologies": SYMBOLS, "layout": {"width": 100, "height": 50, "dpi": 203, "show_company": True, "show_logo": False}, "dpi": [203, 300, 600],
                                   "public_url": "https://ardva.example", "generate_at_once": 100, "labels_at_once": 250, "can": may})
            case ["overview"]:
                return reply(200, {"counts": {"active": 1200, "never_printed": 3, "labels_30": 40, "again_30": 2, "scans_30": 12, "stops_30": 1, "unknown_30": 1, "public_30": 0},
                                   "coverage": [{"kind": "assets", "label": "Equipment", "records": 250, "with_code": 100}],
                                   "days": [{"day": f"2026-12-{d:02d}", "ok": d % 4, "attention": 1 if d % 7 == 0 else 0, "stop": 1 if d == 20 else 0, "other": 0} for d in range(1, 31)], "stops": []})
            case ["candidates"]:
                return reply(200, [m for m in MANY if m["id"] not in self.have])
            case ["generate"]:
                out = []
                for i in body["record_ids"]:
                    m = next(x for x in MANY if x["id"] == i)
                    bad = m["number"] == "EQ-007"
                    if not bad:
                        self.have.add(i)
                    out.append({"record_id": i, "number": m["number"], "title": m["title"], "result": "refused" if bad else "made", **({"message": "Retired equipment gets no code."} if bad else {"code_id": i})})
                return reply(201, {"results": out})
            case ["preview"]:
                return route.fulfill(status=200, content_type="image/png", body=(FIX / "code_qr.png").read_bytes())
            case ["labels"]:
                if self.printed and not body.get("reason"):
                    return reply(422, {"error": {"code": "reason_required", "message": "A label of this code was made before. Say why it is needed again."}})
                self.printed = True
                return route.fulfill(status=200, content_type="application/pdf", headers={"Content-Disposition": 'attachment; filename="labels.pdf"'}, body=b"%PDF-1.7 label")
            case ["prints"] | ["scans"]:
                return reply(200, [])
            case ["templates"]:
                if method == "POST":
                    self.templates.append({**{k: v for k, v in body.items() if k != "reason"}, "id": NEW, "row_version": 1})
                    return reply(201, self.templates[-1])
                return reply(200, self.templates)
            case ["settings"]:
                if method == "PUT":
                    self.setting = {**self.setting, **{k: body[k] for k in ("public_enabled", "public_note", "public_contact")}, "row_version": self.setting["row_version"] + 1, "updated_at": "2027-01-01T08:00:00Z", "updated_by_name": name}
                return reply(200, self.setting)
            case [""]:
                return reply(200, [self.code] if q.get("record_id", ["a1"]) == ["a1"] else [])
            case [_, "image.png"]:
                return route.fulfill(status=200, content_type="image/png", body=(FIX / "code_qr.png").read_bytes())
            case [_, "status"]:
                self.code.update(status=body["status"], status_reason=body["reason"], status_by_name=name, row_version=self.code["row_version"] + 1)
                return reply(200, self.code)
            case [_, "replace"]:
                self.code.update(status="replaced", status_reason=body["reason"], status_by_name=name, replaced_by=NEW)
                return reply(200, {**self.code, "id": NEW})
            case [_]:
                return reply(200, {**self.code, "scans": []})
        self.unknown.append(f"{method} {path}")
        return reply(404, {"error": {"code": "not_found", "message": "no stand-in"}})


POLICY = re.search(r'Content-Security-Policy "([^"]+)"', (Path(__file__).parents[2] / "deploy/nginx/ardva.conf").read_text(encoding="utf-8"))[1]


def site(route: Route):
    """The pages under the rules of the real web server: the camera's reader and the preview must work with them."""
    file = DIST / urlparse(route.request.url).path.lstrip("/")
    here = file.is_file()
    kind = {".css": "text/css", ".js": "application/javascript"}.get(file.suffix, "text/html") if here else "text/html"
    route.fulfill(status=200, body=(file if here else DIST / "index.html").read_bytes(), headers={"Content-Type": kind, "Content-Security-Policy": POLICY, "Permissions-Policy": "camera=(self)"})


def open_page(p, api, viewport, errors, *args):
    browser = p.chromium.launch(args=list(args))
    context = browser.new_context(viewport=viewport, accept_downloads=True, permissions=["camera"] if args else [])
    page = context.new_page()
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: m.type == "error" and "Failed to load resource" not in m.text and errors.append(m.text))
    page.route(f"{BASE}/api/**", api.handle)
    page.route(f"{BASE}/**", lambda r: site(r) if "/api/" not in r.request.url else r.fallback())
    return browser, page


def run(viewport, label, shots: Path):
    api, errors = Api(), []
    with sync_playwright() as p:
        browser, page = open_page(p, api, viewport, errors)
        main, dlg = page.locator("main"), page.get_by_role("dialog")
        verdict = page.get_by_role("region", name="What the scan says")

        def as_user(u, where, heading):
            api.user = u
            page.goto(f"{BASE}{where}")
            page.get_by_role("heading", name=heading, level=1).first.wait_for()

        def looked_at(what):
            page.wait_for_load_state("networkidle")
            bad = page.evaluate(A11Y)
            check(f"{label}: {what} has names, headings and width in order", bad == [], "; ".join(bad[:4]))
            page.screenshot(path=str(shots / f"{label}-codes-{what.replace(' ', '-')}.png"), full_page=True)

        # ---- scanning with a reader or the keyboard
        as_user("worker", "/scan", "Scan a code")
        check(f"{label}: a reader can type at once", page.evaluate("() => document.activeElement?.tagName") == "INPUT")
        page.keyboard.type("fbd-01")
        page.keyboard.press("Enter")
        verdict.get_by_text("Take note before you use it").wait_for()
        check(f"{label}: what speaks against it is named", "calibration is due" in verdict.inner_text())
        check(f"{label}: it is never called genuine", not re.search(r"genuine|authentic", verdict.inner_text().replace("not that the item is authentic", "")) and "can be copied" in verdict.inner_text())
        looked_at("scan")
        page.keyboard.type("NOPE-1")
        page.keyboard.press("Enter")
        verdict.get_by_role("heading", name="No record has this number").wait_for()
        # the separator of GS1 comes as Ctrl and ]
        page.keyboard.type("010950600013435210LOT7")
        page.keyboard.press("Control+]")
        page.keyboard.type("21ABC")
        page.keyboard.press("Enter")
        verdict.get_by_role("heading", name="Do not use or supply it").wait_for()
        check(f"{label}: the separator of a reader reaches the server", api.calls[-1][1]["code"] == "010950600013435210LOT7\x1d21ABC", repr(api.calls[-1]))
        check(f"{label}: a recalled lot says stop", "recalled" in verdict.inner_text())
        looked_at("scan stop")
        # ---- no connection: nothing is claimed
        api.offline = True
        page.get_by_label("Code", exact=True).fill("FBD-01")
        page.keyboard.press("Enter")
        main.get_by_role("heading", name="Not checked").wait_for()
        check(f"{label}: without a connection nothing is claimed", verdict.count() == 0 and "Do not use the item because of this scan" in main.inner_text())
        looked_at("scan offline")
        api.offline = False
        page.get_by_role("button", name="Check them now").click()
        verdict.get_by_text("Take note before you use it").wait_for()
        check(f"{label}: waiting scans are checked and cleared", page.get_by_role("button", name="Check them now").count() == 0)
        # ---- the address in a code of our own
        page.goto(f"{BASE}/c/{TOKEN}")
        verdict.get_by_role("link", name="FBD-01").wait_for()
        check(f"{label}: the code leaves the address and the answer stays", page.url == f"{BASE}/scan" and api.calls[-1][1] == {"code": f"{BASE}/c/{TOKEN}", "method": "link"}, f"{page.url} {api.calls[-1]}")
        for old in ("warehouse", "engineering"):
            as_user("label", f"/modules/{old}/scan", "Scan a code")

        # ---- overview, register
        as_user("label", "/codes", "Codes and labels")
        main.get_by_text("100 of 250").wait_for()
        looked_at("overview")
        main.get_by_role("button", name="Show as table").click()
        check(f"{label}: the chart has a table", main.get_by_role("table", name="Scans by day").count() == 1)
        as_user("label", "/codes/register", "Register of codes")
        page.get_by_role("link", name="FBD-01").wait_for()
        looked_at("register")

        # ---- making hundreds, in parts, with an answer for each
        as_user("label", "/codes/make?kind=assets", "Make codes")
        page.get_by_role("button", name="Choose all 250").click()
        before = len(api.calls)
        page.get_by_role("button", name="Make 250 codes").click()
        page.get_by_role("heading", name="249 codes made").wait_for()
        parts = [len(b["record_ids"]) for pth, b in api.calls[before:] if pth.endswith("/generate")]
        check(f"{label}: 250 are made in parts of 100", parts == [100, 100, 50], str(parts))
        check(f"{label}: the refused one is named with its reason", "EQ-007" in main.inner_text() and "Retired equipment gets no code." in main.inner_text())
        with page.expect_download() as got:
            page.get_by_role("button", name="List of results").click()
        rows = Path(got.value.path()).read_text(encoding="utf-8-sig").splitlines()
        check(f"{label}: the list of results has every record", len(rows) == 251 and "EQ-007" in rows[7] and "refused" in rows[7], str(rows[:2]))
        looked_at("made")

        # ---- a label, and the same label again
        as_user("label", f"/codes/{CODE}", "FBD-01 QR code")
        check(f"{label}: without the right a code cannot be revoked", page.get_by_role("button", name="Revoke").count() == 0)
        page.get_by_role("button", name="Make a label").click()
        dlg.get_by_role("img", name="Preview of the label").wait_for()
        looked_at("print")
        with page.expect_download() as got:
            dlg.get_by_role("button", name="Make the file").click()
        check(f"{label}: the file has the name the server gave", got.value.suggested_filename == "labels.pdf", got.value.suggested_filename)
        dlg.get_by_text("Whether the printer printed it is not known here").wait_for()
        dlg.get_by_role("button", name="Close", exact=True).last.click()
        page.get_by_role("button", name="Make a label").click()
        dlg.get_by_role("img", name="Preview of the label").wait_for()
        dlg.get_by_role("button", name="Make the file").click()
        dlg.get_by_label("Why are they needed again?").fill("The first one was damaged")
        with page.expect_download():
            dlg.get_by_role("button", name="Make the file").click()
        check(f"{label}: made again only with a reason", api.calls[-1][1]["reason"] == "The first one was damaged", str(api.calls[-1]))

        # ---- the life of a code
        as_user("chief", f"/codes/{CODE}", "FBD-01 QR code")
        page.get_by_role("button", name="Suspend").click()
        dlg.get_by_label("Reason").fill("Labels lost in the corridor")
        dlg.get_by_role("button", name="Suspend").click()
        page.get_by_text("Labels lost in the corridor").wait_for()
        check(f"{label}: a suspended code gets no labels", page.get_by_role("button", name="Make a label").count() == 0)
        page.get_by_role("button", name="Replace").click()
        dlg.get_by_label("Reason").fill("Labels lost in the corridor")
        dlg.get_by_role("button", name="Replace").click()
        page.get_by_role("link", name="Open the code that replaced it").wait_for()
        looked_at("code")

        # ---- templates, public page
        as_user("chief", "/codes/templates", "Label templates")
        page.get_by_role("button", name="New template").click()
        dlg.get_by_label("Name", exact=True).first.fill("Asset plate")
        dlg.get_by_label("Reason").fill("First set-up")
        dlg.get_by_role("button", name="Save").click()
        page.get_by_role("button", name="Asset plate").wait_for()
        as_user("chief", "/codes/settings", "What the public sees")
        page.get_by_label("Answer people without an account").check()
        page.get_by_role("button", name="Save").click()
        dlg.get_by_label("Reason").fill("The labels are on the market")
        dlg.get_by_role("button", name="Save").last.click() if dlg.get_by_role("button", name="Save").count() else dlg.get_by_role("button", name="Confirm").click()
        page.get_by_text("Saved.").wait_for()
        check(f"{label}: the public page is switched on with a reason", api.calls[-1][1]["public_enabled"] is True and api.calls[-1][1]["reason"] == "The labels are on the market", str(api.calls[-1]))
        looked_at("settings")

        # ---- without an account
        api.signed_in = False
        page.goto(f"{BASE}/01/09506000134352/10/LOT7")
        page.get_by_text("This batch is recalled.").wait_for()
        text = page.locator("main").inner_text()
        check(f"{label}: the public page warns and proves nothing", "does not prove that the pack is genuine" in text and "LOT7" in text)
        looked_at("public")
        page.get_by_role("button", name="Sign in to see the record").click()
        page.get_by_label("Password").wait_for()
        check(f"{label}: every state-changing request carried X-Ardva-Client", api.missing_header == [], str(api.missing_header))
        check(f"{label}: the pages ask for nothing unknown", api.unknown == [], str(api.unknown))
        check(f"{label}: no script errors", errors == [], "; ".join(errors[:3]))
        browser.close()


def camera(viewport, shots: Path):
    """The camera for real, as far as a browser without one can: Chromium plays a film of a printed code, and our reader reads it."""
    wanted = {"qr": f"https://ardva.example/c/{TOKEN}", "gs1_datamatrix": "0109506000134352172812311" + "0LOT7\x1d21ABC123", "gs1_128": "01095060001343521728123110LOT-2026-00007"}
    for kind, text in wanted.items():
        api, errors = Api(), []
        clip = film(shots / f"camera-{kind}.y4m", FIX / f"code_{kind}.png")
        with sync_playwright() as p:
            browser, page = open_page(p, api, viewport, errors, "--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream", f"--use-file-for-fake-video-capture={clip.resolve()}")
            page.goto(f"{BASE}/scan")
            page.get_by_role("button", name="Use the camera").click()
            page.get_by_role("region", name="What the scan says").wait_for(timeout=20000)
            path, body = api.calls[0]
            got = re.sub(r"^\](d2|C1|Q1)", "", body["code"]).lstrip("\x1d")
            check(f"camera: {kind} is read through the browser", got == text and body["method"] == "camera", repr(body))
            check(f"camera: {kind} is asked about once", len(api.calls) == 1, str(len(api.calls)))
            page.screenshot(path=str(shots / f"camera-{kind}.png"), full_page=True)
            box = page.get_by_role("region", name="What the scan says").bounding_box()
            check(f"camera: {kind}: the answer is on the screen without scrolling", box["y"] < 600, str(box))
            page.get_by_role("button", name="Scan the next one").click()
            page.get_by_role("button", name="Close the camera").click()
            check(f"camera: {kind}: no script errors", errors == [], "; ".join(errors[:3]))
            browser.close()
        clip.unlink()


def whole_labels(viewport):
    """Two printed labels that the library alone never reads: a QR code with something like a fourth corner mark in its data, and a
    DataMatrix that stands beside the words, not in the middle."""
    wanted = {"qr": "https://ardva.example/c/JEST9RDJ9WB6GZV7", "gs1_datamatrix": "01095060001343521728123110LOT7542"}
    with sync_playwright() as p:
        browser, page = open_page(p, Api(), viewport, [])
        page.goto(f"{BASE}/scan")
        for kind, text in wanted.items():
            im = Image.open(FIX / f"label_{kind}.png").convert("RGBA")
            got = page.evaluate("""async ([w, h, data]) => { const { decode } = await import('/assets/scanner.js');
                return decode({ width: w, height: h, data: Uint8ClampedArray.from(atob(data), (c) => c.charCodeAt(0)) }); }""", [im.width, im.height, base64.b64encode(im.tobytes()).decode()])
            check(f"camera: the {kind} on a whole label is read", re.sub(r"^\](d2|C1|Q1)", "", got or "").lstrip("\x1d") == text, repr(got))
        browser.close()


if __name__ == "__main__":
    shots = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("e2e/screens")
    shots.mkdir(parents=True, exist_ok=True)
    for name, work in (("desktop", lambda: run({"width": 1366, "height": 860}, "desktop", shots)), ("phone", lambda: run({"width": 390, "height": 844}, "phone", shots)), ("camera", lambda: (camera({"width": 1366, "height": 860}, shots), whole_labels({"width": 1366, "height": 860})))):
        if name not in (sys.argv[2:] or [name]):  # a part alone: desktop, phone or camera
            continue
        try:
            work()
        except Exception as exc:
            check(f"{name}: run finished", False, repr(exc)[:600])
    for name, ok, detail in results:
        print(("PASS " if ok else "FAIL ") + name + ("" if ok else f" :: {detail}"))
    failed = sum(1 for _, ok, _ in results if not ok)
    print(f"RESULT {len(results) - failed} passed, {failed} failed")
    sys.exit(1 if failed else 0)
