"""Twelve months of linked demo history for a demo company, so its dashboards show what a working site shows.

Everything is labelled "(demo)" and loaded through the migration loader (app/services/migration.py), which
the database allows without QA approval only for a demo company, with one audit event per record. Nothing
is dated in the future. The months are the twelve complete months before today in the company's time zone.

The year follows the Dashboards and KPIs plan's story:
  February to May   a deviation backlog: closures run past their 30 days
  February          a Product P batch rejected at 92% yield
  June              a Product I batch rejected after an out-of-specification assay, with its deviation
  July              repeat breakdowns of tablet press TP-D01 (worn bearing, three times)
  August            a critical labelling deviation in packing
  November          a supplier whose re-evaluation falls due and is not done
Not loaded (their records are not in the loader yet): the laboratory OOS record itself and a stock count.
"""

from __future__ import annotations

import datetime as dt
import random
import uuid
from typing import Any
from zoneinfo import ZoneInfo

from app.db.base import Db
from app.kpi.engine import KpiEngine, Month, last_complete_month
from app.services.migration import load_demo

DEPARTMENTS = [("PROD", "Production (demo)"), ("QC", "QC laboratory (demo)"), ("PACK", "Packing (demo)"), ("WHS", "Warehouse (demo)"),
               ("ENG", "Engineering (demo)")]
PRODUCTS = [("MBR-P", "Product P 500 mg tablets (demo)"), ("MBR-I", "Product I 400 mg tablets (demo)")]
ASSETS = [  # number, name, kind, location, department, gmp critical, calibration days
    ("TP-D01", "Tablet press 1 (demo)", "equipment", "Compression", "PROD", True, 180),
    ("TP-D02", "Tablet press 2 (demo)", "equipment", "Compression", "PROD", True, 180),
    ("BL-D01", "Blister line (demo)", "equipment", "Packing hall", "PACK", True, 180),
    ("BAL-D01", "Analytical balance (demo)", "instrument", "QC laboratory", "QC", True, 90),
    ("BAL-D02", "Dispensing balance (demo)", "instrument", "Dispensary", "WHS", True, 90),
    ("HPLC-D01", "HPLC system (demo)", "instrument", "QC laboratory", "QC", True, 180),
    ("AC-D01", "Air compressor (demo)", "utility", "Plant room", "ENG", False, None),
]
SUPPLIERS = [("SUP-D01", "Active substance supplier A (demo)", "active_substance", "high"), ("SUP-D02", "Excipient supplier B (demo)", "excipient", "medium"),
             ("SUP-D03", "Foil and carton supplier C (demo)", "packaging", "medium"), ("SUP-D04", "Calibration service D (demo)", "service", "low"),
             ("SUP-D05", "Contract laboratory E (demo)", "laboratory", "medium")]
DEV_TOPICS = [("Line clearance record incomplete (demo)", "documentation", "PACK"), ("Room pressure below limit (demo)", "environment", "PROD"),
              ("Weighing done on an unchecked balance (demo)", "equipment", "WHS"), ("Granule moisture above limit (demo)", "process", "PROD"),
              ("Sample label missing analyst initials (demo)", "laboratory", "QC"), ("Torn sack of excipient on receipt (demo)", "material", "WHS"),
              ("Training not complete before task (demo)", "personnel", "PROD"), ("Purified water conductivity alert (demo)", "utilities", "ENG"),
              ("Tablet hardness out of in-process limit (demo)", "process", "PROD"), ("Carton count difference at end of run (demo)", "process", "PACK")]


def window(tz: ZoneInfo, today: dt.datetime) -> list[Month]:
    last = last_complete_month(tz, today)
    return [last.shift(i) for i in range(-11, 1)]


def at(month: Month, day: int, hour: int, tz: ZoneInfo) -> dt.datetime:
    first = month.bounds(tz)[0].astimezone(tz)
    return (first + dt.timedelta(days=day - 1, hours=hour)).astimezone(dt.timezone.utc)


def build(people: list[str], departments: dict[str, str], tz: ZoneInfo, now: dt.datetime, seed: int = 26) -> dict[str, list[dict]]:
    """The demo rows per record type, in the target fields of the loader. Deterministic for a seed."""
    rnd = random.Random(seed)
    months = window(tz, now)
    who = lambda i: people[i % len(people)]  # noqa: E731
    cut = now - dt.timedelta(hours=1)  # nothing dated in the future
    out: dict[str, list[dict]] = {k: [] for k in ("suppliers", "assets", "mbrs", "deviations", "capas", "changes", "batches", "work_orders", "calibrations")}
    by_name = {m.month: m for m in months}  # calendar month number -> its occurrence in the window

    first_day = months[0].first_day()
    for i, (code, name, kind, risk) in enumerate(SUPPLIERS):
        review = first_day + dt.timedelta(days=400) if code != "SUP-D03" else by_name[11].first_day() + dt.timedelta(days=14)
        out["suppliers"].append({"id": str(uuid.uuid4()), "code": code, "name": name, "kind": kind, "materials": f"{name.split(' (')[0]} items",
                                 "risk": risk, "status": "approved", "proposed_by": who(i), "approved_by": who(i + 1),
                                 "approved_at": at(months[0], 2, 10, tz), "quality_agreement_on": first_day, "next_review": review,
                                 "qualification_basis": "Questionnaire and audit (demo)"})
    asset_id: dict[str, str] = {}
    for i, (number, name, kind, loc, dep, gmp, cal) in enumerate(ASSETS):
        asset_id[number] = str(uuid.uuid4())
        out["assets"].append({"id": asset_id[number], "number": number, "name": name, "kind": kind, "location": loc,
                              "department_id": departments[dep], "gmp_critical": gmp, "calibration_days": cal, "status": "active",
                              "created_by": who(i)})
    mbr_id: dict[str, str] = {}
    for i, (code, product) in enumerate(PRODUCTS):
        mbr_id[code] = str(uuid.uuid4())
        out["mbrs"].append({"id": mbr_id[code], "code": code, "version": 1, "product": product, "batch_size": 100000,
                            "unit": "tablets", "status": "approved", "author_id": who(i), "approved_by": who(i + 2),
                            "approved_at": at(months[0], 1, 9, tz),
                            "steps": [{"seq": 1, "title": "Dispense (demo)", "instruction": "Weigh the materials", "fields": []},
                                      {"seq": 2, "title": "Compress (demo)", "instruction": "Compress the granules", "fields": []}]})

    dev_seq = capa_seq = cc_seq = batch_seq = wo_seq = cal_seq = 0
    year = lambda d: d.astimezone(tz).year  # noqa: E731
    for mi, m in enumerate(months):
        cal_month = m.month
        # ---- batches: six or seven a month, released a few days after completion
        for b in range(rnd.choice((6, 7))):
            batch_seq += 1
            code, product = PRODUCTS[b % 2]
            started = at(m, 2 + b * 4, 7, tz)
            completed = started + dt.timedelta(days=2)
            released = completed + dt.timedelta(days=rnd.randint(3, 7))
            if released > cut:
                continue
            yield_pct = round(rnd.uniform(97.0, 99.6), 2)
            status = "released"
            devs: list[str] = []
            if cal_month == 2 and b == 0:
                yield_pct, status = 92.0, "rejected"
            if cal_month == 6 and b == 1:
                status = "rejected"
            number = f"B{year(started)}-{batch_seq:04d}"
            row = {"id": str(uuid.uuid4()), "number": number, "mbr_id": mbr_id[code], "planned_qty": 100000, "status": status,
                   "created_by": who(b), "created_at": started - dt.timedelta(days=1), "started_at": started,
                   "yield_qty": round(1000 * yield_pct), "completed_by": who(b + 1), "completed_at": completed,
                   "released_by": who(b + 3), "released_at": released, "deviations": devs,
                   "release_note": "Rejected: yield 92% below the 95% limit (demo)" if status == "rejected" and cal_month == 2
                   else "Rejected: assay out of specification, see the deviation (demo)" if status == "rejected" else None}
            out["batches"].append(row)
            if cal_month == 6 and b == 1:
                row["_oos_batch"] = True

        # ---- deviations: four to eight a month; a backlog from February to May; a critical one in August
        n_dev = rnd.randint(4, 8) + (2 if cal_month in (2, 3, 4, 5) else 0)
        for d in range(n_dev):
            dev_seq += 1
            title, category, dep = DEV_TOPICS[(dev_seq + d) % len(DEV_TOPICS)]
            classification = "major" if d % 3 == 0 else "minor"
            if cal_month == 8 and d == 0:
                title, category, dep, classification = "Wrong leaflet version found in packed cartons (demo)", "process", "PACK", "critical"
            reported = at(m, 1 + (d * 27) // max(n_dev, 1), 9 + d % 6, tz)
            if reported > cut:
                continue
            backlog = cal_month in (2, 3, 4, 5)
            days = rnd.randint(38, 60) if backlog else rnd.randint(8, 27)
            closed = reported + dt.timedelta(days=days, hours=3)
            open_now = closed > cut
            number = f"DEV-{year(reported)}-{dev_seq:04d}"
            row = {"id": str(uuid.uuid4()), "number": number, "title": title,
                   "description": f"{title.replace(' (demo)', '')}. Found during routine work; see the record (demo).",
                   "category": category, "department_id": departments[dep], "occurred_at": reported - dt.timedelta(hours=1),
                   "discovered_at": reported - dt.timedelta(minutes=30), "immediate_action": "Stopped and informed QA (demo)",
                   "reported_by": who(d), "reported_at": reported, "classification": classification,
                   "classification_reason": "Impact assessed at triage (demo)", "triaged_by": who(d + 1),
                   "triaged_at": reported + dt.timedelta(hours=4), "investigator_id": who(d + 2),
                   "due_date": (reported + dt.timedelta(days=30)).astimezone(tz).date(),
                   "status": "investigation" if open_now else "closed",
                   "root_cause_method": None if open_now else "five_whys", "root_cause_category": None if open_now else rnd.choice(["human_error", "equipment", "method", "material"]),
                   "root_cause": None if open_now else "Cause confirmed by the investigation (demo)",
                   "conclusion": None if open_now else "Product quality not affected; actions taken (demo)",
                   "closed_by": None if open_now else who(d + 3), "closed_at": None if open_now else closed}
            out["deviations"].append(row)
            if classification in ("major", "critical"):
                capa_seq += 1
                due = (reported + dt.timedelta(days=45)).astimezone(tz).date()
                implemented = reported + dt.timedelta(days=rnd.randint(20, 50))
                verified = implemented + dt.timedelta(days=90)
                capa = {"id": str(uuid.uuid4()), "number": f"CAPA-{year(reported)}-{capa_seq:04d}", "source": "deviation",
                        "deviation_id": row["id"], "kind": "corrective", "action": f"Correct the cause of {number} (demo)",
                        "owner_id": who(d + 2), "due_date": due, "effectiveness_criteria": "No repeat in the next three months (demo)",
                        "effectiveness_due": due + dt.timedelta(days=90), "created_by": who(d + 2), "created_at": reported + dt.timedelta(days=2),
                        "status": "open"}
                if implemented <= cut:
                    capa.update(status="implemented", implementation="Done as planned (demo)", implemented_at=implemented)
                    if verified <= cut:
                        capa.update(status="effective", effectiveness_result="No repeat seen (demo)", verified_by=who(d + 4), verified_at=verified)
                out["capas"].append(capa)
        if cal_month == 6:  # the out-of-specification batch has its deviation
            oos_batch = next(b for b in out["batches"] if b.get("_oos_batch"))
            dev_seq += 1
            reported = oos_batch["completed_at"] + dt.timedelta(days=1)
            closed = reported + dt.timedelta(days=21)
            number = f"DEV-{year(reported)}-{dev_seq:04d}"
            out["deviations"].append({"id": str(uuid.uuid4()), "number": number, "title": "Assay out of specification on release testing (demo)",
                                      "description": "Assay result below the lower limit; laboratory investigation found no error (demo).",
                                      "category": "laboratory", "department_id": departments["QC"], "batches": [oos_batch["number"]],
                                      "occurred_at": reported - dt.timedelta(hours=2), "discovered_at": reported - dt.timedelta(hours=1),
                                      "immediate_action": "Batch kept in quarantine (demo)", "reported_by": who(1), "reported_at": reported,
                                      "classification": "major", "classification_reason": "Batch failed release (demo)", "triaged_by": who(2),
                                      "triaged_at": reported + dt.timedelta(hours=3), "investigator_id": who(3),
                                      "due_date": (reported + dt.timedelta(days=30)).astimezone(tz).date(), "status": "closed",
                                      "root_cause_method": "fishbone", "root_cause_category": "material", "root_cause": "Low assay of the active substance lot (demo)",
                                      "conclusion": "Batch rejected (demo)", "closed_by": who(4), "closed_at": closed})
            oos_batch["deviations"] = [number]
            oos_batch["released_at"] = max(oos_batch["released_at"], closed)
            if oos_batch["released_at"] > cut:
                oos_batch["released_at"] = cut

        # ---- changes: two or three a month
        for c in range(rnd.choice((2, 3))):
            cc_seq += 1
            proposed = at(m, 3 + c * 9, 11, tz)
            if proposed > cut:
                continue
            approved = proposed + dt.timedelta(days=rnd.randint(5, 14))
            closed = approved + dt.timedelta(days=rnd.randint(20, 40))
            row = {"id": str(uuid.uuid4()), "number": f"CC-{year(proposed)}-{cc_seq:04d}", "title": f"Update procedure step {cc_seq} (demo)",
                   "description": "Change to the way of working described in the procedure (demo).",
                   "justification": "Improves clarity and reduces errors (demo).", "change_type": rnd.choice(["process", "document", "equipment"]),
                   "department_id": departments[rnd.choice(["PROD", "QC", "PACK"])], "proposed_by": who(c), "proposed_at": proposed,
                   "risk": rnd.choice(["low", "medium"]), "impact_assessment": "No impact on registered details (demo)",
                   "assessed_by": who(c + 1), "assessed_at": proposed + dt.timedelta(days=2), "status": "proposed"}
            if approved <= cut:
                row.update(status="implementation", approved_by=who(c + 2), approved_at=approved)
                if closed <= cut:
                    row.update(status="closed", implemented_note="Implemented and trained (demo)", review_text="Effective (demo)",
                               closed_by=who(c + 2), closed_at=closed)
            out["changes"].append(row)

        # ---- work orders: corrective work and breakdowns; three press breakdowns in July
        for w in range(rnd.randint(3, 5)):
            wo_seq += 1
            asset = ASSETS[(wo_seq + w) % len(ASSETS)][0]
            requested = at(m, 2 + w * 6, 10, tz)
            if requested > cut:
                continue
            row = {"id": str(uuid.uuid4()), "number": f"WO-{year(requested)}-{wo_seq:05d}", "asset_id": asset_id[asset], "kind": "corrective",
                   "description": f"Adjust and check {asset} (demo)", "priority": "normal", "requested_by": who(w), "requested_at": requested}
            out["work_orders"].append(_work_done(row, requested, rnd.randint(2, 6), who(w + 1), who(w + 2), cut, None))
        breakdowns = [("TP-D01", 5), ("TP-D01", 13), ("TP-D01", 22)] if cal_month == 7 else \
            [(ASSETS[(mi + k) % 3][0], 8 + 10 * k) for k in range(rnd.randint(0, 1))]
        for asset, day in breakdowns:
            wo_seq += 1
            failed = at(m, day, 8, tz)
            if failed > cut:
                continue
            cause = "Worn bearing (demo)" if cal_month == 7 else rnd.choice(["Sensor fault (demo)", "Belt slipping (demo)", "Electrical trip (demo)",
                                                                               "Blocked feeder (demo)", "Punch damage (demo)", "Software stop (demo)"])
            row = {"id": str(uuid.uuid4()), "number": f"WO-{year(failed)}-{wo_seq:05d}", "asset_id": asset_id[asset], "kind": "breakdown",
                   "description": f"{asset} stopped during production (demo)", "priority": "urgent", "failed_at": failed,
                   "requested_by": who(day), "requested_at": failed + dt.timedelta(minutes=10)}
            out["work_orders"].append(_work_done(row, failed, 0, who(day + 1), who(day + 2), cut, cause, hours=rnd.randint(3, 9)))

    # ---- calibrations: each calibrated asset about every interval, one out of tolerance
    for number, _name, _kind, _loc, _dep, _gmp, cal_days in ASSETS:
        if not cal_days:
            continue
        on = months[0].first_day() + dt.timedelta(days=rnd.randint(0, 20))
        while on < cut.astimezone(tz).date():
            cal_seq += 1
            out_tol = number == "BAL-D02" and Month(on.year, on.month).month == 9
            out["calibrations"].append({
                "id": str(uuid.uuid4()), "number": f"CAL-{on.year}-{cal_seq:05d}", "asset_id": asset_id[number],
                "points": [{"nominal": 100, "as_found": 100.6 if out_tol else 100.05, "tolerance": 0.5}],
                "standard_ref": "Certified reference set (demo)", "performed_by": who(cal_seq), "performed_on": on,
                "result": "out_of_tolerance" if out_tol else "pass", "as_left_ok": True,
                "deviation_ref": None, "status": "approved", "reviewed_by": who(cal_seq + 1),
                "reviewed_at": dt.datetime.combine(on, dt.time(15), tzinfo=tz).astimezone(dt.timezone.utc)})
            on += dt.timedelta(days=cal_days - rnd.randint(3, 10))
    for batch in out["batches"]:
        batch.pop("_oos_batch", None)
    return out


def _work_done(row: dict, start: dt.datetime, days: int, by: str, verifier: str, cut: dt.datetime, cause: str | None, hours: int = 0) -> dict:
    started = start + dt.timedelta(days=days, hours=1)
    completed = started + dt.timedelta(hours=hours or 3)
    verified = completed + dt.timedelta(hours=2)
    row.update(status="open")
    if started <= cut:
        row.update(status="in_progress", assigned_to=by, started_at=started)
    if verified <= cut:
        row.update(status="verified", performed_by=by, completed_at=completed, work_done="Repaired and tested (demo)",
                   failure_cause=cause, gmp_impact=False, verified_by=verifier, verified_at=verified, verify_note="Checked (demo)")
    return row


ORDER = ["suppliers", "assets", "mbrs", "deviations", "capas", "changes", "batches", "work_orders", "calibrations"]
NUMBERING = {"deviations": ("quality.deviation", "DEV-{YYYY}-{SEQ:4}"), "capas": ("quality.capa", "CAPA-{YYYY}-{SEQ:4}"),
             "changes": ("quality.change", "CC-{YYYY}-{SEQ:4}"), "batches": ("prod.batch", "B{YYYY}-{SEQ:4}"),
             "work_orders": ("eng.work_order", "WO-{YYYY}-{SEQ:5}"), "calibrations": ("eng.calibration", "CAL-{YYYY}-{SEQ:5}")}


def load(db: Db, user_id: Any, now: dt.datetime | None = None) -> dict[str, dict]:
    """Loads the history into the demo company in context. Returns the loader's report per record type."""
    now = now or dt.datetime.now(dt.timezone.utc)
    tz = KpiEngine().time_zone(db)
    if db.scalar("demo_history_loaded"):
        raise RuntimeError("The demo history is loaded already for this company.")
    departments = {}
    for code, name in DEPARTMENTS:
        found = db.scalar("migration_department", value=code)
        if found is None:
            db.set_reason("Demo department")
            found = db.must("create_department", code=code, name=name, site_id=None)["id"]
            db.set_reason(None)
        departments[code] = str(found)
    people = [str(r["id"]) for r in db.all("demo_people")]
    rows = build(people, departments, tz, now)
    reports = {}
    for kind in ORDER:
        if rows[kind]:
            reports[kind] = load_demo(db, user_id, kind, rows[kind])
    for kind, (key, pattern) in NUMBERING.items():
        db.run("ensure_numbering", key=key, pattern=pattern)
        db.set_reason("Numbering continues after the demo history")
        db.scalar("advance_numbering", key=key, next_value=len(rows[kind]) + 1)
        db.set_reason(None)
    return reports
