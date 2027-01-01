"""Audit trail review, integrity check and export; file storage with checksums."""

from __future__ import annotations

import datetime as dt
import hashlib
import os
import uuid
from pathlib import Path
from typing import Protocol

from app.core.config import Settings
from app.db.base import Db
from app.domain.errors import DomainError, Forbidden, Invalid, NotFound
from app.domain.policy import Principal, require

from .common import AuthState, Pending, log

ACTIONS = ("INSERT", "UPDATE", "DELETE", "SIGN", "SIGN_IN", "SIGN_IN_FAILED", "SIGN_IN_REFUSED", "SIGN_OUT",
           "ACCOUNT_LOCKED", "MFA_ENROLLED", "MFA_VERIFIED", "MFA_FAILED", "PASSWORD_CHANGED",
           "PASSWORD_CHANGE_FAILED", "PASSWORD_RESET", "SIGNATURE_FAILED", "SESSION_ENDED", "AUDIT_EXPORTED",
           "FILE_INTEGRITY_FAILED", "ACCESS_DENIED", "DOCUMENT_PRINTED", "DOCUMENT_EXPORTED", "FORM_PRINTED")


class AuditService:
    def search(self, db: Db, p: Principal, *, table_name: str | None = None, record_id: str | None = None,
               user_id: uuid.UUID | None = None, action: str | None = None, date_from: dt.datetime | None = None,
               date_to: dt.datetime | None = None, before_id: int | None = None, limit: int = 100) -> list[dict]:
        require(p, "audit.read")
        return db.all("search_audit", table_name=table_name, record_id=record_id, user_id=user_id, action=action,
                      date_from=date_from, date_to=date_to, before_id=before_id,
                      limit=max(1, min(int(limit), 500)))

    def verify(self, db: Db, p: Principal) -> dict:
        require(p, "audit.verify")
        result = db.must("verify_chain")
        log(db, "AUDIT_VERIFIED", table="audit.audit_event", details=result)
        return result

    def export(self, db: Db, p: Principal, *, date_from: dt.datetime | None, date_to: dt.datetime | None) -> list[dict]:
        """All events in the period, with the hashes, for offline verification
        (backend/app/domain/audit_chain.py) by an inspector."""
        require(p, "audit.read")
        rows = db.all("export_audit", date_from=date_from, date_to=date_to)
        log(db, "AUDIT_EXPORTED", table="audit.audit_event",
            details={"from": date_from, "to": date_to, "events": len(rows)})
        return rows


# ---------------------------------------------------------------------------
class Storage(Protocol):
    def put(self, key: str, data: bytes) -> None: ...
    def get(self, key: str) -> bytes: ...


class LocalStorage:
    """Files on a local or mounted volume (on-premise and development).
    The cloud uses an S3-compatible store with the same interface (S3Storage)."""

    def __init__(self, root: str) -> None:
        self.root = Path(root)

    def _path(self, key: str) -> Path:
        path = (self.root / key).resolve()
        if self.root.resolve() not in path.parents:
            raise Invalid("Bad storage key.")
        return path

    def put(self, key: str, data: bytes) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".part")
        with open(tmp, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)

    def get(self, key: str) -> bytes:
        return self._path(key).read_bytes()


def make_storage(settings: Settings) -> Storage:
    """The file store the settings name; the API and the worker must use the same one."""
    if settings.file_storage == "s3":
        from app.integrations.object_store import S3Storage
        return S3Storage(settings.s3_bucket, prefix=settings.s3_prefix, endpoint_url=settings.s3_endpoint_url,
                         region=settings.s3_region, kms_key_id=settings.s3_kms_key_id)
    return LocalStorage(settings.file_storage_dir)


ALLOWED_TYPES = {"application/pdf", "image/png", "image/jpeg", "image/tiff", "text/csv", "text/plain",
                 "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                 "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}


class FileService:
    def __init__(self, storage: Storage, max_bytes: int) -> None:
        self.storage = storage
        self.max_bytes = max_bytes

    def upload(self, db: Db, state: AuthState, *, data: bytes, name: str, content_type: str,
               retention_class: str = "gmp_record") -> dict:
        require(state.principal, "files.upload")
        if len(data) > self.max_bytes:
            raise Invalid(f"The file is larger than {self.max_bytes // (1024 * 1024)} MB.", code="too_large")
        if content_type not in ALLOWED_TYPES:
            raise Invalid("This type of file cannot be stored.", code="bad_type")
        digest = hashlib.sha256(data).hexdigest()
        today = dt.date.today()
        key = f"{state.tenant_id}/{today:%Y/%m}/{uuid.uuid4()}"
        self.storage.put(key, data)
        row = db.must("create_file", sha256=digest, size_bytes=len(data), content_type=content_type,
                     original_name=Path(name).name[:200], storage_key=key, retention_class=retention_class,
                     created_by=state.principal.user_id)
        return {"id": row["id"], "sha256": digest, "size_bytes": len(data)}

    def download(self, db: Db, state: AuthState, file_id: uuid.UUID, pending: Pending) -> tuple[dict, bytes | None]:
        """Checks the checksum on every read; a mismatch or a missing file is logged and nothing is served."""
        meta = db.one("get_file", file_id=file_id)
        if meta is None:
            raise NotFound("The file was not found.")
        if not db.scalar("may_read_file", file_id=file_id):
            raise Forbidden("You do not have access to this file.")
        try:
            data = self.storage.get(meta["storage_key"])
        except FileNotFoundError:
            data = None
        if data is None or hashlib.sha256(data).hexdigest() != meta["sha256"]:
            log(db, "FILE_INTEGRITY_FAILED", table="core.file_object", record=file_id,
                details={"cause": "missing" if data is None else "checksum"})
            pending.fail(IntegrityFailure("The stored file does not match its checksum. "
                                          "Quality assurance has been notified."))
            return meta, None
        return meta, data


class IntegrityFailure(DomainError):
    status = 500
    code = "file_integrity_failed"
