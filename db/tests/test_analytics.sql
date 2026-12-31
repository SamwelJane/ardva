-- Data analytics: KPI targets and saved month-end values.
\set ON_ERROR_STOP 1
\pset tuples_only on
\pset format unaligned
\ir helpers.sql

SET ROLE ardva_platform;
INSERT INTO tst.var VALUES ('t', core.provision_tenant('ALPHA', 'Demo Company Alpha (test)', 'cloud', 'pharma',
  'Africa/Nairobi', true, 'admin.alpha', 'Alpha Admin', 'a@alpha.test', 'scrypt$x', 'Test Staff'));
SELECT tst.raises('SELECT * FROM analytics.kpi_snapshot', 'permission denied', 'platform console cannot read KPI values');
RESET ROLE;
SET ROLE ardva_app;
SELECT set_config('app.tenant_id', tst.v('t'), false);
INSERT INTO tst.var SELECT 'a', id::text FROM core.app_user WHERE username = 'admin.alpha';
SELECT set_config('app.user_id', tst.v('a'), false);
SELECT set_config('app.reason', 'Test', false);
SELECT tst.ok(core.add_module_roles('analytics') = 11, 'analytics brings its eleven roles');
INSERT INTO core.app_user (username, full_name, password_hash) VALUES ('bea.one', 'Bea', 'scrypt$a'), ('cal.one', 'Cal', 'scrypt$a');
INSERT INTO tst.var SELECT 'b', id::text FROM core.app_user WHERE username = 'bea.one';
INSERT INTO tst.var SELECT 'c', id::text FROM core.app_user WHERE username = 'cal.one';
CREATE FUNCTION pg_temp.as_user(k text) RETURNS void LANGUAGE sql AS $$ SELECT set_config('app.user_id', tst.v(k), false) $$;
CREATE FUNCTION pg_temp.sig(tbl text, rec text, meaning text) RETURNS uuid LANGUAGE sql AS $$
  INSERT INTO core.e_signature (record_table, record_id, record_version, meaning, signer_user_id, signer_username, signer_name,
    content_sha256, auth_method) VALUES (tbl, rec, (SELECT count(*) + 1 FROM core.e_signature), meaning, core.current_user_id(), '', '',
    repeat('a', 64), 'password') RETURNING id $$;

SELECT tst.raises($$INSERT INTO analytics.kpi_target (kpi_id, kind, value, reason, set_by, signature_id)
  VALUES ('KPI-15', 'min', 95, 'Agreed at the management review', core.current_user_id(), gen_random_uuid())$$, 'needs a signature',
  'a target change needs a signature');
INSERT INTO tst.var VALUES ('tid', gen_random_uuid()::text);
SELECT tst.raises(format($$INSERT INTO analytics.kpi_target (id, kpi_id, kind, value, reason, set_by, signature_id)
  VALUES (%L, 'KPI-15', 'min', 95, 'Agreed at the management review', %L, %L)$$, tst.v('tid'), tst.v('a'),
  pg_temp.sig('analytics.kpi_target', gen_random_uuid()::text, 'approved')), 'needs a signature', 'the signature is for this target change');
INSERT INTO analytics.kpi_target (id, kpi_id, kind, value, reason, set_by, signature_id)
VALUES (tst.v('tid')::uuid, 'KPI-15', 'min', 95, 'Agreed at the management review', core.current_user_id(),
        pg_temp.sig('analytics.kpi_target', tst.v('tid'), 'approved'));
SELECT tst.raises($$UPDATE analytics.kpi_target SET value = 90$$, 'permission denied', 'the app cannot edit a target change');
INSERT INTO tst.var VALUES ('t2', gen_random_uuid()::text);
SELECT tst.raises(format($$INSERT INTO analytics.kpi_target (id, kpi_id, kind, value, reason, set_by, signature_id)
  VALUES (%L, 'KPI-08', 'falling', 3, 'Falling targets have no number', %L, %L)$$, tst.v('t2'), tst.v('a'),
  pg_temp.sig('analytics.kpi_target', tst.v('t2'), 'approved')), 'kpi_target_check', 'a falling target has no number');
INSERT INTO analytics.kpi_snapshot (kpi_id, month, value, numerator, denominator, saved_by)
VALUES ('KPI-32', date_trunc('month', now() - interval '1 month')::date, 4, NULL, NULL, 'test');
SELECT tst.raises($$INSERT INTO analytics.kpi_snapshot (kpi_id, month, value, saved_by)
  VALUES ('KPI-32', (date_trunc('month', now()) + interval '1 month')::date, 4, 'test')$$, 'has ended', 'a month that has not ended is not saved');
SELECT tst.raises($$UPDATE analytics.kpi_snapshot SET value = 5$$, 'permission denied', 'the app cannot change a saved month-end value');
SELECT tst.raises($$DELETE FROM analytics.kpi_snapshot$$, 'permission denied', 'the app cannot delete a saved month-end value');
RESET ROLE;
SELECT tst.raises($$UPDATE analytics.kpi_snapshot SET value = 5$$, 'never changes', 'not even the owner changes a saved month-end value');
SET ROLE ardva_app;
SELECT tst.ok((SELECT created_at IS NOT NULL FROM prod.batch LIMIT 1) IS NOT false, 'batches carry their creation time');
SELECT set_config('app.reason', '', false);
SELECT tst.ok((SELECT ok FROM audit.verify_chain(core.current_tenant())), 'audit chain verifies after KPI work');
RESET ROLE;

\ir report.sql
