"""Single sign-on: the ID token checks on their own, then the whole flow over HTTP against a stand-in directory that
signs real tokens and enforces PKCE. The directory is reached through a transport object, so nothing leaves the test."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import time
from urllib.parse import parse_qs, urlsplit

import pytest

pytest.importorskip("jwt")
import jwt  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import rsa  # noqa: E402

from app.security.oidc import Challenge, HttpsTransport, OidcClient, OidcError  # noqa: E402

ISSUER = "https://login.example/tenant"
CLIENT = "ardva-client"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def jwk(key, kid="k1") -> dict:
    return {**json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key())), "kid": kid, "use": "sig", "alg": "RS256"}


def id_token(key=KEY, alg="RS256", kid="k1", drop=(), **over) -> str:
    now = int(time.time())
    claims = {"iss": ISSUER, "aud": CLIENT, "sub": "sub-1", "iat": now, "exp": now + 300, "nonce": "n", **over}
    return jwt.encode({k: v for k, v in claims.items() if k not in drop}, key, algorithm=alg, headers={"kid": kid})


class Directory:
    """Answers discovery, keys and the token endpoint; a code works once and only with its PKCE verifier."""

    def __init__(self) -> None:
        self.codes: dict[str, dict] = {}
        self.subject, self.amr, self.up = "sub-1", None, True
        self.issuer, self.seen_auth, self.over = ISSUER, "", {}

    def get(self, url: str) -> dict:
        if not self.up:
            raise OidcError("down")
        if url == ISSUER + "/.well-known/openid-configuration":
            return {"issuer": self.issuer, "authorization_endpoint": ISSUER + "/authorize",
                    "token_endpoint": ISSUER + "/token", "jwks_uri": ISSUER + "/keys"}
        assert url == ISSUER + "/keys"
        return {"keys": [jwk(KEY)]}

    def authorize(self, url: str) -> dict:
        q = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
        code = f"code-{len(self.codes)}"
        self.codes[code] = q
        return {"code": code, "state": q["state"]}

    def post_form(self, url: str, form: dict, headers: dict) -> dict:
        q = self.codes.pop(form["code"], None)
        if q is None or b64(hashlib.sha256(form["code_verifier"].encode()).digest()) != q["code_challenge"] \
                or form["redirect_uri"] != q["redirect_uri"]:
            raise OidcError("invalid_grant")
        self.seen_auth = headers.get("Authorization", "")
        return {"id_token": id_token(sub=self.subject, nonce=q["nonce"], **({"amr": self.amr} if self.amr else {}), **self.over)}


def check(token: str, nonce: str = "n"):
    return OidcClient(Directory()).verify(token, {"keys": [jwk(KEY)]}, ISSUER, CLIENT, nonce)


def test_a_good_token_names_the_person():
    who = check(id_token())
    assert (who.issuer, who.subject, who.second_factor) == (ISSUER, "sub-1", False)
    assert check(id_token(amr=["pwd", "mfa"])).second_factor
    assert not check(id_token(amr="mfa")).second_factor
    assert check(id_token(aud=[CLIENT, "x"], azp=CLIENT)).subject == "sub-1"


@pytest.mark.parametrize("why,token", [
    ("another key", lambda: id_token(key=OTHER)),
    ("unknown key id", lambda: id_token(kid="k2")),
    ("unsigned", lambda: b64(b'{"alg":"none","kid":"k1"}') + "." + id_token().split(".")[1] + "."),
    ("shared-secret algorithm", lambda: id_token(key="a" * 40, alg="HS256")),
    ("expired", lambda: id_token(exp=int(time.time()) - 120)),
    ("issued in the future", lambda: id_token(iat=int(time.time()) + 600)),
    ("another issuer", lambda: id_token(iss="https://evil.example")),
    ("another application", lambda: id_token(aud="other")),
    ("several audiences without azp", lambda: id_token(aud=[CLIENT, "x"])),
    ("issued to another application", lambda: id_token(azp="other")),
    ("another sign-in", lambda: id_token(nonce="stolen")),
    ("no nonce", lambda: id_token(drop=("nonce",))),
    ("no expiry", lambda: id_token(drop=("exp",))),
    ("no subject", lambda: id_token(drop=("sub",))),
    ("empty subject", lambda: id_token(sub="")),
    ("not a token", lambda: "x.y.z"),
])
def test_a_bad_token_is_refused(why, token):
    with pytest.raises(OidcError):
        check(token())


def test_the_directory_must_call_itself_what_was_configured():
    d = Directory()
    d.issuer = "https://evil.example"
    with pytest.raises(OidcError):
        OidcClient(d).authorization_url(ISSUER, CLIENT, "https://a.example/sso/callback", Challenge.new())


def test_only_https_is_fetched():
    for url in ("http://login.example/x", "file:///etc/passwd"):
        with pytest.raises(OidcError):
            HttpsTransport().get(url)


# ---- the whole flow over HTTP -------------------------------------------------------------------------------
pytest.importorskip("fastapi")
pytest.importorskip("httpx")
from fastapi.testclient import TestClient  # noqa: E402

from app.core.config import Settings  # noqa: E402
from app.db.base import Context  # noqa: E402
from app.main import create_app  # noqa: E402
from app.security import passwords  # noqa: E402
from tests.pgutil import migrate, psql, requires_pg  # noqa: E402
from tests.pgwire import WireTxFactory  # noqa: E402
from tests.test_services import make_tx  # noqa: E402

DB = "ardva_ssotest"
H = {"X-Ardva-Client": "web"}
PW = "copper-river-lantern-74"


class World:
    pass


@pytest.fixture(scope="module")
def w(tmp_path_factory):
    migrate(DB)
    key = base64.b64encode(os.urandom(32)).decode()
    x = World()
    x.app = create_app(Settings(secret_box_key=key, badge_pepper=key, cookie_secure=False, public_url="https://ardva.example",
                                file_storage_dir=str(tmp_path_factory.mktemp("f"))), make_tx("ardva_app", DB), make_tx("ardva_platform", DB))
    x.directory = Directory()
    x.app.state.services.sso.client = OidcClient(x.directory)
    h = passwords.hash_password(PW)
    with WireTxFactory(DB, "ardva_platform")(Context()) as db:
        for code, user in (("ALPHA", "admin.alpha"), ("BETA", "admin.beta")):
            db.sql("SELECT core.provision_tenant($1, $2, 'cloud', 'pharma', 'Africa/Nairobi', true, $3, 'Test Admin', 'a@a.test', $4, 'Test')",
                   code, f"{code} (test)", user, h)
    psql(DB, "SET session_replication_role = replica; UPDATE core.app_user SET must_change_password = false;"
             " UPDATE core.tenant_setting SET mfa_required = false;")
    return x


def password_client(w, user="admin.alpha", company="ALPHA") -> TestClient:
    c = TestClient(w.app)
    r = c.post("/api/v1/auth/sign-in", headers=H, json={"company_code": company, "username": user, "password": PW})
    assert r.json() == {"stage": "done"}, r.text
    return c


def configure(c, **over):
    row = c.get("/api/v1/settings/sso").json()
    return c.put("/api/v1/settings/sso", headers=H, json={
        "issuer": ISSUER, "client_id": CLIENT, "client_secret": None, "trust_mfa": False, "enabled": True,
        "row_version": row["row_version"], "reason": "Directory agreed with IT", **over})


def sso(w, c=None, company="ALPHA"):
    c = c or TestClient(w.app)
    r = c.post("/api/v1/auth/sso/start", headers=H, json={"company_code": company})
    assert r.status_code == 200, r.text
    return c, c.post("/api/v1/auth/sso/complete", headers=H, json=w.directory.authorize(r.json()["url"]))


@requires_pg
def test_01_not_offered_until_set_up(w):
    c = TestClient(w.app)
    answers = [c.post("/api/v1/auth/sso/start", headers=H, json={"company_code": code}) for code in ("ALPHA", "NOPE")]
    assert [a.json()["error"]["code"] for a in answers] == ["sso_not_offered"] * 2 and answers[0].json() == answers[1].json()
    admin = password_client(w)
    assert configure(admin, issuer="http://login.example").status_code == 422
    r = configure(admin, client_secret="directory-secret")
    assert r.status_code == 200, r.text
    row = admin.get("/api/v1/settings/sso").json()
    assert row["has_secret"] and row["enabled"] and row["redirect_uri"] == "https://ardva.example/sso/callback"
    assert "directory-secret" not in json.dumps(row) and "client_secret_enc" not in row
    assert configure(admin, row_version=99).json()["error"]["code"] == "stale_version"


@requires_pg
def test_02_an_unlinked_account_does_not_get_in(w):
    c, r = sso(w)
    assert r.status_code == 401 and "not linked" in r.json()["error"]["message"]
    assert c.get("/api/v1/auth/me").status_code == 401


@requires_pg
def test_03_linking_needs_the_password_and_the_same_person(w):
    c = password_client(w)
    assert c.get("/api/v1/auth/sso/link").json()["linked"] is False
    r = c.post("/api/v1/auth/sso/link", headers=H, json={"password": "wrong"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "wrong_password"
    url = c.post("/api/v1/auth/sso/link", headers=H, json={"password": PW}).json()["url"]
    back = w.directory.authorize(url)
    # the flow started by one person cannot be finished in another person's session
    beta = password_client(w, "admin.beta", "BETA")
    beta.cookies.set("ardva_sso", c.cookies.get("ardva_sso"), path="/api/v1/auth/sso")
    assert beta.post("/api/v1/auth/sso/complete", headers=H, json=back).status_code == 401
    back = w.directory.authorize(c.post("/api/v1/auth/sso/link", headers=H, json={"password": PW}).json()["url"])
    r = c.post("/api/v1/auth/sso/complete", headers=H, json=back)
    assert r.json() == {"stage": "done", "linked": True}, r.text
    assert c.get("/api/v1/auth/sso/link").json()["linked"] is True
    assert c.post("/api/v1/auth/sso/link", headers=H, json={"password": PW}).json()["error"]["code"] == "sso_already_linked"


@requires_pg
def test_04_sign_in_through_the_directory(w):
    c, r = sso(w)
    assert r.json() == {"stage": "done", "linked": False}, r.text
    assert "samesite=strict" in r.headers["set-cookie"].lower() and "httponly" in r.headers["set-cookie"].lower()
    assert c.get("/api/v1/auth/me").json()["user"]["username"] == "admin.alpha"
    assert w.directory.seen_auth.startswith("Basic ")
    assert next(u for u in c.get("/api/v1/users").json() if u["username"] == "admin.alpha")["sso_linked"] is True
    # a signature still needs the person's own password
    q = next(m for m in c.get("/api/v1/modules").json() if m["code"] == "quality")
    r = c.put("/api/v1/modules/quality", headers=H, json={"enabled": True, "row_version": q["row_version"], "reason": "Validated",
                                                          "signature": {"password": "not-the-password"}})
    assert r.json()["error"]["code"] == "signature_failed"
    events = c.get("/api/v1/audit", params={"action": "SIGN_IN"}).json()
    assert any('"sso"' in json.dumps(e) for e in events)


@requires_pg
def test_05_a_flow_belongs_to_its_browser_and_works_once(w):
    c = TestClient(w.app)
    back = w.directory.authorize(c.post("/api/v1/auth/sso/start", headers=H, json={"company_code": "ALPHA"}).json()["url"])
    assert TestClient(w.app).post("/api/v1/auth/sso/complete", headers=H, json=back).status_code == 401  # another browser
    assert c.post("/api/v1/auth/sso/complete", headers=H, json={**back, "state": "x"}).status_code == 401
    assert c.post("/api/v1/auth/sso/complete", headers=H, json=back).status_code == 200
    assert c.post("/api/v1/auth/sso/complete", headers=H, json=back).status_code == 401  # used


@requires_pg
def test_06_a_flow_expires(w, monkeypatch):
    c = TestClient(w.app)
    back = w.directory.authorize(c.post("/api/v1/auth/sso/start", headers=H, json={"company_code": "ALPHA"}).json()["url"])
    real = time.time
    monkeypatch.setattr("app.services.sso.time.time", lambda: real() + 700)
    assert c.post("/api/v1/auth/sso/complete", headers=H, json=back).status_code == 401


@requires_pg
def test_07_another_company_with_the_same_directory_stays_apart(w):
    assert configure(password_client(w, "admin.beta", "BETA")).status_code == 200
    _, r = sso(w, company="BETA")
    assert r.status_code == 401  # sub-1 is linked in ALPHA only


@requires_pg
def test_08_the_second_factor_is_asked_unless_the_directory_did_it(w):
    psql(DB, "SET session_replication_role = replica; UPDATE core.app_user SET mfa_enabled = true, mfa_secret_enc = 'x' WHERE username = 'admin.alpha';")
    try:
        w.directory.amr = ["pwd", "mfa"]
        c, r = sso(w)
        assert r.json()["stage"] == "mfa" and c.get("/api/v1/users").json()["error"]["code"] == "stage_mfa"  # not trusted
        psql(DB, "SET session_replication_role = replica; UPDATE core.sso_provider SET trust_mfa = true;")
        assert sso(w)[1].json()["stage"] == "done"
        w.directory.amr = ["pwd"]
        assert sso(w)[1].json()["stage"] == "mfa"
    finally:
        w.directory.amr = None
        psql(DB, "SET session_replication_role = replica; UPDATE core.app_user SET mfa_enabled = false, mfa_secret_enc = NULL;")


@requires_pg
def test_09_a_disabled_person_and_a_failing_directory(w):
    psql(DB, "SET session_replication_role = replica; UPDATE core.app_user SET status = 'disabled' WHERE username = 'admin.alpha';")
    assert sso(w)[1].status_code == 401
    psql(DB, "SET session_replication_role = replica; UPDATE core.app_user SET status = 'active' WHERE username = 'admin.alpha';")
    w.directory.over = {"aud": "other"}
    assert sso(w)[1].status_code == 401
    w.directory.over = {}
    w.directory.up = False
    r = TestClient(w.app).post("/api/v1/auth/sso/start", headers=H, json={"company_code": "ALPHA"})
    assert r.status_code == 502 and r.json()["error"]["code"] == "sso_unavailable"
    w.directory.up = True


@requires_pg
def test_10_the_secret_goes_only_to_the_directory_it_was_entered_for(w):
    admin = password_client(w)
    assert configure(admin).status_code == 200 and admin.get("/api/v1/settings/sso").json()["has_secret"]
    assert configure(admin, issuer="https://other.example").status_code == 200
    assert admin.get("/api/v1/settings/sso").json()["has_secret"] is False
    assert admin.get("/api/v1/auth/sso/link").json()["linked"] is False  # links belong to the earlier directory
    assert configure(admin, client_secret="again").status_code == 200


@requires_pg
def test_11_unlinking_ends_sessions(w):
    c, r = sso(w)
    assert r.status_code == 200
    uid = c.get("/api/v1/auth/me").json()["user"]["id"]
    assert c.post(f"/api/v1/users/{uid}/sso/unlink", headers=H, json={"reason": "Changed directory account"}).status_code == 204
    assert c.get("/api/v1/auth/me").status_code == 401
    assert sso(w)[1].status_code == 401


@requires_pg
def test_12_mobile_number_over_http(w):
    c = password_client(w)
    uid = c.get("/api/v1/auth/me").json()["user"]["id"]
    bad = c.post(f"/api/v1/users/{uid}/mobile", headers=H, json={"mobile": "0700 000 001", "reason": "SMS alerts"})
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "bad_mobile"
    assert c.post(f"/api/v1/users/{uid}/mobile", headers=H, json={"mobile": "+254 700 000 001", "reason": "SMS alerts"}).status_code == 200
    assert next(u for u in c.get("/api/v1/users").json() if u["id"] == uid)["mobile"] == "+254700000001"
    assert c.post(f"/api/v1/users/{uid}/mobile", headers=H, json={"mobile": None, "reason": "Phone returned"}).status_code == 200
    assert next(u for u in c.get("/api/v1/users").json() if u["id"] == uid)["mobile"] is None
