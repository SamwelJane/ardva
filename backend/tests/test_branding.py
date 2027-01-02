"""The look of a company's workspace: the colour rules, who may change it, pictures, and that it stays in the company."""

from __future__ import annotations

import io

import pytest
from PIL import Image

from app.db.base import Context
from app.domain import branding as rules
from app.domain.errors import Forbidden, Invalid, StaleVersion
from app.security import passwords
from app.services.audit_files import FileService, LocalStorage
from app.services.branding import BrandingService
from tests.pgutil import requires_pg
from tests.pgwire import WireTxFactory
from tests.test_stream_c import world
from tests.test_training_library import first_sign_in, person

DB = "ardva_brandingtest"
EMPTY = {"primary_colour": None, "secondary_colour": None, "accent_colour": None, "font": "system", "logo_file_id": None, "icon_file_id": None}


# ---- rules without a database ---------------------------------------------------------------------------
def test_contrast_is_the_wcag_figure():
    assert rules.contrast("#000000", "#ffffff") == pytest.approx(21)
    assert rules.contrast("#777777", "#ffffff") == pytest.approx(4.48, abs=0.01)
    assert rules.contrast("#0057ff", "#ffffff") == pytest.approx(5.52, abs=0.01)


def test_the_platform_colours_pass_their_own_rules():
    assert rules.problems("#0057ff", "#0b0d12", "#0057ff") == {} == rules.problems(None, None, None)


@pytest.mark.parametrize(("colours", "field"), [
    (("#ffcc00", None, None), "primary_colour"), (("#5c9dff", None, None), "primary_colour"),
    (("#b42318", None, None), "primary_colour"), (("#c1121f", None, None), "primary_colour"),
    ((None, "#4a90e2", None), "secondary_colour"), ((None, None, "#ffe066"), "accent_colour")])
def test_unreadable_or_misleading_colours_are_refused(colours, field):
    assert list(rules.problems(*colours)) == [field]
    with pytest.raises(Invalid) as e:
        rules.check(*colours)
    assert e.value.code == "bad_branding" and field in e.value.details["fields"]


def test_red_may_be_the_menu_or_accent():
    assert rules.problems(None, "#7a0c14", "#b42318") == {}


# ---- through the service ----------------------------------------------------------------------------------
@pytest.fixture(scope="module")
def w(tmp_path_factory):
    x = world(DB)
    x.files = FileService(LocalStorage(str(tmp_path_factory.mktemp("files"))), 20_000_000)
    x.b = BrandingService(x.files)
    x.plain, _ = person(x, "plain.one", "Plain One", [])
    temp = passwords.temporary_password()
    with WireTxFactory(DB, "ardva_platform")(Context()) as db:
        x.beta = db.sql("SELECT core.provision_tenant('BETA', 'Demo Company Beta (test)', 'cloud', 'pharma', 'Africa/Nairobi', true, "
                        "'admin.beta', 'Beta Admin', 'b@beta.test', $1, 'Test Staff') AS t", passwords.hash_password(temp))[0]["t"]
    with WireTxFactory(DB, "postgres")(Context(tenant_id=x.beta, actor="Test harness", reason="Set-up")) as db:
        db.sql("UPDATE core.tenant_setting SET mfa_required = false")
    x.beta_admin = first_sign_in(x, "admin.beta", temp, company="BETA")
    return x


def picture(size=(200, 60), kind="PNG") -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, "#0057ff").save(out, kind)
    return out.getvalue()


def stored(w, token, data, content_type="image/png"):
    with w.auth.request(token) as (db, st):
        return w.files.upload(db, st, data=data, name="logo.png", content_type=content_type)["id"]


def save(w, token, version, **values):
    with w.auth.request(token) as (db, st):
        return w.b.save(db, st.principal, values={**EMPTY, **values}, row_version=version, reason="House style 2027")


@requires_pg
def test_from_the_platforms_look_to_the_companys_and_back(w):
    with w.auth.request(w.admin) as (db, st):
        assert w.b.theme(db) is None and w.b.get(db, st.principal)["row_version"] == 0
    logo = stored(w, w.admin, picture())
    out = save(w, w.admin, 0, primary_colour="#00695c", font="verdana", logo_file_id=logo)
    assert out["row_version"] == 1 and out["updated_by_name"] == "Alpha Admin"
    with w.auth.request(w.plain) as (db, _):  # everybody of the company gets it
        assert w.b.theme(db) == {**EMPTY, "primary_colour": "#00695c", "font": "verdana", "logo_file_id": logo}
    with w.auth.request(w.beta_admin) as (db, st):  # nobody of another company
        assert w.b.theme(db) is None and w.b.get(db, st.principal)["primary_colour"] is None
    with pytest.raises(Invalid) as e:  # nor may another company show its picture
        save(w, w.beta_admin, 0, logo_file_id=logo)
    assert e.value.code == "bad_picture"
    for stale in (0, 7):
        with pytest.raises(StaleVersion):
            save(w, w.admin, stale, primary_colour="#123456")
    assert save(w, w.admin, 1)["primary_colour"] is None
    with w.auth.request(w.admin) as (db, _):
        assert w.b.theme(db) == EMPTY


@requires_pg
def test_only_who_manages_the_settings(w):
    with pytest.raises(Forbidden):
        save(w, w.plain, 0, primary_colour="#00695c")
    with pytest.raises(Forbidden), w.auth.request(w.plain) as (db, st):
        w.b.get(db, st.principal)


@requires_pg
def test_pictures_are_checked(w):
    with w.auth.request(w.beta_admin) as (db, st):
        version = w.b.get(db, st.principal)["row_version"]
    for data, field in ((b"<svg onload=alert(1)>", "logo_file_id"), (picture((8, 8)), "logo_file_id"), (picture((400, 100)), "icon_file_id"), (b"x" * 600_000, "logo_file_id")):
        with pytest.raises(Invalid) as e:
            save(w, w.beta_admin, version, **{field: stored(w, w.beta_admin, data)})
        assert field in e.value.details["fields"]
    with pytest.raises(Invalid):
        save(w, w.beta_admin, version, logo_file_id=stored(w, w.beta_admin, b"%PDF-1.7", "application/pdf"))
    assert save(w, w.beta_admin, version, icon_file_id=stored(w, w.beta_admin, picture((64, 64))))["icon_file_id"]
