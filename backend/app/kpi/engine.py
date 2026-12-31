"""One calculation per KPI, used by every screen and report.

For a KPI and a month the engine runs the KPI's named query, which returns the
records behind it with their part in the figure (numerator, denominator, an
amount), and works the figure out from those rows:

    ratio         100 × numerator records ÷ denominator records ("x of y")
    count         numerator records
    avg / sum     average or total of the records' amounts (days, hours, %)
    availability  (required hours − breakdown hours) ÷ required hours × 100
    mtbf          (required − breakdown hours) ÷ breakdowns that started in the month
    inherent      MTBF ÷ (MTBF + MTTR) × 100
    failure_rate  breakdowns × 1,000 ÷ operating hours
    downtime_rate breakdown hours ÷ required hours × 100

Months are whole calendar months in the company's time zone; the current month
is partial and labelled so. Month-end positions that depend on today's state
("live") are saved by the scheduled worker at month end and read back from
there; a past month without a saved value says so instead of guessing.

The state compares the figure with the target: Met, Not met, Nothing due (no
records to measure), Not measured yet (with the reason), or, for a falling or
rising target, against the average of the previous six months (Nothing to
compare yet while there is no earlier value).
"""

from __future__ import annotations

import calendar
import datetime as dt
import json
from dataclasses import dataclass
from typing import Any
from zoneinfo import ZoneInfo

from app.db.base import Db
from app.db.queries import SQL

from .catalogue import CATALOGUE, DASHBOARDS, Kpi

STATES = ("met", "not_met", "nothing_due", "not_measured", "no_baseline")


@dataclass(frozen=True)
class Month:
    year: int
    month: int

    @staticmethod
    def parse(text: str) -> "Month":
        y, m = text.split("-")
        out = Month(int(y), int(m))
        if not 1 <= out.month <= 12 or not 2000 <= out.year <= 2100:
            raise ValueError("month")
        return out

    def __str__(self) -> str:
        return f"{self.year:04d}-{self.month:02d}"

    def shift(self, n: int) -> "Month":
        i = self.year * 12 + self.month - 1 + n
        return Month(i // 12, i % 12 + 1)

    def bounds(self, tz: ZoneInfo) -> tuple[dt.datetime, dt.datetime]:
        start = dt.datetime(self.year, self.month, 1, tzinfo=tz)
        nxt = self.shift(1)
        return start.astimezone(dt.timezone.utc), dt.datetime(nxt.year, nxt.month, 1, tzinfo=tz).astimezone(dt.timezone.utc)

    def hours(self) -> int:
        return calendar.monthrange(self.year, self.month)[1] * 24

    def first_day(self) -> dt.date:
        return dt.date(self.year, self.month, 1)


def last_complete_month(tz: ZoneInfo, now: dt.datetime | None = None) -> Month:
    local = (now or dt.datetime.now(dt.timezone.utc)).astimezone(tz)
    return Month(local.year, local.month).shift(-1)


def _num(v: Any) -> float | None:
    return None if v is None else float(v)


class KpiEngine:
    def time_zone(self, db: Db) -> ZoneInfo:
        return ZoneInfo(db.scalar("kpi_time_zone") or "UTC")

    def targets(self, db: Db) -> dict[str, dict]:
        out = {k.id: {"kind": k.target_kind, "value": k.target_value, "reason": None, "set_at": None, "set_by_name": None, "standard": True}
               for k in CATALOGUE.values()}
        for t in db.all("kpi_targets"):
            out[t["kpi_id"]] = {"kind": t["kind"], "value": _num(t["value"]), "reason": t["reason"], "set_at": t["set_at"],
                                "set_by_name": t["set_by_name"], "standard": False}
        return out

    # ---- one KPI, one month ------------------------------------------------------------------------------
    @staticmethod
    def by_department(kpi: Kpi) -> bool:
        """Whether this KPI's records carry a department, so a department filter applies to it."""
        return kpi.query is not None and " AS dept" in SQL[kpi.query]

    def compute(self, db: Db, kpi: Kpi, month: Month, tz: ZoneInfo, now: dt.datetime | None = None,
                modules: set[str] | None = None, with_records: bool = True, department: str | None = None) -> dict:
        now = now or dt.datetime.now(dt.timezone.utc)
        start, end = month.bounds(tz)
        base: dict[str, Any] = {"kpi": kpi.id, "month": str(month), "unit": kpi.unit, "value": None, "numerator": None, "denominator": None,
                "partial": end > now, "source": "records", "note": None, "records": []}
        if start > now:
            return {**base, "state_note": "This month has not started."}
        if kpi.not_measured:
            return {**base, "state_note": kpi.not_measured}
        if modules is not None and kpi.module not in modules:
            return {**base, "state_note": f"Needs the {kpi.module} module, which is off."}
        if kpi.position == "live":
            current = last_complete_month(tz, now)
            if end <= now and str(month) != str(current):
                snap = db.all("kpi_snapshots", kpi_id=kpi.id, since=month.first_day())
                snap = [s for s in snap if s["month"] == month.first_day()]
                if not snap:
                    return {**base, "state_note": "No month-end value was saved for this month."}
                s = snap[0]
                saved = {**base, "value": _num(s["value"]), "numerator": _num(s["numerator"]), "denominator": _num(s["denominator"]),
                         "source": "saved", "note": f"Saved at month end ({s['saved_at']:%d %b %Y})" if hasattr(s["saved_at"], "strftime") else None,
                         "records": (s["records"] if with_records else []), "state_note": s["state_note"]}
                if department and self.by_department(kpi) and kpi.mode in ("ratio", "count"):
                    recs = [r for r in s["records"] if r.get("dept") == department]
                    num = sum(1 for r in recs if r["in_num"] and r["in_den"])
                    den = sum(1 for r in recs if r["in_den"])
                    fig = ({"value": round(100 * num / den, 1) if den else None, "numerator": num, "denominator": den,
                            "state_note": None if den else "Nothing due in the period."} if kpi.mode == "ratio"
                           else {"value": float(sum(1 for r in recs if r["in_num"])), "numerator": None, "denominator": None, "state_note": None})
                    saved.update(fig, records=recs if with_records else [])
                elif department:
                    saved["note"] = "Site figure: these records carry no department."
                return saved
            base["note"] = "Position now; saved at month end" if end <= now else "Position now"
        as_of = min(end, now)
        start12 = (month.shift(-11).bounds(tz))[0]
        today = now.astimezone(tz).date()
        full = end <= now
        end_date = month.shift(1).first_day() if full else today + dt.timedelta(days=1)
        rows = db.all(kpi.query, start=start, end=min(end, now) if kpi.measured != "Month end" else end, start12=start12, as_of=as_of,
                      start_date=month.first_day(), end_date=end_date, start12_date=month.shift(-11).first_day(),
                      as_of_date=month.shift(1).first_day() if full else today, **kpi.params) if kpi.query else []
        site_note = None
        if department:
            if self.by_department(kpi):
                rows = [r for r in rows if r.get("dept") is not None and str(r["dept"]) == department]
            else:
                site_note = "Site figure: these records carry no department."
        figure = self._figure(db, kpi, month, rows, start, min(end, now), department if self.by_department(kpi) else None)
        records = [{"rid": str(r["rid"]), "ref": r["ref"], "kind": r["kind"], "in_num": bool(r["in_num"]), "in_den": bool(r["in_den"]),
                    "amount": _num(r["amount"]), "dept": str(r["dept"]) if r.get("dept") is not None else None} for r in rows] if with_records else []
        if kpi.mode == "count":
            records = [r for r in records if r["in_num"]]
        return {**base, **figure, "note": site_note or base["note"] or kpi.note, "records": records}

    def _figure(self, db: Db, kpi: Kpi, month: Month, rows: list[dict], start: dt.datetime, end: dt.datetime,
                department: str | None = None) -> dict:
        mode = kpi.mode
        num = sum(1 for r in rows if r["in_num"] and r["in_den"])
        den = sum(1 for r in rows if r["in_den"])
        amounts = [float(r["amount"]) for r in rows if r["in_num"] and r["amount"] is not None]
        if mode == "ratio":
            if kpi.id == "KPI-60":  # returns over orders: different records in numerator and denominator
                num = sum(1 for r in rows if r["in_num"])
            if den == 0:
                return {"numerator": num, "denominator": 0, "state_note": "Nothing due in the period."}
            return {"value": round(100 * num / den, 1), "numerator": num, "denominator": den}
        if mode == "count":
            return {"value": float(sum(1 for r in rows if r["in_num"]))}
        if mode in ("avg", "sum"):
            if not amounts:
                if mode == "sum":
                    return {"value": 0.0}
                return {"state_note": "Nothing to average in the period."}
            total = sum(amounts)
            return {"value": round(total / len(amounts) if mode == "avg" else total, 2), "numerator": round(total, 2),
                    "denominator": len(amounts)}
        # breakdown-hour figures over GMP-critical equipment in use
        assets = int(db.scalar("kpi_critical_assets", department_id=department) or 0)
        hours = (end - start).total_seconds() / 3600
        required = assets * hours
        down = sum(float(r["amount"] or 0) for r in rows)
        started = sum(1 for r in rows if r["in_num"])
        if required <= 0:
            return {"state_note": "No GMP-critical equipment in use."}
        if mode == "availability":
            return {"value": round(100 * (required - down) / required, 2), "numerator": round(required - down, 1), "denominator": round(required, 1)}
        if mode == "downtime_rate":
            return {"value": round(100 * down / required, 3), "numerator": round(down, 1), "denominator": round(required, 1)}
        operating = required - down
        if mode == "failure_rate":
            return {"value": round(1000 * started / operating, 3), "numerator": started, "denominator": round(operating, 1)}
        if started == 0:
            return {"numerator": round(operating, 1), "denominator": 0, "state_note": "No breakdowns in the period."}
        mtbf = operating / started
        if mode == "mtbf":
            return {"value": round(mtbf, 1), "numerator": round(operating, 1), "denominator": started}
        ended = [float(r["amount"]) for r in db.all("kpi_22", start=start, end=end) if r["amount"] is not None
                 and (department is None or ("dept" in r and str(r["dept"]) == department))]
        if not ended:
            return {"state_note": "No breakdown ended in the period, so there is no repair time."}
        mttr = sum(ended) / len(ended)
        return {"value": round(100 * mtbf / (mtbf + mttr), 2), "numerator": round(mtbf, 1), "denominator": round(mtbf + mttr, 1)}

    # ---- states, series, dashboards ------------------------------------------------------------------------
    @staticmethod
    def state(value: float | None, target: dict, previous: list[float | None], state_note: str | None) -> str:
        if value is None:
            return "nothing_due" if state_note and state_note.startswith(("Nothing", "No breakdown", "No GMP")) else "not_measured"
        kind = target["kind"]
        if kind == "min":
            return "met" if value >= target["value"] else "not_met"
        if kind == "max":
            return "met" if value <= target["value"] else "not_met"
        earlier = [p for p in previous[-6:] if p is not None]
        if not earlier:
            return "no_baseline"
        avg = sum(earlier) / len(earlier)
        return "met" if (value < avg if kind == "falling" else value > avg) or value == 0 and kind == "falling" else "not_met"

    def series(self, db: Db, kpi_id: str, to: Month, n: int = 12, modules: set[str] | None = None,
               now: dt.datetime | None = None, department: str | None = None) -> dict:
        kpi = CATALOGUE[kpi_id]
        tz = self.time_zone(db)
        target = self.targets(db)[kpi_id]
        # a falling or rising target compares with the six months before; other targets need only the months shown
        extra = 6 if target["kind"] in ("falling", "rising") else 0
        months = [to.shift(i) for i in range(-(n - 1 + extra), 1)]
        points = [self.compute(db, kpi, m, tz, now, modules, with_records=False, department=department) for m in months]
        values = [p["value"] for p in points]
        for i, p in enumerate(points):
            p["state"] = self.state(p["value"], target, values[max(0, i - 6):i], p.get("state_note"))
        return {"kpi": self.describe(kpi, target), "points": points[-n:]}

    def describe(self, kpi: Kpi, target: dict) -> dict:
        return {"id": kpi.id, "name": kpi.name, "calculation": kpi.calculation, "unit": kpi.unit, "measured": kpi.measured,
                "dashboards": list(kpi.dashboards), "chart": kpi.chart, "note": kpi.note, "not_measured": kpi.not_measured,
                "target": target, "module": kpi.module}

    def one(self, db: Db, kpi_id: str, month: Month, modules: set[str] | None = None, now: dt.datetime | None = None,
            department: str | None = None) -> dict:
        s = self.series(db, kpi_id, month, 2, modules, now, department)
        tz = self.time_zone(db)
        current = self.compute(db, CATALOGUE[kpi_id], month, tz, now, modules, with_records=True, department=department)
        current["state"] = s["points"][-1]["state"]
        prev = s["points"][0]
        current["previous"] = {"month": prev["month"], "value": prev["value"]}
        return {"kpi": s["kpi"], "value": current}

    def dashboard(self, db: Db, code: str, month: Month, modules: set[str] | None = None, now: dt.datetime | None = None,
                  department: str | None = None) -> dict:
        d = DASHBOARDS[code]
        tiles = []
        for kid in d["tiles"]:
            s = self.series(db, kid, month, 2, modules, now, department)
            cur, prev = s["points"][-1], s["points"][0]
            tiles.append({**s["kpi"], "value": cur, "previous": prev})
        charts = [self.series(db, kid, month, 12, modules, now, department) for kid in d["charts"]]
        return {"code": code, "title": d["title"], "month": str(month), "department": department, "tiles": tiles, "charts": charts}

    # ---- month-end values ----------------------------------------------------------------------------------
    def save_month_end(self, db: Db, month: Month, modules: set[str], now: dt.datetime | None = None, actor: str = "System") -> int:
        """Saves the month-end value of every position KPI for a month that has ended. Never overwrites."""
        tz = self.time_zone(db)
        now = now or dt.datetime.now(dt.timezone.utc)
        if month.bounds(tz)[1] > now:
            return 0
        saved = 0
        for kpi in CATALOGUE.values():
            if kpi.measured != "Month end" or kpi.not_measured or kpi.module not in modules:
                continue
            if db.scalar("kpi_snapshot_exists", kpi_id=kpi.id, month=month.first_day()):
                continue
            if kpi.position == "live" and str(month) != str(last_complete_month(tz, now)):
                continue  # a position from today is not the position of an older month end
            live = Kpi(**{**kpi.__dict__, "position": None}) if kpi.position == "live" else kpi
            v = self.compute(db, live, month, tz, now, modules)
            note = v.get("state_note")
            if kpi.position == "live":
                note = (note + " " if note else "") + "Saved after the month ended, from the records as they stood then."
            out = db.one("save_kpi_snapshot", kpi_id=kpi.id, month=month.first_day(), value=v["value"], numerator=v["numerator"],
                         denominator=v["denominator"], state_note=note, records=json.dumps(v["records"]), saved_by=actor)
            saved += 1 if out else 0
        return saved
