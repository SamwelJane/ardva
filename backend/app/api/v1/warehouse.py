"""/api/v1/warehouse/{kind}: materials, lots (with their movements, counts and
serial numbers), dispatches, and the records of supply_models.py. Fixed
addresses: verify, scan, overview, stock, trace, reports, lookups, settings,
procedures, and a lot's label."""

from __future__ import annotations

import csv
import datetime as dt
import io
import uuid
from decimal import Decimal
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import Field

from app.api import schemas as s
from app.api.deps import Services, services, token
from app.api.v1 import supply_models as m
from app.api.v1.admin import spreadsheet_safe
from app.api.v1.records_router import make_router
from app.services.common import log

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
    containers: int | None = Field(default=None, gt=0, le=1000000)
    manufactured_on: dt.date | None = None
    retest_date: dt.date | None = None
    return_number: str | None = Field(default=None, max_length=30)  # product back from a customer, which QA decided to put back in stock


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


CREATE: dict[str, type[s.Model]] = {"materials": MaterialIn, "lots": LotIn, "dispatches": DispatchIn, **m.CREATE}
STEPS: dict[tuple[str, str], type[s.Model]] = {
    ("materials", "update"): MaterialUpdate,
    ("lots", "release"): Release, ("lots", "reject"): SignedReason, ("lots", "block"): SignedReason,
    ("lots", "issue"): Move, ("lots", "return"): Move, ("lots", "transfer"): Transfer, ("lots", "destroy"): Move,
    ("lots", "count"): Count, ("lots", "resolve_count"): ResolveCount, ("lots", "witness"): Witness,
    ("dispatches", "pick"): Plain, ("dispatches", "ship"): Versioned, ("dispatches", "cancel"): Cancel,
    ("lots", "commission"): Commission, ("lots", "decommission"): Decommission,
    **m.STEPS,
}


def _csv(rows: list[dict[str, Any]]) -> str:
    out = io.StringIO()
    writer = csv.writer(out)
    columns = [c for c in (rows[0] if rows else {}) if not c.startswith("_")]
    writer.writerow(columns)
    for row in rows:
        writer.writerow([spreadsheet_safe(row.get(c)) for c in columns])  # nosemgrep: csv-writer-injection
    return out.getvalue()


def _fixed_routes(router: APIRouter) -> None:
    @router.get("/verify", tags=["warehouse"])
    def verify(gtin: str, serial: str, request: Request, svc: Services = Depends(services)):
        """Checks a pack's GTIN and serial number."""
        with svc.auth.request(token(request)) as (db, st):
            return svc.warehouse.verify(db, st.principal, gtin.strip(), serial)

    @router.get("/overview")
    def overview(request: Request, svc: Services = Depends(services)):
        with svc.auth.request(token(request)) as (db, st):
            return svc.warehouse.overview(db, st.principal)

    @router.get("/stock")
    def stock(request: Request, svc: Services = Depends(services)):
        """One row a material: physical stock and the parts it consists of."""
        with svc.auth.request(token(request)) as (db, st):
            return svc.warehouse.stock(db, st.principal)

    @router.get("/trace")
    def trace(request: Request, ref: str = Query(max_length=60), svc: Services = Depends(services)):
        with svc.auth.request(token(request)) as (db, st):
            return svc.warehouse.trace(db, st.principal, ref)

    @router.get("/scan")
    def scan(request: Request, code: str = Query(max_length=200), svc: Services = Depends(services)):
        with svc.auth.request(token(request)) as (db, st):
            return svc.warehouse.scan(db, st.principal, code)

    @router.get("/reports")
    def reports(request: Request, svc: Services = Depends(services)):
        with svc.auth.request(token(request)) as (db, st):
            svc.warehouse._read(db, st.principal)
            return svc.warehouse.report_list()

    @router.get("/reports/{code}")
    def report(code: str, request: Request, date_from: dt.date | None = None, date_to: dt.date | None = None,
               format: Literal["json", "csv"] = "json", svc: Services = Depends(services)):
        """One report. As a file it is recorded in the audit trail, because it leaves the system."""
        with svc.auth.request(token(request)) as (db, st):
            out = svc.warehouse.report(db, st.principal, code, date_from, date_to)
            if format == "json":
                return out
            log(db, "REPORT_EXPORTED", table="stock.report", record=code, details={"rows": len(out["rows"]), "date_from": out["date_from"], "date_to": out["date_to"]})
        return Response("\ufeff" + _csv(out["rows"]), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{code}-{dt.date.today():%Y%m%d}.csv"'})

    @router.get("/lookups/{name}")
    def lookups(name: str, request: Request, svc: Services = Depends(services)):
        with svc.auth.request(token(request)) as (db, st):
            return svc.warehouse.lookups(db, st.principal, name)

    @router.get("/settings")
    def get_settings(request: Request, svc: Services = Depends(services)):
        with svc.auth.request(token(request)) as (db, st):
            return svc.warehouse.settings(db, st.principal)

    @router.post("/settings")
    def save_settings(body: m.SettingsIn, request: Request, svc: Services = Depends(services)):
        with svc.auth.request(token(request)) as (db, st):
            return svc.warehouse.save_settings(db, st.principal, body.model_dump())

    @router.get("/procedures")
    def procedures(request: Request, svc: Services = Depends(services)):
        with svc.auth.request(token(request)) as (db, st):
            return svc.warehouse.procedures(db, st.principal)

    @router.post("/procedures", status_code=201)
    def add_procedure(body: m.ProcedureIn, request: Request, svc: Services = Depends(services)):
        with svc.auth.request(token(request)) as (db, st):
            svc.warehouse._read(db, st.principal)
            return svc.warehouse.link_document(db, st.principal, body.subject, None, body.document_id)

    @router.post("/procedures/{link_id}/end")
    def end_procedure(link_id: uuid.UUID, body: m.EndLink, request: Request, svc: Services = Depends(services)):
        with svc.auth.request(token(request)) as (db, st):
            svc.warehouse._read(db, st.principal)
            return svc.warehouse.end_link(db, st.principal, link_id, body.reason)

    @router.get("/lots/{record_id}/label")
    def label(record_id: uuid.UUID, request: Request, svc: Services = Depends(services)):
        with svc.auth.request(token(request)) as (db, st):
            name, data = svc.warehouse.label(db, st.principal, record_id)
        return Response(data, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{name}"'})


router = make_router("/api/v1/warehouse", "warehouse", "warehouse", CREATE, STEPS, before=_fixed_routes)
