"""Home and the search box: figures counted from the records as they stand, and records found by number or name.

Read only. A section is there only when its module is switched on and the person may read that module's records, so
Home and the search never show more than the lists do."""

from __future__ import annotations

from typing import Any

from app.db.base import Db
from app.domain.policy import Principal, can

FOUND = 12


def _like(words: str) -> str:
    """The words as typed: % and _ are ordinary characters here, not wildcards."""
    return "%" + words.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


class OverviewService:
    @staticmethod
    def _enabled(db: Db) -> set[str]:
        return {m["code"] for m in db.all("enabled_modules")}

    def for_user(self, db: Db, p: Principal) -> dict[str, Any]:
        on = self._enabled(db)
        out: dict[str, Any] = {}
        if "quality" in on and can(p, "quality.read"):
            tz = db.scalar("kpi_time_zone") or "UTC"
            out["quality"] = {"counts": db.one("overview_quality"),
                              "deviation_months": db.all("overview_deviation_months", tz=tz),
                              "capa_months": db.all("overview_capa_months", tz=tz),
                              "open_by_department": db.all("overview_open_by_department"),
                              "recurring": db.all("overview_recurring")}
        if "production" in on and can(p, "production.read"):
            out["production"] = {"counts": db.one("overview_production")}
        if "engineering" in on and can(p, "eng.read"):
            out["engineering"] = {"counts": db.one("overview_engineering")}
        if "warehouse" in on and can(p, "stock.read"):
            out["warehouse"] = {"counts": db.one("overview_warehouse")}
        if "training" in on and can(p, "training.read"):
            out["training"] = {"counts": db.one("overview_training")}
        return out

    def find(self, db: Db, p: Principal, words: str) -> list[dict]:
        words = words.strip()
        if len(words) < 2:
            return []
        on, like = self._enabled(db), _like(words)
        rows: list[dict] = []
        if "quality" in on:  # without quality.read: only the person's own reports and CAPAs, as in the lists
            rows += db.all("find_quality_records", words=like, can_read=can(p, "quality.read"), user_id=p.user_id)
        if "production" in on and can(p, "production.read"):
            rows += db.all("find_production_records", words=like)
        if "warehouse" in on and can(p, "stock.read"):
            rows += db.all("find_warehouse_records", words=like)
        if "engineering" in on and can(p, "eng.read"):
            rows += db.all("find_engineering_records", words=like)
        if "training" in on and can(p, "training.read"):
            rows += db.all("find_training_records", words=like)
        typed = words.lower()
        # The number typed in full first, then numbers that contain it, then names.
        rows.sort(key=lambda r: (r["number"].lower() != typed, typed not in r["number"].lower()))
        return rows[:FOUND]
