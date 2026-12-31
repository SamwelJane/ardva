"""Numbered management reports (Data analytics module).

  RPT-512  Monthly QMS performance report   every KPI for one month, with the scorecard by area
  RPT-513  Annual quality report            every KPI month by month for a calendar year
  RPT-514  Inspection readiness package     the quality, validation, engineering and laboratory KPIs for
                                            twelve months, and the open records those dashboards list
  RPT-515  Management review KPI pack       the executive and quality KPIs for one to twelve months

The report never works a KPI out. Its content is a copy of what the KPI engine gives the dashboards for the
same months (app/kpi/engine.py), saved once with its SHA-256 and never changed. The PDF is drawn from that
content, so a report printed in a year shows the figures it was approved with. Three people sign it:
prepared (the author), reviewed, approved; the database enforces the order and that they are different.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import uuid
from typing import Any

from app.db.base import Db
from app.domain.errors import Conflict, Invalid, SegregationOfDuties
from app.domain.policy import Principal, require
from app.kpi.catalogue import CATALOGUE, DASHBOARDS
from app.kpi.engine import Month, last_complete_month
from app.kpi.extras import AREAS, area_of
from app.output.pdfa import LABEL as PDFA_LABEL
from app.output.render import report_pdf

from .common import log, require_module
from .records_base import RecordsBase

REPORTS: dict[str, dict[str, Any]] = {
    "RPT-512": {"title": "Monthly QMS performance report", "months": (1, 1)},
    "RPT-513": {"title": "Annual quality report", "months": (12, 12)},
    "RPT-514": {"title": "Inspection readiness package", "months": (12, 12)},
    "RPT-515": {"title": "Management review KPI pack", "months": (1, 12)},
}
INSPECTION_DASHBOARDS = ("quality", "validation", "engineering", "laboratory")


def _kpis_for(code: str) -> list[str]:
    if code in ("RPT-512", "RPT-513"):
        return list(CATALOGUE)
    boards = INSPECTION_DASHBOARDS if code == "RPT-514" else ("executive", "quality")
    seen: list[str] = []
    for b in boards:
        for k in DASHBOARDS[b]["tiles"]:
            if k not in seen:
                seen.append(k)
    return seen


class ReportService(RecordsBase):
    MODULE = "analytics"
    READ = "analytics.read"
    KINDS = {"reports": ("analytics.report", "get_report", "list_reports", "analytics.report", "")}
    CREATE_PERMISSION = {"reports": "report.prepare"}

    def __init__(self, auth, signatures, analytics) -> None:
        super().__init__(auth, signatures)
        self.analytics = analytics

    def setup(self) -> None:
        self._creators = {"reports": self._create}
        self._actions = {("reports", "prepare"): self._prepare, ("reports", "review"): self._review,
                         ("reports", "approve"): self._approve, ("reports", "withdraw"): self._withdraw}

    def children(self, db: Db, kind: str, rec: dict) -> dict[str, list]:
        return {}

    # ---- content ------------------------------------------------------------------------------------
    def build(self, db: Db, code: str, first: Month, last: Month, now: dt.datetime | None = None) -> dict:
        """The report's figures: the engine's values for each KPI and month, as the dashboards show them."""
        engine = self.analytics.engine
        mods = self.analytics._modules(db)
        n = (last.year - first.year) * 12 + last.month - first.month + 1
        kpis = []
        for kid in _kpis_for(code):
            s = engine.series(db, kid, last, n, mods, now)
            info = s["kpi"]
            kpis.append({"id": kid, "name": info["name"], "unit": info["unit"], "measured": info["measured"], "area": area_of(kid),
                         "target": info["target"], "not_measured": info["not_measured"],
                         "points": [{k: p.get(k) for k in ("month", "value", "numerator", "denominator", "state", "state_note", "source", "partial")}
                                    for p in s["points"]]})
        score: dict[str, dict[str, int]] = {}
        for k in kpis:
            st = k["points"][-1]["state"]
            if st in ("met", "not_met", "nothing_due") and not k["not_measured"]:
                score.setdefault(k["area"], {"met": 0, "not_met": 0, "nothing_due": 0})[st] += 1
        content: dict[str, Any] = {
            "code": code, "months": [str(first.shift(i)) for i in range(n)], "kpis": kpis,
            "scorecard": [{"area": a, **score[a]} for a in AREAS.values() if a in score],
            "modules": sorted(mods), "time_zone": str(engine.time_zone(db)),
            "made_at": (now or dt.datetime.now(dt.timezone.utc)).isoformat(),
        }
        if code == "RPT-514":
            content["open_records"] = [{"dashboard": DASHBOARDS[b]["title"], "lists": self.analytics.extras.attention(db, b, mods)}
                                       for b in INSPECTION_DASHBOARDS]
        return content

    def _create(self, db: Db, p: Principal, data: dict) -> dict:
        code = data["code"]
        if code not in REPORTS:
            raise self._bad("code", "Choose a report.")
        tz = self.analytics.engine.time_zone(db)
        latest = last_complete_month(tz)
        try:
            last = Month.parse(data["to_month"])
            first = Month.parse(data.get("from_month") or data["to_month"])
        except (ValueError, TypeError, KeyError):
            raise self._bad("to_month", "Give the months as YYYY-MM.") from None
        if code == "RPT-513":
            first, last = Month(last.year, 1), Month(last.year, 12)
        elif code == "RPT-514":
            first = last.shift(-11)
        elif code == "RPT-512":
            first = last
        n = (last.year - first.year) * 12 + last.month - first.month + 1
        lo, hi = REPORTS[code]["months"]
        if not lo <= n <= hi:
            raise self._bad("from_month", f"This report covers {lo if lo == hi else f'{lo} to {hi}'} month{'s' if hi > 1 else ''}.")
        if (last.year, last.month) > (latest.year, latest.month):
            raise self._bad("to_month", f"A report covers complete months: the latest is {latest}.")
        content = self.build(db, code, first, last)
        db.set_reason(f"{code} prepared for {first}{'' if n == 1 else f' to {last}'}")
        out = db.must("create_report", code=code, title=REPORTS[code]["title"], period_start=first.first_day(),
                      period_end=last.shift(1).first_day() - dt.timedelta(days=1), content=json.dumps(content), user_id=p.user_id)
        db.set_reason(None)
        return out

    # ---- steps --------------------------------------------------------------------------------------
    def _signed(self, rec: dict) -> dict:
        return {"number": rec["number"], "content_sha256": rec["content_sha256"], "period": f"{rec['period_start']} to {rec['period_end']}"}

    def _prepare(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "report.prepare")
        if rec["created_by"] != p.user_id:
            raise SegregationOfDuties("The person who prepared the report signs it as prepared.")
        sig = self._sign(db, state, "analytics.report", rec["id"], rec["row_version"], "authored", self._signed(rec), None, data, pending)
        if sig is None:
            return None
        return self._step(db, "prepare_report", f"{rec['number']} signed as prepared", record_id=rec["id"], user_id=p.user_id,
                          signature_id=sig["id"], row_version=self._version(rec, data))

    def _review(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "report.review")
        if p.user_id == rec["prepared_by"]:
            raise SegregationOfDuties("Another person reviews the report.")
        note = (data.get("note") or "").strip() or None
        sig = self._sign(db, state, "analytics.report", rec["id"], rec["row_version"], "reviewed", self._signed(rec), note, data, pending)
        if sig is None:
            return None
        return self._step(db, "review_report", f"{rec['number']} reviewed", record_id=rec["id"], user_id=p.user_id, signature_id=sig["id"],
                          note=note, row_version=self._version(rec, data))

    def _approve(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "report.approve")
        if p.user_id in (rec["prepared_by"], rec["reviewed_by"]):
            raise SegregationOfDuties("A third person approves the report, not the author or the reviewer.")
        sig = self._sign(db, state, "analytics.report", rec["id"], rec["row_version"], "approved", self._signed(rec), None, data, pending)
        if sig is None:
            return None
        return self._step(db, "approve_report", f"{rec['number']} approved", record_id=rec["id"], user_id=p.user_id, signature_id=sig["id"],
                          row_version=self._version(rec, data))

    def _withdraw(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "report.prepare")
        if rec["status"] not in ("draft", "prepared", "reviewed"):
            raise Conflict("An approved report stays; prepare a new revision instead.", code="record_locked")
        reason = self._text(data, "reason", "The reason", 5)
        return self._step(db, "withdraw_report", f"{rec['number']} withdrawn: {reason}", record_id=rec["id"], reason=reason,
                          row_version=self._version(rec, data))

    # ---- output -------------------------------------------------------------------------------------
    def pdf(self, db: Db, p: Principal, record_id: uuid.UUID, layout) -> tuple[str, bytes]:
        require_module(db, self.MODULE)
        require(p, self.READ)
        rec = self._record(db, "reports", record_id)
        content = rec["content"] if isinstance(rec["content"], dict) else json.loads(rec["content"])
        if not db.scalar("report_content_ok", record_id=record_id):
            raise Invalid("The report's content does not match its SHA-256; it is not printed.", code="integrity")
        now = dt.datetime.now(dt.timezone.utc)
        pdf = report_pdf(layout=layout, report=rec, content=content, signatures=db.all("report_signatures", record_id=str(record_id)),
                         printed_by=f"{p.full_name} ({p.username})", printed_at=now)
        log(db, "REPORT_PRINTED", table="analytics.report", record=record_id,
            details={"number": rec["number"], "status": rec["status"], "format": PDFA_LABEL, "sha256": hashlib.sha256(pdf).hexdigest()})
        return f"{rec['number']}.pdf", pdf
