"""Warehouse, second part: buying and selling.

  purchase_requests  asked for with a reason, decided by someone else
  purchase_orders    written, submitted, approved with a signature, received in one or more deliveries, closed
  customers          proposed, approved by QA with the basis and a review date, suspended
  quotations         priced from the price list; accepting one enters the order
  orders             approved with a signature, then fulfilled by the dispatches of 0016
  invoices           for a shipped dispatch, with its payments. Not a ledger: accounts stay in the finance system.

Who may see money: trade.read. Without it the amounts are left out of every answer (see WarehouseService)."""

from __future__ import annotations

import datetime as dt
from typing import Any

from app.db.base import Db
from app.domain.errors import Conflict, SegregationOfDuties
from app.domain.policy import Principal, can, require

from .supply_stores import StoresMixin, dec


class TradeMixin(StoresMixin):
    # ---- purchase requests -----------------------------------------------------------------------------
    def _create_purchase_request(self, db: Db, p: Principal, data: dict) -> dict:
        m = self._material(db, data)
        return db.must("create_purchase_request", number=self._number(db, "purchase_requests"), material_id=m["id"], quantity=data["quantity"],
                       needed_on=data["needed_on"], justification=data["justification"].strip(), user_id=p.user_id)

    def _request_decide(self, status: str):
        def decide(db, state, rec, data, pending):
            p = state.principal
            require(p, "purchase.approve")
            if rec["requested_by"] == p.user_id:
                raise SegregationOfDuties("A request is decided by someone other than its requester.")
            note = self._text(data, "reason", "The reason") if status == "rejected" else (data.get("note") or "").strip() or None
            return self._step(db, "decide_purchase_request", f"Purchase request {status}", record_id=rec["id"], row_version=self._version(rec, data), status=status,
                              note=note, user_id=p.user_id)
        return decide

    def _request_cancel(self, db, state, rec, data, pending):
        if rec["requested_by"] != state.principal.user_id:
            require(state.principal, "purchase.approve")
        reason = self._text(data, "reason", "The reason")
        return self._step(db, "decide_purchase_request", f"Purchase request cancelled: {reason}", record_id=rec["id"], row_version=self._version(rec, data),
                          status="cancelled", note=reason, user_id=state.principal.user_id)

    # ---- purchase orders ---------------------------------------------------------------------------------
    def _purchase_lines(self, db: Db, order_id: Any, lines: list[dict]) -> None:
        for x in lines:
            m = self._material(db, x)
            if x.get("request_id"):
                got = db.one("mark_purchase_request", request_id=x["request_id"], status="ordered")
                if got is None or got["material_id"] != m["id"]:
                    raise self._bad("lines", "Choose an approved purchase request for the same material.", "request_not_approved")
            db.must("add_purchase_line", record_id=order_id, request_id=x.get("request_id"), material_id=m["id"], quantity=x["quantity"], unit_price=x["unit_price"])

    @staticmethod
    def _reopen_requests(db: Db, order_id: Any) -> None:
        for x in db.all("purchase_lines", record_id=order_id):
            if x["request_id"]:
                db.one("mark_purchase_request", request_id=x["request_id"], status="approved")

    def _create_purchase_order(self, db: Db, p: Principal, data: dict) -> dict:
        db.set_reason("Purchase order written")
        rec = db.must("create_purchase_order", number=self._number(db, "purchase_orders"), supplier_id=data["supplier_id"], expected_on=data["expected_on"],
                      terms=(data.get("terms") or "").strip(), currency=self._currency(db), user_id=p.user_id)
        self._purchase_lines(db, rec["id"], data["lines"])
        db.set_reason(None)
        return rec

    def _purchase_change(self, db, state, rec, data, pending):
        require(state.principal, "purchase.manage")
        out = self._step(db, "update_purchase_order", "Purchase order changed", record_id=rec["id"], row_version=self._version(rec, data), expected_on=data["expected_on"],
                         terms=(data.get("terms") or "").strip())
        db.set_reason("Purchase order lines replaced")
        self._reopen_requests(db, rec["id"])
        db.all("withdraw_purchase_lines", record_id=rec["id"])
        self._purchase_lines(db, rec["id"], data["lines"])
        db.set_reason(None)
        return out

    def _purchase_step(self, db: Db, p: Principal, rec: dict, data: dict, status: str, why: str, *, note: str | None = None, signature_id: Any = None) -> dict:
        return self._step(db, "step_purchase_order", why, record_id=rec["id"], row_version=self._version(rec, data), status=status, note=note, user_id=p.user_id,
                          signature_id=signature_id)

    def _purchase_submit(self, db, state, rec, data, pending):
        require(state.principal, "purchase.manage")
        return self._purchase_step(db, state.principal, rec, data, "submitted", "Submitted for approval")

    def _purchase_return(self, db, state, rec, data, pending):
        require(state.principal, "purchase.approve")
        reason = self._text(data, "reason", "The reason")
        return self._purchase_step(db, state.principal, rec, data, "draft", f"Returned to the writer: {reason}", note=reason)

    def _purchase_approve(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "purchase.approve")
        if rec["created_by"] == p.user_id:
            raise SegregationOfDuties("An order is approved by someone other than its writer.")
        self._version(rec, data)
        lines = [{"material": x["material_code"], "quantity": str(x["quantity"]), "unit": x["unit"], "price": str(x["unit_price"])} for x in db.all("purchase_lines", record_id=rec["id"])]
        sig = self._sign(db, state, "stock.purchase_order", rec["id"], rec["row_version"], "approved",
                         {"number": rec["number"], "supplier": rec["supplier_name"], "value": str(rec["order_value"]), "currency": rec["currency"], "lines": lines}, None, data, pending)
        if sig is None:
            return None
        return self._purchase_step(db, p, rec, data, "approved", "Purchase order approved", signature_id=sig["id"])

    def _purchase_receive(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "stock.receive")
        if rec["status"] != "approved":
            raise Conflict("Goods are received against an approved order.", code="order_not_approved")
        self._version(rec, data)
        receipt = self._create_receipt(db, p, data, order=rec)
        if all(dec(x["received"]) >= dec(x["quantity"]) for x in db.all("purchase_lines", record_id=rec["id"])):
            self._purchase_step(db, p, rec, data, "received", "Everything ordered has arrived")
        return {"receipt_id": receipt["id"], "receipt": receipt["number"]}

    def _purchase_end(self, status: str):
        def end(db, state, rec, data, pending):
            p = state.principal
            if status == "cancelled" and rec["status"] == "draft":
                require(p, "purchase.manage")
            elif not can(p, "purchase.approve"):
                require(p, "purchase.manage")
            reason = self._text(data, "reason", "The reason")
            db.set_reason(f"Purchase order {status}")
            if status == "cancelled":
                self._reopen_requests(db, rec["id"])
            return self._purchase_step(db, p, rec, data, status, f"Purchase order {status}: {reason}", note=reason)
        return end

    # ---- customers -----------------------------------------------------------------------------------------
    CUSTOMER = ("name", "kind", "address", "contact", "licence_no", "licence_expiry", "payment_days")

    def _customer_fields(self, data: dict) -> dict:
        return {k: (data.get(k) or "").strip() if k in ("name", "address", "contact", "licence_no") else data.get(k) for k in self.CUSTOMER}

    def _create_customer(self, db: Db, p: Principal, data: dict) -> dict:
        return db.must("create_customer", number=self._number(db, "customers"), user_id=p.user_id, **self._customer_fields(data))

    def _customer_update(self, db, state, rec, data, pending):
        require(state.principal, "customer.manage")
        return self._step(db, "update_customer", self._text(data, "reason", "The reason"), record_id=rec["id"], row_version=self._version(rec, data),
                          user_id=state.principal.user_id, **self._customer_fields(data))

    def _customer_approve(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "customer.approve")
        if rec["proposed_by"] == p.user_id:
            raise SegregationOfDuties("A customer is approved by someone other than the person who proposed it.")
        if rec["licence_expired"]:
            raise Conflict("The customer's licence has expired. Record the new one first.", code="licence_expired")
        basis = self._text(data, "approval_basis", "How the customer's authorisation was checked", 10)
        if data["next_review"] <= dt.date.today():
            raise self._bad("next_review", "Choose a day in the future.")
        self._version(rec, data)
        sig = self._sign(db, state, "stock.customer", rec["id"], rec["row_version"], "approved",
                         {"number": rec["number"], "name": rec["name"], "licence": rec["licence_no"], "basis": basis, "next_review": str(data["next_review"])}, None, data, pending)
        if sig is None:
            return None
        return self._step(db, "approve_customer", "Customer approved", record_id=rec["id"], row_version=rec["row_version"], approval_basis=basis,
                          next_review=data["next_review"], user_id=p.user_id, signature_id=sig["id"])

    def _customer_suspend(self, db, state, rec, data, pending):
        require(state.principal, "customer.approve")
        reason = self._text(data, "reason", "The reason")
        self._version(rec, data)
        sig = self._sign(db, state, "stock.customer", rec["id"], rec["row_version"], "rejected", {"number": rec["number"], "name": rec["name"], "reason": reason}, reason, data, pending)
        if sig is None:
            return None
        return self._step(db, "suspend_customer", f"Customer suspended: {reason}", record_id=rec["id"], row_version=rec["row_version"], reason=reason, signature_id=sig["id"])

    # ---- quotations and sales orders --------------------------------------------------------------------------
    def _priced(self, db: Db, lines: list[dict]) -> list[dict]:
        out = []
        for x in lines:
            m = self._material(db, x)
            if m["kind"] != "finished":
                raise self._bad("lines", f"{m['code']} is not a finished product.")
            price = x.get("unit_price")
            if price is None:
                price = db.scalar("price_today", material_id=m["id"])
            if price is None:
                raise self._bad("lines", f"{m['code']} has no price in the price list. Enter one.", "price_needed")
            out.append({"material_id": m["id"], "quantity": x["quantity"], "unit_price": price})
        if len({x["material_id"] for x in out}) != len(out):
            raise self._bad("lines", "Enter each product once.")
        return out

    def _create_quotation(self, db: Db, p: Principal, data: dict) -> dict:
        require(p, "trade.read")
        if data["valid_until"] < dt.date.today():
            raise self._bad("valid_until", "Choose today or later.")
        db.set_reason("Quotation written")
        rec = db.must("create_quotation", number=self._number(db, "quotations"), customer_id=data["customer_id"], valid_until=data["valid_until"],
                      note=(data.get("note") or "").strip(), currency=self._currency(db), user_id=p.user_id)
        for x in self._priced(db, data["lines"]):
            db.must("add_quotation_line", record_id=rec["id"], **x)
        db.set_reason(None)
        return rec

    def _enter_order(self, db: Db, p: Principal, data: dict, customer_id: Any, lines: list[dict], quotation_id: Any = None) -> dict:
        db.set_reason("Sales order entered")
        rec = db.must("create_sales_order", number=self._number(db, "orders"), customer_id=customer_id, quotation_id=quotation_id,
                      customer_ref=(data.get("customer_ref") or "").strip(), requested_on=data["requested_on"], deliver_to=data["deliver_to"].strip(),
                      currency=self._currency(db), user_id=p.user_id)
        for x in lines:
            db.must("add_sales_line", record_id=rec["id"], material_id=x["material_id"], quantity=x["quantity"], unit_price=x["unit_price"])
        db.set_reason(None)
        return rec

    def _create_order(self, db: Db, p: Principal, data: dict) -> dict:
        return self._enter_order(db, p, data, data["customer_id"], self._priced(db, data["lines"]))

    def _quotation_accept(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "sales.manage")
        if rec["expired"]:
            raise Conflict("The quotation has expired. Write a new one.", code="quotation_expired")
        self._step(db, "finish_quotation", "Quotation accepted", record_id=rec["id"], row_version=self._version(rec, data), status="accepted", note=None)
        order = self._enter_order(db, p, data, rec["customer_id"], db.all("quotation_lines", record_id=rec["id"]), rec["id"])
        return {"order_id": order["id"], "order": order["number"]}

    def _quotation_decline(self, db, state, rec, data, pending):
        require(state.principal, "sales.manage")
        reason = self._text(data, "reason", "The reason")
        return self._step(db, "finish_quotation", f"Quotation declined: {reason}", record_id=rec["id"], row_version=self._version(rec, data), status="declined", note=reason)

    def _order_step(self, db: Db, p: Principal, rec: dict, status: str, why: str, *, note: str | None = None, signature_id: Any = None) -> dict:
        return self._step(db, "step_sales_order", why, record_id=rec["id"], row_version=rec["row_version"], status=status, note=note, user_id=p.user_id, signature_id=signature_id)

    def _order_approve(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "sales.approve")
        if rec["created_by"] == p.user_id:
            raise SegregationOfDuties("An order is approved by someone other than the person who entered it.")
        if not rec["customer_ok"]:
            raise Conflict("The customer is not approved, or its licence has expired.", code="customer_not_approved")
        self._version(rec, data)
        lines = [{"product": x["material_code"], "quantity": str(x["quantity"]), "price": str(x["unit_price"])} for x in db.all("sales_lines", record_id=rec["id"])]
        sig = self._sign(db, state, "stock.sales_order", rec["id"], rec["row_version"], "approved",
                         {"number": rec["number"], "customer": rec["customer_name"], "currency": rec["currency"], "value": str(rec["order_value"]), "lines": lines}, None, data, pending)
        if sig is None:
            return None
        return self._order_step(db, p, rec, "approved", "Sales order approved", signature_id=sig["id"])

    def _order_end(self, status: str):
        def end(db, state, rec, data, pending):
            p = state.principal
            if status == "rejected":
                require(p, "sales.approve")
                if rec["created_by"] == p.user_id:
                    raise SegregationOfDuties("An order is decided by someone other than the person who entered it.")
            elif not can(p, "sales.approve"):
                require(p, "sales.manage")
            reason = self._text(data, "reason", "The reason")
            self._version(rec, data)
            return self._order_step(db, p, rec, status, f"Sales order {status}: {reason}", note=reason)
        return end

    def _order_dispatch(self, db, state, rec, data, pending):
        """Starts a dispatch for one line, whole or in part. Picking, packing and shipping happen on the dispatch."""
        p = state.principal
        require(p, "dispatch.manage")
        if rec["status"] != "approved":
            raise Conflict("Goods are dispatched on an approved order.", code="order_not_approved")
        x = next((r for r in db.all("sales_lines", record_id=rec["id"]) if str(r["id"]) == str(data["child_id"])), None)
        if x is None:
            raise self._bad("child_id", "The line was not found.")
        left = dec(x["quantity"]) - dec(x["dispatched"])
        quantity = dec(data.get("quantity") or left)
        if quantity <= 0 or quantity > left:
            raise self._bad("quantity", f"{left} {x['unit']} are still to be dispatched.", "more_than_ordered")
        db.set_reason(f"Dispatch for {rec['number']}")
        out = db.must("create_dispatch", number=self._number(db, "dispatches"), customer=rec["customer_name"], order_ref=rec["customer_ref"] or rec["number"],
                      material_id=x["material_id"], quantity=quantity, created_by=p.user_id, customer_id=rec["customer_id"], sales_line_id=x["id"])
        db.set_reason(None)
        return {"dispatch_id": out["id"], "dispatch": out["number"]}

    def _order_shipped(self, db: Db, p: Principal, order_id: Any) -> None:
        """An order is completed when everything ordered has been shipped."""
        order = db.one("get_sales_order", record_id=order_id)
        if order and order["status"] == "approved" and all(dec(x["shipped"]) >= dec(x["quantity"]) for x in db.all("sales_lines", record_id=order_id)):
            self._order_step(db, p, order, "completed", "Everything ordered was shipped")

    # ---- packing and delivery ------------------------------------------------------------------------------------
    def _dispatch_pack(self, db, state, rec, data, pending):
        require(state.principal, "dispatch.manage")
        if dec(rec["picked"]) != dec(rec["quantity"]):
            raise Conflict("Pick the whole order first.", code="pick_incomplete")
        return self._step(db, "pack_dispatch", "Packed", record_id=rec["id"], row_version=self._version(rec, data), packages=data["packages"],
                          pack_note=(data.get("pack_note") or "").strip() or None, user_id=state.principal.user_id)

    def _dispatch_deliver(self, db, state, rec, data, pending):
        require(state.principal, "dispatch.manage")
        if rec["status"] != "shipped" or rec["delivered_on"]:
            raise Conflict("A delivery is recorded once, after shipping.", code="record_locked")
        ok = bool(data["delivery_ok"])
        note = (data.get("note") or "").strip() if ok else self._text(data, "note", "What was wrong with the delivery", 10)
        if data["delivered_on"] > dt.date.today():
            raise self._bad("delivered_on", "Not in the future.")
        return self._step(db, "deliver_dispatch", "Delivery recorded", record_id=rec["id"], row_version=self._version(rec, data), delivered_on=data["delivered_on"],
                          delivered_to=data["delivered_to"].strip(), delivery_ok=ok, note=note or None, user_id=state.principal.user_id)

    # ---- invoices --------------------------------------------------------------------------------------------------
    def _create_invoice(self, db: Db, p: Principal, data: dict) -> dict:
        require(p, "trade.read")
        d = db.one("get_dispatch", record_id=data["dispatch_id"])
        if d is None or d["status"] != "shipped" or d["sales_line_id"] is None:
            raise Conflict("An invoice is for goods shipped on a sales order.", code="not_shipped")
        if d["invoice_id"]:
            raise Conflict(f"{d['number']} is invoiced already as {d['invoice_number']}.", code="already_invoiced")
        return db.must("create_invoice", number=self._number(db, "invoices"), dispatch_id=d["id"], tax_pct=data["tax_pct"], user_id=p.user_id)

    def _invoice_pay(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "invoice.manage")
        amount = dec(data["amount"])
        if rec["status"] != "issued" or amount > dec(rec["open_amount"]):
            raise self._bad("amount", f"{rec['open_amount']} {rec['currency']} are still open.", "more_than_open")
        self._version(rec, data)
        db.set_reason("Payment recorded")
        db.must("add_payment", record_id=rec["id"], amount=amount, paid_on=data["paid_on"], reference=data["reference"].strip(), user_id=p.user_id)
        if amount == dec(rec["open_amount"]):
            return self._step(db, "step_invoice", "Paid in full", record_id=rec["id"], row_version=rec["row_version"], status="paid", reason=None)
        db.set_reason(None)
        return {"open_amount": str(dec(rec["open_amount"]) - amount)}

    def _invoice_void(self, db, state, rec, data, pending):
        require(state.principal, "invoice.manage")
        reason = self._text(data, "reason", "The reason")
        return self._step(db, "step_invoice", f"Invoice voided: {reason}", record_id=rec["id"], row_version=self._version(rec, data), status="void", reason=reason)
