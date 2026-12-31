"""/api/v1/warehouse/{kind}: materials, lots (with their movements, counts and
serial numbers) and dispatches; /api/v1/warehouse/verify checks a pack."""

from __future__ import annotations

import datetime as dt
import uuid
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import Field

from app.api import schemas as s
from app.api.deps import Services, services, token
from app.api.v1.records_router import make_router

Qty = Field(gt=0, max_digits=14, decimal_places=3)


class Versioned(s.Model):
    row_version: int


class Signed(Versioned):
    signature: s.SignedIn


class MaterialIn(s.Model):
    code: str = Field(min_length=2, max_length=30)
    name: str = Field(min_length=2, max_length=200)
    kind: Literal["active_substance", "excipient", "packaging", "intermediate", "finished", "other"]
    unit: Literal["kg", "g", "mg", "l", "ml", "units", "packs"]
    storage: str = Field(default="", max_length=200)
    shelf_life_months: int = Field(ge=1, le=120)
    controlled: bool = False
    gtin: str | None = Field(default=None, max_length=14)


class LotIn(s.Model):
    material_code: str = Field(min_length=2, max_length=30)
    supplier_name: str = Field(default="", max_length=200)
    supplier_lot: str = Field(default="", max_length=60)
    received_qty: Decimal = Qty
    expiry_date: dt.date | None = None
    location: str = Field(min_length=1, max_length=60)
    delivery_note: str | None = Field(default=None, max_length=60)


class DispatchIn(s.Model):
    customer: str = Field(min_length=2, max_length=200)
    order_ref: str = Field(default="", max_length=60)
    material_code: str = Field(min_length=2, max_length=30)
    quantity: Decimal = Qty


class MaterialUpdate(Versioned):
    name: str = Field(min_length=2, max_length=200)
    storage: str = Field(default="", max_length=200)
    shelf_life_months: int = Field(ge=1, le=120)
    active: bool = True
    gtin: str | None = Field(default=None, max_length=14)  # empty keeps the current GTIN
    reason: str = s.Reason


class Release(Signed):
    note: str | None = Field(default=None, max_length=500)


class SignedReason(Signed):
    reason: str = s.Reason


class Move(Versioned):
    quantity: Decimal = Qty
    reference: str | None = Field(default=None, max_length=100)
    reason: str | None = Field(default=None, max_length=500)


class Transfer(Versioned):
    location: str = Field(min_length=1, max_length=60)


class Count(s.Model):
    counted_qty: Decimal = Field(ge=0, max_digits=14, decimal_places=3)


class ResolveCount(s.Model):
    child_id: uuid.UUID
    row_version: int
    adjust: bool
    reason: str = s.Reason


class Witness(s.Model):
    child_id: uuid.UUID
    signature: s.SignedIn


class Plain(s.Model):
    pass


class Commission(s.Model):
    count: int = Field(ge=1, le=50000)


class Decommission(s.Model):
    serial: str = Field(min_length=8, max_length=20)
    reason: str = s.Reason


class Cancel(Versioned):
    reason: str = s.Reason


CREATE: dict[str, type[s.Model]] = {"materials": MaterialIn, "lots": LotIn, "dispatches": DispatchIn}
STEPS: dict[tuple[str, str], type[s.Model]] = {
    ("materials", "update"): MaterialUpdate,
    ("lots", "release"): Release, ("lots", "reject"): SignedReason, ("lots", "block"): SignedReason,
    ("lots", "issue"): Move, ("lots", "return"): Move, ("lots", "transfer"): Transfer, ("lots", "destroy"): Move,
    ("lots", "count"): Count, ("lots", "resolve_count"): ResolveCount, ("lots", "witness"): Witness,
    ("dispatches", "pick"): Plain, ("dispatches", "ship"): Versioned, ("dispatches", "cancel"): Cancel,
    ("lots", "commission"): Commission, ("lots", "decommission"): Decommission,
}


def _verify_route(router: APIRouter) -> None:
    @router.get("/verify", tags=["warehouse"])
    def verify(gtin: str, serial: str, request: Request, svc: Services = Depends(services)):
        """Checks a pack's GTIN and serial number."""
        with svc.auth.request(token(request)) as (db, st):
            return svc.warehouse.verify(db, st.principal, gtin.strip(), serial)


router = make_router("/api/v1/warehouse", "warehouse", "warehouse", CREATE, STEPS, before=_verify_route)
