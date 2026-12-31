"""/api/v1/overview (the figures on Home) and /api/v1/find (records by number or name). Read only."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request

from app.api.deps import Services, services, token

router = APIRouter(prefix="/api/v1", tags=["overview"])


@router.get("/overview")
def overview(request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.overview.for_user(db, st.principal)


@router.get("/find")
def find(request: Request, words: str = Query(max_length=100), svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.overview.find(db, st.principal, words)
