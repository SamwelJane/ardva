"""Qualifications (gowning, hygiene and similar), the visitor log, and checks
that training was effective in practice."""

from __future__ import annotations

import datetime as dt
import json
import re
import uuid

from app.db.base import Db
from app.domain.errors import Conflict, Invalid, NotFound, SegregationOfDuties, StaleVersion
from app.domain.policy import Principal, can, require

from .admin import SignatureService
from .auth import AuthService
from .common import AuthState, Pending, need_reason, require_module
from .training import TrainingService, require_training_read, training_scope

MODULE = "training"

# The visitor health declaration. A 'yes' to any keeps the visitor out of GMP and clean areas.
HEALTH_QUESTIONS = {
    "fever": "Do you have a fever, or have you had one in the last 48 hours?",
    "stomach": "Have you had diarrhoea or vomiting in the last 48 hours?",
    "skin": "Do you have an open wound, rash or skin infection on uncovered skin?",
    "respiratory": "Do you have a cough, a cold or another respiratory infection?",
    "contact": "Have you been in contact with an infectious disease in the last 14 days?",
}
AREAS = {"office": "Offices only", "non_gmp": "Non-GMP areas (canteen, workshop)", "gmp": "GMP areas (production, "
         "warehouse, laboratory)", "clean": "Clean rooms (graded areas)"}


def _add_months(day: dt.date, months: int) -> dt.date:
    year, month = divmod(day.month - 1 + months, 12)
    year += day.year
    month += 1
    last = [31, 29 if year % 4 == 0 and (year % 100 or year % 400 == 0) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    return dt.date(year, month, min(day.day, last[month - 1]))


class PersonnelService:
    def __init__(self, auth: AuthService, signatures: SignatureService) -> None:
        self.auth = auth
        self.signatures = signatures

    def directory(self, db: Db, p: Principal) -> list[dict]:
        """Names of active people, to choose a person to assess, a visitor's host,
        an investigator, a CAPA owner, the owner of an asset, or who makes a
        batch or tests a sample. Part of the foundation: no module needed."""
        if not any(can(p, x) for x in ("training.read", "training.qualify", "visitors.manage", "deviation.triage",
                                       "capa.manage", "users.read", "asset.manage", "plan.manage", "sample.assign")):
            require(p, "training.read")
        return db.all("people_directory")

    # ---- qualifications ---------------------------------------------------------------
    def qualification_types(self, db: Db, p: Principal) -> list[dict]:
        require_module(db, MODULE)
        return db.all("list_qualification_types")

    def create_type(self, db: Db, p: Principal, *, code: str, name: str, description: str, valid_months: int,
                    document_id: uuid.UUID | None) -> uuid.UUID:
        require_module(db, MODULE)
        require(p, "training.manage")
        code = code.strip().upper()
        if not re.fullmatch(r"[A-Z0-9][A-Z0-9-]{1,29}", code):
            raise Invalid("The code is 2 to 30 capital letters, digits or hyphens.", code="bad_code")
        return db.scalar("create_qualification_type", code=code, name=name.strip(), description=description.strip(),
                         valid_months=valid_months, document_id=document_id)

    def grant(self, db: Db, state: AuthState, *, user_id: uuid.UUID, type_id: uuid.UUID, evidence: str,
              password: str, code: str | None, pending: Pending) -> dict | None:
        """The assessor observed the person (for example gowning with settle plates
        or glove prints) and signs the qualification. Requalifying replaces the
        active record; the old one stays as superseded."""
        require_module(db, MODULE)
        p = state.principal
        require(p, "training.qualify")
        if user_id == p.user_id:
            raise SegregationOfDuties("An assessor cannot qualify themselves.")
        t = db.one("get_qualification_type", type_id=type_id)
        if t is None or not t["active"]:
            raise NotFound("The qualification type was not found.")
        evidence = need_reason(evidence)
        method = self.auth.check_signature(db, state, password, code, pending)
        if method is None:
            return None
        valid_until = _add_months(dt.date.today(), int(t["valid_months"]))
        qualification_id = uuid.uuid4()
        content = {"record": "training.qualification", "person": str(user_id), "type": t["code"],
                   "evidence": evidence, "valid_until": valid_until}
        signature = self.signatures.sign(db, state, record_table="training.qualification",
                                         record_id=str(qualification_id), record_version=1, meaning="qualified",
                                         content=content, reason=evidence, auth_method=method)
        db.set_reason(f"Requalified: {t['code']}")
        db.all("supersede_qualification", user_id=user_id, type_id=type_id)
        db.set_reason(None)
        row = db.must("grant_qualification", qualification_id=qualification_id, user_id=user_id, type_id=type_id, valid_until=valid_until,
                      assessor_id=p.user_id, signature_id=signature["id"], evidence=evidence)
        return {"id": row["id"], "valid_until": row["valid_until"], "signature": signature}

    def revoke(self, db: Db, p: Principal, qualification_id: uuid.UUID, *, row_version: int, reason: str) -> None:
        require_module(db, MODULE)
        require(p, "training.qualify")
        reason = need_reason(reason)
        db.set_reason(reason)
        if db.scalar("revoke_qualification", qualification_id=qualification_id, row_version=row_version,
                     reason=reason) is None:
            raise StaleVersion("The qualification is not active or was changed. Reload it.")

    def qualifications(self, db: Db, p: Principal, *, user_id: uuid.UUID | None = None,
                       current_only: bool = True) -> list[dict]:
        require_module(db, MODULE)
        if user_id is None:
            require_training_read(p)
        elif not TrainingService.may_see(db, p, user_id):
            require(p, "training.read")
        return db.all("list_qualifications", user_id=user_id, current_only=current_only, departments=training_scope(p), viewer_id=p.user_id)

    def is_qualified(self, db: Db, user_id: uuid.UUID, type_code: str) -> bool:
        """For other modules: may this person do work that needs the qualification today?"""
        return any(q["code"] == type_code and not q["expired"]
                   for q in db.all("list_qualifications", user_id=user_id, current_only=True, departments=None, viewer_id=user_id))

    # ---- visitors ----------------------------------------------------------------------
    def sign_in_visitor(self, db: Db, p: Principal, *, visitor_name: str, organisation: str, purpose: str,
                        host_id: uuid.UUID, areas: str, badge_no: str | None, health_answers: dict[str, bool],
                        briefing_given: bool) -> dict:
        require_module(db, MODULE)
        require(p, "visitors.manage")
        if areas not in AREAS:
            raise Invalid("Choose the areas the visitor will enter.", code="bad_areas")
        missing = [k for k in HEALTH_QUESTIONS if not isinstance(health_answers.get(k), bool)]
        if missing:
            raise Invalid("Answer every health question.", code="health_incomplete", details={"fields": missing})
        health_ok = not any(health_answers[k] for k in HEALTH_QUESTIONS)
        if areas in ("gmp", "clean") and not health_ok:
            raise Invalid("A visitor who answered yes to a health question may not enter GMP or clean areas. "
                          "Choose offices or non-GMP areas, or refer the visitor to the host.", code="health_refused")
        if areas in ("gmp", "clean") and not briefing_given:
            raise Invalid("Give the hygiene and gowning briefing before the visitor enters GMP or clean areas.",
                          code="briefing_needed")
        return db.must("start_visit", visitor_name=visitor_name.strip(), organisation=organisation.strip(),
                       purpose=purpose.strip(), host_id=host_id, areas=areas, badge_no=(badge_no or "").strip() or None,
                       health_answers=json.dumps({k: health_answers[k] for k in HEALTH_QUESTIONS}),
                       health_ok=health_ok, briefing_given=briefing_given, signed_in_by=p.user_id)

    def sign_out_visitor(self, db: Db, p: Principal, visit_id: uuid.UUID) -> dict:
        require_module(db, MODULE)
        require(p, "visitors.manage")
        db.set_reason("Visitor left the site")
        out = db.one("end_visit", visit_id=visit_id, signed_out_by=p.user_id)
        db.set_reason(None)
        if out is None:
            raise Conflict("The visitor has already been signed out, or was not found.", code="not_on_site")
        return out

    def visits(self, db: Db, p: Principal, *, on_site: bool, date_from: dt.date | None = None,
               date_to: dt.date | None = None) -> list[dict]:
        require_module(db, MODULE)
        if not (can(p, "visitors.manage") or can(p, "training.read")):
            require(p, "visitors.manage")
        today = dt.date.today()
        return db.all("list_visits", on_site=on_site, date_from=date_from or today, date_to=date_to or today)

    # ---- effectiveness of training ---------------------------------------------------------
    def schedule_check(self, db: Db, assignment: dict) -> None:
        """Called when training is completed: a curriculum with effectiveness days
        gets a check that many days later. A course carries its own days and criteria."""
        if assignment.get("course_id"):
            days = assignment.get("effectiveness_days")
            if not days and assignment.get("curriculum_id"):
                days = db.scalar("curriculum_effectiveness", curriculum_id=assignment["curriculum_id"])
            if days:
                db.scalar("create_course_effectiveness", enrolment_id=assignment["id"], user_id=assignment["user_id"],
                          due_date=dt.date.today() + dt.timedelta(days=int(days)), criteria=assignment.get("effectiveness_criteria"))
            return
        if not assignment.get("curriculum_id"):
            return
        days = db.scalar("curriculum_effectiveness", curriculum_id=assignment["curriculum_id"])
        if days:
            db.scalar("create_effectiveness_check", assignment_id=assignment["id"], user_id=assignment["user_id"],
                      due_date=dt.date.today() + dt.timedelta(days=int(days)))

    def checks(self, db: Db, p: Principal, *, pending_only: bool = True) -> list[dict]:
        require_module(db, MODULE)
        return db.all("list_effectiveness_checks", pending_only=pending_only, departments=require_training_read(p), viewer_id=p.user_id)

    def record_check(self, db: Db, state: AuthState, check_id: uuid.UUID, *, effective: bool, observation: str,
                     row_version: int, password: str, code: str | None, pending: Pending) -> dict | None:
        """The supervisor records what they observed. Not effective: the person is
        retrained on the same version, due in 14 days."""
        require_module(db, MODULE)
        p = state.principal
        c = db.one("get_effectiveness_check", check_id=check_id)
        if c is None:
            require(p, "training.effect")
            raise NotFound("The check was not found.")
        require(p, "training.effect", c["department_id"])
        if c["user_id"] == p.user_id:
            raise SegregationOfDuties("Nobody checks the effectiveness of their own training.")
        if c["status"] != "pending" or c["row_version"] != row_version:
            raise StaleVersion("The check is done already or was changed. Reload it.")
        observation = need_reason(observation)
        method = self.auth.check_signature(db, state, password, code, pending)
        if method is None:
            return None
        content = {"record": "training.effectiveness_check", "assignment": str(c["assignment_id"] or c["enrolment_id"]),
                   "document": c["number"], "version": c["version_no"], "effective": effective, "observation": observation}
        signature = self.signatures.sign(db, state, record_table="training.effectiveness_check", record_id=str(check_id),
                                         record_version=row_version, meaning="verified", content=content,
                                         reason=observation, auth_method=method)
        retraining = again = None
        if not effective and c["course_code"]:
            course = db.one("course_by_code", code=c["course_code"])
            if course is not None:  # retired meanwhile: the finding stands, and a training need can be raised
                again = db.scalar("create_enrolment", user_id=c["user_id"], course_id=course["id"], curriculum_id=None, source="retraining",
                                  source_ref=None, due_date=dt.date.today() + dt.timedelta(days=14))
        elif not effective:
            retraining = db.scalar("create_retraining", user_id=c["user_id"], document_id=c["document_id"],
                                   version_id=c["version_id"], due_date=dt.date.today() + dt.timedelta(days=14))
        db.set_reason(f"Training effectiveness checked: {'effective' if effective else 'not effective'}")
        db.scalar("record_effectiveness", check_id=check_id, status="effective" if effective else "not_effective",
                  checked_by=p.user_id, observation=observation, signature_id=signature["id"],
                  retraining_id=retraining, retraining_enrolment_id=again, row_version=row_version)
        db.set_reason(None)
        return {"status": "effective" if effective else "not_effective", "retraining_id": retraining, "retraining_enrolment_id": again}
