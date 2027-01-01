-- Data analytics, second part: agreed KPI definitions, data source owners and saved views (db/sql/0032).
\set ON_ERROR_STOP 1
\pset tuples_only on
\pset format unaligned
\ir helpers.sql

SET ROLE ardva_platform;
INSERT INTO tst.var VALUES ('t', core.provision_tenant('ALPHA', 'Demo Company Alpha (test)', 'cloud', 'pharma',
  'Africa/Nairobi', true, 'admin.alpha', 'Alpha Admin', 'a@alpha.test', 'scrypt$x', 'Test Staff'));
RESET ROLE;
SET ROLE ardva_app;
SELECT set_config('app.tenant_id', tst.v('t'), false);
INSERT INTO tst.var SELECT 'a', id::text FROM core.app_user WHERE username = 'admin.alpha';
SELECT set_config('app.user_id', tst.v('a'), false);
SELECT set_config('app.reason', 'Test', false);
INSERT INTO core.app_user (username, full_name, password_hash) VALUES ('bea.one', 'Bea', 'scrypt$a'), ('cal.one', 'Cal', 'scrypt$a');
INSERT INTO tst.var SELECT 'b', id::text FROM core.app_user WHERE username = 'bea.one';
INSERT INTO tst.var SELECT 'c', id::text FROM core.app_user WHERE username = 'cal.one';
CREATE FUNCTION pg_temp.as_user(k text) RETURNS void LANGUAGE sql AS $$ SELECT set_config('app.user_id', tst.v(k), false) $$;
CREATE FUNCTION pg_temp.sig(tbl text, rec text, meaning text) RETURNS uuid LANGUAGE sql AS $$
  INSERT INTO core.e_signature (record_table, record_id, record_version, meaning, signer_user_id, signer_username, signer_name,
    content_sha256, auth_method) VALUES (tbl, rec, (SELECT count(*) + 1 FROM core.e_signature), meaning, core.current_user_id(), '', '',
    repeat('a', 64), 'password') RETURNING id $$;

SELECT core.add_module_roles('analytics');
INSERT INTO tst.var VALUES ('g1', gen_random_uuid()::text), ('g2', gen_random_uuid()::text);
CREATE FUNCTION pg_temp.agree(k text, sig uuid, who uuid DEFAULT core.current_user_id()) RETURNS integer LANGUAGE sql AS $$
  INSERT INTO analytics.kpi_governance (id, kpi_id, version_no, purpose, owner_id, warning_value, critical_value, definition_hash, reason, approved_by, signature_id)
  VALUES (tst.v(k)::uuid, 'KPI-19', 99, 'Shows whether investigations finish in time', tst.v('b')::uuid, 95, 80, repeat('a', 64), 'Agreed at the management review', who, sig)
  RETURNING version_no $$;
SELECT tst.raises($$SELECT pg_temp.agree('g1', gen_random_uuid())$$, 'needs a signature', 'a KPI definition needs a signature');
SELECT tst.raises($$SELECT pg_temp.agree('g1', pg_temp.sig('analytics.kpi_governance', tst.v('g2'), 'approved'))$$, 'needs a signature', 'the signature is for this definition');
SELECT tst.raises($$SELECT pg_temp.agree('g1', pg_temp.sig('analytics.kpi_governance', tst.v('g1'), 'approved'), tst.v('b')::uuid)$$, 'signed-in person', 'nobody agrees in another person''s name');
SELECT tst.ok(pg_temp.agree('g1', pg_temp.sig('analytics.kpi_governance', tst.v('g1'), 'approved')) = 1, 'the database numbers the versions, not the caller');
SELECT tst.ok(pg_temp.agree('g2', pg_temp.sig('analytics.kpi_governance', tst.v('g2'), 'approved')) = 2, 'a second definition is version 2');
SELECT tst.raises($$UPDATE analytics.kpi_governance SET warning_value = 1$$, 'permission denied', 'the app cannot edit an agreed definition');
SELECT tst.raises($$DELETE FROM analytics.kpi_governance$$, 'permission denied', 'the app cannot delete an agreed definition');
SELECT tst.ok((SELECT count(*) = 2 FROM audit.audit_event WHERE table_name = 'analytics.kpi_governance' AND action = 'INSERT'), 'both versions are in the audit trail');

INSERT INTO analytics.data_source (source, version_no, owner_id, max_age_days, reason, set_by) VALUES ('quality', 7, tst.v('b')::uuid, 7, 'Agreed with the quality unit', core.current_user_id());
INSERT INTO analytics.data_source (source, version_no, owner_id, max_age_days, reason, set_by) VALUES ('quality', 7, tst.v('c')::uuid, 3, 'New owner from this month', core.current_user_id());
SELECT tst.ok((SELECT array_agg(version_no ORDER BY effective_from) = '{1,2}' FROM analytics.data_source), 'data source entries are numbered versions');
SELECT tst.raises($$UPDATE analytics.data_source SET max_age_days = 300$$, 'permission denied', 'the app cannot edit a data source entry');

INSERT INTO analytics.saved_view (user_id, kind, target, label) VALUES (core.current_user_id(), 'kpi', 'KPI-19', 'On-time closure');
SELECT tst.raises($$INSERT INTO analytics.saved_view (user_id, kind, target, label) VALUES (tst.v('b')::uuid, 'kpi', 'KPI-19', 'On-time closure')$$, 'belongs to the person', 'nobody saves a view for someone else');
SELECT tst.raises($$INSERT INTO analytics.saved_view (user_id, kind, target, label) VALUES (core.current_user_id(), 'view', 'https://example.org/', 'Elsewhere')$$, 'saved_view_check', 'a saved view stays inside Data analytics');
SELECT tst.raises($$UPDATE analytics.saved_view SET target = 'KPI-20'$$, 'keeps its owner', 'a saved view keeps its target');
UPDATE analytics.saved_view SET active = false;
SELECT tst.raises($$DELETE FROM analytics.saved_view$$, 'permission denied', 'a saved view is switched off, not deleted');

SELECT tst.ok((SELECT changed_at IS NOT NULL FROM analytics.last_changes(ARRAY['analytics.data_source'])), 'the time of the last change is known');
SELECT tst.ok((SELECT changed_at IS NULL FROM analytics.last_changes(ARRAY['quality.deviation'])), 'a source nobody wrote to has no last change');
SELECT set_config('app.reason', '', false);
SELECT tst.ok((SELECT ok FROM audit.verify_chain(core.current_tenant())), 'audit chain verifies');
RESET ROLE;
SELECT tst.raises($$UPDATE analytics.kpi_governance SET warning_value = 1$$, 'never edited', 'not even the owner edits an agreed definition');
SET ROLE ardva_reporting;
SELECT set_config('app.tenant_id', gen_random_uuid()::text, false);
SELECT tst.ok((SELECT count(*) = 0 FROM analytics.kpi_governance) AND (SELECT count(*) = 0 FROM analytics.saved_view), 'another company sees none of it');
SELECT tst.ok((SELECT changed_at IS NULL FROM analytics.last_changes(ARRAY['analytics.data_source'])), 'nor when it last changed something');
RESET ROLE;

\ir report.sql
