"""Deviations and CAPA end to end against a real PostgreSQL."""

from __future__ import annotations

import base64
import datetime as dt
import os

import pytest

from app.core.config import Settings
from app.db.base import Context
from app.domain.errors import Conflict, Forbidden, Invalid, NotFound, SegregationOfDuties
from app.security import passwords
from app.security.tokens import SecretBox
from app.services.admin import ModuleService, RoleService, SignatureService, UserService
from app.services.auth import AuthService
from app.services.common import Pending
from app.services.overview import OverviewService
from app.services.quality import QualityService
from app.services.tasks import TaskService
from tests.pgutil import migrate, requires_pg
from tests.pgwire import WireTxFactory
from tests.test_services import make_tx
from tests.test_training_library import PW, first_sign_in, person, switch_on

pytestmark = requires_pg
DB = "ardva_qualitytest"
NOW = dt.datetime.now(dt.timezone.utc)
TODAY = dt.date.today()


class W:
    pass


@pytest.fixture(scope="module")
def w():
    migrate(DB)
    x = W()
    settings = Settings(secret_box_key=base64.b64encode(os.urandom(32)).decode(),
                        badge_pepper=base64.b64encode(os.urandom(32)).decode())
    x.tx = make_tx("ardva_app", DB)
    x.auth = AuthService(x.tx, SecretBox(settings.secret_box_key), settings)
    x.sig = SignatureService()
    x.modules = ModuleService(x.auth, x.sig)
    x.q = QualityService(x.auth, x.sig)
    x.tasks = TaskService(x.q)
    x.users, x.roles = UserService(), RoleService()
    temp = passwords.temporary_password()
    with WireTxFactory(DB, "ardva_platform")(Context()) as db:
        x.tenant = db.sql("SELECT core.provision_tenant('ALPHA', 'Demo Company Alpha (test)', 'cloud', 'pharma', "
                          "'Africa/Nairobi', true, 'admin.alpha', 'Alpha Admin', 'a@alpha.test', $1, 'Test Staff') AS t",
                          passwords.hash_password(temp))[0]["t"]
    with WireTxFactory(DB, "postgres")(Context(tenant_id=x.tenant, actor="Test harness", reason="Set-up")) as db:
        db.sql("UPDATE core.tenant_setting SET mfa_required = false")
    x.admin = first_sign_in(x, "admin.alpha", temp)
    assert switch_on(x, "quality")["roles_added"] == 10
    x.op, x.op_id = person(x, "operator.one", "Operator One", ["deviation_reporter"])
    x.inv, x.inv_id = person(x, "investigator.one", "Investigator One", ["investigator"])
    x.qa, x.qa_id = person(x, "qa.one", "QA One", ["qa_officer"])
    x.appr, x.appr_id = person(x, "approver.one", "Approver One", ["qa_approver"])
    return x


def report(w, **over):
    data = dict(title="Cold room 1 above 8 °C", description="Cold room 1 read 9.4 °C for two hours overnight",
                category="equipment", department_id=None, location="Cold room 1", batches=["b1001", "B1002", " "],
                occurred_at=NOW - dt.timedelta(hours=10), discovered_at=NOW - dt.timedelta(hours=2),
                immediate_action="Stock quarantined and moved to cold room 2")
    data.update(over)
    with w.auth.request(w.op) as (db, st):
        return w.q.report(db, st.principal, **data)


def dev(w, token, deviation_id):
    with w.auth.request(token) as (db, st):
        return w.q.get(db, st.principal, deviation_id)["deviation"]


def test_01_reporting(w):
    with pytest.raises(Invalid):
        report(w, discovered_at=NOW - dt.timedelta(hours=12))
    with pytest.raises(Invalid):
        report(w, batches=["B1001; DROP"])
    w.dev = report(w)
    year = TODAY.year
    assert w.dev["number"] == f"DEV-{year}-0001"
    d = dev(w, w.op, w.dev["id"])
    assert d["status"] == "reported" and d["batches"] == ["B1001", "B1002"] and d["reported_late"] is False
    with w.auth.request(w.op) as (db, st):
        assert [x["number"] for x in w.q.deviations(db, st.principal)] == [w.dev["number"]], "a reporter sees their own"
    with w.auth.request(w.qa) as (db, st):
        assert [x["number"] for x in w.tasks.for_user(db, st.principal)["deviations_to_triage"]] == [w.dev["number"]]
        assert w.q.deviations(db, st.principal, search="B1002")[0]["number"] == w.dev["number"]


def test_02_triage_sets_class_investigator_and_due_date(w):
    with w.auth.request(w.op) as (db, st):
        with pytest.raises(Forbidden):
            w.q.triage(db, st.principal, w.dev["id"], row_version=1, classification="minor", reason="Small",
                       investigator_id=w.inv_id)
    version = dev(w, w.qa, w.dev["id"])["row_version"]
    with w.auth.request(w.qa) as (db, st):
        out = w.q.triage(db, st.principal, w.dev["id"], row_version=version,
                         classification="major", reason="Two released batches stored out of range",
                         investigator_id=w.inv_id)
    assert out["due_date"] == TODAY + dt.timedelta(days=30)
    with w.auth.request(w.inv) as (db, st):
        assert [x["number"] for x in w.tasks.for_user(db, st.principal)["investigations"]] == [w.dev["number"]]


def test_03_investigation_needs_root_cause_and_capa(w):
    with w.auth.request(w.qa) as (db, st):
        with pytest.raises(Forbidden):  # QA does not write the investigation
            w.q.save_investigation(db, st.principal, w.dev["id"], row_version=2, root_cause_method="five_whys",
                                   root_cause_category="equipment", root_cause="x" * 12, product_impact="none",
                                   other_batches="none", conclusion="ok", no_capa_reason=None)
    with w.auth.request(w.inv) as (db, st):
        d = w.q.get(db, st.principal, w.dev["id"])["deviation"]
        with pytest.raises(Invalid) as e:
            w.q.submit(db, st.principal, w.dev["id"], row_version=d["row_version"])
        assert e.value.code == "investigation_incomplete"
        w.q.save_investigation(db, st.principal, w.dev["id"], row_version=d["row_version"], root_cause_method="five_whys",
                               root_cause_category="equipment",
                               root_cause="Door seal worn; the door did not close fully after loading",
                               product_impact="Stability data cover 2 h at up to 25 °C; no impact",
                               other_batches="No other batches were in the room", conclusion="No impact on quality",
                               no_capa_reason=None)
        d = w.q.get(db, st.principal, w.dev["id"])["deviation"]
        with pytest.raises(Invalid) as e:
            w.q.submit(db, st.principal, w.dev["id"], row_version=d["row_version"])
        assert e.value.code == "capa_needed"
    with w.auth.request(w.qa) as (db, st):
        with pytest.raises(Invalid):
            w.q.create_capa(db, st.principal, deviation_id=w.dev["id"], source="deviation", kind="corrective",
                            action="Replace the door seal of cold room 1", owner_id=w.inv_id, due_date=TODAY + dt.timedelta(days=14),
                            effectiveness_criteria="No door alarm for three months", effectiveness_due=TODAY)
        w.capa = w.q.create_capa(db, st.principal, deviation_id=w.dev["id"], source="deviation", kind="corrective",
                                 action="Replace the door seal of cold room 1", owner_id=w.inv_id,
                                 due_date=TODAY + dt.timedelta(days=14),
                                 effectiveness_criteria="No temperature excursion or door alarm for three months",
                                 effectiveness_due=TODAY + dt.timedelta(days=104))
    assert w.capa["number"] == f"CAPA-{TODAY.year}-0001"
    with w.auth.request(w.inv) as (db, st):
        d = w.q.get(db, st.principal, w.dev["id"])["deviation"]
        w.q.submit(db, st.principal, w.dev["id"], row_version=d["row_version"])
        assert [c["number"] for c in w.tasks.for_user(db, st.principal)["capas_to_do"]] == [w.capa["number"]]


def test_04_return_and_signed_closure(w):
    with w.auth.request(w.appr) as (db, st):
        assert [x["number"] for x in w.tasks.for_user(db, st.principal)["deviations_to_approve"]] == [w.dev["number"]]
        d = w.q.get(db, st.principal, w.dev["id"])["deviation"]
        w.q.return_investigation(db, st.principal, w.dev["id"], row_version=d["row_version"],
                                 reason="Attach the data logger print-out")
    with w.auth.request(w.inv) as (db, st):
        d = w.q.get(db, st.principal, w.dev["id"])["deviation"]
        assert d["status"] == "investigation" and d["returned_reason"] == "Attach the data logger print-out"
        w.q.save_investigation(db, st.principal, w.dev["id"], row_version=d["row_version"], root_cause_method="five_whys",
                               root_cause_category="equipment", root_cause=d["root_cause"],
                               product_impact=d["product_impact"] + " (logger print-out DL-118 attached)",
                               other_batches=d["other_batches"], conclusion=d["conclusion"], no_capa_reason=None)
        d = w.q.get(db, st.principal, w.dev["id"])["deviation"]
        w.q.submit(db, st.principal, w.dev["id"], row_version=d["row_version"])
    with w.auth.request(w.qa) as (db, st):  # no CAPAs once the investigation is submitted
        with pytest.raises(Conflict):
            w.q.create_capa(db, st.principal, deviation_id=w.dev["id"], source="deviation", kind="preventive",
                            action="Add door alarms to every cold room", owner_id=w.inv_id,
                            due_date=TODAY + dt.timedelta(days=30), effectiveness_criteria="Alarms tested monthly",
                            effectiveness_due=TODAY + dt.timedelta(days=60))
    pending = Pending()
    with w.auth.request(w.appr) as (db, st):
        d = w.q.get(db, st.principal, w.dev["id"])["deviation"]
        out = w.q.close(db, st, w.dev["id"], row_version=d["row_version"], comment="Investigation adequate",
                        password=PW, code=None, pending=pending)
    pending.raise_if_any()
    assert out["signature"]["id"]
    with w.auth.request(w.appr) as (db, st):
        got = w.q.get(db, st.principal, w.dev["id"])
    assert got["deviation"]["status"] == "closed" and [s["meaning"] for s in got["signatures"]] == ["approved"]


def test_05_capa_done_and_verified_after_closure(w):
    with w.auth.request(w.qa) as (db, st):
        c = w.q.capas(db, st.principal)[0]
        with pytest.raises(Forbidden):
            w.q.implement(db, st.principal, w.capa["id"], row_version=c["row_version"], implementation="Done by QA instead",
                          evidence_file_id=None)
    with w.auth.request(w.inv) as (db, st):
        w.q.implement(db, st.principal, w.capa["id"], row_version=c["row_version"],
                      implementation="Seal replaced by engineering, work order WO-118", evidence_file_id=None)
    pending = Pending()
    with w.auth.request(w.qa) as (db, st):
        c = w.q.capas(db, st.principal)[0]
        assert c["status"] == "implemented" and c["check_due"] is False
        out = w.q.verify(db, st, w.capa["id"], row_version=c["row_version"], effective=True,
                         result="No excursion or door alarm in the three months after", password=PW, code=None,
                         pending=pending)
    pending.raise_if_any()
    assert out["status"] == "effective"


def test_06_cancelling_a_report_is_signed(w):
    d = report(w, title="Planned shutdown logged as deviation", description="Planned maintenance shutdown of AHU-2")
    pending = Pending()
    with w.auth.request(w.qa) as (db, st):
        out = w.q.cancel(db, st, d["id"], row_version=1, reason="Planned work under change control CC-12",
                         password="wrong-password", code=None, pending=pending)
    assert out is None
    with pytest.raises(Exception):
        pending.raise_if_any()
    pending = Pending()
    with w.auth.request(w.qa) as (db, st):
        w.q.cancel(db, st, d["id"], row_version=1, reason="Planned work under change control CC-12", password=PW,
                   code=None, pending=pending)
    pending.raise_if_any()
    assert dev(w, w.qa, d["id"])["status"] == "cancelled"


def test_07_segregation_of_duties(w):
    d = report(w, title="Label roll mix-up on line 2", description="Two label rolls of different strengths on line 2",
               category="material", batches=["B2001"])
    with w.auth.request(w.qa) as (db, st):
        w.q.triage(db, st.principal, d["id"], row_version=1, classification="minor", reason="Caught before use",
                   investigator_id=w.appr_id)  # the approver is the investigator this time
    with w.auth.request(w.appr) as (db, st):
        with pytest.raises(Forbidden):  # an approver without the investigate permission
            w.q.submit(db, st.principal, d["id"], row_version=2)
        assert w.tasks.for_user(db, st.principal)["deviations_to_approve"] == []
        with pytest.raises(SegregationOfDuties):
            w.q.return_investigation(db, st.principal, d["id"], row_version=2, reason="Mine")


def test_08_home_figures_agree_with_the_lists(w):
    home = OverviewService()
    with w.auth.request(w.qa) as (db, st):
        got = home.for_user(db, st.principal)
        rows = w.q.deviations(db, st.principal, open_only=True)
        capas = w.q.capas(db, st.principal, open_only=False)
    c = got["quality"]["counts"]
    assert set(got) == {"quality"}  # only modules that are on and that the person may read
    assert c["deviations_open"] == len(rows) and c["deviations_overdue"] == sum(1 for r in rows if r["overdue"])
    assert c["deviations_to_classify"] == sum(1 for r in rows if r["status"] == "reported")
    assert c["capas_open"] == sum(1 for r in capas if r["status"] == "open")
    assert c["capas_to_check"] == sum(1 for r in capas if r["status"] == "implemented")
    months = got["quality"]["deviation_months"]
    assert len(months) == 12 and len(got["quality"]["capa_months"]) == 12
    assert sum(m["reported"] for m in months) == 2  # the cancelled report is not counted
    assert all(m["reported"] == m["minor"] + m["major"] + m["critical"] + m["unclassified"] for m in months)
    assert sum(m["effective"] for m in got["quality"]["capa_months"]) == 1
    with w.auth.request(w.op) as (db, st):
        assert home.for_user(db, st.principal) == {}  # a reporter reads no company figures


def test_09_search_shows_only_what_the_person_may_open(w):
    home = OverviewService()
    mine = report(w, title="Balance BAL-7 out of level", description="Bubble outside the ring at the start of shift")
    with w.auth.request(w.qa) as (db, st):
        number = w.q.get(db, st.principal, w.dev["id"])["deviation"]["number"]
    with w.auth.request(w.qa) as (db, st):
        found = home.find(db, st.principal, number.lower())
        assert found[0]["number"] == number and found[0]["kind"] == "deviations"
        assert any(r["kind"] == "capas" for r in home.find(db, st.principal, "CAPA-"))
        assert home.find(db, st.principal, "x") == [] and home.find(db, st.principal, "%%") == []  # no wildcards from outside
        assert [r["number"] for r in home.find(db, st.principal, "BAL-7")] == [mine["number"]]
    with w.auth.request(w.op) as (db, st):
        assert [r["number"] for r in home.find(db, st.principal, "BAL-7")] == [mine["number"]]  # their own report
        assert {r["kind"] for r in home.find(db, st.principal, "-20")} == {"deviations"}
    with w.auth.request(w.admin) as (db, st):
        assert home.find(db, st.principal, "BAL-7") == []  # an administrator has no quality permission


def test_10_one_capa_for_its_owner_and_for_quality(w):
    for who in (w.inv, w.qa):
        with w.auth.request(who) as (db, st):
            got = w.q.capa(db, st.principal, w.capa["id"])
            assert got["capa"]["status"] == "effective" and [s["meaning"] for s in got["signatures"]] == ["verified"]
            assert got["capa"]["deviation_root_cause"] and got["capa"]["verified_by_name"] == "QA One"
            with pytest.raises(NotFound):
                w.q.capa(db, st.principal, w.dev["id"])
    with w.auth.request(w.op) as (db, st):
        with pytest.raises(Forbidden):
            w.q.capa(db, st.principal, w.capa["id"])
