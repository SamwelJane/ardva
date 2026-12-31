"""Performance at volume (opt-in: ARDVA_PERF=1; the CI nightly job runs it). A demo company is given a large
site's year through the migration loader (by default 3,600 deviations, 1,200 CAPA, 6,000 batches, 12,000 work
orders and 3,000 calibrations, about 26,000 audit events), then the screens and jobs that read the most are
timed: the ten dashboards, every KPI for a month, the monthly and annual reports, the longest lists and the
audit chain check. Results are written to perf-results.json and compared with the targets below.

Targets (to agree with the client in the performance test plan; P95 on the reference server, 4 vCPU, 16 GB):
  a dashboard 3 s; every KPI for a month 10 s; RPT-512 30 s; RPT-513 120 s; a list 1 s; the audit chain 60 s.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import random
import statistics
import time
import uuid
from pathlib import Path

import pytest

from app.demo.history import window
from app.kpi.catalogue import DASHBOARDS
from app.kpi.engine import KpiEngine
from app.services.analytics import AnalyticsService
from app.services.migration import load_demo
from app.services.reports import ReportService
from tests.pgutil import requires_pg
from tests.test_stream_c import world
from tests.test_training_library import person, switch_on

pytestmark = [requires_pg, pytest.mark.skipif(os.environ.get("ARDVA_PERF") != "1", reason="performance run: set ARDVA_PERF=1")]
SCALE = float(os.environ.get("ARDVA_PERF_SCALE", "1"))
TARGETS = {"dashboard": 3.0, "all_kpis": 10.0, "rpt_512": 30.0, "rpt_513": 120.0, "list": 1.0, "audit_chain": 60.0}
OUT = Path(os.environ.get("ARDVA_PERF_OUT", "perf-results.json"))


def rows_for(people, dep, tz, now, rnd):
    months = window(tz, now)
    cut = now - dt.timedelta(hours=1)

    def at(m, day, hour):
        return (m.bounds(tz)[0] + dt.timedelta(days=day - 1, hours=hour)).astimezone(dt.timezone.utc)

    asset_ids = [str(uuid.uuid4()) for _ in range(60)]
    mbr_ids = [str(uuid.uuid4()) for _ in range(8)]
    out = {"assets": [{"id": a, "number": f"EQ-P{i:03d}", "name": f"Equipment {i} (demo)", "kind": "instrument" if i % 3 else "equipment",
                       "location": "Plant", "department_id": dep, "gmp_critical": i % 4 != 0, "calibration_days": 90 if i % 3 else None,
                       "status": "active", "created_by": people[0]} for i, a in enumerate(asset_ids)],
           "mbrs": [{"id": m, "code": f"MBR-P{i}", "version": 1, "product": f"Product {i} (demo)", "batch_size": 100000, "unit": "tablets",
                     "status": "approved", "author_id": people[0], "approved_by": people[1 % len(people)], "approved_at": at(months[0], 1, 8),
                     "steps": [{"seq": 1, "title": "Make (demo)", "instruction": "Make", "fields": []}]} for i, m in enumerate(mbr_ids)],
           "deviations": [], "capas": [], "batches": [], "work_orders": [], "calibrations": []}
    n = {"deviations": int(300 * SCALE), "batches": int(500 * SCALE), "work_orders": int(1000 * SCALE), "calibrations": int(250 * SCALE)}
    seq = {k: 0 for k in n}
    for m in months:
        for i in range(n["deviations"]):
            seq["deviations"] += 1
            rep = at(m, 1 + i % 27, 8 + i % 9)
            if rep > cut:
                continue
            closed = rep + dt.timedelta(days=rnd.randint(5, 50))
            done = closed <= cut
            d = {"id": str(uuid.uuid4()), "number": f"DEV-P-{seq['deviations']:06d}", "title": f"Deviation {seq['deviations']} (demo)",
                 "description": "Volume test record (demo).", "category": "process", "department_id": dep, "occurred_at": rep - dt.timedelta(hours=1),
                 "discovered_at": rep, "immediate_action": "Contained (demo)", "reported_by": people[i % len(people)], "reported_at": rep,
                 "classification": "major" if i % 3 == 0 else "minor", "investigator_id": people[(i + 1) % len(people)],
                 "due_date": (rep + dt.timedelta(days=30)).date(), "status": "closed" if done else "investigation",
                 "closed_by": people[0] if done else None, "closed_at": closed if done else None}
            out["deviations"].append(d)
            if i % 3 == 0:
                due = (rep + dt.timedelta(days=45)).date()
                out["capas"].append({"id": str(uuid.uuid4()), "number": f"CAPA-P-{len(out['capas']) + 1:06d}", "source": "deviation", "deviation_id": d["id"],
                                     "kind": "corrective", "action": "Correct the cause (demo)", "owner_id": people[0], "due_date": due,
                                     "effectiveness_criteria": "No repeat in three months (demo)", "effectiveness_due": due + dt.timedelta(days=90),
                                     "created_by": people[0], "created_at": rep + dt.timedelta(days=1), "status": "open"})
        for i in range(n["batches"]):
            seq["batches"] += 1
            start = at(m, 1 + i % 26, 6)
            rel = start + dt.timedelta(days=5)
            if rel > cut:
                continue
            out["batches"].append({"id": str(uuid.uuid4()), "number": f"BP-{seq['batches']:06d}", "mbr_id": mbr_ids[i % len(mbr_ids)],
                                   "planned_qty": 100000, "status": "rejected" if i % 97 == 0 else "released", "created_by": people[0],
                                   "created_at": start - dt.timedelta(days=1), "started_at": start, "completed_at": start + dt.timedelta(days=2),
                                   "completed_by": people[0], "yield_qty": rnd.randint(95000, 99800), "released_by": people[1 % len(people)],
                                   "released_at": rel, "deviations": []})
        for i in range(n["work_orders"]):
            seq["work_orders"] += 1
            req = at(m, 1 + i % 27, 9)
            if req + dt.timedelta(days=2) > cut:
                continue
            brk = i % 5 == 0
            out["work_orders"].append({"id": str(uuid.uuid4()), "number": f"WO-P-{seq['work_orders']:07d}", "asset_id": asset_ids[i % len(asset_ids)],
                                       "kind": "breakdown" if brk else "corrective", "description": "Volume test work (demo)",
                                       "priority": "urgent" if brk else "normal", "failed_at": req if brk else None, "requested_by": people[0],
                                       "requested_at": req, "status": "verified", "started_at": req + dt.timedelta(hours=2),
                                       "completed_at": req + dt.timedelta(hours=6), "performed_by": people[0], "work_done": "Done (demo)",
                                       "failure_cause": f"Cause {i % 7} (demo)" if brk else None, "verified_by": people[1 % len(people)],
                                       "verified_at": req + dt.timedelta(hours=8)})
        for i in range(n["calibrations"]):
            seq["calibrations"] += 1
            on = at(m, 1 + i % 27, 10).date()
            if on >= cut.date():
                continue
            out["calibrations"].append({"id": str(uuid.uuid4()), "number": f"CAL-P-{seq['calibrations']:06d}", "asset_id": asset_ids[i % len(asset_ids)],
                                        "points": [{"nominal": 1, "as_found": 1, "tolerance": 0.1}], "standard_ref": "Reference set (demo)",
                                        "performed_by": people[0], "performed_on": on, "result": "pass", "as_left_ok": True, "status": "approved"})
    return out


def timed(fn, repeat=3):
    runs = []
    for _ in range(repeat):
        t = time.perf_counter()
        fn()
        runs.append(time.perf_counter() - t)
    return {"median": round(statistics.median(runs), 3), "max": round(max(runs), 3)}


def test_volumes_and_timings():
    w = world("ardva_perftest")
    for m in ("quality", "engineering", "analytics"):
        switch_on(w, m)
    an = AnalyticsService(w.auth, w.sig)
    rep = ReportService(w.auth, w.sig, an)
    viewer, _ = person(w, "viewer.one", "Director One", ["dashboard_viewer", "report_author"])
    rnd = random.Random(7)
    now = dt.datetime.now(dt.timezone.utc)
    loaded, load_seconds = {}, {}
    with w.auth.request(w.admin) as (db, st):
        tz = KpiEngine().time_zone(db)
        dep = str(db.must("create_department", code="PERF", name="Volume test (demo)", site_id=None)["id"])
        people = [str(st.principal.user_id)]
        rows = rows_for(people, dep, tz, now, rnd)
    for kind in ("assets", "mbrs", "deviations", "capas", "batches", "work_orders", "calibrations"):
        for start in range(0, len(rows[kind]), 20000):  # a load holds at most 50,000 rows; smaller ones keep transactions short
            chunk = rows[kind][start:start + 20000]
            t = time.perf_counter()
            with w.auth.request(w.admin) as (db, st):
                report = load_demo(db, st.principal.user_id, kind, chunk)
            load_seconds[kind] = round(load_seconds.get(kind, 0) + time.perf_counter() - t, 2)
            assert report["reconciled"], kind
            loaded[kind] = loaded.get(kind, 0) + report["loaded"]
    month = window(tz, now)[-1]
    results: dict = {"volumes": loaded, "load_seconds": load_seconds, "timings": {}, "targets": TARGETS}
    with w.auth.request(viewer) as (db, st):
        for code in DASHBOARDS:
            results["timings"][f"dashboard:{code}"] = timed(lambda c=code: an.dashboard(db, st.principal, c, str(month)), 2)
        mods = an._modules(db)
        results["timings"]["all_kpis"] = timed(lambda: [an.engine.series(db, k, month, 1, mods) for k in an.engine.targets(db)], 2)
        results["timings"]["rpt_512"] = timed(lambda: rep.build(db, "RPT-512", month, month), 1)
        results["timings"]["rpt_513"] = timed(lambda: rep.build(db, "RPT-513", month.shift(-11), month), 1)
        for q in ("list_deviations", "list_work_orders", "list_capas"):
            params = {"list_deviations": dict(status=None, open_only=False, search=None),
                      "list_work_orders": dict(open_only=False, search=None), "list_capas": dict(deviation_id=None, owner_id=None, open_only=False)}[q]
            results["timings"][f"list:{q}"] = timed(lambda q=q, params=params: db.all(q, **params), 3)
        results["timings"]["audit_chain"] = timed(lambda: db.one("verify_chain"), 1)
    verdicts = {}
    for name, t in results["timings"].items():
        target = TARGETS["dashboard" if name.startswith("dashboard:") else "list" if name.startswith("list:") else name]
        verdicts[name] = {"seconds": t["max"], "target": target, "met": t["max"] <= target}
    results["verdicts"] = verdicts
    results["environment"] = {"note": "local developer container, not the reference server", "scale": SCALE}
    OUT.write_text(json.dumps(results, indent=2, default=str))
    assert loaded["deviations"] > 0 and loaded["work_orders"] > 0
