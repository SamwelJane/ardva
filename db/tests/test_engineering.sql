-- Facility and engineering: database rules.
\set ON_ERROR_STOP 1
\pset tuples_only on
\pset format unaligned
\ir helpers.sql

SET ROLE ardva_platform;
INSERT INTO tst.var VALUES ('t', core.provision_tenant('ALPHA', 'Demo Company Alpha (test)', 'cloud', 'pharma',
  'Africa/Nairobi', true, 'admin.alpha', 'Alpha Admin', 'a@alpha.test', 'scrypt$x', 'Test Staff'));
SELECT tst.raises('SELECT * FROM eng.asset', 'permission denied', 'platform console cannot read assets');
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

INSERT INTO eng.asset (number, name, kind, location, gmp_critical, calibration_days, created_by) VALUES
  ('BAL-01', 'Analytical balance', 'instrument', 'QC lab', true, 180, core.current_user_id()),
  ('TP-01', 'Tablet press', 'equipment', 'Compression 1', true, NULL, core.current_user_id()),
  ('FAN-01', 'Office fan', 'equipment', 'Office', false, NULL, core.current_user_id());
INSERT INTO tst.var SELECT 'bal', id::text FROM eng.asset WHERE number = 'BAL-01';
INSERT INTO tst.var SELECT 'tp', id::text FROM eng.asset WHERE number = 'TP-01';
SELECT tst.ok(NOT eng.fit_for_use(tst.v('bal')::uuid), 'an instrument never calibrated is not fit for use');
SELECT tst.ok(eng.fit_for_use((SELECT id FROM eng.asset WHERE number = 'FAN-01')), 'a non-GMP asset without calibration is fit for use');
SELECT tst.ok(eng.qualification_state(tst.v('tp')::uuid) = 'not_qualified', 'a GMP-critical asset starts not qualified');

-- ---- calibration
SELECT tst.raises(format($$INSERT INTO eng.calibration (number, asset_id, points, standard_ref, performed_by, performed_on, result, as_left_ok)
  VALUES ('CAL-0', %L, '[{"nominal":100,"as_found":100.3,"tolerance":0.1}]', 'Weights W-7 cert 2026-11', %L, current_date, 'pass', true)$$,
  tst.v('bal'), tst.v('a')), 'names the deviation', 'an out-of-tolerance calibration names its deviation');
INSERT INTO eng.calibration (number, asset_id, points, standard_ref, performed_by, performed_on, result, as_left_ok, deviation_ref)
VALUES ('CAL-1', tst.v('bal')::uuid, '[{"nominal":100,"as_found":100.3,"as_left":100.02,"tolerance":0.1},{"nominal":10,"as_found":10.0,"tolerance":0.05}]',
        'Weights W-7 cert 2026-11', core.current_user_id(), current_date - 3, 'pass', false, 'DEV-2026-0040');
SELECT tst.ok((SELECT result = 'out_of_tolerance' AND as_left_ok FROM eng.calibration WHERE number = 'CAL-1'),
  'the database decides out of tolerance as found and within as left');
INSERT INTO tst.var SELECT 'cal', id::text FROM eng.calibration WHERE number = 'CAL-1';
SELECT tst.raises(format($$UPDATE eng.calibration SET status = 'approved', reviewed_by = %L, signature_id = %L$$, tst.v('a'),
  pg_temp.sig('eng.calibration', tst.v('cal'), 'approved')), 'other than the technician', 'the technician does not approve their calibration');
SELECT tst.raises($$UPDATE eng.calibration SET points = '[]'$$, 'as recorded', 'readings are never changed');
SELECT pg_temp.as_user('b');
UPDATE eng.calibration SET status = 'approved', reviewed_by = core.current_user_id(), signature_id = pg_temp.sig('eng.calibration', tst.v('cal'), 'approved');
SELECT tst.ok(eng.calibration_due(tst.v('bal')::uuid) = current_date - 3 + 180, 'the next calibration is due one interval after the last');
SELECT tst.ok(eng.calibration_due(tst.v('bal')::uuid) > current_date AND NOT eng.fit_for_use(tst.v('bal')::uuid),
  'a calibrated GMP instrument is still not fit for use until it is qualified');
SELECT pg_temp.as_user('a');
INSERT INTO eng.calibration (number, asset_id, points, standard_ref, performed_by, performed_on, result, as_left_ok, deviation_ref)
VALUES ('CAL-2', tst.v('bal')::uuid, '[{"nominal":100,"as_found":100.4,"tolerance":0.1}]', 'Weights W-7', core.current_user_id(), current_date,
        'pass', true, 'DEV-2026-0041');
SELECT pg_temp.as_user('b');
SELECT tst.raises(format($$UPDATE eng.calibration SET status = 'approved', reviewed_by = %L, signature_id = %L WHERE number = 'CAL-2'$$, tst.v('b'),
  pg_temp.sig('eng.calibration', (SELECT id::text FROM eng.calibration WHERE number = 'CAL-2'), 'approved')), 'still out of tolerance',
  'an instrument left out of tolerance is not approved');

-- ---- qualification
SELECT pg_temp.as_user('a');
SELECT tst.raises(format($$INSERT INTO eng.qualification (number, asset_id, stage, protocol_ref, report_ref, executed_on, outcome, summary, author_id)
  VALUES ('Q-0', %L, 'oq', 'OQP-1', 'OQR-1', current_date, 'pass', 'All operational tests met', %L)$$, tst.v('tp'), tst.v('a')),
  'IQ before OQ', 'OQ follows an approved IQ');
INSERT INTO eng.qualification (number, asset_id, stage, protocol_ref, report_ref, executed_on, outcome, summary, author_id)
VALUES ('Q-1', tst.v('tp')::uuid, 'iq', 'IQP-1', 'IQR-1', current_date - 30, 'pass', 'Installed as specified; drawings checked', core.current_user_id());
SELECT pg_temp.as_user('b');
UPDATE eng.qualification SET status = 'approved', approved_by = core.current_user_id(),
  signature_id = pg_temp.sig('eng.qualification', (SELECT id::text FROM eng.qualification WHERE number = 'Q-1'), 'approved') WHERE number = 'Q-1';
SELECT pg_temp.as_user('a');
INSERT INTO eng.qualification (number, asset_id, stage, protocol_ref, report_ref, executed_on, outcome, summary, author_id)
VALUES ('Q-2', tst.v('tp')::uuid, 'oq', 'OQP-1', 'OQR-1', current_date - 20, 'pass', 'All operational tests met', core.current_user_id());
SELECT pg_temp.as_user('b');
UPDATE eng.qualification SET status = 'approved', approved_by = core.current_user_id(),
  signature_id = pg_temp.sig('eng.qualification', (SELECT id::text FROM eng.qualification WHERE number = 'Q-2'), 'approved') WHERE number = 'Q-2';
SELECT pg_temp.as_user('a');
SELECT tst.raises(format($$INSERT INTO eng.qualification (number, asset_id, stage, protocol_ref, report_ref, executed_on, outcome, summary, author_id)
  VALUES ('Q-X', %L, 'pq', 'PQP-1', 'PQR-1', current_date, 'pass', 'Three batches met', %L)$$, tst.v('tp'), tst.v('a')),
  'qualification_check', 'a PQ says how long it is valid');
INSERT INTO eng.qualification (number, asset_id, stage, protocol_ref, report_ref, executed_on, outcome, summary, valid_until, author_id)
VALUES ('Q-3', tst.v('tp')::uuid, 'pq', 'PQP-1', 'PQR-1', current_date - 10, 'pass', 'Three consecutive batches met the criteria',
        current_date + 30, core.current_user_id());
SELECT tst.raises($$UPDATE eng.qualification SET status = 'approved', approved_by = core.current_user_id(),
  signature_id = pg_temp.sig('eng.qualification', (SELECT id::text FROM eng.qualification WHERE number = 'Q-3'), 'approved') WHERE number = 'Q-3'$$,
  'not its author', 'the author does not approve their qualification');
SELECT pg_temp.as_user('c');
UPDATE eng.qualification SET status = 'approved', approved_by = core.current_user_id(),
  signature_id = pg_temp.sig('eng.qualification', (SELECT id::text FROM eng.qualification WHERE number = 'Q-3'), 'approved') WHERE number = 'Q-3';
SELECT tst.ok(eng.qualification_state(tst.v('tp')::uuid) = 'due_soon' AND eng.fit_for_use(tst.v('tp')::uuid),
  'qualified, and flagged when requalification is due within 60 days');
SELECT tst.raises($$UPDATE eng.qualification SET summary = 'Changed afterwards' WHERE number = 'Q-3'$$, 'stays as it is',
  'an approved qualification is never changed');

-- ---- maintenance
SELECT pg_temp.as_user('a');
INSERT INTO eng.pm_plan (asset_id, task, interval_days, next_due, created_by)
VALUES (tst.v('tp')::uuid, 'Lubricate and check punches', 30, current_date - 1, core.current_user_id());
INSERT INTO tst.var SELECT 'pm', id::text FROM eng.pm_plan;
INSERT INTO eng.work_order (number, asset_id, kind, pm_plan_id, description, priority, requested_by)
VALUES ('WO-1', tst.v('tp')::uuid, 'preventive', tst.v('pm')::uuid, 'Lubricate and check punches', 'normal', core.current_user_id());
SELECT tst.raises($$UPDATE eng.work_order SET status = 'cancelled', cancel_reason = 'Not needed this month' WHERE number = 'WO-1'$$,
  'not cancelled', 'planned maintenance is not cancelled');
UPDATE eng.work_order SET status = 'in_progress' WHERE number = 'WO-1';
UPDATE eng.work_order SET status = 'done', performed_by = core.current_user_id(), work_done = 'Lubricated; punches within wear limits',
  gmp_impact = false WHERE number = 'WO-1';
SELECT tst.raises(format($$UPDATE eng.work_order SET status = 'verified', verified_by = %L, signature_id = %L WHERE number = 'WO-1'$$, tst.v('a'),
  pg_temp.sig('eng.work_order', (SELECT id::text FROM eng.work_order WHERE number = 'WO-1'), 'verified')), 'someone other than who did it',
  'the technician does not verify their own work');
SELECT pg_temp.as_user('b');
SELECT tst.raises($$UPDATE eng.work_order SET status = 'verified', verified_by = core.current_user_id() WHERE number = 'WO-1'$$,
  'needs a signature', 'returning a GMP-critical asset to service is signed');
UPDATE eng.work_order SET status = 'verified', verified_by = core.current_user_id(),
  signature_id = pg_temp.sig('eng.work_order', (SELECT id::text FROM eng.work_order WHERE number = 'WO-1'), 'verified') WHERE number = 'WO-1';
SELECT tst.ok((SELECT next_due FROM eng.pm_plan) = current_date + 30, 'verified preventive work moves the plan on by its interval');
SELECT pg_temp.as_user('a');
SELECT tst.raises(format($$INSERT INTO eng.work_order (number, asset_id, kind, description, priority, requested_by)
  VALUES ('WO-X', %L, 'breakdown', 'Press stopped', 'urgent', %L)$$, tst.v('tp'), tst.v('a')), 'work_order_check', 'a breakdown records when it failed');
INSERT INTO eng.work_order (number, asset_id, kind, description, priority, failed_at, requested_by)
VALUES ('WO-2', tst.v('tp')::uuid, 'breakdown', 'Press stopped with a feeder fault', 'urgent', now() - interval '3 hours', core.current_user_id());
SELECT tst.ok(NOT eng.fit_for_use(tst.v('tp')::uuid), 'an asset with an open breakdown is not fit for use');
UPDATE eng.work_order SET status = 'in_progress' WHERE number = 'WO-2';
SELECT tst.raises($$UPDATE eng.work_order SET status = 'done', performed_by = core.current_user_id(), work_done = 'Replaced the feeder motor',
  gmp_impact = false WHERE number = 'WO-2'$$, 'cause of the breakdown', 'a breakdown records its cause');
UPDATE eng.work_order SET status = 'done', performed_by = core.current_user_id(), work_done = 'Replaced the feeder motor',
  failure_cause = 'Worn motor bearing', gmp_impact = false WHERE number = 'WO-2';
SELECT tst.raises($$UPDATE eng.work_order SET description = 'Something else' WHERE number = 'WO-2'$$, 'as made', 'the request is never rewritten');
SELECT tst.raises(format($$INSERT INTO eng.work_order (number, asset_id, kind, description, priority, requested_by)
  VALUES ('WO-Y', %L, 'modification', 'Fit a new feeder', 'normal', %L)$$, tst.v('tp'), tst.v('a')), 'work_order_check',
  'a modification names its change control');
SELECT set_config('app.reason', '', false);
SELECT tst.ok((SELECT ok FROM audit.verify_chain(core.current_tenant())), 'audit chain verifies after engineering work');
RESET ROLE;

\ir report.sql
