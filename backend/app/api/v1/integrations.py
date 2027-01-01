"""/api/v1/integrations: API keys, webhooks, email and SMS notification rules and the outbox."""

from __future__ import annotations

import datetime as dt
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import Field

from app.api import schemas as s
from app.api.deps import Services, services, token

router = APIRouter(prefix="/api/v1/integrations", tags=["integrations"])
Event = Literal["deviation.reported", "deviation.critical", "deviation.closed", "batch.released", "batch.rejected",
                "excursion.action", "asset.breakdown", "calibration.failed", "report.approved",
                "training.overdue", "training.need_raised", "approval.overdue"]


class KeyIn(s.Model):
    name: str = Field(min_length=3, max_length=120)
    scopes: list[Literal["kpis.read", "batches.read", "deviations.read", "lots.read"]] = Field(min_length=1)
    expires_on: dt.date
    reason: str = Field(min_length=3, max_length=1000)


class Revoke(s.Model):
    row_version: int
    reason: str = Field(min_length=3, max_length=1000)


class WebhookIn(s.Model):
    name: str = Field(min_length=3, max_length=120)
    url: str = Field(min_length=10, max_length=500, pattern=r"^https://\S+$")
    events: list[Event] = Field(min_length=1)
    reason: str = Field(min_length=3, max_length=1000)


class Active(s.Model):
    active: bool
    row_version: int
    reason: str = Field(min_length=3, max_length=1000)


class RuleIn(s.Model):
    event: Event
    channel: Literal["email", "sms"]
    role_code: str = Field(min_length=2, max_length=40)
    reason: str = Field(min_length=3, max_length=1000)


@router.get("/keys")
def keys(request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.integrations.keys(db, st.principal)


@router.post("/keys", status_code=201)
def create_key(body: KeyIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.integrations.create_key(db, st.principal, name=body.name, scopes=list(body.scopes), expires_on=body.expires_on,
                                           reason=body.reason)


@router.post("/keys/{key_id}/revoke")
def revoke_key(key_id: uuid.UUID, body: Revoke, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.integrations.revoke_key(db, st.principal, key_id, reason=body.reason, row_version=body.row_version)


@router.get("/webhooks")
def webhooks(request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.integrations.webhooks(db, st.principal)


@router.post("/webhooks", status_code=201)
def create_webhook(body: WebhookIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.integrations.create_webhook(db, st.principal, name=body.name, url=body.url, events=list(body.events), reason=body.reason)


@router.post("/webhooks/{webhook_id}/active")
def set_webhook(webhook_id: uuid.UUID, body: Active, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.integrations.set_webhook(db, st.principal, webhook_id, active=body.active, row_version=body.row_version, reason=body.reason)


@router.post("/webhooks/{webhook_id}/test")
def test_webhook(webhook_id: uuid.UUID, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.integrations.test_webhook(db, st.principal, webhook_id)


@router.get("/rules")
def rules(request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.integrations.rules(db, st.principal)


@router.post("/rules", status_code=201)
def create_rule(body: RuleIn, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.integrations.create_rule(db, st.principal, event=body.event, channel=body.channel, role_code=body.role_code,
                                            reason=body.reason)


@router.post("/rules/{rule_id}/active")
def set_rule(rule_id: uuid.UUID, body: Active, request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.integrations.set_rule(db, st.principal, rule_id, active=body.active, row_version=body.row_version, reason=body.reason)


@router.get("/outbox")
def outbox(request: Request, svc: Services = Depends(services)):
    with svc.auth.request(token(request)) as (db, st):
        return svc.integrations.outbox(db, st.principal)
