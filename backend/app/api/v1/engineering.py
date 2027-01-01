"""/api/v1/engineering/{kind}: assets (with maintenance plans), calibrations,
qualifications, work orders, monitoring points, cleaning, pest control
stations and waste, and the records of eng_models.py. Fixed addresses:
reliability, overview, calendar, utilities, reports, lookups, scan,
procedures, and an asset's label."""

from __future__ import annotations

import datetime as dt
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import Field

from app.api import schemas as s
from app.api.deps import Services, services, token
from app.api.v1 import eng_models as m
from app.api.v1.records_router import make_router
from app.api.v1.warehouse import _csv
from app.services.common import log


class Versioned(s.Model):
    row_version: int


class Signed(Versioned):
    signature: s.SignedIn


class AssetIn(s.Model):
    number: str = Field(min_length=2, max_length=30)
    name: str = Field(min_length=2, max_length=200)
    kind: Literal["equipment", "instrument", "utility", "room", "computer_system", "tooling"]
    location: str = Field(min_length=1, max_length=100)
    department_id: uuid.UUID | None = None
    manufacturer: str | None = Field(default=None, max_length=100)
    model: str | None = Field(default=None, max_length=100)
    serial_no: str | None = Field(default=None, max_length=100)
    gmp_critical: bool
    calibration_days: int | None = Field(default=None, ge=7, le=1830)
    area_id: uuid.UUID | None = None


class Point(s.Model):
    point: str | None = Field(default=None, max_length=60)
    nominal: float
    as_found: float
    as_left: float | None = None
    tolerance: float = Field(gt=0)
    unit: str | None = Field(default=None, max_length=20)


class CalibrationIn(s.Model):
    asset_number: str = Field(min_length=2, max_length=30)
    points: list[Point] = Field(min_length=1, max_length=50)
    standard_ref: str | None = Field(default=None, max_length=200)  # written by hand; a registered standard writes its own
    standard_id: uuid.UUID | None = None
    provider_id: uuid.UUID | None = None
    certificate_ref: str | None = Field(default=None, max_length=100)
    method_ref: str | None = Field(default=None, max_length=100)
    performed_on: dt.date
    deviation_ref: str | None = Field(default=None, max_length=30)


class QualificationIn(s.Model):
    asset_number: str = Field(min_length=2, max_length=30)
    stage: Literal["dq", "iq", "oq", "pq", "requalification"]
    protocol_ref: str = Field(min_length=3, max_length=100)
    report_ref: str = Field(min_length=3, max_length=100)
    executed_on: dt.date
    outcome: Literal["pass", "pass_with_deviations", "fail"]
    deviations: list[str] = Field(default=[], max_length=50)
    valid_until: dt.date | None = None
    summary: str = Field(min_length=1, max_length=5000)


class WorkOrderIn(s.Model):
    asset_number: str = Field(min_length=2, max_length=30)
    kind: Literal["breakdown", "corrective", "modification"]
    description: str = Field(min_length=1, max_length=2000)
    priority: Literal["low", "normal", "high", "urgent"]
    failed_at: dt.datetime | None = None
    change_ref: str | None = Field(default=None, max_length=30)


class AssetUpdate(Versioned):
    name: str = Field(min_length=2, max_length=200)
    location: str = Field(min_length=1, max_length=100)
    manufacturer: str | None = Field(default=None, max_length=100)
    model: str | None = Field(default=None, max_length=100)
    serial_no: str | None = Field(default=None, max_length=100)
    calibration_days: int | None = Field(default=None, ge=7, le=1830)
    reason: str = s.Reason


class AssetStatus(Versioned):
    status: Literal["active", "out_of_service", "retired"]
    reason: str = s.Reason
    signature: s.SignedIn | None = None  # needed to bring a GMP-critical asset back into service


class AddPlan(s.Model):
    task: str = Field(min_length=1, max_length=500)
    interval_days: int = Field(ge=1, le=1830)
    next_due: dt.date
    kind: Literal["maintenance", "inspection"] = "maintenance"
    checklist: list[str] = Field(default=[], max_length=100)
    planned_hours: float | None = Field(default=None, gt=0, le=1000)
    permit_needed: bool = False
    document_id: uuid.UUID | None = None


class ChangePlan(AddPlan):
    child_id: uuid.UUID
    reason: str = s.Reason


class PlanChild(s.Model):
    child_id: uuid.UUID


class StopPlan(PlanChild):
    reason: str = s.Reason


class Review(Signed):
    approve: bool
    review_note: str | None = Field(default=None, max_length=1000)


class Decide(Signed):
    approve: bool
    approval_note: str | None = Field(default=None, max_length=1000)


class Complete(Versioned):
    work_done: str = Field(min_length=1, max_length=5000)
    parts_used: str | None = Field(default=None, max_length=1000)
    failure_cause: str | None = Field(default=None, max_length=1000)
    gmp_impact: bool | None = None
    service_ref: str | None = Field(default=None, max_length=100)


class Verify(Versioned):
    signature: s.SignedIn | None = None
    verify_note: str | None = Field(default=None, max_length=1000)


class ReturnWork(Versioned):
    verify_note: str = Field(min_length=1, max_length=1000)


class Cancel(Versioned):
    reason: str = s.Reason


class PointIn(s.Model):
    code: str = Field(min_length=2, max_length=30, pattern=r"^[A-Za-z0-9][A-Za-z0-9-]{1,29}$")
    name: str = Field(min_length=3, max_length=200)
    area: str = Field(min_length=1, max_length=100)
    grade: Literal["A", "B", "C", "D", "CNC", "utility"]
    kind: Literal["viable", "non_viable", "temperature", "humidity", "pressure", "conductivity", "toc", "water_micro", "endotoxin",
                  "air_quality", "other"]
    unit: str = Field(min_length=1, max_length=30)
    direction: Literal["upper", "lower", "both"]
    alert_low: float | None = None
    alert_high: float | None = None
    action_low: float | None = None
    action_high: float | None = None
    frequency_days: int = Field(ge=1, le=366)
    asset_number: str | None = Field(default=None, max_length=30)
    area_id: uuid.UUID | None = None


class CleaningIn(s.Model):
    asset_number: str = Field(min_length=2, max_length=30)
    cleaning_type: Literal["routine", "change_over", "major", "after_maintenance"]
    previous_product: str | None = Field(default=None, max_length=200)
    sop_ref: str = Field(min_length=3, max_length=60)
    agent: str | None = Field(default=None, max_length=200)
    hold_hours: int = Field(ge=1, le=2160)


class StationIn(s.Model):
    code: str = Field(min_length=2, max_length=30, pattern=r"^[A-Za-z0-9][A-Za-z0-9-]{1,29}$")
    location: str = Field(min_length=2, max_length=200)
    kind: Literal["rodent_bait", "rodent_trap", "insect_light", "glue_board", "pheromone"]
    zone: Literal["external", "internal_non_gmp", "internal_gmp"]
    check_days: int | None = Field(default=None, ge=1, le=366)
    area_id: uuid.UUID | None = None


class WasteIn(s.Model):
    category: Literal["hazardous_chemical", "pharmaceutical", "biological", "controlled_drug", "general", "recyclable"]
    description: str = Field(min_length=3, max_length=500)
    quantity: float = Field(gt=0)
    unit: Literal["kg", "l", "units", "containers"]
    source_ref: str | None = Field(default=None, max_length=60)
    location: str = Field(min_length=2, max_length=100)


class Reading(s.Model):
    value: float
    sampled_at: dt.datetime | None = None
    comment: str | None = Field(default=None, max_length=500)


class Excursion(s.Model):
    child_id: uuid.UUID


class AssessExcursion(Excursion):
    assessment: str = Field(min_length=1, max_length=5000)
    deviation_ref: str | None = Field(default=None, max_length=30)


class CloseExcursion(Excursion):
    signature: s.SignedIn


class ReturnExcursion(Excursion):
    reason: str = s.Reason


class Active(Versioned):
    active: bool
    reason: str = s.Reason


class CheckCleaning(Versioned):
    clean: bool
    check_note: str | None = Field(default=None, max_length=1000)


class PestCheck(s.Model):
    activity: Literal["none", "low", "high"]
    count: int | None = Field(default=None, ge=0, le=100000)
    action: str | None = Field(default=None, max_length=1000)
    contractor_id: uuid.UUID | None = None
    report_ref: str | None = Field(default=None, max_length=100)


class HandOver(Versioned):
    contractor: str | None = Field(default=None, max_length=200)  # by name, or contractor_id from the supplier register
    contractor_id: uuid.UUID | None = None
    consignment_note: str | None = Field(default=None, max_length=60)


class CloseWaste(Versioned):
    certificate_ref: str | None = Field(default=None, max_length=60)


CREATE: dict[str, type[s.Model]] = {"assets": AssetIn, "calibrations": CalibrationIn, "qualifications": QualificationIn,
                                    "work_orders": WorkOrderIn, "points": PointIn, "cleanings": CleaningIn, "stations": StationIn,
                                    "waste": WasteIn, **m.CREATE}
STEPS: dict[tuple[str, str], type[s.Model]] = {
    ("assets", "update"): AssetUpdate, ("assets", "status"): AssetStatus, ("assets", "add_plan"): AddPlan,
    ("assets", "stop_plan"): StopPlan, ("assets", "raise_pm"): PlanChild,
    ("calibrations", "review"): Review, ("qualifications", "decide"): Decide,
    ("work_orders", "start"): Versioned, ("work_orders", "complete"): Complete, ("work_orders", "verify"): Verify,
    ("work_orders", "return"): ReturnWork, ("work_orders", "cancel"): Cancel,
    ("points", "record"): Reading, ("points", "assess"): AssessExcursion, ("points", "close"): CloseExcursion,
    ("points", "return"): ReturnExcursion, ("points", "active"): Active,
    ("cleanings", "check"): CheckCleaning, ("stations", "check"): PestCheck, ("stations", "active"): Active,
    ("waste", "hand_over"): HandOver, ("waste", "close"): CloseWaste, ("assets", "change_plan"): ChangePlan, **m.STEPS,
}


def _extra(router: APIRouter) -> None:
    @router.get("/reliability", tags=["engineering"])
    def reliability(request: Request, months: int = 12, svc: Services = Depends(services)):
        """MTBF, MTTR, availability and, from five breakdowns, a Weibull fit per asset."""
        with svc.auth.request(token(request)) as (db, st):
            return svc.engineering.reliability(db, st.principal, max(1, min(months, 60)))

    @router.get("/overview")
    def overview(request: Request, svc: Services = Depends(services)):
        with svc.auth.request(token(request)) as (db, st):
            return svc.engineering.overview(db, st.principal)

    @router.get("/calendar")
    def calendar(date_from: dt.date, date_to: dt.date, request: Request, svc: Services = Depends(services)):
        """What is due in the period, and separately everything that is late."""
        with svc.auth.request(token(request)) as (db, st):
            return svc.engineering.calendar(db, st.principal, date_from, date_to)

    @router.get("/utilities")
    def utilities(request: Request, svc: Services = Depends(services)):
        with svc.auth.request(token(request)) as (db, st):
            return svc.engineering.utilities(db, st.principal)

    @router.get("/scan")
    def scan(request: Request, code: str = Query(max_length=200), svc: Services = Depends(services)):
        with svc.auth.request(token(request)) as (db, st):
            return svc.engineering.scan(db, st.principal, code)

    @router.get("/reports")
    def reports(request: Request, svc: Services = Depends(services)):
        with svc.auth.request(token(request)) as (db, st):
            return svc.engineering.report_list(db, st.principal)

    @router.get("/reports/{code}")
    def report(code: str, request: Request, date_from: dt.date | None = None, date_to: dt.date | None = None,
               format: Literal["json", "csv"] = "json", svc: Services = Depends(services)):
        """One report. As a file it is recorded in the audit trail, because it leaves the system."""
        with svc.auth.request(token(request)) as (db, st):
            out = svc.engineering.report(db, st.principal, code, date_from, date_to)
            if format == "json":
                return out
            log(db, "REPORT_EXPORTED", table="eng.report", record=code, details={"rows": len(out["rows"]), "date_from": out["date_from"], "date_to": out["date_to"]})
        return Response("\ufeff" + _csv(out["rows"]), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{code}-{dt.date.today():%Y%m%d}.csv"'})

    @router.get("/lookups/{name}")
    def lookups(name: str, request: Request, svc: Services = Depends(services)):
        with svc.auth.request(token(request)) as (db, st):
            return svc.engineering.lookups(db, st.principal, name)

    @router.get("/procedures")
    def procedures(request: Request, svc: Services = Depends(services)):
        with svc.auth.request(token(request)) as (db, st):
            return svc.engineering.procedures(db, st.principal)

    @router.post("/procedures", status_code=201)
    def add_procedure(body: m.ProcedureIn, request: Request, svc: Services = Depends(services)):
        with svc.auth.request(token(request)) as (db, st):
            svc.engineering._read(db, st.principal)
            return svc.engineering.link_document(db, st.principal, body.subject, None, body.model_dump())

    @router.post("/procedures/{link_id}/end")
    def end_procedure(link_id: uuid.UUID, body: m.Reason, request: Request, svc: Services = Depends(services)):
        with svc.auth.request(token(request)) as (db, st):
            svc.engineering._read(db, st.principal)
            return svc.engineering.end_link(db, st.principal, link_id, body.reason)

    @router.get("/assets/{record_id}/label")
    def label(record_id: uuid.UUID, request: Request, svc: Services = Depends(services)):
        with svc.auth.request(token(request)) as (db, st):
            name, data = svc.engineering.label(db, st.principal, record_id)
        return Response(data, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{name}"'})


router = make_router("/api/v1/engineering", "engineering", "engineering", CREATE, STEPS, before=_extra)
