"""Where each KPI's figure comes from, read from the calculation itself so it cannot drift from it: the tables its
query reads, the database functions it calls, and a fingerprint that changes when the calculation changes."""

from __future__ import annotations

import hashlib
import json
import re
from functools import lru_cache

from app.db.queries import SQL

from .catalogue import CATALOGUE

_TABLE = re.compile(r"\b(?:FROM|JOIN)\s+([a-z]+)\.([a-z_]+)\b(?!\s*\()")
_FUNCTION = re.compile(r"\b(core|docs|eng|gov|lab|logbook|prod|quality|stock|training|val)\.([a-z_]+)\s*\(")
# the modes that also read the list of critical equipment, or the repair times
_ALSO = {"availability": ["kpi_critical_assets"], "mtbf": ["kpi_critical_assets"], "failure_rate": ["kpi_critical_assets"],
         "downtime_rate": ["kpi_critical_assets"], "inherent": ["kpi_critical_assets", "kpi_22"]}

SOURCES = {"quality": ("Quality records", "quality", "/modules/quality"), "prod": ("Batch records", "production", "/modules/production/batches"),
           "lab": ("Laboratory results", "production", "/modules/production/samples"), "eng": ("Equipment and monitoring", "engineering", "/modules/engineering/assets"),
           "stock": ("Stock and dispatches", "warehouse", "/modules/warehouse"), "training": ("Training records", "training", "/modules/training"),
           "gov": ("Systems, data integrity and AI records", "analytics", "/modules/analytics/systems"),
           "logbook": ("Logbooks", "documents", "/modules/documents/logbooks"),
           "val": ("Validation protocols", "analytics", "/modules/analytics/protocols"), "core": ("People and departments", "analytics", "/admin/people")}


def queries_of(kpi_id: str) -> list[str]:
    k = CATALOGUE[kpi_id]
    return [k.query, *_ALSO.get(k.mode or "", [])] if k.query else []


@lru_cache(maxsize=None)
def lineage(kpi_id: str) -> dict:
    text = "\n".join(SQL[q] for q in queries_of(kpi_id))
    tables = sorted({f"{s}.{t}" for s, t in _TABLE.findall(text) if s in SOURCES})
    functions = sorted({f"{s}.{f}" for s, f in _FUNCTION.findall(text)} - set(tables))
    return {"tables": tables, "functions": functions, "sources": sorted({x.split(".")[0] for x in tables + functions})}


@lru_cache(maxsize=None)
def fingerprint(kpi_id: str) -> str:
    k = CATALOGUE[kpi_id]
    parts = [k.calculation, k.unit, k.measured, k.mode, k.position, sorted(k.params.items()), [" ".join(SQL[q].split()) for q in queries_of(kpi_id)]]
    return hashlib.sha256(json.dumps(parts, ensure_ascii=False, default=str).encode()).hexdigest()
