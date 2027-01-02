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
    # where files go: "local" (a volume) or "s3" (an S3-compatible store; app/integrations/object_store.py)
    file_storage: str = field(default_factory=lambda: os.environ.get("ARDVA_FILE_STORAGE", "local"))
    s3_bucket: str = field(default_factory=lambda: os.environ.get("ARDVA_S3_BUCKET", ""))
    s3_prefix: str = field(default_factory=lambda: os.environ.get("ARDVA_S3_PREFIX", ""))
    s3_endpoint_url: str = field(default_factory=lambda: os.environ.get("ARDVA_S3_ENDPOINT_URL", ""))
    s3_region: str = field(default_factory=lambda: os.environ.get("ARDVA_S3_REGION", ""))
    s3_kms_key_id: str = field(default_factory=lambda: os.environ.get("ARDVA_S3_KMS_KEY_ID", ""))
    # the address people open, e.g. https://ardva.example; single sign-on needs it to be sent back here
    public_url: str = field(default_factory=lambda: os.environ.get("ARDVA_PUBLIC_URL", ""))
    reader_lang: str = field(default_factory=lambda: os.environ.get("ARDVA_READER_LANG", "eng"))
    max_upload_bytes: int = field(default_factory=lambda: int(os.environ.get("ARDVA_MAX_UPLOAD_BYTES", str(50 * 1024 * 1024))))
    cookie_secure: bool = field(default_factory=lambda: _bool("ARDVA_COOKIE_SECURE", True))
    session_hours: int = field(default_factory=lambda: int(os.environ.get("ARDVA_SESSION_HOURS", "12")))
    issuer: str = field(default_factory=lambda: os.environ.get("ARDVA_ISSUER", "Ardva Solutions"))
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
        if self.file_storage not in {"local", "s3"}:
            raise RuntimeError("ARDVA_FILE_STORAGE is local or s3")
        if self.file_storage == "s3" and not self.s3_bucket:
            raise RuntimeError("ARDVA_S3_BUCKET is needed with ARDVA_FILE_STORAGE=s3")
        if self.environment in {"validation", "production"}:
            for name, url in (("ARDVA_PUBLIC_URL", self.public_url), ("ARDVA_S3_ENDPOINT_URL", self.s3_endpoint_url)):
                if url and not url.startswith("https://"):
                    raise RuntimeError(f"{name} must be an https:// address in validation and production")


COOKIE_NAME = "ardva_session"
PLATFORM_COOKIE_NAME = "ardva_platform_session"
SSO_COOKIE_NAME = "ardva_sso"
CLIENT_HEADER = "X-Ardva-Client"
