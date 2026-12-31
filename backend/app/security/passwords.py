"""Password hashing and password rules.

Hashes use scrypt from the Python standard library (memory-hard, accepted by
OWASP), stored as ``scrypt$<log2 N>$<r>$<p>$<salt b64>$<hash b64>`` so the cost
can be raised later without breaking stored hashes.

The rules follow NIST SP 800-63B: a minimum length, no reuse of recent
passwords, not the user's own name, not a common password. Composition rules
(one upper case letter, one digit ...) are not imposed, because they make
passwords weaker in practice.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from dataclasses import dataclass
from typing import Iterable

LOG2_N = 15
R = 8
P = 1
DKLEN = 32
_MAXMEM = 128 * 1024 * 1024

# A short list of passwords that appear in every breach list. Production also
# checks a larger list loaded from a file (see docs/security.md).
COMMON_PASSWORDS = frozenset({
    "password", "password1", "password123", "123456789012", "qwertyuiop", "letmein123",
    "welcome123", "iloveyou123", "admin123456", "changeme123", "passw0rd1234", "111111111111",
    "123123123123", "abcdefghijkl", "qwerty123456", "football1234", "monkey123456",
})


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def hash_password(password: str, *, log2_n: int = LOG2_N) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**log2_n, r=R, p=P,
                            dklen=DKLEN, maxmem=_MAXMEM)
    return f"scrypt${log2_n}${R}${P}${_b64(salt)}${_b64(digest)}"


def verify_password(password: str, stored: str) -> bool:
    """Constant-time check of a password against a stored hash."""
    try:
        scheme, log2_n, r, p, salt_b64, hash_b64 = stored.split("$")
        if scheme != "scrypt":
            return False
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(hash_b64)
        digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2 ** int(log2_n), r=int(r),
                                p=int(p), dklen=len(expected), maxmem=_MAXMEM)
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(digest, expected)


def needs_rehash(stored: str) -> bool:
    try:
        scheme, log2_n, r, p, *_ = stored.split("$")
    except ValueError:
        return True
    return scheme != "scrypt" or int(log2_n) < LOG2_N or int(r) != R or int(p) != P


# A hash of a random password, used to spend the same time when the user name
# does not exist, so response times do not reveal which user names exist.
DUMMY_HASH = hash_password(secrets.token_urlsafe(24))


@dataclass(frozen=True)
class PasswordProblem:
    code: str
    message: str


def check_password_rules(
    password: str,
    *,
    min_length: int,
    username: str,
    full_name: str,
    recent_hashes: Iterable[str] = (),
) -> list[PasswordProblem]:
    problems: list[PasswordProblem] = []
    if len(password) < min_length:
        problems.append(PasswordProblem("too_short", f"Use at least {min_length} characters."))
    if len(password) > 128:
        problems.append(PasswordProblem("too_long", "Use at most 128 characters."))
    lowered = password.lower()
    if username and username.lower() in lowered:
        problems.append(PasswordProblem("contains_username", "Do not use your user name in the password."))
    name_parts = [part for part in full_name.lower().split() if len(part) >= 3]
    if any(part in lowered for part in name_parts):
        problems.append(PasswordProblem("contains_name", "Do not use your name in the password."))
    if lowered in COMMON_PASSWORDS or len(set(password)) < 4:
        problems.append(PasswordProblem("too_common", "This password is too easy to guess."))
    if any(verify_password(password, old) for old in recent_hashes):
        problems.append(PasswordProblem("reused", "Do not reuse one of your recent passwords."))
    return problems


def temporary_password() -> str:
    """A one-time password for a new account or a reset; the user must change it."""
    alphabet = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKMNPQRSTUVWXYZ23456789"
    groups = ["".join(secrets.choice(alphabet) for _ in range(4)) for _ in range(4)]
    return "-".join(groups)
