"""Import and migration tools (Data analytics module): loading records from an earlier system with their
original dates (db/sql/0026_migration.sql).

  1. Prepare: a CSV file of one record type. Its header names the target fields; reference fields hold what a
     person recognises (a user name, a department code, an asset number, an MBR code, a deviation number),
     resolved here to the records of this company. Rows that cannot be resolved are kept as rejected with
     the reason; the rest are kept with the load, unchanged, with their SHA-256.
  2. Rehearse: the database loads the rows, checks every foreign key, compares each loaded field with the
     source and the checksums of both, counts the records before and after, then undoes the load and keeps
     the report. A load can be rehearsed as often as needed.
  3. Approve: QA, not the person who prepared it, approves a rehearsal that reconciled, with a signature.
  4. Load: the same rows, the same checks; one audit event per record names the load. A load that does not
     reconcile is undone. The same file is never loaded twice.
The labelled demo history of a demo company (app/demo/history.py) goes through the same loader.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
from typing import Any

from app.db.base import Db
from app.domain.errors import Conflict, Invalid, SegregationOfDuties
from app.domain.policy import Principal, require

from .common import log, require_module
from .records_base import RecordsBase

MAX_ROWS = 50000
NEVER = {"id", "tenant_id", "row_version", "updated_at", "signature_id", "approve_signature", "release_signature", "clearance_signature",
         "approval_signature", "close_signature", "evidence_file_id", "follow_up_id"}
# Reference fields: the CSV column, what it holds, and the field it fills.
REFS: dict[str, dict[str, tuple[str, str]]] = {
    "suppliers": {"proposed_by": ("user", "proposed_by"), "approved_by": ("user", "approved_by")},
    "deviations": {"reported_by": ("user", "reported_by"), "triaged_by": ("user", "triaged_by"), "investigator": ("user", "investigator_id"),
                   "closed_by": ("user", "closed_by"), "department": ("department", "department_id")},
    "capas": {"owner": ("user", "owner_id"), "created_by": ("user", "created_by"), "verified_by": ("user", "verified_by"),
              "deviation": ("deviation", "deviation_id")},
    "changes": {"proposed_by": ("user", "proposed_by"), "assessed_by": ("user", "assessed_by"), "approved_by": ("user", "approved_by"),
                "closed_by": ("user", "closed_by"), "department": ("department", "department_id")},
    "mbrs": {"author": ("user", "author_id"), "approved_by": ("user", "approved_by")},
    "batches": {"mbr": ("mbr", "mbr_id"), "created_by": ("user", "created_by"), "completed_by": ("user", "completed_by"),
                "released_by": ("user", "released_by")},
    "assets": {"created_by": ("user", "created_by"), "department": ("department", "department_id")},
    "work_orders": {"asset": ("asset", "asset_id"), "requested_by": ("user", "requested_by"), "performed_by": ("user", "performed_by"),
                    "verified_by": ("user", "verified_by"), "assigned_to": ("user", "assigned_to")},
    "calibrations": {"asset": ("asset", "asset_id"), "performed_by": ("user", "performed_by"), "reviewed_by": ("user", "reviewed_by")},
}
ARRAYS = {"batches": {"deviations"}, "deviations": {"batches"}}
JSONS = {"mbrs": {"steps"}, "calibrations": {"points"}}
LOOKUPS = {"user": "migration_user", "department": "migration_department", "deviation": "migration_deviation", "mbr": "migration_mbr",
           "asset": "migration_asset"}


class MigrationService(RecordsBase):
    MODULE = "analytics"
    READ = "analytics.read"
    KINDS = {"runs": ("migration.run", "get_migration_run", "list_migration_runs", "migration.run", "")}
    CREATE_PERMISSION = {"runs": "migration.run"}

    def setup(self) -> None:
        self._creators = {"runs": self._create}
        self._actions = {("runs", "rehearse"): self._rehearse, ("runs", "approve"): self._approve, ("runs", "load"): self._load,
                         ("runs", "cancel"): self._cancel}

    def targets(self, db: Db) -> list[dict]:
        return db.all("migration_targets")

    def describe(self, db: Db, p: Principal) -> list[dict]:
        """Each record type that can be loaded: the fields a file can carry and the reference columns."""
        require_module(db, self.MODULE)
        require(p, "migration.run")
        out = []
        for t in self.targets(db):
            cols = [c["column_name"] for c in db.all("migration_columns", kind=t["kind"]) if c["column_name"] not in NEVER]
            refs = REFS.get(t["kind"], {})
            filled = {field for _, field in refs.values()}
            out.append({**t, "fields": [c for c in cols if c not in filled],
                        "references": [{"column": k, "holds": what, "fills": field} for k, (what, field) in refs.items()]})
        return out

    def children(self, db: Db, kind: str, rec: dict) -> dict[str, list]:
        return {"rejected": list(rec["rejected"]), "preview": list(rec["rows"])[:20]}

    # ---- mapping a CSV file to target rows ---------------------------------------------------------------
    def map_rows(self, db: Db, kind: str, records: list[dict[str, str]]) -> tuple[list[dict], list[dict]]:
        columns = {r["column_name"]: r["data_type"] for r in db.all("migration_columns", kind=kind)}
        refs = REFS.get(kind, {})
        rows, rejected = [], []
        cache: dict[tuple[str, str], Any] = {}
        for line, rec in enumerate(records, start=2):
            out: dict[str, Any] = {}
            problems = []
            for key, raw in rec.items():
                name = (key or "").strip().lower()
                value = (raw or "").strip()
                if not name or value == "":
                    continue
                if name in refs:
                    what, field = refs[name]
                    if (what, value) not in cache:
                        cache[(what, value)] = db.scalar(LOOKUPS[what], value=value)
                    found = cache[(what, value)]
                    if found is None:
                        problems.append(f"No {what} '{value}' in this company.")
                    else:
                        out[field] = str(found)
                elif name in ARRAYS.get(kind, set()):
                    out[name] = [v.strip() for v in value.split(";") if v.strip()]
                elif name in JSONS.get(kind, set()):
                    try:
                        out[name] = json.loads(value)
                    except ValueError:
                        problems.append(f"{name} is not valid JSON.")
                else:
                    out[name] = value
            if problems:
                rejected.append({"line": line, "reason": " ".join(problems), "row": rec})
            else:
                rows.append(out)
        unknown = {k for r in records[:1] for k in r if (k or "").strip().lower() not in columns and (k or "").strip().lower() not in refs}
        if unknown:
            raise Invalid(f"These columns are not fields of this record type: {', '.join(sorted(unknown))}.", code="bad_header",
                          details={"fields": {"content": "Header."}})
        never = {k for r in records[:1] for k in r if (k or "").strip().lower() in NEVER}
        if never:
            raise Invalid(f"These fields are set by the system, not loaded: {', '.join(sorted(never))}.", code="bad_header")
        return rows, rejected

    def _create(self, db: Db, p: Principal, data: dict) -> dict:
        kind = data["kind"]
        target = next((t for t in self.targets(db) if t["kind"] == kind), None)
        if target is None:
            raise self._bad("kind", "Choose a record type that can be loaded.")
        if not db.scalar("module_enabled", code=target["module_code"]):
            raise Conflict(f"These records go into the {target['module_code']} module, which is off.", code="module_off")
        content: str = data["content"]
        sha = hashlib.sha256(content.encode("utf-8")).hexdigest()
        done = db.scalar("migration_loaded_already", kind=kind, file_sha256=sha)
        if done:
            raise Conflict(f"This file was loaded already as {done}.", code="already_loaded")
        records = list(csv.DictReader(io.StringIO(content.lstrip("\ufeff"))))
        if not records:
            raise self._bad("content", "The file has a header and at least one row.")
        if len(records) > MAX_ROWS:
            raise self._bad("content", f"A load has at most {MAX_ROWS} rows.")
        rows, rejected = self.map_rows(db, kind, records)
        if not rows:
            raise Invalid("No row could be read: see the reasons.", code="nothing_to_load", details={"rejected": rejected[:20]})
        return insert_run(db, p.user_id, kind=kind, source=data["source_system"].strip(), file_name=data["file_name"], sha=sha, rows=rows,
                          rejected=rejected, demo=False)

    # ---- steps --------------------------------------------------------------------------------------
    @staticmethod
    def _run_loader(db: Db, rec: dict, live: bool) -> dict:
        return run_loader(db, rec, live)

    def _rehearse(self, db, state, rec, data, pending):
        require(state.principal, "migration.run")
        self._version(rec, data)
        report = self._run_loader(db, rec, False)
        return {"report": report}

    def _approve(self, db, state, rec, data, pending):
        p = state.principal
        require(p, "migration.approve")
        if rec["created_by"] == p.user_id:
            raise SegregationOfDuties("QA approves the load, not the person who prepared it.")
        if rec["status"] != "rehearsed":
            raise Conflict("Approve a load after a rehearsal that reconciled.", code="not_rehearsed")
        sig = self._sign(db, state, "migration.run", rec["id"], rec["row_version"], "approved",
                         {"number": rec["number"], "rows_sha256": rec["rows_sha256"], "rehearsal": rec["rehearsal"]}, None, data, pending)
        if sig is None:
            return None
        return self._step(db, "approve_migration_run", f"{rec['number']} approved for loading", record_id=rec["id"], user_id=p.user_id,
                          signature_id=sig["id"], row_version=self._version(rec, data))

    def _load(self, db, state, rec, data, pending):
        require(state.principal, "migration.run")
        self._version(rec, data)
        if rec["status"] != "approved":
            raise Conflict("A live load runs after QA has approved a rehearsal that reconciled.", code="not_approved")
        report = self._run_loader(db, rec, True)
        if not report.get("reconciled"):
            raise Conflict("The load did not reconcile and was undone: see the report.", code="not_reconciled", details={"report": report})
        log(db, "MIGRATION_LOADED", table="migration.run", record=rec["id"], details={"number": rec["number"], "rows": report["loaded"]})
        return {"report": report}

    def _cancel(self, db, state, rec, data, pending):
        require(state.principal, "migration.run")
        reason = self._text(data, "reason", "The reason", 5)
        return self._step(db, "cancel_migration_run", f"{rec['number']} cancelled: {reason}", record_id=rec["id"], reason=reason,
                          row_version=self._version(rec, data))



def insert_run(db: Db, user_id: Any, *, kind: str, source: str, file_name: str, sha: str, rows: list[dict],
               rejected: list[dict], demo: bool) -> dict:
    db.set_reason(f"{kind} prepared for loading from {source}")
    out = db.must("create_migration_run", kind=kind, source_system=source, file_name=file_name, file_sha256=sha,
                  rows=json.dumps(rows, default=str), rejected=json.dumps(rejected, default=str), demo=demo, user_id=user_id)
    db.set_reason(None)
    return out


def run_loader(db: Db, rec: dict, live: bool) -> dict:
    db.set_reason(f"{rec['number']} {'loaded' if live else 'rehearsed'}")
    report = db.scalar("migration_load", record_id=rec["id"], live=live)
    db.set_reason(None)
    return report if isinstance(report, dict) else json.loads(report)


def load_demo(db: Db, user_id: Any, kind: str, rows: list[dict]) -> dict:
    """Loads labelled demo history into a demo company through the same loader (the database refuses it for
    any other company)."""
    text = json.dumps(rows, default=str, sort_keys=True)
    run = insert_run(db, user_id, kind=kind, source="Demo history", file_name=f"demo-{kind}.json",
                     sha=hashlib.sha256(text.encode()).hexdigest(), rows=rows, rejected=[], demo=True)
    report = run_loader(db, db.must("get_migration_run", record_id=run["id"]), True)
    if not report.get("reconciled"):
        raise Conflict(f"The demo {kind} did not reconcile.", code="not_reconciled", details={"report": report})
    return report
