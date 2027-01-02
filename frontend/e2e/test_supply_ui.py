"""Browser test of the warehouse's second part: the overview and where its figures lead; the stock register; a requisition
from request to issue, approved by a second person; a sales order without prices for people who may not see them; tracing;
reports with forecasts marked as such; scanning; and the rules. Against an in-memory stand-in API."""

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
    "asker": ("u1", "Asker One", ["stock.read", "requisition.create"]),
    "store": ("u2", "Store One", ["stock.read", "stock.move", "stock.receive", "requisition.approve", "dispatch.manage"]),
    "boss": ("u3", "Boss One", ["stock.read", "trade.read", "sales.approve", "sales.manage", "supply.settings", "location.manage", "material.manage"]),
}
COUNTS = {"to_inspect": 1, "requisitions_waiting": 2, "requisitions_open": 1, "purchase_requests": 0, "purchase_waiting": 0, "purchase_open": 3,
          "purchase_late": 1, "customers_waiting": 0, "sales_waiting": 1, "sales_open": 2, "sales_late": 1, "dispatches_open": 1, "in_transit": 1,
          "invoices_open": 1, "invoices_late": 0, "count_differences": 0, "to_witness": 0, "low_stock": 1, "materials": 2, "quarantine": 4, "lots": 9,
          "expired": 1, "expiring": 2, "retest": 0, "rejected": 1, "excursions": 0}
LOT = {"id": "l1", "number": "LOT-2026-00001", "material_code": "PARA-API", "material_name": "Paracetamol (demo)", "material_kind": "active_substance", "unit": "kg",
       "supplier_name": "Supplier One (demo)", "supplier_lot": "S-77", "receipt_id": "g1", "receipt_number": "GRN-2026-0001", "parent_lot_id": None, "return_number": None,
       "status": "released", "balance": "60.000", "location": "A-01", "batch_number": None}
MADE = {**LOT, "id": "l2", "number": "LOT-2026-00002", "material_code": "PARA-500", "material_name": "Tablets 500 mg (demo)", "material_kind": "finished", "unit": "packs",
        "batch_number": "B2026-0001", "batch_id": "b1", "batch_status": "released", "receipt_id": None, "balance": "0.000"}


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))


def stock_row(code, name, level, **q):
    base = {"physical": 0, "available": 0, "reserved": 0, "quarantine": 0, "rejected": 0, "expired": 0, "issued_30": 0}
    return {"id": f"m-{code}", "code": code, "name": name, "kind": "active_substance" if code == "PARA-API" else "excipient", "category": None, "unit": "kg",
            "controlled": False, "level": level, "next_expiry": "2027-06-30", **{k: f"{v}.000" for k, v in {**base, **q}.items()}}


class Api:
    def __init__(self):
        self.user = "asker"
        self.calls: list[tuple[str, dict]] = []
        self.missing_header: list[str] = []
        self.unknown: list[str] = []
        self.req: dict | None = None
        self.held: list[dict] = []
        self.sigs: list[dict] = []
        self.rules = {"row_version": 1, "currency": None, "require_purchase_order": False, "require_requisition": False, "require_sales_order": False, "over_receipt_pct": "5.00"}

    def handle(self, route: Route):
        req = route.request
        url = urlparse(req.url)
        path, method, q = url.path, req.method, parse_qs(url.query)
        body = json.loads(req.post_data) if req.post_data else {}
        uid, name, perms = USERS[self.user]
        money = "trade.read" in perms

        def reply(status, data=None):
            route.fulfill(status=status, content_type="application/json", body="" if data is None else json.dumps(data))

        def error(status, code, message, field=None):
            reply(status, {"error": {"code": code, "message": message, "details": {"fields": {field: message}} if field else {}}})

        if method != "GET":
            self.calls.append((path, body))
            if req.headers.get("x-ardva-client") != "web":
                self.missing_header.append(path)
        if path == "/api/v1/auth/me":
            return reply(200, {"stage": "done", "user": {"id": uid, "username": self.user, "full_name": name},
                               "tenant": {"id": "t1", "code": "ALPHA", "name": "Demo Company Alpha", "hosting": "cloud", "industry": "pharma",
                                          "time_zone": "Africa/Nairobi", "is_demo": True},
                               "permissions": perms, "modules": [{"code": "quality", "name": "Quality management", "sort": 2}, {"code": "warehouse", "name": "Warehouse", "sort": 3},
                                                                 {"code": "production", "name": "Production and QC laboratory", "sort": 4}],
                               "session_idle_minutes": 15, "signature_needs_code": False})
        if path in ("/api/v1/people-directory", "/api/v1/departments", "/api/v1/quality/suppliers"):
            return reply(200, [])
        if path == "/api/v1/tasks":
            return reply(200, {"total": 0})
        base = "/api/v1/warehouse"
        if path == f"{base}/overview":
            out = {"counts": {k: v for k, v in COUNTS.items() if money or not k.startswith("invoices")}, "low_stock": [stock_row("LACT", "Lactose (demo)", "below_minimum") | {"reorder_level": "50.000"}],
                   "expiring": [{"_id": "l1", "lot": LOT["number"], "name": LOT["material_name"], "physical": "60.000", "unit": "kg", "expiry_date": "2026-01-01", "days_left": -20, "status": "released"}],
                   "months": [{"month": f"2026-{m:02d}", "receipts": m, "issues": 2 * m, "dispatches": 1} for m in range(1, 13)],
                   "set_up": {"locations": True, "currency": False, "levels": True}}
            return reply(200, out | ({"stock_value": {"value": "0", "unpriced": 9, "currency": None}} if money else {}))
        if path == f"{base}/stock":
            rows = [stock_row("PARA-API", "Paracetamol (demo)", None, physical=100, available=40, reserved=20, quarantine=30, rejected=10), stock_row("LACT", "Lactose (demo)", "below_minimum", physical=5, available=5)]
            return reply(200, [r | ({"stock_value": None, "unpriced": 1} if money else {}) for r in rows])
        if path == f"{base}/trace":
            ref = q["ref"][0].upper()
            if ref != "S-77":
                return reply(200, {"ref": ref, "found": False, "start": [], "lots": [], "uses": [], "batches": [], "shipments": [], "quality": [], "equipment": [], "samples": [], "left_out": [], "cut_short": False})
            return reply(200, {"ref": ref, "found": True, "start": ["l1"], "lots": [LOT, MADE], "batches": ["B2026-0001"], "cut_short": False,
                               "uses": [{"lot_id": "l1", "batch": "B2026-0001", "batch_id": "b1", "product": "Tablets 500 mg (demo)", "batch_status": "released"}],
                               "shipments": [{"dispatch_id": "d1", "dispatch_number": "DSP-2026-0001", "lot_id": "l2", "lot_number": MADE["number"], "customer_id": "c1", "customer": "City Pharmacy (demo)",
                                              "contact": None, "quantity": "40.000", "unit": "packs", "sales_order": "SO-2026-0001", "shipped_at": "2026-11-02T07:00:00Z", "delivered_on": "2026-11-03"}],
                               "quality": [{"kind": "deviations", "id": "q1", "number": "DEV-2026-0001", "title": "Damaged drum", "status": "open"}],
                               "equipment": [{"batch": "B2026-0001", "asset_id": "a1", "number": "FBD-01", "name": "Dryer (demo)", "used_for": "drying", "first_at": "2026-10-01T07:00:00Z", "last_at": "2026-10-01T09:00:00Z"}],
                               "samples": [], "left_out": ["tests"]})
        if path == f"{base}/reports":
            return reply(200, [{"code": "stock", "title": "Stock by lot", "basis": "current", "period": False}, {"code": "consumption", "title": "Consumption", "basis": "past", "period": True},
                               {"code": "reorder", "title": "What to reorder", "basis": "forecast", "period": False}])
        if path.startswith(f"{base}/reports/"):
            code = path.rsplit("/", 1)[1]
            rows = {"stock": [{"_kind": "lots", "_id": "l1", "lot": LOT["number"], "material": "PARA-API", "physical": "60.000", "expiry_date": "2027-06-30"}],
                    "consumption": [{"_kind": "materials", "_id": "m-PARA-API", "code": "PARA-API", "issued": "12.000"}],
                    "reorder": [{"_kind": "materials", "_id": "m-LACT", "code": "LACT", "advice": "order now", "suggested_quantity": "95.000"}]}[code]
            return reply(200, {"title": code.capitalize(), "basis": {"stock": "current", "consumption": "past", "reorder": "forecast"}[code], "rows": rows,
                               "basis_text": "An estimate from the use of the last 90 days, not a promise." if code == "reorder" else "Counted from the records.",
                               "date_from": q.get("date_from", ["2026-01-01"])[0] if code == "consumption" else None, "date_to": "2026-12-31" if code == "consumption" else None})
        if path == "/api/v1/codes/scan":  # all modules scan on one page; tests/test_codes_ui has the rest of it
            return reply(200, {"outcome": "stop", "text": body["code"], "read": {"kind": "gs1", "number": None, "parts": [{"ai": "01", "name": "GTIN", "value": "09506000134352"}]},
                               "findings": [{"level": "stop", "code": "decommissioned", "text": "Do not supply: the pack was decommissioned."}], "pack": None, "code": None, "earlier": None,
                               "records": [{"kind": "lots", "kind_label": "Lot", "id": "l2", "number": MADE["number"], "title": "", "status": "released", "facts": [], "findings": [], "actions": []}],
                               "scanned_at": "2027-01-01T08:00:00Z", "note": None})
        if path == f"{base}/settings":
            if method == "GET":
                return reply(200, self.rules)
            if body["currency"] != "TZS":
                return error(422, "bad_record", "Give the currency as three letters.", "currency")
            self.rules = {k: body[k] for k in self.rules} | {"row_version": self.rules["row_version"] + 1}
            return reply(200, self.rules)
        if path == f"{base}/lookups/materials":
            return reply(200, [{"id": "m-PARA-API", "value": "PARA-API", "label": "PARA-API Paracetamol (demo)"}, {"id": "m-LACT", "value": "LACT", "label": "LACT Lactose (demo)"}])
        if path.startswith(f"{base}/lookups/"):
            return reply(200, [])
        if path == f"{base}/orders/o1":
            line = {"id": "ol1", "material_code": "PARA-500", "material_name": "Tablets 500 mg (demo)", "quantity": "40.000", "unit": "packs", "dispatched": "0", "shipped": "0", "available": "15.000"}
            rec = {"id": "o1", "number": "SO-2026-0001", "row_version": 1, "status": "submitted", "customer_id": "c1", "customer_number": "CUS-2026-001", "customer_name": "City Pharmacy (demo)", "customer_ok": True,
                   "customer_ref": "PO 9", "quotation_number": None, "requested_on": "2027-01-15", "deliver_to": "Main road", "note": None, "created_by": "u9", "created_by_name": "Seller One",
                   "created_at": "2026-12-30T07:00:00Z", "overdue": False, "shipped": "0", "ordered": "40.000"}
            if money:
                line |= {"unit_price": "12.5000", "line_value": "500.00"}
                rec |= {"currency": "TZS", "order_value": "500.00"}
            return reply(200, {"record": rec, "children": {"lines": [line], "dispatches": []}, "capas": [], "signatures": []})
        if path == f"{base}/requisitions":
            if method == "GET":
                return reply(200, [self.req] if self.req else [])
            self.req = {"id": "r1", "number": "MRQ-2026-0001", "row_version": 1, "status": "requested", "purpose": body["purpose"], "batch_ref": body.get("batch_ref"), "needed_on": body["needed_on"],
                        "note": None, "requested_by": uid, "requested_by_name": name, "requested_at": "2026-12-31T07:00:00Z", "overdue": False, "materials": "PARA-API"}
            return reply(201, {"id": "r1", "number": "MRQ-2026-0001"})
        if path == f"{base}/requisitions/r1":
            took = sum(float(h["issued"]) for h in self.held)
            lines = [{"id": "rl1", "material_name": "Paracetamol (demo)", "material_code": "PARA-API", "quantity": "30.000", "unit": "kg", "issued": str(took), "returned": "0", "available": "40.000",
                      "reserved": str(sum(float(h["waiting"]) for h in self.held))}]
            return reply(200, {"record": self.req, "children": {"lines": lines, "reservations": self.held, "issued": []}, "capas": [], "signatures": self.sigs})
        if path.startswith(f"{base}/requisitions/r1/"):
            act = path.rsplit("/", 1)[1]
            if act == "approve":
                if body["signature"]["password"] != PW:
                    return error(401, "signature_failed", "The password or code is not correct. Nothing was signed.")
                self.req.update(status="approved", row_version=2)
                self.sigs.append({"id": "s1", "meaning": "approved", "signer_name": name, "signed_at": "2026-12-31T08:00:00Z", "reason": None})
            elif act == "reserve":
                self.held = [{"id": "h1", "lot_id": "l1", "lot_number": LOT["number"], "material_code": "PARA-API", "location": "A-01", "expiry_date": "2027-06-30", "quantity": "30.000", "unit": "kg",
                              "issued": "0", "waiting": "30.000", "usable": True, "released": False}]
            elif act == "issue":
                if float(body["quantity"]) > float(self.held[0]["waiting"]):
                    return error(409, "more_than_reserved", "Only 30 kg is reserved.", "quantity")
                self.held[0].update(issued=body["quantity"], waiting=str(float(self.held[0]["waiting"]) - float(body["quantity"])))
            return reply(200, {"row_version": self.req["row_version"]})
        if path.startswith(base) and method == "GET":
            return reply(200, [])
        self.unknown.append(f"{method} {path}")
        return error(404, "not_found", f"no stand-in for {method} {path}")


# Name and role of what can be used, one <h1>, and headings that skip no level: what a screen reader needs first.
A11Y = """() => {
  const bad = [], seen = (e) => e.getClientRects().length > 0;
  const name = (e) => (e.getAttribute('aria-label') || (e.getAttribute('aria-labelledby') || '').split(' ').map((i) => document.getElementById(i)?.textContent || '').join('')
    || (e.labels && [...e.labels].map((l) => l.textContent).join('')) || e.textContent || e.title || '').trim();
  for (const e of document.querySelectorAll('main a, main button, main input, main select, main textarea, main table')) if (seen(e) && !name(e)) bad.push('no name: ' + e.outerHTML.slice(0, 90));
  if (document.querySelectorAll('h1').length !== 1) bad.push('h1 count ' + document.querySelectorAll('h1').length);
  let last = 1; for (const h of document.querySelectorAll('main h1, main h2, main h3, main h4')) { if (!seen(h)) continue; const l = Number(h.tagName[1]); if (l > last + 1) bad.push('heading skips: ' + h.textContent); last = l; }
  const ids = [...document.querySelectorAll('[id]')].map((e) => e.id); for (const i of new Set(ids)) if (ids.indexOf(i) !== ids.lastIndexOf(i)) bad.push('id twice: ' + i);
  if (document.documentElement.scrollWidth > innerWidth + 1) bad.push('page wider than the screen: ' + document.documentElement.scrollWidth);
  return bad; }"""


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
        main = page.locator("main")

        def as_user(u, where, heading):
            api.user = u
            page.goto(f"{BASE}{where}")
            page.get_by_role("heading", name=heading, level=1).wait_for()

        def looked_at(what):
            page.wait_for_load_state("networkidle")
            bad = page.evaluate(A11Y)
            check(f"{label}: {what} has names, headings and width in order", bad == [], "; ".join(bad[:4]))
            page.screenshot(path=str(shots / f"{label}-supply-{what.replace(' ', '-')}.png"), full_page=True)

        def pick(scope, field, option):
            box = scope.get_by_label(field, exact=True)
            if box.evaluate("e => e.tagName") == "SELECT":
                return box.select_option(label=option)
            box.fill(option.split()[0])
            page.get_by_role("option", name=option).click()

        # ---- overview: figures by role, each leading to its records
        as_user("boss", "/modules/warehouse", "Warehouse overview")
        page.get_by_role("region", name="Stock", exact=True).wait_for()
        check(f"{label}: an unknown stock value is not shown as nothing", "not known" in main.inner_text())
        check(f"{label}: what is late says so", "1 overdue" in main.inner_text())
        check(f"{label}: the missing currency is pointed out", page.get_by_role("link", name="Choose the currency").count() == 1)
        looked_at("overview")
        as_user("asker", "/modules/warehouse", "Warehouse overview")
        page.get_by_role("region", name="Stock", exact=True).wait_for()
        seen = main.inner_text()
        check(f"{label}: no value, invoices or approvals of orders without the right", "Stock value" not in seen and "Invoices" not in seen and "Sales orders" not in seen, seen[:300])
        page.get_by_role("link", name="Lots in quarantine").click()
        page.wait_for_url("**/modules/warehouse/lots?status=quarantine")

        # ---- stock register
        as_user("asker", "/modules/warehouse/stock?level=low", "Stock register")
        page.get_by_role("link", name="LACT", exact=True).wait_for()
        check(f"{label}: the address filters the register", page.get_by_role("link", name="PARA-API", exact=True).count() == 0)
        page.get_by_label("Stock level").select_option("")
        page.get_by_role("link", name="PARA-API", exact=True).wait_for()
        check(f"{label}: no value column without the right", "Value" not in main.locator("table").inner_text())
        page.get_by_label("Search").fill("nothing like it")
        page.get_by_role("button", name="Clear filters").click()
        page.get_by_role("link", name="PARA-API", exact=True).wait_for()
        looked_at("stock register")

        # ---- a requisition: asked for, approved by someone else, reserved, issued
        as_user("asker", "/modules/warehouse/requisitions", "Material requisitions")
        page.get_by_role("button", name="Request material").first.click()
        dlg = page.get_by_role("dialog")
        dlg.get_by_label("For", exact=True).select_option("laboratory")
        check(f"{label}: the batch is asked only for production", dlg.get_by_label("Batch", exact=True).count() == 0)
        dlg.get_by_label("Needed on", exact=True).fill("2027-01-10")
        if dlg.get_by_label("Quantity", exact=True).count() == 0:
            dlg.get_by_role("button", name="Add a material").click()
        pick(dlg, "Material", "PARA-API Paracetamol (demo)")
        dlg.get_by_label("Quantity", exact=True).fill("30")
        page.screenshot(path=str(shots / f"{label}-supply-request.png"))
        dlg.get_by_role("button", name="Save").click()
        page.get_by_role("heading", name="MRQ-2026-0001").wait_for()
        sent = next(b for pth, b in api.calls if pth.endswith("/requisitions"))
        check(f"{label}: the material is sent by its record", sent["lines"] == [{"material_id": "m-PARA-API", "quantity": "30"}], str(sent))
        check(f"{label}: nobody approves their own request", page.get_by_role("button", name="Approve").count() == 0)
        as_user("store", "/warehouse/requisitions/r1", "MRQ-2026-0001")
        check(f"{label}: nothing is issued before approval", page.get_by_role("button", name="Reserve stock").count() == 0)
        page.get_by_role("button", name="Approve").click()
        for word in ("wrong", PW):
            dlg.get_by_label("Password").fill(word)
            dlg.get_by_role("button", name="Sign").click()
            if word == "wrong":
                dlg.get_by_text("Nothing was signed").wait_for()
        page.get_by_text("Approved. The warehouse can reserve and issue.").wait_for()
        page.get_by_role("button", name="Reserve stock").click()
        page.get_by_text("Reserved, first expiry first.").wait_for()
        page.get_by_role("button", name="Issue", exact=True).click()
        check(f"{label}: what is still to issue is filled in", dlg.get_by_label("Quantity", exact=True).input_value() == "30")
        dlg.get_by_label("Quantity", exact=True).fill("31")
        dlg.get_by_role("button", name="Save").click()
        dlg.get_by_text("Only 30 kg is reserved.").first.wait_for()
        dlg.get_by_label("Quantity", exact=True).fill("30")
        dlg.get_by_role("button", name="Save").click()
        page.get_by_text("Issued.", exact=True).wait_for()
        check(f"{label}: the reservation is named", api.calls[-1][1].get("child_id") == "h1", str(api.calls[-1]))
        looked_at("requisition")

        # ---- a sales order: prices only for those who may see them
        as_user("store", "/warehouse/orders/o1", "SO-2026-0001")
        page.get_by_text("Tablets 500 mg (demo)").first.wait_for()
        check(f"{label}: the store sees what to deliver but no price", "TZS" not in main.inner_text() and "500.00" not in main.inner_text())
        check(f"{label}: too little stock is marked", page.get_by_text("short", exact=True).count() == 1)
        check(f"{label}: nothing is dispatched before approval", page.get_by_role("button", name="Dispatch", exact=True).count() == 0)
        as_user("boss", "/warehouse/orders/o1", "SO-2026-0001")
        page.get_by_text("TZS 500.00").first.wait_for()
        check(f"{label}: another person may approve the order", page.get_by_role("button", name="Approve").count() == 1)
        looked_at("sales order")

        # ---- tracing
        as_user("asker", "/modules/warehouse/trace", "Traceability")
        page.get_by_label("Number").fill("s-77")
        page.get_by_role("button", name="Trace").click()
        page.get_by_role("heading", name="Shipped to customers").wait_for()
        text = main.inner_text()
        check(f"{label}: from a supplier lot to the customer", all(x in text for x in ("LOT-2026-00001", "B2026-0001", "LOT-2026-00002", "City Pharmacy (demo)", "DEV-2026-0001")), text[:400])
        flow = page.get_by_role("region", name="The way of the goods").inner_text()
        check(f"{label}: the way from supplier to customer", [x for x in ("Supplier One (demo)", "LOT-2026-00001", "B2026-0001", "LOT-2026-00002", "City Pharmacy (demo)") if x not in flow] == [], flow[:400])
        check(f"{label}: equipment is shown, and what is left out is said", page.get_by_role("link", name="FBD-01").count() == 1 and "may not read it: tests" in text)
        check(f"{label}: the address can be shared", "ref=s-77" in page.url, page.url)
        looked_at("trace")
        page.get_by_label("Number").fill("NOPE")
        page.get_by_role("button", name="Trace").click()
        page.get_by_text('Nothing is recorded under "NOPE"').wait_for()

        # ---- reports and forecasts
        as_user("boss", "/modules/warehouse/reports", "Reports and forecasts")
        page.get_by_role("link", name="LOT-2026-00001").wait_for()
        page.get_by_label("Report", exact=True).select_option("reorder")
        page.get_by_text("An estimate from the use of the last 90 days").wait_for()
        check(f"{label}: a forecast is marked as one", main.locator(".chip", has_text="forecast").count() == 1)
        check(f"{label}: the file is of the same report", page.get_by_role("link", name="Download for a spreadsheet").get_attribute("href") == "/api/v1/warehouse/reports/reorder?format=csv")
        looked_at("forecast")
        page.get_by_label("Report", exact=True).select_option("consumption")
        page.get_by_label("From", exact=True).fill("2026-06-01")
        page.wait_for_url("**from=2026-06-01**")
        check(f"{label}: the file covers the same period", "date_from=2026-06-01" in page.get_by_role("link", name="Download for a spreadsheet").get_attribute("href"))

        # ---- scanning
        as_user("store", "/modules/warehouse/scan", "Scan a code")
        check(f"{label}: a reader can type at once", page.evaluate("() => document.activeElement?.tagName") == "INPUT")
        page.keyboard.type("0109506000134352")
        page.keyboard.press("Enter")
        page.locator(".verdict-bad").wait_for()
        check(f"{label}: a pack not to be supplied is said so", "Do not supply" in page.locator(".verdict-bad").inner_text() and page.get_by_role("link", name="LOT-2026-00002").count() == 1)
        looked_at("scan")

        # ---- the rules
        as_user("store", "/modules/warehouse/procedures", "Procedures and settings")
        page.get_by_text("not chosen yet").wait_for()
        check(f"{label}: only some may change the rules", page.get_by_role("button", name="Change").count() == 0)
        as_user("boss", "/modules/warehouse/procedures", "Procedures and settings")
        page.get_by_role("button", name="Change").click()
        dlg.get_by_label("Currency", exact=True).fill("tz")
        check(f"{label}: a change needs its reason", dlg.get_by_role("button", name="Save").is_disabled())
        dlg.get_by_label("Reason", exact=True).fill("First set-up")
        dlg.get_by_role("button", name="Save").click()
        dlg.get_by_text("Give the currency as three letters.").first.wait_for()
        dlg.get_by_label("Currency", exact=True).fill("tzs")
        dlg.get_by_label("Material is issued only on an approved requisition or batch record").check()
        dlg.get_by_role("button", name="Save").click()
        page.get_by_text("Settings saved.").wait_for()
        check(f"{label}: the rules are sent with their reason", api.calls[-1][1].get("require_requisition") is True and api.calls[-1][1].get("reason") == "First set-up", str(api.calls[-1]))
        looked_at("settings")
        check(f"{label}: every state-changing request carried X-Ardva-Client", api.missing_header == [], str(api.missing_header))
        check(f"{label}: the pages ask for nothing unknown", api.unknown == [], str(api.unknown))
        check(f"{label}: no script errors", errors == [], "; ".join(errors[:3]))
        browser.close()


if __name__ == "__main__":
    shots = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("e2e/screens")
    shots.mkdir(parents=True, exist_ok=True)
    for vp, label in (({"width": 1366, "height": 860}, "desktop"), ({"width": 390, "height": 844}, "phone")):
        try:
            run(vp, label, shots)
        except Exception as exc:
            check(f"{label}: run finished", False, repr(exc)[:600])
    for name, ok, detail in results:
        print(("PASS " if ok else "FAIL ") + name + ("" if ok else f" :: {detail}"))
    failed = sum(1 for _, ok, _ in results if not ok)
    print(f"RESULT {len(results) - failed} passed, {failed} failed")
    sys.exit(1 if failed else 0)
