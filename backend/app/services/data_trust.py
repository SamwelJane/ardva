"""Whether the figures can be trusted: each source of data with its owner and age, checks that list the records
weakening a figure, and how imports, loads and messages are doing. A check never corrects a record."""

from __future__ import annotations

import datetime as dt
from typing import Any

from app.db.base import Db
from app.db.queries import SQL, params_of
from app.domain.errors import Invalid, NotFound
from app.domain.policy import Principal, can, require
from app.kpi.catalogue import CATALOGUE
from app.kpi.engine import Month, last_complete_month
from app.kpi.lineage import SOURCES, lineage

from .analytics import AnalyticsService
from .common import require_module
from .governance import IMPORT_HEADER

CHECKS = [  # key, title, why it matters, query, module, KPIs weakened
    ("deviation_department", "Deviations without a department", "They are missing from every figure filtered by department.", "na_dq_deviation_department", "quality", ["KPI-07", "KPI-08", "KPI-19", "KPI-41"]),
    ("deviation_place", "Deviations without a place", "A repeat is recognised by its place, so these never count as repeats.", "na_dq_deviation_place", "quality", ["KPI-07", "KPI-41"]),
    ("batch_deviation", "Batches naming an unknown deviation", "The batch counts as having a deviation that cannot be opened.", "na_dq_batch_deviation", "production", ["KPI-44", "KPI-46"]),
    ("batch_yield", "Batches decided without a yield", "They are left out of the average yield.", "na_dq_batch_yield", "production", ["KPI-43"]),
    ("breakdown_cause", "Breakdowns without a failure cause", "Repeat failures are found by cause, so these are not compared.", "na_dq_breakdown_cause", "engineering", ["KPI-29", "KPI-36"]),
    ("breakdown_order", "Breakdowns verified before they failed", "The breakdown hours come out negative.", "na_dq_breakdown_order", "engineering", ["KPI-17", "KPI-22", "KPI-25", "KPI-33", "KPI-37", "KPI-38", "KPI-39", "KPI-40"]),
    ("asset_department", "Critical equipment without a department", "It is missing from every figure filtered by department.", "na_dq_asset_department", "engineering", ["KPI-01", "KPI-15", "KPI-16", "KPI-17"]),
    ("silent_points", "Monitoring points that went silent", "No reading for twice the planned interval: no alarm does not mean that all is well.", "na_dq_silent_points", "engineering", ["KPI-26"]),
    ("supplier_review", "Approved suppliers without a review date", "They can never become overdue.", "na_dq_supplier_review", "quality", ["KPI-12"]),
    ("duplicate_orders", "Orders that look entered twice", "A double order counts twice in delivery and returns.", "na_dq_duplicate_orders", "warehouse", ["KPI-59", "KPI-60"]),
    ("rejected_rows", "Imported files with rejected rows", "The rejected rows are in no figure until they are corrected and imported again.", "na_dq_rejected_rows", "analytics", []),
]
REPORTS = {"RPT-512": "Monthly quality report", "RPT-513": "Annual report", "RPT-514": "Inspection package", "RPT-515": "Management review pack"}


class DataTrustService:
    def __init__(self, analytics: AnalyticsService) -> None:
        self.analytics, self.engine = analytics, analytics.engine

    # ---- sources --------------------------------------------------------------------------------------------------------
    def sources(self, db: Db, p: Principal) -> dict:
        mods = self.analytics._ready(db, p)
        uses: dict[str, dict] = {s: {"tables": set(), "kpis": []} for s in SOURCES}
        for k in CATALOGUE.values():
            line = lineage(k.id)
            for s in line["sources"]:
                uses[s]["kpis"].append(k.id)
            for t in line["tables"]:
                uses[t.split(".")[0]]["tables"].add(t)
        every = sorted({t for u in uses.values() for t in u["tables"]})
        changed = {c["table_name"]: c["changed_at"] for c in db.all("ex_last_changes", tables=every)}
        agreed = {s["source"]: s for s in db.all("ex_data_sources")}
        now = dt.datetime.now(dt.timezone.utc)
        out: list[dict[str, Any]] = []
        for s, (name, module, link) in SOURCES.items():
            if not uses[s]["kpis"]:
                continue
            times = [changed[t] for t in uses[s]["tables"] if changed.get(t)]
            last, a = max(times) if times else None, agreed.get(s)
            limit = a and a["max_age_days"]
            age = None if last is None else (now - last).total_seconds() / 86400
            state = "off" if module not in mods else "empty" if age is None else "not_agreed" if not limit else "fresh" if age <= limit else "stale"
            out.append({"source": s, "name": name, "module": module, "link": link, "kpis": sorted(uses[s]["kpis"]), "last_change": last, "state": state,
                        "tables": [{"name": t, "last_change": changed.get(t)} for t in sorted(uses[s]["tables"])],
                        "owner": a and a["owner_name"], "owner_id": a and str(a["owner_id"]), "max_age_days": limit, "note": a and a["note"], "version": a and a["version_no"],
                        "agreed_at": a and a["effective_from"], "agreed_by": a and a["set_by_name"]})
        return {"sources": out, "names": {k: CATALOGUE[k].name for s in out for k in s["kpis"]}, "people": db.all("ex_active_people"), "calculated_at": now}

    def record_source(self, db: Db, p: Principal, source: str, data: dict) -> dict:
        require_module(db, "analytics")
        require(p, "system.manage")
        if source not in SOURCES:
            raise NotFound("There is no such source of data.")
        reason = (data.get("reason") or "").strip()
        if len(reason) < 10:
            raise Invalid("Give the reason.", code="bad_source", details={"fields": {"reason": "At least 10 characters."}})
        if not any(str(x["id"]) == str(data["owner_id"]) for x in db.all("ex_active_people")):
            raise Invalid("Choose an active person.", code="bad_source", details={"fields": {"owner_id": "Choose an active person."}})
        db.set_reason(f"Data source {SOURCES[source][0]}: {reason}")
        out = db.must("record_data_source", source=source, owner_id=data["owner_id"], max_age_days=data.get("max_age_days"), note=(data.get("note") or "").strip() or None,
                      reason=reason, user_id=p.user_id)
        db.set_reason(None)
        return {"source": source, "version": out["version_no"]}

    # ---- checks -------------------------------------------------------------------------------------------------------------
    def quality(self, db: Db, p: Principal) -> dict:
        mods = self.analytics._ready(db, p)
        tz = self.engine.time_zone(db)
        now = dt.datetime.now(dt.timezone.utc)
        last = last_complete_month(tz, now)
        args = {"tz": str(tz), "since": last.shift(-11).bounds(tz)[0]}
        checks: list[dict] = []
        for key, title, why, query, module, kpis in CHECKS:
            if module not in mods:
                continue
            rows = db.all(query, **{k: args[k] for k in params_of(SQL[query])})
            checks.append({"key": key, "title": title, "why": why, "kpis": kpis, "count": int(rows[0]["total"]) if rows else 0,
                           "records": [{"rid": str(r["rid"]), "ref": r["ref"], "kind": r["kind"], "detail": r["detail"]} for r in rows]})
        checks.append(self._month_ends(db, mods, last))
        return {"checks": checks, "names": {k: CATALOGUE[k].name for c in checks for k in c["kpis"]}, "since": args["since"], "month": str(last), "calculated_at": now}

    def _month_ends(self, db: Db, mods: set[str], last: Month) -> dict:
        """Positions that are only known at a month end must have been saved then; a gap can never be filled later."""
        first = last.shift(-11)
        saved = {(s["kpi_id"], s["month"]) for s in db.all("ex_saved_months", start_date=first.first_day())}
        live = [k.id for k in CATALOGUE.values() if k.position == "live" and not k.not_measured and k.module in mods]
        begun = min((mm for _, mm in saved), default=None)
        gaps: dict[str, list[str]] = {}
        for i in range(12):
            mm = str(first.shift(i))
            for k in live:
                if begun is not None and mm >= begun and mm != str(last) and (k, mm) not in saved:
                    gaps.setdefault(mm, []).append(k)
        return {"key": "month_end", "title": "Month-end values that were not saved", "why": "The position at that month end is lost. It is shown as missing, never guessed.",
                "kpis": sorted({k for v in gaps.values() for k in v}), "count": sum(len(v) for v in gaps.values()),
                "records": [{"rid": mm, "ref": mm, "kind": "", "detail": "; ".join(CATALOGUE[k].name for k in ks)} for mm, ks in sorted(gaps.items())]}

    # ---- imports, loads and messages ------------------------------------------------------------------------------------------
    def operations(self, db: Db, rdb: Db, p: Principal) -> dict:
        self.analytics._ready(rdb, p)
        out: dict[str, Any] = {"imports": rdb.all("ex_import_runs"), "runs": db.all("recent_loads"), "messages": None, "dead": None, "keys": None, "can_import": can(p, "integration.import")}
        if can(p, "integration.manage"):
            out |= {"messages": db.all("outbox_state"), "dead": db.all("dead_messages"), "keys": db.all("keys_state")}
        return out

    def rejected(self, db: Db, p: Principal, import_id: Any) -> dict:
        """The rejected rows of an import in the file's own columns, with the reason last, ready to correct and import again."""
        self.analytics._ready(db, p)
        r = db.one("ex_import_rejected", record_id=import_id)
        if r is None:
            raise NotFound("There is no such import.")
        first = {c: i for i, c in enumerate(IMPORT_HEADER.get(r["source"], ()))}  # the stored rows have lost the order of the file; an import needs it

        def in_order(row: dict) -> dict:
            return dict(sorted(row.items(), key=lambda kv: (first.get(kv[0].strip().lower(), len(first)), kv[0])))
        return {"number": r["number"], "rows": [{**in_order(x["row"]), "rejected_because": x["reason"], "line_in_file": x["line"]} for x in r["rejected"]]}

    # ---- which periods have their report --------------------------------------------------------------------------------------------
    def report_calendar(self, db: Db, p: Principal) -> dict:
        self.analytics._ready(db, p)
        tz = self.engine.time_zone(db)
        last = last_complete_month(tz)
        rows = db.all("ex_report_periods")

        def found(code: str, start: dt.date, end: dt.date) -> dict | None:
            r = next((r for r in rows if r["code"] == code and r["period_start"] == start and r["period_end"] == end), None)
            return r and {"id": str(r["id"]), "number": r["number"], "status": r["status"], "revision": r["revision"]}
        months = [last.shift(-i) for i in range(12)]
        years = [last.year - 1 if last.month < 12 else last.year]
        return {"titles": REPORTS, "months": [{"period": str(m), "report": found("RPT-512", m.first_day(), m.shift(1).first_day() - dt.timedelta(days=1))} for m in months],
                "years": [{"period": str(y), "report": found("RPT-513", dt.date(y, 1, 1), dt.date(y, 12, 31))} for y in years],
                "packs": [{"id": str(r["id"]), "code": r["code"], "number": r["number"], "status": r["status"], "period_start": r["period_start"], "period_end": r["period_end"]}
                          for r in rows if r["code"] in ("RPT-514", "RPT-515")][:6]}
