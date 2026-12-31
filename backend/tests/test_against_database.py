"""Cross-checks between the Python code and the real database.

* the offline audit verifier computes exactly the hashes PostgreSQL wrote,
  and finds a change made behind the triggers' back;
* jsonb_text reproduces PostgreSQL's jsonb text form;
* the number formatter matches core.format_number;
* the permission and module catalogues match the database.
"""

import datetime as dt
import json

import pytest

from app.domain import audit_chain, numbering
from app.domain.permissions import FOUNDATION_PERMISSIONS, MODULE_PERMISSIONS, MODULES
from tests.pgutil import migrate, psql, psql_json, quote, requires_pg

DB = "ardva_pytest"

pytestmark = requires_pg

SEED = """
SET ROLE ardva_platform;
SELECT set_config('x.t', core.provision_tenant('ALPHA', 'Demo Company Alpha (test)', 'cloud', 'pharma',
  'Africa/Nairobi', true, 'admin.alpha', 'Alpha Admin', 'a@alpha.test', 'scrypt$x', 'Test Staff')::text, false);
RESET ROLE;
SET ROLE ardva_app;
SELECT set_config('app.tenant_id', current_setting('x.t'), false);
SELECT set_config('app.user_id', (SELECT id::text FROM core.app_user WHERE username = 'admin.alpha'), false);
INSERT INTO core.department (code, name) VALUES ('QA', 'Quality "assurance" \\ unit'), ('PRD', 'Production – Ñairobi');
SELECT set_config('app.reason', E'Line one\\nline two\\ttab', false);
UPDATE core.department SET name = 'Quality assurance' WHERE code = 'QA';
SELECT audit.log_event('SIGN_IN', 'auth', NULL, '{"ip": "10.0.0.1", "n": 3, "ok": true, "list": [1, "a", null]}', NULL);
"""

EXPORT = """
SET ROLE ardva_app;
SELECT set_config('app.tenant_id', current_setting('x.t'), false);
SELECT coalesce(json_agg(json_build_object(
  'id', id, 'tenant_id', tenant_id, 'occurred_at', to_char(occurred_at AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.US"Z"'),
  'user_id', user_id, 'actor', actor, 'action', action, 'table_name', table_name, 'record_id', record_id,
  'changes', changes, 'changes_text', changes::text, 'reason', reason, 'signature_id', signature_id,
  'prev_hash', prev_hash, 'hash', hash) ORDER BY id), '[]') FROM audit.audit_event;
"""


@pytest.fixture(scope="module")
def db():
    migrate(DB)
    return DB


def run(db, *parts):
    return psql(db, "\n".join(parts))


def export(db, seed_tenant=True):
    tenant = psql(db, "SELECT id FROM platform.tenant WHERE code = 'ALPHA'")
    return psql_json(db, f"SELECT set_config('x.t', {quote(tenant)}, false);\n" + EXPORT)


def test_offline_verifier_matches_database_hashes(db):
    run(db, SEED)
    events = export(db)
    assert len(events) >= 8
    # 1) with the exact text the database hashed
    assert audit_chain.verify(events) == audit_chain.ChainResult(True, len(events), None)
    # 2) with changes re-serialised from the parsed JSON: proves jsonb_text matches PostgreSQL
    for e in events:
        if e["changes"] is not None:
            assert audit_chain.jsonb_text(e["changes"]) == e["changes_text"], e["changes_text"]
    stripped = [{k: v for k, v in e.items() if k != "changes_text"} for e in events]
    assert audit_chain.verify(stripped).ok


def test_offline_verifier_finds_a_changed_or_removed_event(db):
    events = export(db)
    changed = json.loads(json.dumps(events))
    changed[2]["reason"] = "edited in the export"
    assert audit_chain.verify(changed) == audit_chain.ChainResult(False, 3, changed[2]["id"])
    removed = events[:3] + events[4:]
    assert not audit_chain.verify(removed).ok
    truncated = events[:-1]
    assert not audit_chain.verify(truncated, expected_head=events[-1]["hash"]).ok


@pytest.mark.parametrize("pattern,seq,day", [
    ("DEV-{YYYY}-{SEQ:4}", 7, "2027-03-09"), ("{SEQ:3}/{YYYY}", 12345, "2027-12-31"),
    ("CC/{YY}{MM}/{SEQ}", 5, "2030-01-01"), ("BMR-{YY}-{SEQ:5}", 99999, "2027-06-15"),
])
def test_number_format_matches_database(db, pattern, seq, day):
    in_db = psql(db, f"SET ROLE ardva_app; SELECT core.format_number({quote(pattern)}, {seq}, {quote(day)});")
    assert in_db.splitlines()[-1] == numbering.format_number(pattern, seq, dt.date.fromisoformat(day))


def test_catalogues_match_database(db):
    perms = psql_json(db, "SELECT json_object_agg(code, description) FROM platform.permission WHERE module_code IS NULL")
    assert perms == FOUNDATION_PERMISSIONS
    for module, expected in MODULE_PERMISSIONS.items():
        found = psql_json(db, f"SELECT json_object_agg(code, description) FROM platform.permission "
                              f"WHERE module_code = {quote(module)}")
        assert found == expected, module
    mods = psql_json(db, "SELECT json_agg(code ORDER BY sort) FROM platform.module")
    assert tuple(mods) == MODULES
