"""Role sync through the service: a company's module role that lacks a permission a later release added to its
template is listed, then extended with a reason; what the company added itself stays."""

from __future__ import annotations

import pytest

from app.domain.errors import Forbidden, Invalid
from tests.pgutil import requires_pg
from tests.test_stream_c import world
from tests.test_training_library import person, switch_on

pytestmark = requires_pg


@pytest.fixture(scope="module")
def w():
    x = world("ardva_rolesynctest")
    switch_on(x, "analytics")
    x.viewer, _ = person(x, "viewer.one", "Director One", ["dashboard_viewer"])
    return x


def test_sync_adds_only_what_is_missing(w):
    with w.auth.request(w.admin) as (db, st):
        role = next(r for r in w.roles.list(db, st.principal) if r["code"] == "report_author")
        w.roles.update(db, st.principal, role["id"], name=role["name"], description=role["description"],
                       permissions=["analytics.read", "docs.read"], active=True, row_version=role["row_version"],
                       reason="As before the reports release")
        assert w.roles.sync_preview(db, st.principal) == [{"module": "analytics", "roles": [
            {"role_code": "report_author", "role_name": "Report author", "missing": ["report.prepare"], "new_role": False}]}]
        with pytest.raises(Invalid):
            w.roles.sync(db, st.principal, module="engineering", reason="Release sync")
        out = w.roles.sync(db, st.principal, module="analytics", reason="Release sync")
        assert out["changed"] == 1
        after = next(r for r in w.roles.list(db, st.principal) if r["code"] == "report_author")
        assert sorted(after["permissions"]) == ["analytics.read", "docs.read", "report.prepare"]
        assert w.roles.sync_preview(db, st.principal) == []
    with w.auth.request(w.viewer) as (db, st), pytest.raises(Forbidden):
        w.roles.sync_preview(db, st.principal)
