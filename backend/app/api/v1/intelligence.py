"""/api/v1/analytics: the intelligence screens. The home page, the scorecard, findings, analysis, forecasts, questions, KPI
definitions, sources and quality of data, and saved views. Figures are read as the reporting role."""

from __future__ import annotations

import csv
import datetime as dt
import io
import re
import uuid
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import Field

from app.api import schemas as s
from app.api.deps import Services, services, token
from app.services.common import Pending, log

from .admin import spreadsheet_safe

router = APIRouter(prefix="/api/v1/analytics", tags=["analytics"])


class DefinitionIn(s.Model):
    purpose: str = Field(max_length=1000)
    owner_id: uuid.UUID
    department_id: uuid.UUID | None = None
    warning_value: float | None = Field(default=None, allow_inf_nan=False)
    critical_value: float | None = Field(default=None, allow_inf_nan=False)
    reason: str = Field(max_length=1000)
    signature: s.SignedIn


class SourceIn(s.Model):
    owner_id: uuid.UUID
    max_age_days: int | None = Field(default=None, ge=1, le=366)
    note: str | None = Field(default=None, max_length=1000)
    reason: str = Field(max_length=1000)


class ViewIn(s.Model):
    kind: Literal["kpi", "view"]
    target: str = Field(min_length=1, max_length=500)
    label: str = Field(default="", max_length=120)


class QuestionIn(s.Model):
    question: str = Field(min_length=1, max_length=300)


def _cell(value: Any) -> Any:
    """A plain negative number is no formula, and an apostrophe before it would spoil a file that is imported again."""
    return value if isinstance(value, str) and re.fullmatch(r"-\d+(\.\d+)?", value) else spreadsheet_safe(value)


def _csv(rows: list[dict[str, Any]], name: str) -> Response:
    out = io.StringIO()
    writer = csv.writer(out)
    columns = list(dict.fromkeys(c for r in rows for c in r))
    writer.writerow([spreadsheet_safe(c) for c in columns])  # nosemgrep: csv-writer-injection
    for r in rows:
        writer.writerow([_cell(r.get(c)) for c in columns])  # nosemgrep: csv-writer-injection
    return Response("\ufeff" + out.getvalue(), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{name}.csv"'})


@router.get("/home")
def home(request: Request, month: str | None = None, department: str | None = None, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st), svc.auth.reading(db, st) as rdb:
        return svc.intelligence.home(rdb, st.principal, month, department)


@router.get("/scorecard")
def scorecard(request: Request, month: str | None = None, department: str | None = None, format: Literal["json", "csv"] = "json", svc: Services = Depends(services)):
    """Every KPI for a month. As a file it is recorded in the audit trail, because it leaves the system."""
    with svc.auth.request(token(request)) as (db, st):
        with svc.auth.reading(db, st) as rdb:
            out = svc.intelligence.scorecard(rdb, st.principal, month, department)
        if format == "json":
            return out
        rows = [{"KPI": k["name"], "Area": k["area"], "Month": out["month"], "Value": k["value"], "Unit": k["unit"], "Numerator": k["numerator"], "Denominator": k["denominator"],
                 "Target": k["target"]["kind"], "Target value": k["target"]["value"], "Variance": k["variance"], "State": k["tier"].replace("_", " "), "Note": k["state_note"],
                 "Previous month": k["previous"]["value"], "Owner": k["owner"], "Definition version": k["version"], "Calculation": k["calculation"]} for k in out["kpis"]]
        log(db, "REPORT_EXPORTED", table="analytics.scorecard", record=out["month"], details={"rows": len(rows), "department": department})
    return _csv(rows, f"kpi-scorecard-{out['month']}")


@router.get("/insights")
def insights(request: Request, month: str | None = None, department: str | None = None, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st), svc.auth.reading(db, st) as rdb:
        return svc.intelligence.insights(rdb, st.principal, month, department)


@router.post("/ask")
def ask(body: QuestionIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st), svc.auth.reading(db, st) as rdb:
        return svc.intelligence.ask(rdb, st.principal, body.question)


@router.get("/kpis/{kpi_id}/governance")
def governance(kpi_id: str, request: Request, month: str | None = None, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st), svc.auth.reading(db, st) as rdb:
        return svc.intelligence.governance(rdb, st.principal, kpi_id, month)


@router.post("/kpis/{kpi_id}/governance", status_code=201)
def agree(kpi_id: str, body: DefinitionIn, request: Request, svc: Services = Depends(services)):
    pending = Pending()
    with svc.auth.request(token(request)) as (db, st):
        out = svc.intelligence.agree(db, st, kpi_id, body.model_dump(), pending)
    pending.raise_if_any()
    return out


@router.post("/views", status_code=201)
def save_view(body: ViewIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.intelligence.save_view(db, st.principal, body.kind, body.target, body.label)


@router.post("/views/{view_id}/remove")
def drop_view(view_id: uuid.UUID, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.intelligence.drop_view(db, st.principal, view_id)


@router.get("/analysis/options")
def analysis_options(request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st), svc.auth.reading(db, st) as rdb:
        return svc.analysis.options(rdb, st.principal)


@router.get("/analysis/pareto")
def pareto(request: Request, by: str, month: str | None = None, months: int = 12, department: str | None = None, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st), svc.auth.reading(db, st) as rdb:
        return svc.analysis.pareto(rdb, st.principal, by, month, months, department)


@router.get("/analysis")
def analyse(request: Request, series: str = Query(max_length=300), month: str | None = None, months: int = 24, split: str | None = None,
            other: str | None = Query(default=None, max_length=300), svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st), svc.auth.reading(db, st) as rdb:
        return svc.analysis.analyse(rdb, st.principal, series, month, months, split, other)


@router.get("/forecasts")
def forecasts(request: Request, kpi: str | None = None, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st), svc.auth.reading(db, st) as rdb:
        return svc.analysis.forecasts(rdb, st.principal, kpi)


@router.get("/data/quality")
def data_quality(request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st), svc.auth.reading(db, st) as rdb:
        return svc.data_trust.quality(rdb, st.principal)


@router.get("/data/sources")
def data_sources(request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st), svc.auth.reading(db, st) as rdb:
        return svc.data_trust.sources(rdb, st.principal)


@router.post("/data/sources/{source}", status_code=201)
def record_source(source: str, body: SourceIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.data_trust.record_source(db, st.principal, source, body.model_dump())


@router.get("/data/operations")
def operations(request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st), svc.auth.reading(db, st) as rdb:
        return svc.data_trust.operations(db, rdb, st.principal)


@router.get("/data/imports/{import_id}/rejected")
def rejected(import_id: uuid.UUID, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        with svc.auth.reading(db, st) as rdb:
            out = svc.data_trust.rejected(rdb, st.principal, import_id)
        log(db, "REPORT_EXPORTED", table="gov.import_run", record=import_id, details={"rows": len(out["rows"]), "file": "rejected rows"})
    return _csv(out["rows"], f"{out['number']}-rejected-{dt.date.today():%Y%m%d}")


@router.get("/report-calendar")
def report_calendar(request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st), svc.auth.reading(db, st) as rdb:
        return svc.data_trust.report_calendar(rdb, st.principal)
