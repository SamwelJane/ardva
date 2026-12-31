"""Document management and e-logbooks end to end against a real PostgreSQL:
module switch, numbering, the signed review-approve-release cycle with
segregation of duties, effective dates and superseding, controlled copies,
returns and retirement; logbook templates, entries, excursions, second-person
verification, corrections and closing."""

from __future__ import annotations

import base64
import datetime as dt
import os

import pytest

from app.core.config import Settings
from app.db.base import Context
from app.domain.errors import (Conflict, Forbidden, Invalid, ReasonRequired, SegregationOfDuties, SignatureFailed)
from app.security import passwords
from app.security.tokens import SecretBox
from app.services.admin import ModuleService, RoleService, SettingsService, SignatureService, UserService
from app.services.audit_files import AuditService
from app.services.auth import AuthService
from app.services.common import Pending, RequestMeta
from app.services.documents import DocumentService
from app.services.logbooks import LogbookService
from tests.pgutil import migrate, requires_pg
from tests.pgwire import WireTxFactory
from tests.test_services import make_tx

pytestmark = requires_pg
DB = "ardva_doctest"
META = RequestMeta(ip="10.0.0.9", user_agent="pytest")
PW = "granite-meadow-falcon-58"


class W:
    pass


@pytest.fixture(scope="module")
def w():
    migrate(DB)
    x = W()
    settings = Settings(secret_box_key=base64.b64encode(os.urandom(32)).decode(),
                        badge_pepper=base64.b64encode(os.urandom(32)).decode())
    x.tx = make_tx("ardva_app", DB)
    x.raw = WireTxFactory(DB, "postgres")
    x.auth = AuthService(x.tx, SecretBox(settings.secret_box_key), settings)
    x.sig = SignatureService()
    x.modules = ModuleService(x.auth, x.sig)
    x.docs = DocumentService(x.auth, x.sig)
    x.logs = LogbookService(x.auth, x.sig)
    x.users, x.roles, x.settings, x.audit = UserService(), RoleService(), SettingsService(), AuditService()

    temp = passwords.temporary_password()
    with WireTxFactory(DB, "ardva_platform")(Context()) as db:
        x.tenant = db.sql("SELECT core.provision_tenant('ALPHA', 'Demo Company Alpha (test)', 'cloud', 'pharma', "
                          "'Africa/Nairobi', true, 'admin.alpha', 'Alpha Admin', 'a@alpha.test', $1, 'Test Staff') AS t",
                          passwords.hash_password(temp))[0]["t"]
    # This test is about documents: switch the sign-in second factor off for the company.
    with x.raw(Context(tenant_id=x.tenant, actor="Test harness", reason="Documents test set-up")) as db:
        db.sql("UPDATE core.tenant_setting SET mfa_required = false")
    x.admin = sign_in_first_time(x, "admin.alpha", temp)
    return x


def sign_in_first_time(x, username: str, temporary: str) -> str:
    result = x.auth.sign_in("ALPHA", username, temporary, META)
    assert result.stage == "change_password"
    pending = Pending()
    with x.auth.request(result.token, stages=("change_password",)) as (db, st):
        x.auth.change_password(db, st, temporary, PW, pending)
    pending.raise_if_any()
    return result.token


def person(x, username: str, full_name: str, role_codes: list[str]) -> str:
    with x.auth.request(x.admin) as (db, st):
        roles = {r["code"]: r["id"] for r in x.roles.list(db, st.principal)}
        made = x.users.create(db, st.principal, username=username, full_name=full_name, email=None, job_title=None,
                              department_id=None, role_ids=[roles[c] for c in role_codes])
    return sign_in_first_time(x, username, made["temporary_password"])


def transition(x, token, version_id, action, *, comment=None, password=PW, effective_from=None):
    pending = Pending()
    with x.auth.request(token) as (db, st):
        v = x.docs.version(db, st.principal, version_id)
        out = x.docs.transition(db, st, version_id, action, row_version=v["row_version"], comment=comment,
                                password=password, code=None, effective_from=effective_from, pending=pending)
    pending.raise_if_any()
    return out


# ---------------------------------------------------------------------------
def test_01_module_off_then_on_adds_roles(w):
    with pytest.raises(Forbidden) as e:
        with w.auth.request(w.admin) as (db, st):
            w.docs.list(db, st.principal)
    assert e.value.code == "module_off"
    pending = Pending()
    with w.auth.request(w.admin) as (db, st):
        m = next(m for m in w.modules.list(db, st.principal) if m["code"] == "documents")
        out = w.modules.set(db, st, "documents", enabled=True, row_version=m["row_version"],
                            reason="Document management validated", password=PW, totp_code=None, pending=pending)
    pending.raise_if_any()
    assert out["roles_added"] == 11
    with w.auth.request(w.admin) as (db, st):
        codes = {p["code"] for p in w.roles.permissions(db, st.principal)}
    assert {"docs.release", "logbook.verify", "users.manage"} <= codes

    w.author = person(w, "author.one", "Author One", ["doc_author", "logbook_designer", "logbook_user"])
    w.reviewer = person(w, "reviewer.one", "Reviewer One", ["doc_reviewer", "doc_approver", "logbook_verifier"])
    w.approver = person(w, "approver.one", "Approver One", ["doc_approver", "logbook_approver"])
    w.qa = person(w, "qa.one", "QA One", ["doc_qa_release", "doc_controller", "qa_head"])


def test_02_create_and_edit_a_draft(w):
    with w.auth.request(w.author) as (db, st):
        made = w.docs.create(db, st.principal, title="Cleaning of the granulation suite", doc_type="sop",
                             department_id=None, review_period_months=24, body="1. Remove product residues.",
                             change_summary="First issue", file_id=None)
    assert made["number"] == "SOP-0001"
    w.doc, w.v1 = made["id"], made["version_id"]
    with pytest.raises(Invalid):
        with w.auth.request(w.author) as (db, st):
            v = w.docs.version(db, st.principal, w.v1)
            w.docs.update_draft(db, st.principal, w.v1, title=v["title"], body="1. Remove residues. 2. Rinse.",
                                file_id=None, change_summary="First issue", row_version=v["row_version"], reason="")
    with w.auth.request(w.author) as (db, st):
        v = w.docs.version(db, st.principal, w.v1)
        w.docs.update_draft(db, st.principal, w.v1, title=v["title"], body="1. Remove residues. 2. Rinse.",
                            file_id=None, change_summary="First issue", row_version=v["row_version"],
                            reason="Rinse step added")
    with w.auth.request(w.author) as (db, st):
        second = w.docs.create(db, st.principal, title="Balance daily check", doc_type="sop", department_id=None,
                               review_period_months=12, body="...", change_summary="First issue", file_id=None)
    assert second["number"] == "SOP-0002"


def test_03_signed_review_approval_release(w):
    with pytest.raises(SignatureFailed):
        transition(w, w.author, w.v1, "submit", password="wrong")
    assert transition(w, w.author, w.v1, "submit")["status"] == "in_review"
    with pytest.raises(Forbidden):
        transition(w, w.author, w.v1, "review")
    assert transition(w, w.reviewer, w.v1, "review")["status"] == "in_approval"
    with pytest.raises(SegregationOfDuties):
        transition(w, w.reviewer, w.v1, "approve")
    assert transition(w, w.approver, w.v1, "approve")["status"] == "approved"
    out = transition(w, w.qa, w.v1, "release")
    assert out["status"] == "effective"
    with w.auth.request(w.qa) as (db, st):
        detail = w.docs.get(db, st.principal, w.doc)
    assert detail["document"]["status"] == "effective"
    assert detail["document"]["review_due"] == dt.date.today().replace(year=dt.date.today().year + 2) or \
        detail["document"]["review_due"] > dt.date.today()
    sigs = detail["versions"][0]["signatures"]
    assert [s["meaning"] for s in sigs] == ["authored", "reviewed", "approved", "released"]
    assert len({s["signer_user_id"] for s in sigs}) == 4, "four different people signed"


def test_04_effective_version_is_locked(w):
    with pytest.raises(Conflict) as e:
        with w.auth.request(w.author) as (db, st):
            v = w.docs.version(db, st.principal, w.v1)
            w.docs.update_draft(db, st.principal, w.v1, title=v["title"], body="changed", file_id=None,
                                change_summary="x y z", row_version=v["row_version"], reason="Try")
    assert e.value.code == "version_locked"


def test_05_copies_new_version_future_date_and_superseding(w):
    with pytest.raises(Forbidden):
        with w.auth.request(w.author) as (db, st):
            w.docs.issue_copy(db, st.principal, w.v1, holder="Granulation suite", location=None)
    with w.auth.request(w.qa) as (db, st):
        copy = w.docs.issue_copy(db, st.principal, w.v1, holder="Granulation suite", location="Room 104")
    assert copy["label"] == "SOP-0001 v1 copy 1"

    with w.auth.request(w.author) as (db, st):
        v2 = w.docs.new_version(db, st.principal, w.doc, change_summary="Drying time added")
        with pytest.raises(Conflict):
            w.docs.new_version(db, st.principal, w.doc, change_summary="Another one")
    w.v2 = v2["id"]
    with w.auth.request(w.author) as (db, st):
        v = w.docs.version(db, st.principal, w.v2)
        assert v["body"] == "1. Remove residues. 2. Rinse.", "a new version starts from the effective content"
        w.docs.update_draft(db, st.principal, w.v2, title=v["title"], body=v["body"] + " 3. Dry for 30 minutes.",
                            file_id=None, change_summary="Drying time added", row_version=v["row_version"],
                            reason="Drying step")
    transition(w, w.author, w.v2, "submit")
    transition(w, w.reviewer, w.v2, "review")
    transition(w, w.approver, w.v2, "approve")
    future = dt.date.today() + dt.timedelta(days=7)
    with pytest.raises(Invalid):
        transition(w, w.qa, w.v2, "release", effective_from=dt.date.today() - dt.timedelta(days=1))
    assert transition(w, w.qa, w.v2, "release", effective_from=future)["status"] == "released"
    with w.auth.request(w.qa) as (db, st):
        versions = {v["version_no"]: v["status"] for v in w.docs.get(db, st.principal, w.doc)["versions"]}
    assert versions == {2: "released", 1: "effective"}, "the old version stays in use until the date"

    with w.raw(Context(tenant_id=w.tenant, actor="Test harness", reason="Simulate the date arriving")) as db:
        db.sql("UPDATE docs.document_version SET effective_from = current_date WHERE id = $1", str(w.v2))
    with w.auth.request(w.qa) as (db, st):
        detail = w.docs.get(db, st.principal, w.doc)
    assert {v["version_no"]: v["status"] for v in detail["versions"]} == {2: "effective", 1: "superseded"}
    outstanding = [c for c in detail["copies"] if c["must_retrieve"]]
    assert len(outstanding) == 1, "copies of the old version must be retrieved"
    with w.auth.request(w.qa) as (db, st):
        w.docs.retrieve_copy(db, st.principal, outstanding[0]["id"], lost=False,
                             row_version=outstanding[0]["row_version"], reason="Replaced by version 2")
        assert not [c for c in w.docs.get(db, st.principal, w.doc)["copies"] if c["must_retrieve"]]
    with w.auth.request(w.admin) as (db, st):
        activation = w.audit.search(db, st.principal, table_name="docs.document_version", record_id=str(w.v2))
    assert any(e["actor"] == "System (effective-date activation)" for e in activation)


def test_06_return_needs_a_reason(w):
    with w.auth.request(w.author) as (db, st):
        w.v3 = w.docs.new_version(db, st.principal, w.doc, change_summary="Reference updated")["id"]
    transition(w, w.author, w.v3, "submit")
    with pytest.raises(ReasonRequired):
        transition(w, w.reviewer, w.v3, "return_review", password=None)
    out = transition(w, w.reviewer, w.v3, "return_review", comment="Section 3 needs the equipment number",
                     password=None)
    assert out["status"] == "draft" and out["signature"] is None
    with w.auth.request(w.author) as (db, st):
        detail = w.docs.get(db, st.principal, w.doc)
    v3 = next(v for v in detail["versions"] if v["id"] == w.v3)
    assert v3["editable"] and [a["name"] for a in v3["actions"]] == ["submit"]
    assert v3["returned"]["reason"] == "Returned by the reviewer: Section 3 needs the equipment number"
    assert v3["returned"]["actor"].startswith("reviewer.one")
    assert all("returned" in v and v["returned"] is None for v in detail["versions"] if v["id"] != w.v3)
    reader = person(w, "reader.one", "Reader One", ["doc_reader"])
    with w.auth.request(reader) as (db, st):
        seen = w.docs.get(db, st.principal, w.doc)["versions"]
    assert all(v["returned"] is None for v in seen), "a reader takes no part in the steps"


def test_07_retire(w):
    with w.auth.request(w.author) as (db, st):
        second = w.docs.list(db, st.principal, search="Balance")[0]
        detail = w.docs.get(db, st.principal, second["id"])
    vid = detail["versions"][0]["id"]
    transition(w, w.author, vid, "submit")
    transition(w, w.reviewer, vid, "review")
    transition(w, w.approver, vid, "approve")
    transition(w, w.qa, vid, "release")
    with pytest.raises(ReasonRequired):
        transition(w, w.approver, vid, "retire")
    transition(w, w.approver, vid, "retire", comment="Balance replaced by an automatic check")
    with w.auth.request(w.author) as (db, st):
        assert w.docs.get(db, st.principal, second["id"])["document"]["status"] == "retired"
    with pytest.raises(Conflict):
        with w.auth.request(w.author) as (db, st):
            w.docs.new_version(db, st.principal, second["id"], change_summary="Bring back")


def test_07b_register_filters_sorting_pages_and_summary(w):
    """After the tests above: SOP-0001 is effective with version 3 as a draft, SOP-0002 is retired."""
    with w.auth.request(w.author) as (db, st):
        def numbers(**q):
            return [d["number"] for d in w.docs.list(db, st.principal, **q)]
        assert numbers() == ["SOP-0001", "SOP-0002"]
        assert numbers(descending=True) == ["SOP-0002", "SOP-0001"]
        assert numbers(sort="title") == ["SOP-0002", "SOP-0001"], "Balance comes before Cleaning"
        assert numbers(sort="review") == ["SOP-0001", "SOP-0002"], "no date comes last, in both directions"
        assert numbers(sort="review", descending=True) == ["SOP-0001", "SOP-0002"]
        assert numbers(state="effective") == ["SOP-0001"] and numbers(state="retired") == ["SOP-0002"]
        assert numbers(state="in_progress") == ["SOP-0001"] and numbers(state="draft") == ["SOP-0001"]
        assert numbers(state="in_review") == [] and numbers(state="overdue") == []
        assert numbers(doc_type="policy") == [] and numbers(doc_type="sop", state="retired") == ["SOP-0002"]
        assert numbers(search="Dry for 30") == [], "the content is searched only when asked"
        assert numbers(search="Dry for 30", in_content=True) == ["SOP-0001"]
        page = w.docs.list(db, st.principal, limit=1, offset=1)
        assert [d["number"] for d in page] == ["SOP-0002"] and page[0]["total_count"] == 2
        s = w.docs.summary(db, st.principal)
        assert (s["total"], s["effective"], s["retired"], s["draft"]) == (2, 1, 1, 1)
        assert s["in_review"] == s["in_approval"] == s["approved"] == s["review_overdue"] == 0


def test_07c_register_and_summary_keep_to_the_persons_departments(w):
    with w.raw(Context(tenant_id=w.tenant, actor="Test harness", reason="Departments")) as db:
        dep = [db.sql("INSERT INTO core.department (code, name) VALUES ($1, $2) RETURNING id", c, n)[0]["id"]
               for c, n in (("DX", "Department X"), ("DY", "Department Y"))]
    with w.auth.request(w.author) as (db, st):
        for d, title in zip(dep, ("Procedure of X", "Procedure of Y")):
            w.docs.create(db, st.principal, title=title, doc_type="work_instruction", department_id=d,
                          review_period_months=24, body="Text", change_summary="First issue", file_id=None)
    scoped = person(w, "scoped.one", "Scoped One", [])
    with w.auth.request(w.admin) as (db, st):
        role = next(r for r in w.roles.list(db, st.principal) if r["code"] == "doc_reader")
        uid = next(u for u in w.users.list(db, st.principal, search="scoped.one"))["id"]
        w.users.assign_role(db, st.principal, uid, role_id=role["id"], department_id=dep[0], valid_from=None, valid_to=None)
    with w.auth.request(scoped) as (db, st):
        seen = {d["title"] for d in w.docs.list(db, st.principal)}
        assert "Procedure of X" in seen and "Procedure of Y" not in seen
        assert w.docs.list(db, st.principal, department_id=dep[1]) == [], "a filter never widens what a person may read"
        assert w.docs.list(db, st.principal, search="Department Y") == []
        assert w.docs.summary(db, st.principal)["total"] == len(seen)
    with w.auth.request(w.author) as (db, st):
        assert [d["title"] for d in w.docs.list(db, st.principal, department_id=dep[1])] == ["Procedure of Y"]


# ---- e-logbooks -----------------------------------------------------------
COLUMNS = [
    {"key": "temp", "label": "Temperature", "type": "number", "unit": "°C", "min": 15, "max": 25, "required": True,
     "critical": True},
    {"key": "rh", "label": "Humidity", "type": "number", "unit": "%", "max": 65, "required": True},
    {"key": "initials_ok", "label": "Area tidy", "type": "boolean"},
]


def approve_template(w, token, template_id, password=PW):
    pending = Pending()
    with w.auth.request(token) as (db, st):
        t = next(t for t in w.logs.templates(db, st.principal) if t["id"] == template_id)
        out = w.logs.approve_template(db, st, template_id, row_version=t["row_version"], comment=None,
                                      password=password, code=None, pending=pending)
    pending.raise_if_any()
    return out


def test_08_template_needs_approval_by_another_person(w):
    with w.auth.request(w.author) as (db, st):
        with pytest.raises(Invalid):
            w.logs.create_template(db, st.principal, code="TEMP-HUM", name="Temperature and humidity log",
                                   purpose="Store 1", columns=[{"key": "Bad", "label": "x", "type": "x"}],
                                   verify_all=False)
        t = w.logs.create_template(db, st.principal, code="temp-hum", name="Temperature and humidity log",
                                   purpose="Raw material store", columns=COLUMNS, verify_all=False)
    w.tpl = t["id"]
    with pytest.raises(Invalid):
        with w.auth.request(w.author) as (db, st):
            w.logs.open(db, st.principal, template_code="TEMP-HUM", title="Store 1", department_id=None, location=None)
    with pytest.raises(Forbidden):
        approve_template(w, w.reviewer, w.tpl)
    with w.auth.request(w.admin) as (db, st):
        role = next(r for r in w.roles.list(db, st.principal) if r["code"] == "logbook_approver")
        author_id = next(u for u in w.users.list(db, st.principal, search="author.one"))["id"]
        w.users.assign_role(db, st.principal, author_id, role_id=role["id"], department_id=None, valid_from=None,
                            valid_to=None)
    with pytest.raises(SegregationOfDuties):
        approve_template(w, w.author, w.tpl)
    with pytest.raises(SignatureFailed):
        approve_template(w, w.approver, w.tpl, password="nope")
    approve_template(w, w.approver, w.tpl)


def test_09_entries_excursions_verification_corrections(w):
    with w.auth.request(w.author) as (db, st):
        lb = w.logs.open(db, st.principal, template_code="TEMP-HUM", title="Raw material store 1",
                         department_id=None, location="Store 1")
        w.lb = lb["id"]
        first = w.logs.add_entry(db, st.principal, w.lb, values={"temp": 21, "rh": 45, "initials_ok": True},
                                 comment=None)
        with pytest.raises(Invalid):
            w.logs.add_entry(db, st.principal, w.lb, values={"temp": 28, "rh": 45}, comment=None)
        second = w.logs.add_entry(db, st.principal, w.lb, values={"temp": 28, "rh": 45},
                                  comment="Door left open; closed and QA informed")
    assert lb["number"] == "LB-00001"
    assert (first["seq_no"], first["status"]) == (1, "awaiting_verification")
    assert second["excursions"] == {"temp": "above_limit"}

    pending = Pending()
    with pytest.raises(Forbidden):
        with w.auth.request(w.author) as (db, st):
            w.logs.verify_entry(db, st, first["id"], row_version=1, password=PW, code=None, pending=pending)
    with w.auth.request(w.reviewer) as (db, st):
        waiting = w.logs.awaiting(db, st.principal)
        assert [e["seq_no"] for e in waiting] == [1, 2]
        w.logs.verify_entry(db, st, first["id"], row_version=1, password=PW, code=None, pending=pending)
    pending.raise_if_any()

    with w.auth.request(w.author) as (db, st):
        fix = w.logs.add_entry(db, st.principal, w.lb, values={"temp": 22, "rh": 45, "initials_ok": True},
                               comment=None, corrects_id=first["id"], correction_reason="Read the wrong thermometer")
        with pytest.raises(Conflict):
            w.logs.add_entry(db, st.principal, w.lb, values={"temp": 23, "rh": 45}, comment=None,
                             corrects_id=first["id"], correction_reason="Again")
    assert fix["seq_no"] == 3 and fix["status"] == "awaiting_verification"
    with w.auth.request(w.author) as (db, st):
        entries = {e["seq_no"]: e for e in w.logs.get(db, st.principal, w.lb)["entries"]}
    assert entries[1]["status"] == "corrected" and entries[1]["corrected_by_seq"] == 3
    assert entries[1]["values"] == {"temp": 21, "rh": 45, "initials_ok": True}, "the original stays as it was"
    assert entries[1]["verified_by_name"] == "Reviewer One"


def test_10_closing_and_new_template_version(w):
    with pytest.raises(Conflict) as e:
        with w.auth.request(w.author) as (db, st):
            lb = w.logs.get(db, st.principal, w.lb)["logbook"]
            w.logs.close(db, st.principal, w.lb, row_version=lb["row_version"], reason="Book full")
    assert e.value.code == "entries_unverified"
    pending = Pending()
    with w.auth.request(w.reviewer) as (db, st):
        for entry in w.logs.awaiting(db, st.principal):
            full = next(x for x in w.logs.get(db, st.principal, w.lb)["entries"] if x["id"] == entry["id"])
            w.logs.verify_entry(db, st, entry["id"], row_version=full["row_version"], password=PW, code=None,
                                pending=pending)
    pending.raise_if_any()
    with w.auth.request(w.author) as (db, st):
        lb = w.logs.get(db, st.principal, w.lb)["logbook"]
        w.logs.close(db, st.principal, w.lb, row_version=lb["row_version"], reason="Book full")
    with pytest.raises(Conflict):
        with w.auth.request(w.author) as (db, st):
            w.logs.add_entry(db, st.principal, w.lb, values={"temp": 20, "rh": 40}, comment=None)

    with w.auth.request(w.author) as (db, st):
        v2 = w.logs.new_template_version(db, st.principal, w.tpl)
        w.logs.update_template(db, st.principal, v2["id"], name="Temperature and humidity log",
                               purpose="Raw material store", columns=COLUMNS[:2], verify_all=True,
                               row_version=v2["row_version"], reason="Area tidy check moved to the cleaning log")
    approve_template(w, w.approver, v2["id"])
    with w.auth.request(w.author) as (db, st):
        templates = {t["version_no"]: t["status"] for t in w.logs.templates(db, st.principal)}
        assert w.logs.get(db, st.principal, w.lb)["logbook"]["template_version"] == 1
    assert templates == {2: "effective", 1: "retired"}


def test_11_audit_trail_still_verifies(w):
    with w.auth.request(w.qa) as (db, st):
        assert w.audit.verify(db, st.principal)["ok"]
        sigs = w.audit.search(db, st.principal, action="SIGN", limit=500)
    meanings = sorted({s["changes"]["meaning"] for s in sigs})
    assert meanings == ["approved", "authored", "released", "reviewed", "verified"]
