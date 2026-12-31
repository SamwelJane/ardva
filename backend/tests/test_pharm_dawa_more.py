"""The second part of the Pharm Dawa records adds up and follows the same rules as the screens, whatever the day."""

import datetime as dt
import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from app.demo import pharm_dawa as pd
from app.demo import pharm_dawa_more as more

TZ = ZoneInfo("Africa/Nairobi")
LIBRARY = Path(__file__).parents[2] / "db" / "sql" / "0008_logbook_library.sql"


class Same(dict):
    """A name stands for its own id."""
    def __missing__(self, key):
        return key


def forms():
    out = {}
    for m in re.finditer(r"VALUES \('([\d.]+)', '\d+', '((?:[^']|'')*)', '(\[.*?\])', '(\[.*\])'", LIBRARY.read_text(encoding="utf-8")):
        out[m[1]] = {"name": m[2], "header": json.loads(m[3].replace("''", "'")), "columns": json.loads(m[4].replace("''", "'"))}
    return out


FORMS = forms()
ROLES = {"alex.nzioka": {"staff", "deviation_reporter", "production_operator"}, "agnes.ombati": {"staff", "production_supervisor"}, "patrick.cheruiyot": {"staff", "production_supervisor"}, "kevin.sang": {"staff", "qc_analyst"},
         "grace.owino": {"staff", "qc_analyst"}, "irene.ogutu": {"staff", "warehouse_operator"}, "robert.muasya": {"staff", "maintenance_technician"}, "brian.mutwiri": {"staff", "qa_officer"}}


@pytest.fixture(scope="module", params=["2026-12-31T11:30", "2026-07-01T06:00", "2027-02-28T20:00", "2026-09-15T12:00"])
def h(request):
    now = dt.datetime.fromisoformat(request.param).replace(tzinfo=dt.timezone.utc)
    first = pd.build(Same(), Same(), TZ, now)
    mbrs = {m["id"]: m for m in first["mbrs"]}
    batches = [{"released_at": None, "yield_qty": None, **b, "code": mbrs[b["mbr_id"]]["code"], "product": mbrs[b["mbr_id"]]["product"]} for b in first["batches"]]
    past = {"people": Same(), "full_names": Same(), "roles": ROLES, "role_ids": Same(), "departments": Same(), "department_names": Same(), "assets": {a["number"]: a for a in first["assets"]}, "suppliers": first["suppliers"],
            "batches": [b for b in batches if b.get("completed_at")], "deviations": first["deviations"], "changes": [{"approved_at": None, **c} for c in first["changes"]], "forms": FORMS, "next_capa": 119}
    return now, past, more.build(past, TZ, now)


PLANNED = {"due_date", "next_due", "expiry_date", "valid_until", "review_due", "clean_until", "planned_on", "planned_by_date", "effectiveness_due", "next_due", "period_to"}


def test_nothing_in_the_future(h):
    now, _, rows = h
    today = now.astimezone(TZ).date()
    assert set(rows) == set(more.ORDER)
    for kind, items in rows.items():
        for r in items:
            for field, v in r.items():
                if field in PLANNED:
                    continue
                if isinstance(v, dt.datetime):
                    assert v <= now, (kind, field, r)
                elif isinstance(v, dt.date):
                    assert v <= today, (kind, field, r)


def test_steps_are_in_order(h):
    _, _, rows = h
    steps = {"lots": ("received_at", "decided_at"), "dispatches": ("created_at", "shipped_at"), "counts": ("counted_at", "approved_at"), "samples": ("sampled_at", "reviewed_at"), "oos": ("opened_at", "approved_at"), "studies": ("approved_at",),
             "copies": ("issued_at", "retrieved_at"), "entries": ("entered_at", "verified_at"), "assignments": ("assigned_at", "completed_at"), "visits": ("arrived_at", "departed_at"), "cleanings": ("done_at", "checked_at"),
             "readings": ("sampled_at", "entered_at", "assessed_at", "closed_at"), "waste": ("recorded_at", "handed_over_at", "closed_at"), "complaints": ("received_at", "recorded_at", "triaged_at", "closed_at"), "returns": ("received_at", "decided_at", "completed_at"),
             "recalls": ("proposed_at", "decided_at", "closed_at"), "findings": ("responded_at", "closed_at"), "work_orders": ("requested_at", "started_at", "completed_at", "verified_at"), "capas": ("created_at", "implemented_at", "verified_at")}
    for kind, fields in steps.items():
        for r in rows[kind]:
            times = [r[f] for f in fields if r.get(f)]
            assert times == sorted(times), (kind, r)
    reviewed = {s["id"]: s.get("reviewed_at") for s in rows["samples"]}
    for r in rows["results"]:
        assert reviewed[r["sample_id"]] is None or r["entered_at"] <= reviewed[r["sample_id"]]


def test_a_second_person_checks(h):
    _, _, rows = h
    pairs = {"lots": ("received_by", "decided_by"), "counts": ("counted_by", "approved_by"), "methods": ("author_id", "approved_by"), "specs": ("author_id", "approved_by"), "oos": ("investigator_id", "approved_by"), "studies": ("author_id", "approved_by"),
             "entries": ("entered_by", "verified_by"), "effect_checks": ("user_id", "checked_by"), "qualifications": ("author_id", "approved_by"), "cleanings": ("done_by", "checked_by"), "readings": ("assessed_by", "closed_by"), "complaints": ("investigator_id", "closed_by"),
             "recalls": ("proposed_by", "decided_by"), "findings": ("owner_id", "closed_by"), "system_reviews": ("reviewed_by", "approved_by"), "alcoa": ("assessed_by", "approved_by"), "reviews": ("prepared_by", "approved_by"), "capas": ("owner_id", "verified_by"),
             "work_orders": ("performed_by", "verified_by")}
    for kind, (one, other) in pairs.items():
        assert not [r for r in rows[kind] if r.get(other) and r.get(one) == r[other]], kind
    entered = defaultdict(set)
    for r in rows["results"]:
        entered[r["sample_id"]].add(r["entered_by"])
    assert all(s.get("reviewed_by") not in entered[s["id"]] for s in rows["samples"])


def test_stock_adds_up(h):
    _, past, rows = h
    lots = {x["id"]: x for x in rows["lots"]}
    balance: dict = defaultdict(float)
    for m in sorted(rows["movements"], key=lambda m: m["at"]):
        lot = lots[m["lot_id"]]
        balance[lot["id"]] = round(balance[lot["id"]] + m["quantity"], 3)
        assert balance[lot["id"]] >= 0, (lot, m)
        if m["kind"] in ("issue", "dispatch"):
            assert lot["status"] == "released" and lot["decided_at"] <= m["at"] and m["at"].date() < lot["expiry_date"], (lot, m)
    movements = {m["id"]: m for m in rows["movements"]}
    sent: dict = defaultdict(int)
    for line in rows["dispatch_lines"]:
        sent[line["dispatch_id"]] += line["quantity"]
        assert -movements[line["movement_id"]]["quantity"] == line["quantity"] and movements[line["movement_id"]]["lot_id"] == line["lot_id"]
    for d in rows["dispatches"]:
        assert sent[d["id"]] == (d["quantity"] if d["status"] == "shipped" else 0), d
    issued = {(m["reference"]) for m in rows["movements"] if m["kind"] == "issue"}
    assert issued == {b["number"] for b in past["batches"]}


def test_laboratory(h):
    _, past, rows = h
    specs = {s["id"]: {t["key"]: t for t in s["tests"]} for s in rows["specs"]}
    results = defaultdict(list)
    for r in rows["results"]:
        results[r["sample_id"]].append(r)
    for s in rows["samples"]:
        valid = [r["test_key"] for r in results[s["id"]] if r["status"] == "valid"]
        assert len(valid) == len(set(valid))
        if s["status"] in ("approved", "rejected", "review"):
            assert set(valid) == set(specs[s["spec_id"]]), s
        assert s["status"] != "approved" or all(r["within_spec"] for r in results[s["id"]] if r["status"] == "valid")
        for r in results[s["id"]]:
            t = specs[s["spec_id"]][r["test_key"]]
            if r["value"] is not None:
                ok = (t.get("min") is None or r["value"] >= t["min"]) and (t.get("max") is None or r["value"] <= t["max"])
                assert ok == r["within_spec"], (r, t)
    failed = {r["id"] for r in rows["results"] if not r["within_spec"]}
    assert failed == {o["result_id"] for o in rows["oos"]}
    of_batch = {s["source_ref"]: s for s in rows["samples"] if s["source_kind"] == "batch"}
    for b in past["batches"]:
        if b["status"] == "released":
            assert of_batch[b["number"]]["status"] == "approved" and of_batch[b["number"]]["reviewed_at"] <= b["released_at"], b
    of_lot = {s["source_ref"]: s for s in rows["samples"] if s["source_kind"] == "lot"}
    for lot in rows["lots"]:
        if lot["supplier_name"] != "Own production" and lot["status"] == "released":
            assert of_lot[lot["number"]]["status"] == "approved" and of_lot[lot["number"]]["reviewed_at"] <= lot["decided_at"], lot


def test_links_and_unique_numbers(h):
    _, past, rows = h
    for kind in (*more.SEQUENCES, "documents", "capas", "work_orders", "points"):
        key = "code" if kind == "points" else "number"
        assert max(Counter(r[key] for r in rows[kind]).values()) == 1, kind
    ids = [r["id"] for items in rows.values() for r in items]
    assert len(ids) == len(set(ids))
    known = {d["number"] for d in past["deviations"]}
    for kind in ("oos", "readings"):
        assert all(r.get("deviation_ref") in known | {None} for r in rows[kind]), kind
    assert all(r["level"] != "action" or r["excursion"] == "open" or r["deviation_ref"] for r in rows["readings"])
    fixed = {c["source_id"] for c in rows["capas"]}
    assert all(f["id"] in fixed for f in rows["findings"] if f["classification"] in ("critical", "major") and f["status"] == "closed")
    batches = {b["number"]: b for b in past["batches"]}
    for c in rows["complaints"]:
        assert batches[c["batch"]]["status"] == "released" and batches[c["batch"]]["released_at"] < c["received_at"] and batches[c["batch"]]["product"] == c["product"]
    pairs = Counter((a["user_id"], a["version_id"]) for a in rows["assignments"])
    assert max(pairs.values()) == 1
    for doc in rows["documents"]:
        states = Counter(v["status"] for v in rows["versions"] if v["document_id"] == doc["id"])
        assert states["effective"] == 1 and states["draft"] + states["in_review"] + states["in_approval"] <= 1


def test_there_is_work_to_carry_on_with(h):
    _, _, rows = h
    status = {k: Counter(r["status"] for r in rows[k]) for k in ("lots", "samples", "dispatches", "assignments", "audits", "entries", "counts", "oos")}
    assert status["lots"]["quarantine"] and status["lots"]["rejected"] and status["samples"]["testing"] and status["audits"]["planned"] and status["counts"]["open"] and status["entries"]["awaiting_verification"] and status["assignments"]["assigned"]
