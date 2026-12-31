-- Monitoring, cleaning, pest control and waste: database rules.
\set ON_ERROR_STOP 1
\pset tuples_only on
\pset format unaligned
\ir helpers.sql

SET ROLE ardva_platform;
INSERT INTO tst.var VALUES ('t', core.provision_tenant('ALPHA', 'Demo Company Alpha (test)', 'cloud', 'pharma',
  'Africa/Nairobi', true, 'admin.alpha', 'Alpha Admin', 'a@alpha.test', 'scrypt$x', 'Test Staff'));
SELECT tst.raises('SELECT * FROM eng.monitoring_result', 'permission denied', 'platform console cannot read monitoring results');
RESET ROLE;
SET ROLE ardva_app;
SELECT set_config('app.tenant_id', tst.v('t'), false);
INSERT INTO tst.var SELECT 'a', id::text FROM core.app_user WHERE username = 'admin.alpha';
SELECT set_config('app.user_id', tst.v('a'), false);
SELECT set_config('app.reason', 'Test', false);
SELECT tst.ok(core.add_module_roles('engineering') = 9, 'engineering brings its nine roles');
INSERT INTO core.app_user (username, full_name, password_hash) VALUES ('bea.one', 'Bea', 'scrypt$a'), ('cal.one', 'Cal', 'scrypt$a');
INSERT INTO tst.var SELECT 'b', id::text FROM core.app_user WHERE username = 'bea.one';
INSERT INTO tst.var SELECT 'c', id::text FROM core.app_user WHERE username = 'cal.one';
CREATE FUNCTION pg_temp.as_user(k text) RETURNS void LANGUAGE sql AS $$ SELECT set_config('app.user_id', tst.v(k), false) $$;
CREATE FUNCTION pg_temp.sig(tbl text, rec text, meaning text) RETURNS uuid LANGUAGE sql AS $$
  INSERT INTO core.e_signature (record_table, record_id, record_version, meaning, signer_user_id, signer_username, signer_name,
    content_sha256, auth_method) VALUES (tbl, rec, (SELECT count(*) + 1 FROM core.e_signature), meaning, core.current_user_id(), '', '',
    repeat('a', 64), 'password') RETURNING id $$;

INSERT INTO eng.asset (number, name, kind, location, gmp_critical, created_by) VALUES ('FILL-01', 'Filling line', 'equipment', 'Room B1', true, core.current_user_id());
INSERT INTO eng.monitoring_point (code, name, area, grade, kind, unit, direction, alert_high, action_high, frequency_days, created_by)
VALUES ('B1-SP-01', 'Settle plate at the filling needles', 'Room B1', 'B', 'viable', 'CFU/4 h', 'upper', 3, 5, 1, core.current_user_id());
SELECT tst.raises($$INSERT INTO eng.monitoring_point (code, name, area, grade, kind, unit, direction, alert_low, frequency_days, created_by)
  VALUES ('B1-DP-01', 'Pressure B1 to C', 'Room B1', 'B', 'pressure', 'Pa', 'lower', 12, 1, core.current_user_id())$$,
  'monitoring_point_check', 'a lower-limit point has its action limit');
INSERT INTO eng.monitoring_point (code, name, area, grade, kind, unit, direction, alert_low, action_low, frequency_days, created_by)
VALUES ('B1-DP-01', 'Pressure B1 to C', 'Room B1', 'B', 'pressure', 'Pa', 'lower', 12, 10, 1, core.current_user_id());
INSERT INTO eng.monitoring_result (point_id, sampled_at, value, level, entered_by)
SELECT id, now() - interval '1 hour', v, 'within', core.current_user_id() FROM eng.monitoring_point, (VALUES (2), (4), (7)) x(v) WHERE code = 'B1-SP-01';
SELECT tst.ok((SELECT string_agg(level || ':' || excursion, ',' ORDER BY value) FROM eng.monitoring_result) = 'within:none,alert:open,action:open',
  'the database decides within, alert and action and opens excursions');
INSERT INTO eng.monitoring_result (point_id, sampled_at, value, level, entered_by)
SELECT id, now(), 9, 'within', core.current_user_id() FROM eng.monitoring_point WHERE code = 'B1-DP-01';
SELECT tst.ok((SELECT level FROM eng.monitoring_result WHERE value = 9) = 'action', 'a pressure below its action limit is an action excursion');
SELECT tst.raises($$UPDATE eng.monitoring_result SET value = 1 WHERE value = 7$$, 'never changed', 'a reading is never changed');
SELECT tst.raises($$UPDATE eng.monitoring_result SET excursion = 'assessed', assessed_by = core.current_user_id(),
  assessment = 'Operator intervention at 10:20' WHERE value = 7$$, 'names its deviation', 'an action excursion names its deviation');
UPDATE eng.monitoring_result SET excursion = 'assessed', assessed_by = core.current_user_id(), assessment = 'Operator intervention at 10:20; isolate identified',
  deviation_ref = 'DEV-2026-0050' WHERE value = 7;
SELECT tst.raises(format($$UPDATE eng.monitoring_result SET excursion = 'closed', closed_by = %L, signature_id = %L WHERE value = 7$$, tst.v('a'),
  pg_temp.sig('eng.monitoring_result', (SELECT id::text FROM eng.monitoring_result WHERE value = 7), 'approved')), 'not the assessor',
  'the assessor does not close the excursion');
SELECT pg_temp.as_user('b');
UPDATE eng.monitoring_result SET excursion = 'closed', closed_by = core.current_user_id(),
  signature_id = pg_temp.sig('eng.monitoring_result', (SELECT id::text FROM eng.monitoring_result WHERE value = 7), 'approved') WHERE value = 7;
SELECT tst.ok((SELECT excursion FROM eng.monitoring_result WHERE value = 7) = 'closed', 'QA closes the excursion with a signature');

-- cleaning
SELECT pg_temp.as_user('a');
SELECT tst.raises($$INSERT INTO eng.cleaning (number, asset_id, cleaning_type, sop_ref, hold_hours, done_by)
  SELECT 'CLN-0', id, 'change_over', 'SOP-ENG-010', 72, core.current_user_id() FROM eng.asset$$, 'previous product', 'a change-over names the previous product');
INSERT INTO eng.cleaning (number, asset_id, cleaning_type, previous_product, sop_ref, agent, hold_hours, done_by)
SELECT 'CLN-1', id, 'change_over', 'Product A', 'SOP-ENG-010', 'Detergent D-1, then purified water', 72, core.current_user_id() FROM eng.asset;
SELECT tst.raises($$UPDATE eng.cleaning SET status = 'checked', checked_by = core.current_user_id()$$, 'someone other than who cleaned',
  'the cleaner does not check their own cleaning');
SELECT pg_temp.as_user('b');
UPDATE eng.cleaning SET status = 'checked', checked_by = core.current_user_id();
SELECT tst.ok((SELECT clean_until - checked_at = interval '72 hours' FROM eng.cleaning), 'the clean hold time runs from the check');

-- pest control
INSERT INTO eng.pest_station (code, location, kind, zone, created_by) VALUES ('EXT-01', 'Loading bay wall', 'rodent_bait', 'external', core.current_user_id());
SELECT tst.raises($$INSERT INTO eng.pest_station (code, location, kind, zone, created_by)
  VALUES ('INT-01', 'Dispensary', 'rodent_bait', 'internal_gmp', core.current_user_id())$$, 'pest_station_check', 'no poison bait inside GMP areas');
SELECT tst.raises($$INSERT INTO eng.pest_check (station_id, activity, checked_by) SELECT id, 'high', core.current_user_id() FROM eng.pest_station$$,
  'pest_check_check', 'high activity records the action taken');
INSERT INTO eng.pest_check (station_id, activity, count, action, checked_by)
SELECT id, 'high', 3, 'Bait replaced; door seal reported to engineering', core.current_user_id() FROM eng.pest_station;
SELECT tst.raises($$UPDATE eng.pest_check SET activity = 'none'$$, 'never changed', 'a pest control check is never changed');

-- waste
INSERT INTO eng.waste (number, category, description, quantity, unit, source_ref, location, recorded_by)
VALUES ('WST-1', 'pharmaceutical', 'Rejected tablets', 25, 'kg', 'LOT-2026-00009', 'Waste store', core.current_user_id());
SELECT tst.raises($$UPDATE eng.waste SET status = 'handed_over', handed_over_by = core.current_user_id(), contractor = 'Licensed Waste One'$$,
  'consignment note', 'pharmaceutical waste leaves with its consignment note');
UPDATE eng.waste SET status = 'handed_over', handed_over_by = core.current_user_id(), contractor = 'Licensed Waste One', consignment_note = 'CN-7781';
SELECT tst.raises($$UPDATE eng.waste SET status = 'closed', closed_by = core.current_user_id()$$, 'certificate', 'closing needs the destruction certificate');
UPDATE eng.waste SET status = 'closed', closed_by = core.current_user_id(), certificate_ref = 'DC-2026-114';
SELECT tst.raises($$UPDATE eng.waste SET location = 'Elsewhere'$$, 'stay as they are', 'a closed waste record stays as it is');
SELECT set_config('app.reason', '', false);
SELECT tst.ok((SELECT ok FROM audit.verify_chain(core.current_tenant())), 'audit chain verifies after monitoring, cleaning, pest and waste work');
RESET ROLE;

\ir report.sql
