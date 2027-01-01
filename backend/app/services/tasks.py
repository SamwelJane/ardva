"""What is waiting for a person: one list across the modules switched on."""

from __future__ import annotations

from typing import Any

from app.db.base import Db
from app.domain.policy import Principal, can, departments_for
from app.services.quality import QualityService
from app.services.quality_records import QualityRecordsService


def departments_for_effect(p: Principal) -> list | None:
    scope = departments_for(p, "training.effect")
    return None if scope is None else sorted(scope)


class TaskService:
    def __init__(self, quality: QualityService | None = None, records: QualityRecordsService | None = None,
                 modules: list[Any] | None = None) -> None:
        self.quality = quality
        self.records = records
        self.modules = modules or []  # services with MODULE and tasks(db, p)

    def for_user(self, db: Db, p: Principal) -> dict:
        enabled = {m["code"] for m in db.all("enabled_modules")}
        out: dict = {"documents_to_sign": [], "drafts": [], "templates_to_approve": [], "entries_to_verify": [],
                     "copies_to_retrieve": [], "training": [], "pages_to_check": [], "pages_to_transcribe": []}
        if "documents" in enabled:
            if can(p, "docs.review") or can(p, "docs.approve") or can(p, "docs.release"):
                out["documents_to_sign"] = db.all("tasks_versions", user_id=p.user_id, can_review=can(p, "docs.review"),
                                                  can_approve=can(p, "docs.approve"), can_release=can(p, "docs.release"))
            if can(p, "docs.author"):
                out["drafts"] = db.all("tasks_drafts", user_id=p.user_id)
            if can(p, "logbook.approve"):
                out["templates_to_approve"] = db.all("tasks_templates", user_id=p.user_id)
            if can(p, "logbook.verify"):
                out["entries_to_verify"] = db.all("awaiting_verification", user_id=p.user_id)
            if can(p, "logbook.verify"):
                out["pages_to_check"] = db.all("pages_to_check", user_id=p.user_id)
            if can(p, "logbook.transcribe"):
                out["pages_to_transcribe"] = db.all("pages_to_transcribe", user_id=p.user_id)
            if can(p, "docs.copies"):
                out["copies_to_retrieve"] = db.all("tasks_copies")
        out["qualifications_expiring"] = []
        out["effectiveness_checks"] = []
        out["visitors_on_site"] = []
        if "training" in enabled:
            out["training"] = db.all("my_assignments", user_id=p.user_id, include_done=False)
            out["qualifications_expiring"] = [q for q in db.all("list_qualifications", user_id=p.user_id, current_only=True, departments=None, viewer_id=p.user_id)
                                              if q["expired"] or q["expiring"]]
            if departments_for_effect(p) != []:
                out["effectiveness_checks"] = [c for c in db.all("list_effectiveness_checks", pending_only=True, departments=departments_for_effect(p), viewer_id=p.user_id)
                                               if c["due"] and c["user_id"] != p.user_id]
            if can(p, "visitors.manage"):
                out["visitors_on_site"] = db.all("list_visits", on_site=True, date_from=None, date_to=None)
        if "quality" in enabled and self.quality is not None:
            out.update(self.quality.tasks(db, p))
        if "quality" in enabled and self.records is not None:
            out.update(self.records.tasks(db, p))
        out["configuration_to_sign"] = db.all("config_tasks") if can(p, "config.review") or can(p, "config.approve") else []
        for svc in self.modules:
            if svc.MODULE in enabled:
                out.update(svc.tasks(db, p))
        out["total"] = sum(len(v) for k, v in out.items() if isinstance(v, list))
        return out
