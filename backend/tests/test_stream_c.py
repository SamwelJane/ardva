"""Warehouse, production and the QC laboratory end to end against a real
PostgreSQL: a delivery is sampled, an OOS is investigated and the retest
passes, the lot is released and dispensed into a batch made from an approved
master record, the batch is tested and released, its product is received and
shipped first-expiry-first; controlled substances are witnessed; a count
difference is resolved by a second person."""

from __future__ import annotations

import base64
import datetime as dt
import os
from decimal import Decimal

import pytest

from app.core.config import Settings
from app.db.base import Context
from app.domain.errors import Conflict, Forbidden, Invalid, SegregationOfDuties
from app.security import passwords
from app.security.tokens import SecretBox
from app.services.admin import ModuleService, RoleService, SignatureService, UserService
from app.services.auth import AuthService
from app.services.common import Pending
from app.services.production import ProductionService
from app.services.tasks import TaskService
from app.services.warehouse import WarehouseService
from tests.pgutil import migrate, requires_pg
from tests.pgwire import WireTxFactory
from tests.test_services import make_tx
from tests.test_training_library import PW, first_sign_in, person, switch_on

pytestmark = requires_pg
DB = "ardva_streamctest"
SIG = {"signature": {"password": PW, "code": None}}
TODAY = dt.date.today()


class W:
    pass


@pytest.fixture(scope="module")
def w():
    return world(DB)


def world(dbname: str) -> W:
    """A migrated database with one company, both modules on and a person per duty."""
    migrate(dbname)
    x = W()
    settings = Settings(secret_box_key=base64.b64encode(os.urandom(32)).decode(),
                        badge_pepper=base64.b64encode(os.urandom(32)).decode())
    x.tx = make_tx("ardva_app", dbname)
    x.auth = AuthService(x.tx, SecretBox(settings.secret_box_key), settings)
    x.sig = SignatureService()
    x.modules = ModuleService(x.auth, x.sig)
    x.wh = WarehouseService(x.auth, x.sig)
    x.pr = ProductionService(x.auth, x.sig)
    x.tasks = TaskService(None, None, [x.wh, x.pr])
    x.users, x.roles = UserService(), RoleService()
    temp = passwords.temporary_password()
    with WireTxFactory(dbname, "ardva_platform")(Context()) as db:
        x.tenant = db.sql("SELECT core.provision_tenant('ALPHA', 'Demo Company Alpha (test)', 'cloud', 'pharma', "
                          "'Africa/Nairobi', true, 'admin.alpha', 'Alpha Admin', 'a@alpha.test', $1, 'Test Staff') AS t",
                          passwords.hash_password(temp))[0]["t"]
    with WireTxFactory(dbname, "postgres")(Context(tenant_id=x.tenant, actor="Test harness", reason="Set-up")) as db:
        db.sql("UPDATE core.tenant_setting SET mfa_required = false")
    x.admin = first_sign_in(x, "admin.alpha", temp)
    assert switch_on(x, "warehouse")["roles_added"] == 9
    assert switch_on(x, "production")["roles_added"] == 8
    x.store, x.store_id = person(x, "store.one", "Store One", ["warehouse_operator", "material_controller"])
    x.store2, _ = person(x, "store.two", "Store Two", ["warehouse_operator"])
    x.qa, x.qa_id = person(x, "qa.one", "QA One", ["qa_lot_release", "qa_batch_release"])
    x.witness, _ = person(x, "witness.one", "Witness One", ["controlled_witness"])
    x.analyst, _ = person(x, "analyst.one", "Analyst One", ["qc_analyst"])
    x.reviewer, _ = person(x, "reviewer.one", "Reviewer One", ["qc_reviewer"])
    x.op, _ = person(x, "operator.one", "Operator One", ["production_operator"])
    x.sup, _ = person(x, "supervisor.one", "Supervisor One", ["production_supervisor"])
    return x


def create(w, token, svc, rtype, **data):
    with w.auth.request(token) as (db, st):
        return svc.create(db, st.principal, rtype, data)


def get(w, svc, kind, rid, token=None):
    with w.auth.request(token or w.qa) as (db, st):
        return svc.get(db, st.principal, kind, rid)


def act(w, token, svc, kind, rid, action, **data):
    pending = Pending()
    with w.auth.request(token) as (db, st):
        if "row_version" not in data and "child_id" not in data:
            data["row_version"] = svc.get(db, st.principal, kind, rid)["record"]["row_version"]
        out = svc.act(db, st, kind, rid, action, data, pending)
    pending.raise_if_any()
    return out


def approved_spec(w, code, subject, tests):
    s = create(w, w.reviewer, w.pr, "specs", code=code, subject=subject, tests=tests)
    act(w, w.qa, w.pr, "specs", s["id"], "approve", **SIG)
    return s


def test_01_materials_and_receipt(w):
    for code, name, kind, unit, controlled in (("PARA-API", "Paracetamol", "active_substance", "kg", False),
                                                ("PARA-500", "Paracetamol 500 mg tablets", "finished", "packs", False),
                                                ("MORPH-API", "Morphine sulfate", "active_substance", "g", True)):
        create(w, w.store, w.wh, "materials", code=code, name=name, kind=kind, unit=unit, storage="Below 25 °C",
               shelf_life_months=24, controlled=controlled)
    with pytest.raises(Invalid):
        create(w, w.store, w.wh, "materials", code="PARA-API", name="Again", kind="excipient", unit="kg",
               shelf_life_months=12, controlled=False)
    w.lot = create(w, w.store, w.wh, "lots", material_code="PARA-API", supplier_name="API Maker Ltd", supplier_lot="S-77",
                   received_qty=Decimal("100"), expiry_date=TODAY + dt.timedelta(days=700), location="Q-01")
    rec = get(w, w.wh, "lots", w.lot["id"])["record"]
    assert rec["status"] == "quarantine" and rec["balance"] == 100 and w.lot["number"].startswith(f"LOT-{TODAY.year}-")
    with pytest.raises(Conflict) as e:
        act(w, w.store, w.wh, "lots", w.lot["id"], "issue", quantity=Decimal("1"), reference="B-0")
    assert e.value.code == "lot_not_released"
    with w.auth.request(w.qa) as (db, st):
        assert [x["number"] for x in w.tasks.for_user(db, st.principal)["lots_to_release"]] == [w.lot["number"]]
    with pytest.raises(Conflict) as e:
        act(w, w.qa, w.wh, "lots", w.lot["id"], "release", note="CoA reviewed", **SIG)
    assert e.value.code == "qc_needed", "with the lab on, a lot needs an approved QC sample"


def test_02_sample_oos_and_retest(w):
    approved_spec(w, "SPEC-PARA", "Paracetamol API", [{"name": "Assay", "unit": "%", "min": 99, "max": 101, "method": "HPLC-01"},
                                                      {"name": "Appearance", "expected": "White powder"}])
    s = create(w, w.analyst, w.pr, "samples", spec_code="SPEC-PARA", source_kind="lot", source_ref=w.lot["number"], sampled_at=None)
    out = act(w, w.analyst, w.pr, "samples", s["id"], "enter_result", test_key="assay", value=Decimal("97.5"))
    assert out["within_spec"] is False and out["oos"].startswith("OOS-")
    act(w, w.analyst, w.pr, "samples", s["id"], "enter_result", test_key="appearance", text_value="white powder")
    with pytest.raises(Exception, match="OOS"):
        act(w, w.analyst, w.pr, "samples", s["id"], "submit")
    oos_id = next(r["oos_id"] for r in get(w, w.pr, "samples", s["id"])["children"]["results"] if r["test_key"] == "assay")
    act(w, w.analyst, w.pr, "oos", oos_id, "phase1", phase1="Worksheet shows a dilution error (10 ml flask used instead of 20 ml)",
        assignable_cause=True, conclusion="Laboratory error; repeat the test")
    with pytest.raises(Forbidden):
        act(w, w.analyst, w.pr, "oos", oos_id, "approve", **SIG)
    act(w, w.qa, w.pr, "oos", oos_id, "approve", **SIG)
    act(w, w.analyst, w.pr, "samples", s["id"], "enter_result", test_key="assay", value=Decimal("99.8"))
    act(w, w.analyst, w.pr, "samples", s["id"], "submit")
    with w.auth.request(w.reviewer) as (db, st):
        assert [x["number"] for x in w.tasks.for_user(db, st.principal)["samples_to_review"]] == [s["number"]]
    act(w, w.reviewer, w.pr, "samples", s["id"], "review", approve=True, review_note=None, **SIG)
    got = get(w, w.pr, "samples", s["id"])
    assert got["record"]["status"] == "approved"
    assert [r["status"] for r in got["children"]["results"] if r["test_key"] == "assay"] == ["invalidated", "valid"]


def test_03_lot_released_on_the_sample(w):
    with pytest.raises(Forbidden):  # the receiver has no right to release
        act(w, w.store, w.wh, "lots", w.lot["id"], "release", note="CoA reviewed", **SIG)
    act(w, w.qa, w.wh, "lots", w.lot["id"], "release", note="Certificate of analysis reviewed", **SIG)
    rec = get(w, w.wh, "lots", w.lot["id"])["record"]
    assert rec["status"] == "released" and "approved" in rec["release_basis"]


def test_04_batch_record_from_master_to_release(w):
    m = create(w, w.sup, w.pr, "mbrs", code="PARA-500", product="Paracetamol 500 mg tablets", batch_size=Decimal("1000"),
               unit="packs", steps=[{"instruction": "Dispense paracetamol", "kind": "material", "material_code": "PARA-API",
                                     "qty": 50, "unit": "kg"},
                                    {"instruction": "Granulate for 10 minutes", "kind": "check"},
                                    {"instruction": "Tablet weight", "kind": "value", "unit": "mg", "min": 540, "max": 560}])
    with pytest.raises(Invalid):  # not approved yet
        create(w, w.op, w.pr, "batches", mbr_code="PARA-500", planned_qty=None)
    act(w, w.qa, w.pr, "mbrs", m["id"], "approve", **SIG)
    b = create(w, w.op, w.pr, "batches", mbr_code="PARA-500", planned_qty=None)
    w.batch = b
    act(w, w.op, w.pr, "batches", b["id"], "clearance", clearance_note="Line empty, previous product removed, labels checked")
    with pytest.raises(Forbidden):  # an operator does not verify
        act(w, w.op, w.pr, "batches", b["id"], "verify_clearance", **SIG)
    act(w, w.sup, w.pr, "batches", b["id"], "verify_clearance", **SIG)
    steps = get(w, w.pr, "batches", b["id"])["children"]["steps"]
    with pytest.raises(Invalid):
        act(w, w.op, w.pr, "batches", b["id"], "record_step", child_id=steps[0]["id"], row_version=1, value=Decimal("50"),
            lot_number="LOT-NOPE")
    act(w, w.op, w.pr, "batches", b["id"], "record_step", child_id=steps[0]["id"], row_version=1, value=Decimal("50.0"),
        lot_number=w.lot["number"])
    assert get(w, w.wh, "lots", w.lot["id"])["record"]["balance"] == 50, "dispensing issues the lot from the warehouse"
    act(w, w.op, w.pr, "batches", b["id"], "record_step", child_id=steps[1]["id"], row_version=1, confirmed=True)
    with pytest.raises(Invalid) as e:
        act(w, w.op, w.pr, "batches", b["id"], "record_step", child_id=steps[2]["id"], row_version=1, value=Decimal("575"))
    assert e.value.code == "deviation_needed"
    act(w, w.op, w.pr, "batches", b["id"], "record_step", child_id=steps[2]["id"], row_version=1, value=Decimal("551"))
    with pytest.raises(Conflict):
        act(w, w.op, w.pr, "batches", b["id"], "complete", yield_qty=Decimal("980"), deviations=[])
    act(w, w.sup, w.pr, "batches", b["id"], "verify_step", child_id=steps[0]["id"], **SIG)
    act(w, w.op, w.pr, "batches", b["id"], "complete", yield_qty=Decimal("980"), deviations=[])
    with pytest.raises(Conflict) as e:
        act(w, w.qa, w.pr, "batches", b["id"], "release", release=True, release_note="Record reviewed", **SIG)
    assert e.value.code == "qc_needed"
    approved_spec(w, "SPEC-P500", "Paracetamol 500 mg tablets", [{"name": "Dissolution", "unit": "%", "min": 80}])
    s = create(w, w.analyst, w.pr, "samples", spec_code="SPEC-P500", source_kind="batch", source_ref=b["number"], sampled_at=None)
    act(w, w.analyst, w.pr, "samples", s["id"], "enter_result", test_key="dissolution", value=Decimal("92"))
    act(w, w.analyst, w.pr, "samples", s["id"], "submit")
    act(w, w.reviewer, w.pr, "samples", s["id"], "review", approve=True, review_note=None, **SIG)
    act(w, w.qa, w.pr, "batches", b["id"], "release", release=True, release_note="Record reviewed; QC approved", **SIG)
    assert get(w, w.pr, "batches", b["id"])["record"]["status"] == "released"
    with w.auth.request(w.qa) as (db, st):
        assert [r["value"] for r in w.pr.trend(db, st.principal, "PARA-500", 3)] == [Decimal("551")]


def test_05_finished_product_shipped_first_expiry_first(w):
    lots = []
    for days in (500, 300):
        lot = create(w, w.store, w.wh, "lots", material_code="PARA-500", supplier_name="Own production",
                     supplier_lot=w.batch["number"], received_qty=Decimal("20"), expiry_date=TODAY + dt.timedelta(days=days),
                     location="FG-01")
        act(w, w.qa, w.wh, "lots", lot["id"], "release", note=None, **SIG)
        lots.append(lot)
    d = create(w, w.store, w.wh, "dispatches", customer="Pharmacy One", order_ref="PO-17", material_code="PARA-500",
               quantity=Decimal("30"))
    with pytest.raises(Conflict):
        act(w, w.store, w.wh, "dispatches", d["id"], "ship")
    out = act(w, w.store, w.wh, "dispatches", d["id"], "pick")
    assert [x["lot"] for x in out["lines"]] == [lots[1]["number"], lots[0]["number"]], "earliest expiry first"
    act(w, w.store, w.wh, "dispatches", d["id"], "ship")
    assert get(w, w.wh, "lots", lots[1]["id"])["record"]["balance"] == 0
    assert get(w, w.wh, "lots", lots[0]["id"])["children"]["dispatched"][0]["customer"] == "Pharmacy One"
    d2 = create(w, w.store, w.wh, "dispatches", customer="Pharmacy Two", order_ref="", material_code="PARA-500",
                quantity=Decimal("20"))
    with pytest.raises(Conflict) as e:  # only 10 packs are left
        act(w, w.store, w.wh, "dispatches", d2["id"], "pick")
    assert e.value.code == "insufficient_stock"


def test_06_controlled_substances_are_witnessed(w):
    lot = create(w, w.store, w.wh, "lots", material_code="MORPH-API", supplier_name="CD Supplier", supplier_lot="M-1",
                 received_qty=Decimal("50"), expiry_date=TODAY + dt.timedelta(days=300), location="CD-SAFE")
    mv = get(w, w.wh, "lots", lot["id"])["children"]["movements"][0]
    assert mv["needs_witness"] and mv["witnessed_at"] is None
    with w.auth.request(w.witness) as (db, st):
        assert [m["lot_number"] for m in w.tasks.for_user(db, st.principal)["movements_to_witness"]] == [lot["number"]]
    with pytest.raises(Forbidden):
        act(w, w.store, w.wh, "lots", lot["id"], "witness", child_id=mv["id"], **SIG)
    act(w, w.witness, w.wh, "lots", lot["id"], "witness", child_id=mv["id"], **SIG)
    assert get(w, w.wh, "lots", lot["id"])["children"]["movements"][0]["witness_name"] == "Witness One"


def test_07_count_difference_needs_a_second_person(w):
    act(w, w.store, w.wh, "lots", w.lot["id"], "count", counted_qty=Decimal("49.5"))
    c = get(w, w.wh, "lots", w.lot["id"])["children"]["counts"][0]
    assert c["status"] == "open" and c["difference"] == Decimal("-0.5")
    with pytest.raises(SegregationOfDuties):
        act(w, w.store, w.wh, "lots", w.lot["id"], "resolve_count", child_id=c["id"], row_version=c["row_version"], adjust=True,
            reason="Spillage during dispensing")
    with w.auth.request(w.store2) as (db, st):
        assert len(w.tasks.for_user(db, st.principal)["counts_to_resolve"]) == 1
    act(w, w.store2, w.wh, "lots", w.lot["id"], "resolve_count", child_id=c["id"], row_version=c["row_version"], adjust=True,
        reason="Spillage during dispensing, reported")
    assert get(w, w.wh, "lots", w.lot["id"])["record"]["balance"] == Decimal("49.5")
