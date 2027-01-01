"""Data analytics: the KPI catalogue, the ten dashboards, the records behind every figure, signed target
changes and the saved month-end values. Every figure comes from app/kpi/engine.py, so a KPI is worked out
in one place and is the same on every screen and report."""

from __future__ import annotations

import datetime as dt
import uuid
from typing import Any

from app.db.base import Db
from app.domain.errors import Invalid, NotFound
from app.domain.policy import Principal, require
from app.kpi.catalogue import CATALOGUE, DASHBOARDS
from app.kpi.engine import KpiEngine, Month, last_complete_month
from app.kpi.extras import DashboardExtras
from app.kpi.memo import Memo

from .admin import SignatureService
from .auth import AuthService
from .common import AuthState, Pending, require_module


class AnalyticsService:
    MODULE = "analytics"

    def __init__(self, auth: AuthService, signatures: SignatureService) -> None:
        self.auth = auth
        self.signatures = signatures
        self.engine = KpiEngine()
        self.extras = DashboardExtras(self.engine)

    def _modules(self, db: Db) -> set[str]:
        return {r["code"] for r in db.all("enabled_modules")}

    def _month(self, db: Db, text: str | None) -> Month:
        if not text:
            return last_complete_month(self.engine.time_zone(db))
        try:
            return Month.parse(text)
        except (ValueError, TypeError):
            raise Invalid("Give the month as YYYY-MM.", code="bad_month") from None

    def _kpi(self, kpi_id: str) -> str:
        k = kpi_id.upper()
        if k not in CATALOGUE:
            raise NotFound("There is no such KPI in the catalogue.")
        return k

    def _ready(self, db: Db, p: Principal) -> set[str]:
        require_module(db, self.MODULE)
        require(p, "analytics.read")
        return self._modules(db)

    def catalogue(self, db: Db, p: Principal, month: str | None = None) -> dict:
        mods = self._ready(db, p)
        m = self._month(db, month)
        targets = self.engine.targets(db)
        return {"month": str(m), "kpis": [self.engine.describe(k, targets[k.id]) | {"available": not k.not_measured and k.module in mods}
                                          for k in CATALOGUE.values()],
                "dashboards": [{"code": c, "title": d["title"]} for c, d in DASHBOARDS.items()]}

    def _department(self, db: Db, department: str | None) -> str | None:
        if not department:
            return None
        try:
            key = str(uuid.UUID(department))
        except ValueError:
            raise Invalid("Choose a department from the list.", code="bad_department") from None
        if not any(str(d["id"]) == key for d in db.all("list_departments")):
            raise NotFound("There is no such department.")
        return key

    def departments(self, db: Db) -> list[dict]:
        return [{"id": str(d["id"]), "name": d["name"], "site": d["site_name"]} for d in db.all("list_departments") if d["active"]]

    def kpi(self, db: Db, p: Principal, kpi_id: str, month: str | None = None, department: str | None = None) -> dict:
        mods = self._ready(db, p)
        k = self._kpi(kpi_id)
        m = self._month(db, month)
        dep = self._department(db, department)
        out = self.engine.one(db, k, m, mods, department=dep)
        out["series"] = self.engine.series(db, k, m, 12, mods, department=dep)["points"]
        out["by_department"] = self.engine.by_department(CATALOGUE[k])
        out["history"] = db.all("kpi_target_history", kpi_id=k)
        return out

    def dashboard(self, db: Db, p: Principal, code: str, month: str | None = None, department: str | None = None,
                  control: dict | None = None) -> dict:
        """Tiles, month-by-month KPI charts, the dashboard's own panels and its "Needs attention" records.
        With a department, KPIs whose records carry a department are limited to it; the rest stay site figures
        and say so."""
        mods = self._ready(db, p)
        if code not in DASHBOARDS:
            raise NotFound("There is no such dashboard.")
        db = Memo(db)  # type: ignore[assignment]  # tiles, charts and the scorecard share most of their queries
        m = self._month(db, month)
        dep = self._department(db, department)
        out = self.engine.dashboard(db, code, m, mods, department=dep)
        for t in out["tiles"]:
            t["by_department"] = self.engine.by_department(CATALOGUE[t["id"]])
        out["panels"] = self.extras.panels(db, code, m, mods, department=dep, control=control)
        out["attention"] = self.extras.attention(db, code, mods, department=dep)
        out["departments"] = self.departments(db)
        return out

    def set_target(self, db: Db, state: AuthState, kpi_id: str, data: dict, pending: Pending) -> dict | None:
        p = state.principal
        require_module(db, self.MODULE)
        require(p, "kpi.target")
        k = self._kpi(kpi_id)
        kind = data.get("kind")
        value = data.get("value")
        if kind not in ("min", "max", "falling", "rising"):
            raise Invalid("Choose the kind of target.", code="bad_target", details={"fields": {"kind": "Required."}})
        if kind in ("min", "max") and value is None:
            raise Invalid("Give the target value.", code="bad_target", details={"fields": {"value": "Required."}})
        if kind in ("falling", "rising"):
            value = None
        unit = CATALOGUE[k].unit
        if unit == "%" and value is not None and not 0 <= float(value) <= 100:
            raise Invalid("A percentage target is between 0 and 100.", code="bad_target", details={"fields": {"value": "0 to 100."}})
        reason = (data.get("reason") or "").strip()
        if len(reason) < 10:
            raise Invalid("Give the reason for the new target.", code="bad_target", details={"fields": {"reason": "At least 10 characters."}})
        sig = data.get("signature") or {}
        method = self.auth.check_signature(db, state, sig.get("password", ""), sig.get("code"), pending)
        if method is None:
            return None
        new_id = uuid.uuid4()
        old = self.engine.targets(db)[k]
        s = self.signatures.sign(db, state, record_table="analytics.kpi_target", record_id=str(new_id), record_version=1, meaning="approved",
                                 content={"kpi": k, "from": {"kind": old["kind"], "value": old["value"]}, "to": {"kind": kind, "value": value}},
                                 reason=reason, auth_method=method)
        db.set_reason(f"Target of {CATALOGUE[k].name} changed: {reason}")
        db.must("set_kpi_target", id=new_id, kpi_id=k, kind=kind, value=value, reason=reason, user_id=p.user_id, signature_id=s["id"])
        db.set_reason(None)
        return {"kpi": k, "kind": kind, "value": value}

    def save_month_end(self, db: Db, now: dt.datetime | None = None) -> int:
        """For the scheduled worker: saves last month's month-end positions once."""
        if not db.scalar("module_enabled", code=self.MODULE):
            return 0
        tz = self.engine.time_zone(db)
        db.set_reason("Month-end KPI values saved")
        n = self.engine.save_month_end(db, last_complete_month(tz, now), self._modules(db), now, actor="System (scheduled worker)")
        db.set_reason(None)
        return n

    def tasks(self, db: Db, p: Principal) -> dict[str, list[dict[str, Any]]]:
        return {}
