import uuid

import pytest

from app.security import passwords, totp
from app.security.tokens import SecretBox, hash_token, new_session_token, tenant_of_token


# ---- passwords ------------------------------------------------------------
def test_hash_and_verify():
    h = passwords.hash_password("correct horse battery staple", log2_n=12)
    assert h.startswith("scrypt$12$8$1$")
    assert passwords.verify_password("correct horse battery staple", h)
    assert not passwords.verify_password("correct horse battery stapler", h)


def test_each_hash_has_its_own_salt():
    assert passwords.hash_password("same password here", log2_n=12) != passwords.hash_password(
        "same password here", log2_n=12)


def test_verify_rejects_malformed_hash():
    assert not passwords.verify_password("x", "not-a-hash")
    assert not passwords.verify_password("x", "bcrypt$1$2$3$4$5")


def test_needs_rehash_when_cost_is_low():
    assert passwords.needs_rehash(passwords.hash_password("a long password!", log2_n=12))
    assert passwords.needs_rehash("garbage")


@pytest.mark.parametrize("pw,code", [
    ("short", "too_short"),
    ("jane.doe-is-signing-in", "contains_username"),
    ("wanjiku-summer-rain-2027", "contains_name"),
    ("password123", "too_common"),
    ("aaaaaaaaaaaaaaa", "too_common"),
])
def test_password_rules(pw, code):
    problems = passwords.check_password_rules(pw, min_length=12, username="jane.doe", full_name="Wanjiku Doe")
    assert code in {p.code for p in problems}


def test_password_rules_accept_a_passphrase():
    assert passwords.check_password_rules("river-lantern-copper-71", min_length=12, username="jane.doe",
                                          full_name="Wanjiku Doe") == []


def test_password_reuse_is_refused():
    old = passwords.hash_password("river-lantern-copper-71", log2_n=12)
    problems = passwords.check_password_rules("river-lantern-copper-71", min_length=12, username="u",
                                              full_name="A B", recent_hashes=[old])
    assert [p.code for p in problems] == ["reused"]


def test_temporary_password_shape():
    tmp = passwords.temporary_password()
    assert len(tmp) == 19 and tmp.count("-") == 3


# ---- TOTP (RFC 6238 appendix B, SHA-1) -------------------------------------
RFC_SECRET = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"  # ASCII "12345678901234567890"


@pytest.mark.parametrize("t,expected", [
    (59, "94287082"), (1111111109, "07081804"), (1111111111, "14050471"),
    (1234567890, "89005924"), (2000000000, "69279037"), (20000000000, "65353130"),
])
def test_totp_rfc6238_vectors(t, expected):
    assert totp.code_at(RFC_SECRET, t // 30, digits=8) == expected


def test_totp_verify_window_and_replay():
    secret = totp.new_secret()
    now = 1_800_000_000.0
    step = totp.current_step(now)
    code = totp.code_at(secret, step)
    assert totp.verify(secret, code, last_step=None, now=now) == step
    assert totp.verify(secret, code, last_step=step, now=now) is None, "a code is never accepted twice"
    previous = totp.code_at(secret, step - 1)
    assert totp.verify(secret, previous, last_step=None, now=now) == step - 1, "one step of clock drift"
    too_old = totp.code_at(secret, step - 3)
    assert totp.verify(secret, too_old, last_step=None, now=now) is None
    assert totp.verify(secret, "12ab56", last_step=None, now=now) is None


def test_totp_uri():
    uri = totp.provisioning_uri("ABC", account="jane@alpha", issuer="Ardva Solutions")
    assert uri.startswith("otpauth://totp/Ardva%20Solutions%3Ajane%40alpha?secret=ABC")


# ---- tokens and secret box --------------------------------------------------
def test_session_token_carries_tenant_and_only_hash_is_kept():
    tenant = uuid.uuid4()
    token, digest = new_session_token(tenant)
    assert tenant_of_token(token) == tenant
    assert digest == hash_token(token) and len(digest) == 64 and token not in digest
    assert tenant_of_token("garbage") is None
    assert tenant_of_token("not-a-uuid.abc") is None


def test_secret_box_binds_context():
    import base64
    import os

    box = SecretBox(base64.b64encode(os.urandom(32)).decode())
    sealed = box.seal("JBSWY3DPEHPK3PXP", context="tenant-a")
    assert box.open(sealed, context="tenant-a") == "JBSWY3DPEHPK3PXP"
    with pytest.raises(Exception):
        box.open(sealed, context="tenant-b")
    with pytest.raises(ValueError):
        SecretBox(base64.b64encode(b"short").decode())
