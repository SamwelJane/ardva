"""HTTP tests of the FastAPI layer: cookies, the client header rule, stages,
error format, a signed module switch and the audit export. Needs FastAPI and
httpx (installed in CI by requirements-dev.txt) and a PostgreSQL."""

from __future__ import annotations

import base64
import os

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient  # noqa: E402

from app.api.v1.admin import spreadsheet_safe  # noqa: E402
from app.core.config import Settings  # noqa: E402
from app.db.base import Context  # noqa: E402
from app.domain import audit_chain  # noqa: E402
from app.main import create_app  # noqa: E402
from app.security import passwords, totp  # noqa: E402
from app.security.tokens import SecretBox  # noqa: E402
from tests.pgutil import migrate, requires_pg  # noqa: E402
from tests.pgwire import WireTxFactory  # noqa: E402

pytestmark = requires_pg
DB = "ardva_apitest"
H = {"X-Ardva-Client": "web"}


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    migrate(DB)
    settings = Settings(secret_box_key=base64.b64encode(os.urandom(32)).decode(),
                        badge_pepper=base64.b64encode(os.urandom(32)).decode(),
                        file_storage_dir=str(tmp_path_factory.mktemp("files")), cookie_secure=False)
    box = SecretBox(settings.secret_box_key)
    platform_tx = WireTxFactory(DB, "ardva_platform")
    secret = totp.new_secret()
    with platform_tx(Context()) as db:
        sid = db.sql("INSERT INTO platform.staff (email, full_name, password_hash) VALUES ($1,$2,$3) RETURNING id",
                     "ops@ardva.example", "Ops Person", passwords.hash_password("platform-staff-passphrase-1"))[0]["id"]
        db.sql("UPDATE platform.staff SET mfa_secret_enc = $1, mfa_enabled = true WHERE id = $2",
               box.seal(secret, context=f"staff:{sid}"), str(sid))
    from tests.test_services import make_tx
    app = create_app(settings, make_tx("ardva_app", DB), make_tx("ardva_platform", DB))
    c = TestClient(app)
    c.staff_secret = secret
    return c


def test_state_changes_need_the_client_header(client):
    r = client.post("/api/v1/auth/sign-in", json={"company_code": "X", "username": "abc", "password": "x"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "client_header_missing"


def test_security_headers(client):
    r = client.get("/health")
    assert r.headers["X-Frame-Options"] == "DENY" and r.headers["Cache-Control"] == "no-store"


def test_full_foundation_flow(client):
    staff = TestClient(client.app)
    assert staff.post("/platform/v1/sign-in", headers=H,
                      json={"email": "ops@ardva.example", "password": "platform-staff-passphrase-1"}).json()["stage"] == "mfa"
    assert staff.get("/platform/v1/tenants").status_code == 403
    code = totp.code_at(client.staff_secret, totp.current_step())
    assert staff.post("/platform/v1/mfa", headers=H, json={"code": code}).status_code == 200
    made = staff.post("/platform/v1/tenants", headers=H, json={
        "code": "ALPHA", "name": "Demo Company Alpha (test)", "is_demo": True, "admin_username": "admin.alpha",
        "admin_full_name": "Alpha Administrator", "admin_email": "admin@alpha.example"})
    assert made.status_code == 201, made.text
    temp = made.json()["admin_temporary_password"]

    admin = TestClient(client.app)
    bad = admin.post("/api/v1/auth/sign-in", headers=H, json={"company_code": "ALPHA", "username": "admin.alpha",
                                                                 "password": "wrong"})
    assert bad.status_code == 401 and bad.json()["error"]["code"] == "sign_in_failed"
    r = admin.post("/api/v1/auth/sign-in", headers=H, json={"company_code": "alpha", "username": "admin.alpha",
                                                              "password": temp})
    assert r.json() == {"stage": "mfa_enrol"}
    assert "httponly" in r.headers["set-cookie"].lower() and "samesite=strict" in r.headers["set-cookie"].lower()
    assert admin.get("/api/v1/users").json()["error"]["code"] == "stage_mfa_enrol"
    secret = admin.post("/api/v1/auth/mfa/enrol/start", headers=H).json()["secret"]
    r = admin.post("/api/v1/auth/mfa/enrol/confirm", headers=H, json={"code": totp.code_at(secret, totp.current_step())})
    assert r.json() == {"stage": "change_password"}
    r = admin.post("/api/v1/auth/password", headers=H, json={"current_password": temp, "new_password": "short"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "password_rules"
    r = admin.post("/api/v1/auth/password", headers=H,
                   json={"current_password": temp, "new_password": "copper-river-lantern-74"})
    assert r.json() == {"stage": "done"}

    me = admin.get("/api/v1/auth/me").json()
    assert me["tenant"]["code"] == "ALPHA" and "modules.manage" in me["permissions"] and me["modules"] == []

    mods = admin.get("/api/v1/modules").json()
    quality = next(m for m in mods if m["code"] == "quality")
    r = admin.put("/api/v1/modules/quality", headers=H, json={
        "enabled": True, "row_version": quality["row_version"], "reason": "Validated for go-live",
        "signature": {"password": "wrong password"}})
    assert r.status_code == 401 and r.json()["error"]["code"] == "signature_failed"
    r = admin.put("/api/v1/modules/quality", headers=H, json={
        "enabled": True, "row_version": quality["row_version"], "reason": "Validated for go-live",
        "signature": {"password": "copper-river-lantern-74"}})
    assert r.status_code == 200 and r.json()["enabled"] is True
    assert [m["code"] for m in admin.get("/api/v1/auth/me").json()["modules"]] == ["quality"]

    r = admin.patch("/api/v1/settings", headers=H, json={"row_version": 1, "reason": ""})
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid"

    export = admin.get("/api/v1/audit/export?format=json")
    assert export.status_code == 200 and "attachment" in export.headers["content-disposition"]
    as_csv = admin.get("/api/v1/audit/export?format=csv")
    assert as_csv.status_code == 200 and as_csv.text.startswith("id,occurred_at")
    assert [spreadsheet_safe(v) for v in ("=1+1", "@x", "-1", "plain", None, 5)] == ["'=1+1", "'@x", "'-1", "plain", None, 5]
    rows = export.json()
    assert audit_chain.verify(rows).ok
    assert admin.post("/api/v1/audit/verify", headers=H).status_code == 403, "company admin has no audit.verify"

    r = admin.get("/api/v1/documents")
    assert r.status_code == 403 and r.json()["error"]["code"] == "module_off"
    docs = next(m for m in admin.get("/api/v1/modules").json() if m["code"] == "documents")
    r = admin.put("/api/v1/modules/documents", headers=H, json={
        "enabled": True, "row_version": docs["row_version"], "reason": "Validated",
        "signature": {"password": "copper-river-lantern-74"}})
    assert r.json()["roles_added"] == 11
    assert any(p["code"] == "docs.release" for p in admin.get("/api/v1/permissions").json())
    r = admin.get("/api/v1/documents")
    assert r.status_code == 403 and r.json()["error"]["details"]["permission"] == "docs.read"
    assert len(admin.get("/api/v1/document-groups").json()["groups"]) == 4

    assert admin.post("/api/v1/auth/sign-out", headers=H).status_code == 204
    assert admin.get("/api/v1/users").status_code == 401
