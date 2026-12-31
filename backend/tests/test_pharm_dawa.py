"""The Pharm Dawa history follows the rules the screens enforce, whatever day it is loaded."""

import datetime as dt
from collections import Counter
from zoneinfo import ZoneInfo

import pytest

from app.demo import pharm_dawa as pd

TZ = ZoneInfo("Africa/Nairobi")
PEOPLE = {n: n for n in pd.PEOPLE}
DEPTS = {d: d for d in pd.DEPARTMENTS}


@pytest.fixture(scope="module", params=["2026-12-31T11:30", "2026-07-01T06:00", "2027-02-28T20:00", "2026-09-15T12:00"])
def h(request):
    now = dt.datetime.fromisoformat(request.param).replace(tzinfo=dt.timezone.utc)
    return now, pd.build(PEOPLE, DEPTS, TZ, now)


def ordered(row, *fields):
    times = [row[f] for f in fields if row.get(f) is not None]
    return times == sorted(times)


def test_nothing_in_the_future_and_times_in_order(h):
    now, rows = h
    for kind in pd.ORDER:
        for r in rows[kind]:
            assert all(v <= now for v in r.values() if isinstance(v, dt.datetime)), (kind, r)
    for r in rows["deviations"]:
        assert ordered(r, "occurred_at", "discovered_at", "reported_at", "triaged_at", "submitted_at", "closed_at"), r
    for r in rows["batches"]:
        assert ordered(r, "created_at", "clearance_at", "started_at", "completed_at", "released_at"), r
    for r in rows["changes"]:
        assert ordered(r, "proposed_at", "assessed_at", "approved_at", "closed_at"), r
    for r in rows["capas"]:
        assert ordered(r, "created_at", "implemented_at", "verified_at"), r
    for r in rows["work_orders"]:
        assert ordered(r, "failed_at", "requested_at", "started_at", "completed_at", "verified_at"), r


def test_segregation_of_duties(h):
    _, rows = h
    for r in rows["deviations"]:
        assert r.get("closed_by") not in ({r["reported_by"], r["investigator_id"]} if r["status"] == "closed" else set())
        if r["status"] != "reported":
            assert r["investigator_id"] != r["reported_by"]
    for r in rows["changes"]:
        if r.get("approved_by"):
            assert len({r["proposed_by"], r["assessed_by"], r["approved_by"]}) == 3
    for r in rows["capas"]:
        assert r.get("verified_by") != r["owner_id"]
    for r in rows["batches"]:
        assert r.get("released_by") not in {r["completed_by"], r["clearance_verified_by"]} and r["clearance_by"] != r["clearance_verified_by"]
    for r in rows["work_orders"]:
        assert r["status"] != "verified" or len({r["requested_by"], r["performed_by"], r["verified_by"]}) == 3


def test_links_and_numbers(h):
    _, rows = h
    devs = {d["number"]: d for d in rows["deviations"]}
    batches = {b["number"]: b for b in rows["batches"]}
    for b in rows["batches"]:
        for n in b["deviations"]:
            assert devs[n]["batches"] == [b["number"]]
            if b.get("released_at"):
                assert devs[n]["status"] == "closed" and devs[n]["closed_at"] <= b["released_at"]
    for d in rows["deviations"]:
        assert all(d["number"] in batches[n]["deviations"] for n in d["batches"]) and "{" not in d["description"]
    for c in rows["calibrations"]:
        assert c["deviation_ref"] is None or c["deviation_ref"] in devs
    ids = {d["id"] for d in rows["deviations"]}
    assert all(c["deviation_id"] in ids for c in rows["capas"])
    for kind in pd.NUMBERING:
        assert max(Counter(r["number"] for r in rows[kind]).values()) == 1


def test_there_is_work_to_carry_on_with(h):
    _, rows = h
    status = {k: Counter(r["status"] for r in rows[k]) for k in ("deviations", "batches", "changes", "work_orders", "capas")}
    assert status["batches"]["completed"] and status["work_orders"]["open"] and status["capas"]["open"] + status["capas"]["implemented"]
    assert sum(status["deviations"][s] for s in ("reported", "investigation", "approval")) and status["batches"]["rejected"]
