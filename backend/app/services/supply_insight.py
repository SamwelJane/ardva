"""Warehouse figures, stock register, reports, traceability, reading codes, and lot labels. Nothing here changes a record.

A forecast is always named as one, with what it is worked out from; everything else is counted from the records."""

from __future__ import annotations

import datetime as dt
from typing import Any

from app.db.base import Db
from app.domain import gs1
from app.domain.errors import Invalid, NotFound
from app.domain.policy import Principal, can, require
from app.output.labels import lot_label

from .output import OutputService
from .supply_trade import TradeMixin

# Amounts, wherever they appear in an answer. Without trade.read they are left out.
MONEY = frozenset({"unit_price", "unit_cost", "stock_value", "order_value", "line_value", "list_price", "net", "tax", "total", "open_amount", "tax_pct", "currency", "unpriced"})

# code -> (title, query, basis, takes a period, needs trade.read)
REPORTS: dict[str, tuple[str, str, str, bool, bool]] = {
    "stock": ("Stock by lot", "report_stock", "current", False, False),
    "expiry": ("Expiry and retest dates", "report_expiry", "current", False, False),
    "slow": ("Stock without movement for 90 days", "report_slow", "current", False, False),
    "movements": ("Stock movements", "report_movements", "past", True, False),
    "consumption": ("Material use", "report_consumption", "past", True, False),
    "counts": ("Stock counts and differences", "report_counts", "past", True, False),
    "suppliers": ("Supplier deliveries", "report_suppliers", "past", True, False),
    "purchases": ("Purchase orders", "report_purchases", "past", True, False),
    "sales": ("Shipments and sales", "report_sales", "past", True, False),
    "reorder": ("What to reorder", "report_reorder", "forecast", False, False),
    "expiry_risk": ("Stock at risk of expiring", "report_expiry_risk", "forecast", False, False),
}
BASIS = {"current": "As the records stand now.", "past": "What was recorded in the period.",
         "forecast": "A forecast, not a record: it assumes that material keeps being used as in the last 90 days, first expiry first. Check it before acting on it."}
TRACE_LIMIT = 500


def without_money(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: without_money(v) for k, v in value.items() if k not in MONEY}
    return [without_money(v) for v in value] if isinstance(value, list) else value


def uuids(ids: Any) -> str:
    return "{" + ",".join(sorted(str(i) for i in ids)) + "}"


def texts(values: Any) -> str:
    return "{" + ",".join('"' + str(v).replace("\\", "\\\\").replace('"', '\\"') + '"' for v in sorted(values)) + "}"


def read_code(text: str) -> dict[str, str]:
    """What a scanned code says: a GS1 code with its parts, or a number. Brackets and the FNC1 separator are both understood."""
    r = gs1.read(text)
    if "01" not in r.parts or r.number:
        return {"number": text.strip().upper()}
    names = {"01": "gtin", "17": "expiry", "10": "batch", "21": "serial", "11": "made"}
    return {names[ai]: v for ai, v in r.parts.items() if ai in names}


class InsightMixin(TradeMixin):
    def _read(self, db: Db, p: Principal) -> bool:
        """Checks that the person may look; says whether amounts are included."""
        from .common import require_module

        require_module(db, self.MODULE)
        require(p, self.READ)
        return can(p, "trade.read")

    # ---- overview -----------------------------------------------------------------------------------------
    def overview(self, db: Db, p: Principal) -> dict:
        money = self._read(db, p)
        counts = db.must("supply_counts")
        if not money:
            counts = {k: v for k, v in counts.items() if not k.startswith("invoices_")}
        register = db.all("stock_register")
        low = [{k: r[k] for k in ("id", "code", "name", "unit", "available", "min_stock", "reorder_level", "level")} for r in register if r["level"] in ("below_minimum", "reorder")]
        counts["low_stock"] = len(low)
        counts["materials"] = sum(1 for r in register if r["active"])
        counts["lots"] = sum(int(r["lots"]) for r in register)
        out = {"counts": counts, "low_stock": low[:8], "expiring": db.all("report_expiry")[:8], "months": db.all("stock_months", tz=db.scalar("kpi_time_zone") or "UTC"),
               "set_up": {"locations": bool(db.all("choose_locations")), "currency": bool(self._setting(db)["currency"]),
                          "levels": any(r["reorder_level"] is not None for r in register)}}
        if money:
            out["stock_value"] = {"value": sum((r["stock_value"] or 0) for r in register), "unpriced": sum(int(r["unpriced"]) for r in register), "currency": self._setting(db)["currency"]}
        return out

    def stock(self, db: Db, p: Principal) -> list[dict]:
        rows = db.all("stock_register") if self._read(db, p) else without_money(db.all("stock_register"))
        return [r for r in rows if r["active"] or r["lots"]]

    # ---- reports --------------------------------------------------------------------------------------------
    def report(self, db: Db, p: Principal, code: str, date_from: dt.date | None, date_to: dt.date | None) -> dict:
        money = self._read(db, p)
        if code not in REPORTS:
            raise NotFound("There is no such report.")
        title, query, basis, period, _ = REPORTS[code]
        today = dt.date.today()
        first, last = date_from or today - dt.timedelta(days=90), date_to or today
        if period and first > last:
            raise Invalid("The first day is after the last day.", code="bad_period", details={"fields": {"date_from": "Not after the last day."}})
        rows = db.all(query, **({"date_from": first, "date_to": last} if period else {}))
        return {"code": code, "title": title, "basis": basis, "basis_text": BASIS[basis], "date_from": first if period else None, "date_to": last if period else None,
                "rows": rows if money else without_money(rows)}

    @staticmethod
    def report_list() -> list[dict]:
        return [{"code": k, "title": v[0], "basis": v[2], "period": v[3]} for k, v in REPORTS.items()]

    # ---- choices for the forms ---------------------------------------------------------------------------------
    CHOICES = {"materials": "choose_materials", "products": "choose_materials", "locations": "choose_locations", "customers": "choose_customers", "vendors": "choose_vendors",
               "points": "choose_points", "purchase_requests": "choose_purchase_requests", "documents": "choose_documents"}

    def lookups(self, db: Db, p: Principal, name: str) -> list[dict]:
        self._read(db, p)
        if name not in self.CHOICES:
            raise NotFound("There is no such list.")
        if name == "documents":
            if not db.scalar("module_enabled", code="documents"):
                return []
            return [{"value": d["value"], "label": d["label"]} for d in db.all("choose_documents") if can(p, "docs.read", d["department_id"])]
        rows = db.all(self.CHOICES[name])
        if name == "products":
            rows = [r for r in rows if r["kind"] == "finished"]
        return [{"id": r["id"], "value": r["value"], "label": r["label"]} for r in rows]

    # ---- traceability ----------------------------------------------------------------------------------------------
    def trace(self, db: Db, p: Principal, ref: str) -> dict:
        """Everything that hangs together with a lot, batch, supplier lot, delivery, dispatch or pack serial: what went in, what was made, who received it."""
        self._read(db, p)
        number = ref.strip().upper()
        if len(number) < 2:
            raise Invalid("Enter a lot, batch, supplier lot, delivery or dispatch number.", code="bad_record", details={"fields": {"ref": "Enter a number."}})
        lots: set[Any] = {r["id"] for r in db.all("trace_start", number=number)}
        start = set(lots)
        batches: set[str] = {number} if db.scalar("batch_status_by_number", number=number) else set()
        uses: dict[tuple, dict] = {}
        # Forward from the lots asked about: batches that used them, lots made by those, and so on.
        todo_lots, todo_batches = set(lots), set(batches)
        while (todo_lots or todo_batches) and len(lots) < TRACE_LIMIT:
            found = [u for u in db.all("trace_uses", ids=uuids(todo_lots), batches=texts([])) if u["batch"] not in batches]
            for u in found:
                todo_batches.add(u["batch"])
            batches |= todo_batches
            made = {r["id"] for r in db.all("trace_made", ids=uuids(todo_lots), batches=texts(todo_batches))} - lots
            lots |= made
            todo_lots, todo_batches = made, set()
        # Backward from every batch and lot asked about: the material that went into them.
        inputs = db.all("trace_lots", ids=uuids(start))
        back_batches = {r["batch_number"] for r in inputs if r["batch_number"]} | ({number} if number in batches else set())
        back = {r["parent_lot_id"] for r in inputs if r["parent_lot_id"]}
        seen: set[str] = set()
        while (back_batches - seen or back - lots) and len(lots) < TRACE_LIMIT:
            now = back_batches - seen
            seen |= now
            got = {u["lot_id"] for u in db.all("trace_uses", ids="{}", batches=texts(now))} if now else set()
            new = (got | back) - lots
            lots |= new
            rows = db.all("trace_lots", ids=uuids(new)) if new else []
            back = {r["parent_lot_id"] for r in rows if r["parent_lot_id"]}
            back_batches |= {r["batch_number"] for r in rows if r["batch_number"]}
        batches |= back_batches
        rows = db.all("trace_lots", ids=uuids(lots))
        for u in db.all("trace_uses", ids=uuids(lots), batches=texts(batches)):
            if u["batch"] in batches and u["lot_id"] in lots:
                uses[(u["lot_id"], u["batch"])] = u
        shipments = db.all("trace_shipments", ids=uuids(lots))
        quality = []
        if db.scalar("module_enabled", code="quality") and can(p, "quality.read") and rows:
            refs = {r["number"] for r in rows} | {r["supplier_lot"] for r in rows if r["supplier_lot"]} | batches
            quality = db.all("lot_quality_records", refs=texts(refs))
        # Equipment and tests belong to other modules: shown to who may read them, and it is said when they are left out.
        makes = bool(db.scalar("module_enabled", code="production")) and can(p, "production.read")
        sees = makes and bool(db.scalar("module_enabled", code="engineering")) and can(p, "eng.read")
        return {"ref": number, "found": bool(rows or batches), "start": sorted(str(i) for i in start), "lots": rows, "uses": list(uses.values()), "batches": sorted(batches),
                "shipments": shipments, "quality": quality, "equipment": db.all("trace_equipment", batches=texts(batches)) if sees and batches else [],
                "samples": db.all("trace_samples", refs=texts({r["number"] for r in rows} | batches)) if makes and (rows or batches) else [],
                "left_out": [name for name, ok in (("equipment", sees), ("tests", makes), ("quality records", can(p, "quality.read"))) if not ok], "cut_short": len(lots) >= TRACE_LIMIT}

    # ---- scanning -------------------------------------------------------------------------------------------------------
    def scan(self, db: Db, p: Principal, text: str) -> dict:
        self._read(db, p)
        parts = read_code(text)
        if "gtin" in parts:
            found = db.all("scan_pack", gtin=parts["gtin"], batch=parts.get("batch", "").upper())
            pack = self.verify(db, p, parts["gtin"], parts["serial"]) if parts.get("serial") else None  # type: ignore[attr-defined]
            return {"read": parts, "found": found, "pack": pack}
        if len(parts["number"]) < 2:
            raise Invalid("Scan or type a code.", code="bad_record", details={"fields": {"code": "Scan or type a code."}})
        return {"read": parts, "found": db.all("scan_number", number=parts["number"]) or db.all("scan_supplier_lot", number=parts["number"]), "pack": None}

    def label(self, db: Db, p: Principal, record_id: Any) -> tuple[str, bytes]:
        self._read(db, p)
        lot = self._record(db, "lots", record_id)
        layout = OutputService().layout(db)
        return f"{lot['number']}-label.pdf", lot_label(layout, lot, printed_by=p.username, printed_at=dt.datetime.now(dt.timezone.utc))

    # ---- settings, procedures ------------------------------------------------------------------------------------------------
    def settings(self, db: Db, p: Principal) -> dict:
        self._read(db, p)
        db.run("ensure_supply_setting")
        return db.must("supply_setting")

    def save_settings(self, db: Db, p: Principal, data: dict) -> dict:
        self._read(db, p)
        require(p, "supply.settings")
        db.run("ensure_supply_setting")
        reason = self._text(data, "reason", "The reason")
        return self._step(db, "update_supply_setting", reason, row_version=data["row_version"], currency=(data.get("currency") or "").strip().upper() or None,
                          **{k: data[k] for k in ("require_purchase_order", "require_requisition", "require_sales_order", "over_receipt_pct")})

    def procedures(self, db: Db, p: Principal) -> list[dict]:
        self._read(db, p)
        return self.documents(db, p)
