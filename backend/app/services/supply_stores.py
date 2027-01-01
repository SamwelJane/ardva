"""Warehouse, second part: the stores.

  locations     zones, storage class, restricted access, capacity, monitoring point
  receipts      a delivery with its lots, inspected by a second person
  requisitions  requested, approved with a signature, reserved first expiry first, issued, returned, closed
  stocktakes    a blind count of an area; differences are resolved as counts of 0016 are
  material_…    planning levels, approved suppliers, sales prices, linked documents

The steps here explain a refusal early and in words; the database (0031) decides."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from typing import Any

from app.db.base import Db
from app.domain.errors import Conflict, Invalid, SegregationOfDuties
from app.domain.policy import Principal, can, require

from .records_base import RecordsBase

ZERO = Decimal(0)
CHECKS = ("packaging_intact", "labels_match", "quantity_right", "certificate_received", "transport_right")


def dec(v: Any) -> Decimal:
    return Decimal(str(v or 0))


class StoresMixin(RecordsBase):
    # ---- shared by the parts of the module ------------------------------------------------------------
    @staticmethod
    def _setting(db: Db) -> dict:
        return db.one("supply_setting") or {"currency": None, "require_purchase_order": False, "require_requisition": False,
                                            "require_sales_order": False, "over_receipt_pct": ZERO, "row_version": 0}

    def _currency(self, db: Db) -> str:
        currency = self._setting(db)["currency"]
        if not currency:
            raise Conflict("Set the company's currency first (Warehouse, Settings).", code="currency_needed")
        return str(currency)

    def _material(self, db: Db, data: dict, key: str = "material_id") -> dict:
        m = db.one("get_material", record_id=data[key])
        if m is None or not m["active"]:
            raise self._bad(key, "Choose a material in use.")
        return m

    @staticmethod
    def _place(db: Db, text: str) -> str:
        """A location as registered; free text while the company has registered none (the database checks)."""
        row = db.one("location_by_code", code=text.strip().upper())
        return str(row["code"]) if row else text.strip()

    def _new_lot(self, db: Db, p: Principal, m: dict, x: dict, **more: Any) -> dict:
        """One lot into quarantine with its receipt movement."""
        today = dt.date.today()
        expiry = x.get("expiry_date") or (today + dt.timedelta(days=int(m["shelf_life_months"]) * 30))
        if expiry <= today:
            raise self._bad("expiry_date", "The lot has already expired.")
        origin = dict.fromkeys(("receipt_id", "purchase_line_id", "supplier_id", "unit_cost", "containers", "manufactured_on", "retest_date",
                                "parent_lot_id", "requisition_line_id", "return_id")) | more
        place = self._place(db, x["location"])
        lot = db.must("create_lot", number=self._number(db, "lots"), material_id=m["id"], supplier_name=(x.get("supplier_name") or "").strip(),
                      supplier_lot=(x.get("supplier_lot") or "").strip(), received_qty=x["received_qty"], received_by=p.user_id, expiry_date=expiry,
                      location=place, **origin)
        db.must("add_movement", lot_id=lot["id"], kind="receipt", quantity=x["received_qty"], location=place, reference=x.get("reference"), reason=None,
                by_id=p.user_id, requisition_line_id=None)
        return lot

    # ---- locations ------------------------------------------------------------------------------------
    def _create_location(self, db: Db, p: Principal, data: dict) -> dict:
        code = data["code"].strip().upper()
        if db.one("location_by_code", code=code):
            raise self._bad("code", "A location has this code already.", "duplicate")
        return db.must("create_location", code=code, name=data["name"].strip(), created_by=p.user_id,
                       **{k: data.get(k) for k in ("zone", "storage_class", "restricted", "capacity", "point_id")})

    def _location_update(self, db, state, rec, data, pending):
        require(state.principal, "location.manage")
        return self._step(db, "update_location", self._text(data, "reason", "The reason"), record_id=rec["id"], row_version=self._version(rec, data),
                          **{k: data.get(k) for k in ("name", "zone", "storage_class", "restricted", "capacity", "point_id", "active")})

    # ---- goods receipts ---------------------------------------------------------------------------------
    def _create_receipt(self, db: Db, p: Principal, data: dict, order: dict | None = None) -> dict:
        lines = data["lines"]
        supplier_id, name = data.get("supplier_id"), (data.get("supplier_name") or "").strip()
        if order is not None:
            supplier_id, name = order["supplier_id"], order["supplier_name"]
        elif supplier_id is not None:
            vendor = db.one("get_supplier", record_id=supplier_id)
            if vendor is None:
                raise self._bad("supplier_id", "The supplier was not found.")
            name = vendor["name"]
        if len(name) < 2:
            raise self._bad("supplier_name", "Choose the supplier, or write who delivered.")
        db.set_reason("Delivery received")
        receipt = db.must("create_receipt", number=self._number(db, "receipts"), order_id=order["id"] if order else None, supplier_id=supplier_id,
                          supplier_name=name, delivery_note=(data.get("delivery_note") or "").strip(), vehicle=(data.get("vehicle") or "").strip(),
                          arrival_temp=data.get("arrival_temp"), user_id=p.user_id)
        ordered = db.all("purchase_lines", record_id=order["id"]) if order else []
        for x in lines:
            m = self._material(db, x)
            mine = [o for o in ordered if o["material_id"] == m["id"]]
            line = next((o for o in mine if dec(o["received"]) < dec(o["quantity"])), mine[0] if mine else None)
            if order and line is None:
                raise self._bad("lines", f"{m['code']} is not on this order.", "not_ordered")
            self._new_lot(db, p, m, {**x, "supplier_name": name, "reference": receipt["number"]}, receipt_id=receipt["id"], supplier_id=supplier_id,
                          purchase_line_id=line["id"] if line else None, unit_cost=line["unit_price"] if line else None,
                          containers=x.get("containers"), manufactured_on=x.get("manufactured_on"), retest_date=x.get("retest_date"))
            if line:
                line["received"] = dec(line["received"]) + dec(x["received_qty"])
        db.set_reason(None)
        return receipt

    def _receipt_inspect(self, db, state, rec, data, pending):
        p = state.principal
        if not (can(p, "stock.receive") or can(p, "lot.release")):
            require(p, "stock.receive")
        if rec["received_by"] == p.user_id:
            raise SegregationOfDuties("A delivery is inspected by someone other than the person who received it.")
        if not all(data[k] for k in CHECKS):
            self._text(data, "inspection_note", "What was not in order", 10)
        return self._step(db, "inspect_receipt", "Delivery inspected", record_id=rec["id"], row_version=self._version(rec, data), user_id=p.user_id,
                          inspection_note=(data.get("inspection_note") or "").strip() or None,
                          deviation_ref=(data.get("deviation_ref") or "").strip().upper() or None, **{k: data[k] for k in CHECKS})

    # ---- requisitions -----------------------------------------------------------------------------------
    def _create_requisition(self, db: Db, p: Principal, data: dict) -> dict:
        batch = (data.get("batch_ref") or "").strip().upper() or None
        if data["purpose"] in ("production", "packing"):
            if batch is None:
                raise self._bad("batch_ref", "Give the batch the material is for.")
            if db.scalar("module_enabled", code="production") and db.scalar("batch_status_by_number", number=batch) not in ("planned", "in_progress"):
                raise self._bad("batch_ref", "No batch that is planned or in progress has this number.")
        materials = [x["material_id"] for x in data["lines"]]
        if len(set(materials)) != len(materials):
            raise self._bad("lines", "Ask for each material once.")
        db.set_reason("Material requested")
        rec = db.must("create_requisition", number=self._number(db, "requisitions"), purpose=data["purpose"], batch_ref=batch, needed_on=data["needed_on"],
                      note=(data.get("note") or "").strip(), user_id=p.user_id)
        for x in data["lines"]:
            db.must("add_requisition_line", record_id=rec["id"], material_id=self._material(db, x)["id"], quantity=x["quantity"])
        db.set_reason(None)
        return rec

    def _requisition_approve(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "requisition.approve")
        if rec["requested_by"] == p.user_id:
            raise SegregationOfDuties("A requisition is approved by someone other than its requester.")
        self._version(rec, data)
        lines = [{"material": x["material_code"], "quantity": str(x["quantity"]), "unit": x["unit"]} for x in db.all("requisition_lines", record_id=rec["id"])]
        sig = self._sign(db, state, "stock.requisition", rec["id"], rec["row_version"], "approved",
                         {"number": rec["number"], "purpose": rec["purpose"], "batch": rec["batch_ref"], "lines": lines}, None, data, pending)
        if sig is None:
            return None
        return self._step(db, "decide_requisition", "Requisition approved", record_id=rec["id"], row_version=rec["row_version"], status="approved", note=None,
                          signature_id=sig["id"], user_id=p.user_id)

    def _requisition_reject(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "requisition.approve")
        if rec["requested_by"] == p.user_id:
            raise SegregationOfDuties("A requisition is decided by someone other than its requester.")
        return self._requisition_end(db, p, rec, data, "rejected")

    def _requisition_cancel(self, db, state, rec, data, pending):
        if rec["requested_by"] != state.principal.user_id:
            require(state.principal, "requisition.approve")
        return self._requisition_end(db, state.principal, rec, data, "cancelled")

    def _requisition_end(self, db: Db, p: Principal, rec: dict, data: dict, status: str) -> dict:
        reason = self._text(data, "reason", "The reason")
        return self._step(db, "decide_requisition", f"Requisition {status}: {reason}", record_id=rec["id"], row_version=self._version(rec, data), status=status,
                          note=reason, signature_id=None, user_id=p.user_id)

    def _requisition_reserve(self, db, state, rec, data, pending):
        """Holds stock for what is still to be reserved, first expiry first. What is short is said, not hidden."""
        p = state.principal
        require(p, "stock.move")
        if rec["status"] != "approved":
            raise Conflict("Stock is reserved for an approved requisition.", code="requisition_not_approved")
        made, short = [], []
        db.set_reason("Reserved (first expiry, first out)")
        for x in db.all("requisition_lines", record_id=rec["id"]):
            need = dec(x["quantity"]) - dec(x["reserved"]) - dec(x["issued"])
            for lot in db.all("fefo_lots", material_id=x["material_id"]) if need > 0 else []:
                take = min(dec(lot["free"]), need)
                if take <= 0:
                    break
                db.must("add_reservation", child_id=x["id"], lot_id=lot["id"], quantity=take, user_id=p.user_id)
                made.append({"lot": lot["number"], "quantity": str(take)})
                need -= take
            if need > 0:
                short.append({"material": x["material_code"], "short": str(need), "unit": x["unit"]})
        db.set_reason(None)
        if not made:
            raise Conflict("Nothing could be reserved: " + (", ".join(f"{s['material']} is {s['short']} {s['unit']} short" for s in short) or "everything is reserved already") + ".",
                           code="insufficient_stock" if short else "record_locked")
        return {"reserved": made, "short": short}

    def _reservation(self, db: Db, rec: dict, data: dict) -> dict:
        row = next((r for r in db.all("requisition_reservations", record_id=rec["id"]) if str(r["id"]) == str(data.get("child_id"))), None)
        if row is None or row["released"] or dec(row["waiting"]) <= 0:
            raise Conflict("This reservation is no longer open. Reload the record.", code="record_locked")
        return row

    def _requisition_issue(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "stock.move")
        r = self._reservation(db, rec, data)
        quantity = dec(data.get("quantity") or r["waiting"])
        if quantity <= 0 or quantity > dec(r["waiting"]):
            raise self._bad("quantity", f"Between 0 and {r['waiting']}.")
        if rec["batch_ref"] and db.scalar("batch_dispenses", number=rec["batch_ref"], code=r["material_code"]):
            raise Conflict(f"The batch record of {rec['batch_ref']} dispenses {r['material_code']} itself and takes this reservation. Issuing it here would take it from stock twice.",
                           code="batch_dispenses")
        db.set_reason(f"Issued on {rec['number']}")
        db.must("issue_reservation", child_id=r["id"], quantity=quantity)  # first: what is left of the lot stays reserved for the others
        out = db.must("add_movement", lot_id=r["lot_id"], kind="issue", quantity=-quantity, location=None,
                      reference=" for ".join(x for x in (rec["number"], rec["batch_ref"]) if x), reason=None, by_id=p.user_id, requisition_line_id=r["line_id"])
        db.set_reason(None)
        return {"movement_id": out["id"], "needs_witness": out["needs_witness"]}

    def _requisition_give_back(self, db, state, rec, data, pending):
        require(state.principal, "stock.move")
        r = self._reservation(db, rec, data)
        reason = self._text(data, "reason", "The reason")
        db.set_reason(f"Reservation given back: {reason}")
        db.must("release_reservation", child_id=r["id"])
        db.set_reason(None)
        return {"given_back": str(r["waiting"])}

    def _requisition_return(self, db, state, rec, data, pending):
        """Unopened containers go back to their lot. Opened ones become a lot of their own, in quarantine, for QA to decide."""
        p = state.principal
        require(p, "stock.move")
        row = next((x for x in db.all("requisition_issued_lots", record_id=rec["id"]) if str(x["lot_id"]) == str(data.get("lot_id"))), None)
        if row is None:
            raise self._bad("lot_id", "Choose a lot issued on this requisition.")
        quantity = self._qty(data)  # type: ignore[attr-defined]
        if quantity > dec(row["still_out"]):
            raise self._bad("quantity", f"Only {row['still_out']} {row['unit']} of this lot are out.", "more_than_issued")
        reason = self._text(data, "reason", "The reason")
        if not data.get("opened"):
            lot = self._record(db, "lots", row["lot_id"])
            return self._move(db, p, lot, "return", quantity, f"Returned from {rec['number']}", reason=reason,  # type: ignore[attr-defined]
                              reference=rec["number"], requisition_line_id=row["line_id"])
        parent = self._record(db, "lots", row["lot_id"])
        m = db.must("get_material", record_id=parent["material_id"])
        db.set_reason(f"Opened containers returned from {rec['number']}: {reason}")
        lot = self._new_lot(db, p, m, {"expiry_date": parent["expiry_date"], "supplier_name": parent["supplier_name"], "supplier_lot": parent["supplier_lot"],
                                       "received_qty": quantity, "location": self._text(data, "location", "The quarantine location", 1), "reference": rec["number"]},
                            parent_lot_id=parent["id"], requisition_line_id=row["line_id"], supplier_id=parent["supplier_id"], unit_cost=parent["unit_cost"],
                            manufactured_on=parent["manufactured_on"], retest_date=parent["retest_date"])
        db.set_reason(None)
        return {"lot": lot["number"], "lot_id": lot["id"]}

    def _requisition_close(self, db, state, rec, data, pending):
        require(state.principal, "stock.move")
        if any(dec(r["waiting"]) > 0 for r in db.all("requisition_reservations", record_id=rec["id"])):
            raise Conflict("Issue what is reserved, or give it back, first.", code="still_reserved")
        return self._step(db, "close_requisition", "Requisition closed", record_id=rec["id"], row_version=self._version(rec, data), user_id=state.principal.user_id,
                          note=(data.get("note") or "").strip() or None)

    # ---- stocktakes ----------------------------------------------------------------------------------------
    def _create_stocktake(self, db: Db, p: Principal, data: dict) -> dict:
        db.set_reason("Stocktake opened")
        rec = db.must("create_stocktake", number=self._number(db, "stocktakes"), scope=data["scope"].strip(), user_id=p.user_id)
        location = (data.get("location") or "").strip()
        lines = db.all("fill_stocktake", record_id=rec["id"], location=self._place(db, location) if location else None, material_id=data.get("material_id"))
        db.set_reason(None)
        if not lines:
            raise Conflict("No lot with stock is in this area.", code="nothing_to_count")
        return rec

    def _stocktake_line(self, db: Db, rec: dict, data: dict) -> dict:
        row = next((x for x in db.all("stocktake_lines", record_id=rec["id"]) if str(x["id"]) == str(data.get("child_id"))), None)
        if row is None:
            raise self._bad("child_id", "The lot is not in this stocktake.")
        return row

    def _stocktake_count(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "stock.count")
        row = self._stocktake_line(db, rec, data)
        if rec["status"] != "open" or row["status"] not in ("to_count", "recount"):
            raise Conflict("This lot is counted already.", code="already_counted")
        db.set_reason("Stock counted")
        c = db.must("add_count", record_id=row["lot_id"], counted_qty=data["counted_qty"], counted_by=p.user_id)
        db.must("link_count", record_id=rec["id"], child_id=row["id"], count_id=c["id"])
        db.set_reason(None)
        return {"status": c["status"]}

    def _stocktake_resolve(self, db, state, rec, data, pending):
        row = self._stocktake_line(db, rec, data)
        if row["count_id"] is None:
            raise Conflict("Count the lot first.", code="count_incomplete")
        return self._lot_resolve_count(db, state, self._record(db, "lots", row["lot_id"]),  # type: ignore[attr-defined]
                                       {**data, "child_id": row["count_id"], "row_version": row["count_version"]}, pending)

    def _stocktake_finish(self, db: Db, p: Principal, rec: dict, data: dict, status: str, note: str | None) -> dict:
        require(p, "stock.count")
        if status == "closed" and any(x["status"] not in ("matched", "adjusted") for x in db.all("stocktake_lines", record_id=rec["id"])):
            raise Conflict("Count every lot and resolve every difference first.", code="count_incomplete")
        return self._step(db, "finish_stocktake", f"Stocktake {status}", record_id=rec["id"], row_version=self._version(rec, data), status=status, note=note, user_id=p.user_id)

    def _stocktake_close(self, db, state, rec, data, pending):
        return self._stocktake_finish(db, state.principal, rec, data, "closed", (data.get("note") or "").strip() or None)

    def _stocktake_cancel(self, db, state, rec, data, pending):
        return self._stocktake_finish(db, state.principal, rec, data, "cancelled", self._text(data, "reason", "The reason"))

    # ---- materials: levels, sources, prices, documents ------------------------------------------------------
    def _material_planning(self, db, state, rec, data, pending):
        require(state.principal, "material.manage")
        low, order, high = (data.get(k) for k in ("min_stock", "reorder_level", "max_stock"))
        if (low is not None and order is not None and low > order) or (order is not None and high is not None and order > high) \
                or (low is not None and high is not None and low > high):
            raise self._bad("reorder_level", "The minimum is not above the reorder level, and that is not above the maximum.")
        return self._step(db, "plan_material", self._text(data, "reason", "The reason"), record_id=rec["id"], row_version=self._version(rec, data),
                          category=(data.get("category") or "").strip(), description=(data.get("description") or "").strip(), storage_class=data.get("storage_class"),
                          min_stock=low, reorder_level=order, max_stock=high, lead_time_days=data.get("lead_time_days"))

    def _source_propose(self, db, state, rec, data, pending):
        if not can(state.principal, "purchase.manage"):
            require(state.principal, "material.manage")
        db.set_reason("Supplier proposed for the material")
        out = db.must("propose_source", record_id=rec["id"], supplier_id=data["supplier_id"], manufacturer=(data.get("manufacturer") or "").strip(), user_id=state.principal.user_id)
        db.set_reason(None)
        return out

    def _source(self, db: Db, rec: dict, data: dict) -> dict:
        row = db.one("get_material_source", record_id=rec["id"], child_id=data["child_id"])
        if row is None:
            raise self._bad("child_id", "The source was not found.")
        return row

    def _source_approve(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "source.approve")
        x = self._source(db, rec, data)
        if x["proposed_by"] == p.user_id:
            raise SegregationOfDuties("A source is approved by someone other than its proposer.")
        sig = self._sign(db, state, "stock.material_source", x["id"], x["row_version"], "approved",
                         {"material": rec["code"], "supplier": x["supplier_name"], "manufacturer": x["manufacturer"]}, None, data, pending)
        if sig is None:
            return None
        return self._step(db, "decide_source", f"{x['supplier_name']} approved for {rec['code']}", child_id=x["id"], row_version=x["row_version"], status="approved",
                          reason=None, user_id=p.user_id, signature_id=sig["id"])

    def _source_withdraw(self, db, state, rec, data, pending):
        require(state.principal, "source.approve")
        x = self._source(db, rec, data)
        reason = self._text(data, "reason", "The reason")
        return self._step(db, "decide_source", f"Source withdrawn: {reason}", child_id=x["id"], row_version=x["row_version"], status="withdrawn", reason=reason,
                          user_id=state.principal.user_id, signature_id=None)

    def _material_price(self, db, state, rec, data, pending):
        require(state.principal, "price.manage")
        if rec["kind"] != "finished":
            raise Conflict("Only finished product has a sales price.", code="not_for_sale")
        valid_from = data.get("valid_from") or dt.date.today()
        db.set_reason("Sales price set")
        out = db.must("set_price", record_id=rec["id"], unit_price=data["unit_price"], currency=self._currency(db), valid_from=valid_from, user_id=state.principal.user_id)
        db.set_reason(None)
        return out

    def documents(self, db: Db, p: Principal, record_id: Any = None) -> list[dict]:
        """Linked documents the person may read; none while the documents module is off."""
        if not db.scalar("module_enabled", code="documents"):
            return []
        return [d for d in db.all("linked_documents", record_id=record_id) if can(p, "docs.read", d["department_id"])]

    def link_document(self, db: Db, p: Principal, subject: str, record_id: Any, document_id: Any) -> dict:
        require(p, "location.manage")
        doc = next((d for d in db.all("choose_documents") if str(d["id"]) == str(document_id)), None)
        if doc is None or not can(p, "docs.read", doc["department_id"]):
            raise Invalid("Choose a document with an effective version.", code="bad_record", details={"fields": {"document_id": "Choose a document."}})
        db.set_reason("Document linked")
        out = db.must("link_document", subject=subject, record_id=record_id, document_id=document_id, user_id=p.user_id)
        db.set_reason(None)
        return out

    def end_link(self, db: Db, p: Principal, child_id: Any, reason: str) -> dict:
        require(p, "location.manage")
        db.set_reason(f"Document link ended: {reason}")
        out = db.one("unlink_document", child_id=child_id)
        db.set_reason(None)
        if out is None:
            raise Conflict("The link has ended already.", code="record_locked")
        return out

    def _link_step(self, subject: str):
        def link(db, state, rec, data, pending):
            return self.link_document(db, state.principal, subject, rec["id"], data["document_id"])
        return link

    def _unlink_step(self, db, state, rec, data, pending):
        return self.end_link(db, state.principal, data["child_id"], self._text(data, "reason", "The reason"))
