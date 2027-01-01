"""Statistical analysis and forecasts over the same series the dashboards show: KPI months, laboratory results,
batch yield and monitoring points. Every analysis says what it assumes and, when there is too little data, what is
missing instead of a figure. The statistics are in app/domain/statistics.py and app/domain/inference.py."""

from __future__ import annotations

import datetime as dt
from typing import Any, Sequence

from app.db.base import Db
from app.domain import inference as inf
from app.domain.errors import Invalid, NotFound
from app.domain.policy import Principal
from app.domain.statistics import MIN_BASELINE, RULES, trend_summary
from app.kpi.catalogue import CATALOGUE
from app.kpi.engine import Month, last_complete_month
from app.kpi.memo import Memo

from .analytics import AnalyticsService

METHOD_CODE = "STAT-FORECAST"  # the code under which a company can put these methods in its AI register
PARETO = {  # what is counted, the query, its module, the unit, whether a department limits it
    "deviation_category": ("Deviations by kind", "ex_group_deviation_category", "quality", "deviations", True),
    "root_cause": ("Deviations by root cause", "ex_group_root_cause", "quality", "deviations", True),
    "deviation_department": ("Deviations by department", "ex_group_deviation_department", "quality", "deviations", True),
    "complaint_category": ("Complaints by kind", "ex_group_complaint_category", "quality", "complaints", False),
    "finding_class": ("Audit findings by class", "ex_group_finding_class", "quality", "findings", False),
    "change_type": ("Changes by kind", "ex_group_change_type", "quality", "changes", True),
    "oos_test": ("OOS investigations by test", "ex_group_oos_test", "production", "investigations", False),
    "breakdown_cause": ("Breakdowns by failure cause", "ex_group_breakdown_cause", "engineering", "breakdowns", True),
    "breakdown_asset": ("Breakdowns by equipment", "ex_group_breakdown_asset", "engineering", "breakdowns", True)}
WORKLOAD = (("Deviations raised", "deviations", "ex_deviations_raised", "quality"), ("Work orders raised", "work orders", "ex_work_raised", "engineering"),
            ("Samples approved", "samples", "ex_samples_approved", "production"), ("Batches decided", "batches", "ex_batches_decided", "production"))


def _f(v: Any) -> float | None:
    return None if v is None else float(v)


def _p(p: float) -> str:
    return "p < 0.001" if p < .001 else f"p = {p:.3f}"


class AnalysisService:
    def __init__(self, analytics: AnalyticsService) -> None:
        self.analytics, self.engine = analytics, analytics.engine

    # ---- what can be analysed ----------------------------------------------------------------------------------
    def options(self, db: Db, p: Principal) -> dict:
        mods = self.analytics._ready(db, p)
        groups = [{"label": "KPI, one value a month", "items": [{"value": f"kpi:{k.id}", "label": k.name} for k in CATALOGUE.values()
                                                                    if not k.not_measured and k.module in mods]}]
        if "production" in mods:
            groups.append({"label": "Laboratory test, one value a batch", "items": [
                {"value": f"test:{r['code']}|{r['test_key']}", "label": f"{r['subject']}: {r['test_name']}"} for r in db.all("ex_control_options")]})
            groups.append({"label": "Batch yield, one value a batch", "items": [
                {"value": f"yield:{r['product']}", "label": f"Yield of {r['product']} ({r['n']} batches)"} for r in db.all("ex_yield_products")]})
        if "engineering" in mods:
            groups.append({"label": "Monitoring point, one value a reading", "items": [
                {"value": f"point:{r['code']}", "label": f"{r['code']} {r['name']} ({r['n']} readings)"} for r in db.all("ex_monitoring_options")]})
        return {"groups": [g for g in groups if g["items"]], "pareto": [{"value": k, "label": v[0]} for k, v in PARETO.items() if v[2] in mods],
                "departments": self.analytics.departments(db)}

    def _series(self, db: Any, mods: set[str], key: str, m: Month, months: int) -> dict:
        kind, _, ref = key.partition(":")
        tz = self.engine.time_zone(db)
        span = {"since": m.shift(1 - months).bounds(tz)[0], "end": min(m.bounds(tz)[1], dt.datetime.now(dt.timezone.utc))}
        need = {"kpi": "analytics", "test": "production", "yield": "production", "point": "engineering"}.get(kind)
        if need is None or need not in mods:
            raise NotFound("There is no such series, or its module is off.")
        if kind == "kpi":
            k = self.analytics._kpi(ref)
            pts = self.engine.series(db, k, m, months, mods)["points"]
            t = self.engine.targets(db)[k]
            return {"title": CATALOGUE[k].name, "unit": CATALOGUE[k].unit, "by": "month", "lsl": None, "usl": None, "target": t["value"], "link": f"/analytics/kpis/{k}",
                    "missing": [{"month": q["month"], "why": q.get("state_note") or "No figure."} for q in pts if q["value"] is None],
                    "points": [{"label": q["month"], "x": i, "value": q["value"], "at": q["month"], "rid": None, "kind": None}
                               for i, q in enumerate(pts) if q["value"] is not None and not q["partial"]]}
        if kind == "test":
            code, _, test = ref.partition("|")
            o = next((r for r in db.all("ex_control_options") if r["code"] == code and r["test_key"] == test), None)
            if o is None:
                raise NotFound("There is no approved specification with this test.")
            rows = db.all("ex_test_points", code=code, test_key=test, **span)
            head = {"title": f"{o['subject']}: {o['test_name']}", "unit": o["unit"] or "", "lsl": _f(o["min"]), "usl": _f(o["max"])}
        elif kind == "yield":
            if not any(r["product"] == ref for r in db.all("ex_yield_products")):
                raise NotFound("There is no such product with batch yields.")
            rows = db.all("ex_yield_points", product=ref, **span)
            head = {"title": f"Yield of {ref}", "unit": "%", "lsl": None, "usl": None}
        else:
            o = next((r for r in db.all("ex_monitoring_options") if r["code"] == ref), None)
            if o is None:
                raise NotFound("There is no such monitoring point with readings.")
            rows = db.all("ex_monitoring_points", code=ref, tz=str(tz), **span)[::-1]
            head = {"title": f"{o['code']} {o['name']}", "unit": o["unit"], "lsl": _f(o["action_low"]), "usl": _f(o["action_high"])}
        return {**head, "by": "reading" if kind == "point" else "batch", "target": None, "link": None, "missing": [],
                "points": [{"label": r["label"], "x": i, "value": float(r["value"]), "at": f"{r['at'].astimezone(tz):%Y-%m}", "rid": str(r["rid"]), "kind": r["kind"]} for i, r in enumerate(rows)]}

    # ---- one series ---------------------------------------------------------------------------------------------
    def analyse(self, db: Db, p: Principal, key: str, month: str | None = None, months: int = 24, split: str | None = None, other: str | None = None) -> dict:
        mods = self.analytics._ready(db, p)
        memo: Any = Memo(db)
        m = self.analytics._month(memo, month)
        if not 6 <= months <= 36:
            raise Invalid("Choose 6 to 36 months.", code="bad_months")
        s = self._series(memo, mods, key, m, months)
        pts = s["points"]
        ys = [q["value"] for q in pts]
        out = {**s, "key": key, "month": str(m), "months": months, "summary": inf.describe(ys) if ys else None}
        monthly = key.startswith("kpi:")
        out["control"] = self._control(ys, s, monthly)
        out["shape"] = self._shape(ys)
        out["capability"] = self._capability(ys, s, monthly)
        out["trend"] = self._trend([q["x"] for q in pts], ys, s)
        out["outliers"] = self._outliers(pts, ys)
        out["periods"] = self._periods(pts, split, s)
        out["relation"] = self._relation(memo, mods, m, months, s, key, other) if other else None
        return out

    @staticmethod
    def _few(n: int, need: int, what: str) -> dict:
        return {"ok": False, "why": f"{what} needs at least {need} values; there {'is' if n == 1 else 'are'} {n}. Choose a longer period or come back when more is recorded."}

    def _control(self, ys: Sequence[float], s: dict, monthly: bool) -> dict:
        if len(ys) <= MIN_BASELINE:
            return self._few(len(ys), MIN_BASELINE + 1, "A control chart")
        t = trend_summary(ys, s["lsl"], s["usl"])
        flags = [{"index": i, "rules": [RULES[r] for r in rs]} for i, rs in sorted(t["flags"].items())]
        assume = ["Values are independent and from one stable process.", f"Each point is judged against limits from up to 30 values before it; the first {MIN_BASELINE} set the first limits."]
        if monthly:
            assume.append("Monthly percentages and counts are not evenly spread, so limits are a guide for them, not a test.")
        return {"ok": True, "centre": t["centre"], "ucl": t["ucl"], "lcl": t["lcl"], "flags": flags, "assumes": assume,
                "reading": "No signal: the values vary as they did before." if not flags else
                f"{len(flags)} point{'s' if len(flags) > 1 else ''} broke a run rule. A signal says that something changed; finding out what is an investigation."}

    def _shape(self, ys: Sequence[float]) -> dict:
        if len(ys) < inf.MIN_SHAPE:
            return self._few(len(ys), inf.MIN_SHAPE, "A distribution")
        ad = inf.anderson_darling(ys)
        reading = ("Every value is the same." if ad is None else f"The values do not look normally distributed (Anderson-Darling, {_p(ad['p'])})." if ad["p"] < .05
                   else f"Nothing speaks against a normal distribution (Anderson-Darling, {_p(ad['p'])})" + (", but with so few values the test misses most departures." if len(ys) < 30 else "."))
        return {"ok": True, "bins": inf.histogram(ys), "p": ad and ad["p"], "reading": reading, "assumes": ["Bin width follows Sturges' rule, rounded.", "The values are treated as one group, whatever their order."]}

    def _capability(self, ys: Sequence[float], s: dict, monthly: bool) -> dict:
        if monthly or (s["lsl"] is None and s["usl"] is None):
            return {"ok": False, "why": "Capability compares single results with specification limits. " + ("A monthly KPI has a target, not a specification." if monthly else "This series has no limits.")}
        if len(ys) < 25:
            return self._few(len(ys), 25, "A capability figure")
        t = trend_summary(ys, s["lsl"], s["usl"])
        if t["cpk"] is None or t["ppk"] is None:
            return {"ok": False, "why": "The values do not vary, so capability cannot be worked out."}
        ad = inf.anderson_darling(ys)
        warn = []
        if t["flags"]:
            warn.append("The process shows control chart signals, so Cpk does not describe a stable process.")
        if ad and ad["p"] < .05:
            warn.append("The values are not normally distributed, so the figures do not translate into a share outside the limits.")
        half = 1.96 * (1 / (9 * len(ys)) + t["ppk"] ** 2 / (2 * len(ys) - 2)) ** .5
        return {"ok": True, "cpk": t["cpk"], "ppk": t["ppk"], "ppk_low": t["ppk"] - half, "ppk_high": t["ppk"] + half, "warnings": warn,
                "reading": f"Cpk {t['cpk']:.2f} from short-term variation, Ppk {t['ppk']:.2f} from all of it (95% interval {t['ppk'] - half:.2f} to {t['ppk'] + half:.2f}).",
                "assumes": ["A stable process and normally distributed values.", "The acceptable value is the company's own; none is assumed here."]}

    def _trend(self, xs: Sequence[float], ys: Sequence[float], s: dict) -> dict:
        t, line = inf.mann_kendall(xs, ys), inf.line(xs, ys)
        if t is None:
            return self._few(len(ys), inf.MIN_TREND, "A trend test")
        step = "month" if s["by"] == "month" else s["by"]
        return {"ok": True, **{k: t[k] for k in ("p", "slope", "intercept", "direction")}, "line": line,
                "reading": f"No trend can be shown ({_p(t['p'])})." if t["direction"] == "none" else f"The values are {t['direction']} by about {abs(t['slope']):.3g} {s['unit']} a {step} ({_p(t['p'])}).",
                "assumes": ["Mann-Kendall test and Theil-Sen slope: no normal distribution needed, and single extreme values weigh little.", "Values are independent; seasons and autocorrelation make p too small.",
                            "Not finding a trend is not proof that there is none."]}

    def _outliers(self, pts: list[dict], ys: Sequence[float]) -> dict:
        o = inf.outliers(ys)
        if o is None:
            return self._few(len(ys), inf.MIN_SHAPE, "An outlier check")
        found = [{**{k: pts[q["index"]][k] for k in ("label", "value", "rid", "kind")}, "far": q["far"]} for q in o["points"]]
        return {"ok": True, "low": o["low"], "high": o["high"], "points": found,
                "reading": "No value lies far from the rest." if not found else f"{len(found)} value{'s lie' if len(found) > 1 else ' lies'} outside {o['low']:.4g} to {o['high']:.4g}.",
                "assumes": ["Tukey's fences: 1.5 interquartile ranges beyond the middle half.", "An outlier stays in every figure here. Leaving out a result is a laboratory or QA decision, never a statistical one."]}

    def _periods(self, pts: list[dict], split: str | None, s: dict) -> dict:
        months = sorted({q["at"] for q in pts})
        if not months:
            return self._few(0, 2 * inf.MIN_GROUP, "A comparison of two periods")
        at = split if split in months else months[len(months) // 2]
        a, b = [q["value"] for q in pts if q["at"] < at], [q["value"] for q in pts if q["at"] >= at]
        base = {"split": at, "choices": months[1:]}
        w = inf.welch(a, b)
        if w is None:
            return {**base, "ok": False, "why": f"Each period needs at least {inf.MIN_GROUP} values; there are {len(a)} before and {len(b)} from {at}."}
        sure = w["low"] is not None and w["low"] * w["high"] > 0
        return {**base, "ok": True, "before": inf.describe(a), "after": inf.describe(b), **w,
                "reading": "The values do not vary within the periods, so no test applies." if w["p"] is None else
                f"The average changed by {w['difference']:+.3g} {'percentage points' if s['unit'] == '%' else s['unit']} (95% interval {w['low']:+.3g} to {w['high']:+.3g}, {_p(w['p'])}). " + ("The change is larger than chance explains." if sure else "Chance alone can explain this."),
                "assumes": ["Welch's t test: independent values, averages roughly normal; it does not need equal spread.", "Choosing the split after looking at the chart makes p too small."]}

    def _relation(self, db: Any, mods: set[str], m: Month, months: int, s: dict, key: str, other: str) -> dict:
        if not (key.startswith("kpi:") and other.startswith("kpi:")) or key == other:
            return {"ok": False, "why": "Two different KPIs can be compared, month by month. Single results have no shared month value."}
        o = self._series(db, mods, other, m, months)
        by = {q["label"]: q["value"] for q in o["points"]}
        pairs = [{"label": q["label"], "x": q["value"], "y": by[q["label"]]} for q in s["points"] if q["label"] in by]
        r = inf.spearman([q["x"] for q in pairs], [q["y"] for q in pairs])
        base = {"with": o["title"], "with_unit": o["unit"], "pairs": pairs}
        if r is None:
            return {**base, "ok": False, "why": f"A correlation needs at least {inf.MIN_PAIRS} months in which both KPIs have a value and vary; there are {len(pairs)}."}
        size = "strong" if abs(r["rho"]) >= .7 else "moderate" if abs(r["rho"]) >= .4 else "weak"
        return {**base, "ok": True, **r, "reading": f"No relation can be shown (Spearman {r['rho']:.2f}, {_p(r['p'])})." if r["p"] >= .05 else
                f"A {size} {'positive' if r['rho'] > 0 else 'negative'} relation (Spearman {r['rho']:.2f}, {_p(r['p'])}).",
                "assumes": ["Ranks are compared, so the relation need not be a straight line.", "Moving together is not cause: two figures that both drift over time correlate without any link."]}

    # ---- Pareto -------------------------------------------------------------------------------------------------------
    def pareto(self, db: Db, p: Principal, by: str, month: str | None = None, months: int = 12, department: str | None = None) -> dict:
        mods = self.analytics._ready(db, p)
        if by not in PARETO or PARETO[by][2] not in mods:
            raise NotFound("There is no such grouping, or its module is off.")
        if not 1 <= months <= 36:
            raise Invalid("Choose 1 to 36 months.", code="bad_months")
        title, query, _, unit, has_dep = PARETO[by]
        m, tz, dep = self.analytics._month(db, month), self.engine.time_zone(db), self.analytics._department(db, department)
        first = m.shift(1 - months)
        args = {"since": first.bounds(tz)[0], "end": m.bounds(tz)[1], "department_id": dep, "start_date": first.first_day(), "end_date": m.shift(1).first_day()}
        from app.db.queries import SQL, params_of
        rows = inf.pareto([(r["label"], float(r["n"])) for r in db.all(query, **{k: args[k] for k in params_of(SQL[query])})])
        total = sum(r["value"] for r in rows)
        vital = next((i + 1 for i, r in enumerate(rows) if r["cumulative"] >= 80), len(rows))
        return {"by": by, "title": title, "unit": unit, "month": str(m), "months": months, "rows": rows, "total": total,
                "note": "Site figure: these records carry no department." if dep and not has_dep else None,
                "reading": f"No {unit} in the period." if not rows else f"{vital} of {len(rows)} groups make up {rows[vital - 1]['cumulative']:.0f}% of the {total:.0f} {unit}.",
                "assumes": ["Counts only: the largest group is not the most serious one.", "Records without a group are shown as their own bar, not left out."]}

    # ---- forecasts ----------------------------------------------------------------------------------------------------
    def forecasts(self, db: Db, p: Principal, kpi: str | None = None) -> dict:
        mods = self.analytics._ready(db, p)
        memo: Any = Memo(db)
        tz = self.engine.time_zone(memo)
        now = dt.datetime.now(dt.timezone.utc)
        m = last_complete_month(tz, now)
        reg = db.one("ex_method_register", code=METHOD_CODE)
        span = {"tz": str(tz), "since": m.shift(-23).bounds(tz)[0], "end": m.bounds(tz)[1], "department_id": None}
        work = []
        for title, unit, query, mod in WORKLOAD:
            if mod in mods:
                from app.db.queries import SQL, params_of
                got: dict[str, float] = {}
                for r in db.all(query, **{k: span[k] for k in params_of(SQL[query])}):
                    got[r["month"]] = got.get(r["month"], 0.0) + float(r["n"])
                # a month without records counts as 0 only after the first record: before it the system was not in use
                ms = [str(m.shift(i)) for i in range(-23, 1)]
                ms = ms[next((i for i, x in enumerate(ms) if x in got), len(ms)):]
                work.append({"title": title, "unit": unit, **self._project([(x, got.get(x, 0.0)) for x in ms], m, None)})
        out: dict[str, Any] = {"month": str(m), "calculated_at": now, "workload": work, "kpi": None,
                               "register": reg and {**reg, "id": str(reg["id"])}, "register_code": METHOD_CODE,
                               "kpis": [{"value": k.id, "label": k.name} for k in CATALOGUE.values() if not k.not_measured and k.module in mods]}
        if kpi:
            k = self.analytics._kpi(kpi)
            pts = self.engine.series(memo, k, m, 24, mods)["points"]
            run: list[tuple[str, float]] = []
            for q in reversed(pts):  # the unbroken run of months up to now
                if q["value"] is None:
                    break
                run.insert(0, (q["month"], q["value"]))
            out["kpi"] = {"id": k, "title": CATALOGUE[k].name, "unit": CATALOGUE[k].unit, "target": self.engine.targets(memo)[k],
                          **self._project(run, m, 100.0 if CATALOGUE[k].unit == "%" else None)}
        year = {"since": now - dt.timedelta(days=365), "end": now}

        def rate(r: dict) -> dict:
            q = inf.poisson_rate(r["n"], 365, 30)
            return {**q, "ok": r["n"] >= 3}
        out["counted_from"] = year["since"]
        out["failures"] = [{"rid": str(r["rid"]), "ref": r["ref"], "kind": "assets", "name": r["name"], "critical": r["gmp_critical"], "last_at": r["last_at"], **rate(r)}
                           for r in (db.all("ex_failures_by_asset", **year) if "engineering" in mods else [])]
        out["recurrence"] = [{"rid": str(r["rid"]), "ref": r["numbers"][0], "kind": "deviations", "name": f"{r['category']} at {r['location']}", "last_at": r["last_at"], **rate(r)}
                             for r in (db.all("ex_recurring_deviations", **year) if "quality" in mods else [])]
        out["stock"] = "warehouse" in mods
        return out

    @staticmethod
    def _project(run: Sequence[tuple[str, float]], m: Month, ceiling: float | None) -> dict:
        f = inf.forecast([v for _, v in run], ceiling=ceiling)
        history = [{"month": a, "value": v} for a, v in run]
        for q in f.get("points", []):
            q["month"] = str(m.shift(q["ahead"]))
        if f["ok"]:  # a range as wide as everything seen so far says no more than the history itself
            seen = [v for _, v in run]
            f["wide"] = f["points"][0]["high"] - f["points"][0]["low"] >= max(seen) - min(seen)
        return {"history": history, **f}


