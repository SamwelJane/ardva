"""Session tokens and the encryption of stored second-factor secrets."""

from __future__ import annotations

import base64
import hashlib
import secrets
import uuid

from cryptography.hazmat.primitives.ciphers.aead import AESGCM


def new_session_token(tenant_id: uuid.UUID | str) -> tuple[str, str]:
    """Token = '<tenant id>.<random>'. The tenant part lets the API set the company
    for the request before it looks the session up; only the SHA-256 is stored."""
    token = f"{tenant_id}.{secrets.token_urlsafe(32)}"
    return token, hash_token(token)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def tenant_of_token(token: str) -> uuid.UUID | None:
    head, _, rest = token.partition(".")
    if not rest:
        return None
    try:
        return uuid.UUID(head)
    except ValueError:
        return None


class SecretBox:
    """AES-256-GCM for secrets kept in the database (authenticator secrets).
    The key comes from the key management service via the environment; the
    tenant id is bound as associated data, so a value copied to another
    company's row does not decrypt."""

    VERSION = "v1"

    def __init__(self, key_b64: str) -> None:
        key = base64.b64decode(key_b64)
        if len(key) != 32:
            raise ValueError("the secret box key must be 32 bytes, base64 encoded")
        self._aead = AESGCM(key)

    def seal(self, plaintext: str, *, context: str) -> str:
        nonce = secrets.token_bytes(12)
        sealed = self._aead.encrypt(nonce, plaintext.encode("utf-8"), context.encode("utf-8"))
        return f"{self.VERSION}:{base64.b64encode(nonce + sealed).decode('ascii')}"

    def open(self, value: str, *, context: str) -> str:
        version, _, body = value.partition(":")
        if version != self.VERSION:
            raise ValueError("unknown secret box version")
        raw = base64.b64decode(body)
        return self._aead.decrypt(raw[:12], raw[12:], context.encode("utf-8")).decode("utf-8")
