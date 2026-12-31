"""/api/ext/v1: the read-only API for client systems, authenticated by an API key
(Authorization: Bearer ak_<prefix>_<secret>). Each key reads only its company and only what its scopes allow;
every call is logged with the key; 120 calls a minute per key on each application process.

  GET /api/ext/v1/kpis?month=YYYY-MM       every KPI for a month, as the dashboards show it   (kpis.read)
  GET /api/ext/v1/kpis/{id}?month=YYYY-MM  one KPI, the last twelve months                    (kpis.read)
  GET /api/ext/v1/batches?status=&since=   batches                                            (batches.read)
  GET /api/ext/v1/deviations?since=        deviations, without people or descriptions         (deviations.read)
  GET /api/ext/v1/lots?status=             lots with their balance                            (lots.read)
"""

from __future__ import annotations

import datetime as dt
from contextlib import contextmanager
from typing import Iterator

from fastapi import APIRouter, Depends, Request

from app.api.deps import Services, services
from app.db.base import Context, Db
from app.domain.errors import DomainError, Forbidden, Invalid, NotAuthenticated, NotFound, TooManyRequests
from app.kpi.catalogue import CATALOGUE
from app.kpi.engine import Month, last_complete_month
from app.security.ratelimit import RateLimit
from app.services.integrations import IntegrationService

router = APIRouter(prefix="/api/ext/v1", tags=["external"])
LIMIT = RateLimit(120, 60)


@contextmanager
def keyed(request: Request, svc: Services, scope: str, module: str) -> Iterator[Db]:
    header = request.headers.get("authorization", "")
    if not header.lower().startswith("bearer "):
        raise NotAuthenticated("Send the API key as: Authorization: Bearer <key>.", code="api_key_missing")
    key = header[7:].strip()
    with svc.auth.tx(Context(actor="API key lookup")) as db:
        row = IntegrationService.resolve_key(db, key)
    path = request.url.path + (f"?{request.url.query}" if request.url.query else "")
    ctx = Context(tenant_id=row["tenant_id"], actor=f"API key {row['name']}")
    status, rows = 200, None
    try:
        if not LIMIT.allow(str(row["key_id"])):
            raise TooManyRequests("Too many calls with this key: wait a minute.")
        if scope not in row["scopes"]:
            raise Forbidden(f"This key may not read this ({scope}).", code="scope_missing")
        with svc.auth.tx(ctx) as db:
            if not db.scalar("module_enabled", code=module):
                raise NotFound("This module is switched off for the company.", code="module_off")
            holder: list = []
            request.state.rows = holder
            yield db
            rows = holder[0] if holder else None
    except DomainError as exc:
        status = exc.status
        raise
    except Exception:
        status = 500
        raise
    finally:
        with svc.auth.tx(ctx) as db:
            IntegrationService.record_call(db, row["key_id"], request.method, path, status, rows)


def _month(db: Db, svc: Services, text: str | None) -> Month:
    if not text:
        return last_complete_month(svc.analytics.engine.time_zone(db))
    try:
        return Month.parse(text)
    except (ValueError, TypeError):
        raise Invalid("Give the month as YYYY-MM.", code="bad_month") from None


def _since(text: str | None) -> dt.datetime | None:
    if not text:
        return None
    try:
        return dt.datetime.fromisoformat(text)
    except ValueError:
        raise Invalid("Give since as an ISO date or time.", code="bad_since") from None


def _count(request: Request, data: list) -> list:
    request.state.rows.append(len(data))
    return data


@router.get("/kpis")
def kpis(request: Request, month: str | None = None, svc: Services = Depends(services)):
    with keyed(request, svc, "kpis.read", "analytics") as db:
        m = _month(db, svc, month)
        mods = svc.analytics._modules(db)
        out = []
        for kid, k in CATALOGUE.items():
            if k.not_measured or k.module not in mods:
                continue
            p = svc.analytics.engine.series(db, kid, m, 1, mods)["points"][-1]
            out.append({"id": kid, "name": k.name, "unit": k.unit, "month": str(m), "value": p["value"], "numerator": p["numerator"],
                        "denominator": p["denominator"], "state": p["state"], "partial": p["partial"]})
        return {"month": str(m), "kpis": _count(request, out)}


@router.get("/kpis/{kpi_id}")
def kpi(kpi_id: str, request: Request, month: str | None = None, svc: Services = Depends(services)):
    with keyed(request, svc, "kpis.read", "analytics") as db:
        k = kpi_id.upper()
        if k not in CATALOGUE:
            raise NotFound("There is no such KPI.")
        m = _month(db, svc, month)
        s = svc.analytics.engine.series(db, k, m, 12, svc.analytics._modules(db))
        points = [{x: p[x] for x in ("month", "value", "numerator", "denominator", "state", "partial")} for p in s["points"]]
        return {"kpi": {x: s["kpi"][x] for x in ("id", "name", "unit", "calculation", "target")}, "points": _count(request, points)}


@router.get("/batches")
def batches(request: Request, status: str | None = None, since: str | None = None, svc: Services = Depends(services)):
    with keyed(request, svc, "batches.read", "production") as db:
        return _count(request, db.all("ext_batches", status=status, since=_since(since)))


@router.get("/deviations")
def deviations(request: Request, since: str | None = None, svc: Services = Depends(services)):
    with keyed(request, svc, "deviations.read", "quality") as db:
        return _count(request, db.all("ext_deviations", since=_since(since)))


@router.get("/lots")
def lots(request: Request, status: str | None = None, svc: Services = Depends(services)):
    with keyed(request, svc, "lots.read", "warehouse") as db:
        return _count(request, db.all("ext_lots", status=status))
