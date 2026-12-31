"""Settings from the environment. Secrets come from the key vault through the
environment; nothing secret is stored in the repository."""

from __future__ import annotations

import os
from dataclasses import dataclass, field


def _bool(name: str, default: bool) -> bool:
    value = os.environ.get(name)
    return default if value is None else value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    database_url: str = field(default_factory=lambda: os.environ.get(
        "ARDVA_DATABASE_URL", "postgresql+psycopg://ardva_app@localhost:5432/ardva"))
    platform_database_url: str = field(default_factory=lambda: os.environ.get(
        "ARDVA_PLATFORM_DATABASE_URL", "postgresql+psycopg://ardva_platform@localhost:5432/ardva"))
    # optional: the read-only reporting store (role ardva_reporting, primary or a streaming replica)
    reporting_database_url: str = field(default_factory=lambda: os.environ.get("ARDVA_REPORTING_DATABASE_URL", ""))
    # email and SMS delivery of notifications (app/integrations/delivery.py); unset channels fail with a reason
    smtp_host: str = field(default_factory=lambda: os.environ.get("ARDVA_SMTP_HOST", ""))
    smtp_port: int = field(default_factory=lambda: int(os.environ.get("ARDVA_SMTP_PORT", "587")))
    smtp_user: str = field(default_factory=lambda: os.environ.get("ARDVA_SMTP_USER", ""))
    smtp_password: str = field(default_factory=lambda: os.environ.get("ARDVA_SMTP_PASSWORD", ""))
    mail_from: str = field(default_factory=lambda: os.environ.get("ARDVA_MAIL_FROM", ""))
    sms_url: str = field(default_factory=lambda: os.environ.get("ARDVA_SMS_URL", ""))
    sms_token: str = field(default_factory=lambda: os.environ.get("ARDVA_SMS_TOKEN", ""))
    # base64 of 32 random bytes; encrypts stored authenticator secrets
    secret_box_key: str = field(default_factory=lambda: os.environ.get("ARDVA_SECRET_BOX_KEY", ""))
    # base64 of 32 random bytes; keyed hash of badge numbers
    badge_pepper: str = field(default_factory=lambda: os.environ.get("ARDVA_BADGE_PEPPER", ""))
    file_storage_dir: str = field(default_factory=lambda: os.environ.get("ARDVA_FILE_STORAGE_DIR", "/var/lib/ardva/files"))
    reader_lang: str = field(default_factory=lambda: os.environ.get("ARDVA_READER_LANG", "eng"))
    max_upload_bytes: int = field(default_factory=lambda: int(os.environ.get("ARDVA_MAX_UPLOAD_BYTES", str(50 * 1024 * 1024))))
    cookie_secure: bool = field(default_factory=lambda: _bool("ARDVA_COOKIE_SECURE", True))
    session_hours: int = field(default_factory=lambda: int(os.environ.get("ARDVA_SESSION_HOURS", "12")))
    issuer: str = field(default_factory=lambda: os.environ.get("ARDVA_ISSUER", "Ad Solutions"))
    allowed_origins: tuple[str, ...] = field(default_factory=lambda: tuple(
        o.strip() for o in os.environ.get("ARDVA_ALLOWED_ORIGINS", "").split(",") if o.strip()))
    environment: str = field(default_factory=lambda: os.environ.get("ARDVA_ENVIRONMENT", "development"))

    def check(self) -> None:
        missing = [n for n, v in (("ARDVA_SECRET_BOX_KEY", self.secret_box_key),
                                  ("ARDVA_BADGE_PEPPER", self.badge_pepper)) if not v]
        if missing:
            raise RuntimeError(f"missing settings: {', '.join(missing)}")
        if self.environment in {"validation", "production"} and not self.cookie_secure:
            raise RuntimeError("secure cookies are required in validation and production")


COOKIE_NAME = "ardva_session"
PLATFORM_COOKIE_NAME = "ardva_platform_session"
CLIENT_HEADER = "X-Ardva-Client"
