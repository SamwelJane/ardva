-- Migration loads: rehearsed and undone, reconciled by count, checksum and field; approved by QA (another
-- person) before the live load; loaded with original dates and an audit event per record; never twice.
\set ON_ERROR_STOP 1
\pset tuples_only on
\pset format unaligned
\ir helpers.sql

SET ROLE ardva_platform;
INSERT INTO tst.var VALUES ('t', core.provision_tenant('ALPHA', 'Demo Company Alpha (test)', 'cloud', 'pharma',
  'Africa/Nairobi', true, 'admin.alpha', 'Alpha Admin', 'a@alpha.test', 'scrypt$x', 'Test Staff'));
SELECT tst.raises('SELECT * FROM migration.run', 'permission denied', 'platform console cannot read company loads');
RESET ROLE;
SET ROLE ardva_app;
SELECT set_config('app.tenant_id', tst.v('t'), false);
INSERT INTO tst.var SELECT 'a', id::text FROM core.app_user WHERE username = 'admin.alpha';
SELECT set_config('app.user_id', tst.v('a'), false);
SELECT set_config('app.reason', 'Test', false);
INSERT INTO core.app_user (username, full_name, password_hash) VALUES ('bea.one', 'Bea', 'scrypt$a');
INSERT INTO tst.var SELECT 'b', id::text FROM core.app_user WHERE username = 'bea.one';
CREATE FUNCTION pg_temp.as_user(k text) RETURNS void LANGUAGE sql AS $$ SELECT set_config('app.user_id', tst.v(k), false) $$;
CREATE FUNCTION pg_temp.sig(rec text) RETURNS uuid LANGUAGE sql AS $$
  INSERT INTO core.e_signature (record_table, record_id, record_version, meaning, signer_user_id, signer_username, signer_name,
    content_sha256, auth_method) VALUES ('migration.run', rec, (SELECT count(*) + 1 FROM core.e_signature), 'approved', core.current_user_id(), '', '',
    repeat('a', 64), 'password') RETURNING id $$;
CREATE FUNCTION pg_temp.devs(n1 text, n2 text) RETURNS jsonb LANGUAGE sql AS $$
  SELECT jsonb_build_array(
    jsonb_build_object('number', n1, 'title', 'Label roll mix-up (legacy)', 'description', 'Two label rolls were mixed on the line',
      'category', 'process', 'occurred_at', '2026-03-03T08:00:00+03', 'discovered_at', '2026-03-03T09:00:00+03', 'immediate_action', 'Line stopped',
      'reported_by', tst.v('a'), 'reported_at', '2026-03-03T09:10:00+03', 'status', 'closed', 'classification', 'major',
      'investigator_id', tst.v('a'), 'due_date', '2026-04-02', 'closed_at', '2026-03-20T16:00:00+03', 'closed_by', tst.v('a')),
    jsonb_build_object('number', n2, 'title', 'Balance out of calibration (legacy)', 'description', 'Daily check of the balance failed',
      'category', 'equipment', 'occurred_at', '2026-03-10T08:00:00+03', 'discovered_at', '2026-03-10T08:05:00+03', 'immediate_action', 'Balance tagged',
      'reported_by', tst.v('a'), 'reported_at', '2026-03-10T08:30:00+03', 'status', 'investigation', 'classification', 'minor',
      'investigator_id', tst.v('a'), 'due_date', '2026-04-09')) $$;

INSERT INTO migration.run (kind, source_system, file_name, file_sha256, rows, created_by)
VALUES ('deviations', 'Legacy QMS', 'deviations.csv', repeat('1', 64), pg_temp.devs('LEG-DV-001', 'LEG-DV-002'), core.current_user_id());
INSERT INTO tst.var SELECT 'r', id::text FROM migration.run;
SELECT tst.ok((SELECT number LIKE 'MIG-____-0001' AND status = 'prepared' AND rows_sha256 = encode(sha256(convert_to(rows::text, 'UTF8')), 'hex')
  FROM migration.run), 'a load is numbered and its rows carry their SHA-256');
SELECT tst.raises($$UPDATE migration.run SET rows = '[{}]'$$, 'never change', 'the rows of a load never change');
SELECT tst.raises($$UPDATE migration.run SET status = 'loaded'$$, 'only the loader', 'only the loader marks a load as done');
SELECT tst.raises(format($$SELECT migration.load(%L, true)$$, tst.v('r')), 'approval', 'no live load before approval');
INSERT INTO tst.var SELECT 'rep', migration.load(tst.v('r')::uuid, false)::text;
SELECT tst.ok((tst.v('rep')::jsonb ->> 'reconciled')::boolean AND (tst.v('rep')::jsonb ->> 'loaded')::int = 2
  AND tst.v('rep')::jsonb ->> 'source_sha256' = tst.v('rep')::jsonb ->> 'loaded_sha256', 'the rehearsal loads 2 rows that reconcile by count, checksum and field');
SELECT tst.ok(NOT EXISTS (SELECT 1 FROM quality.deviation), 'a rehearsal leaves no records behind');
SELECT tst.ok((SELECT status = 'rehearsed' AND rehearsal IS NOT NULL FROM migration.run), 'the rehearsal report is kept');
SELECT tst.raises(format($$UPDATE migration.run SET status = 'approved', approved_by = %L, approve_signature = pg_temp.sig(%L)$$, tst.v('a'), tst.v('r')),
  'not the person who prepared', 'the person who prepared the load does not approve it');
SELECT pg_temp.as_user('b');
UPDATE migration.run SET status = 'approved', approved_by = core.current_user_id(), approve_signature = pg_temp.sig(tst.v('r'));
SELECT pg_temp.as_user('a');
SELECT tst.ok((migration.load(tst.v('r')::uuid, true) ->> 'reconciled')::boolean, 'the approved load runs and reconciles');
SELECT tst.ok((SELECT count(*) = 2 AND min(reported_at) = '2026-03-03T09:10:00+03' AND bool_or(status = 'closed') FROM quality.deviation),
  'the records keep their original dates and states');
SELECT tst.ok((SELECT count(*) FROM audit.audit_event WHERE action = 'HISTORY_LOAD' AND table_name = 'quality.deviation'
  AND reason LIKE 'Loaded by MIG-%from Legacy QMS') = 2, 'one audit event per loaded record, naming the load');
SELECT tst.ok((SELECT status = 'loaded' FROM migration.run), 'the load is marked as done');

-- the same file again
INSERT INTO migration.run (kind, source_system, file_name, file_sha256, rows, created_by)
VALUES ('deviations', 'Legacy QMS', 'deviations.csv', repeat('1', 64), pg_temp.devs('LEG-DV-003', 'LEG-DV-004'), core.current_user_id());
INSERT INTO tst.var SELECT 'r2', id::text FROM migration.run WHERE number LIKE '%0002';
SELECT migration.load(tst.v('r2')::uuid, false);
SELECT pg_temp.as_user('b');
UPDATE migration.run SET status = 'approved', approved_by = core.current_user_id(), approve_signature = pg_temp.sig(tst.v('r2')) WHERE id = tst.v('r2')::uuid;
SELECT pg_temp.as_user('a');
SELECT tst.raises(format($$SELECT migration.load(%L, true)$$, tst.v('r2')), 'run_loaded_once|duplicate', 'the same file is never loaded twice');

-- a broken reference fails the rehearsal
INSERT INTO migration.run (kind, source_system, file_name, file_sha256, rows, created_by)
VALUES ('deviations', 'Legacy QMS', 'bad.csv', repeat('2', 64),
        jsonb_set(pg_temp.devs('LEG-DV-005', 'LEG-DV-006'), '{0,department_id}', to_jsonb(gen_random_uuid()::text)), core.current_user_id());
INSERT INTO tst.var SELECT 'r3', id::text FROM migration.run WHERE file_name = 'bad.csv';
SELECT tst.ok((SELECT (migration.load(tst.v('r3')::uuid, false) -> 'foreign_keys' -> 0 ->> 'field') = 'department_id'),
  'a record pointing at a department that does not exist is found');
SELECT tst.ok((SELECT status = 'rehearsal_failed' FROM migration.run WHERE file_name = 'bad.csv'), 'and the rehearsal fails');

-- labelled demo history loads without approval in a demo company
INSERT INTO migration.run (kind, source_system, file_name, file_sha256, rows, demo, created_by)
VALUES ('deviations', 'Demo history', 'demo.json', repeat('3', 64), pg_temp.devs('DEV-2026-0101', 'DEV-2026-0102'), true, core.current_user_id());
SELECT tst.ok((SELECT (migration.load(id, true) ->> 'reconciled')::boolean FROM migration.run WHERE demo), 'demo history loads in a demo company');
SELECT set_config('app.reason', '', false);
SELECT tst.ok((SELECT ok FROM audit.verify_chain(core.current_tenant())), 'audit chain verifies after loads');
RESET ROLE;

\ir report.sql
