"""/api/v1/reports/reports: numbered management reports (RPT-512 to RPT-515) made from the KPI engine's figures,
signed prepared -> reviewed -> approved, and printed as PDF/A from the saved content."""

from __future__ import annotations

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response
from pydantic import Field

from app.api import schemas as s
from app.api.deps import Services, services, token
from app.api.v1.records_router import make_router


class ReportIn(s.Model):
    code: Literal["RPT-512", "RPT-513", "RPT-514", "RPT-515"]
    to_month: str = Field(pattern=r"^\d{4}-\d{2}$")
    from_month: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}$")


class Signed(s.Model):
    row_version: int
    signature: s.SignedIn


class Review(Signed):
    note: str | None = Field(default=None, max_length=2000)


class Withdraw(s.Model):
    row_version: int
    reason: str = Field(min_length=5, max_length=1000)


def _fixed(router: APIRouter) -> None:
    @router.get("/reports/{record_id}/pdf")
    def report_pdf(record_id: uuid.UUID, request: Request, svc: Services = Depends(services)):
        with svc.auth.request(token(request)) as (db, st):
            name, data = svc.reports.pdf(db, st.principal, record_id, svc.output.layout(db))
        return Response(data, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{name}"'})


router = make_router("/api/v1/reports", "reports", "reports", {"reports": ReportIn},
                     {("reports", "prepare"): Signed, ("reports", "review"): Review, ("reports", "approve"): Signed,
                      ("reports", "withdraw"): Withdraw}, before=_fixed)
