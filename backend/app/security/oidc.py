"""OpenID Connect, the part a relying party needs: discovery, the authorization address (code flow with PKCE),
the code exchange and the checks on the ID token. No database and no session here, so it can be tested on its own.

Everything is fetched over HTTPS without following redirects, so a directory address cannot be used to make the
server read something else, and the answers are limited in size.
"""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any, Protocol

import jwt

ALGORITHMS = ["RS256", "PS256", "ES256"]  # never "none" and never a shared-secret algorithm
LEEWAY_SECONDS = 60
MAX_BYTES = 1024 * 1024
TIMEOUT_SECONDS = 10


class OidcError(Exception):
    """The directory could not be reached or its answer was not acceptable. The text is for the log, not the person."""


class Transport(Protocol):
    def get(self, url: str) -> dict: ...
    def post_form(self, url: str, form: dict[str, str], headers: dict[str, str]) -> dict: ...


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001
        return None


class HttpsTransport:
    def __init__(self) -> None:
        self._opener = urllib.request.build_opener(_NoRedirect)

    def _open(self, req: urllib.request.Request) -> dict:
        if not req.full_url.startswith("https://"):
            raise OidcError("the directory is reached over HTTPS only")
        try:
            with self._opener.open(req, timeout=TIMEOUT_SECONDS) as resp:
                body = resp.read(MAX_BYTES + 1)
        except urllib.error.HTTPError as exc:
            raise OidcError(f"{urllib.parse.urlsplit(req.full_url).netloc} answered {exc.code}") from exc
        except OSError as exc:
            raise OidcError(f"{urllib.parse.urlsplit(req.full_url).netloc} could not be reached: {exc}") from exc
        if len(body) > MAX_BYTES:
            raise OidcError("the answer is too large")
        try:
            data = json.loads(body)
        except ValueError as exc:
            raise OidcError("the answer is not JSON") from exc
        if not isinstance(data, dict):
            raise OidcError("the answer is not a JSON object")
        return data

    def get(self, url: str) -> dict:
        return self._open(urllib.request.Request(url, headers={"Accept": "application/json"}))

    def post_form(self, url: str, form: dict[str, str], headers: dict[str, str]) -> dict:
        return self._open(urllib.request.Request(url, data=urllib.parse.urlencode(form).encode(), method="POST", headers={
            "Accept": "application/json", "Content-Type": "application/x-www-form-urlencoded", **headers}))


@dataclass(frozen=True)
class Challenge:
    """What is kept by the browser (sealed) between leaving for the directory and coming back."""
    state: str
    nonce: str
    verifier: str

    @staticmethod
    def new() -> "Challenge":
        return Challenge(secrets.token_urlsafe(32), secrets.token_urlsafe(32), secrets.token_urlsafe(48))


@dataclass(frozen=True)
class Identity:
    issuer: str
    subject: str
    second_factor: bool


class OidcClient:
    def __init__(self, transport: Transport | None = None) -> None:
        self.transport: Transport = transport or HttpsTransport()

    def discover(self, issuer: str) -> dict[str, Any]:
        meta = self.transport.get(issuer.rstrip("/") + "/.well-known/openid-configuration")
        if meta.get("issuer") != issuer:
            raise OidcError(f"the directory calls itself {meta.get('issuer')!r}, not {issuer!r}")
        for key in ("authorization_endpoint", "token_endpoint", "jwks_uri"):
            if not str(meta.get(key) or "").startswith("https://"):
                raise OidcError(f"{key} is missing or not HTTPS")
        return meta

    def authorization_url(self, issuer: str, client_id: str, redirect_uri: str, challenge: Challenge) -> str:
        endpoint = self.discover(issuer)["authorization_endpoint"]
        digest = hashlib.sha256(challenge.verifier.encode()).digest()
        query = urllib.parse.urlencode({
            "response_type": "code", "client_id": client_id, "redirect_uri": redirect_uri, "scope": "openid",
            "state": challenge.state, "nonce": challenge.nonce, "code_challenge_method": "S256",
            "code_challenge": base64.urlsafe_b64encode(digest).rstrip(b"=").decode()})
        return endpoint + ("&" if "?" in endpoint else "?") + query

    def exchange(self, issuer: str, client_id: str, client_secret: str | None, redirect_uri: str, code: str,
                 challenge: Challenge) -> Identity:
        meta = self.discover(issuer)
        form = {"grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri,
                "code_verifier": challenge.verifier, "client_id": client_id}
        headers: dict[str, str] = {}
        if client_secret:
            methods = meta.get("token_endpoint_auth_methods_supported") or ["client_secret_basic"]
            if "client_secret_basic" in methods:
                pair = f"{urllib.parse.quote(client_id, safe='')}:{urllib.parse.quote(client_secret, safe='')}"
                headers["Authorization"] = "Basic " + base64.b64encode(pair.encode()).decode()
            else:
                form["client_secret"] = client_secret
        answer = self.transport.post_form(meta["token_endpoint"], form, headers)
        token = answer.get("id_token")
        if not isinstance(token, str):
            raise OidcError("the directory sent no ID token")
        return self.verify(token, self.transport.get(meta["jwks_uri"]), issuer, client_id, challenge.nonce)

    def verify(self, token: str, jwks: dict, issuer: str, client_id: str, nonce: str) -> Identity:
        try:
            head = jwt.get_unverified_header(token)
            if head.get("alg") not in ALGORITHMS:
                raise OidcError(f"algorithm {head.get('alg')!r} is not accepted")
            keys = [k for k in jwt.PyJWKSet.from_dict(jwks).keys
                    if k.public_key_use in (None, "sig") and (head.get("kid") is None or k.key_id == head["kid"])]
            if len(keys) != 1:
                raise OidcError("the signing key was not found")
            claims = jwt.decode(token, keys[0].key, algorithms=[head["alg"]], audience=client_id, issuer=issuer,
                                leeway=LEEWAY_SECONDS, options={"require": ["exp", "iat", "iss", "aud", "sub"]})
        except jwt.PyJWTError as exc:
            raise OidcError(f"the ID token was refused: {exc}") from exc
        audience = claims["aud"]
        if isinstance(audience, list) and len(audience) > 1 and claims.get("azp") != client_id:
            raise OidcError("the ID token is for another application")
        if claims.get("azp") not in (None, client_id):
            raise OidcError("the ID token was issued to another application")
        if not secrets.compare_digest(str(claims.get("nonce") or "").encode(), nonce.encode()):
            raise OidcError("the ID token does not answer this sign-in")
        subject = claims["sub"]
        if not isinstance(subject, str) or not 1 <= len(subject) <= 255:
            raise OidcError("the ID token names nobody")
        amr = claims.get("amr")
        return Identity(issuer, subject, isinstance(amr, list) and "mfa" in amr)
