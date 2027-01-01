"""What the second part of the warehouse API accepts: locations, receipts, requisitions, stocktakes, purchasing, customers, orders, invoices."""

from __future__ import annotations

import datetime as dt
import uuid
from decimal import Decimal
from typing import Literal

from pydantic import Field

from app.api import schemas as s

Qty = Field(gt=0, max_digits=14, decimal_places=3)
Money = Field(ge=0, max_digits=14, decimal_places=4)
Zone = Literal["general", "quarantine", "released", "rejected", "returns", "dispatch"]
Storage = Literal["ambient", "cool", "cold", "frozen"]


class Versioned(s.Model):
    row_version: int


class Signed(Versioned):
    signature: s.SignedIn


class Reasoned(Versioned):
    reason: str = s.Reason


class SignedReason(Signed):
    reason: str = s.Reason


class Noted(Versioned):
    note: str | None = Field(default=None, max_length=1000)


class Child(s.Model):
    child_id: uuid.UUID


class ChildReason(Child):
    reason: str = s.Reason


# ---- settings, documents -------------------------------------------------------------------------------
class SettingsIn(Reasoned):
    currency: str | None = Field(default=None, pattern=r"^[A-Za-z]{3}$")
    require_purchase_order: bool
    require_requisition: bool
    require_sales_order: bool
    over_receipt_pct: Decimal = Field(ge=0, le=20, max_digits=4, decimal_places=1)


class LinkDocument(s.Model):
    document_id: uuid.UUID


class ProcedureIn(LinkDocument):
    subject: Literal["receiving", "storage", "stocktaking", "dispensing", "dispatch", "returns"]


class EndLink(s.Model):
    reason: str = s.Reason


# ---- locations, materials ----------------------------------------------------------------------------------
class LocationFields(s.Model):
    name: str = Field(min_length=2, max_length=120)
    zone: Zone
    storage_class: Storage | None = None
    restricted: bool = False
    capacity: int | None = Field(default=None, gt=0, le=100000)
    point_id: uuid.UUID | None = None


class LocationIn(LocationFields):
    code: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9.-]{0,29}$")


class LocationUpdate(LocationFields, Reasoned):
    active: bool = True


class Planning(Reasoned):
    category: str | None = Field(default=None, max_length=80)
    description: str | None = Field(default=None, max_length=1000)
    storage_class: Storage | None = None
    min_stock: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=3)
    reorder_level: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=3)
    max_stock: Decimal | None = Field(default=None, gt=0, max_digits=14, decimal_places=3)
    lead_time_days: int | None = Field(default=None, ge=0, le=730)


class ProposeSource(s.Model):
    supplier_id: uuid.UUID
    manufacturer: str | None = Field(default=None, max_length=200)


class SignedChild(Child):
    signature: s.SignedIn


class SetPrice(s.Model):
    unit_price: Decimal = Money
    valid_from: dt.date | None = None


class Retest(Signed):
    retest_date: dt.date
    note: str = s.Reason


# ---- receipts --------------------------------------------------------------------------------------------------
class ReceiptLine(s.Model):
    material_id: uuid.UUID
    received_qty: Decimal = Qty
    containers: int | None = Field(default=None, gt=0, le=1000000)
    supplier_lot: str | None = Field(default=None, max_length=60)
    manufactured_on: dt.date | None = None
    expiry_date: dt.date | None = None
    retest_date: dt.date | None = None
    location: str = Field(min_length=1, max_length=60)


class Delivery(s.Model):
    delivery_note: str | None = Field(default=None, max_length=60)
    vehicle: str | None = Field(default=None, max_length=60)
    arrival_temp: Decimal | None = Field(default=None, ge=-100, le=100, max_digits=5, decimal_places=1)
    lines: list[ReceiptLine] = Field(min_length=1, max_length=100)


class ReceiptIn(Delivery):
    supplier_id: uuid.UUID | None = None
    supplier_name: str | None = Field(default=None, max_length=200)


class ReceiveOrder(Delivery, Versioned):
    pass


class Inspect(Versioned):
    packaging_intact: bool
    labels_match: bool
    quantity_right: bool
    certificate_received: bool
    transport_right: bool
    inspection_note: str | None = Field(default=None, max_length=1000)
    deviation_ref: str | None = Field(default=None, max_length=30)


# ---- requisitions, stocktakes --------------------------------------------------------------------------------------
class AskLine(s.Model):
    material_id: uuid.UUID
    quantity: Decimal = Qty


class RequisitionIn(s.Model):
    purpose: Literal["production", "packing", "laboratory", "development", "maintenance", "other"]
    batch_ref: str | None = Field(default=None, max_length=60)
    needed_on: dt.date
    note: str | None = Field(default=None, max_length=500)
    lines: list[AskLine] = Field(min_length=1, max_length=50)


class IssueReserved(Child):
    quantity: Decimal | None = Field(default=None, gt=0, max_digits=14, decimal_places=3)


class ReturnIssued(s.Model):
    lot_id: uuid.UUID
    quantity: Decimal = Qty
    opened: bool = False
    location: str | None = Field(default=None, max_length=60)
    reason: str = s.Reason


class StocktakeIn(s.Model):
    scope: str = Field(min_length=2, max_length=200)
    location: str | None = Field(default=None, max_length=60)
    material_id: uuid.UUID | None = None


class CountLine(Child):
    counted_qty: Decimal = Field(ge=0, max_digits=14, decimal_places=3)


class ResolveLine(ChildReason):
    adjust: bool


# ---- purchasing ------------------------------------------------------------------------------------------------------
class PurchaseRequestIn(s.Model):
    material_id: uuid.UUID
    quantity: Decimal = Qty
    needed_on: dt.date
    justification: str = s.Reason


class PurchaseLine(AskLine):
    unit_price: Decimal = Money
    request_id: uuid.UUID | None = None


class PurchaseChange(Versioned):
    expected_on: dt.date
    terms: str | None = Field(default=None, max_length=500)
    lines: list[PurchaseLine] = Field(min_length=1, max_length=100)


class PurchaseOrderIn(s.Model):
    supplier_id: uuid.UUID
    expected_on: dt.date
    terms: str | None = Field(default=None, max_length=500)
    lines: list[PurchaseLine] = Field(min_length=1, max_length=100)


# ---- customers, quotations, orders, invoices ------------------------------------------------------------------------------
class CustomerIn(s.Model):
    name: str = Field(min_length=2, max_length=200)
    kind: Literal["wholesaler", "pharmacy", "hospital", "government", "export", "other"]
    address: str = Field(min_length=3, max_length=500)
    contact: str | None = Field(default=None, max_length=200)
    licence_no: str | None = Field(default=None, max_length=80)
    licence_expiry: dt.date | None = None
    payment_days: int = Field(default=30, ge=0, le=365)


class CustomerUpdate(CustomerIn, Reasoned):
    pass


class CustomerApprove(Signed):
    approval_basis: str = Field(min_length=10, max_length=1000)
    next_review: dt.date


class SaleLine(AskLine):
    unit_price: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=4)  # empty: the price list


class QuotationIn(s.Model):
    customer_id: uuid.UUID
    valid_until: dt.date
    note: str | None = Field(default=None, max_length=500)
    lines: list[SaleLine] = Field(min_length=1, max_length=100)


class OrderFields(s.Model):
    customer_ref: str | None = Field(default=None, max_length=60)
    requested_on: dt.date
    deliver_to: str = Field(min_length=3, max_length=500)


class OrderIn(OrderFields):
    customer_id: uuid.UUID
    lines: list[SaleLine] = Field(min_length=1, max_length=100)


class AcceptQuotation(OrderFields, Versioned):
    pass


class DispatchLine(IssueReserved):
    pass


class Pack(Versioned):
    packages: int = Field(gt=0, le=100000)
    pack_note: str | None = Field(default=None, max_length=500)


class Ship(Versioned):
    carrier: str | None = Field(default=None, max_length=120)
    vehicle: str | None = Field(default=None, max_length=60)
    transport_note: str | None = Field(default=None, max_length=500)


class Deliver(Versioned):
    delivered_on: dt.date
    delivered_to: str = Field(min_length=2, max_length=200)
    delivery_ok: bool
    note: str | None = Field(default=None, max_length=1000)


class InvoiceIn(s.Model):
    dispatch_id: uuid.UUID
    tax_pct: Decimal = Field(ge=0, le=100, max_digits=5, decimal_places=2)


class Pay(Versioned):
    amount: Decimal = Field(gt=0, max_digits=16, decimal_places=2)
    paid_on: dt.date
    reference: str = Field(min_length=2, max_length=120)


CREATE: dict[str, type[s.Model]] = {
    "locations": LocationIn, "receipts": ReceiptIn, "requisitions": RequisitionIn, "stocktakes": StocktakeIn, "purchase_requests": PurchaseRequestIn,
    "purchase_orders": PurchaseOrderIn, "customers": CustomerIn, "quotations": QuotationIn, "orders": OrderIn, "invoices": InvoiceIn,
}
STEPS: dict[tuple[str, str], type[s.Model]] = {
    ("lots", "retest"): Retest,
    ("materials", "planning"): Planning, ("materials", "propose_source"): ProposeSource, ("materials", "approve_source"): SignedChild,
    ("materials", "withdraw_source"): ChildReason, ("materials", "set_price"): SetPrice, ("materials", "link_document"): LinkDocument,
    ("materials", "unlink_document"): ChildReason,
    ("locations", "update"): LocationUpdate, ("locations", "link_document"): LinkDocument, ("locations", "unlink_document"): ChildReason,
    ("receipts", "inspect"): Inspect,
    ("requisitions", "approve"): Signed, ("requisitions", "reject"): Reasoned, ("requisitions", "cancel"): Reasoned, ("requisitions", "reserve"): s.Model,
    ("requisitions", "issue"): IssueReserved, ("requisitions", "give_back"): ChildReason, ("requisitions", "return"): ReturnIssued, ("requisitions", "close"): Noted,
    ("stocktakes", "count"): CountLine, ("stocktakes", "resolve"): ResolveLine, ("stocktakes", "close"): Noted, ("stocktakes", "cancel"): Reasoned,
    ("purchase_requests", "approve"): Noted, ("purchase_requests", "reject"): Reasoned, ("purchase_requests", "cancel"): Reasoned,
    ("purchase_orders", "update"): PurchaseChange, ("purchase_orders", "submit"): Versioned, ("purchase_orders", "return"): Reasoned,
    ("purchase_orders", "approve"): Signed, ("purchase_orders", "receive"): ReceiveOrder, ("purchase_orders", "close"): Reasoned, ("purchase_orders", "cancel"): Reasoned,
    ("customers", "update"): CustomerUpdate, ("customers", "approve"): CustomerApprove, ("customers", "suspend"): SignedReason,
    ("quotations", "accept"): AcceptQuotation, ("quotations", "decline"): Reasoned,
    ("orders", "approve"): Signed, ("orders", "reject"): Reasoned, ("orders", "cancel"): Reasoned, ("orders", "complete"): Reasoned, ("orders", "dispatch"): DispatchLine,
    ("dispatches", "pack"): Pack, ("dispatches", "ship"): Ship, ("dispatches", "deliver"): Deliver,
    ("invoices", "pay"): Pay, ("invoices", "void"): Reasoned,
}
