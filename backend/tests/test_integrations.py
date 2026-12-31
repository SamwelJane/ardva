"""Integrations against a real PostgreSQL: a reported deviation queues a signed webhook, an email and an SMS in
the same transaction; delivery retries with growing waits and gives up; API keys read only their company and
scopes over HTTP, are logged per call, and stop when revoked."""

from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import json

import pytest

from app.core.config import Settings
from app.db.base import Context
from app.domain.errors import Forbidden, Invalid, NotAuthenticated
from app.integrations.delivery import RETRY_MINUTES, signature
from app.services.integrations import IntegrationService
from app.services.quality import QualityService
from tests.pgutil import requires_pg
from tests.pgwire import WireTxFactory
from tests.test_services import make_tx
from tests.test_stream_c import world
from tests.test_training_library import person, switch_on

pytestmark = requires_pg
DB = "ardva_integrationtest"
NOW = dt.datetime.now(dt.timezone.utc)


class FakeSender:
    def __init__(self, fail: set[str] | None = None):
        self.fail = fail or set()
        self.sent: list[tuple] = []

    def webhook(self, url, headers, body):
        if "webhook" in self.fail:
            raise ConnectionError("refused")
        self.sent.append(("webhook", url, headers, body))

    def email(self, to, subject, text):
        self.sent.append(("email", to, subject, text))

    def sms(self, to, text):
        if "sms" in self.fail:
            raise RuntimeError("gateway down")
        self.sent.append(("sms", to, text))


@pytest.fixture(scope="module")
def w():
    x = world(DB)
    switch_on(x, "quality")
    switch_on(x, "analytics")
    x.integ = IntegrationService(x.auth.box)
    x.q = QualityService(x.auth, x.sig)
    x.ops, x.ops_id = person(x, "ops.one", "Integration Operator One", ["integration_operator"])
    x.rep, x.rep_id = person(x, "reporter.one", "Reporter One", ["deviation_reporter"])
    x.qa_person, x.qa_person_id = person(x, "qa.officer", "QA Officer One", ["qa_officer"])
    with x.auth.request(x.admin) as (db, st):
        person_row = db.must("get_user", user_id=x.qa_person_id)
        x.users.update(db, st.principal, x.qa_person_id, full_name="QA Officer One", email="qa.officer@alpha.test", job_title=None,
                       department_id=None, row_version=person_row["row_version"], reason="Contact details")
        x.users.set_mobile(db, st.principal, x.qa_person_id, mobile="+254 700 000002", reason="SMS for critical events")
    x.box_key = x.auth.settings.secret_box_key
    x.tx_for_worker = lambda: make_tx("ardva_app", DB)(Context(tenant_id=x.tenant, actor="System (outbox delivery)"))

    def make_due():  # the waits between attempts pass
        with WireTxFactory(DB, "postgres")(Context()) as db:
            db.sql("UPDATE integration.outbox SET next_attempt_at = now() WHERE status = 'pending'")
    x.make_due = make_due
    return x


def test_01_an_event_queues_webhook_email_and_sms(w):
    with w.auth.request(w.ops) as (db, st):
        hook = w.integ.create_webhook(db, st.principal, name="Client ERP", url="https://erp.example/hooks/ardva",
                                      events=["deviation.reported", "deviation.closed"], reason="Client asked for deviation events")
        with pytest.raises(Invalid):
            w.integ.create_webhook(db, st.principal, name="Plain", url="http://erp.example/x", events=["deviation.closed"], reason="Test")
        for channel in ("email", "sms"):
            w.integ.create_rule(db, st.principal, event="deviation.reported", channel=channel, role_code="qa_officer", reason="QA hears at once")
    w.secret = hook["secret"]
    with w.auth.request(w.rep) as (db, st):
        dev = w.q.report(db, st.principal, title="Cold room 1 above 8 C", description="Cold room 1 read 9.4 C for two hours overnight",
                         category="equipment", department_id=None, location="Cold room 1", batches=[],
                         occurred_at=NOW - dt.timedelta(hours=10), discovered_at=NOW - dt.timedelta(hours=2),
                         immediate_action="Stock quarantined and moved to cold room 2")
    with w.auth.request(w.ops) as (db, st):
        box = w.integ.outbox(db, st.principal)
    assert sorted((m["channel"], m["target"]) for m in box) == [("email", "qa.officer@alpha.test"), ("sms", "+254700000002"),
                                                               ("webhook", "Client ERP")]
    assert all(m["payload"]["number"] == dev["number"] and "description" not in m["payload"] for m in box)
    with w.auth.request(w.rep) as (db, st), pytest.raises(Forbidden):
        w.integ.outbox(db, st.principal)


def test_02_delivery_signs_retries_and_gives_up(w):
    sender = FakeSender(fail={"sms"})
    with w.tx_for_worker() as db:
        done = w.integ.deliver(db, sender)
    assert done == {"sent": 2, "retry": 1, "dead": 0}
    kind, url, headers, body = next(x for x in sender.sent if x[0] == "webhook")
    assert url == "https://erp.example/hooks/ardva" and headers["X-Ardva-Event"] == "deviation.reported"
    expected = "sha256=" + hmac.new(w.secret.encode(), f"{headers['X-Ardva-Timestamp']}.".encode() + body, hashlib.sha256).hexdigest()
    assert headers["X-Ardva-Signature"] == expected == signature(w.secret, int(headers["X-Ardva-Timestamp"]), body)
    assert json.loads(body)["delivery"] == headers["X-Ardva-Delivery"]
    email = next(x for x in sender.sent if x[0] == "email")
    assert email[1] == "qa.officer@alpha.test" and "was reported" in email[3] and "Demo Company Alpha" in email[3]
    # the SMS waits, then is tried again after each wait until it is abandoned
    with w.auth.request(w.ops) as (db, st):
        sms = next(m for m in w.integ.outbox(db, st.principal) if m["channel"] == "sms")
    assert sms["status"] == "pending" and sms["attempts"] == 1 and "gateway down" in sms["last_error"]
    for _ in RETRY_MINUTES:
        w.make_due()
        with w.tx_for_worker() as db:
            w.integ.deliver(db, sender)
    with w.auth.request(w.ops) as (db, st):
        sms = next(m for m in w.integ.outbox(db, st.principal) if m["channel"] == "sms")
    assert sms["status"] == "dead" and sms["attempts"] == len(RETRY_MINUTES) + 1


def test_03_keys_resolve_only_while_usable(w):
    with w.auth.request(w.ops) as (db, st):
        made = w.integ.create_key(db, st.principal, name="Client warehouse", scopes=["lots.read"],
                                  expires_on=dt.date.today() + dt.timedelta(days=30), reason="Stock feed")
        with pytest.raises(Invalid):
            w.integ.create_key(db, st.principal, name="Forever", scopes=["lots.read"], expires_on=dt.date.today() + dt.timedelta(days=400),
                               reason="Too long")
    with make_tx("ardva_app", DB)(Context(actor="API key lookup")) as db:
        row = IntegrationService.resolve_key(db, made["key"])
        assert row["tenant_id"] == w.tenant and row["scopes"] == ["lots.read"]
        with pytest.raises(NotAuthenticated):
            IntegrationService.resolve_key(db, made["key"][:-1] + ("a" if made["key"][-1] != "a" else "b"))
        with pytest.raises(NotAuthenticated):
            IntegrationService.resolve_key(db, "not-a-key")
    with w.auth.request(w.ops) as (db, st):
        k = next(k for k in w.integ.keys(db, st.principal) if k["name"] == "Client warehouse")
        w.integ.revoke_key(db, st.principal, k["id"], reason="Feed replaced", row_version=k["row_version"])
    with make_tx("ardva_app", DB)(Context(actor="API key lookup")) as db, pytest.raises(NotAuthenticated):
        IntegrationService.resolve_key(db, made["key"])


def test_04_api_keys_over_http(w):
    pytest.importorskip("fastapi")
    pytest.importorskip("httpx")
    from fastapi.testclient import TestClient

    from app.main import create_app

    settings = Settings(secret_box_key=w.box_key, badge_pepper=w.box_key, cookie_secure=False)
    app = create_app(settings, make_tx("ardva_app", DB), make_tx("ardva_platform", DB))
    client = TestClient(app)
    with w.auth.request(w.ops) as (db, st):
        made = w.integ.create_key(db, st.principal, name="Client BI", scopes=["kpis.read"], expires_on=dt.date.today() + dt.timedelta(days=90),
                                  reason="Client dashboard")
        listed = w.integ.keys(db, st.principal)
    key = made["key"]
    assert key.startswith("ak_") and all(key not in json.dumps(k, default=str) for k in listed)
    auth = {"Authorization": f"Bearer {key}"}
    r = client.get("/api/ext/v1/kpis", headers=auth)
    assert r.status_code == 200 and len(r.json()["kpis"]) > 10 and {"id", "value", "state"} <= set(r.json()["kpis"][0])
    assert client.get("/api/ext/v1/kpis/KPI-19", headers=auth).json()["kpi"]["id"] == "KPI-19"
    r = client.get("/api/ext/v1/deviations", headers=auth)
    assert r.status_code == 403 and r.json()["error"]["code"] == "scope_missing"
    assert client.get("/api/ext/v1/kpis").status_code == 401
    assert client.get("/api/ext/v1/kpis", headers={"Authorization": "Bearer ak_abcdefghij_" + "x" * 40}).status_code == 401
    with w.auth.request(w.ops) as (db, st):
        k = next(k for k in w.integ.keys(db, st.principal) if k["name"] == "Client BI")
        assert k["calls_30_days"] == 3 and k["last_used_at"] is not None
        w.integ.revoke_key(db, st.principal, k["id"], reason="Contract ended", row_version=k["row_version"])
    r = client.get("/api/ext/v1/kpis", headers=auth)
    assert r.status_code == 401 and r.json()["error"]["code"] == "api_key_unusable"
