"""/api/v1/analytics: the KPI catalogue, one KPI with its records and twelve months, the ten dashboards, and
signed target changes."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import Field

from app.api import schemas as s
from app.api.deps import Services, services, token
from app.services.common import Pending

router = APIRouter(prefix="/api/v1/analytics", tags=["analytics"])


class TargetIn(s.Model):
    kind: Literal["min", "max", "falling", "rising"]
    value: float | None = None
    reason: str = Field(min_length=1, max_length=1000)
    signature: s.SignedIn


@router.get("/kpis")
def catalogue(request: Request, month: str | None = None, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st), svc.auth.reading(db, st) as rdb:
        return svc.analytics.catalogue(rdb, st.principal, month)


@router.get("/kpis/{kpi_id}")
def kpi(kpi_id: str, request: Request, month: str | None = None, department: str | None = None,
        svc: Services = Depends(services)):
    """The figure for the month, the records behind it, the last twelve months and the target history."""
    with svc.auth.request(token(request)) as (db, st), svc.auth.reading(db, st) as rdb:
        return svc.analytics.kpi(rdb, st.principal, kpi_id, month, department)


@router.post("/kpis/{kpi_id}/target")
async def set_target(kpi_id: str, request: Request, svc: Services = Depends(services)):
    body = TargetIn.model_validate(await request.json())
    pending = Pending()
    with svc.auth.request(token(request)) as (db, st):
        out = svc.analytics.set_target(db, st, kpi_id, body.model_dump(), pending)
    pending.raise_if_any()
    return out


@router.get("/dashboards/{code}")
def dashboard(code: str, request: Request, month: str | None = None, department: str | None = None,
              spec: str | None = None, test: str | None = None, svc: Services = Depends(services)):
    """A dashboard for a month, optionally for one department; spec and test pick the laboratory control chart."""
    with svc.auth.request(token(request)) as (db, st), svc.auth.reading(db, st) as rdb:
        return svc.analytics.dashboard(rdb, st.principal, code, month, department,
                                       {"code": spec, "test_key": test} if spec and test else None)
