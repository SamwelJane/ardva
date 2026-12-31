"""The training company: one trainee account per standard role of the modules switched on, made in the
administrator's name with temporary passwords; never in a company that is not a demo."""

from __future__ import annotations

import pytest

from app.db.base import Context
from app.demo import sandbox
from tests.pgutil import requires_pg
from tests.pgwire import WireTxFactory
from tests.test_stream_c import world
from tests.test_training_library import switch_on

pytestmark = requires_pg
DB = "ardva_sandboxtest"


@pytest.fixture(scope="module")
def w():
    x = world(DB)
    switch_on(x, "analytics")
    return x


def test_trainees_per_role(w):
    with w.auth.request(w.admin) as (db, st):
        admin = sandbox.principal_for(db, w.tenant, st.principal.user_id)
        made = sandbox.training_accounts(db, w.users, admin)
        roles = [r for r in db.all("list_roles") if r["is_system"] and r["active"] and r["code"] not in ("staff", "company_admin")]
        users = {u["username"]: u for u in db.all("list_users", search="trainee.", status=None, limit=1000, offset=0)}
        again = sandbox.training_accounts(db, w.users, admin)
    assert len(made) == len(roles) and again == []
    assert {m["username"] for m in made} == {f"trainee.{r['code'].replace('_', '.')}" for r in roles}
    t = users["trainee.validation.tester"]
    assert t["must_change_password"] and t["full_name"].endswith("(demo)") and {r["role_code"] for r in t["roles"]} >= {"validation_tester"}
    assert all(len(m["temporary_password"]) >= 12 for m in made)


def test_never_outside_a_demo_company(w):
    with WireTxFactory(DB, "postgres")(Context()) as db:
        db.sql("UPDATE platform.tenant SET is_demo = false WHERE id = $1", str(w.tenant))
    try:
        with w.auth.request(w.admin) as (db, st), pytest.raises(RuntimeError):
            sandbox.training_accounts(db, w.users, sandbox.principal_for(db, w.tenant, st.principal.user_id))
    finally:
        with WireTxFactory(DB, "postgres")(Context()) as db:
            db.sql("UPDATE platform.tenant SET is_demo = true WHERE id = $1", str(w.tenant))
