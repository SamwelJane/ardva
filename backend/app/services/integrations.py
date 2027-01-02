"""Integrations (Data analytics module): API keys for client systems, webhooks, email and SMS notification rules,
and the delivery of the outbox (db/sql/0027_integrations.sql; app/integrations/delivery.py).

Keys and webhook secrets are shown once, when made; the database keeps the SHA-256 of a key and the webhook
secret sealed with the company's secret box. Events are written to the outbox by the database in the same
transaction as the change; the worker delivers them and retries.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import secrets
import string
import uuid
from typing import Any

from app.db.base import Db
from app.domain.errors import Invalid, NotAuthenticated, NotFound
from app.domain.policy import Principal, require
from app.integrations.delivery import RETRY_MINUTES, Sender, text_for, webhook_request
from app.security.tokens import SecretBox

from .common import log, need_reason, require_module, updated

SCOPES = ("kpis.read", "batches.read", "deviations.read", "lots.read")
EVENTS = ("deviation.reported", "deviation.critical", "deviation.closed", "batch.released", "batch.rejected", "excursion.action", "asset.breakdown", "calibration.failed",
          "report.approved", "training.overdue", "training.need_raised", "approval.overdue")
KEY_ALPHABET = string.ascii_lowercase + string.digits


def key_parts(key: str) -> tuple[str, str] | None:
    """'ak_<prefix>_<secret>' -> (prefix, key); None when the shape is wrong."""
    parts = key.split("_")
    if len(parts) != 3 or parts[0] != "ak" or len(parts[1]) != 10 or len(parts[2]) < 32:
        return None
    return parts[1], key


class IntegrationService:
    MODULE = "analytics"

    def __init__(self, box: SecretBox) -> None:
        self.box = box

    def _ready(self, db: Db, p: Principal) -> None:
        require_module(db, self.MODULE)
        require(p, "integration.manage")

    # ---- API keys -----------------------------------------------------------------------------------------
    def keys(self, db: Db, p: Principal) -> list[dict]:
        self._ready(db, p)
        return db.all("list_api_keys")

    def create_key(self, db: Db, p: Principal, *, name: str, scopes: list[str], expires_on: dt.date, reason: str) -> dict:
        self._ready(db, p)
        bad = sorted(set(scopes) - set(SCOPES))
        if not scopes or bad:
            raise Invalid("Choose what the key may read.", code="bad_scope", details={"fields": {"scopes": "Choose from the list."}})
        if not dt.date.today() < expires_on <= dt.date.today() + dt.timedelta(days=365):
            raise Invalid("A key expires within a year.", code="bad_expiry", details={"fields": {"expires_on": "Within a year."}})
        prefix = "".join(secrets.choice(KEY_ALPHABET) for _ in range(10))
        key = f"ak_{prefix}_{secrets.token_urlsafe(32).replace('_', 'x')}"
        db.set_reason(need_reason(reason))
        out = db.must("create_api_key", name=name.strip(), prefix=prefix, key_sha256=hashlib.sha256(key.encode()).hexdigest(),
                      scopes="{" + ",".join(sorted(set(scopes))) + "}", expires_on=expires_on, user_id=p.user_id)
        db.set_reason(None)
        return {"id": out["id"], "key": key, "note": "Copy the key now: it is not shown again."}

    def revoke_key(self, db: Db, p: Principal, key_id: uuid.UUID, *, reason: str, row_version: int) -> dict:
        self._ready(db, p)
        reason = need_reason(reason)
        db.set_reason(f"API key revoked: {reason}")
        result = db.one("revoke_api_key", key_id=key_id, user_id=p.user_id, reason=reason, row_version=row_version)
        db.set_reason(None)
        if result is None:
            raise NotFound("The key was not found, or is revoked already.")
        return result

    # ---- webhooks and rules -------------------------------------------------------------------------------
    def webhooks(self, db: Db, p: Principal) -> list[dict]:
        self._ready(db, p)
        return db.all("list_webhooks")

    def create_webhook(self, db: Db, p: Principal, *, name: str, url: str, events: list[str], reason: str) -> dict:
        self._ready(db, p)
        if not url.startswith("https://"):
            raise Invalid("Webhooks go to an HTTPS address.", code="bad_url", details={"fields": {"url": "https:// only."}})
        if not events or set(events) - set(EVENTS):
            raise Invalid("Choose the events.", code="bad_event", details={"fields": {"events": "Choose from the list."}})
        secret = secrets.token_hex(32)
        wid = uuid.uuid4()  # the seal names the webhook, so a sealed secret cannot be moved to another one
        db.set_reason(need_reason(reason))
        db.must("create_webhook", id=wid, name=name.strip(), url=url.strip(), events="{" + ",".join(sorted(set(events))) + "}",
                secret_enc=self.box.seal(secret, context=f"webhook:{wid}"), user_id=p.user_id)
        db.set_reason(None)
        return {"id": str(wid), "secret": secret, "note": "Copy the signing secret now: it is not shown again."}

    def set_webhook(self, db: Db, p: Principal, webhook_id: uuid.UUID, *, active: bool, row_version: int, reason: str) -> dict:
        self._ready(db, p)
        db.set_reason(need_reason(reason))
        result = db.one("set_webhook_active", webhook_id=webhook_id, active=active, row_version=row_version)
        db.set_reason(None)
        return updated(db, result, exists_query="webhook_exists", webhook_id=webhook_id)

    def test_webhook(self, db: Db, p: Principal, webhook_id: uuid.UUID) -> dict:
        self._ready(db, p)
        out = db.scalar("test_webhook", webhook_id=webhook_id)
        if out is None:
            raise NotFound("There is no active webhook with this id.")
        return {"outbox_id": out}

    def rules(self, db: Db, p: Principal) -> list[dict]:
        self._ready(db, p)
        return db.all("list_notify_rules")

    def create_rule(self, db: Db, p: Principal, *, event: str, channel: str, role_code: str, reason: str) -> dict:
        self._ready(db, p)
        if event not in EVENTS or channel not in ("email", "sms"):
            raise Invalid("Choose the event and the channel.", code="bad_rule")
        if not any(r["code"] == role_code for r in db.all("list_roles")):
            raise Invalid("Choose a role of your company.", code="bad_role", details={"fields": {"role_code": "Not found."}})
        db.set_reason(need_reason(reason))
        out = db.must("create_notify_rule", event=event, channel=channel, role_code=role_code, user_id=p.user_id)
        db.set_reason(None)
        return out

    def set_rule(self, db: Db, p: Principal, rule_id: uuid.UUID, *, active: bool, row_version: int, reason: str) -> dict:
        self._ready(db, p)
        db.set_reason(need_reason(reason))
        result = db.one("set_notify_rule_active", rule_id=rule_id, active=active, row_version=row_version)
        db.set_reason(None)
        return updated(db, result, exists_query="notify_rule_exists", rule_id=rule_id)

    def outbox(self, db: Db, p: Principal) -> list[dict]:
        self._ready(db, p)
        return db.all("recent_outbox")

    # ---- delivery (the worker) ----------------------------------------------------------------------------
    def deliver(self, db: Db, sender: Sender, limit: int = 100) -> dict:
        done = {"sent": 0, "retry": 0, "dead": 0}
        company = db.scalar("company_name") or "Ardva Solutions"
        for m in db.all("outbox_due", limit=limit):
            payload = m["payload"] if isinstance(m["payload"], dict) else {}
            try:
                if m["channel"] == "webhook":
                    secret = self.box.open(m["secret_enc"], context=f"webhook:{m['webhook_id']}")
                    headers, body = webhook_request(secret, str(m["id"]), m["event"], payload)
                    sender.webhook(m["url"], headers, body)
                elif m["channel"] == "email":
                    text = text_for(m["event"], payload, company)
                    sender.email(m["address"], text.split(": ", 1)[1].split(". ")[0], text)
                else:
                    sender.sms(m["address"], text_for(m["event"], payload, company))
            except Exception as exc:  # noqa: BLE001 (any failure is kept on the message and retried)
                attempt = int(m["attempts"]) + 1
                dead = attempt > len(RETRY_MINUTES)
                db.run("outbox_failed", outbox_id=m["id"], error=f"{type(exc).__name__}: {exc}", dead=dead,
                       wait_minutes=0 if dead else RETRY_MINUTES[attempt - 1])
                done["dead" if dead else "retry"] += 1
                continue
            db.run("outbox_sent", outbox_id=m["id"])
            done["sent"] += 1
        return done

    # ---- the outbound API ---------------------------------------------------------------------------------
    @staticmethod
    def resolve_key(db: Db, key: str) -> dict:
        """The company and scopes of a key, from a connection with no company in context yet."""
        parts = key_parts(key)
        row = db.one("key_for_prefix", prefix=parts[0]) if parts else None
        if row is None or not hmac.compare_digest(row["key_sha256"], hashlib.sha256(key.encode()).hexdigest()):
            raise NotAuthenticated("The API key is not valid.", code="bad_api_key")
        if not row["usable"]:
            raise NotAuthenticated("The API key is revoked or has expired.", code="api_key_unusable")
        return row

    @staticmethod
    def record_call(db: Db, key_id: Any, method: str, path: str, status: int, rows: int | None) -> None:
        db.run("log_api_access", key_id=key_id, method=method, path=path[:300], status=status, rows=rows)
        if status >= 400:
            log(db, "API_REFUSED", table="integration.api_key", record=key_id, details={"path": path[:300], "status": status})
