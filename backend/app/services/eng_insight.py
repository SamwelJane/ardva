"""Engineering overview, calendar, utilities, reports, scanning and labels. Nothing here changes a record.

Everything is counted from the records. What looks ahead is named as such, with what it assumes."""

from __future__ import annotations

import datetime as dt
from typing import Any

from app.db.base import Db
from app.domain import reliability
from app.domain.errors import Invalid, NotFound
from app.domain.policy import Principal, can, require
from app.output.labels import asset_label

from .common import require_module
from .output import OutputService

# code -> (title, query, basis, takes a period, what else the person needs: module and permission)
REPORTS: dict[str, tuple[str, str | None, str, bool, tuple[str, str] | None]] = {
    "assets": ("Asset status", "eng_report_assets", "current", False, None),
    "calibration": ("Calibration plan", "eng_report_calibration", "current", False, None),
    "plans": ("Maintenance and inspection plans", "eng_report_plans", "current", False, None),
    "backlog": ("Open work", "eng_report_backlog", "current", False, None),
    "parts": ("Spare parts against stock", "eng_report_parts", "current", False, ("warehouse", "stock.read")),
    "work": ("Finished work", "eng_report_work", "past", True, None),
    "recurring": ("Breakdowns that came back", "eng_report_recurring", "past", True, None),
    "labour": ("Hours worked", "eng_report_labour", "past", True, None),
    "contractors": ("Work by contractors", "eng_report_contractors", "past", True, None),
    "excursions": ("Monitoring excursions", "eng_report_excursions", "past", True, None),
    "missed_cleaning": ("Cleaning done late or missed", "eng_report_cleaning", "past", True, None),
    "pest": ("Pest control activity", "eng_report_pest", "past", True, None),
    "waste": ("Waste", "eng_report_waste", "past", True, None),
    "ahead": ("Planned work in the next 90 days", "eng_report_ahead", "forecast", False, None),
    "failure_risk": ("Chance of a breakdown", None, "forecast", False, None),
}
BASIS = {"current": "As the records stand now.", "past": "What was recorded in the period."}
ASSUMES = {
    "ahead": "A forecast, not a record: it assumes that every plan stays as it is and that each task is done on its day.",
    "failure_risk": "An estimate, not a record. It is worked out only for assets with at least five breakdowns in the last three years, from the times between them (Weibull, median ranks). "
                    "It assumes that the asset is used and maintained as before. Few breakdowns make a wide range: use it to choose what to look at, not to postpone maintenance.",
}


class EngInsightMixin:
    MODULE: str
    READ: str
    _record: Any
    documents: Any

    def _read(self, db: Db, p: Principal) -> None:
        require_module(db, self.MODULE)
        require(p, self.READ)

    @staticmethod
    def _tz(db: Db) -> str:
        return str(db.scalar("kpi_time_zone") or "UTC")

    def overview(self, db: Db, p: Principal) -> dict:
        self._read(db, p)
        tz, today = self._tz(db), dt.date.today()
        ahead = db.all("eng_calendar", late_only=False, date_from=today, date_to=today + dt.timedelta(days=14), tz=tz)
        return {"counts": db.must("eng_counts"), "attention": db.all("eng_attention"), "next": ahead[:10], "next_total": len(ahead), "months": db.all("eng_months", tz=tz)}

    def calendar(self, db: Db, p: Principal, date_from: dt.date, date_to: dt.date) -> dict:
        self._read(db, p)
        if date_from > date_to or (date_to - date_from).days > 400:
            raise Invalid("Choose a period of at most 400 days.", code="bad_period", details={"fields": {"date_to": "Not before the first day, and at most 400 days after it."}})
        tz = self._tz(db)
        return {"date_from": date_from, "date_to": date_to, "items": db.all("eng_calendar", late_only=False, date_from=date_from, date_to=date_to, tz=tz),
                "late": db.all("eng_calendar", late_only=True, date_from=None, date_to=None, tz=tz)}

    def utilities(self, db: Db, p: Principal) -> dict:
        self._read(db, p)
        rows = db.all("eng_utilities")
        points = db.all("eng_utility_points")
        known = {r["id"] for r in rows}
        return {"utilities": [{**r, "points": [x for x in points if x["asset_id"] == r["id"]]} for r in rows], "other_points": [x for x in points if x["asset_id"] not in known]}

    def report_list(self, db: Db, p: Principal) -> list[dict]:
        self._read(db, p)
        return [{"code": k, "title": v[0], "basis": v[2], "period": v[3]} for k, v in REPORTS.items() if self._may(db, p, v[4])]

    @staticmethod
    def _may(db: Db, p: Principal, needs: tuple[str, str] | None) -> bool:
        return needs is None or (bool(db.scalar("module_enabled", code=needs[0])) and can(p, needs[1]))

    def report(self, db: Db, p: Principal, code: str, date_from: dt.date | None, date_to: dt.date | None) -> dict:
        self._read(db, p)
        if code not in REPORTS or not self._may(db, p, REPORTS[code][4]):
            raise NotFound("There is no such report.")
        title, query, basis, period, _ = REPORTS[code]
        today = dt.date.today()
        first, last = date_from or today - dt.timedelta(days=90), date_to or today
        if period and first > last:
            raise Invalid("The first day is after the last day.", code="bad_period", details={"fields": {"date_from": "Not after the last day."}})
        rows = self._failure_risk(db) if query is None else db.all(query, **({"date_from": first, "date_to": last} if period else {}))
        return {"code": code, "title": title, "basis": basis, "basis_text": ASSUMES.get(code) or BASIS[basis], "date_from": first if period else None,
                "date_to": last if period else None, "rows": rows}

    def _failure_risk(self, db: Db) -> list[dict]:
        end = dt.datetime.now(dt.timezone.utc)
        start = end - dt.timedelta(days=1096)
        by: dict[Any, list[dict]] = {}
        for r in db.all("reliability_breakdowns", since=start):
            by.setdefault(r["asset_id"], []).append(r)
        out = []
        for items in by.values():
            events = [(r["failed_at"], r["verified_at"]) for r in items]
            chance = reliability.chance_of_failure(events, start, end, 30)
            if chance is not None:
                s = reliability.summary(events, start, end)
                low, high = reliability.mtbf_range(s["failures"], s["period_hours"] - s["downtime_hours"])
                out.append({"_id": items[0]["asset_id"], "_kind": "assets", "number": items[0]["number"], "name": items[0]["name"], "breakdowns": s["failures"],
                            "days_since_last": round((end - max(e[1] for e in events)).total_seconds() / 86400), "chance_in_30_days_pct": round(100 * chance),
                            "mtbf_days": round(s["mtbf_hours"] / 24, 1), "mtbf_low_days": round(low / 24, 1), "mtbf_high_days": round(high / 24, 1) if high else None,
                            "pattern": reliability.pattern(s["weibull_shape"])})
        return sorted(out, key=lambda r: -r["chance_in_30_days_pct"])

    CHOICES = {"assets": "choose_assets", "areas": "choose_areas", "standards": "choose_standards", "contractors": "choose_contractors", "work_orders": "choose_open_work",
               "technicians": "choose_technicians", "documents": "choose_documents", "materials": "choose_materials"}

    def lookups(self, db: Db, p: Principal, name: str) -> list[dict]:
        self._read(db, p)
        if name not in self.CHOICES:
            raise NotFound("There is no such list.")
        if name in ("documents", "materials") and not db.scalar("module_enabled", code="documents" if name == "documents" else "warehouse"):
            return []
        rows = db.all(self.CHOICES[name])
        if name == "documents":
            rows = [r for r in rows if can(p, "docs.read", r["department_id"])]
        return [{"id": r["id"], "value": str(r["id"]) if name == "materials" else r["value"], "label": r["label"]} for r in rows]

    def scan(self, db: Db, p: Principal, text: str) -> dict:
        self._read(db, p)
        number = text.strip().upper()
        if len(number) < 2:
            raise Invalid("Scan or type a number.", code="bad_record", details={"fields": {"code": "Scan or type a number."}})
        return {"read": number, "found": db.all("eng_scan", number=number) or db.all("scan_serial_no", number=number)}

    def label(self, db: Db, p: Principal, record_id: Any) -> tuple[str, bytes]:
        self._read(db, p)
        a = self._record(db, "assets", record_id)
        return f"{a['number']}-label.pdf", asset_label(OutputService().layout(db), a, printed_by=p.username, printed_at=dt.datetime.now(dt.timezone.utc))

    def procedures(self, db: Db, p: Principal) -> list[dict]:
        self._read(db, p)
        return self.documents(db, p)
