"""Training overview, employee files, matrices, calendar and reports. Nothing here changes a record.

Every percentage comes from one list: what each person must hold, and where they stand (training_requirements). A figure
is a count of records with its definition beside it; where the company set no target, none is shown."""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable
from typing import Any
from zoneinfo import ZoneInfo

from app.db.base import Db
from app.domain.errors import Forbidden, Invalid, NotFound
from app.domain.policy import Principal, can

from .common import require_module
from .training import TrainingService, training_scope

HELD = ("done", "waived", "updating")
LATE = ("overdue", "failed", "due_again")

# code -> (title, query or None for a list worked out here, basis, takes a period)
REPORTS: dict[str, tuple[str, str | None, str, bool]] = {
    "gaps": ("Training gaps by person", None, "current", False),
    "department": ("Compliance by department", None, "current", False),
    "programme": ("Compliance by programme", None, "current", False),
    "subject": ("Compliance by document and course", None, "current", False),
    "competence": ("Competence by person and activity", None, "current", False),
    "authorisations": ("Authorisations", "training_report_authorisations", "current", False),
    "completed": ("Completed training", "training_report_completed", "past", True),
    "attendance": ("Attendance", "training_report_attendance", "past", True),
    "questions": ("Questions people get wrong", "training_report_questions", "past", True),
    "effectiveness": ("Effectiveness of training", "training_report_effectiveness", "past", True),
    "exceptions": ("Exceptions", "training_report_exceptions", "past", True),
    "ahead": ("Refreshers and ends of validity in the next 180 days", "training_report_ahead", "forecast", False),
}
BASIS = {"current": "As the records stand now, for the people you may see.", "past": "What was recorded in the period, for the people you may see.",
         "forecast": "A forecast, not a record: it assumes that people keep their roles and that no document or course changes."}


def summary(rows: list[dict]) -> dict[str, Any]:
    held, late = sum(r["state"] in HELD for r in rows), sum(r["state"] in LATE for r in rows)
    return {"required": len(rows), "held": held, "late": late, "open": len(rows) - held - late, "pct": round(100 * held / len(rows), 1) if rows else None}


def grouped(rows: list[dict], key: Callable[[dict], list[Any]]) -> list[dict]:
    """key gives the groups a line counts in; a line without one is counted under an empty name."""
    by: dict[Any, list[dict]] = {}
    for r in rows:
        for k in key(r) or [None]:
            by.setdefault(k, []).append(r)
    return [{"name": k, **summary(v), "people": len({r["user_id"] for r in v})} for k, v in sorted(by.items(), key=lambda kv: (kv[0] is None, str(kv[0])))]


class TrainingInsightMixin:
    MODULE: str
    training: TrainingService
    _anyone: Any
    _any_training: Any
    _leads: Any

    @staticmethod
    def _tz(db: Db) -> str:
        return str(db.scalar("kpi_time_zone") or "UTC")

    def _read_people(self, db: Db, p: Principal) -> None:
        """Lists of people: a permission (for all or some departments), or being somebody's supervisor."""
        require_module(db, self.MODULE)
        if training_scope(p) != [] or self._leads(db, p):
            return
        raise Forbidden("You do not have permission to see the training of others.", details={"permission": "training.read"})

    def requirements(self, db: Db, p: Principal, *, user_id: Any = None, team_only: bool = False) -> list[dict]:
        return db.all("training_requirements", user_id=user_id, team_only=team_only, departments=training_scope(p), viewer_id=p.user_id)

    def _competence(self, db: Db, p: Principal, *, user_id: Any = None, team_only: bool = False, everyone: bool = False) -> list[dict]:
        return db.all("training_competence", user_id=user_id, team_only=team_only, departments=None if everyone else training_scope(p), viewer_id=p.user_id)

    # ---- overview -------------------------------------------------------------------------------------------------------
    def overview(self, db: Db, p: Principal) -> dict:
        self._read_people(db, p)
        scope = {"departments": training_scope(p), "viewer_id": p.user_id}
        rows, today, tz = self.requirements(db, p), dt.date.today(), self._tz(db)
        competence = self._competence(db, p)
        soon = today + dt.timedelta(days=30)
        states: dict[str, int] = {}
        for c in competence:
            states[c["state"]] = states.get(c["state"], 0) + 1
        ahead = db.all("training_calendar", late_only=False, everyone=True, date_from=today, date_to=today + dt.timedelta(days=14), tz=tz, **scope)
        now = dt.datetime.now(ZoneInfo(tz))
        ahead = [x for x in ahead if x["kind"] != "session" or (x["on_date"], x["at_time"]) >= (now.date(), now.strftime("%H:%M"))]  # not those of this morning
        by_person = grouped(rows, lambda r: [(r["full_name"], str(r["user_id"]))])
        return {"total": summary(rows), "counts": db.must("training_counts", **scope), "states": {s: sum(r["state"] == s for r in rows) for s in sorted({r["state"] for r in rows})},
                "due_soon": sum(r["due_date"] is not None and today <= r["due_date"] <= soon for r in rows),
                "authorisations": {"held": states.get("authorised", 0) + states.get("attention", 0), "ending": sum(c["state"] == "attention" and c["valid_until"] is not None and c["valid_until"] <= soon for c in competence),
                                   "stopped": sum(states.get(s, 0) for s in ("suspended", "expired", "lapsed")), "to_authorise": states.get("competent", 0), "missing": sum(c["required"] and c["state"] == "not_authorised" for c in competence)},
                "departments": grouped(rows, lambda r: [r["department_name"]]), "sites": grouped(rows, lambda r: [r["site_name"]]), "jobs": grouped(rows, lambda r: [r["job_title"] or None]),
                "programmes": grouped(rows, lambda r: list(r["programmes"])), "categories": grouped(rows, lambda r: [r["category"]]),
                "people": [{**x, "name": x["name"][0], "user_id": x["name"][1]} for x in sorted(by_person, key=lambda x: -x["late"]) if x["late"]][:10],
                "attention": db.all("training_attention", **scope), "next": ahead[:10], "next_total": len(ahead), "months": db.all("training_months", tz=tz, **scope)}

    # ---- my training ------------------------------------------------------------------------------------------------------
    def workspace(self, db: Db, p: Principal) -> dict:
        """The signed-in person: what is open, what they hold, and what they are allowed to do."""
        require_module(db, self.MODULE)
        documents = [{**a, "kind": "document"} for a in db.all("my_assignments", user_id=p.user_id, include_done=False)]
        courses = [{**e, "kind": "course"} for e in db.all("my_enrolments", user_id=p.user_id, include_done=False)]
        required = db.all("training_requirements", user_id=p.user_id, team_only=False, departments=None, viewer_id=p.user_id)
        practicals = [x for x in db.all("task_practicals") if x["user_id"] == p.user_id]
        return {"person": db.must("training_person", user_id=p.user_id), "open": sorted(documents + courses, key=lambda x: x["due_date"]), "total": summary(required),
                "sessions": db.all("my_sessions", user_id=p.user_id), "practicals": practicals, "competence": self._competence(db, p, user_id=p.user_id, everyone=True),
                "qualifications": db.all("list_qualifications", user_id=p.user_id, current_only=True, departments=None, viewer_id=p.user_id), "leads": self._leads(db, p)}

    def history(self, db: Db, p: Principal) -> list[dict]:
        require_module(db, self.MODULE)
        return db.all("training_history", user_id=p.user_id)

    # ---- the supervisor --------------------------------------------------------------------------------------------------------
    def team(self, db: Db, p: Principal) -> dict:
        require_module(db, self.MODULE)
        scope = {"departments": [], "viewer_id": p.user_id}
        rows = db.all("training_requirements", user_id=None, team_only=True, **scope)
        competence = db.all("training_competence", user_id=None, team_only=True, **scope)
        return {"people": self._people(db.all("training_people", team_only=True, **scope), rows, competence), "gaps": [r for r in rows if r["state"] not in ("done", "waived")],
                "competence": [c for c in competence if c["state"] != "authorised"], "practicals": [x for x in db.all("list_practicals", open_only=True, search=None, **scope)],
                "total": summary(rows)}

    @staticmethod
    def _people(people: list[dict], rows: list[dict], competence: list[dict]) -> list[dict]:
        need: dict[Any, list[dict]] = {}
        for r in rows:
            need.setdefault(r["user_id"], []).append(r)
        may: dict[Any, list[str]] = {}
        for c in competence:
            may.setdefault(c["user_id"], []).append(c["state"])
        return [{**x, **summary(need.get(x["id"], [])), "authorised": sum(s in ("authorised", "attention") for s in may.get(x["id"], [])),
                 "stopped": sum(s in ("suspended", "expired", "lapsed") for s in may.get(x["id"], []))} for x in people]

    def people(self, db: Db, p: Principal) -> list[dict]:
        self._read_people(db, p)
        scope = {"departments": training_scope(p), "viewer_id": p.user_id}
        return self._people(db.all("training_people", team_only=False, **scope), self.requirements(db, p), self._competence(db, p))

    def person(self, db: Db, p: Principal, user_id: Any) -> dict:
        """One employee's file. The person is the user account; only the training side is kept here."""
        require_module(db, self.MODULE)
        if not TrainingService.may_see(db, p, user_id):
            raise NotFound("The person was not found.")
        who = db.must("training_person", user_id=user_id)
        everything = {"departments": None, "viewer_id": p.user_id}
        return {"person": who, "requirements": db.all("training_requirements", user_id=user_id, team_only=False, **everything), "competence": self._competence(db, p, user_id=user_id, everyone=True),
                "qualifications": db.all("list_qualifications", user_id=user_id, current_only=False, **everything), "history": db.all("training_history", user_id=user_id),
                "can_change": can(p, "training.manage", who["department_id"])}

    # ---- matrices -------------------------------------------------------------------------------------------------------------------
    def matrix(self, db: Db, p: Principal) -> list[dict]:
        """People against what their programmes ask for, also what was never assigned."""
        self._read_people(db, p)
        return self.requirements(db, p)

    def competence(self, db: Db, p: Principal) -> list[dict]:
        self._read_people(db, p)
        return self._competence(db, p)

    # ---- calendar, reports, choices ----------------------------------------------------------------------------------------------------
    def calendar(self, db: Db, p: Principal, date_from: dt.date, date_to: dt.date) -> dict:
        require_module(db, self.MODULE)
        if date_from > date_to or (date_to - date_from).days > 400:
            raise Invalid("Choose a period of at most 400 days.", code="bad_period", details={"fields": {"date_to": "Not before the first day, and at most 400 days after it."}})
        args = {"everyone": self._any_training(p), "tz": self._tz(db), "departments": training_scope(p), "viewer_id": p.user_id}
        return {"date_from": date_from, "date_to": date_to, "items": db.all("training_calendar", late_only=False, date_from=date_from, date_to=date_to, **args),
                "late": db.all("training_calendar", late_only=True, date_from=None, date_to=None, **args)}

    def report_list(self, db: Db, p: Principal) -> list[dict]:
        self._read_people(db, p)
        return [{"code": k, "title": v[0], "basis": v[2], "period": v[3]} for k, v in REPORTS.items()]

    def report(self, db: Db, p: Principal, code: str, date_from: dt.date | None, date_to: dt.date | None) -> dict:
        self._read_people(db, p)
        if code not in REPORTS:
            raise NotFound("There is no such report.")
        title, query, basis, period = REPORTS[code]
        today = dt.date.today()
        first, last = date_from or today - dt.timedelta(days=90), date_to or today
        if period and first > last:
            raise Invalid("The first day is after the last day.", code="bad_period", details={"fields": {"date_from": "Not after the last day."}})
        if query is None:
            rows = self._worked_out(db, p, code)
        else:
            args: dict[str, Any] = {"date_from": first, "date_to": last} if period else {}
            if code != "questions":  # about questions, not about people
                args |= {"departments": training_scope(p), "viewer_id": p.user_id}
            rows = db.all(query, **args)
        return {"code": code, "title": title, "basis": basis, "basis_text": BASIS[basis], "date_from": first if period else None, "date_to": last if period else None, "rows": rows}

    def _worked_out(self, db: Db, p: Principal, code: str) -> list[dict]:
        if code == "competence":
            return [{"_id": c["user_id"], "_kind": "people", "person": c["full_name"], "department": c["department_name"], "activity": c["code"], "title": c["title"], "risk": c["risk"], "required": c["required"],
                     "state": c["state"], "valid_until": c["valid_until"], "reason": c["why"]} for c in self._competence(db, p)]
        rows = self.requirements(db, p)
        if code == "gaps":
            return [{"_id": r["user_id"], "_kind": "people", "person": r["full_name"], "department": r["department_name"], "job_title": r["job_title"], "ref": r["ref"], "title": r["title"], "programme": ", ".join(r["programmes"]),
                     "state": r["state"], "due_date": r["due_date"]} for r in rows if r["state"] not in ("done", "waived")]
        key: dict[str, Callable[[dict], list[Any]]] = {"department": lambda r: [r["department_name"]], "programme": lambda r: list(r["programmes"]), "subject": lambda r: [f"{r['ref']} {r['title']}"]}
        return [{code: g["name"] or "None", "people": g["people"], "required": g["required"], "in_place": g["held"], "late": g["late"], "compliance_pct": g["pct"]} for g in grouped(rows, key[code])]

    CHOICES = {"courses": "choose_courses", "activities": "choose_activities", "programmes": "choose_curricula", "people": "choose_training_people", "trainers": "choose_trainers",
               "documents": "choose_training_documents", "qualification_types": "choose_qualification_types", "departments": "choose_departments", "roles": "choose_roles", "job_titles": "choose_job_titles",
               "mbrs": "choose_mbrs", "specs": "choose_specs", "assets": "choose_assets", "materials": "choose_materials"}
    SCOPE_MODULE = {"mbrs": "production", "specs": "production", "assets": "engineering", "materials": "warehouse"}

    def lookups(self, db: Db, p: Principal, name: str) -> list[dict]:
        self._anyone(db, p)
        require_module(db, self.MODULE)
        if name not in self.CHOICES:
            raise NotFound("There is no such list.")
        if name in self.SCOPE_MODULE and not db.scalar("module_enabled", code=self.SCOPE_MODULE[name]):
            return []
        if name == "people":
            return db.all(self.CHOICES[name], departments=None if can(p, "training.manage") or can(p, "training.deliver") else training_scope(p), viewer_id=p.user_id)
        rows = db.all(self.CHOICES[name])
        if name == "documents":
            rows = [r for r in rows if can(p, "docs.read", r["department_id"])]
        return [{"id": r["id"], "value": r["value"] if "value" in r else str(r["id"]), "label": r["label"]} for r in rows]

    # ---- what waits for the signed-in person ----------------------------------------------------------------------------------------------
    def tasks(self, db: Db, p: Principal) -> dict[str, list]:
        me = p.user_id
        out: dict[str, list] = {"training_courses": db.all("my_enrolments", user_id=me, include_done=False), "training_sessions_to_sign": db.all("task_sessions", user_id=me)}
        work = db.all("task_practicals")
        out["training_to_confirm"] = [x for x in work if x["user_id"] == me and x["status"] == "open" and x["runs"] >= x["min_runs"]]
        out["training_to_supervise"] = [x for x in work if x["trainer_id"] == me and x["status"] == "open" and x["runs"] < max(1, x["min_runs"])]
        if can(p, "training.qualify"):
            out["training_to_assess"] = [x for x in work if x["status"] == "ready" and x["user_id"] != me and not (x["risk"] == "critical" and x["trainer_id"] == me)]
        if can(p, "training.authorise"):
            out["training_to_authorise"] = [x for x in work if x["to_authorise"] and me not in (x["user_id"], x["assessor_id"])]
        if can(p, "training.approve"):
            out["training_versions_to_approve"] = db.all("task_versions", user_id=me)
            out["training_waivers_to_decide"] = db.all("task_waivers", user_id=me)
            out["training_impacts_to_decide"] = db.all("impacts_to_decide", user_id=me)
        if can(p, "training.manage"):
            out["training_needs_to_decide"] = db.all("task_needs")
        if can(p, "training.deliver") or can(p, "training.assess"):
            out["training_to_mark"] = db.all("attempts_to_mark", user_id=me)
        return out
