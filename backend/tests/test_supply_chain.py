"""The second part of the warehouse against a real PostgreSQL, through the API's own request models: locations, purchasing, receiving
and inspection, requisitions and reservations, returns, stocktakes, customers, orders, dispatch, delivery, invoices and
traceability. Every control is also tried from the side: by the wrong person, out of turn, on another screen, and at the same time."""

from __future__ import annotations

import base64
import datetime as dt
import os
import threading
from decimal import Decimal as D

import pytest

from app.api.v1 import warehouse as api
from app.core.config import Settings
from app.db.base import Context
from app.domain.errors import DomainError, Forbidden, Invalid
from app.security import passwords
from app.security.tokens import SecretBox
from app.services.admin import ModuleService, RoleService, SignatureService, UserService
from app.services.auth import AuthService
from app.services.common import Pending
from app.services.production import ProductionService
from app.services.quality_records import QualityRecordsService
from app.services.supply_insight import read_code
from app.services.warehouse import WarehouseService
from tests.pgutil import migrate, requires_pg
from tests.pgwire import WireTxFactory
from tests.test_services import make_tx
from tests.test_training_library import PW, first_sign_in, person, switch_on

pytestmark = requires_pg
DB = "ardva_supplytest"
SIG = {"signature": {"password": PW, "code": None}}
TODAY = dt.date.today()
SOON, LATER = TODAY + dt.timedelta(days=200), TODAY + dt.timedelta(days=700)
CHECKS = dict(packaging_intact=True, labels_match=True, quantity_right=True, certificate_received=True, transport_right=True)


class W:
    pass


@pytest.fixture(scope="module")
def w():
    migrate(DB)
    x = W()
    settings = Settings(secret_box_key=base64.b64encode(os.urandom(32)).decode(), badge_pepper=base64.b64encode(os.urandom(32)).decode())
    x.tx = make_tx("ardva_app", DB)
    x.auth, x.sig = AuthService(x.tx, SecretBox(settings.secret_box_key), settings), SignatureService()
    x.modules, x.users, x.roles = ModuleService(x.auth, x.sig), UserService(), RoleService()
    x.wh, x.pr, x.q = WarehouseService(x.auth, x.sig), ProductionService(x.auth, x.sig), QualityRecordsService(x.auth, x.sig)
    temp = passwords.temporary_password()
    with WireTxFactory(DB, "ardva_platform")(Context()) as db:
        x.tenant = db.sql("SELECT core.provision_tenant('ALPHA', 'Demo Company Alpha (test)', 'cloud', 'pharma', 'Africa/Nairobi', true, 'admin.alpha', "
                          "'Alpha Admin', 'a@alpha.test', $1, 'Test Staff') AS t", passwords.hash_password(temp))[0]["t"]
    with WireTxFactory(DB, "postgres")(Context(tenant_id=x.tenant, actor="Test harness", reason="Set-up")) as db:
        db.sql("UPDATE core.tenant_setting SET mfa_required = false")
    x.admin = first_sign_in(x, "admin.alpha", temp)
    switch_on(x, "quality")
    assert switch_on(x, "warehouse")["roles_added"] == 9
    x.store, x.store_id = person(x, "store.one", "Store One", ["warehouse_operator", "material_controller"])
    x.store2, _ = person(x, "store.two", "Store Two", ["warehouse_operator", "material_controller"])
    x.qa, _ = person(x, "qa.one", "QA One", ["qa_lot_release", "qa_decision_maker", "complaint_handler"])
    x.qa2, _ = person(x, "qa.two", "QA Two", ["qa_specialist", "complaint_handler"])
    x.asker, _ = person(x, "asker.one", "Asker One", ["material_requester"])
    x.buyer, _ = person(x, "buyer.one", "Buyer One", ["purchasing_officer"])
    x.seller, _ = person(x, "seller.one", "Seller One", ["sales_officer"])
    x.clerk, _ = person(x, "clerk.one", "Clerk One", ["invoicing_officer"])
    x.boss, _ = person(x, "boss.one", "Boss One", ["supply_manager"])
    return x


def new(w, token, kind, /, **data):
    with w.auth.request(token) as (db, st):
        return w.wh.create(db, st.principal, kind, api.CREATE[kind].model_validate(data).model_dump())


def get(w, kind, rid, token=None):
    with w.auth.request(token or w.boss) as (db, st):
        return w.wh.get(db, st.principal, kind, rid)


def act(w, token, kind, rid, action, /, **data):
    model, pending = api.STEPS[(kind, action)], Pending()
    if "row_version" in model.model_fields and "row_version" not in data:
        data["row_version"] = get(w, kind, rid)["record"]["row_version"]
    with w.auth.request(token) as (db, st):
        out = w.wh.act(db, st, kind, rid, action, model.model_validate(data).model_dump(), pending)
    pending.raise_if_any()
    return out


def refused(code, fn, /, *args, **kw):
    with pytest.raises(DomainError) as e:
        fn(*args, **kw)
    assert e.value.code == code, f"{e.value.code}: {e.value}"


def lot(w, material, qty, *, expiry=LATER, location="Q-01", release=True, to="A-01", **more):
    x = new(w, w.store, "lots", material_code=material, supplier_lot=more.pop("supplier_lot", "S-1"), received_qty=D(qty), expiry_date=expiry, location=location, **more)
    if release:
        act(w, w.qa, "lots", x["id"], "release", note="Certificate reviewed", **SIG)
        act(w, w.store, "lots", x["id"], "transfer", location=to)
    return x


def balance(w, rid):
    r = get(w, "lots", rid)["record"]
    return tuple(int(r[k]) for k in ("balance", "reserved", "available"))


def test_01_who_may_do_what_and_see_what(w):
    for code, name, kind, unit in (("PARA-API", "Paracetamol", "active_substance", "kg"), ("LACT", "Lactose", "excipient", "kg"), ("PARA-500", "Paracetamol 500 mg", "finished", "packs"),
                                   ("IBU-400", "Ibuprofen 400 mg", "finished", "packs")):
        x = new(w, w.store, "materials", code=code, name=name, kind=kind, unit=unit, shelf_life_months=24)
        setattr(w, code.replace("-", "_").lower(), x["id"])
    with pytest.raises(Forbidden):
        new(w, w.asker, "locations", code="A-01", name="Shelf A", zone="released")
    with pytest.raises(Forbidden):
        new(w, w.store, "customers", name="City Pharmacy", kind="pharmacy", address="Main Road 1")
    with pytest.raises(Forbidden), w.auth.request(w.store) as (db, st):
        w.wh.records(db, st.principal, "invoices")
    with w.auth.request(w.store) as (db, st):
        assert "stock_value" not in w.wh.overview(db, st.principal) and "stock_value" not in w.wh.stock(db, st.principal)[0]
    with w.auth.request(w.boss) as (db, st):
        assert "stock_value" in w.wh.overview(db, st.principal) and "stock_value" in w.wh.stock(db, st.principal)[0]


def test_02_settings_and_currency(w):
    refused("currency_needed", act, w, w.boss, "materials", w.para_500, "set_price", unit_price=D("10"))
    with w.auth.request(w.boss) as (db, st):
        s = w.wh.settings(db, st.principal)
        data = dict(row_version=s["row_version"], currency="KES", require_purchase_order=False, require_requisition=False, require_sales_order=False, over_receipt_pct=D("5"), reason="First set-up")
        w.wh.save_settings(db, st.principal, data)
    with pytest.raises(Forbidden), w.auth.request(w.store) as (db, st):
        w.wh.save_settings(db, st.principal, data)
    act(w, w.boss, "materials", w.para_500, "set_price", unit_price=D("10.50"))
    with pytest.raises(DomainError), w.auth.request(w.boss) as (db, st):
        w.wh.save_settings(db, st.principal, {**data, "row_version": s["row_version"] + 1, "currency": "USD"})


def test_03_locations_follow_status_and_storage(w):
    first = lot(w, "LACT", 5, location="any shelf", release=False)  # before the register: free text, as before
    for code, zone, more in (("Q-01", "quarantine", {}), ("A-01", "released", {}), ("R-01", "rejected", {}), ("COLD", "general", {"storage_class": "cold"}), ("S-01", "general", {"capacity": 1}),
                             ("RET", "returns", {})):
        new(w, w.store, "locations", code=code, name=f"Area {code}", zone=zone, **more)
    with pytest.raises(DomainError):
        lot(w, "LACT", 5, location="nowhere", release=False)
    with pytest.raises(DomainError):  # goods in quarantine do not go on a shelf for released stock
        act(w, w.store, "lots", first["id"], "transfer", location="A-01")
    act(w, w.store, "lots", first["id"], "transfer", location="q-01")
    assert get(w, "lots", first["id"])["record"]["location"] == "Q-01"
    act(w, w.store, "materials", w.lact, "planning", storage_class="ambient", reorder_level=D(50), max_stock=D(200), lead_time_days=20, reason="Levels set")
    with pytest.raises(DomainError):
        act(w, w.store, "lots", first["id"], "transfer", location="COLD")
    act(w, w.store, "lots", first["id"], "transfer", location="S-01")
    with pytest.raises(DomainError):
        lot(w, "PARA-API", 1, location="S-01", release=False)
    loc = next(r for r in _list(w, "locations") if r["number"] == "S-01")
    with pytest.raises(DomainError):  # not while stock is there
        act(w, w.store, "locations", loc["id"], "update", name="Area", zone="rejected", active=True, reason="New use")
    act(w, w.qa, "lots", first["id"], "reject", reason="Wrong material", **SIG)
    refused("lot_not_released", act, w, w.store, "lots", first["id"], "issue", quantity=D(1), reference="B-1")
    act(w, w.store, "lots", first["id"], "transfer", location="R-01")


def _list(w, kind, token=None, **kw):
    with w.auth.request(token or w.boss) as (db, st):
        return w.wh.records(db, st.principal, kind, **kw)


def qrecord(w, token, kind, /, **data):
    with w.auth.request(token) as (db, st):
        return w.q.create(db, st.principal, kind, data)


def qact(w, token, kind, rid, action, /, **data):
    pending = Pending()
    with w.auth.request(token) as (db, st):
        data.setdefault("row_version", w.q.get(db, st.principal, kind, rid)["record"]["row_version"])
        out = w.q.act(db, st, kind, rid, action, data, pending)
    pending.raise_if_any()
    return out


def supplier(w, name):
    s = qrecord(w, w.qa2, "suppliers", name=name, kind="active_substance", address="Industrial Road", materials="API", risk="medium")
    qact(w, w.qa, "suppliers", s["id"], "approve", conditional=False, qualification_basis="Questionnaire and CoA review", quality_agreement_on=TODAY, conditions=None, next_review=LATER, **SIG)
    return s["id"]


def test_04_buying_from_approved_suppliers_only(w):
    w.vendor, w.vendor2 = supplier(w, "API Maker Ltd"), supplier(w, "Other Maker Ltd")
    unknown = qrecord(w, w.qa2, "suppliers", name="Unknown Ltd", kind="active_substance", address="Somewhere", materials="API", risk="medium")["id"]
    with pytest.raises(DomainError):  # not by typing its name on the old screen either
        new(w, w.store, "lots", material_code="LACT", supplier_name="unknown ltd", received_qty=D(1), location="Q-01")
    with pytest.raises(DomainError):
        new(w, w.store, "receipts", supplier_id=unknown, lines=[dict(material_id=w.lact, received_qty=D(1), location="Q-01")])
    act(w, w.buyer, "materials", w.para_api, "propose_source", supplier_id=w.vendor, manufacturer="Maker plant 2")
    src = get(w, "materials", w.para_api)["children"]["sources"][0]
    with pytest.raises(Forbidden):
        act(w, w.buyer, "materials", w.para_api, "approve_source", child_id=src["id"], **SIG)
    act(w, w.qa, "materials", w.para_api, "approve_source", child_id=src["id"], **SIG)

    ask = new(w, w.store, "purchase_requests", material_id=w.para_api, quantity=D(100), needed_on=SOON, justification="Stock is low")
    with pytest.raises(DomainError):  # not approved yet
        new(w, w.buyer, "purchase_orders", supplier_id=w.vendor, expected_on=SOON, lines=[dict(material_id=w.para_api, quantity=D(100), unit_price=D(8), request_id=ask["id"])])
    act(w, w.boss, "purchase_requests", ask["id"], "approve")
    wrong = new(w, w.buyer, "purchase_orders", supplier_id=w.vendor2, expected_on=SOON, lines=[dict(material_id=w.para_api, quantity=D(100), unit_price=D(8), request_id=ask["id"])])
    act(w, w.buyer, "purchase_orders", wrong["id"], "submit")
    with pytest.raises(DomainError, match="source"):
        act(w, w.boss, "purchase_orders", wrong["id"], "approve", **SIG)
    act(w, w.buyer, "purchase_orders", wrong["id"], "cancel", reason="Wrong supplier")
    assert get(w, "purchase_requests", ask["id"])["record"]["status"] == "approved", "the request can be ordered again"

    po = w.po = new(w, w.buyer, "purchase_orders", supplier_id=w.vendor, expected_on=SOON,
                    lines=[dict(material_id=w.para_api, quantity=D(90), unit_price=D(8), request_id=ask["id"]), dict(material_id=w.lact, quantity=D(50), unit_price=D(2))])
    act(w, w.buyer, "purchase_orders", po["id"], "update", expected_on=SOON, lines=[dict(material_id=w.para_api, quantity=D(100), unit_price=D(8), request_id=ask["id"]),
                                                                                    dict(material_id=w.lact, quantity=D(50), unit_price=D(2))])
    assert get(w, "purchase_requests", ask["id"])["record"]["status"] == "ordered"
    refused("order_not_approved", act, w, w.store, "purchase_orders", po["id"], "receive", lines=[dict(material_id=w.lact, received_qty=D(1), location="Q-01")])
    act(w, w.buyer, "purchase_orders", po["id"], "submit")
    with pytest.raises(Forbidden):
        act(w, w.buyer, "purchase_orders", po["id"], "approve", **SIG)
    act(w, w.boss, "purchase_orders", po["id"], "approve", **SIG)
    rec = get(w, "purchase_orders", po["id"])
    assert rec["record"]["order_value"] == 900 and rec["signatures"]
    assert "order_value" not in get(w, "purchase_orders", po["id"], w.store)["record"], "prices only with trade.read"
    assert "unit_price" not in get(w, "purchase_orders", po["id"], w.store)["children"]["lines"][0]


def test_05_delivery_in_parts_inspected_by_a_second_person(w):
    refused("not_ordered", act, w, w.store, "purchase_orders", w.po["id"], "receive", lines=[dict(material_id=w.para_500, received_qty=D(1), location="Q-01")])
    first = act(w, w.store, "purchase_orders", w.po["id"], "receive", delivery_note="DN-1", lines=[
        dict(material_id=w.para_api, received_qty=D(60), supplier_lot="API-1", expiry_date=LATER, containers=3, location="Q-01"),
        dict(material_id=w.lact, received_qty=D(50), supplier_lot="LAC-1", expiry_date=LATER, retest_date=SOON, location="Q-01")])
    assert get(w, "purchase_orders", w.po["id"])["record"]["status"] == "approved", "40 kg are still to come"
    lots = {x["material_code"]: x for x in get(w, "receipts", first["receipt_id"])["children"]["lots"]}
    w.api_lot, w.lac_lot = lots["PARA-API"]["id"], lots["LACT"]["id"]
    assert get(w, "lots", w.api_lot)["record"]["unit_cost"] == 8 and "unit_cost" not in get(w, "lots", w.api_lot, w.store)["record"]
    refused("inspection_needed", act, w, w.qa, "lots", w.api_lot, "release", note="Certificate reviewed", **SIG)
    refused("segregation_of_duties", act, w, w.store, "receipts", first["receipt_id"], "inspect", **CHECKS)
    with pytest.raises(Invalid):  # what was wrong is said
        act(w, w.store2, "receipts", first["receipt_id"], "inspect", **{**CHECKS, "packaging_intact": False})
    act(w, w.store2, "receipts", first["receipt_id"], "inspect", **CHECKS)
    for x in (w.api_lot, w.lac_lot):
        act(w, w.qa, "lots", x, "release", note="Certificate reviewed", **SIG)
        act(w, w.store, "lots", x, "transfer", location="A-01")
    with pytest.raises(DomainError):  # 40 left and 5 % more allowed
        act(w, w.store, "purchase_orders", w.po["id"], "receive", lines=[dict(material_id=w.para_api, received_qty=D(46), location="Q-01")])
    act(w, w.store, "purchase_orders", w.po["id"], "receive", lines=[dict(material_id=w.para_api, received_qty=D(42), supplier_lot="API-2", expiry_date=SOON, location="Q-01")])
    assert get(w, "purchase_orders", w.po["id"])["record"]["status"] == "received"
    w.api_lot2 = next(x["id"] for x in get(w, "materials", w.para_api)["children"]["lots"] if x["status"] == "quarantine")


def test_06_requisition_reserve_issue_return(w):
    refused("segregation_of_duties", _own_requisition, w)
    q = w.req = new(w, w.asker, "requisitions", purpose="laboratory", needed_on=SOON, lines=[dict(material_id=w.para_api, quantity=D(20)), dict(material_id=w.lact, quantity=D(70))])
    refused("requisition_not_approved", act, w, w.store, "requisitions", q["id"], "reserve")
    act(w, w.store, "requisitions", q["id"], "approve", **SIG)
    out = act(w, w.store, "requisitions", q["id"], "reserve")
    assert out["short"] == [{"material": "LACT", "short": "20.000", "unit": "kg"}] or out["short"][0]["material"] == "LACT"
    assert balance(w, w.api_lot) == (60, 20, 40) and balance(w, w.lac_lot) == (50, 50, 0)
    # what is reserved is not issued to somebody else, on the old screen or by direct entry
    refused("stock_reserved", act, w, w.store, "lots", w.api_lot, "issue", quantity=D(41), reference="Other work")
    with pytest.raises(DomainError, match="reserved"), w.auth.request(w.store) as (db, st):
        db.must("add_movement", lot_id=w.api_lot, kind="issue", quantity=D(-41), location=None, reference="x", reason=None, by_id=st.principal.user_id, requisition_line_id=None)
    rows = {r["material_code"]: r for r in get(w, "requisitions", q["id"])["children"]["reservations"]}
    act(w, w.store, "requisitions", q["id"], "issue", child_id=rows["PARA-API"]["id"], quantity=D(15))
    assert balance(w, w.api_lot) == (45, 5, 40)
    with pytest.raises(Invalid):
        act(w, w.store, "requisitions", q["id"], "issue", child_id=rows["PARA-API"]["id"], quantity=D(6))
    refused("still_reserved", act, w, w.store, "requisitions", q["id"], "close")
    act(w, w.store, "requisitions", q["id"], "give_back", child_id=rows["PARA-API"]["id"], reason="Less was needed")
    assert balance(w, w.api_lot) == (45, 0, 45)
    refused("record_locked", act, w, w.store, "requisitions", q["id"], "issue", child_id=rows["PARA-API"]["id"])
    act(w, w.store, "requisitions", q["id"], "issue", child_id=rows["LACT"]["id"])
    refused("more_than_issued", act, w, w.store, "requisitions", q["id"], "return", lot_id=w.api_lot, quantity=D(16), reason="Not used")
    act(w, w.store, "requisitions", q["id"], "return", lot_id=w.api_lot, quantity=D(5), reason="Unopened drum")
    back = act(w, w.store, "requisitions", q["id"], "return", lot_id=w.api_lot, quantity=D(4), opened=True, location="RET", reason="Opened drum")
    child = get(w, "lots", back["lot_id"])["record"]
    assert child["status"] == "quarantine" and child["parent_number"] and child["supplier_lot"] == "API-1" and balance(w, w.api_lot)[0] == 50
    refused("more_than_issued", act, w, w.store, "requisitions", q["id"], "return", lot_id=w.api_lot, quantity=D(7), reason="Too much")
    line = next(x for x in get(w, "requisitions", q["id"])["children"]["lines"] if x["material_code"] == "PARA-API")
    assert (line["issued"], line["returned"]) == (15, 9)
    act(w, w.store, "requisitions", q["id"], "close")
    with pytest.raises(DomainError):  # nothing more on a closed requisition
        act(w, w.store, "requisitions", q["id"], "return", lot_id=w.api_lot, quantity=D(1), reason="Late")


def _own_requisition(w):
    person_both, _ = person(w, "both.one", "Both One", ["material_requester", "material_controller"])
    q = new(w, person_both, "requisitions", purpose="other", needed_on=SOON, lines=[dict(material_id=w.lact, quantity=D(1))])
    act(w, person_both, "requisitions", q["id"], "approve", **SIG)


def test_07_first_expiry_first_and_returns_on_the_lot_screen(w):
    act(w, w.store2, "receipts", next(r["id"] for r in _list(w, "receipts", open_only=True)), "inspect", **CHECKS)
    act(w, w.qa, "lots", w.api_lot2, "release", note="Certificate reviewed", **SIG)
    act(w, w.store, "lots", w.api_lot2, "transfer", location="A-01")
    refused("not_first_expiry", act, w, w.store, "lots", w.api_lot, "issue", quantity=D(1), reference="Trial")
    act(w, w.store, "lots", w.api_lot, "issue", quantity=D(1), reference="Trial", reason="Same lot as the first part of the trial")
    refused("more_than_issued", act, w, w.store, "lots", w.api_lot2, "return", quantity=D(1), reason="Found on the shelf")
    act(w, w.store, "lots", w.api_lot, "return", quantity=D(1), reason="Not used")


def test_08_no_way_round_when_a_requisition_is_required(w):
    with w.auth.request(w.boss) as (db, st):
        s = w.wh.settings(db, st.principal)
        w.wh.save_settings(db, st.principal, {**s, "require_requisition": True, "require_purchase_order": True, "require_sales_order": True, "reason": "Orders from now on"})
    refused("requisition_needed", act, w, w.store, "lots", w.api_lot2, "issue", quantity=D(1), reference="B-1")
    with pytest.raises(DomainError), w.auth.request(w.store) as (db, st):
        db.must("add_movement", lot_id=w.api_lot2, kind="issue", quantity=D(-1), location=None, reference="x", reason=None, by_id=st.principal.user_id, requisition_line_id=None)
    with pytest.raises(DomainError):
        lot(w, "PARA-API", 1, release=False)
    with pytest.raises(DomainError):
        new(w, w.store, "dispatches", customer="Anyone", material_code="PARA-500", quantity=D(1))


def test_09_two_people_cannot_take_the_same_stock(w):
    """Eight requests for 25 kg at the same moment, for less than that: no lot is ever promised twice."""
    ids = []
    for _ in range(8):
        q = new(w, w.asker, "requisitions", purpose="other", needed_on=SOON, lines=[dict(material_id=w.para_api, quantity=D(25))])
        act(w, w.store, "requisitions", q["id"], "approve", **SIG)
        ids.append(q["id"])
    before = balance(w, w.api_lot)[2] + balance(w, w.api_lot2)[2]
    assert before == 92
    errors = []

    def go(i, token):
        try:
            act(w, token, "requisitions", i, "reserve")
        except DomainError as e:
            errors.append(e.code)
    threads = [threading.Thread(target=go, args=(i, t)) for i, t in zip(ids, [w.store, w.store2] * 4, strict=True)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    held = [balance(w, x) for x in (w.api_lot, w.api_lot2)]
    assert all(b >= r >= 0 and a == b - r for b, r, a in held), held
    assert sum(r for _, r, _ in held) <= before
    for i in ids:
        for r in get(w, "requisitions", i)["children"]["reservations"]:
            act(w, w.store, "requisitions", i, "give_back", child_id=r["id"], reason="Test over")
        act(w, w.store, "requisitions", i, "close")
    assert balance(w, w.api_lot)[1] == balance(w, w.api_lot2)[1] == 0


def test_10_retest_date(w):
    refused("segregation_of_duties", _retest_by_receiver, w)
    act(w, w.qa, "lots", w.lac_lot, "retest", retest_date=SOON + dt.timedelta(days=100), note="Tested again, within limits", **SIG)
    with WireTxFactory(DB, "postgres")(Context(tenant_id=w.tenant, actor="Test harness", reason="Time passes")) as db:
        db.sql("SET LOCAL session_replication_role = replica")
        db.sql("UPDATE stock.lot SET retest_date = current_date - 1 WHERE id = $1::uuid", str(w.api_lot2))
    assert balance(w, w.api_lot2)[2] == 0 and get(w, "lots", w.api_lot2)["record"]["retest_due"]
    refused("retest_due", act, w, w.store, "lots", w.api_lot2, "issue", quantity=D(1), reference="x")
    act(w, w.qa, "lots", w.api_lot2, "retest", retest_date=SOON, note="Tested again, within limits", **SIG)
    assert balance(w, w.api_lot2)[2] == 42


def _retest_by_receiver(w):
    both, _ = person(w, "both.two", "Both Two", ["warehouse_operator", "qa_lot_release"])
    x = new(w, both, "lots", material_code="PARA-500", supplier_lot="B-0", received_qty=D(1), expiry_date=LATER, retest_date=SOON, location="Q-01")
    act(w, both, "lots", x["id"], "retest", retest_date=LATER, note="My own", **SIG)


def test_11_blind_stocktake(w):
    t = new(w, w.store, "stocktakes", scope="Released stock", location="A-01")
    lines = get(w, "stocktakes", t["id"])["children"]["lines"]
    assert lines and all(x["system_qty"] is None and "balance" not in x for x in lines), "the counter does not see what the system expects"
    refused("count_incomplete", act, w, w.store, "stocktakes", t["id"], "close")
    for x in lines:
        real = balance(w, x["lot_id"])[0]
        act(w, w.store, "stocktakes", t["id"], "count", child_id=x["id"], counted_qty=D(real - 1 if x["lot_id"] == w.api_lot else real))
    refused("already_counted", act, w, w.store, "stocktakes", t["id"], "count", child_id=lines[0]["id"], counted_qty=D(0))
    off = next(x for x in lines if x["lot_id"] == w.api_lot)
    refused("segregation_of_duties", act, w, w.store, "stocktakes", t["id"], "resolve", child_id=off["id"], adjust=True, reason="Spilled")
    act(w, w.store2, "stocktakes", t["id"], "resolve", child_id=off["id"], adjust=False, reason="Count again")
    refused("count_incomplete", act, w, w.store, "stocktakes", t["id"], "close")
    act(w, w.store, "stocktakes", t["id"], "count", child_id=off["id"], counted_qty=D(49))
    act(w, w.store2, "stocktakes", t["id"], "resolve", child_id=off["id"], adjust=True, reason="Spilled when sampling")
    act(w, w.store, "stocktakes", t["id"], "close")
    assert balance(w, w.api_lot)[0] == 49


def test_12_customers(w):
    c = w.cust = new(w, w.seller, "customers", name="City Pharmacy", kind="pharmacy", address="Main Road 1", licence_no="PH-1", licence_expiry=LATER)
    ok = dict(approval_basis="Licence checked in the public register", next_review=SOON)
    with pytest.raises(Forbidden):
        act(w, w.seller, "customers", c["id"], "approve", **ok, **SIG)
    order = dict(customer_id=c["id"], requested_on=SOON, deliver_to="Main Road 1", lines=[dict(material_id=w.para_500, quantity=D(100))])
    o = new(w, w.seller, "orders", **order)
    refused("customer_not_approved", act, w, w.boss, "orders", o["id"], "approve", **SIG)
    act(w, w.boss, "orders", o["id"], "reject", reason="Customer first")
    act(w, w.qa, "customers", c["id"], "approve", **ok, **SIG)
    same = dict(name="City Pharmacy", kind="pharmacy", address="Main Road 1", licence_no="PH-1", licence_expiry=LATER, reason="New contact")
    act(w, w.seller, "customers", c["id"], "update", contact="Buyer, 0700", **same)
    assert get(w, "customers", c["id"])["record"]["status"] == "approved"
    act(w, w.seller, "customers", c["id"], "update", contact="Buyer, 0700", **{**same, "address": "New Road 9", "reason": "Moved"})
    assert get(w, "customers", c["id"])["record"]["status"] == "proposed", "a new address needs a new approval"
    act(w, w.qa, "customers", c["id"], "approve", **ok, **SIG)


def test_13_order_to_delivery_and_invoice(w):
    w.fg = lot(w, "PARA-500", 80, expiry=SOON, supplier_lot="B-77")
    w.fg2 = lot(w, "PARA-500", 100, supplier_lot="B-78")
    with pytest.raises(DomainError):
        new(w, w.seller, "quotations", customer_id=w.cust["id"], valid_until=SOON, lines=[dict(material_id=w.ibu_400, quantity=D(1))])  # no price
    q = new(w, w.seller, "quotations", customer_id=w.cust["id"], valid_until=SOON, lines=[dict(material_id=w.para_500, quantity=D(100))])
    out = act(w, w.seller, "quotations", q["id"], "accept", customer_ref="CP-9", requested_on=SOON, deliver_to="New Road 9")
    o = out["order_id"]
    line = get(w, "orders", o)["children"]["lines"][0]
    assert line["line_value"] == 1050 and line["available"] == 180
    refused("order_not_approved", act, w, w.store, "orders", o, "dispatch", child_id=line["id"])
    with pytest.raises(Forbidden):
        act(w, w.seller, "orders", o, "approve", **SIG)
    act(w, w.boss, "orders", o, "approve", **SIG)
    refused("more_than_ordered", act, w, w.store, "orders", o, "dispatch", child_id=line["id"], quantity=D(101))
    d = w.dsp = act(w, w.store, "orders", o, "dispatch", child_id=line["id"], quantity=D(90))["dispatch_id"]
    refused("pick_incomplete", act, w, w.store, "dispatches", d, "pack", packages=2)
    picked = act(w, w.store, "dispatches", d, "pick")["lines"]
    assert [int(D(x["quantity"])) for x in picked] == [80, 10], "first expiry first"
    assert balance(w, w.fg["id"]) == (80, 80, 0) and balance(w, w.fg2["id"]) == (100, 10, 90)
    refused("not_packed", act, w, w.store, "dispatches", d, "ship")
    act(w, w.store, "dispatches", d, "pack", packages=2)
    # suspended between packing and shipping: nothing leaves
    act(w, w.qa, "customers", w.cust["id"], "suspend", reason="Licence withdrawn", **SIG)
    with pytest.raises(DomainError, match="customer"):
        act(w, w.store, "dispatches", d, "ship", carrier="Fast Freight")
    act(w, w.qa, "customers", w.cust["id"], "approve", approval_basis="Licence restored, seen in the register", next_review=SOON, **SIG)
    refused("not_shipped", new, w, w.clerk, "invoices", dispatch_id=d, tax_pct=D(16))
    act(w, w.store, "dispatches", d, "ship", carrier="Fast Freight", vehicle="KAA 1")
    assert get(w, "orders", o)["record"]["status"] == "approved" and get(w, "orders", o)["record"]["shipped"] == 90
    with pytest.raises(Invalid):
        act(w, w.store, "dispatches", d, "deliver", delivered_on=TODAY, delivered_to="J. Doe", delivery_ok=False)
    act(w, w.store, "dispatches", d, "deliver", delivered_on=TODAY, delivered_to="J. Doe", delivery_ok=True)
    refused("record_locked", act, w, w.store, "dispatches", d, "deliver", delivered_on=TODAY, delivered_to="Someone else", delivery_ok=True)
    with pytest.raises(Forbidden):
        new(w, w.seller, "invoices", dispatch_id=d, tax_pct=D(16))
    i = new(w, w.clerk, "invoices", dispatch_id=d, tax_pct=D(16))["id"]
    r = get(w, "invoices", i)["record"]
    assert (r["net"], r["tax"], r["total"]) == (945, D("151.20"), D("1096.20"))
    refused("already_invoiced", new, w, w.clerk, "invoices", dispatch_id=d, tax_pct=D(16))
    act(w, w.clerk, "invoices", i, "pay", amount=D("1000"), paid_on=TODAY, reference="Bank 1")
    refused("more_than_open", act, w, w.clerk, "invoices", i, "pay", amount=D("96.21"), paid_on=TODAY, reference="Bank 2")
    with pytest.raises(DomainError):
        act(w, w.clerk, "invoices", i, "void", reason="Mistake")
    act(w, w.clerk, "invoices", i, "pay", amount=D("96.20"), paid_on=TODAY, reference="Bank 2")
    assert get(w, "invoices", i)["record"]["status"] == "paid"
    d2 = act(w, w.store, "orders", o, "dispatch", child_id=line["id"])["dispatch_id"]
    act(w, w.store, "dispatches", d2, "pick")
    act(w, w.store, "dispatches", d2, "pack", packages=1)
    act(w, w.store, "dispatches", d2, "ship")
    assert get(w, "orders", o)["record"]["status"] == "completed", "everything ordered was shipped"


def test_14_customer_return_goes_through_qa(w):
    r = qrecord(w, w.qa, "returns", customer="City Pharmacy", product="Paracetamol 500 mg", batch="B-77", quantity=D(5), unit="packs", reason="Ordered too many", complaint_id=None,
                packaging_intact=True, storage_assured=True, received_at=dt.datetime.now(dt.timezone.utc))
    back = dict(material_code="PARA-500", received_qty=D(5), location="RET", return_number=r["number"])
    refused("return_not_decided", new, w, w.store, "lots", **back)
    qact(w, w.qa2, "returns", r["id"], "decide", disposition="return_to_stock", justification="Unopened, storage documented by the customer", **SIG)
    x = new(w, w.store, "lots", **back)
    got = get(w, "lots", x["id"])["record"]
    assert got["status"] == "quarantine" and got["expiry_date"] == SOON and got["return_number"] == r["number"]
    with pytest.raises(DomainError):
        new(w, w.store, "lots", **{**back, "received_qty": D(1)})


def test_15_traceability_both_ways(w):
    with w.auth.request(w.qa) as (db, st):
        t = w.wh.trace(db, st.principal, "B-77")
        assert {x["dispatch_number"] for x in t["shipments"]} and {x["customer"] for x in t["shipments"]} == {"City Pharmacy"}
        assert any(q["kind"] == "returns" for q in t["quality"])
        api = w.wh.trace(db, st.principal, "api-1")
        assert {x["supplier_lot"] for x in api["lots"]} == {"API-1"} and len(api["lots"]) == 2, "the lot and the opened part that came back"
        assert not w.wh.trace(db, st.principal, "NOTHING-1")["found"]


def test_16_batch_dispensing_uses_its_reservation(w):
    switch_on(w, "production")
    sup, _ = person(w, "supervisor.one", "Supervisor One", ["production_supervisor"])
    op, _ = person(w, "operator.one", "Operator One", ["production_operator"])
    cert, _ = person(w, "qa.batch", "QA Batch", ["qa_batch_release"])

    def pr(token, kind, rid, action, **data):
        pending = Pending()
        with w.auth.request(token) as (db, st):
            if "row_version" not in data:
                data["row_version"] = w.pr.get(db, st.principal, kind, rid)["record"]["row_version"]
            out = w.pr.act(db, st, kind, rid, action, data, pending)
        pending.raise_if_any()
        return out

    with w.auth.request(sup) as (db, st):
        m = w.pr.create(db, st.principal, "mbrs", dict(code="PARA-500", product="Paracetamol 500 mg", batch_size=D(1000), unit="packs", steps=[
            {"instruction": "Dispense paracetamol", "kind": "material", "material_code": "PARA-API", "qty": 30, "unit": "kg"}]))
    pr(cert, "mbrs", m["id"], "approve", **SIG)
    with w.auth.request(op) as (db, st):
        b = w.pr.create(db, st.principal, "batches", dict(mbr_code="PARA-500", planned_qty=None))
    with pytest.raises(Invalid):
        new(w, w.asker, "requisitions", purpose="production", batch_ref="NO-SUCH", needed_on=SOON, lines=[dict(material_id=w.para_api, quantity=D(30))])
    q = new(w, w.asker, "requisitions", purpose="production", batch_ref=b["number"], needed_on=SOON, lines=[dict(material_id=w.para_api, quantity=D(30))])
    act(w, w.store, "requisitions", q["id"], "approve", **SIG)
    act(w, w.store, "requisitions", q["id"], "reserve")
    r = get(w, "requisitions", q["id"])["children"]["reservations"][0]
    refused("batch_dispenses", act, w, w.store, "requisitions", q["id"], "issue", child_id=r["id"])
    pr(op, "batches", b["id"], "clearance", clearance_note="Line empty, labels checked")
    pr(sup, "batches", b["id"], "verify_clearance", **SIG)
    with w.auth.request(op) as (db, st):
        step = w.pr.get(db, st.principal, "batches", b["id"])["children"]["steps"][0]
    before = balance(w, r["lot_id"])
    pr(op, "batches", b["id"], "record_step", child_id=step["id"], row_version=step["row_version"], value=D(28), lot_number=r["lot_number"])
    assert balance(w, r["lot_id"]) == (before[0] - 28, 2, before[2]), "taken once, from what was reserved"
    line = get(w, "requisitions", q["id"])["children"]["lines"][0]
    assert line["issued"] == 28
    with w.auth.request(w.qa) as (db, st):
        assert b["number"] in w.wh.trace(db, st.principal, r["lot_number"])["batches"]
    # issued straight from a lot, with the batch only named as what it was for: a recall must find it too
    def rules(**kw):
        with w.auth.request(w.boss) as (db, st):
            w.wh.save_settings(db, st.principal, {**w.wh.settings(db, st.principal), **kw, "reason": "For this check"})

    with w.auth.request(w.store) as (db, st):
        other = next(x for x in w.wh.records(db, st.principal, "lots") if x["material_code"] == "PARA-API" and x["status"] == "released"
                     and x["number"] != r["lot_number"] and balance(w, x["id"])[2] >= 1)
    loose = other["number"]
    rules(require_requisition=False)
    act(w, w.store, "lots", other["id"], "issue", quantity=D(1), reference=f" {b['number'].lower()} ", reason="Topping up from the opened store")
    rules(require_requisition=True)
    with w.auth.request(w.qa) as (db, st):
        assert loose in {x["number"] for x in w.wh.trace(db, st.principal, b["number"])["lots"]}
        assert b["number"] in w.wh.trace(db, st.principal, loose)["batches"]


def test_17_figures_agree_with_the_movements(w):
    with w.auth.request(w.boss) as (db, st):
        p = st.principal
        for r in w.wh.stock(db, p):
            assert r["physical"] == r["available"] + r["reserved"] + r["quarantine"] + r["rejected"] + r["expired"], r
        for x in w.wh.report_list():
            rep = w.wh.report(db, p, x["code"], None, None)
            assert rep["basis"] == ("forecast" if x["code"] in ("reorder", "expiry_risk") else rep["basis"])
        assert w.wh.report(db, p, "reorder", None, None)["rows"]
        o = w.wh.overview(db, p)
        assert o["counts"]["quarantine"] == sum(1 for x in w.wh.records(db, p, "lots") if x["status"] == "quarantine" and x["balance"] > 0)
        assert len(o["months"]) == 12
        for name in w.wh.CHOICES:
            w.wh.lookups(db, p, name)
    with WireTxFactory(DB, "postgres")(Context(tenant_id=w.tenant)) as db:
        bad = db.sql("SELECT count(*) AS n FROM stock.lot l WHERE stock.balance(l.id) < 0")[0]["n"]
    assert bad == 0


def test_18_reading_codes_and_labels(w):
    assert read_code("(01)09506000134352(17)271231(10)B-77(21)ABCDEFGH23") == {"gtin": "09506000134352", "expiry": "271231", "batch": "B-77", "serial": "ABCDEFGH23"}
    assert read_code("]d20109506000134352" + "10B-77\x1d17271231") == {"gtin": "09506000134352", "batch": "B-77", "expiry": "271231"}
    assert read_code(" lot-1 ") == {"number": "LOT-1"}
    with w.auth.request(w.store) as (db, st):
        n = w.wh.get(db, st.principal, "lots", w.fg2["id"])["record"]["number"]
        assert w.wh.scan(db, st.principal, n.lower())["found"][0]["number"] == n
        assert w.wh.scan(db, st.principal, "a-01")["found"][0]["kind"] == "locations"
        assert w.wh.scan(db, st.principal, "B-77")["found"], "a supplier or batch number is found too"
        name, data = w.wh.label(db, st.principal, w.fg2["id"])
    assert name.endswith("-label.pdf") and data.startswith(b"%PDF")


def test_19_everything_is_in_the_audit_trail(w):
    tables = {"goods_receipt", "requisition", "reservation", "purchase_order", "purchase_line", "customer", "sales_order", "invoice", "payment", "stocktake", "location", "setting", "price", "material_source"}
    with WireTxFactory(DB, "postgres")(Context(tenant_id=w.tenant)) as db:
        seen = {r["t"].split(".")[-1] for r in db.sql("SELECT DISTINCT table_name AS t FROM audit.audit_event WHERE table_name LIKE 'stock.%'")}
    assert tables <= seen, tables - seen
