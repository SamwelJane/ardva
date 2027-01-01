"""The dashboards' own charts and their "Needs attention" lists, as the Dashboards and KPIs plan lays them out.

The KPI tiles and month-by-month KPI charts come from the engine. These panels show the records behind them
from another angle: the scorecard by area, raised against closed, ranked categories, open items by age, batch
yield by product, the laboratory control chart, validation status and what falls due in the next six months.
Each panel says what it counts, its unit and period, so its axis can be drawn correctly. None of them works
out a KPI: where a panel restates a KPI (the scorecard), it takes the engine's states.

"Needs attention" lists the records themselves, as they stand now, each linked to its page.
"""

from __future__ import annotations

import datetime as dt
from collections import defaultdict
from typing import Any

from app.db.base import Db
from app.db.queries import SQL, params_of
from app.domain.statistics import trend_summary

from .catalogue import CATALOGUE
from .engine import KpiEngine, Month

AREAS = {"QA": "Quality", "Eng": "Engineering", "Val": "Validation", "Maint": "Maintenance", "Mfg": "Manufacturing",
         "Lab": "Laboratory", "WH": "Warehouse and supply", "Rel": "Reliability", "AI": "AI and models", "Exec": "Business"}
AGE_BANDS = ["0–30", "31–60", "61–90", "over 90"]

# Per dashboard: the extra panels and the "Needs attention" lists (title, query, module it needs).
LAYOUT: dict[str, dict[str, list]] = {
    "executive": {"panels": ["scorecard", "open_by_age"],
                  "attention": [("Open critical deviations", "na_open_critical_deviations", "quality"),
                                ("Batches waiting for QA decision", "na_batches_waiting", "production"),
                                ("Changes waiting for approval", "na_changes_waiting", "quality"),
                                ("Overdue CAPA", "na_capa_overdue", "quality")]},
    "quality": {"panels": ["deviations_raised_closed", "deviations_by_department", "open_by_age",
                           "deviations_by_root_cause", "complaints_by_kind", "deviations_by_month_place"],
                "attention": [("Open critical deviations", "na_open_critical_deviations", "quality"),
                              ("Overdue CAPA", "na_capa_overdue", "quality"),
                              ("Effectiveness checks overdue", "na_effectiveness_overdue", "quality"),
                              ("Audit findings overdue", "na_findings_overdue", "quality"),
                              ("People with overdue training", "na_training_overdue", "training"),
                              ("Suppliers without a quality agreement", "na_suppliers_agreement", "quality")]},
    "engineering": {"panels": ["overdue_engineering", "breakdown_hours_by_asset", "calibrations_coming_due", "readings_outside"],
                    "attention": [("Calibration overdue", "na_calibration_overdue", "engineering"),
                                  ("Qualification expired or due", "na_qualification_issues", "engineering"),
                                  ("Critical equipment breakdowns open", "na_open_breakdowns", "engineering")]},
    "maintenance": {"panels": ["work_raised_completed", "breakdowns_by_cause", "backlog_by_age"],
                    "attention": [("Preventive maintenance overdue", "na_pm_overdue", "engineering"),
                                  ("Emergency work open", "na_emergency_open", "engineering"),
                                  ("Repeat failures (last 90 days)", "na_repeat_failures", "engineering")]},
    "reliability": {"panels": ["breakdown_hours_by_asset", "breakdowns_by_cause"],
                    "attention": [("Repeat failures (last 90 days)", "na_repeat_failures", "engineering"),
                                  ("Critical equipment breakdowns open", "na_open_breakdowns", "engineering")]},
    "manufacturing": {"panels": ["batches_decided", "yield_by_product", "deviations_by_product"],
                      "attention": [("Batches waiting for QA decision", "na_batches_waiting", "production"),
                                    ("Batches with open deviations", "na_batches_open_deviations", "production")]},
    "laboratory": {"panels": ["control_chart", "oos_oot", "samples_by_age", "oos_by_test"],
                   "attention": [("Samples waiting more than 7 days", "na_samples_late", "production"),
                                 ("OOS investigations open", "na_oos_open", "production")]},
    "validation": {"panels": ["vmp_status", "reviews_coming_due", "protocols_by_status"],
                   "attention": [("Periodic reviews overdue", "na_reviews_overdue", "analytics"),
                                 ("Audit trail reviews overdue", "na_at_reviews_overdue", "analytics"),
                                 ("Qualification expired or due", "na_qualification_issues", "engineering")]},
    "ai": {"panels": ["model_checks", "models_by_status"],
           "attention": [("Models without recent monitoring", "na_models_monitoring", "analytics"),
                         ("Open drift alerts", "na_drift_alerts", "analytics")]},
    "warehouse": {"panels": ["lots_expiring", "lots_by_status"],
                  "attention": [("Lots in quarantine more than 10 days", "na_quarantine_long", "warehouse"),
                                ("Released lots expiring within 90 days", "na_lots_expiring", "warehouse"),
                                ("Suppliers without a quality agreement", "na_suppliers_agreement", "quality")]},
}

# The module each panel's records belong to: a panel whose module is off is left out.
PANEL_MODULE = {"scorecard": "analytics", "open_by_age": "quality", "deviations_raised_closed": "quality",
                "deviations_by_department": "quality", "overdue_engineering": "engineering",
                "breakdown_hours_by_asset": "engineering", "work_raised_completed": "engineering",
                "breakdowns_by_cause": "engineering", "batches_decided": "production", "yield_by_product": "production",
                "control_chart": "production", "oos_oot": "production", "vmp_status": "analytics",
                "reviews_coming_due": "analytics", "lots_expiring": "warehouse",
                "deviations_by_root_cause": "quality", "complaints_by_kind": "quality", "deviations_by_month_place": "quality",
                "calibrations_coming_due": "engineering", "readings_outside": "engineering", "backlog_by_age": "engineering",
                "deviations_by_product": "production", "samples_by_age": "production", "oos_by_test": "production",
                "protocols_by_status": "analytics", "model_checks": "analytics", "models_by_status": "analytics", "lots_by_status": "warehouse"}
DEPARTMENT_AWARE = {"open_by_age", "deviations_raised_closed", "overdue_engineering", "breakdown_hours_by_asset",
                    "work_raised_completed", "breakdowns_by_cause",
                    "deviations_by_root_cause", "deviations_by_month_place", "calibrations_coming_due", "backlog_by_age"}


def area_of(kpi_id: str) -> str:
    ds = CATALOGUE[kpi_id].dashboards
    first = next((d for d in ds if d != "Exec"), ds[0])
    return AREAS[first]


def _months(month: Month) -> list[str]:
    return [str(month.shift(i)) for i in range(-11, 1)]


def _next_months(today: dt.date) -> list[str]:
    m = Month.parse(f"{today:%Y-%m}")
    return [str(m.shift(i)) for i in range(6)]


def _per_month(rows: list[dict], months: list[str]) -> list[float]:
    got = {r["month"]: float(r["n"]) for r in rows}
    return [got.get(m, 0.0) for m in months]


class DashboardExtras:
    def __init__(self, engine: KpiEngine) -> None:
        self.engine = engine

    def panels(self, db: Db, code: str, month: Month, modules: set[str] | None, now: dt.datetime | None = None,
               department: str | None = None, control: dict | None = None) -> list[dict]:
        now = now or dt.datetime.now(dt.timezone.utc)
        tz = self.engine.time_zone(db)
        since = month.shift(-11).bounds(tz)[0]
        end = min(month.bounds(tz)[1], now)
        p: dict[str, Any] = {"tz": str(tz), "since": since, "end": end, "as_of": end, "department_id": department}
        out = []
        for name in LAYOUT[code]["panels"]:
            mod = PANEL_MODULE[name]
            if modules is not None and mod not in modules:
                continue
            panel = getattr(self, "_" + name)(db, month, p, modules, now, department, control)
            if panel is None:
                continue
            panel["name"] = name
            if department and name not in DEPARTMENT_AWARE and name != "scorecard":
                panel["note"] = ((panel.get("note") or "") + " Site figure: these records carry no department.").strip()
            out.append(panel)
        return out

    def attention(self, db: Db, code: str, modules: set[str] | None, department: str | None = None) -> list[dict]:
        tz = str(self.engine.time_zone(db))
        lists = []
        for title, query, mod in LAYOUT[code]["attention"]:
            if modules is not None and mod not in modules:
                continue
            rows = db.all(query, tz=tz, department_id=department)
            lists.append({"title": title, "records": [{"rid": str(r["rid"]), "ref": r["ref"], "kind": r["kind"], "detail": r["detail"]}
                                                      for r in rows]})
        return lists

    # ---- panels -------------------------------------------------------------------------------------------
    def _scorecard(self, db, month, p, modules, now, department, control):
        counts: dict[str, dict[str, int]] = defaultdict(lambda: {"met": 0, "not_met": 0, "nothing_due": 0})
        for kid, kpi in CATALOGUE.items():
            if kpi.not_measured or (modules is not None and kpi.module not in modules):
                continue
            state = self.engine.series(db, kid, month, 1, modules, now, department)["points"][-1]["state"]
            if state in ("met", "not_met", "nothing_due"):
                counts[area_of(kid)][state] += 1
        order = [a for a in AREAS.values() if a in counts]
        return {"kind": "stacked_h", "title": "KPI scorecard by area", "unit": "KPIs", "period": f"{month}",
                "categories": order,
                "series": [{"name": "Met", "tone": "good", "values": [counts[a]["met"] for a in order]},
                           {"name": "Not met", "tone": "critical", "values": [counts[a]["not_met"] for a in order]},
                           {"name": "Nothing due", "tone": "neutral", "values": [counts[a]["nothing_due"] for a in order]}],
                "note": "KPIs with no figure for the month, or no baseline yet, are not counted."}

    def _open_by_age(self, db, month, p, modules, now, department, control):
        rows = db.all("ex_open_by_age", **p)
        whats = ["Deviations", "CAPA"]
        got = {(r["band"], r["what"]): int(r["n"]) for r in rows}
        return {"kind": "grouped", "title": "Open deviations and CAPA by age", "unit": "open items", "x_title": "Days open",
                "period": f"at the end of {month}", "categories": AGE_BANDS,
                "series": [{"name": w, "values": [got.get((b, w), 0) for b in AGE_BANDS]} for w in whats]}

    def _deviations_raised_closed(self, db, month, p, modules, now, department, control):
        months = _months(month)
        return {"kind": "grouped", "title": "Deviations raised and closed", "unit": "deviations", "period": "12 months",
                "categories": months, "months": True,
                "series": [{"name": "Raised", "values": _per_month(db.all("ex_deviations_raised", **p), months)},
                           {"name": "Closed", "values": _per_month(db.all("ex_deviations_closed", **p), months)}]}

    def _ranked(self, rows, title, unit, period):
        return {"kind": "ranked", "title": title, "unit": unit, "period": period,
                "categories": [r["label"] for r in rows], "series": [{"name": unit, "values": [float(r["n"]) for r in rows]}]}

    def _deviations_by_department(self, db, month, p, modules, now, department, control):
        return self._ranked(db.all("ex_deviations_by_department", **p), "Deviations by department", "deviations", "12 months")

    def _breakdowns_by_cause(self, db, month, p, modules, now, department, control):
        return self._ranked(db.all("ex_breakdowns_by_cause", **p), "Breakdowns by failure cause", "breakdowns", "12 months")

    def _breakdown_hours_by_asset(self, db, month, p, modules, now, department, control):
        return self._ranked(db.all("ex_breakdown_hours_by_asset", **p), "Top 5 equipment by breakdown hours", "hours", "12 months")

    def _overdue_engineering(self, db, month, p, modules, now, department, control):
        r = self._ranked(db.all("ex_overdue_engineering", **p), "Engineering work overdue or due", "items", "now")
        r["keep_order"] = True
        return r

    def _work_raised_completed(self, db, month, p, modules, now, department, control):
        months = _months(month)
        raised = db.all("ex_work_raised", **p)
        parts = ["Planned", "Urgent", "Emergency"]
        series = [{"name": f"Raised: {part.lower()}", "stack": "raised",
                   "values": _per_month([r for r in raised if r["part"] == part], months)} for part in parts]
        series.append({"name": "Completed", "stack": "completed", "values": _per_month(db.all("ex_work_completed", **p), months)})
        return {"kind": "stacked_grouped", "title": "Work orders raised and completed", "unit": "work orders", "period": "12 months",
                "categories": months, "months": True, "series": series}

    def _batches_decided(self, db, month, p, modules, now, department, control):
        months = _months(month)
        rows = db.all("ex_batches_decided", **p)
        return {"kind": "stacked", "title": "Batches released and rejected", "unit": "batches", "period": "12 months",
                "categories": months, "months": True,
                "series": [{"name": "Released", "tone": "good", "values": _per_month([r for r in rows if r["part"] == "released"], months)},
                           {"name": "Rejected", "tone": "critical", "values": _per_month([r for r in rows if r["part"] == "rejected"], months)}]}

    def _yield_by_product(self, db, month, p, modules, now, department, control):
        by: dict[str, list[dict]] = defaultdict(list)
        for r in db.all("ex_yield_by_product", **p):
            by[r["product"]].append({"label": r["number"], "value": float(r["value"]), "rejected": r["status"] == "rejected"})
        products = sorted(by)
        return {"kind": "dots", "title": "Batch yield by product", "unit": "%", "period": "12 months",
                "categories": products, "points": [by[x] for x in products],
                "means": [round(sum(v["value"] for v in by[x]) / len(by[x]), 2) for x in products],
                "note": "Each dot is a batch released or rejected in the period (rejected: red diamond); the bar marks the product's average."}

    def _control_chart(self, db, month, p, modules, now, department, control):
        options = [{"code": r["code"], "subject": r["subject"], "test_key": r["test_key"], "test_name": r["test_name"],
                    "unit": r["unit"], "min": float(r["min"]) if r["min"] is not None else None,
                    "max": float(r["max"]) if r["max"] is not None else None} for r in db.all("ex_control_options")]
        base = {"kind": "control", "title": "Control chart", "unit": "", "period": "last 100 results", "options": options}
        if not options:
            return {**base, "note": "No approved specification with batch results yet."}
        want = control or {}
        pick = next((o for o in options if o["code"] == want.get("code") and o["test_key"] == want.get("test_key")), options[0])
        rows = db.all("ex_control_points", code=pick["code"], test_key=pick["test_key"], end=p["end"])
        values = [float(r["value"]) for r in rows]
        summary = trend_summary(values, pick["min"], pick["max"]) if values else None
        return {**base, "title": f"Control chart: {pick['subject']}, {pick['test_name']}", "unit": pick["unit"] or "",
                "selected": {"code": pick["code"], "test_key": pick["test_key"]},
                "labels": [r["label"] for r in rows], "values": values, "lsl": pick["min"], "usl": pick["max"],
                "summary": summary and {**summary, "flags": {str(k): v for k, v in summary["flags"].items()}}}

    def _oos_oot(self, db, month, p, modules, now, department, control):
        months = _months(month)
        return {"kind": "grouped", "title": "OOS and OOT raised", "unit": "investigations", "period": "12 months",
                "categories": months, "months": True,
                "series": [{"name": "OOS", "values": _per_month(db.all("ex_oos_by_month", **p), months)},
                           {"name": "OOT", "values": _per_month(db.all("ex_oot_by_month", **p), months)}]}

    def _vmp_status(self, db, month, p, modules, now, department, control):
        order = ["validated", "current", "due within 90 days", "overdue"]
        got = {r["label"]: int(r["n"]) for r in db.all("ex_vmp_status")}
        return {"kind": "ranked", "title": "Validation master plan status", "unit": "items", "period": "now", "keep_order": True,
                "categories": [o.capitalize() for o in order], "series": [{"name": "items", "values": [got.get(o, 0) for o in order]}],
                "tones": ["good", "neutral", "warning", "critical"]}

    def _reviews_coming_due(self, db, month, p, modules, now, department, control):
        months = _next_months(now.astimezone(self.engine.time_zone(db)).date())
        return {"kind": "grouped", "title": "Periodic reviews due in the next 6 months", "unit": "reviews", "period": "next 6 months",
                "categories": months, "months": True,
                "series": [{"name": "Reviews due", "values": _per_month(db.all("ex_reviews_coming_due"), months)}]}

    def _lots_expiring(self, db, month, p, modules, now, department, control):
        months = _next_months(now.astimezone(self.engine.time_zone(db)).date())
        return {"kind": "grouped", "title": "Released lots expiring in the next 6 months", "unit": "lots", "period": "next 6 months",
                "categories": months, "months": True,
                "series": [{"name": "Lots expiring", "values": _per_month(db.all("ex_lots_expiring"), months)}]}

    def _group(self, db, query, title, unit, p):
        rows = sorted(db.all(query, **{k: p[k] for k in params_of(SQL[query])}), key=lambda r: (-int(r["n"]), r["label"]))[:10]
        return self._ranked([{**r, "label": r["label"][:1].upper() + r["label"][1:]} for r in rows], title, unit, "12 months")

    def _deviations_by_root_cause(self, db, month, p, modules, now, department, control):
        return self._group(db, "ex_group_root_cause", "Deviations by root cause", "deviations", p)

    def _complaints_by_kind(self, db, month, p, modules, now, department, control):
        return self._group(db, "ex_group_complaint_category", "Complaints by kind", "complaints", p)

    def _oos_by_test(self, db, month, p, modules, now, department, control):
        return self._group(db, "ex_group_oos_test", "OOS investigations by test", "investigations", p)

    def _deviations_by_product(self, db, month, p, modules, now, department, control):
        r = self._ranked(db.all("ex_deviations_by_product", **p), "Deviations by product", "deviations", "12 months")
        r["note"] = "Deviations named on a batch record. One that names batches of two products counts under both."
        return r

    def _deviations_by_month_place(self, db, month, p, modules, now, department, control):
        months = _months(month)
        got = {(r["label"], r["month"]): int(r["n"]) for r in db.all("ex_deviations_by_department_month", **p)}
        names = sorted({a for a, _ in got}, key=lambda a: (-sum(n for (b, _), n in got.items() if b == a), a))
        return {"kind": "heat", "title": "Deviations by department and month", "unit": "deviations", "period": "12 months", "categories": months, "months": True,
                "series": [{"name": a, "values": [got.get((a, m), 0) for m in months]} for a in names]}

    def _samples_by_age(self, db, month, p, modules, now, department, control):
        bands = ["0–3", "4–7", "8–14", "over 14"]
        got = {(r["band"], r["status"]): int(r["n"]) for r in db.all("ex_samples_by_age")}
        return {"kind": "grouped", "title": "Samples waiting, by age", "unit": "samples", "x_title": "Days since sampling", "period": "now", "categories": bands,
                "series": [{"name": n, "values": [got.get((b, s), 0) for b in bands]} for s, n in (("testing", "In testing"), ("review", "Waiting for review"))]}

    def _calibrations_coming_due(self, db, month, p, modules, now, department, control):
        months = _next_months(now.astimezone(self.engine.time_zone(db)).date())
        return {"kind": "grouped", "title": "Calibrations due in the next 6 months", "unit": "calibrations", "period": "next 6 months", "categories": months, "months": True,
                "series": [{"name": "Calibrations due", "values": _per_month(db.all("ex_calibrations_coming_due", **p), months)}]}

    def _readings_outside(self, db, month, p, modules, now, department, control):
        months = _months(month)
        return {"kind": "grouped", "title": "Monitoring readings outside their limits", "unit": "readings", "period": "12 months", "categories": months, "months": True,
                "series": [{"name": "Alert or action level", "values": _per_month(db.all("ex_alarms_by_month", **p), months)}]}

    def _backlog_by_age(self, db, month, p, modules, now, department, control):
        got = {(r["band"], r["what"]): int(r["n"]) for r in db.all("ex_backlog_by_age", **p)}
        return {"kind": "grouped", "title": "Work orders not completed, by age", "unit": "work orders", "x_title": "Days since requested", "period": "now", "categories": AGE_BANDS,
                "series": [{"name": w, "values": [got.get((b, w), 0) for b in AGE_BANDS]} for w in ("Planned maintenance", "Repairs and other work")]}

    def _protocols_by_status(self, db, month, p, modules, now, department, control):
        kinds, rows = ["IQ", "OQ", "PQ", "UAT"], db.all("ex_protocols_by_status")
        got = {(r["kind"], r["state"]): int(r["n"]) for r in rows}
        return {"kind": "stacked_h", "title": "Validation protocols by result", "unit": "protocols", "period": "now", "categories": kinds,
                "series": [{"name": n, "tone": tone, "values": [got.get((k, s), 0) for k in kinds]} for s, n, tone in
                           (("accepted", "Accepted", "good"), ("not_accepted", "Not accepted", "critical"), ("approved", "Being tested", "warning"), ("draft", "Draft", "neutral"))]}

    def _model_checks(self, db, month, p, modules, now, department, control):
        months = _months(month)
        rows = db.all("ex_model_checks", start_date=month.shift(-11).first_day(), end_date=month.shift(1).first_day())
        return {"kind": "stacked", "title": "Model monitoring results", "unit": "results", "period": "12 months", "categories": months, "months": True,
                "series": [{"name": "Within threshold", "tone": "good", "values": _per_month([r for r in rows if r["within"]], months)},
                           {"name": "Outside threshold", "tone": "critical", "values": _per_month([r for r in rows if not r["within"]], months)}],
                "note": "Being in the register is not validation: open a model to see its validation report and approval."}

    def _models_by_status(self, db, month, p, modules, now, department, control):
        order = ["In use, GMP", "In use, not GMP", "Not approved yet", "Retired"]
        got = {r["label"]: int(r["n"]) for r in db.all("ex_models_by_status")}
        return {"kind": "ranked", "title": "AI register by status", "unit": "models", "period": "now", "keep_order": True, "categories": order,
                "series": [{"name": "models", "values": [got.get(o, 0) for o in order]}]}

    def _lots_by_status(self, db, month, p, modules, now, department, control):
        order = [("released", "Released", "good"), ("quarantine", "Quarantine", "warning"), ("blocked", "Blocked", "neutral"), ("rejected", "Rejected", "critical")]
        got = {r["label"]: int(r["n"]) for r in db.all("ex_lots_by_status")}
        return {"kind": "ranked", "title": "Lots in stock by status", "unit": "lots", "period": "now", "keep_order": True, "categories": [n for _, n, _ in order],
                "series": [{"name": "lots", "values": [got.get(s, 0) for s, _, _ in order]}], "tones": [c for _, _, c in order]}
