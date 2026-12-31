"""Builds the four routes of a module whose records share the create / list /
get / step shape. Each create and each step has its own request model."""

from __future__ import annotations

import uuid
from collections.abc import Callable

from fastapi import APIRouter, Depends, Request

from app.api import schemas as s
from app.api.deps import Services, services, token
from app.domain.errors import NotFound
from app.services.common import Pending


def make_router(prefix: str, tag: str, attr: str, create: dict[str, type[s.Model]],
                steps: dict[tuple[str, str], type[s.Model]], before: Callable[[APIRouter], None] | None = None) -> APIRouter:
    router = APIRouter(prefix=prefix, tags=[tag])
    if before is not None:  # fixed paths first, so /{kind} does not catch them
        before(router)

    @router.get("/{kind}")
    def list_records(kind: str, request: Request, open_only: bool = False, search: str | None = None,
                     svc: Services = Depends(services)):
        with svc.auth.request(token(request)) as (db, st):
            return getattr(svc, attr).records(db, st.principal, kind, open_only=open_only, search=search)

    @router.post("/{kind}", status_code=201)
    async def create_record(kind: str, request: Request, svc: Services = Depends(services)):
        model = create.get(kind)
        if model is None:
            raise NotFound("These records are not created directly.")
        body = model.model_validate(await request.json())
        with svc.auth.request(token(request)) as (db, st):
            return getattr(svc, attr).create(db, st.principal, kind, body.model_dump())

    @router.get("/{kind}/{record_id}")
    def get_record(kind: str, record_id: uuid.UUID, request: Request, svc: Services = Depends(services)):
        with svc.auth.request(token(request)) as (db, st):
            return getattr(svc, attr).get(db, st.principal, kind, record_id)

    @router.post("/{kind}/{record_id}/{action}")
    async def act(kind: str, record_id: uuid.UUID, action: str, request: Request, svc: Services = Depends(services)):
        model = steps.get((kind, action))
        if model is None:
            raise NotFound("There is no such step for this record.")
        body = model.model_validate(await request.json())
        pending = Pending()
        with svc.auth.request(token(request)) as (db, st):
            out = getattr(svc, attr).act(db, st, kind, record_id, action, body.model_dump(), pending)
        pending.raise_if_any()
        return out

    return router
