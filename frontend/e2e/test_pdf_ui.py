"""Browser test of reading and downloading PDFs, under the security policy that customers run: files with fonts that are
not inside them, scans, files that cannot be opened, zoom and narrow screens, long documents, the page shown while writing,
and downloads that succeed, fail or are clicked twice. Run after the build: python3 e2e/test_pdf_ui.py"""

from __future__ import annotations

import io
import sys
from pathlib import Path
from urllib.parse import quote

from PIL import Image, ImageDraw, features
from playwright.sync_api import Route, sync_playwright

sys.path.insert(0, str(Path(__file__).parent))
import settled  # noqa: E402,F401
from test_experience_ui import Api, CSP, small_pdf, version  # noqa: E402
from test_foundation_ui import BASE, DIST  # noqa: E402

results: list[tuple[str, bool, str]] = []
NAME = "Procédure 清洁.pdf"


def check(name, ok, detail=""):
    results.append((name, bool(ok), str(detail)))


def build(objs: list[bytes]) -> bytes:
    out, at = b"%PDF-1.5\n", []
    for n, o in enumerate(objs, 1):
        at.append(len(out))
        out += b"%d 0 obj\n" % n + o + b"\nendobj\n"
    xref = len(out)
    return out + b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + b"".join(b"%010d 00000 n \n" % a for a in at) + b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % (len(objs) + 1, xref)


def stream(head: bytes, data: bytes) -> bytes:
    return b"<< " + head + b" /Length %d >>\nstream\n" % len(data) + data + b"\nendstream"


def scan(kind: str) -> bytes:
    """One page that is only a picture: a black box in the middle, as a fax (G4) or JPEG 2000 scan."""
    w, h = 600, 840
    img = Image.new("L", (w, h), 255)
    ImageDraw.Draw(img).rectangle((200, 300, 400, 500), fill=0)
    f = io.BytesIO()
    if kind == "g4":
        img.convert("1").save(f, "TIFF", compression="group4", tiffinfo={278: h})
        tags = Image.open(f).tag_v2
        data = f.getvalue()[tags[273][0]:tags[273][0] + tags[279][0]]
        black = b"true" if tags[262] == 1 else b"false"
        head = b"/Type /XObject /Subtype /Image /Width 600 /Height 840 /BitsPerComponent 1 /ColorSpace /DeviceGray /Filter /CCITTFaxDecode /DecodeParms << /K -1 /Columns 600 /Rows 840 /BlackIs1 " + black + b" >>"
    else:
        img.save(f, "JPEG2000")
        data = f.getvalue()
        head = b"/Type /XObject /Subtype /Image /Width 600 /Height 840 /BitsPerComponent 8 /ColorSpace /DeviceGray /Filter /JPXDecode"
    return build([b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
                  b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 600 840] /Resources << /XObject << /I 5 0 R >> >> /Contents 4 0 R >>",
                  stream(b"", b"q 600 0 0 840 0 0 cm /I Do Q"), stream(head, data)])


def chinese() -> bytes:
    """Text in a font that is not in the file, coded with a character table the reader has to fetch."""
    return build([b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
                  b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 600 840] /Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
                  stream(b"", b"BT /F1 48 Tf 72 700 Td <D6D0CEC4> Tj ET"),
                  b"<< /Type /Font /Subtype /Type0 /BaseFont /STSong-Light /Encoding /GBK-EUC-H /DescendantFonts [6 0 R] >>",
                  b"<< /Type /Font /Subtype /CIDFontType0 /BaseFont /STSong-Light /CIDSystemInfo << /Registry (Adobe) /Ordering (GB1) /Supplement 2 >> /DW 1000 /FontDescriptor 7 0 R >>",
                  b"<< /Type /FontDescriptor /FontName /STSong-Light /Flags 6 /FontBBox [-25 -254 1000 880] /ItalicAngle 0 /Ascent 880 /Descent -120 /CapHeight 880 /StemV 93 >>"])


TEMPLATE = {"name": "SOP", "sections": [{"title": "Purpose", "kind": "text", "required": True, "guidance": "", "table": None}], "extra_sections": False, "edition_label": "Edition"}


class PdfApi(Api):
    def __init__(self):
        super().__init__()
        self.file: bytes | tuple[int, str] = small_pdf(3)
        self.print: tuple[int, str] | None = None
        self.versions = [version(2, "effective", "", file_id="f1", file_name=NAME, file_sha256="ab" * 32)]

    def handle(self, route: Route):
        path = route.request.url.split("ardva.test")[1].split("?")[0]

        def refuse(status, message):
            route.fulfill(status=status, json={"error": {"code": "refused", "message": message, "details": {}}})

        if path == "/api/v1/files/f1":
            self.asked.append(f"GET {path}?")
            if isinstance(self.file, tuple):
                return refuse(*self.file)
            return route.fulfill(status=200, content_type="application/pdf", body=self.file,
                                 headers={"Content-Disposition": f"attachment; filename=\"Proc_dure __.pdf\"; filename*=UTF-8''{quote(NAME)}"})
        if path.endswith("/pdf"):
            self.asked.append(f"GET {path}?")
            if self.print:
                return refuse(*self.print)
            return route.fulfill(status=200, content_type="application/pdf", body=small_pdf(1), headers={"Content-Disposition": 'attachment; filename="SOP-0001-v2-uncontrolled.pdf"'})
        if path.endswith("/preview"):
            return route.fulfill(status=200, content_type="application/pdf", body=small_pdf(2))
        return super().handle(route)


def serve(route: Route):
    """The built files with the headers of the web server; a file that is not there is not found, as on nginx."""
    path = route.request.url.split("ardva.test")[1].split("?")[0]
    file = DIST / path.lstrip("/")
    asset = path.startswith("/assets/")
    if asset and not file.is_file():
        return route.fulfill(status=404, body="")
    kind = "text/html" if not asset else {".css": "text/css", ".js": "application/javascript"}.get(file.suffix, "application/octet-stream")
    route.fulfill(status=200, body=(file if asset else DIST / "index.html").read_bytes(), headers={"Content-Type": kind, "Content-Security-Policy": CSP})


DARK = """(at) => { const c = document.querySelectorAll('.pdf-page canvas')[at]; if (!c || !c.width) return false;
  const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data; let n = 0;
  for (let i = 0; i < d.length; i += 4) if (d[i + 3] && d[i] < 100) n++; return n / (d.length / 4) > %s; }"""


def run(viewport, label, shots: Path):
    api = PdfApi()
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport=viewport, accept_downloads=True)
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: m.type == "error" and "Failed to load resource" not in m.text and errors.append(m.text))
        page.route(f"{BASE}/api/**", api.handle)
        page.route(f"{BASE}/**", lambda r: serve(r) if "/api/" not in r.request.url else r.fallback())

        def shows(at=0, share="0.0001"):
            try:
                page.wait_for_function(DARK % share, arg=at, timeout=8000)
                return True
            except Exception:
                return False

        def read(data):
            api.file = data
            page.goto(f"{BASE}/documents/d1")
            page.locator(".doc-state").wait_for()

        wide = lambda: page.locator(".pdf-page canvas").first.evaluate("c => c.getBoundingClientRect().width")  # noqa: E731

        # ---- what can be read
        read(small_pdf(3))
        check(f"{label}: a PDF whose font is not in the file is drawn", shows())
        room = page.locator(".pdf-pages").evaluate("e => e.clientWidth")
        check(f"{label}: at 100% the page fills the room", abs(wide() - min(room, 860)) < 2, (wide(), room))
        page.get_by_role("button", name="Larger").click()
        page.wait_for_function("w => document.querySelector('.pdf-page canvas').getBoundingClientRect().width > w * 1.1", arg=min(room, 860))
        check(f"{label}: larger is larger, and sharp again", shows())
        page.get_by_role("button", name="Smaller").click()
        if label == "desktop":
            page.set_viewport_size({"width": 700, "height": 860})
            page.wait_for_function("() => { const b = document.querySelector('.pdf-pages'), c = b.querySelector('canvas'); return c.getBoundingClientRect().width <= b.clientWidth + 1; }")
            check(f"{label}: the page follows a narrower window", shows())
            page.set_viewport_size(viewport)
        read(scan("g4"))
        check(f"{label}: a fax-coded scan is drawn", shows(share="0.03"))
        if features.check("jpg_2000"):
            read(scan("jpx"))
            check(f"{label}: a JPEG 2000 scan is drawn", shows(share="0.03"))
        read(chinese())
        try:
            page.wait_for_function("() => document.querySelector('.pdf-page .sr-only')?.textContent.includes('中文')", timeout=8000)
            ok = True
        except Exception:
            ok = False
        check(f"{label}: Chinese text in a font that is not in the file is read", ok)

        # ---- a long document
        read(small_pdf(60))
        page.get_by_text("Page 1 of 60").wait_for()
        for n in range(2, 32):
            page.get_by_role("button", name="Next page").click()
        page.get_by_text("Page 31 of 60").wait_for()
        page.wait_for_function("() => document.querySelectorAll('.pdf-page .sr-only')[30].textContent.includes('Controlled page 31')")
        offset = page.evaluate("() => document.querySelectorAll('.pdf-page')[30].getBoundingClientRect().top - document.querySelector('.doc-scroll').getBoundingClientRect().top")
        check(f"{label}: the page chosen is the page shown", abs(offset) < 40, offset)
        kept = page.evaluate("() => [...document.querySelectorAll('.pdf-page canvas')].filter((c) => c.width > 0 && c.width !== 300).length")
        check(f"{label}: pages far away are let go", 1 <= kept <= 10, kept)
        page.screenshot(path=str(shots / f"{label}-pdf-long.png"))

        # ---- what cannot be read says why
        read(b"this is not a PDF")
        check(f"{label}: a damaged file says so", "damaged" in page.locator(".doc-problem[role=alert]").inner_text())
        read((403, "You do not have access to this file."))
        page.get_by_text("You do not have access to this file.").wait_for()
        check(f"{label}: a refusal gives the server's reason", True)

        # ---- downloads
        read(small_pdf(1))
        prints = lambda: sum(a.startswith("GET /api/v1/document-versions/") and a.endswith("/pdf?") for a in api.asked)  # noqa: E731
        link = page.get_by_role("link", name="PDF", exact=True)
        with page.expect_download() as got:
            link.dblclick()
        check(f"{label}: the PDF is saved under its number", got.value.suggested_filename == "SOP-0001-v2-uncontrolled.pdf" and Path(got.value.path()).read_bytes() == small_pdf(1), got.value.suggested_filename)
        with page.expect_download() as got:
            page.get_by_role("link", name=NAME).first.click()
        check(f"{label}: an attached file keeps its name in any script", got.value.suggested_filename == NAME, got.value.suggested_filename)
        api.print = (409, "Only an issued copy of the effective version can be printed.")
        link.click()
        page.get_by_text("Only an issued copy of the effective version can be printed.").wait_for()
        check(f"{label}: a refused print says why and the page stays", page.url == f"{BASE}/documents/d1" and page.locator(".doc-state").is_visible())
        page.screenshot(path=str(shots / f"{label}-pdf-refused.png"))
        page.locator(".download-note").get_by_role("button", name="Close").click()
        check(f"{label}: the message can be closed", page.locator(".download-note").count() == 0)
        page.evaluate("""() => { const d = document.createElement('dialog'); d.innerHTML = '<a href="/api/v1/document-versions/v2/pdf">In a dialog</a>'; document.body.append(d); d.showModal(); }""")
        page.get_by_role("link", name="In a dialog").click()
        page.locator("dialog .download-note").get_by_role("button", name="Close").click()
        check(f"{label}: in a dialog the message can be read and closed too", page.locator(".download-note").count() == 0)
        page.evaluate("document.querySelector('body > dialog').remove()")
        api.print = None
        before = prints()
        page.evaluate("""() => { const a = [...document.querySelectorAll('a')].find((x) => x.pathname.endsWith('/pdf')); a.click(); a.click(); }""")
        page.wait_for_timeout(500)
        check(f"{label}: clicked twice, it is printed and recorded once", prints() == before + 1, prints() - before)

        # ---- the page while writing
        api.versions = [version(3, "draft", "", template=TEMPLATE, template_code="SOP", template_version=1, edition="001", editable=True,
                                content={"sections": [{"title": "Purpose", "text": "Clear the line"}]}, annexures=[])]
        page.goto(f"{BASE}/documents/d1/write")
        page.get_by_role("button", name="Show the page").click()
        page.get_by_text("Page 1 of 2").wait_for()
        check(f"{label}: the page is drawn while writing", shows())
        room = page.locator(".pdf-pages").evaluate("e => e.clientWidth")
        check(f"{label}: and is as wide as its box", abs(wide() - min(room, 860)) < 2, (wide(), room))
        first = wide()
        page.get_by_role("button", name="Larger").click()
        page.wait_for_function("w => document.querySelector('.pdf-page canvas').getBoundingClientRect().width > w * 1.1", arg=first)
        check(f"{label}: and can be made larger", True)
        page.screenshot(path=str(shots / f"{label}-pdf-preview.png"), full_page=True)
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
