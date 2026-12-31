"""End-to-end tests of the foundation services against a real PostgreSQL,
through the same Db interface production uses. Covers the platform console,
first sign-in, MFA, password rules, lock-out, idle sessions, administration,
signed module switches, the audit trail with offline verification, files with
checksums, badge sign-in and support access."""

from __future__ import annotations

import base64
import os
from pathlib import Path

import pytest

from app.core.config import Settings
from app.db.base import Context
from app.domain import audit_chain
from app.domain.errors import (Conflict, Forbidden, Invalid, NotAuthenticated, SignatureFailed,
                               StaleVersion)
from app.security import passwords, totp
from app.security.tokens import SecretBox
from app.services.admin import (ModuleService, NumberingService, OrgService, RoleService, SettingsService,
                                SignatureService, SupportService, UserService)
from app.services.audit_files import AuditService, FileService, IntegrityFailure, LocalStorage
from app.services.auth import AuthService
from app.services.common import Pending, RequestMeta
from app.services.platform import PlatformService
from tests.pgutil import migrate, requires_pg
from tests.pgwire import WireTxFactory

pytestmark = requires_pg
DB = "ardva_svctest"
META = RequestMeta(ip="10.1.2.3", user_agent="pytest")
STAFF_EMAIL = "ops@ardva.test"
STAFF_PASSWORD = "platform-staff-passphrase-1"


class World:
    pass


def make_tx(role: str, db: str = DB):
    """The services run through the production driver when ARDVA_TEST_DRIVER=sqlalchemy
    (CI), otherwise through the minimal test client."""
    if os.environ.get("ARDVA_TEST_DRIVER") == "sqlalchemy":
        from app.db.sqlalchemy_db import SqlAlchemyTxFactory
        host, port = os.environ.get("PGHOST", "localhost"), os.environ.get("PGPORT", "5432")
        return SqlAlchemyTxFactory(f"postgresql+psycopg://{role}@{host}:{port}/{db}", pool_size=2)
    return WireTxFactory(db, role)


@pytest.fixture(scope="module")
def w(tmp_path_factory):
    migrate(DB)
    world = World()
    world.settings = Settings(secret_box_key=base64.b64encode(os.urandom(32)).decode(),
                              badge_pepper=base64.b64encode(os.urandom(32)).decode(),
                              file_storage_dir=str(tmp_path_factory.mktemp("files")))
    world.box = SecretBox(world.settings.secret_box_key)
    world.app_tx = make_tx("ardva_app")
    world.platform_tx = make_tx("ardva_platform")
    world.platform_raw = WireTxFactory(DB, "ardva_platform")
    world.super_tx = WireTxFactory(DB, "postgres")
    world.auth = AuthService(world.app_tx, world.box, world.settings)
    world.platform = PlatformService(world.platform_tx, world.box)
    world.users = UserService()
    world.roles = RoleService()
    world.org = OrgService()
    world.settings_svc = SettingsService()
    world.signatures = SignatureService()
    world.modules = ModuleService(world.auth, world.signatures)
    world.numbering = NumberingService()
    world.support = SupportService()
    world.audit = AuditService()
    world.storage = LocalStorage(world.settings.file_storage_dir)
    world.files = FileService(world.storage, world.settings.max_upload_bytes)

    # One platform staff member with an authenticator.
    world.staff_secret = totp.new_secret()
    with world.platform_raw(Context()) as db:
        staff_id = db.sql("INSERT INTO platform.staff (email, full_name, password_hash) VALUES ($1, $2, $3) RETURNING id",
                          STAFF_EMAIL, "Ops Person", passwords.hash_password(STAFF_PASSWORD))[0]["id"]
        db.sql("UPDATE platform.staff SET mfa_secret_enc = $1, mfa_enabled = true WHERE id = $2",
               world.box.seal(world.staff_secret, context=f"staff:{staff_id}"), str(staff_id))
    return world


def code_for(secret: str, ahead: int = 0) -> str:
    return totp.code_at(secret, totp.current_step() + ahead)


# ---------------------------------------------------------------------------
def test_01_platform_staff_sign_in_mfa_and_provisioning(w):
    with pytest.raises(NotAuthenticated):
        w.platform.sign_in(STAFF_EMAIL, "wrong password entirely")
    token, mfa_enabled = w.platform.sign_in(STAFF_EMAIL, STAFF_PASSWORD)
    assert mfa_enabled
    with pytest.raises(Forbidden):
        with w.platform.request(token) as (db, staff):
            pass
    pending = Pending()
    with w.platform.request(token, need_mfa=False) as (db, staff):
        w.platform.verify_mfa(db, staff, code_for(w.staff_secret), pending)
    pending.raise_if_any()
    with w.platform.request(token) as (db, staff):
        created = w.platform.provision(db, staff, code="alpha", name="Demo Company Alpha (test)", hosting="cloud",
                                       industry="pharma", time_zone="Africa/Nairobi", is_demo=True,
                                       admin_username="Admin.Alpha", admin_full_name="Alpha Administrator",
                                       admin_email="admin@alpha.test")
        assert [t["code"] for t in w.platform.tenants(db, staff)] == ["ALPHA"]
        assert len(w.platform.catalogue(db, staff)) == 7
    w.tenant_id = created["tenant_id"]
    w.admin_password = created["admin_temporary_password"]
    with pytest.raises(Exception, match="permission denied"):
        with w.platform_raw(Context()) as db:
            db.sql("SELECT * FROM core.app_user")
    with w.platform_raw(Context()) as db:
        events = [r["action"] for r in db.sql("SELECT action FROM platform.platform_event ORDER BY id")]
    assert events == ["STAFF_SIGN_IN_FAILED", "STAFF_SIGN_IN", "STAFF_MFA_VERIFIED", "TENANT_PROVISIONED"]


def test_02_first_sign_in_enrols_mfa_then_changes_password(w):
    with pytest.raises(NotAuthenticated):
        w.auth.sign_in("NOPE", "admin.alpha", w.admin_password, META)
    result = w.auth.sign_in("alpha", "admin.alpha", w.admin_password, META)
    assert result.stage == "mfa_enrol"
    w.admin_token = result.token
    with pytest.raises(Forbidden) as e:
        with w.auth.request(w.admin_token) as _:
            pass
    assert e.value.code == "stage_mfa_enrol"

    with w.auth.request(w.admin_token, stages=("mfa_enrol",)) as (db, st):
        enrol = w.auth.start_mfa_enrolment(db, st)
    w.admin_secret = enrol["secret"]
    assert enrol["uri"].startswith("otpauth://totp/")

    pending = Pending()
    with w.auth.request(w.admin_token, stages=("mfa_enrol",)) as (db, st):
        w.auth.confirm_mfa_enrolment(db, st, "000000" if code_for(w.admin_secret) != "000000" else "111111", pending)
    with pytest.raises(NotAuthenticated):
        pending.raise_if_any()

    pending = Pending()
    with w.auth.request(w.admin_token, stages=("mfa_enrol",)) as (db, st):
        w.auth.confirm_mfa_enrolment(db, st, code_for(w.admin_secret), pending)
    pending.raise_if_any()

    with w.auth.request(w.admin_token, stages=("change_password",)) as (db, st):
        assert st.stage == "change_password"
        bad = Pending()
        w.auth.change_password(db, st, w.admin_password, "alpha-admin-2027", bad)
    assert bad.error is not None and bad.error.code == "password_rules"
    assert {p["code"] for p in bad.error.details["problems"]} >= {"contains_username"} or \
        {p["code"] for p in bad.error.details["problems"]} >= {"contains_name"}

    w.admin_new_password = "copper-river-lantern-74"
    pending = Pending()
    with w.auth.request(w.admin_token, stages=("change_password",)) as (db, st):
        w.auth.change_password(db, st, w.admin_password, w.admin_new_password, pending)
    pending.raise_if_any()
    with w.auth.request(w.admin_token) as (db, st):
        assert st.stage == "done"
        assert "users.manage" in {g.permission for g in st.principal.grants}


def test_03_reused_password_is_refused(w):
    pending = Pending()
    with w.auth.request(w.admin_token) as (db, st):
        w.auth.change_password(db, st, w.admin_new_password, w.admin_password, pending)
    assert pending.error.code == "password_rules"
    assert "reused" in {p["code"] for p in pending.error.details["problems"]}


def test_04_administration_rules(w):
    with w.auth.request(w.admin_token) as (db, st):
        p = st.principal
        dept = w.org.create_department(db, p, code="qa", name="Quality assurance", site_id=None)
        w.qa_dept = dept["id"]
        auditor = next(r for r in w.roles.list(db, p) if r["code"] == "auditor")
        made = w.users.create(db, p, username="Jane.Doe", full_name="Jane Doe", email="jane@alpha.test",
                              job_title="QA officer", department_id=w.qa_dept, role_ids=[auditor["id"]])
        w.jane_id, w.jane_password = made["id"], made["temporary_password"]
        with pytest.raises(Forbidden):
            w.users.assign_role(db, p, p.user_id, role_id=auditor["id"], department_id=None, valid_from=None,
                                valid_to=None)
        listed = w.users.list(db, p, search="jane")
        assert [u["username"] for u in listed] == ["jane.doe"]
        assert {r["role_code"] for r in listed[0]["roles"]} == {"auditor", "staff"}

    with pytest.raises(Invalid) as e:
        with w.auth.request(w.admin_token) as (db, st):
            w.users.update(db, st.principal, w.jane_id, full_name="Jane A. Doe", email=None, job_title=None,
                           department_id=w.qa_dept, row_version=1, reason="")
    assert e.value.code == "reason_required"

    with w.auth.request(w.admin_token) as (db, st):
        version = w.users.update(db, st.principal, w.jane_id, full_name="Jane A. Doe", email=None,
                                 job_title="QA officer", department_id=w.qa_dept, row_version=1,
                                 reason="Middle initial added")["row_version"]
    assert version == 2
    with pytest.raises(StaleVersion):
        with w.auth.request(w.admin_token) as (db, st):
            w.users.update(db, st.principal, w.jane_id, full_name="Someone else", email=None, job_title=None,
                           department_id=None, row_version=1, reason="Old screen")

    with pytest.raises(Invalid):
        with w.auth.request(w.admin_token) as (db, st):
            w.roles.create(db, st.principal, code="bad", name="Bad", description="", permissions=["root.all"])
    with w.auth.request(w.admin_token) as (db, st):
        w.roles.create(db, st.principal, code="doc_controller", name="Document controller", description="",
                       permissions=["files.upload", "users.read"])
    with pytest.raises(Conflict):
        with w.auth.request(w.admin_token) as (db, st):
            w.org.create_department(db, st.principal, code="QA", name="Again", site_id=None)


def test_05_permissions_are_enforced(w):
    result = w.auth.sign_in("ALPHA", "jane.doe", w.jane_password, META)
    assert result.stage == "mfa_enrol"
    w.jane_token = result.token
    with w.auth.request(w.jane_token, stages=("mfa_enrol",)) as (db, st):
        w.jane_secret = w.auth.start_mfa_enrolment(db, st)["secret"]
    pending = Pending()
    with w.auth.request(w.jane_token, stages=("mfa_enrol",)) as (db, st):
        w.auth.confirm_mfa_enrolment(db, st, code_for(w.jane_secret), pending)
    pending.raise_if_any()
    pending = Pending()
    w.jane_password_2 = "harbour-mango-violet-38"
    with w.auth.request(w.jane_token, stages=("change_password",)) as (db, st):
        w.auth.change_password(db, st, w.jane_password, w.jane_password_2, pending)
    pending.raise_if_any()
    with w.auth.request(w.jane_token) as (db, st):
        assert w.audit.search(db, st.principal, limit=5)
        with pytest.raises(Forbidden):
            w.users.create(db, st.principal, username="x.y", full_name="X Y", email=None, job_title=None,
                           department_id=None, role_ids=[])
        with pytest.raises(Forbidden):
            w.settings_svc.get(db, st.principal)


def test_06_signed_module_switch(w):
    with w.auth.request(w.admin_token) as (db, st):
        quality = next(m for m in w.modules.list(db, st.principal) if m["code"] == "quality")
    assert quality["enabled"] is False

    pending = Pending()
    with w.auth.request(w.admin_token) as (db, st):
        out = w.modules.set(db, st, "quality", enabled=True, row_version=quality["row_version"],
                            reason="Quality module validated for go-live", password="not my password",
                            totp_code=None, pending=pending)
    assert out is None and isinstance(pending.error, SignatureFailed)

    pending = Pending()
    with w.auth.request(w.admin_token) as (db, st):
        out = w.modules.set(db, st, "quality", enabled=True, row_version=quality["row_version"],
                            reason="Quality module validated for go-live", password=w.admin_new_password,
                            totp_code=None, pending=pending)
    pending.raise_if_any()
    assert out["enabled"] and out["signature"]["signer_name"] == "Alpha Administrator"

    with w.auth.request(w.admin_token) as (db, st):
        sigs = w.signatures.for_record(db, st.principal, "core.tenant_module", "quality")
        events = w.audit.search(db, st.principal, table_name="core.tenant_module", record_id="quality")
        failed = w.audit.search(db, st.principal, action="SIGNATURE_FAILED")
    assert [s["meaning"] for s in sigs] == ["approved"]
    update = next(e for e in events if e["action"] == "UPDATE")
    assert update["signature_id"] == sigs[0]["id"]
    assert update["reason"] == "Quality module validated for go-live"
    assert update["changes"] == {"enabled": {"old": False, "new": True}}
    assert len(failed) == 1
    with w.auth.request(w.jane_token) as (db, st):
        assert [m["code"] for m in w.modules.list(db, st.principal)] == ["quality"], "staff see enabled modules only"


def test_07_signature_with_second_factor(w):
    with w.auth.request(w.admin_token) as (db, st):
        s = w.settings_svc.get(db, st.principal)
        w.settings_svc.update(db, st.principal, values={"signature_second_factor": True},
                              row_version=s["row_version"], reason="SOP-IT-004 rev 2: code for every signature")
        docs = next(m for m in w.modules.list(db, st.principal) if m["code"] == "documents")
    pending = Pending()
    with w.auth.request(w.admin_token) as (db, st):
        w.modules.set(db, st, "documents", enabled=True, row_version=docs["row_version"], reason="Go-live",
                      password=w.admin_new_password, totp_code="123456", pending=pending)
    assert isinstance(pending.error, SignatureFailed) and pending.error.details["code_required"]
    pending = Pending()
    with w.auth.request(w.admin_token) as (db, st):
        out = w.modules.set(db, st, "documents", enabled=True, row_version=docs["row_version"], reason="Go-live",
                            password=w.admin_new_password, totp_code=code_for(w.admin_secret, ahead=1),
                            pending=pending)
    pending.raise_if_any()
    with w.auth.request(w.admin_token) as (db, st):
        sig = w.signatures.for_record(db, st.principal, "core.tenant_module", "documents")[0]
    assert sig["auth_method"] == "password_totp" and out["enabled"]


def test_08_lock_out_after_failed_attempts_and_lock_expiry(w):
    for _ in range(5):
        with pytest.raises(NotAuthenticated):
            w.auth.sign_in("ALPHA", "jane.doe", "wrong-password-here", META)
    with pytest.raises(NotAuthenticated):
        w.auth.sign_in("ALPHA", "jane.doe", w.jane_password_2, META)
    with w.auth.request(w.admin_token) as (db, st):
        locked = w.audit.search(db, st.principal, action="ACCOUNT_LOCKED")
        refused = w.audit.search(db, st.principal, action="SIGN_IN_REFUSED")
    assert len(locked) == 1 and locked[0]["actor"] == "System (sign-in protection)"
    assert refused, "a sign-in to a locked account is refused and logged"
    with pytest.raises(NotAuthenticated) as e:
        with w.auth.request(w.jane_token) as _:
            pass
    assert e.value.code == "session_expired", "a locked account's sessions stop working"

    with w.super_tx(Context(tenant_id=w.tenant_id, actor="Test harness", reason="Simulate end of lock-out")) as db:
        db.sql("UPDATE core.app_user SET locked_until = clock_timestamp() - interval '1 minute' WHERE username = 'jane.doe'")
    again = w.auth.sign_in("ALPHA", "jane.doe", w.jane_password_2, META)
    assert again.stage == "mfa"
    w.jane_token = again.token


def test_09_idle_session_ends(w):
    with w.super_tx(Context(tenant_id=w.tenant_id)) as db:
        db.sql("UPDATE core.session SET last_seen_at = clock_timestamp() - interval '40 minutes' "
               "WHERE token_hash = encode(sha256(convert_to($1, 'UTF8')), 'hex')", w.jane_token)
    with pytest.raises(NotAuthenticated) as e:
        with w.auth.request(w.jane_token, stages=("mfa",)) as _:
            pass
    assert e.value.code == "session_expired"
    with w.auth.request(w.admin_token) as (db, st):
        ended = w.audit.search(db, st.principal, action="SESSION_ENDED")
    assert any(ev["changes"]["cause"] == "idle" for ev in ended)


def test_10_audit_trail_verifies_in_database_and_offline(w):
    with w.auth.request(w.admin_token) as (db, st):
        p = st.principal
        roles = w.roles.list(db, p)
        qa_head = next(r for r in roles if r["code"] == "qa_head")
        w.users.assign_role(db, p, w.jane_id, role_id=qa_head["id"], department_id=None, valid_from=None,
                            valid_to=None)
    sign_in = w.auth.sign_in("ALPHA", "jane.doe", w.jane_password_2, META)
    pending = Pending()
    with w.auth.request(sign_in.token, stages=("mfa",)) as (db, st):
        w.auth.verify_mfa(db, st, code_for(w.jane_secret, ahead=1), pending)
    pending.raise_if_any()
    with w.auth.request(sign_in.token) as (db, st):
        result = w.audit.verify(db, st.principal)
        exported = w.audit.export(db, st.principal, date_from=None, date_to=None)
    assert result["ok"] and result["checked"] > 20
    rows = [{**r, "id": int(r["id"]), "tenant_id": str(r["tenant_id"]),
             "user_id": str(r["user_id"]) if r["user_id"] else None,
             "signature_id": str(r["signature_id"]) if r["signature_id"] else None} for r in exported]
    assert audit_chain.verify(rows).ok
    rows[5]["actor"] = "someone else"
    assert not audit_chain.verify(rows).ok


def test_11_files_keep_their_checksum(w):
    with w.auth.request(w.admin_token) as (db, st):
        made = w.files.upload(db, st, data=b"%PDF-1.7 test", name="../../etc/scan.pdf", content_type="application/pdf")
        with pytest.raises(Invalid):
            w.files.upload(db, st, data=b"MZ", name="x.exe", content_type="application/x-msdownload")
    pending = Pending()
    with w.auth.request(w.admin_token) as (db, st):
        meta, data = w.files.download(db, st, made["id"], pending)
    pending.raise_if_any()
    assert data == b"%PDF-1.7 test" and meta["original_name"] == "scan.pdf"
    stored = Path(w.settings.file_storage_dir) / meta["storage_key"]
    stored.write_bytes(b"%PDF-1.7 changed")
    pending = Pending()
    with w.auth.request(w.admin_token) as (db, st):
        meta, data = w.files.download(db, st, made["id"], pending)
    assert data is None and isinstance(pending.error, IntegrityFailure)
    with w.auth.request(w.admin_token) as (db, st):
        assert w.audit.search(db, st.principal, action="FILE_INTEGRITY_FAILED")


def test_12_badge_sign_in_for_shared_tablets(w):
    with w.auth.request(w.admin_token) as (db, st):
        with pytest.raises(Invalid):
            w.users.set_badge(db, st.principal, w.auth, w.jane_id, badge="BADGE-0042", pin="1111", reason="Issued")
        w.users.set_badge(db, st.principal, w.auth, w.jane_id, badge="BADGE-0042", pin="4826", reason="Badge issued")
    with pytest.raises(NotAuthenticated):
        w.auth.badge_sign_in("ALPHA", "BADGE-0042", "0000", META)
    result = w.auth.badge_sign_in("ALPHA", "BADGE-0042", "4826", META)
    assert result.stage == "done"


def test_13_support_numbering_and_settings_need_reasons(w):
    with w.auth.request(w.admin_token) as (db, st):
        p = st.principal
        grant_id = w.support.grant(db, p, clause_ref="MSA clause 7.3", purpose="Ticket 1042: report layout", days=3)
        assert w.support.list(db, p)[0]["in_force"] is True
        with pytest.raises(Invalid):
            w.support.grant(db, p, clause_ref="MSA 7.3", purpose="Too long", days=60)
        w.numbering.create(db, p, key="quality.deviation", pattern="DEV-{YYYY}-{SEQ:4}", reset_yearly=True)
        assert w.numbering.preview("DEV-{YYYY}-{SEQ:4}").endswith("-0001")
        with pytest.raises(Invalid):
            w.numbering.create(db, p, key="bad.key", pattern="DEV-{YYYY}", reset_yearly=True)
    with pytest.raises(Invalid):
        with w.auth.request(w.admin_token) as (db, st):
            w.support.revoke(db, st.principal, grant_id, reason="")
    with w.auth.request(w.admin_token) as (db, st):
        w.support.revoke(db, st.principal, grant_id, reason="Ticket closed")
        assert w.support.list(db, st.principal)[0]["in_force"] is False


def test_14_sign_out_ends_the_session(w):
    with w.auth.request(w.admin_token) as (db, st):
        w.auth.sign_out(db, st)
    with pytest.raises(NotAuthenticated):
        with w.auth.request(w.admin_token) as _:
            pass
