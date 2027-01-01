"""/api/v1/production/{kind}: production orders, master batch records, batches,
specifications, samples, OOS investigations, the methods register, stability
studies, out-of-trend records, reagents and standards; and the overview,
schedules, reports, prints and settings around them."""

from __future__ import annotations

import datetime as dt
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Request, Response

from app.api.deps import Services, services, token
from app.api.v1 import production_models as m
from app.api.v1.records_router import make_router
from app.api.v1.warehouse import _csv
from app.services.common import log


def _pdf(name: str, data: bytes) -> Response:
    return Response(data, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{name}"'})


def _fixed_routes(router: APIRouter) -> None:
    @router.get("/trends")
    def trend_steps(request: Request, svc: Services = Depends(services)):
        """The value steps of approved master records, to choose a trend."""
        with svc.auth.request(token(request)) as (db, st):
            return svc.production.trend_steps(db, st.principal)

    @router.get("/trends/{code}/{seq}")
    def trend(code: str, seq: int, request: Request, svc: Services = Depends(services)):
        """Values of one step across batches with the control limits, Nelson rules and capability."""
        with svc.auth.request(token(request)) as (db, st):
            return svc.production.trend_chart(db, st.principal, code, seq)

    @router.get("/overview")
    def overview(request: Request, svc: Services = Depends(services)):
        with svc.auth.request(token(request)) as (db, st):
            return svc.production.overview(db, st.principal)

    @router.get("/schedule")
    def schedule(request: Request, date_from: dt.date | None = None, date_to: dt.date | None = None, svc: Services = Depends(services)):
        """Batches by line and day, planned and actual, and what is not planned yet."""
        with svc.auth.request(token(request)) as (db, st):
            return svc.production.schedule(db, st.principal, date_from, date_to)

    @router.get("/stability-schedule")
    def stability_schedule(request: Request, date_from: dt.date | None = None, date_to: dt.date | None = None, svc: Services = Depends(services)):
        with svc.auth.request(token(request)) as (db, st):
            return svc.production.stability_schedule(db, st.principal, date_from, date_to)

    @router.get("/instruments")
    def instruments(request: Request, svc: Services = Depends(services)):
        """Instruments of the engineering register and whether they may be used."""
        with svc.auth.request(token(request)) as (db, st):
            return svc.production.instruments(db, st.principal)

    @router.get("/lookups/{name}")
    def lookups(name: str, request: Request, svc: Services = Depends(services)):
        with svc.auth.request(token(request)) as (db, st):
            return svc.production.lookups(db, st.principal, name)

    @router.get("/reports")
    def reports(request: Request, svc: Services = Depends(services)):
        with svc.auth.request(token(request)) as (db, st):
            return svc.production.report_list(db, st.principal)

    @router.get("/reports/{code}")
    def report(code: str, request: Request, date_from: dt.date | None = None, date_to: dt.date | None = None,
               format: Literal["json", "csv"] = "json", svc: Services = Depends(services)):
        """One report. As a file it is recorded in the audit trail, because it leaves the system."""
        with svc.auth.request(token(request)) as (db, st):
            out = svc.production.report(db, st.principal, code, date_from, date_to)
            if format == "json":
                return out
            log(db, "REPORT_EXPORTED", table="prod.report", record=code, details={"rows": len(out["rows"]), "date_from": out["date_from"], "date_to": out["date_to"]})
        return Response("\ufeff" + _csv(out["rows"]), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{code}-{dt.date.today():%Y%m%d}.csv"'})

    @router.get("/settings")
    def get_settings(request: Request, svc: Services = Depends(services)):
        with svc.auth.request(token(request)) as (db, st):
            return svc.production.settings(db, st.principal)

    @router.post("/settings")
    def save_settings(body: m.SettingsIn, request: Request, svc: Services = Depends(services)):
        with svc.auth.request(token(request)) as (db, st):
            return svc.production.save_settings(db, st.principal, body.model_dump())

    @router.get("/procedures")
    def procedures(request: Request, svc: Services = Depends(services)):
        with svc.auth.request(token(request)) as (db, st):
            return svc.production.procedures(db, st.principal)

    @router.post("/procedures", status_code=201)
    def add_procedure(body: m.ProcedureIn, request: Request, svc: Services = Depends(services)):
        with svc.auth.request(token(request)) as (db, st):
            return svc.production.link_document(db, st.principal, body.subject, None, body.document_id)

    @router.post("/procedures/{link_id}/end")
    def end_procedure(link_id: uuid.UUID, body: m.EndLink, request: Request, svc: Services = Depends(services)):
        with svc.auth.request(token(request)) as (db, st):
            return svc.production.end_link(db, st.principal, link_id, body.reason)

    @router.get("/batches/{record_id}/print")
    def print_batch(record_id: uuid.UUID, request: Request, svc: Services = Depends(services)):
        with svc.auth.request(token(request)) as (db, st):
            name, data = svc.production.batch_record(db, st.principal, record_id)
        return _pdf(name, data)

    @router.get("/samples/{record_id}/certificate")
    def certificate(record_id: uuid.UUID, request: Request, svc: Services = Depends(services)):
        with svc.auth.request(token(request)) as (db, st):
            name, data = svc.production.certificate(db, st.principal, record_id)
        return _pdf(name, data)

    @router.get("/{kind}/{record_id}/label")
    def label(kind: Literal["samples", "reagents"], record_id: uuid.UUID, request: Request, svc: Services = Depends(services)):
        with svc.auth.request(token(request)) as (db, st):
            name, data = svc.production.label(db, st.principal, kind, record_id)
        return _pdf(name, data)

    @router.post("/{kind}/{record_id}/attachments", status_code=201)
    def attach(kind: Literal["batches", "samples", "reagents"], record_id: uuid.UUID, body: m.AttachIn, request: Request, svc: Services = Depends(services)):
        """Attaches a file uploaded before to a record. It stays with the record; nothing removes it."""
        with svc.auth.request(token(request)) as (db, st):
            return svc.production.attach(db, st.principal, kind, record_id, body.file_id, body.title)


router = make_router("/api/v1/production", "production", "production", m.CREATE, m.STEPS, before=_fixed_routes)
