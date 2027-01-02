"""Codes on records through the services and a real PostgreSQL: who may make and print them, what stands in them, their status, what
a scan answers, what people without an account learn, and that one company never sees another."""

from __future__ import annotations

import datetime as dt
import io
import uuid
import zipfile
from decimal import Decimal

import pytest
from PIL import Image

from app.db.base import Context
from app.domain import gs1
from app.domain import identification as rules
from app.domain.errors import Conflict, Forbidden, Invalid, NotFound, StaleVersion
from app.output import symbols
from app.security import passwords
from app.services.audit_files import FileService, LocalStorage
from app.services.engineering import EngineeringService
from app.services.identification import IdentificationService
from app.services.quality_records import QualityRecordsService
from app.services.scanning import ScanningService
from tests.pgutil import requires_pg
from tests.pgwire import WireTxFactory
from tests.test_stream_c import SIG, act, create, world
from tests.test_training_library import first_sign_in, person, switch_on

DB, BASE, GTIN = "ardva_identtest", "https://qms.example", "09506000134352"
TODAY = dt.date.today()
LATER = TODAY + dt.timedelta(days=700)


# ---- rules without a database -----------------------------------------------------------------------------------------
def lot(**k):
    return {"status": "released", "expiry_date": LATER, "retest_date": None, "balance": Decimal(5), **k}


@pytest.mark.parametrize(("kind", "facts", "codes"), [
    ("lots", lot(), []), ("lots", lot(status="quarantine"), ["not_released"]), ("lots", lot(status="blocked", status_reason="Leak"), ["blocked"]),
    ("lots", lot(expiry_date=TODAY), []), ("lots", lot(expiry_date=TODAY - dt.timedelta(1)), ["expired"]), ("lots", lot(retest_date=TODAY - dt.timedelta(1)), ["retest_due"]),
    ("lots", lot(recalls=["RCL-1"], balance=Decimal(0)), ["recalled", "empty"]), ("lots", lot(recalls_proposed=["RCL-2"]), ["recall_proposed"]),
    ("batches", {"status": "released", "on_hold": False}, []), ("batches", {"status": "completed", "on_hold": True, "hold_reason": "x"}, ["on_hold", "not_released"]),
    ("assets", {"status": "active", "blocks": [], "warnings": ["calibration due soon"]}, ["warning"]), ("assets", {"status": "active", "blocks": ["never calibrated"], "warnings": []}, ["not_fit"]),
    ("documents", {"status": "effective", "edition": "2", "review_due": None}, []), ("documents", {"status": "new", "edition": None}, ["not_in_force"]), ("documents", {"status": "retired", "edition": None}, ["withdrawn"]),
    ("reagents", {"status": "approved", "expiry_date": LATER, "use_by": TODAY - dt.timedelta(1)}, ["expired"]), ("reagents", {"status": "waiting", "expiry_date": LATER, "use_by": None}, ["not_approved"]),
    ("standards", {"status": "active", "valid_until": None}, ["no_certificate"]), ("locations", {"status": "inactive"}, ["inactive"]), ("samples", {"status": "testing", "disposed": False}, [])])
def test_what_speaks_against_a_thing(kind, facts, codes):
    assert [f.code for f in rules.judge(kind, facts, TODAY)] == codes


def test_every_field_on_a_standard_label_exists():
    for k in rules.KINDS.values():
        assert set(k.usual) <= set(k.fields)


def test_what_stands_in_a_code():
    r = {"number": "LOT-1", "gtin": GTIN, "batch": "B-77", "expiry_date": dt.date(2027, 12, 31)}
    assert rules.content("lots", "gs1_datamatrix", r, "T" * 16, BASE) == (f"(01){GTIN}(17)271231(10)B-77", f"(01){GTIN}(10)B-77")
    assert rules.content("lots", "gs1_link", r, "T" * 16, BASE) == (f"{BASE}/01/{GTIN}/10/B-77?17=271231", f"(01){GTIN}(10)B-77")
    assert rules.content("materials", "ean13", r, "T" * 16, None)[0] == GTIN[1:]
    assert rules.content("lots", "qr", r, "T" * 16, None) == ("ADS:" + "T" * 16, "T" * 16)
    for kind, sym, rec, code in (("lots", "ean13", r, "bad_symbology"), ("assets", "gs1_128", r, "bad_symbology"), ("lots", "gs1_128", {**r, "gtin": None}, "no_gtin"),
                                 ("lots", "gs1_128", {**r, "batch": None}, "no_batch"), ("lots", "gs1_link", r, "no_public_url"), ("materials", "ean13", {**r, "gtin": "19506000134359"}, "not_ean13")):
        with pytest.raises(Invalid) as e:
            rules.content(kind, sym, rec, "T" * 16, None)
        assert e.value.code == code


# ---- through the services ------------------------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def w(tmp_path_factory):
    x = world(DB)
    files = FileService(LocalStorage(str(tmp_path_factory.mktemp("files"))), 20_000_000)
    x.ids = IdentificationService(files, BASE)
    x.scans = ScanningService(x.ids, x.wh, x.auth)
    x.eng, x.q = EngineeringService(x.auth, x.sig), QualityRecordsService(x.auth, x.sig)
    switch_on(x, "engineering")
    switch_on(x, "quality")
    x.label, x.label_id = person(x, "label.one", "Label One", ["label_officer", "warehouse_operator"])
    x.plain, _ = person(x, "plain.one", "Plain One", [])
    x.head, _ = person(x, "qa.head", "QA Head", ["qa_decision_maker"])
    x.spec, _ = person(x, "qa.spec", "QA Specialist", ["qa_specialist"])
    with x.auth.request(x.admin) as (db, st):
        roles = {r["code"]: r for r in x.roles.list(db, st.principal)}
    x.planner, _ = person(x, "planner.one", "Planner One", [next(c for c, r in roles.items() if "asset.manage" in r["permissions"]), "label_officer"])
    create(x, x.store, x.wh, "materials", code="PARA-500", name="Paracetamol 500 mg tablets", kind="finished", unit="packs", storage="Below 25 °C", shelf_life_months=24, controlled=False, gtin=GTIN)
    create(x, x.store, x.wh, "materials", code="PARA-API", name="Paracetamol", kind="active_substance", unit="kg", storage="Dry", shelf_life_months=24, controlled=False)
    x.fg = create(x, x.store, x.wh, "lots", material_code="PARA-500", supplier_name="Own production", supplier_lot="B-77", received_qty=Decimal(20), expiry_date=LATER, location="Q-01")
    x.raw = create(x, x.store, x.wh, "lots", material_code="PARA-API", supplier_name="API Maker Ltd", supplier_lot="S-77", received_qty=Decimal(100), expiry_date=LATER, location="Q-01")
    with WireTxFactory(DB, "postgres")(Context(tenant_id=x.tenant, actor="Test harness", reason="Set-up")) as db:
        db.sql("UPDATE core.tenant_module SET enabled = false WHERE module_code = 'production' AND tenant_id = $1", str(x.tenant))  # a lot is then released without a QC sample
    act(x, x.qa, x.wh, "lots", x.raw["id"], "release", note="Certificate reviewed", **SIG)
    with x.auth.request(x.label) as (db, _st):
        x.material = {r["code"]: r["id"] for r in db.sql("SELECT id, code FROM stock.material")}
    temp = passwords.temporary_password()
    with WireTxFactory(DB, "ardva_platform")(Context()) as db:
        x.beta = db.sql("SELECT core.provision_tenant('BETA', 'Demo Company Beta (test)', 'cloud', 'pharma', 'Africa/Nairobi', true, 'admin.beta', 'Beta Admin', 'b@beta.test', $1, 'Test Staff') AS t",
                        passwords.hash_password(temp))[0]["t"]
    with WireTxFactory(DB, "postgres")(Context(tenant_id=x.beta, actor="Test harness", reason="Set-up")) as db:
        db.sql("UPDATE core.tenant_setting SET mfa_required = false WHERE tenant_id = $1", str(x.beta))
        db.sql("UPDATE core.tenant_module SET enabled = true WHERE tenant_id = $1", str(x.beta))
    x.beta_admin = first_sign_in(x, "admin.beta", temp, company="BETA")
    return x


def make(w, token, kind, ids, symbology="qr", public=False):
    with w.auth.request(token) as (db, st):
        return w.ids.generate(db, st.principal, kind=kind, symbology=symbology, record_ids=[uuid.UUID(str(i)) for i in ids], public=public)


def scan(w, token, text, method="camera"):
    with w.auth.request(token) as (db, st):
        return w.scans.scan(db, st.principal, text, method)


def one(w, token, code_id):
    with w.auth.request(token) as (db, st):
        return w.ids.code(db, st.principal, code_id)


def status(w, token, code_id, to, reason="Labels were lost", version=None):
    with w.auth.request(token) as (db, st):
        v = version or w.ids.code(db, st.principal, code_id)["row_version"]
        return w.ids.set_status(db, st.principal, code_id, status=to, row_version=v, reason=reason)


def labels(w, token, ids, **k):
    with w.auth.request(token) as (db, st):
        return w.ids.labels(db, st.principal, **{"code_ids": [uuid.UUID(str(i)) for i in ids], "template_id": None, "layout": None, "form": "pdf", "copies": 1, "sheet": False, "reason": None, **k})


@requires_pg
def test_01_who_may_make_codes(w):
    with pytest.raises(Forbidden):
        make(w, w.plain, "lots", [w.fg["id"]])
    with pytest.raises(Forbidden):  # may make codes, but not open assets
        make(w, w.label, "assets", [w.fg["id"]])
    with pytest.raises(Forbidden):  # only who sets up the public page may publish
        make(w, w.label, "lots", [w.fg["id"]], "gs1_datamatrix", public=True)
    with pytest.raises(NotFound):
        make(w, w.label, "employees", [w.fg["id"]])


@requires_pg
def test_02_made_once_and_every_record_gets_its_answer(w):
    ghost = uuid.uuid4()
    out = make(w, w.label, "lots", [w.fg["id"], w.raw["id"], ghost])
    assert (out["made"], out["refused"]) == (2, 1) and out["results"][2]["message"] == "The record was not found."
    w.qr = {r["record_id"]: r["code_id"] for r in out["results"] if r["result"] == "made"}
    again = make(w, w.label, "lots", [w.fg["id"]])
    assert again["existed"] == 1 and again["results"][0]["code_id"] == w.qr[str(w.fg["id"])]
    gs = make(w, w.label, "lots", [w.fg["id"], w.raw["id"]], "gs1_datamatrix")
    assert gs["made"] == 1 and "no GTIN" in gs["results"][1]["message"], "what is missing is said, and nothing is made up"
    w.dm = gs["results"][0]["code_id"]
    c = one(w, w.label, w.dm)
    assert c["content"] == f"(01){GTIN}(17){LATER:%y%m%d}(10)B-77" and c["out_of_date"] is None
    assert one(w, w.label, w.qr[str(w.fg["id"])])["content"].startswith(BASE + "/c/")


@requires_pg
def test_03_a_scan_says_what_the_records_say_now(w):
    text = one(w, w.label, w.qr[str(w.fg["id"])])["content"]
    out = scan(w, w.store, text)
    assert out["outcome"] == "stop" and out["findings"][0]["code"] == "not_released" and out["records"][0]["title"] == "Paracetamol 500 mg tablets"
    act(w, w.qa, w.wh, "lots", w.fg["id"], "release", note="Certificate reviewed", **SIG)
    out = scan(w, w.store, text)
    assert out["outcome"] == "ok" and out["earlier"]["times"] == 1 and out["earlier"]["last_by"] == "Store One"
    assert {"label": "In stock", "value": "20 packs"} in out["records"][0]["facts"]
    for same in (w.fg["number"], "B-77", f"]d201{GTIN}17{LATER:%y%m%d}10B-77", f"(01){GTIN}(10)b-77", f"https://id.other.example/01/{GTIN}/10/B-77"):
        assert scan(w, w.store, same)["records"][0]["id"] == w.fg["id"], same
    assert scan(w, w.store, GTIN[1:])["records"][0]["kind"] == "materials", "a retail number names the product"


@requires_pg
def test_04_codes_that_are_wrong_unknown_or_not_for_this_person(w):
    other = f"{LATER + dt.timedelta(days=40):%y%m%d}"
    out = scan(w, w.store, f"]d201{GTIN}17{other}10B-77")
    assert out["outcome"] == "stop" and out["findings"][0]["code"] == "mismatch"
    out = scan(w, w.store, f"(01){GTIN}(10)B-99")
    assert out["outcome"] == "stop" and out["findings"][0]["code"] == "unknown_batch"
    out = scan(w, w.store, "NOTHING-1")
    assert out["outcome"] == "unknown" and not out["records"]
    out = scan(w, w.store, "https://evil.example/login?next=secret")
    assert out["outcome"] == "unknown" and out["text"] == "https://evil.example/login" and out["findings"][0]["code"] == "foreign"
    out = scan(w, w.plain, one(w, w.label, w.qr[str(w.fg["id"])])["content"])
    assert out["outcome"] == "no_access" and not out["records"] and out["code"] is None and out["earlier"] is None
    assert "Paracetamol" not in str(out) and "B-77" not in str(out), "no name, number or batch for who may not open the record"
    with pytest.raises(Invalid):
        scan(w, w.store, "  ")


@requires_pg
def test_05_status_of_a_code(w):
    cid = w.qr[str(w.raw["id"])]
    text = one(w, w.label, cid)["content"]
    with pytest.raises(Forbidden):
        status(w, w.store, cid, "suspended")
    with pytest.raises(Invalid):
        status(w, w.label, cid, "suspended", reason=" ")
    with pytest.raises(StaleVersion):
        status(w, w.label, cid, "suspended", version=99)
    status(w, w.label, cid, "suspended")
    out = scan(w, w.store, text)
    assert out["outcome"] == "stop" and out["findings"][0]["code"] == "code_suspended"
    with pytest.raises(Conflict):
        labels(w, w.label, [cid])
    status(w, w.label, cid, "active", "Found again")
    assert scan(w, w.store, text)["outcome"] == "ok"
    with w.auth.request(w.label) as (db, st):
        new = w.ids.replace(db, st.principal, cid, row_version=w.ids.code(db, st.principal, cid)["row_version"], reason="The label was damaged")
    assert new["id"] != cid and new["status"] == "active" and new["content"] != text
    assert scan(w, w.store, text)["findings"][0]["code"] == "code_replaced" and scan(w, w.store, new["content"])["outcome"] == "ok"
    with pytest.raises(Conflict):
        status(w, w.label, cid, "active")
    status(w, w.label, new["id"], "revoked")
    assert scan(w, w.store, new["content"])["findings"][0]["code"] == "code_revoked"
    assert make(w, w.label, "lots", [w.raw["id"]])["made"] == 1, "a QR code can be made anew: its number differs"


@requires_pg
def test_06_a_gs1_identity_is_not_replaced_by_itself_and_not_issued_again(w):
    with w.auth.request(w.label) as (db, st), pytest.raises(Conflict) as e:
        w.ids.replace(db, st.principal, w.dm, row_version=1, reason="Damaged")
    assert e.value.code == "same_content"
    bar = make(w, w.label, "materials", [w.material["PARA-500"]], "ean13")["results"][0]["code_id"]
    status(w, w.label, bar, "revoked")
    out = make(w, w.label, "materials", [w.material["PARA-500"]], "itf14")
    assert out["refused"] == 1 and "revoked" in out["results"][0]["message"]


@requires_pg
def test_07_labels_are_files_that_can_be_read_and_every_one_is_recorded(w):
    cid = w.qr[str(w.fg["id"])]
    name, data, media = labels(w, w.label, [cid])
    assert name == f"label-{w.fg['number']}.pdf" and data.startswith(b"%PDF") and media == "application/pdf"
    with pytest.raises(Invalid) as e:
        labels(w, w.label, [cid])
    assert e.value.code == "reason_required" and e.value.details["numbers"] == [w.fg["number"]]
    name, data, _ = labels(w, w.label, [cid], form="png", reason="The first one was damaged")
    assert symbols.decode(Image.open(io.BytesIO(data)))[0][1] == one(w, w.label, cid)["content"]
    name, data, _ = labels(w, w.label, [cid, w.dm], form="svg", reason="Artwork")
    assert name.endswith(".zip") and len(zipfile.ZipFile(io.BytesIO(data)).namelist()) == 2
    name, data, _ = labels(w, w.label, [cid], form="zpl", copies=3, reason="Three pallets", layout={"width": 50, "height": 25, "dpi": 300, "fields": ["number"], "show_company": False, "show_logo": False})
    assert data.startswith(b"^XA") and b"^PQ3" in data
    c = one(w, w.label, cid)
    assert [p["again"] for p in c["prints"]] == [True, True, True, False] and sum(p["copies"] for p in c["prints"]) == 6
    with pytest.raises(Forbidden):
        labels(w, w.store, [cid], reason="I want one")
    with pytest.raises(Invalid):
        labels(w, w.label, [cid], reason="Again", layout={"fields": ["password"]})


@requires_pg
def test_08_pack_labels_use_the_serial_numbers_of_the_warehouse(w):
    with pytest.raises(Conflict) as e:
        labels(w, w.label, [w.dm], serial_count=5)
    assert e.value.code == "no_serials"
    act(w, w.store, w.wh, "lots", w.fg["id"], "commission", count=4)
    _, data, _ = labels(w, w.label, [w.dm], serial_count=3, form="png", layout={"width": 70, "height": 40, "dpi": 300})
    files = zipfile.ZipFile(io.BytesIO(data))
    texts = [symbols.decode(Image.open(io.BytesIO(files.read(n))))[0] for n in files.namelist()]
    assert len(texts) == 3 and {t[0] for t in texts} == {"]d2"}
    parts = [gs1.read("]d2" + t[1]).parts for t in texts]
    assert all(x["01"] == GTIN and x["10"] == "B-77" and x["17"] == f"{LATER:%y%m%d}" for x in parts) and len({x["21"] for x in parts}) == 3
    assert one(w, w.label, w.dm)["serials"] == {"commissioned": 4, "printed": 3}
    with pytest.raises(Invalid) as e:
        labels(w, w.label, [w.dm], serials=[parts[0]["21"]])
    assert e.value.code == "reason_required", "the same pack gets a second label only with a reason"
    with pytest.raises(Invalid):
        labels(w, w.label, [w.dm], serials=["INVENTED1"])
    w.pack = "]d2" + texts[0][1]
    out = scan(w, w.store, w.pack)
    assert out["outcome"] == "ok" and out["pack"]["found"] and "not that the item is authentic" in out["note"]
    act(w, w.store, w.wh, "lots", w.fg["id"], "decommission", serial=parts[0]["21"], reason="Damaged pack")
    out = scan(w, w.store, w.pack)
    assert out["outcome"] == "stop" and any("decommissioned" in f["text"] for f in out["findings"])
    false = w.pack.replace(parts[0]["21"], "ZZZZZZZZZZ")
    assert scan(w, w.store, false)["outcome"] == "stop"


@requires_pg
def test_09_templates(w):
    v = {"name": "Small lot label", "kind": "lots", "width_mm": 50, "height_mm": 25, "dpi": 300, "symbology": "qr", "fields": ["number", "expiry_date"], "show_company": False, "show_logo": False, "active": True}
    with w.auth.request(w.label) as (db, st), pytest.raises(Forbidden):
        w.ids.save_template(db, st.principal, template_id=None, row_version=0, reason="Small bottles", values=v)
    with w.auth.request(w.admin) as (db, st):
        t = w.ids.save_template(db, st.principal, template_id=None, row_version=0, reason="Small bottles", values=v)
        t = w.ids.save_template(db, st.principal, template_id=t["id"], row_version=t["row_version"], reason="Wider", values={**v, "width_mm": 60})
        assert t["width_mm"] == 60 and len(w.ids.templates(db, st.principal)) == 1
        with pytest.raises(Invalid):
            w.ids.save_template(db, st.principal, template_id=None, row_version=0, reason="Wrong", values={**v, "name": "Other", "symbology": "ean13"})
    _, data, _ = labels(w, w.label, [w.qr[str(w.fg["id"])]], template_id=t["id"], form="png", reason="New size")
    im = Image.open(io.BytesIO(data))
    assert abs(im.width - 60 / 25.4 * 300) < 2
    with w.auth.request(w.label) as (db, st):
        assert w.ids.preview(db, st.principal, kind="lots", record_id=w.fg["id"], symbology="qr", template_id=t["id"], layout=None).startswith(b"\x89PNG")


@requires_pg
def test_10_equipment(w):
    a = create(w, w.planner, w.eng, "assets", number="BAL-01", name="Analytical balance", kind="instrument", location="QC lab", calibration_days=180, gmp_critical=True, serial_no="SN-9")
    make(w, w.planner, "assets", [a["id"]])
    out = scan(w, w.planner, "BAL-01")
    assert out["outcome"] == "stop" and "never calibrated" in out["findings"][0]["text"] and out["records"][0]["kind"] == "assets"
    assert scan(w, w.planner, "SN-9")["records"][0]["number"] == "BAL-01", "the maker's serial number is found as well"
    out = scan(w, w.store, "BAL-01")
    assert out["outcome"] == "no_access" and "asset" in out["findings"][0]["text"]


@requires_pg
def test_11_the_public_page_shows_only_what_was_published(w):
    link = f"{BASE}/01/{GTIN}/10/B-77"
    nothing = w.scans.public("NOTHING-1")
    assert not nothing["known"] and w.scans.public(link) == nothing == w.scans.public(w.fg["number"]) == w.scans.public(one(w, w.label, w.qr[str(w.fg["id"])])["content"])
    with w.auth.request(w.label) as (db, st), pytest.raises(Forbidden):
        w.ids.save_settings(db, st.principal, row_version=0, reason="Customers ask", values={"public_enabled": True, "public_note": "", "public_contact": "x"})
    w.boss, _ = person(w, "boss.one", "Boss One", ["company_admin", "warehouse_operator"])
    with w.auth.request(w.boss) as (db, st):
        w.ids.save_settings(db, st.principal, row_version=0, reason="Customers ask", values={"public_enabled": True, "public_note": "Keep out of reach of children.", "public_contact": "+255 000 000"})
    assert w.scans.public(link) == nothing, "switched on, but this code is not public yet"
    with w.auth.request(w.boss) as (db, st):
        with pytest.raises(Invalid):
            raw = next(c for c in w.ids.codes(db, st.principal, kind="lots") if c["number"] == w.raw["number"] and c["status"] == "active")
            w.ids.set_public(db, st.principal, raw["id"], public=True, row_version=raw["row_version"], reason="Wrong one")
        w.ids.set_public(db, st.principal, w.dm, public=True, row_version=w.ids.code(db, st.principal, w.dm)["row_version"], reason="Customers ask")
    out = w.scans.public(link)
    assert out["state"] == "known" and out["company"] == "Demo Company Alpha (test)" and out["contact"] == "+255 000 000"
    assert {r["label"] for r in out["rows"]} == {"Product", "GTIN", "Batch", "Expiry date"}
    for inside in (w.fg["number"], "Q-01", "packs", "Store One", "Own production", "LOT-"):
        assert inside not in str(out)
    assert "genuine" not in str(out).lower() and "can be copied" in out["note"]
    assert w.scans.public(f"{link}?17=990101")["state"] == "differs"
    act(w, w.qa, w.wh, "lots", w.fg["id"], "block", reason="Under investigation", **SIG)
    out = w.scans.public(link)
    assert out["state"] == "ask" and "investigation" not in str(out) and "blocked" not in str(out), "the reason stays inside"


@requires_pg
def test_12_a_recall_reaches_every_scan(w):
    r = create(w, w.spec, w.q, "recalls", product="Paracetamol 500 mg tablets", batches=["B-77"], reason="Wrong strength on some labels", recall_class="II", recall_level="pharmacy", is_mock=False)
    assert "recall_proposed" in {f["code"] for f in scan(w, w.store, w.fg["number"])["findings"]}
    act(w, w.head, w.q, "recalls", r["id"], "decide", recall=True, decision_note="Recall all pharmacies", authority_reference="TMDA-1", authority_notified_at=dt.datetime.now(dt.timezone.utc), **SIG)
    out = scan(w, w.store, w.fg["number"])
    assert out["findings"][0]["code"] in ("recalled", "blocked") and "recalled" in {f["code"] for f in out["findings"]}
    assert w.scans.public(f"{BASE}/01/{GTIN}/10/B-77")["state"] == "recalled"


@requires_pg
def test_13_companies_are_apart(w):
    text = one(w, w.label, w.qr[str(w.fg["id"])])["content"]
    out = scan(w, w.beta_admin, text)
    assert out["outcome"] == "unknown" and "Paracetamol" not in str(out)
    with w.auth.request(w.beta_admin) as (db, st):
        assert w.ids.codes(db, st.principal) == [] == w.ids.prints(db, st.principal)
        with pytest.raises(NotFound):
            w.ids.code(db, st.principal, w.dm)
        assert w.ids.overview(db, st.principal)["counts"]["active"] == 0


@requires_pg
def test_14_register_overview_and_audit(w):
    with w.auth.request(w.label) as (db, st):
        o = w.ids.overview(db, st.principal)
        rows = w.ids.codes(db, st.principal)
        mine = w.ids.scans(db, st.principal, mine=True, outcome=None)
        everyone = w.ids.scans(db, st.principal, mine=False, outcome="stop")
        todo = w.ids.candidates(db, st.principal, "lots", None, "gs1_128")
    assert o["counts"]["scans_30"] == sum(d["ok"] + d["attention"] + d["stop"] + d["other"] for d in o["days"]) > 10 and len(o["days"]) == 30
    assert {c["kind"] for c in o["coverage"]} == {"materials", "lots"} == {r["kind"] for r in rows}, "only kinds this person may open"
    assert "token" not in rows[0] and mine == [] and everyone and len(todo) == 2
    assert not any(s["kind"] == "assets" for s in everyone)
    with w.auth.request(w.store) as (db, st), pytest.raises(Forbidden):
        w.ids.overview(db, st.principal)
    with WireTxFactory(DB, "postgres")(Context(tenant_id=w.tenant)) as db:
        seen = {r["t"] for r in db.sql("SELECT DISTINCT table_name AS t FROM audit.audit_event WHERE table_name LIKE 'ident.%'")}
    assert seen == {"ident.code", "ident.print_job", "ident.template", "ident.setting"}


