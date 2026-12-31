"""Writes deploy/.env for a local run, with random passwords and keys.

    python deploy/make-env.py        (Windows: py deploy\\make-env.py)

Refuses to overwrite an existing deploy/.env: the database keeps the passwords it was first started with, and the
keys decrypt what was stored with them. Never commit or share deploy/.env.
"""

import base64
import os
import secrets
import sys
from pathlib import Path

target = Path(__file__).resolve().parent / ".env"
if target.exists():
    sys.exit(f"{target} already exists; delete it only if you also remove the database (see RUN-ON-DESKTOP.md).")


def password() -> str:
    return secrets.token_urlsafe(24)


def key() -> str:
    return base64.b64encode(os.urandom(32)).decode()


target.write_text(
    "# Made by deploy/make-env.py for a local run. Never commit or share this file.\n"
    f"POSTGRES_PASSWORD={password()}\n"
    f"ARDVA_APP_PASSWORD={password()}\n"
    f"ARDVA_PLATFORM_PASSWORD={password()}\n"
    f"ARDVA_SECRET_BOX_KEY={key()}\n"
    f"ARDVA_BADGE_PEPPER={key()}\n",
    encoding="utf-8",
)
print(f"Wrote {target}")
