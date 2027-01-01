"""Company identity, QMS settings, numbering by department, deputies and refused access, through the services
against a real PostgreSQL."""

from __future__ import annotations

import datetime as dt

import pytest

from app.domain import company_config as cfg
from app.domain.errors import Conflict, Forbidden, Invalid, SignatureFailed, StaleVersion
from app.domain.numbering import format_number, validate_pattern
from app.services.admin import NumberingService, OrgService
from app.services.common import Pending
from app.services.configuration import ConfigurationService, OrganisationService
from tests.pgutil import requires_pg
from tests.test_stream_c import world
from tests.test_training_library import PW, person

DB = "ardva_configtest"
SIG = {"password": PW, "code": None}


# ---- rules without a database ---------------------------------------------------------------------------
def test_patterns():
    at = dt.date(2027, 3, 9)
    assert format_number("{DEPT}/LOG/{NNN}/{YYYY}", 7, at, dept="QA") == "QA/LOG/007/2027"
    assert format_number("{CO}-{SITE}-{SEQ:2}", 123, at, co="ALPHA", site="NBO") == "ALPHA-NBO-123"
    for bad, kw in (("NO-NUMBER", {}), ("{NNN}{SEQ}", {}), ("LOG/{NNN}", {"reset_yearly": True}), ("LOG/{NNN}", {"scope": "department"}), ("<b>{NNN}", {})):
        with pytest.raises(Invalid):
            validate_pattern(bad, **kw)


def test_starting_points_are_valid_and_bands_cover_every_score():
    settings = cfg.QmsSettings.model_validate(cfg.starting_settings())
    assert [settings.risk.band(n).name for n in (1, 20, 21, 59, 60, 125)] == ["Acceptable", "Acceptable", "Review", "Review", "Unacceptable", "Unacceptable"]
    assert set(cfg.ready_made()) == {"standard_sop", "compact_landscape", "reviewed_sop_set", "work_instruction", "form", "report"}
    gap = cfg.starting_settings()
    gap["risk"]["bands"][1]["low"] = 25
    with pytest.raises(Invalid) as e:
        cfg.check("qms_settings", gap)
    assert "without a gap" in e.value.message
    with pytest.raises(Invalid):  # a page that cannot be identified when it comes loose
        cfg.check("document_template", {**cfg.ready_made()["form"], "header": {"fields": ["company", "title"]}})


def test_differences_name_the_place():
    d = cfg.differences({"a": 1, "l": [{"x": 1}], "e": None}, {"a": 2, "l": [{"x": 1}, {"x": 3}], "e": ""})
    assert d == [{"field": "a", "before": 1, "after": 2}, {"field": "l[2]", "before": None, "after": {"x": 3}}]


# ---- through the services ------------------------------------------------------------------------------------
@pytest.fixture(scope="module")
def w():
    x = world(DB)
    x.c = ConfigurationService(x.auth, x.sig)
    x.o, x.org, x.n = OrganisationService(), OrgService(), NumberingService()
    x.rev, x.rev_id = person(x, "conf.reviewer", "Config Reviewer", ["config_reviewer"])
    x.head, x.head_id = person(x, "qa.head", "Head Of QA", ["qa_head"])
    x.plain, x.plain_id = person(x, "plain.one", "Plain One", [])
    with x.auth.request(x.admin) as (db, st):
        x.site = x.org.create_site(db, st.principal, code="NBO", name="Nairobi plant", address="Enterprise Road")["id"]
        x.qa_dept = x.org.create_department(db, st.principal, code="QA", name="Quality assurance", site_id=x.site)["id"]
    return x


def run(w, token, method, *args, **kw):
    pending = Pending()
    with w.auth.request(token) as (db, st):
        out = getattr(w.c, method)(db, st if method in ("submit", "decide") else st.principal, *args, **kw, **({"pending": pending} if method in ("submit", "decide") else {}))
    pending.raise_if_any()
    return out


def through(w, kind, subject, content, reason="Annual review"):
    c = run(w, w.admin, "propose", kind, subject, {"content": content, "reason": reason, "impact": "New pages carry the new values from the effective date."})
    run(w, w.admin, "submit", c["id"], row_version=1, signature=SIG)
    run(w, w.rev, "decide", c["id"], accept=True, note=None, signature=SIG)
    out = run(w, w.head, "decide", c["id"], accept=True, note=None, signature=SIG)
    assert out["status"] == "approved"
    return c, run(w, w.head, "activate", c["id"], "Checked against the certificate")


@requires_pg
def test_identity_change_end_to_end(w):
    ident = {"legal_name": "Alpha Pharma Limited", "registered_address": "Enterprise Road, Nairobi", "licences": [{"authority": "PPB", "number": "L-1"}]}
    c = run(w, w.admin, "propose", "company", "company", {"content": ident, "reason": "Certificate of change of name", "impact": ""})
    with pytest.raises(Invalid):  # no impact assessment
        run(w, w.admin, "submit", c["id"], row_version=1, signature=SIG)
    run(w, w.admin, "update", c["id"], {"content": ident, "reason": "Certificate of change of name", "impact": "All new documents and logbooks", "row_version": 1})
    with pytest.raises(SignatureFailed):
        run(w, w.admin, "submit", c["id"], row_version=2, signature={"password": "wrong-one", "code": None})
    run(w, w.admin, "submit", c["id"], row_version=2, signature=SIG)
    with pytest.raises(StaleVersion):
        run(w, w.admin, "update", c["id"], {"content": ident, "reason": "Changed my mind", "impact": "x", "row_version": 3})
    with pytest.raises(Forbidden):  # the proposer holds no review permission
        run(w, w.admin, "decide", c["id"], accept=True, note=None, signature=SIG)
    run(w, w.rev, "decide", c["id"], accept=True, note="Compared with the certificate", signature=SIG)
    with pytest.raises(Forbidden):
        run(w, w.rev, "decide", c["id"], accept=True, note=None, signature=SIG)
    assert run(w, w.head, "decide", c["id"], accept=True, note=None, signature=SIG)["status"] == "approved"
    assert run(w, w.admin, "activate", c["id"], "Letterhead checked")["version_no"] == 1
    seen = run(w, w.head, "change", c["id"])
    assert {"field": "legal_name", "before": "Demo Company Alpha (test)", "after": "Alpha Pharma Limited"} in seen["differences"]
    assert [s["signed_by_name"] for s in seen["steps"]] == ["Config Reviewer", "Head Of QA"]
    with w.auth.request(w.admin) as (db, st):
        assert db.scalar("identity_now", site_id=None, department_id=w.qa_dept)["site"]["code"] == "NBO"
    with pytest.raises(Invalid):  # the department's name is controlled from now on
        with w.auth.request(w.admin) as (db, st):
            w.org.update_department(db, st.principal, w.qa_dept, name="Quality", site_id=w.site, active=True, row_version=1, reason="Shorter")


@requires_pg
def test_refusal_keeps_the_old_version(w):
    c = run(w, w.admin, "propose", "department", str(w.qa_dept), {"content": {"code": "QS", "name": "Quality systems"}, "reason": "Reorganisation", "impact": "Every number with the code"})
    run(w, w.admin, "submit", c["id"], row_version=1, signature=SIG)
    with pytest.raises(Invalid):
        run(w, w.rev, "decide", c["id"], accept=False, note="", signature=SIG)
    assert run(w, w.rev, "decide", c["id"], accept=False, note="The board has not decided this", signature=SIG)["status"] == "rejected"
    with pytest.raises((Invalid, Conflict)):
        run(w, w.head, "activate", c["id"], "Anyway")
    assert run(w, w.head, "current", "department", str(w.qa_dept))["current"] is None


@requires_pg
def test_settings_drive_numbers(w):
    s = run(w, w.admin, "starting_point", "qms_settings")["content"]
    s["numbering"]["logbook.logbook"] = {"label": "Logbook", "pattern": "{DEPT}/LOG/{NNN}/{YYYY}", "reset_yearly": True, "scope": "department"}
    through(w, "qms_settings", "qms", s)
    year = dt.date.today().year
    with w.auth.request(w.admin) as (db, st):
        assert db.scalar("issue_number", key="logbook.logbook", department_id=w.qa_dept, site_id=None) == f"QA/LOG/001/{year}"
        row = next(r for r in w.n.list(db, st.principal) if r["key"] == "logbook.logbook")
        assert row["controlled"] and row["counter_scope"] == "department"
    with pytest.raises(Invalid):
        with w.auth.request(w.admin) as (db, st):
            w.n.update(db, st.principal, "logbook.logbook", pattern="LB-{SEQ}", reset_yearly=False, row_version=row["row_version"], reason="Shorter")
    assert run(w, w.head, "preview_number", pattern="{DEPT}/{NNN}", reset_yearly=False, scope="department")["examples"] == ["QA/001", "QA/002", "QA/027"]
    # settings that ask for a change control stop a change without one
    s["change_control_for"] = ["company"]
    through(w, "qms_settings", "qms", s)
    live = run(w, w.admin, "current", "company", "company")["live"]
    c = run(w, w.admin, "propose", "company", "company", {"content": {**live, "phone": "+254 700 000000"}, "reason": "New switchboard", "impact": "Letterheads only"})
    with pytest.raises(Invalid) as e:
        run(w, w.admin, "submit", c["id"], row_version=1, signature=SIG)
    assert e.value.code == "change_control_needed"
    diff = run(w, w.admin, "compare", "qms_settings", "qms", 1, 2)["differences"]
    assert [d["field"] for d in diff] == ["change_control_for"]


@requires_pg
def test_two_people_never_get_one_number(w):
    import threading
    got, errors = [], []

    def take():
        try:
            for _ in range(5):
                with w.tx_ctx() as db:
                    got.append(db.scalar("issue_number", key="logbook.logbook", department_id=w.qa_dept, site_id=None))
        except Exception as e:  # noqa: BLE001
            errors.append(e)
    from app.db.base import Context
    w.tx_ctx = lambda: w.tx(Context(tenant_id=w.tenant, actor="Test"))
    threads = [threading.Thread(target=take) for _ in range(4)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert not errors and len(set(got)) == 20


@requires_pg
def test_deputy_signs_for_the_head_while_away(w):
    today = dt.date.today()
    with w.auth.request(w.head) as (db, st):
        d = w.o.name_deputy(db, st.principal, {"deputy_id": w.plain_id, "permissions": ["config.approve", "config.read"], "starts_on": today, "ends_on": today, "reason": "Away today"})
    with pytest.raises(Invalid), w.auth.request(w.head) as (db, st):
        w.o.answer(db, st.principal, d["id"], status="accepted", row_version=1, reason=None)
    with w.auth.request(w.plain) as (db, st):
        w.o.answer(db, st.principal, d["id"], status="accepted", row_version=1, reason=None)
    c = run(w, w.admin, "propose", "department", str(w.qa_dept), {"content": {"code": "QA", "name": "Quality assurance and systems"}, "reason": "Reorganisation", "impact": "Names on new pages"})
    run(w, w.admin, "submit", c["id"], row_version=1, signature=SIG)
    run(w, w.rev, "decide", c["id"], accept=True, note=None, signature=SIG)
    assert run(w, w.plain, "decide", c["id"], accept=True, note=None, signature=SIG)["status"] == "approved"
    run(w, w.plain, "activate", c["id"], "Name plates changed")
    with w.auth.request(w.plain) as (db, st):
        w.o.answer(db, st.principal, d["id"], status="revoked", row_version=2, reason="The head is back")
    with pytest.raises(Forbidden):
        run(w, w.plain, "overview")


@requires_pg
def test_refused_access_is_recorded(w):
    with pytest.raises(Forbidden):
        with w.auth.request(w.plain) as (db, st):
            w.n.list(db, st.principal)
    with w.auth.request(w.head) as (db, st):
        last = w.o.denials(db, st.principal)[0]
    assert last["full_name"] == "Plain One" and last["details"]["permission"] == "numbering.manage"
