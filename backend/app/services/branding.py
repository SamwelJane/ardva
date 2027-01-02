"""The look of a company's workspace: who may change it, and what is accepted."""

from __future__ import annotations

import io
import uuid
import warnings

from PIL import Image

from app.db.base import Db
from app.domain import branding as rules
from app.domain.errors import Invalid, StaleVersion
from app.domain.policy import Principal, require

from .audit_files import FileService
from .common import need_reason

LOGO_BYTES, ICON_BYTES = 512 * 1024, 128 * 1024
NONE = {"primary_colour": None, "secondary_colour": None, "accent_colour": None, "font": "system", "logo_file_id": None, "icon_file_id": None}


class BrandingService:
    def __init__(self, files: FileService) -> None:
        self.files = files

    def theme(self, db: Db) -> dict | None:
        """What every signed-in person of the company gets with their session. None: the platform's own look."""
        row = db.one("get_branding")
        return {k: row[k] for k in NONE} if row else None

    def get(self, db: Db, p: Principal) -> dict:
        require(p, "settings.manage")
        return db.one("get_branding") or {**NONE, "row_version": 0, "updated_at": None, "updated_by_name": None}

    def save(self, db: Db, p: Principal, *, values: dict, row_version: int, reason: str) -> dict:
        require(p, "settings.manage")
        values = {k: values.get(k, d) for k, d in NONE.items()}
        rules.check(values["primary_colour"], values["secondary_colour"], values["accent_colour"])
        self._picture(db, values["logo_file_id"], "logo_file_id", LOGO_BYTES, square=False)
        self._picture(db, values["icon_file_id"], "icon_file_id", ICON_BYTES, square=True)
        db.set_reason(need_reason(reason))
        done = db.one("update_branding", row_version=row_version, **values) if row_version else db.one("create_branding", **values)
        if done is None:
            raise StaleVersion("Someone else changed the branding. Reload it and try again.")
        return self.get(db, p)

    def _picture(self, db: Db, file_id: uuid.UUID | None, field: str, most: int, *, square: bool) -> None:
        if file_id is None:
            return

        def refuse(why: str) -> Invalid:
            return Invalid(why, code="bad_picture", details={"fields": {field: why}})
        meta = db.one("get_file", file_id=file_id)
        if meta is None or meta["content_type"] not in ("image/png", "image/jpeg") or not db.scalar("may_read_file", file_id=file_id):
            raise refuse("Choose a PNG or JPEG picture.")
        if meta["size_bytes"] > most:
            raise refuse(f"The picture is larger than {most // 1024} KB. Save it smaller.")
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", Image.DecompressionBombWarning)
                with Image.open(io.BytesIO(self.files.storage.get(meta["storage_key"])), formats=("PNG", "JPEG")) as im:
                    width, height = im.size
                    im.verify()
        except Exception as e:  # noqa: BLE001  (whatever the decoder says, it is not a picture we can show)
            raise refuse("The file is not a readable picture.") from e
        if max(width, height) > 4000 or min(width, height) < 16:
            raise refuse("The picture must be 16 to 4000 pixels wide and high.")
        if square and not 0.8 <= width / height <= 1.25:
            raise refuse("The icon must be square.")
