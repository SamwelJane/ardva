"""Training and personnel (first part): curricula link roles to documents;
an effective version assigns training to every holder; the trainee reads the
version, passes its assessment if it has one, and signs 'read and understood'."""

from __future__ import annotations

import datetime as dt
import json
import re
import uuid

from app.db.base import Db
from app.domain.errors import Conflict, Forbidden, Invalid, NotFound, StaleVersion
from app.domain.policy import Principal, can, departments_for, require

from .admin import SignatureService
from .auth import AuthService
from .common import AuthState, Pending, need_reason, require_module

MODULE = "training"
PASS_MARK = 80.0


def training_scope(p: Principal) -> list[uuid.UUID] | None:
    """The departments whose training records this person may read: None means all, an empty list none
    (they still see themselves and, as a supervisor, their own reports)."""
    scope = departments_for(p, "training.read")
    return None if scope is None else sorted(scope)


def require_training_read(p: Principal) -> list[uuid.UUID] | None:
    """Like require(p, "training.read"), also for a permission limited to departments. Returns the scope."""
    scope = training_scope(p)
    if scope is not None and not scope:
        raise Forbidden("You do not have permission to see the training of others.", details={"permission": "training.read"})
    return scope


class TrainingService:
    def __init__(self, auth: AuthService, signatures: SignatureService) -> None:
        self.auth = auth
        self.signatures = signatures
        # Called with (db, assignment) after training is completed (effectiveness checks).
        self.on_completed: list = []

    @staticmethod
    def enabled(db: Db) -> bool:
        return bool(db.scalar("module_enabled", code=MODULE))

    # ---- curricula ----------------------------------------------------------
    def curricula(self, db: Db, p: Principal) -> list[dict]:
        require_module(db, MODULE)
        if not can(p, "training.manage"):
            require_training_read(p)
        return db.all("list_curricula")

    def create_curriculum(self, db: Db, p: Principal, *, code: str, name: str, description: str, due_days: int,
                          effectiveness_days: int | None = None) -> dict:
        require_module(db, MODULE)
        require(p, "training.manage")
        code = code.strip().upper()
        if not re.fullmatch(r"[A-Z0-9][A-Z0-9-]{1,29}", code):
            raise Invalid("The curriculum code is 2 to 30 capital letters, digits or hyphens.", code="bad_code")
        return db.must("create_curriculum", code=code, name=name.strip(), description=description.strip(),
                       due_days=due_days, effectiveness_days=effectiveness_days)

    def add_role(self, db: Db, p: Principal, curriculum_id: uuid.UUID, role_id: uuid.UUID) -> int:
        require_module(db, MODULE)
        require(p, "training.manage")
        db.scalar("add_curriculum_role", curriculum_id=curriculum_id, role_id=role_id)
        return self._sync_curriculum(db, curriculum_id)

    def add_document(self, db: Db, p: Principal, curriculum_id: uuid.UUID, document_id: uuid.UUID) -> int:
        require_module(db, MODULE)
        require(p, "training.manage")
        db.scalar("add_curriculum_document", curriculum_id=curriculum_id, document_id=document_id)
        return self._sync_curriculum(db, curriculum_id)

    def remove_link(self, db: Db, p: Principal, link_id: uuid.UUID, *, kind: str, reason: str) -> None:
        require_module(db, MODULE)
        require(p, "training.manage")
        db.set_reason(need_reason(reason))
        query = "end_curriculum_role" if kind == "role" else "end_curriculum_document"
        if db.scalar(query, link_id=link_id) is None:
            raise NotFound("The link was not found or has already ended.")

    def _sync_curriculum(self, db: Db, curriculum_id: uuid.UUID) -> int:
        """Assigns the effective versions of the curriculum's documents to its role holders."""
        created = 0
        for c in db.all("list_curricula"):
            if c["id"] != curriculum_id:
                continue
            for doc in c["documents"]:
                v = db.one("effective_version_of", document_id=doc["document_id"])
                if v is not None:
                    created += self.assign_version(db, v["id"])
        return created

    # ---- assignments ----------------------------------------------------------
    def assign_version(self, db: Db, version_id: uuid.UUID) -> int:
        """Called when a version becomes effective (and when curricula change):
        everybody who follows a curriculum with the document is assigned the version,
        except people whose training on an older version still counts because the training
        impact of the change was decided as "no retraining"; open training on older versions
        is cancelled, and training that was given by hand moves to this version."""
        v = db.must("get_version", version_id=version_id)
        db.set_reason(f"Superseded by version {v['version_no']}")
        moved = db.all("cancel_older_assignments", document_id=v["document_id"], version_id=version_id,
                       reason=f"Superseded by version {v['version_no']}")
        db.set_reason(None)
        created = 0
        for m in moved:
            due = max(m["due_date"], dt.date.today() + dt.timedelta(days=7))
            if m["source"] == "manual":
                made = db.scalar("create_assignment", user_id=m["user_id"], document_id=v["document_id"], version_id=version_id,
                                 curriculum_id=None, source="manual", due_date=due)
            elif m["source"] in ("retraining", "need"):
                made = db.scalar("create_sourced_assignment", user_id=m["user_id"], document_id=v["document_id"], version_id=version_id,
                                 curriculum_id=None, source=m["source"], source_ref=m["source_ref"], due_date=due)
            else:
                made = None
            created += made is not None
        for h in db.all("holders_for_document", document_id=v["document_id"], version_id=version_id):
            if db.scalar("create_assignment", user_id=h["user_id"], document_id=v["document_id"], version_id=version_id,
                         curriculum_id=h["curriculum_id"], source="curriculum",
                         due_date=dt.date.today() + dt.timedelta(days=int(h["due_days"]))):
                created += 1
        return created

    def on_version_effective(self, db: Db, version_id: uuid.UUID) -> None:
        if self.enabled(db):
            self.assign_version(db, version_id)

    def sync_user(self, db: Db, user_id: uuid.UUID) -> int:
        """Called after a role is added to a person. Courses, refreshers, and roles that start later: the worker (sync)."""
        if not self.enabled(db):
            return 0
        created = 0
        for row in db.all("effective_versions_for_user", user_id=user_id):
            if db.scalar("create_assignment", user_id=user_id, document_id=row["document_id"],
                         version_id=row["version_id"], curriculum_id=row["curriculum_id"], source="curriculum",
                         due_date=dt.date.today() + dt.timedelta(days=int(row["due_days"]))):
                created += 1
        return created

    def assign_manual(self, db: Db, p: Principal, *, user_id: uuid.UUID, document_id: uuid.UUID,
                      due_date: dt.date) -> uuid.UUID:
        require_module(db, MODULE)
        require(p, "training.manage")
        v = db.one("effective_version_of", document_id=document_id)
        if v is None:
            raise Conflict("The document has no effective version to train on.", code="not_effective")
        if due_date < dt.date.today():
            raise Invalid("The due date cannot be in the past.", code="bad_date")
        made = db.scalar("create_assignment", user_id=user_id, document_id=document_id, version_id=v["id"],
                         curriculum_id=None, source="manual", due_date=due_date)
        if made is None:
            raise Conflict("This person already has this training.", code="already_assigned")
        return made

    def cancel(self, db: Db, p: Principal, assignment_id: uuid.UUID, *, row_version: int, reason: str) -> None:
        require_module(db, MODULE)
        require(p, "training.manage")
        reason = need_reason(reason)
        db.set_reason(reason)
        if db.scalar("cancel_assignment", assignment_id=assignment_id, row_version=row_version, reason=reason) is None:
            raise StaleVersion("The training is not open any more, or was changed. Reload it.")

    # ---- the trainee ------------------------------------------------------------
    def mine(self, db: Db, p: Principal, *, include_done: bool = False) -> list[dict]:
        require_module(db, MODULE)
        return db.all("my_assignments", user_id=p.user_id, include_done=include_done)

    def open(self, db: Db, p: Principal, assignment_id: uuid.UUID) -> dict:
        require_module(db, MODULE)
        a = db.one("get_training_assignment", assignment_id=assignment_id)
        if a is None or (a["user_id"] != p.user_id and not can(p, "training.read") and not self.may_see(db, p, a["user_id"])):
            raise NotFound("The training was not found.")
        questions = [{"id": q["id"], "text": q["text"], "options": q["options"]}
                     for q in db.all("questions_for_version", version_id=a["version_id"])]
        return {"assignment": a, "questions": questions, "pass_mark": PASS_MARK}

    def complete(self, db: Db, state: AuthState, assignment_id: uuid.UUID, *, row_version: int,
                 answers: dict[str, int], password: str, code: str | None, pending: Pending) -> dict | None:
        """Scores the assessment (every attempt is kept), then takes the
        read-and-understood signature. A failed attempt or a wrong password
        completes nothing."""
        require_module(db, MODULE)
        p = state.principal
        a = db.one("get_training_assignment", assignment_id=assignment_id)
        if a is None or a["user_id"] != p.user_id:
            raise NotFound("The training was not found.")
        if a["status"] != "assigned" or a["row_version"] != row_version:
            raise StaleVersion("This training is not open any more, or was changed. Reload it.")
        questions = db.all("questions_for_version", version_id=a["version_id"])
        score = None
        if questions:
            given = {str(k): v for k, v in (answers or {}).items()}
            right = sum(1 for q in questions if given.get(str(q["id"])) == q["correct"])
            score = round(100.0 * right / len(questions), 2)
            passed = score >= PASS_MARK
            db.scalar("add_attempt", assignment_id=assignment_id, user_id=p.user_id,
                      answers=json.dumps(given), score=score, pass_mark=PASS_MARK, passed=passed)
            if not passed:
                pending.fail(Invalid(f"You scored {score:g}%. {PASS_MARK:g}% is needed. Read the document again and retry.",
                                     code="assessment_failed", details={"score": score, "pass_mark": PASS_MARK}))
                return None
        method = self.auth.check_signature(db, state, password, code, pending)
        if method is None:
            return None
        content = {"record": "training.assignment", "document": a["number"], "version": a["version_no"],
                   "title": a["title"], "body": a["body"], "file_sha256": a["file_sha256"], "score": score}
        signature = self.signatures.sign(db, state, record_table="training.assignment", record_id=str(assignment_id),
                                         record_version=row_version, meaning="trained", content=content,
                                         reason=None, auth_method=method)
        db.set_reason(f"Training on {a['number']} version {a['version_no']} completed")
        done = db.scalar("complete_assignment", assignment_id=assignment_id, signature_id=signature["id"], score=score,
                         row_version=row_version)
        db.set_reason(None)
        for hook in self.on_completed:
            hook(db, a)
        return {"completed_at": done, "score": score, "signature": signature}

    # ---- assessments and the matrix ---------------------------------------------
    def add_question(self, db: Db, p: Principal, version_id: uuid.UUID, *, text: str, options: list[str],
                     correct: int) -> uuid.UUID:
        require_module(db, MODULE)
        require(p, "training.assess")
        clean = [o.strip() for o in options if o and o.strip()]
        if not 2 <= len(clean) <= 6 or len(set(clean)) != len(clean):
            raise Invalid("Give 2 to 6 different answers.", code="bad_question")
        if not 0 <= correct < len(clean):
            raise Invalid("Mark the right answer.", code="bad_question")
        n = db.scalar("next_question_sort", version_id=version_id)
        return db.scalar("add_question", version_id=version_id, sort=n, text=text.strip(), options=json.dumps(clean),
                         correct=correct)

    def questions(self, db: Db, p: Principal, version_id: uuid.UUID) -> list[dict]:
        require_module(db, MODULE)
        require(p, "training.assess")
        return db.all("questions_for_version", version_id=version_id)

    def retire_question(self, db: Db, p: Principal, question_id: uuid.UUID, *, reason: str) -> None:
        require_module(db, MODULE)
        require(p, "training.assess")
        db.set_reason(need_reason(reason))
        if db.scalar("retire_question", question_id=question_id) is None:
            raise NotFound("The question was not found.")

    def matrix(self, db: Db, p: Principal) -> list[dict]:
        require_module(db, MODULE)
        return db.all("training_matrix", departments=require_training_read(p), viewer_id=p.user_id)

    @staticmethod
    def may_see(db: Db, p: Principal, user_id: uuid.UUID) -> bool:
        """Oneself, one's own reports, and the people of the departments the permission covers."""
        if user_id == p.user_id:
            return True
        who = db.one("training_person", user_id=user_id)
        return who is not None and (who["supervisor_id"] == p.user_id or can(p, "training.read", who["department_id"]))
