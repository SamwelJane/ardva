"""OWASP checks over HTTP, generated from the application's own route table so a new route cannot slip
through: every company route refuses a request without a session (A01), every state-changing route refuses a
request without the client header (CSRF), the external API refuses a request without a key, sign-in is rate
limited (A07), security headers are on every response and the API documentation is off in production (A05).
Needs FastAPI and httpx (CI)."""

from __future__ import annotations

import base64
import os
import re

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient  # noqa: E402

from app.core.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402
from tests.pgutil import migrate, requires_pg  # noqa: E402
from tests.test_services import make_tx  # noqa: E402

pytestmark = requires_pg
DB = "ardva_owasptest"
# The API documentation is open in development only; test_headers_and_docs checks it is off in production.
DOCS = {"/api/docs", "/api/openapi.json"}
OPEN = DOCS | {"/health", "/api/v1/auth/sign-in", "/api/v1/auth/badge-sign-in", "/api/v1/platform/sign-in", "/api/v1/platform/auth/sign-in"}


def settings(env="development"):
    key = base64.b64encode(os.urandom(32)).decode()
    return Settings(secret_box_key=key, badge_pepper=key, cookie_secure=env != "development", environment=env)


@pytest.fixture(scope="module")
def app():
    migrate(DB)
    return create_app(settings(), make_tx("ardva_app", DB), make_tx("ardva_platform", DB))


def concrete(path: str) -> str:
    return re.sub(r"\{[^}]+\}", "00000000-0000-0000-0000-000000000001", path)


def routes(app, methods):
    for r in app.routes:
        path = getattr(r, "path", "")
        for m in sorted(getattr(r, "methods", set()) & methods):
            if path.startswith("/api/") and path not in OPEN and "sign-in" not in path:
                yield m, path


def test_every_company_route_needs_a_session(app):
    c = TestClient(app)
    failures = []
    for m, path in routes(app, {"GET"}):
        if path.startswith("/api/ext/"):
            continue
        r = c.request(m, concrete(path))
        if r.status_code not in (401, 403, 404, 422):
            failures.append((m, path, r.status_code))
    assert failures == []


def test_every_state_change_needs_the_client_header(app):
    c = TestClient(app)
    failures = []
    for m, path in routes(app, {"POST", "PATCH", "PUT", "DELETE"}):
        r = c.request(m, concrete(path), json={})
        if r.status_code != 403 or r.json()["error"]["code"] != "client_header_missing":
            failures.append((m, path, r.status_code))
    assert failures == []


def test_external_api_needs_a_key(app):
    c = TestClient(app)
    for m, path in routes(app, {"GET"}):
        if path.startswith("/api/ext/"):
            r = c.request(m, concrete(path))
            assert r.status_code == 401 and r.json()["error"]["code"] in ("api_key_missing", "bad_api_key"), path
            r = c.request(m, concrete(path), headers={"Authorization": "Bearer ak_abcdefghij_" + "y" * 40})
            assert r.status_code == 401, path


def test_sign_in_is_rate_limited(app):
    c = TestClient(app)
    codes = [c.post("/api/v1/auth/sign-in", headers={"X-Ardva-Client": "web"},
                    json={"company_code": "NOPE", "username": "someone", "password": "wrong-password"}).status_code for _ in range(15)]
    assert 429 in codes and codes.index(429) == 10


def test_headers_and_docs(app):
    r = TestClient(app).get("/health")
    assert r.headers["X-Frame-Options"] == "DENY" and r.headers["X-Content-Type-Options"] == "nosniff" and r.headers["Cache-Control"] == "no-store"
    prod = create_app(settings("production"), make_tx("ardva_app", DB), make_tx("ardva_platform", DB))
    c = TestClient(prod)
    assert [c.get(p).status_code for p in sorted(DOCS)] == [404, 404]
    assert "Strict-Transport-Security" in c.get("/health").headers
