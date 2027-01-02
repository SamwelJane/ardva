"""Warehouse, materials and sales, first part.

  materials   material masters (unit, shelf life, controlled substance)
  lots        received into quarantine -> released (signed by QA, not the
              receiver; with the production module on, only on an approved
              QC sample of the lot) or rejected; blocked and unblocked with a
              signature. Issues, returns, transfers, destruction and counts
              are movements; the balance is their sum. Movements of controlled
              substances wait for a witness's signature.
  dispatches  customer orders picked first-expiry-first from released lots and
              shipped; the shipped lines say who received which lot.
  serials     a finished product with a GTIN gets one random serial number per
              pack of a lot (commissioned); packs are decommissioned with a
              reason; shipping takes one commissioned serial per pack, so the
              order says which packs went where. Anyone may check a GTIN and
              serial with warehouse read access. (No link to national
              verification systems yet.)

The second part (locations, receipts, requisitions, stocktakes, buying, selling, reports) is in supply_stores.py,
supply_trade.py and supply_insight.py; WarehouseService joins them, so there is one service and one address.
"""

from __future__ import annotations

import datetime as dt
import re
import secrets
import uuid
from decimal import Decimal
from typing import Any

from app.db.base import Db
from app.domain.errors import Conflict, Invalid, SegregationOfDuties
from app.domain.policy import Principal, can, require

from .common import require_module
from .supply_insight import InsightMixin, texts, without_money

CODE = re.compile(r"[A-Z0-9][A-Z0-9-]{1,29}")
SERIAL_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O or 1/I, which are misread on packs
SERIAL_LENGTH = 12  # 32^12 ≈ 1.2e18 possible numbers: guessing one is far below 1 in 10,000
MAX_COMMISSION = 50000


def gtin_ok(g: str) -> bool:
    """GS1 check digit: weights 3, 1, 3, ... over the first 13 digits."""
    if not re.fullmatch(r"[0-9]{14}", g or ""):
        return False
    total = sum(int(d) * (3 if i % 2 == 0 else 1) for i, d in enumerate(g[:13]))
    return (10 - total % 10) % 10 == int(g[13])


def new_serials(n: int) -> list[str]:
    out: set[str] = set()
    while len(out) < n:
        out.add("".join(secrets.choice(SERIAL_ALPHABET) for _ in range(SERIAL_LENGTH)))
    return sorted(out)


class WarehouseService(InsightMixin):
    MODULE = "warehouse"
    READ = "stock.read"
    KINDS = {
        "materials": ("stock.material", "get_material", "list_materials", "stock.material", "MAT-{SEQ:5}"),
        "lots": ("stock.lot", "get_lot", "list_lots", "stock.lot", "LOT-{YYYY}-{SEQ:5}"),
        "dispatches": ("stock.dispatch", "get_dispatch", "list_dispatches", "stock.dispatch", "DSP-{YYYY}-{SEQ:5}"),
        "locations": ("stock.location", "get_location", "list_locations", "stock.location", "LOC-{SEQ:4}"),  # the code is its number
        "receipts": ("stock.goods_receipt", "get_receipt", "list_receipts", "stock.receipt", "GRN-{YYYY}-{SEQ:5}"),
        "requisitions": ("stock.requisition", "get_requisition", "list_requisitions", "stock.requisition", "MRQ-{YYYY}-{SEQ:5}"),
        "stocktakes": ("stock.stocktake", "get_stocktake", "list_stocktakes", "stock.stocktake", "STK-{YYYY}-{SEQ:5}"),
        "purchase_requests": ("stock.purchase_request", "get_purchase_request", "list_purchase_requests", "stock.purchase_request", "PRQ-{YYYY}-{SEQ:5}"),
        "purchase_orders": ("stock.purchase_order", "get_purchase_order", "list_purchase_orders", "stock.purchase_order", "PO-{YYYY}-{SEQ:5}"),
        "customers": ("stock.customer", "get_customer", "list_customers", "stock.customer", "CUS-{SEQ:4}"),
        "quotations": ("stock.quotation", "get_quotation", "list_quotations", "stock.quotation", "QUO-{YYYY}-{SEQ:5}"),
        "orders": ("stock.sales_order", "get_sales_order", "list_sales_orders", "stock.sales_order", "SO-{YYYY}-{SEQ:5}"),
        "invoices": ("stock.invoice", "get_invoice", "list_invoices", "stock.invoice", "INV-{YYYY}-{SEQ:5}"),
    }
    CREATE_PERMISSION = {"materials": "material.manage", "lots": "stock.receive", "dispatches": "dispatch.manage", "locations": "location.manage",
                         "receipts": "stock.receive", "requisitions": "requisition.create", "stocktakes": "stock.count", "purchase_requests": "purchase.request",
                         "purchase_orders": "purchase.manage", "customers": "customer.manage", "quotations": "sales.manage", "orders": "sales.manage",
                         "invoices": "invoice.manage"}
    MONEY_KINDS = ("quotations", "invoices")  # nothing but prices and amounts: only with trade.read

    def setup(self) -> None:
        self._creators = {"materials": self._create_material, "lots": self._receive, "dispatches": self._create_dispatch,
                          "locations": self._create_location, "receipts": self._create_receipt, "requisitions": self._create_requisition,
                          "stocktakes": self._create_stocktake, "purchase_requests": self._create_purchase_request,
                          "purchase_orders": self._create_purchase_order, "customers": self._create_customer, "quotations": self._create_quotation,
                          "orders": self._create_order, "invoices": self._create_invoice}
        self._actions = {
            ("materials", "update"): self._material_update,
            ("lots", "release"): self._lot_release, ("lots", "reject"): self._lot_reject, ("lots", "block"): self._lot_block,
            ("lots", "issue"): self._lot_issue, ("lots", "return"): self._lot_return, ("lots", "transfer"): self._lot_transfer,
            ("lots", "destroy"): self._lot_destroy, ("lots", "count"): self._lot_count,
            ("lots", "resolve_count"): self._lot_resolve_count, ("lots", "witness"): self._lot_witness,
            ("dispatches", "pick"): self._dispatch_pick, ("dispatches", "ship"): self._dispatch_ship,
            ("dispatches", "cancel"): self._dispatch_cancel,
            ("lots", "commission"): self._lot_commission, ("lots", "decommission"): self._lot_decommission,
            ("lots", "retest"): self._lot_retest,
            ("materials", "planning"): self._material_planning, ("materials", "propose_source"): self._source_propose,
            ("materials", "approve_source"): self._source_approve, ("materials", "withdraw_source"): self._source_withdraw,
            ("materials", "set_price"): self._material_price, ("materials", "link_document"): self._link_step("material"),
            ("materials", "unlink_document"): self._unlink_step,
            ("locations", "update"): self._location_update, ("locations", "link_document"): self._link_step("location"),
            ("locations", "unlink_document"): self._unlink_step,
            ("receipts", "inspect"): self._receipt_inspect,
            ("requisitions", "approve"): self._requisition_approve, ("requisitions", "reject"): self._requisition_reject,
            ("requisitions", "cancel"): self._requisition_cancel, ("requisitions", "reserve"): self._requisition_reserve,
            ("requisitions", "issue"): self._requisition_issue, ("requisitions", "give_back"): self._requisition_give_back,
            ("requisitions", "return"): self._requisition_return, ("requisitions", "close"): self._requisition_close,
            ("stocktakes", "count"): self._stocktake_count, ("stocktakes", "resolve"): self._stocktake_resolve,
            ("stocktakes", "close"): self._stocktake_close, ("stocktakes", "cancel"): self._stocktake_cancel,
            ("purchase_requests", "approve"): self._request_decide("approved"), ("purchase_requests", "reject"): self._request_decide("rejected"),
            ("purchase_requests", "cancel"): self._request_cancel,
            ("purchase_orders", "update"): self._purchase_change, ("purchase_orders", "submit"): self._purchase_submit,
            ("purchase_orders", "return"): self._purchase_return, ("purchase_orders", "approve"): self._purchase_approve,
            ("purchase_orders", "receive"): self._purchase_receive, ("purchase_orders", "close"): self._purchase_end("closed"),
            ("purchase_orders", "cancel"): self._purchase_end("cancelled"),
            ("customers", "update"): self._customer_update, ("customers", "approve"): self._customer_approve, ("customers", "suspend"): self._customer_suspend,
            ("quotations", "accept"): self._quotation_accept, ("quotations", "decline"): self._quotation_decline,
            ("orders", "approve"): self._order_approve, ("orders", "reject"): self._order_end("rejected"), ("orders", "cancel"): self._order_end("cancelled"),
            ("orders", "complete"): self._order_end("completed"), ("orders", "dispatch"): self._order_dispatch,
            ("dispatches", "pack"): self._dispatch_pack, ("dispatches", "deliver"): self._dispatch_deliver,
            ("invoices", "pay"): self._invoice_pay, ("invoices", "void"): self._invoice_void,
        }

    # ---- reading: amounts only with trade.read --------------------------------------------------------
    def records(self, db: Db, p: Principal, kind: str, *, open_only: bool = False, search: str | None = None) -> list[dict]:
        if kind in self.MONEY_KINDS:
            require(p, "trade.read")
        rows = super().records(db, p, kind, open_only=open_only, search=search)
        return rows if can(p, "trade.read") else without_money(rows)

    def get(self, db: Db, p: Principal, kind: str, record_id: uuid.UUID) -> dict:
        if kind in self.MONEY_KINDS:
            require(p, "trade.read")
        out = super().get(db, p, kind, record_id)
        if kind == "lots" and db.scalar("module_enabled", code="quality") and can(p, "quality.read"):
            rec = out["record"]
            out["children"]["quality"] = db.all("lot_quality_records", refs=texts({rec["number"], rec["supplier_lot"]} - {""}))
        if kind in ("materials", "locations"):
            out["children"]["documents"] = self.documents(db, p, record_id)
        if can(p, "trade.read"):
            return out
        out["children"].pop("prices", None)
        return without_money(out)

    def children(self, db: Db, kind: str, rec: dict) -> dict[str, list]:
        if kind == "materials":
            return {"lots": db.all("lots_of_material", record_id=rec["id"]), "sources": db.all("material_sources", record_id=rec["id"]),
                    "prices": db.all("material_prices", record_id=rec["id"]) if rec["kind"] == "finished" else []}
        if kind == "lots":
            out = {"movements": db.all("lot_movements", record_id=rec["id"]), "counts": db.all("lot_counts", record_id=rec["id"]),
                   "dispatched": db.all("dispatches_of_lot", record_id=rec["id"]), "reservations": db.all("lot_reservations", record_id=rec["id"])}
            if rec.get("gtin"):
                out["serial_counts"] = [db.must("serial_counts", record_id=rec["id"])]
                out["serials"] = db.all("lot_serials", record_id=rec["id"])
            return out
        if kind == "dispatches":
            return {"lines": db.all("dispatch_lines", record_id=rec["id"]), "serials": db.all("dispatch_serials", record_id=rec["id"])}
        tables = {"locations": {"lots": "lots_in_location", "readings": "location_readings"}, "receipts": {"lots": "lots_of_receipt"},
                  "requisitions": {"lines": "requisition_lines", "reservations": "requisition_reservations", "issued": "requisition_issued_lots"},
                  "stocktakes": {"lines": "stocktake_lines"}, "purchase_orders": {"lines": "purchase_lines", "receipts": "receipts_of_order"},
                  "customers": {"orders": "orders_of_customer", "dispatches": "dispatches_of_customer"}, "quotations": {"lines": "quotation_lines"},
                  "orders": {"lines": "sales_lines", "dispatches": "dispatches_of_order"}, "invoices": {"payments": "invoice_payments"}}
        return {name: db.all(query, record_id=rec["id"]) for name, query in tables.get(kind, {}).items()}

    # ---- materials ----------------------------------------------------------------------------
    def _create_material(self, db: Db, p: Principal, data: dict) -> dict:
        code = data["code"].strip().upper()
        if not CODE.fullmatch(code):
            raise self._bad("code", "2 to 30 capital letters, digits or hyphens.")
        if db.one("material_by_code", code=code):
            raise self._bad("code", "A material has this code already.", "duplicate")
        gtin = self._gtin(data, data["kind"], data["unit"])
        db.set_reason("Material created")
        out = db.must("create_material", code=code, name=data["name"].strip(), kind=data["kind"], unit=data["unit"],
                      storage=(data.get("storage") or "").strip(), shelf_life_months=data["shelf_life_months"],
                      controlled=bool(data.get("controlled")), gtin=gtin, created_by=p.user_id)
        db.set_reason(None)
        return out

    def _material_update(self, db, state, rec, data, pending):
        require(state.principal, "material.manage")
        return self._step(db, "update_material", self._text(data, "reason", "The reason"), record_id=rec["id"],
                          row_version=self._version(rec, data), name=self._text(data, "name", "The name", 2),
                          storage=(data.get("storage") or "").strip(), shelf_life_months=data["shelf_life_months"],
                          active=bool(data.get("active", True)),
                          gtin=self._gtin(data, rec["kind"], rec["unit"]) if data.get("gtin") else rec["gtin"])

    def _gtin(self, data: dict, kind: str, unit: str) -> str | None:
        gtin = (data.get("gtin") or "").strip() or None
        if gtin is None:
            return None
        if not gtin_ok(gtin):
            raise self._bad("gtin", "14 digits with a correct GS1 check digit.")
        if kind != "finished" or unit not in ("packs", "units"):
            raise self._bad("gtin", "Only packs of finished product carry a GTIN.")
        return gtin

    # ---- lots -----------------------------------------------------------------------------------
    def _receive(self, db: Db, p: Principal, data: dict) -> dict:
        m = db.one("material_by_code", code=data["material_code"].strip().upper())
        if m is None or not m["active"]:
            raise self._bad("material_code", "No material in use has this code.")
        x = {**data, "location": self._text(data, "location", "The location", 1), "reference": (data.get("delivery_note") or "").strip() or None}
        back = (data.get("return_number") or "").strip().upper()
        db.set_reason("Delivery received into quarantine")
        if back:  # product a customer sent back: a lot of its own, in quarantine, with the expiry date it left with
            r = db.one("return_by_number", number=back)
            if r is None or r["disposition"] != "return_to_stock":
                raise self._bad("return_number", "No customer return that QA decided to put back in stock has this number.", "return_not_decided")
            sold = db.one("lot_of_batch", batch=r["batch"], material_id=m["id"])
            if sold is None:
                raise self._bad("material_code", f"No lot of batch {r['batch']} of this product was ever here.")
            lot = self._new_lot(db, p, m, {**x, "supplier_lot": r["batch"], "expiry_date": sold["expiry_date"], "reference": back}, return_id=r["id"])
        else:
            lot = self._new_lot(db, p, m, x, containers=data.get("containers"), retest_date=data.get("retest_date"), manufactured_on=data.get("manufactured_on"))
        db.set_reason(None)
        return lot

    def _qc_basis(self, db: Db, rec: dict) -> str | None:
        """With the production module on, a lot is released on an approved QC sample of it."""
        if not db.scalar("module_enabled", code="production"):
            return None
        if rec["material_kind"] == "finished" and rec["supplier_lot"]:
            # finished product made here: the batch certified by QA is the basis
            if db.scalar("batch_status_by_number", number=rec["supplier_lot"]) == "released":
                return f"Batch {rec['supplier_lot']} released by QA"
        samples = db.all("samples_of_source", source_kind="lot", source_ref=rec["number"])
        approved = [s for s in samples if s["status"] == "approved"]
        if not approved or any(s["status"] == "rejected" for s in samples):
            raise Conflict("The lot is released only on an approved QC sample of it (or, for our own product, its released "
                           "batch), and none rejected.", code="qc_needed")
        return ", ".join(f"{s['number']} approved" for s in approved)

    def _decide(self, db, state, rec, data, pending, status: str, meaning: str, why: str, basis: str | None, reason: str | None):
        self._version(rec, data)
        sig = self._sign(db, state, "stock.lot", rec["id"], rec["row_version"], meaning,
                         {"number": rec["number"], "material": rec["material_code"], "status": status, "basis": basis,
                          "reason": reason}, reason, data, pending)
        if sig is None:
            return None
        return self._step(db, "decide_lot", why, record_id=rec["id"], row_version=rec["row_version"], status=status,
                          status_reason=reason, release_basis=basis, user_id=state.principal.user_id, signature_id=sig["id"])

    def _lot_release(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "lot.release")
        if rec["status"] not in ("quarantine", "blocked"):
            raise Conflict("Only a lot in quarantine or blocked is released.", code="record_locked")
        if rec["received_by"] == p.user_id:
            raise SegregationOfDuties("A lot is released by someone other than the person who received it.")
        if rec["expired"]:
            raise Conflict("The lot has expired.", code="expired")
        if rec["receipt_status"] == "received":
            raise Conflict(f"Inspect the delivery {rec['receipt_number']} first.", code="inspection_needed")
        if rec["retest_due"]:
            raise Conflict("The lot is past its retest date. Extend it on a new test first.", code="retest_due")
        qc = self._qc_basis(db, rec)
        note = (data.get("note") or "").strip()
        basis = "; ".join(x for x in (qc, note) if x)
        if not basis or len(basis) < 3:
            raise self._bad("note", "Record the basis of the release (certificate review, QC sample).")
        return self._decide(db, state, rec, data, pending, "released", "released", "Lot released", basis, None)

    def _lot_reject(self, db, state, rec, data, pending):
        require(state.principal, "lot.release")
        reason = self._text(data, "reason", "The reason")
        return self._decide(db, state, rec, data, pending, "rejected", "rejected", f"Lot rejected: {reason}", None, reason)

    def _lot_block(self, db, state, rec, data, pending):
        require(state.principal, "lot.release")
        if rec["status"] != "released":
            raise Conflict("Only a released lot is blocked.", code="record_locked")
        reason = self._text(data, "reason", "The reason")
        return self._decide(db, state, rec, data, pending, "blocked", "rejected", f"Lot blocked: {reason}", None, reason)

    def _lot_retest(self, db, state, rec, data, pending):
        """QA extends the retest date; with the laboratory on, on a sample approved since the last decision."""
        p = state.principal
        require(p, "lot.release")
        if rec["retest_date"] is None or rec["status"] not in ("released", "quarantine"):
            raise Conflict("Only a lot with a retest date, released or in quarantine, is extended.", code="record_locked")
        if rec["received_by"] == p.user_id:
            raise SegregationOfDuties("A lot is extended by someone other than the person who received it.")
        new = data["retest_date"]
        if not dt.date.today() < new <= rec["expiry_date"]:
            raise self._bad("retest_date", "After today and not after the expiry date.")
        basis = self._text(data, "note", "The basis of the extension")
        if db.scalar("module_enabled", code="production"):
            sample = db.scalar("sample_approved_since", number=rec["number"], since=rec["retested_at"] or rec["decided_at"] or rec["received_at"])
            if sample is None:
                raise Conflict("Extend the retest date on a QC sample approved since the last decision.", code="qc_needed")
            basis = f"{sample} approved; {basis}"
        self._version(rec, data)
        sig = self._sign(db, state, "stock.lot", rec["id"], rec["row_version"], "released",
                         {"number": rec["number"], "material": rec["material_code"], "retest_date": str(new), "basis": basis}, basis, data, pending)
        if sig is None:
            return None
        return self._step(db, "retest_lot", f"Retest date extended to {new}: {basis}", record_id=rec["id"], row_version=rec["row_version"], retest_date=new, signature_id=sig["id"])

    def _move(self, db: Db, p: Principal, rec: dict, kind: str, quantity: Decimal, why: str, **extra: Any) -> dict:
        db.set_reason(why)
        out = db.must("add_movement", lot_id=rec["id"], kind=kind, quantity=quantity, location=extra.get("location"),
                      reference=extra.get("reference"), reason=extra.get("reason"), by_id=p.user_id,
                      requisition_line_id=extra.get("requisition_line_id"))
        db.set_reason(None)
        return {"movement_id": out["id"], "needs_witness": out["needs_witness"]}

    def _qty(self, data: dict, key: str = "quantity") -> Decimal:
        q = data.get(key)
        if q is None or Decimal(str(q)) <= 0:
            raise self._bad(key, "Enter a quantity above zero.")
        return Decimal(str(q))

    def _available(self, rec: dict, q: Decimal) -> None:
        if q > Decimal(str(rec["balance"])):
            raise Conflict(f"Only {rec['balance']} {rec['unit']} are in stock.", code="insufficient_stock")

    def _first_expiry(self, db: Db, rec: dict, data: dict) -> str | None:
        """Another lot expires sooner: taking this one instead needs a reason, which is kept with the movement."""
        sooner = next((x for x in db.all("fefo_lots", material_id=rec["material_id"]) if x["expiry_date"] < rec["expiry_date"]), None)
        reason = (data.get("reason") or "").strip()
        if sooner is not None and len(reason) < 3:
            raise self._bad("reason", f"{sooner['number']} expires sooner ({sooner['expiry_date']}). Take that lot, or say why not.", "not_first_expiry")
        return reason or None

    def _lot_issue(self, db, state, rec, data, pending):
        require(state.principal, "stock.move")
        if rec["status"] != "released" or rec["expired"]:
            raise Conflict("Only released lots within their expiry date are issued.", code="lot_not_released")
        q = self._qty(data)
        self._available(rec, q)
        if rec["retest_due"]:
            raise Conflict("The lot is past its retest date.", code="retest_due")
        if self._setting(db)["require_requisition"]:
            raise Conflict("Your company issues material on an approved requisition.", code="requisition_needed")
        if q > Decimal(str(rec["available"])):
            raise Conflict(f"Only {rec['available']} {rec['unit']} are available; the rest is reserved.", code="stock_reserved")
        return self._move(db, state.principal, rec, "issue", -q, "Issued", reason=self._first_expiry(db, rec, data), reference=self._text(data, "reference", "The batch or order"))

    def _lot_return(self, db, state, rec, data, pending):
        require(state.principal, "stock.move")
        q = self._qty(data)
        if q > Decimal(str(rec["still_out"])):
            raise self._bad("quantity", f"{rec['still_out']} {rec['unit']} of this lot are out. No more comes back than was issued.", "more_than_issued")
        return self._move(db, state.principal, rec, "return", q, "Returned to stock", reason=self._text(data, "reason", "The reason"),
                          reference=(data.get("reference") or "").strip() or None)

    def _lot_transfer(self, db, state, rec, data, pending):
        require(state.principal, "stock.move")
        location = self._place(db, self._text(data, "location", "The new location", 1))
        out = self._move(db, state.principal, rec, "transfer", Decimal(0), f"Moved to {location}", location=location)
        self._step(db, "move_lot", f"Moved to {location}", record_id=rec["id"], row_version=self._version(rec, data), location=location)
        return out

    def _lot_destroy(self, db, state, rec, data, pending):
        require(state.principal, "stock.move")
        if rec["status"] == "released" and not can(state.principal, "lot.release"):
            raise Conflict("Released stock is destroyed only after QA rejects or blocks the lot.", code="lot_released")
        q = self._qty(data)
        self._available(rec, q)
        return self._move(db, state.principal, rec, "destruction", -q, "Destroyed", reason=self._text(data, "reason", "The reason"),
                          reference=(data.get("reference") or "").strip() or None)

    def _lot_count(self, db, state, rec, data, pending):
        require(state.principal, "stock.count")
        counted = data.get("counted_qty")
        if counted is None or Decimal(str(counted)) < 0:
            raise self._bad("counted_qty", "Enter the quantity counted.")
        db.set_reason("Stock counted")
        out = db.must("add_count", record_id=rec["id"], counted_qty=counted, counted_by=state.principal.user_id)
        db.set_reason(None)
        return out

    def _lot_resolve_count(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "stock.count")
        c = db.one("get_count", record_id=rec["id"], child_id=data.get("child_id"))
        if c is None:
            raise self._bad("child_id", "The count was not found.")
        if c["counted_by"] == p.user_id:
            raise SegregationOfDuties("A count difference is resolved by someone other than the counter.")
        reason = self._text(data, "reason", "The reason")
        adjust = bool(data.get("adjust"))
        if adjust:
            diff = Decimal(str(c["counted_qty"])) - Decimal(str(c["system_qty"]))
            if Decimal(str(rec["balance"])) != Decimal(str(c["system_qty"])):
                raise Conflict("Stock has moved since the count; count again.", code="moved_since")
            self._move(db, p, rec, "adjustment", diff, f"Count adjustment: {reason}", reason=reason, reference="Stock count")
        return self._step(db, "resolve_count", "Count difference resolved", child_id=c["id"], status="adjusted" if adjust else "recount",
                          user_id=p.user_id, reason=reason, row_version=data.get("row_version"))

    def _lot_witness(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "controlled.witness")
        mv = db.one("get_movement", record_id=rec["id"], child_id=data.get("child_id"))
        if mv is None or not mv["needs_witness"] or mv["witnessed_at"] is not None:
            raise Conflict("This movement does not wait for a witness.", code="record_locked")
        if mv["by_id"] == p.user_id:
            raise SegregationOfDuties("Nobody witnesses their own movement.")
        sig = self._sign(db, state, "stock.movement", mv["id"], 1, "witnessed",
                         {"lot": mv["lot_number"], "kind": mv["kind"], "quantity": str(mv["quantity"]),
                          "reference": mv["reference"]}, None, data, pending)
        if sig is None:
            return None
        return self._step(db, "witness_movement", "Controlled movement witnessed", child_id=mv["id"], user_id=p.user_id,
                          signature_id=sig["id"])

    # ---- dispatch -------------------------------------------------------------------------------
    def _create_dispatch(self, db: Db, p: Principal, data: dict) -> dict:
        m = db.one("material_by_code", code=data["material_code"].strip().upper())
        if m is None or m["kind"] != "finished":
            raise self._bad("material_code", "Only finished product is dispatched.")
        return db.must("create_dispatch", number=self._number(db, "dispatches"), customer=data["customer"].strip(),
                       order_ref=(data.get("order_ref") or "").strip(), material_id=m["id"], quantity=data["quantity"],
                       created_by=p.user_id, customer_id=None, sales_line_id=None)

    def _dispatch_pick(self, db, state, rec, data, pending):
        """Picks first-expiry-first from released lots for what is still to pick."""
        require(state.principal, "dispatch.manage")
        if rec["status"] != "open":
            raise Conflict("The order is not open.", code="record_locked")
        need = Decimal(str(rec["quantity"])) - Decimal(str(rec["picked"]))
        if need <= 0:
            raise Conflict("The order is fully picked.", code="picked")
        picked_lots = {str(x["lot_id"]) for x in db.all("dispatch_lines", record_id=rec["id"])}
        lines = []
        db.set_reason("Order picked (first expiry, first out)")
        for lot in db.all("fefo_lots", material_id=rec["material_id"]):
            if need <= 0:
                break
            free = Decimal(str(lot["free"]))
            if free <= 0 or str(lot["id"]) in picked_lots:
                continue
            take = min(free, need)
            db.must("add_dispatch_line", record_id=rec["id"], lot_id=lot["id"], quantity=take)
            lines.append({"lot": lot["number"], "quantity": str(take)})
            need -= take
        db.set_reason(None)
        if need > 0:
            raise Conflict(f"Not enough released stock: {need} {rec['unit']} short.", code="insufficient_stock")
        return {"lines": lines}

    def _dispatch_ship(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "dispatch.manage")
        lines = db.all("dispatch_lines", record_id=rec["id"])
        if sum(Decimal(str(x["quantity"])) for x in lines) != Decimal(str(rec["quantity"])):
            raise Conflict("Pick the whole order first.", code="pick_incomplete")
        if rec["sales_line_id"] and rec["packed_by"] is None:
            raise Conflict("Pack the order first.", code="not_packed")
        db.set_reason(f"Shipped to {rec['customer']}")
        if rec.get("gtin"):
            for x in lines:
                qty = Decimal(str(x["quantity"]))
                if qty != int(qty):
                    raise Conflict("Serialised packs ship in whole packs.", code="serials_missing")
                got = db.scalar("ship_serials", record_id=rec["id"], lot_id=x["lot_id"], quantity=int(qty), user_id=p.user_id)
                if got != int(qty):
                    raise Conflict(f"Lot {x['lot_number']} has only {got} packs with serial numbers for {int(qty)} picked: "
                                   "commission serial numbers first.", code="serials_missing")
        for x in lines:
            mv = db.must("add_movement", lot_id=x["lot_id"], kind="dispatch", quantity=-Decimal(str(x["quantity"])), location=None,
                         reference=f"{rec['number']} {rec['customer']}", reason=None, by_id=p.user_id, requisition_line_id=None)
            db.scalar("set_line_movement", child_id=x["id"], movement_id=mv["id"])
        db.set_reason(None)
        words = {k: (data.get(k) or "").strip() or None for k in ("carrier", "vehicle", "transport_note")}
        out = self._step(db, "ship_dispatch", "Order shipped", record_id=rec["id"], row_version=self._version(rec, data), user_id=p.user_id, **words)
        if rec["sales_order_id"]:
            self._order_shipped(db, p, rec["sales_order_id"])
        return out

    def _dispatch_cancel(self, db, state, rec, data, pending):
        require(state.principal, "dispatch.manage")
        reason = self._text(data, "reason", "The reason")
        return self._step(db, "cancel_dispatch", f"Order cancelled: {reason}", record_id=rec["id"],
                          row_version=self._version(rec, data), reason=reason)

    # ---- serial numbers -------------------------------------------------------------------------
    def _lot_commission(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "serial.manage")
        if not rec.get("gtin"):
            raise Conflict("Only lots of a product with a GTIN get serial numbers.", code="not_serialised")
        if rec["status"] == "rejected":
            raise Conflict("A rejected lot gets no serial numbers.", code="record_locked")
        n = int(data.get("count") or 0)
        have = db.must("serial_counts", record_id=rec["id"])["total"]
        free = int(Decimal(str(rec["received_qty"]))) - int(have)
        if n < 1 or n > min(free, MAX_COMMISSION):
            raise self._bad("count", f"Between 1 and {min(free, MAX_COMMISSION)}: one serial number per pack received.")
        db.set_reason(f"{n} serial numbers commissioned for {rec['number']}")
        added = db.scalar("add_serials", record_id=rec["id"], gtin=rec["gtin"], serials="{" + ",".join(new_serials(n)) + "}",
                          user_id=p.user_id)
        db.set_reason(None)
        return {"commissioned": added}

    def _lot_decommission(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "serial.manage")
        serial = (data.get("serial") or "").strip().upper()
        return self._step(db, "decommission_serial", f"Pack {serial} decommissioned: {self._text(data, 'reason', 'The reason')}",
                          record_id=rec["id"], serial=serial, reason=data["reason"].strip(), user_id=p.user_id)

    def verify(self, db: Db, p: Principal, gtin: str, serial: str) -> dict:
        """What the records say of a pack's GTIN and serial number. A number can be copied, so this never proves that a pack is genuine."""
        require_module(db, self.MODULE)
        require(p, self.READ)
        if not gtin_ok(gtin):
            raise Invalid("The GTIN's check digit is wrong.", code="bad_gtin", details={"fields": {"gtin": "Check the number."}})
        row = db.one("verify_serial", gtin=gtin, serial=serial.strip().upper())
        if row is None:
            return {"found": False, "verdict": "unknown", "message": "No pack has this GTIN and serial number. Do not supply it; report it."}
        problems = []
        if row["status"] == "decommissioned":
            problems.append("the pack was decommissioned")
        if row["lot_status"] in ("blocked", "rejected"):
            problems.append(f"lot {row['lot_number']} is {row['lot_status']}")
        elif row["lot_status"] == "quarantine":
            problems.append(f"lot {row['lot_number']} is not released")
        if row["expired"]:
            problems.append("the pack is past its expiry date")
        return {"found": True, **row, "verdict": "do_not_supply" if problems else "ok",
                "message": ("Do not supply: " + "; ".join(problems) + ".") if problems else "The pack is in the records, and nothing in them speaks against supplying it. A code can be copied: this does not prove that the pack is genuine."}

    # ---- Waiting for you ------------------------------------------------------------------------
    def tasks(self, db: Db, p: Principal) -> dict[str, list[dict]]:
        out: dict[str, list[dict]] = {}
        if can(p, "lot.release"):
            out["lots_to_release"] = db.all("lots_to_decide", user_id=p.user_id)
        if can(p, "controlled.witness"):
            out["movements_to_witness"] = db.all("movements_to_witness", user_id=p.user_id)
        if can(p, "stock.count"):
            out["counts_to_resolve"] = db.all("counts_to_resolve", user_id=p.user_id)
        mine = [("receipts_to_inspect", ("stock.receive", "lot.release")), ("requisitions_to_approve", ("requisition.approve",)),
                ("purchase_requests_to_decide", ("purchase.approve",)), ("purchase_orders_to_approve", ("purchase.approve",)),
                ("customers_to_approve", ("customer.approve",)), ("sources_to_approve", ("source.approve",)), ("sales_orders_to_approve", ("sales.approve",))]
        for query, permissions in mine:
            if any(can(p, x) for x in permissions):
                out[query] = db.all(query, user_id=p.user_id)
        if can(p, "stock.move"):
            out["requisitions_to_issue"] = db.all("requisitions_to_issue")
        if can(p, "invoice.manage"):
            out["dispatches_to_invoice"] = db.all("dispatches_to_invoice")
        return out
