"""Training and personnel, third part: the records behind trained, competent and authorised people.

  courses         versioned; written, submitted and approved by somebody else; a new version retrains or not, as its author
                  proposes and the approver signs
  sessions        planned for an approved course; the trainer signs attendance, which completes nothing by itself
  activities      what a person can be authorised for, with its checklist, what it needs, and (if tied) the operation it guards
  practicals      supervised runs, the trainee's signature, then an assessor's decision against the checklist
  authorisations  granted from a passed assessment by somebody else again, while nothing the activity needs is missing
  waivers         waiver, equivalence, extension: asked for, and decided by somebody else
  needs           a question (from a deviation, a change, an observation) that a responsible person answers
  enrolments, programmes, files and the worker's round are below; overview, matrix, calendar and reports in training_insight.py

Who sees whom: the departments of training.read, one's own reports, and oneself. The database checks every rule again."""

from __future__ import annotations

import datetime as dt
import json
import random
import uuid
from typing import Any

from app.db.base import Db
from app.domain.errors import Conflict, Forbidden, Invalid, NotFound, SegregationOfDuties, StaleVersion
from app.domain.policy import Principal, can, permission_codes, require

from .common import AuthState, Pending, need_reason, require_module
from .personnel import _add_months
from .records_base import RecordsBase
from .training import TrainingService, training_scope
from .training_insight import TrainingInsightMixin

PERSONAL = {"practicals", "authorisations", "waivers"}  # records about one person: shown only to who may see that person
OK_STATES = ("done", "waived", "updating")
COURSE_FIELDS = ("title", "category", "format", "objectives", "duration_minutes", "pass_mark", "questions_drawn", "max_attempts", "due_days", "refresher_months",
                 "effectiveness_days", "effectiveness_criteria", "prerequisites")
ACTIVITY_FIELDS = ("title", "category", "department_id", "risk", "description", "checklist", "criteria", "min_runs", "valid_months", "operation", "scope_ref")


class TrainingRecordsService(TrainingInsightMixin, RecordsBase):
    MODULE = "training"
    READ = "training.read"
    KINDS = {
        "courses": ("training.course", "get_course", "list_courses", "", ""),
        "sessions": ("training.session", "get_session_record", "list_sessions", "training.session", "TS-{YYYY}-{SEQ:4}"),
        "activities": ("training.activity", "get_activity", "list_activities", "", ""),
        "practicals": ("training.practical", "get_practical", "list_practicals", "training.practical", "OJT-{YYYY}-{SEQ:5}"),
        "authorisations": ("training.authorisation", "get_authorisation", "list_authorisations", "training.authorisation", "AUT-{YYYY}-{SEQ:5}"),
        "waivers": ("training.waiver", "get_waiver", "list_waivers", "training.waiver", "TW-{YYYY}-{SEQ:4}"),
        "needs": ("training.need", "get_training_need", "list_needs", "training.need", "TN-{YYYY}-{SEQ:4}"),
    }
    training: TrainingService  # set by build_services: assigning documents stays in one place

    def setup(self) -> None:
        self.on_completed: list = []  # called with (db, enrolment) after a course is completed (effectiveness checks)
        self._creators = {"courses": self._course_create, "sessions": self._session_create, "activities": self._activity_create, "practicals": self._practical_create,
                          "waivers": self._waiver_create, "needs": self._need_create}
        self._actions = {
            ("courses", "update"): self._course_update, ("courses", "add_item"): self._course_add_item, ("courses", "remove_item"): self._course_remove_item,
            ("courses", "add_question"): self._course_add_question, ("courses", "remove_question"): self._course_remove_question,
            ("courses", "submit"): self._submit, ("courses", "return"): self._return, ("courses", "approve"): self._approve, ("courses", "new_version"): self._new_version,
            ("courses", "retire"): self._retire,
            ("activities", "update"): self._activity_update, ("activities", "add_need"): self._activity_add_need, ("activities", "remove_need"): self._activity_remove_need,
            ("activities", "submit"): self._submit, ("activities", "return"): self._return, ("activities", "approve"): self._approve, ("activities", "new_version"): self._new_version,
            ("activities", "retire"): self._retire,
            ("sessions", "update"): self._session_update, ("sessions", "add_people"): self._session_add, ("sessions", "attendance"): self._session_attendance,
            ("sessions", "withdraw"): self._session_withdraw, ("sessions", "sign"): self._session_sign, ("sessions", "cancel"): self._session_cancel, ("sessions", "feedback"): self._session_feedback,
            ("practicals", "add_run"): self._practical_run, ("practicals", "ready"): self._practical_ready, ("practicals", "return"): self._practical_return,
            ("practicals", "reassign"): self._practical_reassign, ("practicals", "assess"): self._practical_assess, ("practicals", "cancel"): self._practical_cancel, ("practicals", "authorise"): self._authorise,
            ("authorisations", "suspend"): self._auth_suspend, ("authorisations", "withdraw"): self._auth_withdraw, ("authorisations", "restore"): self._auth_restore,
            ("waivers", "decide"): self._waiver_decide, ("waivers", "end"): self._waiver_end,
            ("needs", "decide"): self._need_decide, ("needs", "close"): self._need_close,
        }

    # ---- who may do what ------------------------------------------------------------------------------------------------
    @staticmethod
    def _any_training(p: Principal) -> bool:
        return any(c.startswith("training.") for c in permission_codes(p))

    def _leads(self, db: Db, p: Principal) -> bool:
        return bool(db.scalar("training_reports_of", user_id=p.user_id))

    def _about(self, db: Db, p: Principal, permission: str, user_id: Any) -> dict:
        """The person a step is about, if this permission covers them; their own supervisor also qualifies."""
        who = db.one("training_person", user_id=user_id)
        if who is None or who["status"] == "disabled":
            raise self._bad("user_id", "Choose a person who works here now.")
        if who["supervisor_id"] != p.user_id:
            require(p, permission, who["department_id"])
        return who

    def _anyone(self, db: Db, p: Principal) -> None:
        if not (self._any_training(p) or self._leads(db, p)):
            raise Forbidden("You do not have permission to see the training records of others.", details={"permission": "training.read"})

    def records(self, db: Db, p: Principal, kind: str, *, open_only: bool = False, search: str | None = None) -> list[dict]:
        require_module(db, self.MODULE)
        self._kind(kind)
        text = (search or "").strip() or None
        if kind in PERSONAL:  # narrowed to who the reader may see; nobody else needs a permission to see their own
            return db.all(self.KINDS[kind][2], open_only=open_only, search=text, departments=training_scope(p), viewer_id=p.user_id)
        self._anyone(db, p)
        return db.all(self.KINDS[kind][2], open_only=open_only, search=text)

    def get(self, db: Db, p: Principal, kind: str, record_id: uuid.UUID) -> dict:
        require_module(db, self.MODULE)
        rec = self._record(db, kind, record_id)
        self._may_open(db, p, kind, rec)
        return {"record": self._shown(db, p, kind, rec), "children": self._parts(db, p, kind, rec), "capas": [],
                "signatures": db.all("signatures_for_record", record_table=self._kind(kind)[0], record_id=str(record_id))}

    def _may_open(self, db: Db, p: Principal, kind: str, rec: dict) -> None:
        if kind in PERSONAL:
            mine = p.user_id in (rec["user_id"], rec["supervisor_id"], rec.get("trainer_id"), rec.get("requested_by"))
            deciding = any(can(p, x, rec["department_id"]) for x in ("training.read", "training.approve", "training.qualify", "training.authorise"))
            if not (mine or deciding):
                raise NotFound("The record was not found.")
        elif kind == "sessions":
            if not (self._any_training(p) or rec["trainer_id"] == p.user_id or any(x["user_id"] == p.user_id for x in db.all("session_people", record_id=rec["id"]))):
                self._anyone(db, p)
        else:
            self._anyone(db, p)

    def _shown(self, db: Db, p: Principal, kind: str, rec: dict) -> dict:
        # Whether the reader may open the course, the activity and the people named on the record; a trainee sees only the names.
        out = {**rec, "opens_more": self._any_training(p) or self._leads(db, p)}
        if kind == "sessions":
            out["my_attendance"] = next((x for x in db.all("session_people", record_id=rec["id"]) if x["user_id"] == p.user_id), None)
        return out

    def _parts(self, db: Db, p: Principal, kind: str, rec: dict) -> dict[str, list]:
        scope = {"departments": training_scope(p), "viewer_id": p.user_id}
        if kind == "courses":
            writes = can(p, "training.manage") or can(p, "training.assess") or can(p, "training.approve") or can(p, "training.deliver")
            questions = db.all("course_questions", record_id=rec["id"])
            return {"items": db.all("course_items", record_id=rec["id"]), "questions": questions if writes else [{**q, "correct": None, "guidance": None} for q in questions],
                    "programmes": db.all("course_used_in", code=rec["code"]), "people": db.all("course_people", record_id=rec["id"], **scope)}
        if kind == "sessions":
            people = db.all("session_people", record_id=rec["id"])
            if not (self._any_training(p) or rec["trainer_id"] == p.user_id):
                people = [x for x in people if x["user_id"] == p.user_id]
            if rec["trainer_id"] != p.user_id and not can(p, "training.manage"):  # what somebody wrote about a session is not for everybody
                people = [{**x, "feedback_text": None, "feedback_score": x["feedback_score"] if x["user_id"] == p.user_id else None} for x in people]
            return {"people": people}
        if kind == "activities":
            return {"checklist": rec["checklist"], "needs": db.all("activity_need_list", record_id=rec["id"]), "people": db.all("activity_people", code=rec["code"], **scope)}
        if kind == "practicals":
            results = rec["results"] or []
            return {"checklist": [{**c, "seq": i + 1, **({"result": results[i]["result"], "note": results[i].get("note")} if i < len(results) else {})} for i, c in enumerate(rec["checklist"])],
                    "runs": db.all("practical_runs", record_id=rec["id"]), "needs": db.all("activity_needs_of", user_id=rec["user_id"], activity_id=rec["activity_id"])}
        if kind == "authorisations":
            return {"needs": db.all("activity_needs_of", user_id=rec["user_id"], activity_id=rec["activity_id"])}
        if kind == "needs":
            return {"people": db.all("need_people", number=rec["number"])}
        return {}

    def create(self, db: Db, p: Principal, kind: str, data: dict) -> dict:
        require_module(db, self.MODULE)
        self._kind(kind)
        if kind not in self._creators:
            raise NotFound("These records are not created directly.")
        return self._creators[kind](db, p, data)

    # ---- shared by courses and activities: draft, submitted, approved, new version, retired -----------------------------
    @staticmethod
    def _one(kind: str) -> str:
        return "course" if kind == "courses" else "activity"

    def _kind_of(self, rec: dict) -> str:
        return "courses" if "objectives" in rec else "activities"

    def _submit(self, db, state, rec, data, pending):
        kind = self._kind_of(rec)
        require(state.principal, "training.manage")
        self._version(rec, data)
        if kind == "courses":
            items, questions = db.all("course_items", record_id=rec["id"]), db.all("course_questions", record_id=rec["id"])
            if not items and rec["format"] == "self_study":
                raise Conflict("Add the material that people study.", code="nothing_to_study")
            if rec["questions_drawn"] and rec["questions_drawn"] > len(questions):
                raise self._bad("questions_drawn", f"The course draws {rec['questions_drawn']} questions, but has only {len(questions)}.")
            missing = [i["document_number"] for i in items if i["kind"] == "document" and i["version_id"] is None]
            if missing:
                raise Conflict(f"No effective version: {', '.join(missing)}. People cannot read it yet.", code="not_effective")
        return self._step(db, f"set_{self._one(kind)}_status", "Submitted for approval", record_id=rec["id"], row_version=rec["row_version"], status="submitted", reason=None)

    def _return(self, db, state, rec, data, pending):
        kind = self._kind_of(rec)
        p = state.principal
        if rec["author_id"] != p.user_id:
            require(p, "training.approve")
        self._version(rec, data)
        why = self._text(data, "reason", "The reason")
        return self._step(db, f"set_{self._one(kind)}_status", why, record_id=rec["id"], row_version=rec["row_version"], status="draft", reason=why)

    def _approve(self, db, state, rec, data, pending):
        kind, p = self._kind_of(rec), state.principal
        require(p, "training.approve")
        self._version(rec, data)
        if rec["status"] != "submitted":
            raise StaleVersion("It is not waiting for approval any more. Reload it.")
        if rec["author_id"] == p.user_id:
            raise SegregationOfDuties("Nobody approves what they wrote.")
        table = self.KINDS[kind][0]
        if kind == "courses":
            content = {k: rec[k] for k in (*COURSE_FIELDS, "retrain", "change_note")} | {
                "items": [{k: i[k] for k in ("kind", "title", "body", "url", "document_number", "file_id")} for i in db.all("course_items", record_id=rec["id"])],
                "questions": db.all("course_questions", record_id=rec["id"])}
        else:
            content = {k: rec[k] for k in (*ACTIVITY_FIELDS, "reassess", "change_note")} | {"needs": db.all("activity_need_list", record_id=rec["id"])}
        sig = self._sign(db, state, table, rec["id"], rec["row_version"], "approved", {"number": rec["number"], **content}, None, data, pending)
        if sig is None:
            return None
        db.set_reason(f"{rec['number']} approved")
        db.all(f"supersede_{self._one(kind)}", code=rec["code"])
        out = self._step(db, f"approve_{self._one(kind)}", f"{rec['number']} approved", record_id=rec["id"], row_version=rec["row_version"], user_id=p.user_id, signature_id=sig["id"])
        if kind == "courses":
            self._move_course(db, rec["code"], int(rec["version_no"]))
        return out

    def _new_version(self, db, state, rec, data, pending):
        kind, p = self._kind_of(rec), state.principal
        one = self._one(kind)
        require(p, "training.manage")
        self._version(rec, data)
        if rec["status"] != "approved":
            raise Conflict("A new version starts from the approved one.", code="not_approved")
        if db.scalar(f"{one}_draft_open", code=rec["code"]):
            raise Conflict("There is a draft of the next version already.", code="draft_exists")
        note = self._text(data, "change_note", "What changes", 5)
        fields: dict[str, Any] = {k: rec[k] for k in (COURSE_FIELDS if kind == "courses" else ACTIVITY_FIELDS)}
        extra = {"retrain": bool(data["again"])} if kind == "courses" else {"reassess": bool(data["again"]), "checklist": json.dumps(rec["checklist"])}
        out = db.must(f"create_{one}", **{**fields, **extra}, code=rec["code"], version_no=db.scalar(f"next_{one}_version", code=rec["code"]), change_note=note, author_id=p.user_id)
        for q in (("copy_course_items", "copy_course_questions") if kind == "courses" else ("copy_activity_needs",)):
            db.all(q, new_id=out["id"], record_id=rec["id"])
        return out

    def _retire(self, db, state, rec, data, pending):
        kind = self._kind_of(rec)
        p = state.principal
        require(p, "training.approve" if rec["status"] == "approved" else "training.manage")
        self._version(rec, data)
        why = self._text(data, "reason", "The reason")
        out = self._step(db, f"set_{self._one(kind)}_status", why, record_id=rec["id"], row_version=rec["row_version"], status="retired", reason=why)
        if kind == "courses" and rec["status"] == "approved":
            db.set_reason("The course was retired")
            db.all("cancel_course_enrolments", code=rec["code"], reason="The course was retired")
            db.set_reason(None)
        return out

    # ---- courses ------------------------------------------------------------------------------------------------------------
    def _course_fields(self, db: Db, data: dict, code: str) -> dict:
        out = {k: data.get(k) for k in COURSE_FIELDS}
        wanted = sorted({c.strip().upper() for c in (data.get("prerequisites") or []) if c.strip()})
        for c in wanted:
            if c == code or db.one("course_by_code", code=c) is None:
                raise self._bad("prerequisites", f"{c} is not another approved course.")
        out["prerequisites"] = wanted
        if out["effectiveness_days"] and len((out["effectiveness_criteria"] or "").strip()) < 5:
            raise self._bad("effectiveness_criteria", "Write beforehand what shows that the training worked.")
        if out["effectiveness_criteria"] is not None:
            out["effectiveness_criteria"] = out["effectiveness_criteria"].strip() or None
        return out

    def _course_create(self, db: Db, p: Principal, data: dict) -> dict:
        require(p, "training.manage")
        code = data["code"].strip().upper()
        if db.scalar("course_code_taken", code=code):
            raise self._bad("code", "A course has this code already.", "duplicate")
        return db.must("create_course", code=code, version_no=1, retrain=True, change_note=None, author_id=p.user_id, **self._course_fields(db, data, code))

    def _draft(self, rec: dict) -> None:
        if rec["status"] != "draft":
            raise Conflict("Only a draft can be changed. Make a new version.", code="version_locked")

    def _course_update(self, db, state, rec, data, pending):
        require(state.principal, "training.manage")
        self._draft(rec)
        return self._step(db, "update_course", "Draft changed", record_id=rec["id"], row_version=self._version(rec, data), **self._course_fields(db, data, rec["code"]))

    def _course_add_item(self, db, state, rec, data, pending):
        require(state.principal, "training.manage")
        self._draft(rec)
        kind = data["kind"]
        need = {"document": "document_id", "file": "file_id", "link": "url", "text": "body"}[kind]
        if not data.get(need):
            raise self._bad(need, "Needed for this kind of material.")
        if kind == "document" and not any(d["id"] == data["document_id"] and can(state.principal, "docs.read", d["department_id"]) for d in db.all("choose_training_documents")):
            raise self._bad("document_id", "Choose an effective document that you may read.")
        return {"id": db.scalar("add_course_item", record_id=rec["id"], kind=kind, title=data["title"].strip(), **{k: (data.get(k) if k == need else None) for k in ("body", "url", "document_id", "file_id")})}

    def _remove(self, db: Db, query: str, rec: dict, data: dict, why: str) -> dict:
        db.set_reason(why)
        out = db.scalar(query, record_id=rec["id"], child_id=data["child_id"])
        db.set_reason(None)
        if out is None:
            raise NotFound("It was removed already.")
        return {"id": out}

    def _course_remove_item(self, db, state, rec, data, pending):
        require(state.principal, "training.manage")
        self._draft(rec)
        return self._remove(db, "remove_course_item", rec, data, "Taken out of the draft")

    def _course_add_question(self, db, state, rec, data, pending):
        if not can(state.principal, "training.assess"):
            require(state.principal, "training.manage")
        self._draft(rec)
        kind, options = data["kind"], [o.strip() for o in (data.get("options") or []) if o.strip()]
        correct, guidance = data.get("correct"), (data.get("guidance") or "").strip() or None
        if kind == "short":
            options, correct = [], None
            if not guidance or len(guidance) < 5:
                raise self._bad("guidance", "Say what a good answer contains, for the person who marks it.")
        else:
            if kind == "true_false":
                options = ["True", "False"]
            if not 2 <= len(options) <= 6 or len(set(options)) != len(options):
                raise self._bad("options", "Give 2 to 6 different answers.")
            if correct is None or not 0 <= correct < len(options):
                raise self._bad("correct", "Mark the right answer.")
        return {"id": db.scalar("add_course_question", record_id=rec["id"], kind=kind, text=data["text"].strip(), options=json.dumps(options), correct=correct, guidance=guidance, points=data["points"])}

    def _course_remove_question(self, db, state, rec, data, pending):
        if not can(state.principal, "training.assess"):
            require(state.principal, "training.manage")
        self._draft(rec)
        return self._remove(db, "remove_course_question", rec, data, "Taken out of the draft")

    def _move_course(self, db: Db, code: str, version_no: int) -> None:
        """A new version was approved: open training moves to it, and who follows a programme with the course and now
        needs it again is enrolled."""
        course = db.must("course_by_code", code=code)
        why = f"Superseded by version {version_no}"
        db.set_reason(why)
        moved = db.all("cancel_course_enrolments", code=code, reason=why)
        db.set_reason(None)
        for m in moved:
            db.scalar("create_enrolment", user_id=m["user_id"], course_id=course["id"], curriculum_id=m["curriculum_id"], source=m["source"], source_ref=m["source_ref"],
                      due_date=max(m["due_date"], dt.date.today() + dt.timedelta(days=7)))
        self._enrol_holders(db, course)

    def _enrol_holders(self, db: Db, course: dict) -> int:
        due = dt.date.today() + dt.timedelta(days=int(course["due_days"]))
        return sum(db.scalar("create_enrolment", user_id=h["user_id"], course_id=course["id"], curriculum_id=h["curriculum_id"], source="curriculum", source_ref=None, due_date=due) is not None
                   for h in db.all("course_holders", code=course["code"]))

    # ---- assigning by hand, one person or many ----------------------------------------------------------------------------
    def assign(self, db: Db, p: Principal, data: dict) -> dict:
        """One document or course for the people named, a department, a role, or all three. People outside the
        permission are left out and counted, not silently dropped."""
        require_module(db, self.MODULE)
        self._training_target(data)
        if data["due_date"] < dt.date.today():
            raise self._bad("due_date", "Not in the past.")
        ids = [r["id"] for r in db.all("people_in", user_ids=[str(x) for x in data.get("user_ids") or []], department_id=data.get("department_id"), role_id=data.get("role_id"))]
        if not ids:
            raise self._bad("user_ids", "Choose people, a department or a role with people in it.")
        may = [i for i in ids if self._covers(db, p, i)]
        if not may:
            require(p, "training.manage")
        made = self._give(db, may, data, source="manual", ref=None)
        return {"assigned": made, "already": len(may) - made, "not_yours": len(ids) - len(may)}

    def _covers(self, db: Db, p: Principal, user_id: Any) -> bool:
        if can(p, "training.manage"):
            return True
        who = db.must("training_person", user_id=user_id)
        return who["supervisor_id"] == p.user_id or can(p, "training.manage", who["department_id"])

    def _training_target(self, data: dict) -> None:
        if bool(data.get("document_id")) == bool(data.get("course_code")):
            raise self._bad("course_code", "Choose one document or one course.")

    def _give(self, db: Db, ids: list, data: dict, *, source: str, ref: str | None) -> int:
        if data.get("document_id"):
            v = db.one("effective_version_of", document_id=data["document_id"])
            if v is None:
                raise self._bad("document_id", "The document has no effective version to train on.")
            if source == "manual":
                return sum(db.scalar("create_assignment", user_id=i, document_id=data["document_id"], version_id=v["id"], curriculum_id=None, source="manual", due_date=data["due_date"]) is not None for i in ids)
            return sum(db.scalar("create_sourced_assignment", user_id=i, document_id=data["document_id"], version_id=v["id"], curriculum_id=None, source=source, source_ref=ref, due_date=data["due_date"]) is not None for i in ids)
        course = db.one("course_by_code", code=(data["course_code"] or "").strip().upper())
        if course is None:
            raise self._bad("course_code", "No approved course has this code.")
        return sum(db.scalar("create_enrolment", user_id=i, course_id=course["id"], curriculum_id=None, source=source, source_ref=ref, due_date=data["due_date"]) is not None for i in ids)

    # ---- the trainee: open, assessment, completion ----------------------------------------------------------------------------
    def _enrolment(self, db: Db, enrolment_id: Any) -> dict:
        e = db.one("get_enrolment", enrolment_id=enrolment_id)
        if e is None:
            raise NotFound("The training was not found.")
        return e

    def _missing_first(self, db: Db, e: dict) -> list[str]:
        return [c for c in e["prerequisites"] if db.scalar("course_state_of", user_id=e["user_id"], code=c) not in OK_STATES]

    def enrolment(self, db: Db, p: Principal, enrolment_id: uuid.UUID) -> dict:
        require_module(db, self.MODULE)
        e = self._enrolment(db, enrolment_id)
        if p.user_id != e["user_id"] and not TrainingService.may_see(db, p, e["user_id"]):
            raise NotFound("The training was not found.")
        questions = {q["id"]: q for q in db.all("course_questions", record_id=e["course_id"])}
        attempts, running = [], None
        for a in db.all("enrolment_attempts", enrolment_id=enrolment_id):
            shown = {k: a[k] for k in ("id", "attempt_no", "status", "score", "passed", "pass_mark", "started_at", "submitted_at", "marked_at", "marked_by_name", "mark_note", "void_reason", "row_version")}
            if a["status"] == "marked":  # which ones went wrong, never the right answer: the material has it
                shown["wrong"] = [questions[q]["text"] for q in a["questions"] if q in questions and float(a["marks"].get(str(q), 0)) < questions[q]["points"]]
            attempts.append(shown)
            if a["status"] == "started" and a["user_id"] == p.user_id:
                running = {"id": a["id"], "questions": [{k: questions[q][k] for k in ("id", "kind", "text", "options", "points")} for q in a["questions"] if q in questions]}
        items = db.all("course_items", record_id=e["course_id"])
        for i in items:
            if i["kind"] == "document" and i["version_id"]:
                i["body"] = db.must("course_item_text", child_id=i["id"])["body"]
        used = sum(a["status"] != "void" for a in attempts)
        allowed = None if e["max_attempts"] is None else e["max_attempts"] + e["extra_attempts"]
        return {"enrolment": {k: v for k, v in e.items() if k not in ("signature_id", "tenant_id")}, "items": items, "attempts": attempts, "running": running, "questions": len(questions),
                "drawn": min(e["questions_drawn"] or len(questions), len(questions)), "attempts_left": None if allowed is None else max(0, allowed - used),
                "passed": any(a["passed"] and a["status"] == "marked" for a in attempts), "missing_first": self._missing_first(db, e) if e["status"] == "assigned" else [],
                "sessions": db.all("enrolment_sessions", course_id=e["course_id"], user_id=e["user_id"]), "mine": e["user_id"] == p.user_id}

    def _my_open(self, db: Db, p: Principal, enrolment_id: Any) -> dict:
        require_module(db, self.MODULE)
        e = self._enrolment(db, enrolment_id)
        if e["user_id"] != p.user_id:
            raise NotFound("The training was not found.")
        if e["status"] != "assigned":
            raise StaleVersion("This training is not open any more. Reload it.")
        first = self._missing_first(db, e)
        if first:
            raise Conflict(f"Finish {', '.join(first)} first.", code="prerequisite_missing")
        return e

    def start_attempt(self, db: Db, p: Principal, enrolment_id: uuid.UUID) -> dict:
        e = self._my_open(db, p, enrolment_id)
        ids = [q["id"] for q in db.all("course_questions", record_id=e["course_id"])]
        if not ids:
            raise Conflict("This course has no assessment.", code="no_assessment")
        drawn = random.SystemRandom().sample(ids, min(e["questions_drawn"] or len(ids), len(ids)))
        return {"id": db.scalar("start_course_attempt", enrolment_id=enrolment_id, user_id=p.user_id, questions=[str(x) for x in drawn])}

    def submit_attempt(self, db: Db, p: Principal, attempt_id: uuid.UUID, answers: dict[str, Any]) -> dict:
        require_module(db, self.MODULE)
        a = db.one("get_course_attempt", attempt_id=attempt_id)
        if a is None or a["user_id"] != p.user_id:
            raise NotFound("The assessment was not found.")
        if a["status"] != "started":
            raise StaleVersion("This assessment was handed in already.")
        kinds = {str(q["id"]): q["kind"] for q in db.all("course_questions", record_id=a["course_id"]) if q["id"] in a["questions"]}
        clean: dict[str, Any] = {}
        for key, kind in kinds.items():
            v = answers.get(key)
            if (kind == "short" and not (isinstance(v, str) and v.strip())) or (kind != "short" and (not isinstance(v, int) or isinstance(v, bool))):
                raise Invalid("Answer every question.", code="unanswered", details={"fields": {key: "Answer this question."}})
            clean[key] = str(v).strip()[:5000] if kind == "short" else v
        db.set_reason("Assessment handed in")
        out = db.must("submit_course_attempt", attempt_id=attempt_id, user_id=p.user_id, answers=json.dumps(clean))
        db.set_reason(None)
        return out

    def attempt(self, db: Db, p: Principal, attempt_id: uuid.UUID) -> dict:
        """For the marker: every question with what was answered."""
        require_module(db, self.MODULE)
        a = db.one("get_course_attempt", attempt_id=attempt_id)
        if a is None or a["user_id"] == p.user_id or not (can(p, "training.deliver") or can(p, "training.assess") or can(p, "training.approve")):
            raise NotFound("The assessment was not found.")
        qs = {q["id"]: q for q in db.all("course_questions", record_id=a["course_id"])}
        return {"attempt": {k: a[k] for k in ("id", "enrolment_id", "attempt_no", "status", "full_name", "code", "title", "submitted_at", "score", "passed", "pass_mark", "mark_note", "row_version")},
                "answers": [{**{k: qs[q][k] for k in ("id", "kind", "text", "options", "correct", "guidance", "points")}, "answer": a["answers"].get(str(q)), "mark": a["marks"].get(str(q))} for q in a["questions"] if q in qs]}

    def to_mark(self, db: Db, p: Principal) -> list[dict]:
        require_module(db, self.MODULE)
        if not can(p, "training.deliver"):
            require(p, "training.assess")
        return db.all("attempts_to_mark", user_id=p.user_id)

    def mark_attempt(self, db: Db, p: Principal, attempt_id: uuid.UUID, data: dict) -> dict:
        if not can(p, "training.deliver"):
            require(p, "training.assess")
        if (db.one("get_course_attempt", attempt_id=attempt_id) or {}).get("user_id") == p.user_id:
            raise SegregationOfDuties("Nobody marks their own answers.")
        db.set_reason("Written answers marked")
        out = db.one("mark_course_attempt", attempt_id=attempt_id, row_version=data["row_version"], user_id=p.user_id, marks=json.dumps(data["marks"]), note=(data.get("note") or "").strip() or None)
        db.set_reason(None)
        if out is None:
            raise StaleVersion("The assessment was marked already. Reload it.")
        return out

    def void_attempt(self, db: Db, p: Principal, attempt_id: uuid.UUID, data: dict) -> dict:
        """A correction: the attempt stays on file with its answers and marks, and no longer counts."""
        require(p, "training.approve")
        why = need_reason(data["reason"])
        db.set_reason(why)
        out = db.one("void_course_attempt", attempt_id=attempt_id, row_version=data["row_version"], user_id=p.user_id, reason=why)
        db.set_reason(None)
        if out is None:
            raise StaleVersion("The assessment was changed by someone else. Reload it.")
        return out

    def complete(self, db: Db, state: AuthState, enrolment_id: uuid.UUID, data: dict, pending: Pending) -> dict | None:
        p = state.principal
        e = self._my_open(db, p, enrolment_id)
        self._version(e, data)
        if e["needs_session"] and not e["attended"]:
            raise Conflict("The trainer signs your attendance first.", code="attendance_needed")
        if db.all("course_questions", record_id=e["course_id"]) and not any(a["status"] == "marked" and a["passed"] for a in db.all("enrolment_attempts", enrolment_id=enrolment_id)):
            raise Conflict("Pass the assessment first.", code="assessment_required")
        sig = self._sign(db, state, "training.enrolment", enrolment_id, e["row_version"], "trained", {"course": e["code"], "version": e["version_no"], "title": e["title"], "objectives": e["objectives"]}, None, data, pending)
        if sig is None:
            return None
        db.run("ensure_numbering", key="training.certificate", pattern="TC-{YYYY}-{SEQ:5}")
        number = str(db.scalar("next_number", key="training.certificate"))
        db.set_reason(f"Course {e['code']} version {e['version_no']} completed")
        done = db.scalar("complete_enrolment", enrolment_id=enrolment_id, row_version=e["row_version"], signature_id=sig["id"], certificate_no=number)
        db.set_reason(None)
        if done is None:
            raise StaleVersion("The training was changed by someone else. Reload it.")
        for hook in self.on_completed:
            hook(db, e)
        return {"completed_at": done, "certificate_no": number}

    def cancel_enrolment(self, db: Db, p: Principal, enrolment_id: uuid.UUID, data: dict) -> dict:
        require_module(db, self.MODULE)
        e = self._enrolment(db, enrolment_id)
        require(p, "training.manage", e["department_id"])
        why = need_reason(data["reason"])
        return self._step(db, "cancel_enrolment", why, enrolment_id=enrolment_id, row_version=self._version(e, data), reason=why)

    def extra_attempt(self, db: Db, p: Principal, enrolment_id: uuid.UUID, data: dict) -> dict:
        """After talking to the person: one more attempt, with what was done in between as the reason."""
        require_module(db, self.MODULE)
        e = self._enrolment(db, enrolment_id)
        if not can(p, "training.deliver", e["department_id"]):
            require(p, "training.manage", e["department_id"])
        if e["user_id"] == p.user_id:
            raise SegregationOfDuties("Nobody gives themselves another attempt.")
        return self._step(db, "extra_attempt", need_reason(data["reason"]), enrolment_id=enrolment_id, row_version=self._version(e, data))

    def certificate(self, db: Db, p: Principal, number: str) -> dict:
        """Whether a certificate number is real, for anybody who works here. Says what was completed, not what somebody may do."""
        require_module(db, self.MODULE)
        found = db.one("certificate_by_no", number=number.strip().upper())
        return {"number": number.strip().upper(), "found": found}

    # ---- sessions -----------------------------------------------------------------------------------------------------------------
    def _runs_sessions(self, p: Principal) -> None:
        if not can(p, "training.deliver"):
            require(p, "training.manage")

    def _trainer(self, db: Db, user_id: Any) -> None:
        if user_id not in [t["id"] for t in db.all("choose_trainers")]:
            raise self._bad("trainer_id", "Choose a person with a trainer role.")

    def _session_create(self, db: Db, p: Principal, data: dict) -> dict:
        self._runs_sessions(p)
        course = db.one("course_by_code", code=data["course_code"].strip().upper())
        if course is None:
            raise self._bad("course_code", "No approved course has this code.")
        self._times(data)
        self._trainer(db, data["trainer_id"])
        out = db.must("create_training_session", number=self._number(db, "sessions"), course_id=course["id"], place=data["place"].strip(), starts_at=data["starts_at"], ends_at=data["ends_at"], trainer_id=data["trainer_id"],
                      capacity=data["capacity"], notes=(data.get("notes") or "").strip() or None, user_id=p.user_id)
        return out

    def _times(self, data: dict) -> None:
        if data["ends_at"] <= data["starts_at"]:
            raise self._bad("ends_at", "After the start.")

    def _planned(self, rec: dict) -> None:
        if rec["status"] != "planned":
            raise Conflict("The session was held or cancelled and stays as it is.", code="record_locked")

    def _session_update(self, db, state, rec, data, pending):
        self._runs_sessions(state.principal)
        self._planned(rec)
        self._times(data)
        if data["trainer_id"] != rec["trainer_id"]:
            self._trainer(db, data["trainer_id"])
        if data["capacity"] < rec["people"]:
            raise self._bad("capacity", f"{rec['people']} people are on the list.")
        why = self._text(data, "reason", "The reason")
        return self._step(db, "update_training_session", why, record_id=rec["id"], row_version=self._version(rec, data), place=data["place"].strip(), starts_at=data["starts_at"], ends_at=data["ends_at"], trainer_id=data["trainer_id"], capacity=data["capacity"], reason=why)

    def _session_add(self, db, state, rec, data, pending):
        p = state.principal
        self._runs_sessions(p)
        self._planned(rec)
        course = db.must("course_by_code", code=rec["course_code"]) if db.one("course_by_code", code=rec["course_code"]) else None
        if course is None or course["id"] != rec["course_id"]:
            raise Conflict("The course has a newer version. Plan a session for that one.", code="course_changed")
        ids = [r["id"] for r in db.all("people_in", user_ids=[str(x) for x in data.get("user_ids") or []], department_id=data.get("department_id"), role_id=data.get("role_id"))]
        on = {x["user_id"] for x in db.all("session_people", record_id=rec["id"]) if x["status"] != "withdrawn"}
        new = [i for i in ids if i not in on and i != rec["trainer_id"]]
        if not new:
            raise self._bad("user_ids", "Choose people who are not on the list yet.")
        if len(on) + len(new) > rec["capacity"]:
            raise self._bad("user_ids", f"{len(new)} people, but only {rec['capacity'] - len(on)} places are left.", "session_full")
        due = max(rec["ends_at"].date(), dt.date.today()) + dt.timedelta(days=7)
        for i in new:
            db.scalar("create_enrolment", user_id=i, course_id=rec["course_id"], curriculum_id=None, source="session", source_ref=rec["number"], due_date=due)
            db.set_reason("Put on the list")
            db.scalar("add_session_person", record_id=rec["id"], user_id=i)
            db.set_reason(None)
        return {"added": len(new)}

    def _session_withdraw(self, db, state, rec, data, pending):
        self._runs_sessions(state.principal)
        self._planned(rec)
        why = self._text(data, "reason", "The reason")
        return self._mark_person(db, rec, data["child_id"], "withdrawn", why, why)

    def _mark_person(self, db: Db, rec: dict, child_id: Any, status: str, note: str | None, why: str) -> dict:
        db.set_reason(why)
        out = db.scalar("set_session_person", record_id=rec["id"], child_id=child_id, status=status, note=note)
        db.set_reason(None)
        if out is None:
            raise NotFound("The person is not on the list.")
        return {"id": out}

    def _session_attendance(self, db, state, rec, data, pending):
        """Before signing: everybody at once. Afterwards: a correction of one line, with its reason."""
        p = state.principal
        if rec["trainer_id"] != p.user_id:
            require(p, "training.manage")
        if rec["status"] == "planned" and not rec["started"]:
            raise Conflict("Attendance is marked once the session has started.", code="too_early")
        for m in data["people"]:
            note = (m.get("note") or "").strip() or None
            if rec["status"] == "held" and len(note or "") < 5:
                raise Invalid("A correction after signing needs its reason.", code="reason_required")
            self._mark_person(db, rec, m["child_id"], m["status"], note, note or "Attendance marked")
        return {"marked": len(data["people"])}

    def _session_sign(self, db, state, rec, data, pending):
        p = state.principal
        self._version(rec, data)
        self._planned(rec)
        if rec["trainer_id"] != p.user_id:
            raise Forbidden("The trainer of the session signs the attendance.", code="not_the_trainer")
        people = db.all("session_people", record_id=rec["id"])
        if any(x["status"] == "invited" for x in people):
            raise Conflict("Mark everybody as present, absent or excused first.", code="attendance_open")
        if not any(x["status"] == "attended" for x in people):
            raise Conflict("Nobody was present. Cancel the session instead.", code="nobody_present")
        sig = self._sign(db, state, "training.session", rec["id"], rec["row_version"], "witnessed", {"number": rec["number"], "course": rec["course_code"], "version": rec["course_version"], "starts_at": rec["starts_at"],
                         "attendance": {str(x["user_id"]): x["status"] for x in people}}, None, data, pending)
        if sig is None:
            return None
        return self._step(db, "hold_training_session", "Attendance signed", record_id=rec["id"], row_version=rec["row_version"], user_id=p.user_id, signature_id=sig["id"])

    def _session_cancel(self, db, state, rec, data, pending):
        self._runs_sessions(state.principal)
        why = self._text(data, "reason", "The reason")
        return self._step(db, "cancel_training_session", why, record_id=rec["id"], row_version=self._version(rec, data), reason=why)

    def _session_feedback(self, db, state, rec, data, pending):
        db.set_reason("Feedback on the session")
        out = db.scalar("session_feedback", record_id=rec["id"], user_id=state.principal.user_id, score=data["score"], text=(data.get("text") or "").strip() or None)
        db.set_reason(None)
        if out is None:
            raise Conflict("Feedback is given once, by a person who was present.", code="no_feedback")
        return {"id": out}

    # ---- activities --------------------------------------------------------------------------------------------------------------
    def _activity_fields(self, data: dict) -> dict:
        out = {k: data.get(k) for k in ACTIVITY_FIELDS}
        out["checklist"] = json.dumps([{"text": c["text"].strip(), "critical": bool(c.get("critical"))} for c in data["checklist"]])
        out["scope_ref"] = (data.get("scope_ref") or "").strip().upper() or None
        if out["scope_ref"] and not out["operation"]:
            raise self._bad("scope_ref", "Choose the operation first.")
        return out

    def _activity_create(self, db: Db, p: Principal, data: dict) -> dict:
        require(p, "training.manage")
        code = data["code"].strip().upper()
        if db.scalar("activity_code_taken", code=code):
            raise self._bad("code", "An activity has this code already.", "duplicate")
        return db.must("create_activity", code=code, version_no=1, reassess=False, change_note=None, author_id=p.user_id, **self._activity_fields(data))

    def _activity_update(self, db, state, rec, data, pending):
        require(state.principal, "training.manage")
        self._draft(rec)
        return self._step(db, "update_activity", "Draft changed", record_id=rec["id"], row_version=self._version(rec, data), **self._activity_fields(data))

    def _activity_add_need(self, db, state, rec, data, pending):
        require(state.principal, "training.manage")
        self._draft(rec)
        code = (data.get("course_code") or "").strip().upper() or None
        if sum(x is not None for x in (data.get("document_id"), code, data.get("type_id"))) != 1:
            raise self._bad("course_code", "Choose one document, course or qualification.")
        if code and db.one("course_by_code", code=code) is None:
            raise self._bad("course_code", "No approved course has this code.")
        return {"id": db.scalar("add_activity_need", record_id=rec["id"], document_id=data.get("document_id"), course_code=code, type_id=data.get("type_id"))}

    def _activity_remove_need(self, db, state, rec, data, pending):
        require(state.principal, "training.manage")
        self._draft(rec)
        return self._remove(db, "remove_activity_need", rec, data, "Taken out of the draft")

    # ---- practical training ----------------------------------------------------------------------------------------------------------
    def _practical_create(self, db: Db, p: Principal, data: dict) -> dict:
        self._about(db, p, "training.deliver" if can(p, "training.deliver") else "training.manage", data["user_id"])
        act = db.one("activity_by_code", code=data["activity_code"].strip().upper())
        if act is None:
            raise self._bad("activity_code", "No approved activity has this code.")
        if data["user_id"] == data["trainer_id"]:
            raise self._bad("trainer_id", "Nobody trains themselves.", "segregation_of_duties")
        self._trainer(db, data["trainer_id"])
        if data["due_date"] < dt.date.today():
            raise self._bad("due_date", "Not in the past.")
        return db.must("create_practical", number=self._number(db, "practicals"), activity_id=act["id"], user_id=data["user_id"], trainer_id=data["trainer_id"], due_date=data["due_date"], opened_by=p.user_id)

    def _practical_run(self, db, state, rec, data, pending):
        p = state.principal
        if rec["trainer_id"] != p.user_id:
            require(p, "training.deliver", rec["department_id"])
        if rec["user_id"] == p.user_id:
            raise SegregationOfDuties("A run is recorded by who supervised it.")
        return {"id": db.scalar("add_practical_run", record_id=rec["id"], done_on=data["done_on"], reference=(data.get("reference") or "").strip() or None, note=self._text(data, "note", "What was done", 5), user_id=p.user_id)}

    def _practical_ready(self, db, state, rec, data, pending):
        p = state.principal
        self._version(rec, data)
        if rec["user_id"] != p.user_id:
            raise Forbidden("The trainee signs that the practical training was given.", code="not_the_trainee")
        if rec["status"] != "open" or rec["runs"] < rec["min_runs"]:
            raise Conflict(f"{rec['min_runs']} supervised runs are needed; {rec['runs']} are recorded.", code="runs_missing")
        sig = self._sign(db, state, "training.practical", rec["id"], rec["row_version"], "trained", {"number": rec["number"], "activity": rec["activity_number"], "runs": rec["runs"]}, None, data, pending)
        if sig is None:
            return None
        return self._step(db, "practical_ready", "The trainee confirmed the practical training", record_id=rec["id"], row_version=rec["row_version"], signature_id=sig["id"])

    def _practical_return(self, db, state, rec, data, pending):
        p = state.principal
        if rec["trainer_id"] != p.user_id:
            require(p, "training.qualify", rec["department_id"])
        why = self._text(data, "reason", "The reason")
        return self._step(db, "practical_back", why, record_id=rec["id"], row_version=self._version(rec, data), reason=why)

    def _practical_reassign(self, db, state, rec, data, pending):
        p = state.principal
        self._about(db, p, "training.deliver" if can(p, "training.deliver") else "training.manage", rec["user_id"])
        if data["trainer_id"] == rec["user_id"]:
            raise self._bad("trainer_id", "Nobody trains themselves.", "segregation_of_duties")
        if data["trainer_id"] != rec["trainer_id"]:
            self._trainer(db, data["trainer_id"])
        return self._step(db, "practical_trainer", self._text(data, "reason", "The reason"), record_id=rec["id"], row_version=self._version(rec, data), trainer_id=data["trainer_id"], due_date=data["due_date"])

    def _practical_cancel(self, db, state, rec, data, pending):
        p = state.principal
        self._about(db, p, "training.deliver" if can(p, "training.deliver") else "training.manage", rec["user_id"])
        why = self._text(data, "reason", "The reason")
        return self._step(db, "practical_cancel", why, record_id=rec["id"], row_version=self._version(rec, data), reason=why)

    def _practical_assess(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "training.qualify", rec["department_id"])
        self._version(rec, data)
        if rec["user_id"] == p.user_id:
            raise SegregationOfDuties("Nobody assesses themselves.")
        if rec["risk"] == "critical" and (rec["trainer_id"] == p.user_id or any(r["recorded_by"] == p.user_id for r in db.all("practical_runs", record_id=rec["id"]))):
            raise SegregationOfDuties("For a critical activity the assessor is not the trainer.")
        if rec["status"] != "ready":
            raise Conflict("The trainee signs first that the practical training was given.", code="not_ready")
        results = [{"result": r["result"], "note": (r.get("note") or "").strip() or None} for r in data["results"]]
        if len(results) != len(rec["checklist"]):
            raise Invalid("Answer every point of the checklist.", code="checklist_open")
        if data["competent"]:
            open_ = [c["text"] for c, r in zip(rec["checklist"], results) if r["result"] == "not_met" or (c.get("critical") and r["result"] != "met")]
            if open_:
                raise Conflict(f"Not met: {'; '.join(open_)}. Every point is met before somebody is competent; a critical one is never “not applicable”.", code="points_not_met")
        note = self._text(data, "outcome_note", "What you observed", 5)
        word = "competent" if data["competent"] else "not_competent"
        sig = self._sign(db, state, "training.practical", rec["id"], rec["row_version"], "qualified", {"number": rec["number"], "activity": rec["activity_number"], "person": str(rec["user_id"]), "outcome": word, "results": results, "observed": note}, note, data, pending)
        if sig is None:
            return None
        return self._step(db, "practical_assess", f"Assessed: {word.replace('_', ' ')}", record_id=rec["id"], row_version=rec["row_version"], status=word, user_id=p.user_id, results=json.dumps(results), note=note, signature_id=sig["id"])

    # ---- authorisations ----------------------------------------------------------------------------------------------------------------
    def _authorise(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "training.authorise", rec["department_id"])
        self._version(rec, data)
        if p.user_id in (rec["user_id"], rec["assessor_id"]):
            raise SegregationOfDuties("A person is authorised by somebody other than themselves and the assessor.")
        if rec["status"] != "competent":
            raise Conflict("The person is not assessed as competent.", code="not_competent")
        missing = [f"{n['ref']} ({n['state'].replace('_', ' ')})" for n in db.all("activity_needs_of", user_id=rec["user_id"], activity_id=rec["activity_id"]) if n["blocks"]]
        if missing:
            raise Conflict(f"Still missing: {', '.join(missing)}.", code="needs_missing")
        latest = _add_months(rec["assessed_at"].date(), int(rec["valid_months"]))
        until = data.get("valid_until") or latest
        if not dt.date.today() < until <= latest:
            raise self._bad("valid_until", f"After today, and not after {latest} (the validity of the assessment).")
        held = db.one("suspended_authorisation", user_id=rec["user_id"], code=rec["activity_code"])
        if held is not None:
            raise Conflict(f"{held['number']} is suspended. Restore or withdraw it first, so that its reason is answered.", code="suspended")
        new = uuid.uuid4()
        conditions = (data.get("conditions") or "").strip() or None
        sig = self._sign(db, state, "training.authorisation", new, 1, "approved", {"person": str(rec["user_id"]), "activity": rec["activity_number"], "practical": rec["number"], "valid_until": until, "conditions": conditions}, None, data, pending)
        if sig is None:
            return None
        db.set_reason("Authorised again")
        db.all("supersede_authorisation", user_id=rec["user_id"], code=rec["activity_code"], granted_by=p.user_id)
        db.set_reason(None)
        return db.must("create_authorisation", id=new, number=self._number(db, "authorisations"), user_id=rec["user_id"], activity_id=rec["activity_id"], practical_id=rec["id"], conditions=conditions, valid_until=until, granted_by=p.user_id, signature_id=sig["id"])

    def _auth_status(self, db: Db, state: AuthState, rec: dict, data: dict, status: str, sig_id: Any = None) -> dict:
        why = self._text(data, "reason", "The reason")
        return self._step(db, "set_authorisation_status", why, record_id=rec["id"], row_version=self._version(rec, data), status=status, reason=why, user_id=state.principal.user_id, signature_id=sig_id)

    def _auth_suspend(self, db, state, rec, data, pending):
        self._about(db, state.principal, "training.authorise", rec["user_id"])  # their supervisor may stop them at once
        return self._auth_status(db, state, rec, data, "suspended")

    def _auth_withdraw(self, db, state, rec, data, pending):
        require(state.principal, "training.authorise", rec["department_id"])
        return self._auth_status(db, state, rec, data, "withdrawn")

    def _auth_restore(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "training.authorise", rec["department_id"])
        if rec["user_id"] == p.user_id:
            raise SegregationOfDuties("Nobody restores their own authorisation.")
        if rec["status"] != "suspended":
            raise Conflict("Only a suspended authorisation is restored.", code="not_suspended")
        self._version(rec, data)
        why = self._text(data, "reason", "The reason")
        sig = self._sign(db, state, "training.authorisation", rec["id"], rec["row_version"], "approved", {"number": rec["number"], "restored": True, "reason": why}, why, data, pending)
        return None if sig is None else self._auth_status(db, state, rec, data, "active", sig["id"])

    # ---- exceptions ------------------------------------------------------------------------------------------------------------------------
    def _waiver_create(self, db: Db, p: Principal, data: dict) -> dict:
        self._about(db, p, "training.manage", data["user_id"])
        self._training_target(data)
        code = (data.get("course_code") or "").strip().upper() or None
        if code and db.one("course_by_code", code=code) is None:
            raise self._bad("course_code", "No approved course has this code.")
        now = db.must("requirement_state_of", user_id=data["user_id"], document_id=data.get("document_id"), course_code=code)
        if data["kind"] == "extension" and now["open_id"] is None:
            raise self._bad("kind", "There is no open training to extend.")
        if data["kind"] == "extension" and data["valid_until"] <= now["due_date"]:
            raise self._bad("valid_until", f"After the present due date, {now['due_date']}.")
        if data["kind"] == "equivalence" and len((data.get("evidence") or "").strip()) < 5:
            raise self._bad("evidence", "Name the certificate or record that shows the equivalent training.")
        return db.must("create_waiver", number=self._number(db, "waivers"), kind=data["kind"], user_id=data["user_id"], document_id=data.get("document_id"), course_code=code, reason=data["reason"].strip(),
                       evidence=(data.get("evidence") or "").strip() or None, file_id=data.get("file_id"), valid_until=data["valid_until"], requested_by=p.user_id)

    def _waiver_decide(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "training.approve", rec["department_id"])
        self._version(rec, data)
        if p.user_id in (rec["requested_by"], rec["user_id"]):
            raise SegregationOfDuties("An exception is decided by somebody other than the person and who asked for it.")
        ok = bool(data["approve"])
        note = (data.get("note") or "").strip() or None
        if not ok and len(note or "") < 3:
            raise self._bad("note", "Give the reason for refusing.")
        sig = self._sign(db, state, "training.waiver", rec["id"], rec["row_version"], "approved" if ok else "rejected",
                         {"number": rec["number"], "kind": rec["kind"], "person": str(rec["user_id"]), "training": rec["ref"], "valid_until": rec["valid_until"], "reason": rec["reason"]}, note, data, pending)
        if sig is None:
            return None
        out = self._step(db, "decide_waiver", note or ("Approved" if ok else "Refused"), record_id=rec["id"], row_version=rec["row_version"], status="approved" if ok else "refused", user_id=p.user_id, note=note, signature_id=sig["id"])
        if ok and rec["kind"] == "extension":
            now = db.must("requirement_state_of", user_id=rec["user_id"], document_id=rec["document_id"], course_code=rec["course_code"])
            if now["open_id"] is not None:
                db.set_reason(f"Extended by {rec['number']}")
                db.scalar("extend_document_training" if rec["document_id"] else "extend_course_training", open_id=now["open_id"], due_date=rec["valid_until"])
                db.set_reason(None)
        return out

    def _waiver_end(self, db, state, rec, data, pending):
        require(state.principal, "training.approve", rec["department_id"])
        why = self._text(data, "reason", "The reason")
        return self._step(db, "end_waiver", why, record_id=rec["id"], row_version=self._version(rec, data), reason=why)

    # ---- needs --------------------------------------------------------------------------------------------------------------------------------
    def _need_create(self, db: Db, p: Principal, data: dict) -> dict:
        if not any(can(p, x) for x in ("deviation.triage", "deviation.investigate", "capa.manage", "change.assess", "audit.manage")):  # who meets the question in quality work may raise it
            self._anyone(db, p)
        ref = (data.get("source_ref") or "").strip().upper() or None
        if ref and db.scalar("module_enabled", code="quality") and not db.scalar("need_source_exists", source=data["source"], ref=ref):
            raise self._bad("source_ref", f"No {data['source'].replace('_', ' ')} has this number.")
        return db.must("create_training_need", number=self._number(db, "needs"), source=data["source"], source_ref=ref, title=data["title"].strip(), detail=data["detail"].strip(), raised_by=p.user_id)

    def _need_decide(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "training.manage")
        self._version(rec, data)
        note = self._text(data, "note", "The reason for the decision", 5)
        code = (data.get("course_code") or "").strip().upper() or None
        ids: list = []
        if data["training"]:
            self._training_target(data)
            if not data.get("due_date") or data["due_date"] < dt.date.today():
                raise self._bad("due_date", "The day the training is due, not in the past.")
            ids = [r["id"] for r in db.all("people_in", user_ids=[str(x) for x in data.get("user_ids") or []], department_id=data.get("department_id"), role_id=data.get("role_id"))]
            if not ids:
                raise self._bad("user_ids", "Choose who needs the training.")
        out = self._step(db, "decide_training_need", note, record_id=rec["id"], row_version=rec["row_version"], status="training" if data["training"] else "no_training", user_id=p.user_id, note=note,
                         document_id=data.get("document_id") if data["training"] else None, course_code=code if data["training"] else None, due_date=data.get("due_date") if data["training"] else None)
        if data["training"]:
            out["assigned"] = self._give(db, ids, {**data, "course_code": code}, source="need", ref=rec["number"])
        return out

    def _need_close(self, db, state, rec, data, pending):
        p = state.principal
        if not can(p, "training.effect"):
            require(p, "training.manage")
        note = self._text(data, "note", "What the training achieved", 5)
        if any(x["status"] == "assigned" for x in db.all("need_people", number=rec["number"])):
            raise Conflict("The training from this need is still open.", code="training_open")
        return self._step(db, "close_training_need", note, record_id=rec["id"], row_version=self._version(rec, data), user_id=p.user_id, note=note)

    # ---- the employee file, programmes, the impact of a new document version ---------------------------------------------------------------------
    def save_profile(self, db: Db, p: Principal, user_id: uuid.UUID, data: dict) -> dict:
        require_module(db, self.MODULE)
        who = db.one("training_person", user_id=user_id)
        if who is None:
            raise NotFound("The person was not found.")
        require(p, "training.manage", who["department_id"])
        if data.get("supervisor_id") == user_id:
            raise self._bad("supervisor_id", "Nobody is their own supervisor.")
        if data.get("supervisor_id"):
            self._person(db, data["supervisor_id"], "supervisor")
        db.set_reason(need_reason(data["reason"]))
        out = db.scalar("save_training_profile", user_id=user_id, row_version=data["row_version"], supervisor_id=data.get("supervisor_id"), job_document_id=data.get("job_document_id"), started_on=data.get("started_on"),
                        employee_no=(data.get("employee_no") or "").strip() or None, responsibilities=(data.get("responsibilities") or "").strip() or None)
        db.set_reason(None)
        if out is None:
            raise StaleVersion("The file was changed by someone else. Reload it.")
        return {"row_version": out}

    def programme(self, db: Db, p: Principal, curriculum_id: uuid.UUID) -> dict:
        found = next((c for c in self.training.curricula(db, p) if c["id"] == curriculum_id), None)
        if found is None:
            raise NotFound("The programme was not found.")
        rows = [r for r in self.requirements(db, p) if str(curriculum_id) in r["curricula"]]
        by: dict[Any, dict] = {}
        for r in rows:
            x = by.setdefault(r["user_id"], {"user_id": r["user_id"], "full_name": r["full_name"], "department_name": r["department_name"], "required": 0, "held": 0, "late": 0})
            x["required"] += 1
            x["held"] += r["state"] in OK_STATES
            x["late"] += r["state"] in ("overdue", "failed", "due_again")
        return {**found, "progress": list(by.values())}

    def update_programme(self, db: Db, p: Principal, curriculum_id: uuid.UUID, data: dict) -> dict:
        require_module(db, self.MODULE)
        require(p, "training.manage")
        fields = {k: data.get(k) for k in ("name", "kind", "objectives", "due_days", "refresher_months", "effectiveness_days", "active")}
        return self._step(db, "update_curriculum", need_reason(data["reason"]), curriculum_id=curriculum_id, row_version=data["row_version"], description=data.get("description") or "", **fields)

    def link_programme(self, db: Db, p: Principal, curriculum_id: uuid.UUID, data: dict) -> dict:
        """A department or job title that follows the programme, a course or an activity in it. Roles and documents
        keep their own address (/training/curricula/{id}/links)."""
        require_module(db, self.MODULE)
        require(p, "training.manage")
        course = (data.get("course_code") or "").strip().upper()
        activity = (data.get("activity_code") or "").strip().upper()
        title = (data.get("job_title") or "").strip() or None
        if course:
            if db.one("course_by_code", code=course) is None:
                raise self._bad("course_code", "No approved course has this code.")
            db.scalar("add_curriculum_course", curriculum_id=curriculum_id, code=course)
        elif activity:
            if db.one("activity_by_code", code=activity) is None:
                raise self._bad("activity_code", "No approved activity has this code.")
            db.scalar("add_curriculum_activity", curriculum_id=curriculum_id, code=activity)
        elif data.get("department_id") or title:
            db.scalar("add_curriculum_audience", curriculum_id=curriculum_id, department_id=data.get("department_id"), job_title=title)
        else:
            raise self._bad("department_id", "Choose a department, a job title, a course or an activity.")
        return {"assigned": self.assign_missing(db)}

    def unlink_programme(self, db: Db, p: Principal, link_id: uuid.UUID, kind: str, reason: str) -> None:
        require_module(db, self.MODULE)
        require(p, "training.manage")
        db.set_reason(need_reason(reason))
        if db.scalar(f"end_curriculum_{kind}", link_id=link_id) is None:
            raise NotFound("The link was not found or has already ended.")
        db.set_reason(None)

    def documents_overview(self, db: Db, p: Principal) -> list[dict]:
        self._read_people(db, p)
        rows = db.all("training_documents", departments=training_scope(p))
        may = can(p, "training.approve")
        return [{**r, "can_decide": may and r["next_version_id"] is not None and r["next_author_id"] != p.user_id} for r in rows]

    def decide_impact(self, db: Db, state: AuthState, version_id: uuid.UUID, data: dict, pending: Pending) -> dict | None:
        require_module(db, self.MODULE)
        p = state.principal
        require(p, "training.approve")
        v = db.one("get_version", version_id=version_id)
        if v is None or v["version_no"] < 2:
            raise NotFound("There is no new version to decide about.")
        if v["author_id"] == p.user_id:
            raise SegregationOfDuties("The author of a version does not decide its training impact.")
        if v["status"] in ("effective", "superseded", "retired"):
            raise Conflict("The version is effective already; its training impact is decided before that.", code="version_locked")
        reason = self._text(data, "reason", "The reason", 10)
        before = db.one("get_version_impact", version_id=version_id)
        rec_id = before["id"] if before else uuid.uuid4()
        sig = self._sign(db, state, "training.version_impact", rec_id, before["row_version"] + 1 if before else 1, "approved",
                         {"document": v["number"], "version": v["version_no"], "change": v["change_summary"], "decision": data["decision"], "reason": reason}, reason, data, pending)
        if sig is None:
            return None
        db.set_reason(reason)
        db.scalar("save_version_impact", id=rec_id, version_id=version_id, decision=data["decision"], reason=reason, user_id=p.user_id, signature_id=sig["id"])
        db.set_reason(None)
        return {"id": rec_id, "decision": data["decision"]}

    # ---- the worker's round ----------------------------------------------------------------------------------------------------------------------------
    def assign_missing(self, db: Db) -> int:
        """Everything a programme asks for and nobody assigned: roles that started today, new people in a department,
        courses, and refreshers 30 days before they are due. Running it twice changes nothing."""
        today, made = dt.date.today(), 0
        for r in db.all("training_to_assign"):
            again = r["state"] != "missing"
            due = today + dt.timedelta(days=int(r["due_days"]))
            if r["state"] == "done":
                due = r["valid_until"]
            if r["kind"] == "course":
                out = db.scalar("create_enrolment", user_id=r["user_id"], course_id=r["course_id"], curriculum_id=r["curriculum_id"], source="refresher" if again else "curriculum", source_ref=None, due_date=due)
            elif again:
                out = db.scalar("create_sourced_assignment", user_id=r["user_id"], document_id=r["document_id"], version_id=r["version_id"], curriculum_id=r["curriculum_id"], source="refresher", source_ref=None, due_date=due)
            else:
                out = db.scalar("create_assignment", user_id=r["user_id"], document_id=r["document_id"], version_id=r["version_id"], curriculum_id=r["curriculum_id"], source="curriculum", due_date=due)
            made += out is not None
        return made

    def sync(self, db: Db) -> dict[str, int]:
        """Once an hour for each company, by the worker."""
        if not db.scalar("module_enabled", code=self.MODULE) or db.scalar("training_sync_due") is None:
            return {"assigned": 0, "cancelled": 0}
        db.set_reason("The document was retired")
        cancelled = len(db.all("cancel_retired_training"))
        db.set_reason(None)
        made = self.assign_missing(db)
        for v in db.all("released_ahead"):  # trained before the day it becomes effective
            for h in db.all("holders_for_document", document_id=v["document_id"], version_id=v["id"]):
                made += db.scalar("create_assignment", user_id=h["user_id"], document_id=v["document_id"], version_id=v["id"], curriculum_id=h["curriculum_id"], source="curriculum", due_date=v["effective_from"]) is not None
        db.scalar("report_training_overdue", count=db.scalar("training_overdue_count"))
        return {"assigned": made, "cancelled": cancelled}
