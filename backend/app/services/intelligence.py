"""The intelligence screens of Data analytics: the scorecard of every KPI, the home page, findings, what a company has
agreed about each KPI, saved views and plain questions.

No figure is worked out here. Values and states come from the KPI engine and records from the dashboards' own
"Needs attention" lists, so a figure is the same on every screen. Each finding says what kind of statement it is:
    event     a record that exists
    finding   worked out from records by a stated rule
    forecast  a statistical projection, which may not come true
What to do about any of them is for a person to decide; nothing here changes a record.
"""

from __future__ import annotations

import datetime as dt
import re
import uuid
from typing import Any

from app.db.base import Db
from app.domain import inference
from app.domain.errors import Invalid, NotFound
from app.domain.policy import Principal, require
from app.domain.statistics import individuals_limits
from app.kpi.catalogue import CATALOGUE, DASHBOARDS
from app.kpi.engine import Month, last_complete_month
from app.kpi.extras import AREAS, LAYOUT, area_of
from app.kpi.lineage import SOURCES, fingerprint, lineage
from app.kpi.memo import Memo

from .admin import SignatureService
from .analytics import AnalyticsService
from .auth import AuthService
from .common import AuthState, Pending, require_module

TIERS = ("on_target", "at_risk", "below_target", "critical", "no_data")


def _f(v: Any) -> float | None:
    return None if v is None else float(v)


def thresholds_fit(target: dict, warning: float | None, critical: float | None) -> bool:
    """Warning lies on the good side of the target and critical on the bad side; only a fixed target can have them."""
    if warning is None and critical is None:
        return True
    if target["kind"] not in ("min", "max"):
        return False
    sign = 1 if target["kind"] == "min" else -1
    t = sign * target["value"]
    return (warning is None or sign * warning > t) and (critical is None or sign * critical < t)


def tier_of(value: float | None, state: str, target: dict, gov: dict | None) -> str:
    if value is None or state not in ("met", "not_met"):
        return "no_data"
    fit = gov is not None and thresholds_fit(target, _f(gov["warning_value"]), _f(gov["critical_value"]))
    sign = 1 if target["kind"] == "min" else -1
    if state == "not_met":
        crit = _f(gov["critical_value"]) if fit and gov else None
        return "critical" if crit is not None and sign * value <= sign * crit else "below_target"
    warn = _f(gov["warning_value"]) if fit and gov else None
    return "at_risk" if warn is not None and sign * value < sign * warn else "on_target"


def higher_is_better(kind: str) -> bool:
    return kind in ("min", "rising")


class IntelligenceService:
    def __init__(self, auth: AuthService, signatures: SignatureService, analytics: AnalyticsService) -> None:
        self.auth, self.signatures, self.analytics = auth, signatures, analytics
        self.engine = analytics.engine

    # ---- shared -----------------------------------------------------------------------------------------------------
    def _governance(self, db: Any) -> dict[str, dict]:
        return {g["kpi_id"]: g for g in db.all("ex_governance_now")}

    def rows(self, db: Any, month: Month, mods: set[str], months: int = 2, department: str | None = None, only: set[str] | None = None) -> list[dict]:
        """Every KPI for the month: value, target, state and tier, the month before, what was agreed about it, and its series."""
        gov = self._governance(db)
        out = []
        for kid in CATALOGUE:
            if only is not None and kid not in only:
                continue
            kpi = CATALOGUE[kid]
            s = self.engine.series(db, kid, month, months, mods, department=department)
            points, target, g = s["points"], s["kpi"]["target"], gov.get(kid)
            for p in points:
                p["tier"] = tier_of(p["value"], p["state"], target, g)
            cur, prev = points[-1], points[-2]
            variance = None if cur["value"] is None or target["value"] is None else round(cur["value"] - target["value"], 2)
            out.append({"id": kid, "name": kpi.name, "area": area_of(kid), "unit": kpi.unit, "calculation": kpi.calculation, "measured": kpi.measured,
                        "module": kpi.module, "dashboards": list(kpi.dashboards), "available": not kpi.not_measured and kpi.module in mods,
                        "not_measured": kpi.not_measured, "target": target, "higher_is_better": higher_is_better(target["kind"]),
                        "value": cur["value"], "numerator": cur["numerator"], "denominator": cur["denominator"], "partial": cur["partial"],
                        "state": cur["state"], "tier": cur["tier"], "state_note": cur.get("state_note"), "variance": variance,
                        "previous": {"month": prev["month"], "value": prev["value"], "state": prev["state"], "tier": prev["tier"]},
                        "owner": g and g["owner_name"], "owner_department": g and g["department_name"], "purpose": g and g["purpose"],
                        "version": g and g["version_no"], "warning": g and _f(g["warning_value"]), "critical": g and _f(g["critical_value"]),
                        "definition_changed": bool(g and g["definition_hash"] != fingerprint(kid)),
                        "thresholds_fit": not g or thresholds_fit(target, _f(g["warning_value"]), _f(g["critical_value"])),
                        "by_department": self.engine.by_department(kpi),
                        "points": [{k: p.get(k) for k in ("month", "value", "numerator", "denominator", "partial", "state", "tier", "state_note")} for p in points]})
        return out

    def _start(self, db: Db, p: Principal, month: str | None, department: str | None) -> tuple[Any, set[str], Month, str | None]:
        mods = self.analytics._ready(db, p)
        m = self.analytics._month(db, month)
        return Memo(db), mods, m, self.analytics._department(db, department)

    # ---- scorecard and home --------------------------------------------------------------------------------------------
    def scorecard(self, db: Db, p: Principal, month: str | None = None, department: str | None = None) -> dict:
        memo, mods, m, dep = self._start(db, p, month, department)
        rows = self.rows(memo, m, mods, 2, dep)
        for r in rows:
            r.pop("points")
        return {"month": str(m), "department": dep, "kpis": rows, "areas": list(AREAS.values()), "departments": self.analytics.departments(memo)}

    def home(self, db: Db, p: Principal, month: str | None = None, department: str | None = None) -> dict:
        memo, mods, m, dep = self._start(db, p, month, department)
        views = db.all("ex_saved_views", user_id=p.user_id)
        pins = [v["target"] for v in views if v["kind"] == "kpi" and v["target"] in CATALOGUE]
        rows = self.rows(memo, m, mods, 2, dep)
        shown = {*DASHBOARDS["executive"]["tiles"], *pins}
        long = {r["id"]: r for r in self.rows(memo, m, mods, 12, dep, shown)}
        areas: list[dict[str, Any]] = []
        for area in AREAS.values():
            mine = [r for r in rows if r["area"] == area]
            if not mine:
                continue
            count = {t: sum(1 for r in mine if r["tier"] == t) for t in TIERS}

            def share(get: Any) -> float | None:
                judged = [get(r) for r in mine if get(r) in ("met", "not_met")]
                return round(100 * judged.count("met") / len(judged), 1) if judged else None
            areas.append({"area": area, "kpis": len(mine), "tiers": count, "share": share(lambda r: r["state"]),
                          "previous_share": share(lambda r: r["previous"]["state"])})
        tz = self.engine.time_zone(memo)
        tables = sorted({t for k in CATALOGUE for t in lineage(k)["tables"]})
        changed = [c["changed_at"] for c in db.all("ex_last_changes", tables=tables) if c["changed_at"]]
        actions = db.all("ex_management_actions") if "quality" in mods else []
        return {"month": str(m), "partial": m.bounds(tz)[1] > dt.datetime.now(dt.timezone.utc), "department": dep,
                "departments": self.analytics.departments(memo), "calculated_at": dt.datetime.now(dt.timezone.utc),
                "last_record_change": max(changed) if changed else None, "areas": areas,
                "totals": {t: sum(a["tiers"][t] for a in areas) for t in TIERS},
                "headline": [long[k] for k in DASHBOARDS["executive"]["tiles"]], "pinned": [long[k] for k in pins],
                "changed": self._moves(rows), "views": [v for v in views if v["kind"] == "view"], "pins": {v["target"]: v["id"] for v in views if v["kind"] == "kpi"},
                "governed": sum(1 for r in rows if r["owner"]), "kpis": len(rows),
                "management_actions": {"open": sum(1 for a in actions if a["status"] == "open"), "overdue": sum(1 for a in actions if a["overdue"]), "records": actions}}

    @staticmethod
    def _moves(rows: list[dict]) -> dict:
        def names(now: str, before: str) -> list[dict]:
            return [{"id": r["id"], "name": r["name"]} for r in rows if r["state"] == now and r["previous"]["state"] == before]
        return {"now_met": names("met", "not_met"), "now_not_met": names("not_met", "met")}

    # ---- findings ---------------------------------------------------------------------------------------------------------
    def insights(self, db: Db, p: Principal, month: str | None = None, department: str | None = None) -> dict:
        memo, mods, m, dep = self._start(db, p, month, department)
        out: list[dict] = [*self._events(memo, mods, dep), *self._recurring(memo, m, mods)]
        rows = self.rows(memo, m, mods, 12, dep)
        for r in rows:
            out += self._of_kpi(r, dep)
        rank = {"high": 0, "medium": 1, "low": 2}
        kinds = {"event": 0, "finding": 1, "forecast": 2}
        out.sort(key=lambda i: (rank[i["severity"]], kinds[i["kind"]], i["title"]))
        return {"month": str(m), "department": dep, "departments": self.analytics.departments(memo), "insights": out,
                "calculated_at": dt.datetime.now(dt.timezone.utc),
                "tested": sum(1 for r in rows if sum(1 for x in r["points"] if x["value"] is not None) >= inference.MIN_TREND), "areas": list(AREAS.values())}

    def _events(self, db: Any, mods: set[str], dep: str | None) -> list[dict]:
        area = {"quality": "Quality", "engineering": "Engineering", "maintenance": "Maintenance", "manufacturing": "Manufacturing", "laboratory": "Laboratory",
                "validation": "Validation", "ai": "AI and models", "warehouse": "Warehouse and supply", "reliability": "Reliability"}
        high = {"na_open_critical_deviations", "na_open_breakdowns", "na_drift_alerts"}
        tz, seen, out = str(self.engine.time_zone(db)), set(), []
        for code, name in area.items():
            for title, query, mod in LAYOUT[code]["attention"]:
                if mod not in mods or query in seen:
                    continue
                seen.add(query)
                rows = db.all(query, tz=tz, department_id=dep)
                if not rows:
                    continue
                more = "+" if len(rows) == 10 else ""
                out.append({"id": f"event:{query}", "kind": "event", "severity": "high" if query in high else "medium", "area": name, "title": f"{title}: {len(rows)}{more}",
                            "detail": rows[0]["detail"] if len(rows) == 1 else f"The first is {rows[0]['ref']}: {rows[0]['detail']}",
                            "basis": "Records as they stand now." + ("" if dep is None or ":department_id" in self._sql(query) else " Site figure: these records carry no department."),
                            "records": [{"rid": str(r["rid"]), "ref": r["ref"], "kind": r["kind"], "detail": r["detail"]} for r in rows], "link": f"/modules/analytics/{code}"})
        return out

    @staticmethod
    def _sql(name: str) -> str:
        from app.db.queries import SQL
        return SQL[name]

    def _recurring(self, db: Any, m: Month, mods: set[str]) -> list[dict]:
        tz = self.engine.time_zone(db)
        span = {"since": m.shift(-11).bounds(tz)[0], "end": min(m.bounds(tz)[1], dt.datetime.now(dt.timezone.utc))}
        window = f"From {m.shift(-11).first_day():%b %Y} to {m.first_day():%b %Y}"
        out = []
        if "quality" in mods:
            for r in db.all("ex_recurring_deviations", **span):
                if r["n"] >= 3:
                    out.append({"id": f"repeat:{r['place']}:{r['category']}", "kind": "finding", "severity": "medium", "area": "Quality",
                                "title": f"{r['n']} {r['category']} deviations at {r['location']} in 12 months", "detail": f"The latest is {r['numbers'][0]}. All of them: {', '.join(r['numbers'])}{' and more' if r['n'] > 10 else ''}.",
                                "basis": f"At least 3 deviations with the same place and category. {window}. Whether they share a cause needs an investigation.",
                                "records": [{"rid": str(r["rid"]), "ref": r["numbers"][0], "kind": "deviations", "detail": "Latest"}], "link": "/modules/analytics/statistics?view=pareto&by=deviation_category"})
        if "engineering" in mods:
            for r in db.all("ex_failures_by_asset", **span):
                if r["n"] >= 3:
                    out.append({"id": f"failures:{r['ref']}", "kind": "finding", "severity": "high" if r["gmp_critical"] else "medium", "area": "Reliability",
                                "title": f"{r['ref']} {r['name']} broke down {r['n']} times in 12 months", "detail": f"The last breakdown was on {r['last_at'].astimezone(tz):%d %b %Y}.",
                                "basis": f"At least 3 breakdown work orders on the same equipment. {window}.",
                                "records": [{"rid": str(r["rid"]), "ref": r["ref"], "kind": "assets", "detail": r["name"]}], "link": "/modules/analytics/forecasts"})
        return out

    @staticmethod
    def _of_kpi(r: dict, dep: str | None) -> list[dict]:
        out: list[dict] = []
        link = f"/analytics/kpis/{r['id']}?month={r['points'][-1]['month']}" + (f"&department={dep}" if dep else "")
        base = {"area": r["area"], "kpi": r["id"], "records": [], "link": link}
        points, unit, up = r["points"], r["unit"], r["higher_is_better"]

        def show(v: float) -> str:
            text = f"{round(v, 1):g}"
            return f"{text}%" if unit == "%" else f"{text} {unit}"
        target = r["target"]
        if r["state"] == "not_met" and target["kind"] == "rising" and unit == "%" and r["value"] >= 100:
            out.append({**base, "id": f"target:{r['id']}", "kind": "finding", "severity": "low", "title": f"The target of {r['name']} cannot be met at 100%",
                        "detail": "The figure is at its highest possible value, but the target asks it to rise above the 6 months before, so it shows as not met.",
                        "basis": "A target that always rises has no end point for a percentage. Its owner could agree a fixed target instead."})
        elif r["state"] == "not_met":
            streak = 0
            for x in reversed(points):
                if x["state"] != "not_met":
                    break
                streak += 1
            aim = f"at least {show(target['value'])}" if target["kind"] == "min" else f"at most {show(target['value'])}" if target["kind"] == "max" else f"{target['kind']} against the 6 months before"
            fixed = target["kind"] in ("min", "max")
            out.append({**base, "id": f"target:{r['id']}", "kind": "finding", "severity": "high" if r["tier"] == "critical" or (fixed and streak >= 3) else "medium" if fixed else "low",
                        "title": f"{r['name']} does not meet its target" + (" and is past its critical value" if r["tier"] == "critical" else ""),
                        "detail": f"{show(r['value'])}, target {aim}" + (f"; not met {streak} months in a row." if streak > 1 else "."), "basis": "Compared with today's target."})
        elif r["tier"] == "at_risk":
            out.append({**base, "id": f"risk:{r['id']}", "kind": "finding", "severity": "medium", "title": f"{r['name']} is close to its target",
                        "detail": f"{show(r['value'])}: the target is met, the agreed warning value {show(r['warning'])} is passed.", "basis": "Compared with the warning value its owner agreed."})
        known = [(i, x["value"]) for i, x in enumerate(points) if x["value"] is not None and not x["partial"]]
        xs, ys = [i for i, _ in known], [v for _, v in known]
        trend = inference.mann_kendall(xs, ys)
        if trend and trend["p"] < .01 and (trend["direction"] == "falling") == up:
            out.append({**base, "id": f"trend:{r['id']}", "kind": "finding", "severity": "medium", "title": f"{r['name']} has been getting worse",
                        "detail": f"A steady change of about {show(abs(trend['slope']))} a month, {trend['direction']}, over {len(ys)} months.",
                        "basis": f"Mann-Kendall trend test, p = {max(trend['p'], .001):.3f}{' or less' if trend['p'] < .001 else ''}; shown below 0.01 because every KPI is tested."})
        if len(ys) > 8 and known[-1][0] == len(points) - 1:
            lim = individuals_limits(ys[:-1])
            if lim and lim.sigma > 0 and abs(ys[-1] - lim.centre) > 3 * lim.sigma:
                worse = (ys[-1] < lim.centre) == up
                out.append({**base, "id": f"unusual:{r['id']}", "kind": "finding", "severity": "medium" if worse else "low",
                            "title": f"{r['name']} was unusually {'high' if ys[-1] > lim.centre else 'low'}",
                            "detail": f"{show(ys[-1])}; the {lim.n} months before average {show(lim.centre)}, with limits {show(lim.zone(3)[0])} to {show(lim.zone(3)[1])}.",
                            "basis": "Outside the 3-sigma limits of the earlier months (individuals chart). An unusual month is not an error by itself."})
        if r["state"] == "met" and target["kind"] in ("min", "max") and len(ys) == len(points):
            f = inference.forecast(ys, ceiling=100.0 if unit == "%" else None)
            if f["ok"] and f["beats_naive"]:
                miss = next((q for q in f["points"] if (q["value"] < target["value"]) == up and q["value"] != target["value"]), None)
                if miss:
                    out.append({**base, "id": f"forecast:{r['id']}", "kind": "forecast", "severity": "medium", "title": f"{r['name']} may miss its target within {miss['ahead']} month{'s' if miss['ahead'] > 1 else ''}",
                                "detail": f"Projected {show(miss['value'])}, between {show(miss['low'])} and {show(miss['high'])}.", "basis": f"{f['method_name']}, tested on earlier months. A projection, not an event."})
        return out

    # ---- what is agreed about a KPI ------------------------------------------------------------------------------------------
    def governance(self, db: Db, p: Principal, kpi_id: str, month: str | None = None) -> dict:
        self.analytics._ready(db, p)
        k = self.analytics._kpi(kpi_id)
        m = self.analytics._month(db, month)
        tz = self.engine.time_zone(db)
        target = self.engine.targets(db)[k]
        history = db.all("ex_governance_history", kpi_id=k)
        now_hash = fingerprint(k)
        for h in history:
            h["warning_value"], h["critical_value"] = _f(h["warning_value"]), _f(h["critical_value"])
            h["calculation_changed"] = h.pop("definition_hash") != now_hash
        # the target each month was run under: before the first recorded change, the catalogue's standard one
        changes = [t for t in db.all("ex_target_changes") if t["kpi_id"] == k]
        then = []
        for i in range(-11, 1):
            mm = m.shift(i)
            past = [t for t in changes if t["set_at"] < mm.bounds(tz)[1]]
            kind, value = (past[-1]["kind"], _f(past[-1]["value"])) if past else (CATALOGUE[k].target_kind, CATALOGUE[k].target_value)
            then.append({"month": str(mm), "kind": kind, "value": value, "same": (kind, value) == (target["kind"], target["value"])})
        line = lineage(k)
        return {"kpi": k, "versions": history, "thresholds_fit": not history or thresholds_fit(target, history[0]["warning_value"], history[0]["critical_value"]),
                "target_then": then, "fingerprint": now_hash[:12],
                "lineage": {**line, "sources": [{"code": s, "name": SOURCES[s][0], "link": SOURCES[s][2]} for s in line["sources"]]},
                "people": db.all("ex_active_people"), "departments": self.analytics.departments(db)}

    def agree(self, db: Db, state: AuthState, kpi_id: str, data: dict, pending: Pending) -> dict | None:
        p = state.principal
        require_module(db, "analytics")
        require(p, "kpi.target")
        k = self.analytics._kpi(kpi_id)
        fields = {}
        purpose, reason = (data.get("purpose") or "").strip(), (data.get("reason") or "").strip()
        if len(purpose) < 10:
            fields["purpose"] = "At least 10 characters."
        if len(reason) < 10:
            fields["reason"] = "At least 10 characters."
        owner = self._person(db, data.get("owner_id"))
        if owner is None:
            fields["owner_id"] = "Choose an active person."
        target = self.engine.targets(db)[k]
        warning, critical = data.get("warning_value"), data.get("critical_value")
        if not thresholds_fit(target, warning, critical):
            side = ("above", "below") if target["kind"] == "min" else ("below", "above")
            fields["warning_value"] = (f"The warning value lies {side[0]} the target of {target['value']:g} and the critical value {side[1]} it."
                                       if target["kind"] in ("min", "max") else "Only a KPI with a fixed target can have a warning or critical value.")
        if fields:
            raise Invalid("Complete the KPI definition.", code="bad_definition", details={"fields": fields})
        assert owner is not None
        dep = self.analytics._department(db, data.get("department_id"))
        sig = data.get("signature") or {}
        method = self.auth.check_signature(db, state, sig.get("password", ""), sig.get("code"), pending)
        if method is None:
            return None
        new_id = uuid.uuid4()
        content = {"kpi": k, "purpose": purpose, "owner": owner["full_name"], "department": dep, "warning": warning, "critical": critical, "calculation": fingerprint(k)}
        s = self.signatures.sign(db, state, record_table="analytics.kpi_governance", record_id=str(new_id), record_version=1, meaning="approved",
                                 content=content, reason=reason, auth_method=method)
        db.set_reason(f"Definition of {CATALOGUE[k].name} agreed: {reason}")
        out = db.must("agree_kpi_definition", id=new_id, kpi_id=k, purpose=purpose, owner_id=owner["id"], department_id=dep, warning_value=warning,
                      critical_value=critical, definition_hash=fingerprint(k), reason=reason, user_id=p.user_id, signature_id=s["id"])
        db.set_reason(None)
        return {"kpi": k, "version": out["version_no"]}

    @staticmethod
    def _person(db: Db, who: Any) -> dict | None:
        return next((x for x in db.all("ex_active_people") if str(x["id"]) == str(who)), None)

    # ---- saved views ------------------------------------------------------------------------------------------------------------
    def save_view(self, db: Db, p: Principal, kind: str, target: str, label: str) -> dict:
        self.analytics._ready(db, p)
        if kind == "kpi":
            target = self.analytics._kpi(target)
            label = CATALOGUE[target].name
        elif not re.match(r"^/(modules/)?analytics/[A-Za-z0-9_/?&=%:.+-]*$", target):
            raise Invalid("Only a page of Data analytics can be saved.", code="bad_view")
        if len(db.all("ex_saved_views", user_id=p.user_id)) >= 40:
            raise Invalid("You can keep 40 pins and saved views. Remove one first.", code="too_many_views")
        db.set_reason("Saved on the analytics home page")
        out = db.must("save_view", user_id=p.user_id, kind=kind, target=target, label=label.strip())
        db.set_reason(None)
        return out

    def drop_view(self, db: Db, p: Principal, view_id: uuid.UUID) -> dict:
        self.analytics._ready(db, p)
        db.set_reason("Removed from the analytics home page")
        out = db.one("drop_view", id=view_id, user_id=p.user_id)
        db.set_reason(None)
        if out is None:
            raise NotFound("There is no such saved view.")
        return out

    # ---- plain questions ------------------------------------------------------------------------------------------------------------
    def ask(self, db: Db, p: Principal, question: str) -> dict:
        """Matches the words of a question to an approved KPI, a list of records or an analysis, and answers from it.
        There is no language model: a question it cannot match gets suggestions, never an invented answer."""
        memo, mods, _, _ = self._start(db, p, None, None)
        words = _words(question)
        text = " ".join(question.lower().split())
        if len(words) == 0:
            raise Invalid("Ask about a figure or a list, for example “How many deviations are overdue?”", code="empty_question")
        tz = self.engine.time_zone(memo)
        month, period = _period(text, last_complete_month(tz))
        dep = next((d for d in self.analytics.departments(memo) if re.search(rf"\b{re.escape(d['name'].lower())}\b", text)), None)
        out: dict[str, Any] = {"question": question.strip(), "month": str(month), "period_said": period, "department": dep and dep["name"], "answer": None, "lists": [], "suggestions": [],
                               "method": "Words matched to the KPI catalogue and the record lists. No language model is used."}
        if re.search(r"\b(should|shall|can|may|ok|safe)\b.*\b(release|reject|close|approve|accept|dispose|ship|recall)", text) or re.search(r"\b(release|approve|reject|close)\b.*\bfor me\b", text):
            out["refused"] = ("That is a GMP decision. It is made and signed by the authorised person on the record itself; "
                              "this screen only shows what the records say.")
            return out
        scored = sorted(((_match(words, f"{k.name} {k.name} {k.calculation}", k.name), k.id) for k in CATALOGUE.values()), key=lambda x: (-x[0], x[1]))
        lists = sorted(((_match(words, title, title), title, q, mod, code) for code, lay in LAYOUT.items() for title, q, mod in lay["attention"] if mod in mods),
                       key=lambda x: (-x[0], x[1]))
        wants_list = bool(re.search(r"\b(which|list|show|who|what are|open|overdue|waiting|late)\b", text))
        seen: set[str] = set()
        for score, title, query, _mod, code in lists:
            if score >= .6 and query not in seen and len(seen) < 3 and (wants_list or score > scored[0][0]):
                seen.add(query)
                rows = memo.all(query, tz=str(tz), department_id=dep and dep["id"])
                out["lists"].append({"title": title, "link": f"/modules/analytics/{code}", "more": len(rows) == 10,
                                     "records": [{"rid": str(r["rid"]), "ref": r["ref"], "kind": r["kind"], "detail": r["detail"]} for r in rows]})
        best, kid = scored[0]
        if best >= .5 and not (out["lists"] and lists[0][0] > best):
            got = self.rows(memo, month, mods, 12, dep["id"] if dep else None, {kid})[0]
            out["answer"] = got
        near = [k for s, k in scored[:6] if s >= .25 and not (out["answer"] and k == kid)]
        out["suggestions"] = [{"id": k, "name": CATALOGUE[k].name} for k in near[:4]]
        return out


_STOP = set("a an and are at by did do does for from had has have how i in is it last many me month months much my now of on or our show tell that the their there "
            "these this to today us was we were what when where which who why will with year list give any been compare compared trend latest current percentage percent rate number".split())
_SAME = {"deviations": "deviation", "breakdowns": "breakdown", "capas": "capa", "events": "deviation", "event": "deviation", "calibrations": "calibration", "calibrated": "calibration",
         "batches": "batch", "rejected": "rejection", "rejections": "rejection", "suppliers": "supplier", "findings": "finding", "audits": "audit", "late": "overdue", "pm": "maintenance",
         "preventive": "maintenance", "delivery": "delivery", "deliveries": "delivery", "samples": "sample", "tests": "testing", "oos": "oos", "models": "model", "alerts": "alert", "alarms": "alarm",
         "lots": "lot", "expire": "expiry", "expiring": "expiry", "expired": "expiry", "returns": "return", "changes": "change", "trained": "training", "people": "staff", "closure": "close",
         "closed": "close", "closing": "close", "days": "day", "orders": "order", "yields": "yield", "failures": "failure", "failed": "failure", "excursions": "excursion", "assets": "equipment",
         "asset": "equipment", "machines": "equipment", "machine": "equipment", "inspections": "inspection", "reviews": "review", "checks": "check", "actions": "action", "waiting": "waiting"}
_ABBREVIATION = {"rft": "right first time", "otif": "on time in full delivery", "oot": "oot", "mttr": "mttr", "mtbf": "mtbf", "turnaround": "turnaround", "tat": "turnaround time laboratory"}


def _words(text: str) -> set[str]:
    raw = re.findall(r"[a-z0-9]+", text.lower().replace("’", "'"))
    out: set[str] = set()
    for w in raw:
        for x in _ABBREVIATION.get(w, w).split():
            if x not in _STOP and not re.fullmatch(r"20\d\d", x) and x not in _MONTHS:
                out.add(_SAME.get(x, x))
    return out


def _match(asked: set[str], text: str, name: str) -> float:
    """The share of the asked words found, weighted towards the name: 1 when every word asked is in the name."""
    if not asked:
        return 0.0
    in_name, in_all = _words(name), _words(text)
    hit = sum(1.0 if w in in_name else .4 if w in in_all else 0.0 for w in asked) / len(asked)
    cover = len(asked & in_name) / max(1, len(in_name))
    return hit * (.75 + .25 * cover)


_MONTHS = {n: i for i, names in enumerate((("january", "jan"), ("february", "feb"), ("march", "mar"), ("april", "apr"), ("may",), ("june", "jun"), ("july", "jul"),
                                           ("august", "aug"), ("september", "sep"), ("october", "oct"), ("november", "nov"), ("december", "dec")), 1) for n in names}


def _period(text: str, last: Month) -> tuple[Month, str]:
    if re.search(r"\bthis month\b|\bnow\b|\btoday\b|\bso far\b", text):
        return last.shift(1), "this month so far"
    m = re.search(r"\b(" + "|".join(sorted(_MONTHS, key=len, reverse=True)) + r")\b(?:\s+(20\d\d))?", text)
    if m and (m.group(1) != "may" or m.group(2) or re.search(r"\b(in|for|of|during) may\b", text)):
        n = _MONTHS[m.group(1)]
        now = last.shift(1)
        year = int(m.group(2)) if m.group(2) else now.year if n <= now.month else now.year - 1  # the latest one that has begun
        return Month(year, n), "the month you named"
    return last, "the last complete month"
