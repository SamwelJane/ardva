"""The Ardva console against a real PostgreSQL: who on Ardva's side may see and do what, the versioned library, and a
logbook request from the company's first line to the company's own approval."""

from __future__ import annotations

import base64
import datetime as dt
import os
import uuid

import pytest

from app.db.base import Context
from app.domain.errors import Conflict, DomainError, Forbidden, Invalid, NotFound, SegregationOfDuties
from app.domain.logbook_compare import compare
from app.security import passwords, totp
from app.security.tokens import SecretBox
from app.services.admin import OrgService
from app.services.audit_files import FileService, LocalStorage
from app.services.common import Pending
from app.services.logbook_requests import LogbookRequestService
from app.services.logbooks import LogbookService
from app.services.platform import PlatformService
from app.services.platform_console import ConsoleService
from tests.pgutil import requires_pg
from tests.pgwire import WireTxFactory
from tests.test_services import make_tx
from tests.test_stream_c import world
from tests.test_training_library import PW, person, switch_on

DB = "ardva_consoletest"
TODAY = dt.date.today()
STAFF_PW = "platform-staff-passphrase-1"


def test_comparison_names_every_change():
    a = {"name": "Log", "columns": [{"key": "a", "label": "Date", "type": "date"}, {"key": "b", "label": "Temp", "type": "number", "max": 8}, {"key": "c", "label": "Note", "type": "text"}], "header": [], "layout": {"size": "A4"}}
    b = {"name": "Log", "columns": [{"key": "b", "label": "Temp", "type": "number", "max": 25}, {"key": "a", "label": "Date", "type": "date"}, {"key": "d", "label": "Initials", "type": "text"}], "header": [], "layout": {"size": "A3"}}
    got = {(x["what"], x["change"], x["name"]) for x in compare(a, b)}
    assert got == {("Column", "removed", "Note"), ("Column", "added", "Initials"), ("Column", "changed", "Temp"), ("Column", "order", ""), ("Layout", "changed", "size")}
    assert compare(a, a) == []
    open_, zero = ({"columns": [{"key": "b", "label": "Temp", "type": "number", "min": m}]} for m in (None, 0))
    assert [x["detail"] for x in compare(open_, zero)] == ["lower limit: none → 0"]  # a limit of 0 is a limit
    bare, full = ({"columns": [{"key": "n", "label": "Note", "type": "text", "max_length": n}], "layout": {}} for n in (None, 500))
    assert compare(bare, full) == []  # the standard values, written out or not


@pytest.fixture(scope="module")
def w(tmp_path_factory):
    x = world(DB)
    switch_on(x, "documents")
    x.box = SecretBox(base64.b64encode(os.urandom(32)).decode())
    x.files = FileService(LocalStorage(str(tmp_path_factory.mktemp("files"))), 20_000_000)
    x.platform = PlatformService(make_tx("ardva_platform", DB), x.box)
    x.console = ConsoleService(x.platform, x.files, x.box, "Ardva")
    x.logs = LogbookService(x.auth, x.sig)
    x.asks = LogbookRequestService(x.logs, x.files)
    x.designer, x.designer_id = person(x, "log.designer", "Log Designer", ["logbook_designer"])
    x.approver, _ = person(x, "log.approver", "Log Approver", ["logbook_approver"])
    x.reader, _ = person(x, "log.reader", "Log Reader", ["doc_reader"])
    org = OrgService()
    with x.auth.request(x.admin) as (db, st):
        x.site = org.create_site(db, st.principal, code="NBO", name="Nairobi plant", address="Enterprise Road")["id"]
        x.dept = org.create_department(db, st.principal, code="QC", name="Quality control", site_id=x.site)["id"]
    x.secrets, x.ids = {}, {}
    with WireTxFactory(DB, "ardva_platform")(Context()) as db:
        secret = totp.new_secret()
        i = db.sql("INSERT INTO platform.staff (email, full_name, password_hash) VALUES ($1, $2, $3) RETURNING id", "root@ardva.example", "Root Person", passwords.hash_password(STAFF_PW))[0]["id"]
        db.sql("UPDATE platform.staff SET mfa_secret_enc = $1, mfa_enabled = true WHERE id = $2", x.box.seal(secret, context=f"staff:{i}"), str(i))
    x.ids["root"] = i
    x.root = sign_in(x, "root@ardva.example", STAFF_PW, secret)
    for key, role in (("ops", "operations"), ("tpl", "templates"), ("tpl2", "templates"), ("sup", "support"), ("con", "consultant")):
        made = ardva(x, "root", lambda db, me: x.console.add_staff(db, me, email=f"{key}@ardva.example", full_name=f"{key.title()} Person", role=role))
        x.ids[key] = made["id"]
        t = sign_in(x, f"{key}@ardva.example", made["temporary_password"], made["authenticator"].split("secret=")[1].split("&")[0])
        with pytest.raises(Forbidden) as e:  # the first password is not for working with
            with x.platform.request(t) as (db, me):
                pass
        assert e.value.code == "stage_password"
        with x.platform.request(t, own_password=False) as (db, me):
            x.console.change_password(db, me, current=made["temporary_password"], new="marmalade-sunday-tractor-91")
        setattr(x, key, t)
    with WireTxFactory(DB, "ardva_platform")(Context()) as db:  # a second company, for the walls between them
        x.beta = db.sql("SELECT core.provision_tenant('BETA', 'Beta Company (test)', 'cloud', 'pharma', 'Africa/Nairobi', false, 'admin.beta', 'Beta Admin', 'b@beta.test', $1, 'Test Staff') AS t", passwords.hash_password(PW))[0]["t"]
    return x


def sign_in(x, email, password, secret):
    token, _ = x.platform.sign_in(email, password)
    pending = Pending()
    with x.platform.request(token, need_mfa=False) as (db, me):
        x.platform.verify_mfa(db, me, totp.code_at(secret, totp.current_step()), pending)
    pending.raise_if_any()
    return token


def ardva(x, who, fn):
    with x.platform.request(getattr(x, who)) as (db, me):
        return fn(db, me)


def company(x, token, fn):
    with x.auth.request(token) as (db, st):
        return fn(db, st.principal)


def approve(x, token, template_id):
    pending = Pending()
    with x.auth.request(token) as (db, st):
        t = db.must("get_template", template_id=template_id)
        x.logs.approve_template(db, st, template_id, row_version=t["row_version"], comment=None, password=PW, code=None, pending=pending)
    pending.raise_if_any()


pg = requires_pg


@pg
def test_roles_of_ardva_staff(w):
    c = w.console
    with pytest.raises(Forbidden):
        ardva(w, "ops", lambda db, me: c.add_staff(db, me, email="x@ardva.example", full_name="X Y", role="super_admin"))
    for who in ("sup", "tpl", "con"):
        with pytest.raises(Forbidden):
            ardva(w, who, lambda db, me: c.people(db, me))
        with pytest.raises(Forbidden):
            ardva(w, who, lambda db, me: w.platform.set_status(db, me, w.tenant, status="suspended", row_version=1, reason="no reason"))
    # The database refuses too, whatever the service does.
    with pytest.raises(DomainError):
        ardva(w, "ops", lambda db, me: db.scalar("update_staff", staff_id=w.ids["sup"], full_name="S", role="super_admin", status="active", row_version=db.must("get_staff", staff_id=w.ids["sup"])["row_version"]))
    with pytest.raises(DomainError):  # not one's own role, and never the last super administrator
        ardva(w, "root", lambda db, me: c.change_staff(db, me, w.ids["root"], full_name="Root Person", role="support", status="active", reason="test", row_version=db.must("get_staff", staff_id=w.ids["root"])["row_version"]))


@pg
def test_consultant_sees_assigned_companies_only(w):
    c = w.console
    assert ardva(w, "con", lambda db, me: c.companies(db, me)) == []
    with pytest.raises(NotFound):
        ardva(w, "con", lambda db, me: c.company(db, me, w.beta))
    with pytest.raises(DomainError):  # the function in the database says no as well
        ardva(w, "con", lambda db, me: db.must("company_setup", tenant_id=w.beta))
    made = ardva(w, "ops", lambda db, me: c.assign(db, me, w.tenant, staff_id=w.ids["con"], purpose="Prepares the QC logbooks", starts_on=TODAY, ends_on=TODAY + dt.timedelta(days=30)))
    assert [t["code"] for t in ardva(w, "con", lambda db, me: c.companies(db, me))] == ["ALPHA"]
    with pytest.raises(NotFound):
        ardva(w, "con", lambda db, me: c.company(db, me, w.beta))
    page = ardva(w, "con", lambda db, me: c.company(db, me, w.tenant))
    assert page["setup"]["sites"][0]["departments"] == 1 and page["setup"]["departments"][0]["code"] == "QC"
    assert not page["may_manage"]
    ardva(w, "ops", lambda db, me: c.end_assignment(db, me, made["id"]))
    assert ardva(w, "con", lambda db, me: c.companies(db, me)) == []


@pg
def test_console_reads_no_company_record(w):
    for table in ("core.app_user", "logbook.entry", "logbook.template", "docs.document", "core.file_object"):
        with pytest.raises(Exception, match="permission denied"):
            with WireTxFactory(DB, "ardva_platform")(Context()) as db:
                db.sql(f"SELECT * FROM {table}")
    with pytest.raises(DomainError):
        ardva(w, "root", lambda db, me: db.one("shared_file", tenant_id=w.tenant, file_id=uuid.uuid4()))


@pg
def test_overview_counts_what_is_there(w):
    o = ardva(w, "root", lambda db, me: w.console.overview(db, me))
    assert (o["companies"], o["demo_companies"]) == (1, 1) and [x["name"] for x in o["onboarding"]] == ["Beta Company (test)"]
    rows = {c["code"]: c for c in ardva(w, "sup", lambda db, me: w.console.companies(db, me))}
    assert rows["ALPHA"]["sites"] == 1 and rows["ALPHA"]["modules"] == 3 and rows["BETA"]["modules"] == 0
    assert ardva(w, "root", lambda db, me: w.console.activity(db, me, w.tenant))


@pg
def test_agreement_and_module_rights(w):
    c = w.console
    data = {"number": "AG-1", "title": "Subscription 2027", "kind": "subscription", "starts_on": TODAY, "ends_on": TODAY + dt.timedelta(days=30), "signed_by_company": "Alpha Admin", "kept_at": "Contracts file", "notes": "", "status": "active"}
    a = ardva(w, "ops", lambda db, me: c.save_agreement(db, me, w.tenant, data))
    assert [x["id"] for x in ardva(w, "root", lambda db, me: c.overview(db, me))["agreements_ending"]] == [a["id"]]
    with pytest.raises(Forbidden):
        ardva(w, "tpl", lambda db, me: c.set_entitlement(db, me, w.tenant, "training", allowed=False, until=None, agreement_id=None, reason="Not in the agreement"))
    ardva(w, "ops", lambda db, me: c.set_entitlement(db, me, w.tenant, "training", allowed=False, until=None, agreement_id=a["id"], reason="Not in the agreement"))
    with pytest.raises(DomainError) as e:
        switch_on(w, "training")
    assert "agreement" in e.value.message
    ardva(w, "ops", lambda db, me: c.set_entitlement(db, me, w.tenant, "documents", allowed=False, until=None, agreement_id=None, reason="Left out"))
    with w.auth.request(w.designer) as (db, _):  # in use already: nobody is locked out of their records
        assert db.scalar("module_enabled", code="documents")
    ardva(w, "ops", lambda db, me: c.set_entitlement(db, me, w.tenant, "training", allowed=True, until=None, agreement_id=a["id"], reason="Added to the agreement"))
    switch_on(w, "training")
    mine = company(w, w.admin, lambda db, p: w.asks.arrangements(db, p))
    assert [x["number"] for x in mine["agreements"]] == ["AG-1"] and any(x["action"] == "ENTITLEMENT_SET" for x in mine["activity"])


@pg
def test_library_versions_need_a_second_person(w):
    c = w.console
    item = ardva(w, "tpl", lambda db, me: c.library_item(db, me, "1.1"))
    v1 = item["versions"][0]
    assert (v1["version_no"], v1["status"]) == (1, "published")
    data = {"category": v1["category"], "name": v1["name"], "purpose": "Shows who used the equipment", "department": "Production", "governing_sop": "Equipment operation", "header": v1["header"],
            "columns": [*v1["columns"], {"key": "area_temp", "label": "Area temperature", "type": "number", "unit": "°C"}], "layout": {}, "instructions": "One line per use.", "change_note": "Area temperature added"}
    d = ardva(w, "tpl", lambda db, me: c.draft_library(db, me, data, "1.1"))
    with pytest.raises(DomainError):  # one open version at a time
        ardva(w, "tpl2", lambda db, me: c.draft_library(db, me, data, "1.1"))
    def ver(db):  # on the same connection: a second one of the same person would wait for the first
        return db.must("library_version", version_id=d["id"])["row_version"]

    ardva(w, "tpl", lambda db, me: c.move_library(db, me, d["id"], status="in_review", note=None, row_version=ver(db)))
    with pytest.raises(DomainError):  # not edited while it is reviewed
        ardva(w, "tpl", lambda db, me: c.save_library(db, me, d["id"], {**data, "row_version": ver(db)}))
    with pytest.raises(SegregationOfDuties):
        ardva(w, "tpl", lambda db, me: c.move_library(db, me, d["id"], status="published", note=None, row_version=ver(db)))
    ardva(w, "tpl2", lambda db, me: c.move_library(db, me, d["id"], status="published", note=None, row_version=ver(db)))
    item = ardva(w, "tpl", lambda db, me: c.library_item(db, me, "1.1"))
    assert [(v["version_no"], v["status"]) for v in item["versions"]] == [(2, "published"), (1, "superseded")]
    assert ("added", "Area temperature") in {(x["change"], x["name"]) for x in item["versions"][0]["changes"]}
    made = company(w, w.designer, lambda db, p: w.logs.import_from_library(db, p, "1.1"))
    with w.auth.request(w.designer) as (db, _):
        t = db.must("get_template", template_id=made["id"])
    assert t["origin"]["library_version"] == 2 and t["instructions"] == "One line per use."


ASK = {"kind": "new", "title": "Alcohol use log for the laboratory", "description": "A log of ethanol taken from store, with the balance left.", "reason": "Excise rules ask for it", "proposed": "Balance column",
       "justification": "", "procedure": "SOP/QC/004", "keeping": "electronic", "priority": "normal", "needed_by": None, "library_id": "1.2", "template_code": None, "attachments": []}


def act_(x, rid, action, message=None):
    return company(x, x.designer, lambda db, p: x.asks.step(db, p, rid, action=action, message=message, row_version=x.asks.get(db, p, rid)["row_version"]))


def move(x, who, rid, status, message=None):
    return ardva(x, who, lambda db, me: x.console.step(db, me, rid, status=status, message=message, row_version=x.console.request(db, me, rid)["row_version"]))


@pg
def test_a_request_to_the_companys_own_approval(w):
    c, a = w.console, w.asks
    with pytest.raises(Forbidden):
        company(w, w.reader, lambda db, p: a.create(db, p, ASK))
    with w.auth.request(w.designer) as (db, st):
        sketch = w.files.upload(db, st, data=b"%PDF-1.4 sketch", name="sketch.pdf", content_type="application/pdf")["id"]
    made = company(w, w.designer, lambda db, p: a.create(db, p, {**ASK, "site_id": w.site, "department_id": w.dept, "attachments": [sketch]}))
    rid = made["id"]
    assert made["number"].startswith("LBR-")
    assert ardva(w, "root", lambda db, me: c.requests(db, me, open_only=True)) == []  # a draft stays with the company
    act_(w, rid, "submit")
    assert [r["number"] for r in ardva(w, "tpl", lambda db, me: c.requests(db, me, open_only=True))] == [made["number"]]
    with pytest.raises(Forbidden):
        move(w, "sup", rid, "received")
    move(w, "tpl", rid, "received")
    assert ardva(w, "sup", lambda db, me: c.file(db, me, rid, sketch))[1] == b"%PDF-1.4 sketch"
    move(w, "tpl", rid, "under_review")
    ardva(w, "tpl", lambda db, me: c.say(db, me, rid, message="Check with the excise expert first", internal=True))
    move(w, "tpl", rid, "info_requested", "Which unit is the balance kept in?")
    seen = company(w, w.designer, lambda db, p: a.get(db, p, rid))
    assert seen["status"] == "info_requested" and not any("excise expert" in (e["message"] or "") for e in seen["events"])
    assert company(w, w.designer, lambda db, p: a.tasks(db, p))["requests_to_answer"]
    act_(w, rid, "answer", "In litres")
    move(w, "tpl", rid, "accepted")
    with pytest.raises(Conflict):  # work starts when the request is in development
        ardva(w, "tpl", lambda db, me: c.start_adaptation(db, me, tenant_id=w.tenant, request_id=rid, library_id=None, template_code=None))
    move(w, "tpl", rid, "in_development")
    ad = ardva(w, "tpl", lambda db, me: c.start_adaptation(db, me, tenant_id=w.tenant, request_id=rid, library_id=None, template_code=None))["id"]
    view = ardva(w, "tpl", lambda db, me: c.adaptation(db, me, ad))
    assert view["identity"]["site"]["name"] == "Nairobi plant" and view["identity"]["department"]["code"] == "QC" and view["changes"] == []
    data = {**{k: view[k] for k in ("name", "purpose", "header", "columns", "layout", "instructions")}, "row_version": view["row_version"], "note": "Balance in litres"}
    data["columns"] = [*data["columns"][:-1], {"key": "balance_l", "label": "Balance", "type": "number", "unit": "L"}]
    data["layout"] = {}
    ardva(w, "tpl", lambda db, me: c.save_adaptation(db, me, ad, data))
    assert ardva(w, "tpl", lambda db, me: c.preview(db, me, {**data, "adaptation_id": ad})).startswith(b"%PDF")
    with pytest.raises(NotFound):  # not on the company's side before it is sent
        company(w, w.designer, lambda db, p: a.adaptation(db, p, ad))
    send = lambda i: ardva(w, "tpl", lambda db, me: c.send_adaptation(db, me, i, row_version=c.adaptation(db, me, i)["row_version"], message="Please review"))  # noqa: E731
    send(ad)
    with pytest.raises(DomainError):  # Ardva cannot decide for the company
        ardva(w, "root", lambda db, me: db.scalar("decide_adaptation", adaptation_id=ad, status="approved", by_name="x", reason=None, template_id=None, row_version=c.adaptation(db, me, ad)["row_version"]))
    for status in ("approved", "awaiting_change_control"):
        with pytest.raises(Invalid):
            move(w, "root", rid, status)
        with pytest.raises(DomainError):
            ardva(w, "root", lambda db, me: db.scalar("move_request", request_id=rid, status=status, reason=None, template_id=None, row_version=c.request(db, me, rid)["row_version"]))

    # Sent back once, then taken over.
    got = company(w, w.designer, lambda db, p: a.adaptation(db, p, ad))
    assert {x["change"] for x in got["changes"]} >= {"added", "removed"}
    company(w, w.designer, lambda db, p: a.refuse(db, p, ad, reason="A column for the signature of the store is missing", again=True, row_version=got["row_version"]))
    ad2 = ardva(w, "tpl", lambda db, me: c.start_adaptation(db, me, tenant_id=w.tenant, request_id=rid, library_id=None, template_code=None))["id"]
    v2 = ardva(w, "tpl", lambda db, me: c.adaptation(db, me, ad2))
    assert v2["round"] == 2 and any(x["key"] == "balance_l" for x in v2["columns"])
    send(ad2)
    take = {"code": "QC-ALC", "department_id": w.dept, "governing_document_id": None, "form_no": None, "verify_all": False, "change_reason": "New log for excise goods", "quality_change_id": None}
    with pytest.raises(Forbidden):
        company(w, w.approver, lambda db, p: a.take_over(db, p, ad2, row_version=v2["row_version"] + 1, **take))
    out = company(w, w.designer, lambda db, p: a.take_over(db, p, ad2, row_version=a.adaptation(db, p, ad2)["row_version"], **take))
    with w.auth.request(w.designer) as (db, _):
        t = db.must("get_template", template_id=out["template_id"])
        assert t["status"] == "draft" and t["origin"]["adaptation_id"] == str(ad2)  # nothing is in use yet
        assert db.one("effective_template", code="QC-ALC") is None
    with pytest.raises(DomainError):
        move(w, "root", rid, "completed")  # not before the company approved
    with pytest.raises(Forbidden):
        approve(w, w.designer, out["template_id"])
    approve(w, w.approver, out["template_id"])
    done = ardva(w, "tpl", lambda db, me: c.request(db, me, rid))
    assert done["status"] == "approved" and done["template_version"] and [x["status"] for x in done["adaptations"]] == ["approved", "rejected"]
    move(w, "tpl", rid, "completed")
    rep = ardva(w, "root", lambda db, me: c.reports(db, me))
    assert (rep["adaptations_approved"], rep["adaptations_refused"], rep["approved_first_time"]) == (1, 1, 0)


@pg
def test_change_of_a_format_in_use_waits_beside_it(w):
    c, a = w.console, w.asks
    ad = ardva(w, "ops", lambda db, me: c.start_adaptation(db, me, tenant_id=w.tenant, request_id=None, library_id=None, template_code="QC-ALC"))["id"]
    view = ardva(w, "ops", lambda db, me: c.adaptation(db, me, ad))
    data = {**{k: view[k] for k in ("name", "purpose", "header", "columns", "instructions")}, "layout": {}, "row_version": view["row_version"], "name": "Alcohol use and balance log"}
    ardva(w, "ops", lambda db, me: c.save_adaptation(db, me, ad, data))
    ardva(w, "ops", lambda db, me: c.send_adaptation(db, me, ad, row_version=c.adaptation(db, me, ad)["row_version"], message=None))
    out = company(w, w.designer, lambda db, p: a.take_over(db, p, ad, row_version=a.adaptation(db, p, ad)["row_version"], code=None, department_id=w.dept, governing_document_id=None, form_no=None, verify_all=False,
                                                           change_reason="Clearer title", quality_change_id=None))
    with w.auth.request(w.designer) as (db, _):
        assert db.must("effective_template", code="QC-ALC")["version_no"] == 1
    approve(w, w.approver, out["template_id"])
    with w.auth.request(w.designer) as (db, _):
        now = db.must("effective_template", code="QC-ALC")
    assert now["version_no"] == 2 and now["name"] == "Alcohol use and balance log"
    company_side = company(w, w.designer, lambda db, p: a.adaptation(db, p, ad))
    assert company_side["status"] == "approved" and company_side["decided_by_name"] == "Log Designer"


@pg
def test_requests_stay_within_the_company(w):
    with make_tx("ardva_app", DB)(Context(tenant_id=w.beta, actor="Beta")) as db:
        assert db.all("my_requests") == [] and db.all("my_adaptations") == [] and db.all("ardva_activity") == []
    with make_tx("ardva_app", DB)(Context(tenant_id=w.tenant, actor="Alpha")) as db:
        assert len(db.all("my_requests")) == 1
