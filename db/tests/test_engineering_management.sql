-- Engineering management (0033): database rules, tried directly as the application role, without the service in between.
\set ON_ERROR_STOP 1
\pset tuples_only on
\pset format unaligned
\ir helpers.sql

SET ROLE ardva_platform;
INSERT INTO tst.var VALUES ('t', core.provision_tenant('ALPHA', 'Demo Company Alpha (test)', 'cloud', 'pharma',
  'Africa/Nairobi', true, 'admin.alpha', 'Alpha Admin', 'a@alpha.test', 'scrypt$x', 'Test Staff'));
INSERT INTO tst.var VALUES ('t2', core.provision_tenant('BETA', 'Demo Company Beta (test)', 'cloud', 'pharma',
  'Africa/Nairobi', true, 'admin.beta', 'Beta Admin', 'b@beta.test', 'scrypt$x', 'Test Staff'));
SELECT tst.raises('SELECT * FROM eng.permit', 'permission denied', 'platform console cannot read permits');
RESET ROLE;
SET ROLE ardva_app;
SELECT set_config('app.tenant_id', tst.v('t'), false);
INSERT INTO tst.var SELECT 'a', id::text FROM core.app_user WHERE username = 'admin.alpha';
SELECT set_config('app.user_id', tst.v('a'), false);
SELECT set_config('app.reason', 'Test', false);
SELECT tst.ok(core.add_module_roles('engineering') = 9, 'engineering still brings nine roles');
SELECT tst.ok((SELECT 'maintenance.plan' = ANY (permissions) AND 'permit.issue' = ANY (permissions) FROM core.role WHERE code = 'engineering_supervisor')
  AND (SELECT NOT 'permit.issue' = ANY (permissions) FROM core.role WHERE code = 'maintenance_technician'), 'supervisors issue permits, technicians do not');
INSERT INTO core.app_user (username, full_name, password_hash) VALUES ('bea.one', 'Bea', 'scrypt$a'), ('cal.one', 'Cal', 'scrypt$a');
INSERT INTO tst.var SELECT 'b', id::text FROM core.app_user WHERE username = 'bea.one';
INSERT INTO tst.var SELECT 'c', id::text FROM core.app_user WHERE username = 'cal.one';
CREATE FUNCTION pg_temp.as_user(k text) RETURNS void LANGUAGE sql AS $$ SELECT set_config('app.user_id', tst.v(k), false) $$;
CREATE FUNCTION pg_temp.sig(tbl text, rec text, meaning text) RETURNS uuid LANGUAGE sql AS $$
  INSERT INTO core.e_signature (record_table, record_id, record_version, meaning, signer_user_id, signer_username, signer_name,
    content_sha256, auth_method) VALUES (tbl, rec, (SELECT count(*) + 1 FROM core.e_signature), meaning, core.current_user_id(), '', '',
    repeat('a', 64), 'password') RETURNING id $$;
CREATE FUNCTION pg_temp.asset(n text) RETURNS uuid LANGUAGE sql AS $$ SELECT id FROM eng.asset WHERE number = n $$;
CREATE FUNCTION pg_temp.wo(n text) RETURNS uuid LANGUAGE sql AS $$ SELECT id FROM eng.work_order WHERE number = n $$;
CREATE FUNCTION pg_temp.qualify(n text, stage text, num text, valid date, days_ago integer) RETURNS void LANGUAGE sql AS $$
  SELECT pg_temp.as_user('a');
  INSERT INTO eng.qualification (number, asset_id, stage, protocol_ref, report_ref, executed_on, outcome, summary, valid_until, author_id)
  VALUES (num, pg_temp.asset(n), stage, 'QP-1', 'QR-1', current_date - days_ago, 'pass', 'All acceptance criteria were met', valid, core.current_user_id());
  SELECT pg_temp.as_user('b');
  UPDATE eng.qualification SET status = 'approved', approved_by = core.current_user_id(), signature_id = pg_temp.sig('eng.qualification', id::text, 'approved') WHERE number = num;
$$;

-- ---- areas
INSERT INTO eng.area (code, name, kind, created_by) VALUES ('S1', 'Main site', 'site', core.current_user_id());
INSERT INTO eng.area (code, name, kind, parent_id, created_by) SELECT 'B1', 'Building 1', 'building', id, core.current_user_id() FROM eng.area WHERE code = 'S1';
INSERT INTO eng.area (code, name, kind, parent_id, grade, created_by) SELECT x.code, x.name, 'room', a.id, 'D', core.current_user_id()
  FROM eng.area a, (VALUES ('R1', 'Compression 1'), ('R2', 'Compression 2')) x (code, name) WHERE a.code = 'B1';
SELECT tst.ok((SELECT eng.area_path(id) = 'Main site / Building 1 / Compression 1' FROM eng.area WHERE code = 'R1'), 'a room knows where it is');
SELECT tst.raises($$INSERT INTO eng.area (code, name, kind, created_by) VALUES ('R9', 'Loose room', 'room', core.current_user_id())$$, 'site stands alone', 'a room is in something');
SELECT tst.raises($$INSERT INTO eng.area (code, name, kind, parent_id, created_by) SELECT 'B9', 'Odd', 'building', id, core.current_user_id() FROM eng.area WHERE code = 'R1'$$,
  'room is in a floor', 'a building is not inside a room');

-- ---- assets: place, parts, criticality
INSERT INTO eng.asset (number, name, kind, location, gmp_critical, area_id, created_by)
  SELECT 'TP-01', 'Tablet press', 'equipment', 'Compression 1', true, id, core.current_user_id() FROM eng.area WHERE code = 'R1';
INSERT INTO eng.asset (number, name, kind, location, gmp_critical, calibration_days, parent_id, created_by)
  VALUES ('LC-01', 'Load cell of the press', 'instrument', 'Compression 1', true, 90, pg_temp.asset('TP-01'), core.current_user_id());
INSERT INTO eng.asset (number, name, kind, location, gmp_critical, created_by) VALUES ('FAN-01', 'Office fan', 'equipment', 'Office', false, core.current_user_id());
SELECT tst.raises($$UPDATE eng.asset SET parent_id = pg_temp.asset('LC-01') WHERE number = 'TP-01'$$, 'part of itself', 'an asset is not a part of its own part');
SELECT tst.raises($$UPDATE eng.asset SET criticality = 'high' WHERE number = 'TP-01'$$, 'criticality_basis', 'a criticality says what it is based on');
SELECT tst.raises($$UPDATE eng.area SET active = false WHERE code = 'R1'$$, 'stays in use', 'an area with assets stays in use');
SELECT tst.raises($$UPDATE eng.asset SET status = 'retired', status_reason = 'Sold to another site' WHERE number = 'TP-01'$$, 'parts are retired', 'an asset with parts in use is not retired');

SELECT pg_temp.qualify('TP-01', 'iq', 'Q-1', NULL, 30);
SELECT pg_temp.qualify('TP-01', 'oq', 'Q-2', NULL, 20);
SELECT pg_temp.qualify('TP-01', 'pq', 'Q-3', current_date + 300, 10);
SELECT tst.ok(eng.fit_for_use(pg_temp.asset('TP-01')) AND eng.blocks(pg_temp.asset('TP-01')) = '{}', 'qualified and nothing open: fit for use');

-- ---- out of service and back (F1)
SELECT pg_temp.as_user('a');
UPDATE eng.asset SET status = 'out_of_service', status_reason = 'Unusual noise' WHERE number = 'TP-01';
SELECT tst.raises($$UPDATE eng.asset SET status = 'active', status_reason = 'Sounds fine now', release_signature = pg_temp.sig('eng.asset', id::text, 'released') WHERE number = 'TP-01'$$,
  'someone other than who took it out', 'who took a GMP-critical asset out of service does not return it');
SELECT pg_temp.as_user('b');
SELECT tst.raises($$UPDATE eng.asset SET status = 'active', status_reason = 'Checked and in order' WHERE number = 'TP-01'$$, 'needs a signature', 'the return of a GMP-critical asset is signed');
SELECT tst.raises($$UPDATE eng.asset SET status = 'active', status_reason = 'Checked and in order', release_signature = pg_temp.sig('eng.asset', pg_temp.asset('LC-01')::text, 'released') WHERE number = 'TP-01'$$,
  'needs a signature', 'a signature for another asset does not count');
UPDATE eng.asset SET status = 'active', status_reason = 'Checked and in order', release_signature = pg_temp.sig('eng.asset', id::text, 'released') WHERE number = 'TP-01';
SELECT tst.ok(eng.fit_for_use(pg_temp.asset('TP-01')), 'returned to service by someone else, with a signature');

-- ---- plan, checklist, permit, hold, assignment
SELECT pg_temp.as_user('a');
INSERT INTO eng.pm_plan (asset_id, task, interval_days, next_due, checklist, planned_hours, permit_needed, created_by)
VALUES (pg_temp.asset('TP-01'), 'Quarterly service', 90, current_date, '{Guards in place,Oil level}', 4, true, core.current_user_id());
INSERT INTO eng.work_order (number, asset_id, kind, pm_plan_id, description, priority, requested_by)
SELECT 'WO-1', asset_id, 'preventive', id, task, 'normal', core.current_user_id() FROM eng.pm_plan;
SELECT tst.ok((SELECT permit_needed AND planned_hours = 4 AND due_on = current_date FROM eng.work_order WHERE number = 'WO-1')
  AND (SELECT count(*) = 2 FROM eng.work_check WHERE work_order_id = pg_temp.wo('WO-1')), 'the order takes hours, permit, due date and checklist from the plan');
SELECT tst.ok(eng.fit_for_use(pg_temp.asset('TP-01')), 'planned work that has not started does not stop use');
SELECT tst.raises($$UPDATE eng.work_order SET assigned_to = tst.v('c')::uuid WHERE number = 'WO-1'$$, 'planner''s name', 'who plans is recorded');
UPDATE eng.work_order SET assigned_to = tst.v('c')::uuid, planned_on = current_date, planned_by = core.current_user_id() WHERE number = 'WO-1';
SELECT tst.raises($$UPDATE eng.work_order SET status = 'in_progress', assigned_to = core.current_user_id() WHERE number = 'WO-1'$$, 'assigned to someone else', 'work is started by the person it is assigned to');
SELECT pg_temp.as_user('c');
SELECT tst.raises($$UPDATE eng.work_order SET status = 'in_progress' WHERE number = 'WO-1'$$, 'needs a permit', 'work that needs a permit does not start without one');
SELECT tst.raises($$INSERT INTO eng.permit (number, work_order_id, kind, hazards, precautions, valid_from, valid_to, requested_by)
  VALUES ('P-0', pg_temp.wo('WO-1'), 'isolation', 'Moving parts', 'Lock and tag', now() - interval '1 hour', now() + interval '8 hours', core.current_user_id())$$, 'check constraint', 'an isolation permit names its isolation points');
INSERT INTO eng.permit (number, work_order_id, kind, hazards, precautions, isolations, valid_from, valid_to, requested_by)
VALUES ('P-1', pg_temp.wo('WO-1'), 'isolation', 'Moving parts', 'Lock and tag', '[{"point":"Main switch","method":"Locked off","lock":"L-7"}]', now() - interval '1 hour', now() + interval '8 hours', core.current_user_id());
SELECT tst.raises($$UPDATE eng.permit SET status = 'issued', issued_by = core.current_user_id(), signature_id = pg_temp.sig('eng.permit', id::text, 'approved')$$, 'other than who asked', 'nobody issues their own permit');
SELECT pg_temp.as_user('b');
SELECT tst.raises($$UPDATE eng.permit SET status = 'issued', issued_by = core.current_user_id()$$, 'with a signature', 'a permit is issued with a signature');
UPDATE eng.permit SET status = 'issued', issued_by = core.current_user_id(), signature_id = pg_temp.sig('eng.permit', id::text, 'approved');
SELECT tst.raises($$UPDATE eng.permit SET valid_to = now() + interval '3 days'$$, 'stays as written', 'a permit is not extended');
SELECT pg_temp.as_user('c');
UPDATE eng.work_order SET on_hold = true, hold_reason = 'Waiting for the oil' WHERE number = 'WO-1';
SELECT tst.raises($$UPDATE eng.work_order SET status = 'in_progress' WHERE number = 'WO-1'$$, 'off hold', 'work on hold does not start');
UPDATE eng.work_order SET on_hold = false WHERE number = 'WO-1';
SELECT tst.raises($$UPDATE eng.work_check SET result = 'ok', done_by = core.current_user_id() WHERE seq = 1$$, 'while the work is in progress', 'the checklist waits for the work');
UPDATE eng.work_order SET status = 'in_progress' WHERE number = 'WO-1';
SELECT tst.ok(eng.blocks(pg_temp.asset('TP-01')) = '{under_maintenance}', 'an asset under maintenance is not fit for use');
SELECT tst.raises($$UPDATE eng.work_order SET permit_needed = false, planned_by = core.current_user_id() WHERE number = 'WO-1'$$, 'stays needed', 'the permit is not dropped during the work');
SELECT tst.raises($$UPDATE eng.work_order SET status = 'cancelled', cancel_reason = 'No time' WHERE number = 'WO-1'$$, 'not cancelled', 'planned work is not cancelled');
UPDATE eng.work_check SET result = 'ok', done_by = core.current_user_id() WHERE seq = 1;
SELECT tst.raises($$UPDATE eng.work_check SET result = 'not_ok', done_by = core.current_user_id() WHERE seq = 2$$, 'what was not in order', 'a finding is described');
SELECT tst.raises($$UPDATE eng.work_order SET status = 'done', performed_by = core.current_user_id(), work_done = 'Serviced as planned', gmp_impact = true WHERE number = 'WO-1'$$, 'every item', 'open checklist items stop completion');
UPDATE eng.work_check SET result = 'not_ok', remark = 'Topped up 0.2 l', done_by = core.current_user_id() WHERE seq = 2;
SELECT tst.raises($$UPDATE eng.work_order SET status = 'done', performed_by = core.current_user_id(), work_done = 'Serviced as planned', gmp_impact = true WHERE number = 'WO-1'$$, 'permit is closed', 'an open permit stops completion');
SELECT tst.raises($$UPDATE eng.permit SET status = 'closed', closed_by = core.current_user_id(), close_note = 'All clear'$$, 'other than who asked', 'nobody closes their own permit');
INSERT INTO eng.labour (work_order_id, person_id, worked_on, hours, recorded_by) VALUES (pg_temp.wo('WO-1'), core.current_user_id(), current_date, 3.5, core.current_user_id());
SELECT tst.raises($$UPDATE eng.labour SET hours = 1$$, 'stays as recorded', 'hours are not changed afterwards');
SELECT pg_temp.as_user('b');
UPDATE eng.permit SET status = 'closed', closed_by = core.current_user_id(), close_note = 'Locks removed, area clean';
SELECT pg_temp.as_user('c');
UPDATE eng.work_order SET status = 'done', performed_by = core.current_user_id(), work_done = 'Serviced as planned, upper punches replaced', gmp_impact = true WHERE number = 'WO-1';
SELECT tst.ok(eng.blocks(pg_temp.asset('TP-01')) = '{work_to_verify}', 'finished work waits for verification before use (F2)');
SELECT pg_temp.as_user('b');
UPDATE eng.work_order SET status = 'verified', verified_by = core.current_user_id(), signature_id = pg_temp.sig('eng.work_order', id::text, 'verified') WHERE number = 'WO-1';

-- ---- impact on the qualified state (F3)
SELECT tst.ok((SELECT source = 'work' AND source_ref = 'WO-1' AND blocks_use AND status = 'open' FROM eng.impact) AND eng.blocks(pg_temp.asset('TP-01')) = '{impact_to_assess}',
  'work that affects GMP is assessed before the asset is used again');
SELECT tst.raises($$UPDATE eng.impact SET status = 'closed', closed_by = core.current_user_id()$$, 'cannot go from', 'an assessment is not skipped');
SELECT tst.raises($$UPDATE eng.impact SET blocks_use = false$$, 'stays as recorded', 'the block is not switched off');
SELECT tst.raises($$UPDATE eng.impact SET status = 'assessed', assessed_by = core.current_user_id(), assessment = 'Punches are like for like', conclusion = 'recalibrate'$$, 'cannot be recalibrated', 'only a calibrated asset is recalibrated');
UPDATE eng.impact SET status = 'assessed', assessed_by = core.current_user_id(), assessment = 'New punches change the compression force', conclusion = 'requalify';
SELECT tst.raises($$UPDATE eng.impact SET status = 'closed', closed_by = core.current_user_id(), signature_id = pg_temp.sig('eng.impact', id::text, 'approved')$$, 'not the assessor', 'the assessor does not close the assessment');
SELECT pg_temp.as_user('a');
SELECT tst.raises($$UPDATE eng.impact SET status = 'closed', conclusion = 'no_effect', closed_by = core.current_user_id(), signature_id = pg_temp.sig('eng.impact', id::text, 'approved')$$, 'what was assessed', 'the conclusion does not change on closing');
UPDATE eng.impact SET status = 'closed', closed_by = core.current_user_id(), signature_id = pg_temp.sig('eng.impact', id::text, 'approved');
SELECT tst.ok(eng.blocks(pg_temp.asset('TP-01')) = '{requalification_needed}', 'after the assessment the asset waits for its requalification');
SELECT pg_temp.qualify('TP-01', 'requalification', 'Q-4', current_date + 365, 0);
SELECT tst.ok(eng.fit_for_use(pg_temp.asset('TP-01')), 'an approved requalification makes the asset fit again');
SELECT pg_temp.as_user('a');
UPDATE eng.asset SET area_id = (SELECT id FROM eng.area WHERE code = 'R2') WHERE number = 'TP-01';
SELECT tst.ok((SELECT description LIKE 'Moved from%Compression 1%Compression 2' FROM eng.impact WHERE source = 'move') AND NOT eng.fit_for_use(pg_temp.asset('TP-01')), 'moving a qualified asset is assessed');

-- ---- cancelling, changes, breakdowns (F4, F5)
SELECT tst.raises($$UPDATE eng.asset SET status = 'retired', status_reason = 'Worn out' WHERE number = 'FAN-01'; INSERT INTO eng.work_order (number, asset_id, kind, description, priority, requested_by)
  VALUES ('WO-F', pg_temp.asset('FAN-01'), 'corrective', 'Replace the plug', 'low', core.current_user_id())$$, 'retired asset gets no work', 'a retired asset gets no work');
INSERT INTO eng.work_order (number, asset_id, kind, description, priority, failed_at, requested_by)
VALUES ('WO-2', pg_temp.asset('TP-01'), 'breakdown', 'Press stopped', 'urgent', now() - interval '2 hours', core.current_user_id());
SELECT tst.raises($$UPDATE eng.work_order SET status = 'cancelled', cancel_reason = 'Reported by mistake' WHERE number = 'WO-2'$$, 'other than who reported it', 'the reporter does not cancel a breakdown of a GMP-critical asset');
UPDATE eng.work_order SET status = 'in_progress', assigned_to = core.current_user_id() WHERE number = 'WO-2';
SELECT pg_temp.as_user('b');
SELECT tst.raises($$UPDATE eng.work_order SET status = 'cancelled', cancel_reason = 'Not needed any more' WHERE number = 'WO-2'$$, 'finished and verified, not cancelled', 'started work on a GMP-critical asset is not cancelled');
SELECT tst.raises($$UPDATE eng.asset SET status = 'retired', status_reason = 'Sold to another site' WHERE number = 'TP-01'$$, 'open work|parts are retired', 'an asset with open work is not retired');
UPDATE core.tenant_module SET enabled = true WHERE module_code = 'quality';
SELECT tst.raises($$INSERT INTO eng.work_order (number, asset_id, kind, description, priority, change_ref, requested_by)
  VALUES ('WO-3', pg_temp.asset('TP-01'), 'modification', 'Fit a new feeder', 'normal', 'CC-NONE', core.current_user_id())$$, 'no change request', 'a change number is in the register');
INSERT INTO quality.change_request (number, title, description, justification, change_type, proposed_by)
  VALUES ('CC-1', 'New feeder', 'Fit a new feeder to the press', 'The old one is no longer made', 'equipment', core.current_user_id());
INSERT INTO eng.work_order (number, asset_id, kind, description, priority, change_ref, requested_by)
  VALUES ('WO-3', pg_temp.asset('TP-01'), 'modification', 'Fit a new feeder', 'normal', 'CC-1', core.current_user_id());
SELECT tst.raises($$UPDATE eng.work_order SET status = 'in_progress', assigned_to = core.current_user_id() WHERE number = 'WO-3'$$, 'not approved yet', 'a modification waits for its change to be approved');

-- ---- calibration with a registered standard (F6, F7)
SELECT pg_temp.as_user('a');
SELECT tst.raises($$INSERT INTO eng.calibration (number, asset_id, points, standard_ref, performed_by, performed_on, result, as_left_ok, deviation_ref)
  VALUES ('CAL-0', pg_temp.asset('LC-01'), '[{"nominal":10,"as_found":11,"as_left":10,"tolerance":0.1}]', 'Weights', core.current_user_id(), current_date, 'pass', true, 'DEV-NONE')$$, 'no open or closed deviation', 'a deviation number is in the register');
INSERT INTO quality.deviation (number, title, description, category, occurred_at, discovered_at, immediate_action, reported_by)
  VALUES ('DEV-1', 'Load cell out of tolerance', 'Found out of tolerance at calibration', 'equipment', now(), now(), 'Press stopped', core.current_user_id());
INSERT INTO eng.standard (number, name, measures, created_by) VALUES ('STD-1', 'Reference load cell', 'Force, 0 to 50 kN', core.current_user_id());
SELECT tst.raises($$INSERT INTO eng.calibration (number, asset_id, points, standard_ref, performed_by, performed_on, result, as_left_ok)
  VALUES ('CAL-0', pg_temp.asset('LC-01'), '[{"nominal":10,"as_found":10,"tolerance":0.1}]', 'My own', core.current_user_id(), current_date, 'pass', true)$$, 'name the reference standard', 'with a register of standards, one is named');
INSERT INTO eng.standard_certificate (standard_id, certificate_no, issued_by, traceable_to, calibrated_on, valid_until, recorded_by)
  SELECT id, 'C-1', 'National laboratory', 'SI units', current_date - 400, current_date - 35, core.current_user_id() FROM eng.standard;
SELECT tst.raises($$INSERT INTO eng.calibration (number, asset_id, points, standard_ref, performed_by, performed_on, result, as_left_ok, standard_id)
  SELECT 'CAL-0', pg_temp.asset('LC-01'), '[{"nominal":10,"as_found":10,"tolerance":0.1}]', 'STD-1', core.current_user_id(), current_date, 'pass', true, id FROM eng.standard$$, 'no valid certificate', 'an expired standard is not used');
INSERT INTO eng.standard_certificate (standard_id, certificate_no, issued_by, traceable_to, calibrated_on, valid_until, recorded_by)
  SELECT id, 'C-2', 'National laboratory', 'SI units', current_date - 30, current_date + 335, core.current_user_id() FROM eng.standard;
SELECT tst.raises($$UPDATE eng.standard_certificate SET valid_until = current_date + 900$$, 'stays as recorded', 'a certificate is not changed');
INSERT INTO eng.calibration (number, asset_id, points, standard_ref, performed_by, performed_on, result, as_left_ok, standard_id)
  SELECT 'CAL-1', pg_temp.asset('LC-01'), '[{"nominal":10,"as_found":10,"tolerance":0.1}]', 'STD-1', core.current_user_id(), current_date - 20, 'pass', true, id FROM eng.standard;
SELECT pg_temp.as_user('b');
UPDATE eng.calibration SET status = 'approved', reviewed_by = core.current_user_id(), signature_id = pg_temp.sig('eng.calibration', id::text, 'approved') WHERE number = 'CAL-1';
SELECT pg_temp.as_user('a');
INSERT INTO eng.calibration (number, asset_id, points, standard_ref, performed_by, performed_on, result, as_left_ok, standard_id, deviation_ref)
  SELECT 'CAL-2', pg_temp.asset('LC-01'), '[{"nominal":10,"as_found":11,"as_left":10,"tolerance":0.1}]', 'STD-1', core.current_user_id(), current_date, 'pass', true, id, 'DEV-1' FROM eng.standard;
SELECT tst.ok((SELECT affected_from = current_date - 20 AND NOT blocks_use FROM eng.impact WHERE source = 'calibration'), 'a failed calibration asks which results since the last good one are affected');
SELECT tst.ok('calibration_to_review' = ANY (eng.blocks(pg_temp.asset('LC-01'))), 'after a failed calibration the adjustment is reviewed before use');

-- ---- tests of a qualification
INSERT INTO eng.requirement (asset_id, ref, text, critical, created_by) VALUES (pg_temp.asset('TP-01'), 'UR-1', 'Force between 5 and 50 kN', true, core.current_user_id()),
  (pg_temp.asset('LC-01'), 'UR-1', 'Reads to 0.1 kN', true, core.current_user_id());
INSERT INTO eng.qualification (number, asset_id, stage, protocol_ref, report_ref, executed_on, outcome, summary, valid_until, author_id)
  VALUES ('Q-5', pg_temp.asset('TP-01'), 'requalification', 'QP-2', 'QR-2', current_date, 'pass', 'Requalified after the move', current_date + 365, core.current_user_id());
SELECT tst.raises($$INSERT INTO eng.qualification_test (qualification_id, requirement_id, title, criterion, result, outcome, executed_by)
  SELECT q.id, r.id, 'Force', '5 to 50 kN', '49 kN', 'pass', core.current_user_id() FROM eng.qualification q, eng.requirement r WHERE q.number = 'Q-5' AND r.asset_id = pg_temp.asset('LC-01')$$, 'one of this asset', 'a test is against a requirement of the same asset');
INSERT INTO eng.qualification_test (qualification_id, requirement_id, title, criterion, result, outcome, executed_by)
  SELECT q.id, r.id, 'Force', '5 to 50 kN', '52 kN', 'fail', core.current_user_id() FROM eng.qualification q, eng.requirement r WHERE q.number = 'Q-5' AND r.asset_id = q.asset_id;
SELECT pg_temp.as_user('b');
SELECT tst.raises($$UPDATE eng.qualification SET status = 'approved', approved_by = core.current_user_id(), signature_id = pg_temp.sig('eng.qualification', id::text, 'approved') WHERE number = 'Q-5'$$, 'names its deviation', 'a failed test without a deviation stops approval');
SELECT pg_temp.as_user('a');
UPDATE eng.qualification_test SET deviation_ref = 'DEV-1', executed_by = core.current_user_id();
SELECT pg_temp.as_user('b');
SELECT tst.raises($$UPDATE eng.qualification SET status = 'approved', approved_by = core.current_user_id(), signature_id = pg_temp.sig('eng.qualification', id::text, 'approved') WHERE number = 'Q-5'$$, 'clean pass', 'a failed test is not a clean pass');

-- ---- cleaning, waste, events, other companies, no deletion
INSERT INTO eng.cleaning_plan (asset_id, cleaning_type, every_hours, starts_at, sop_ref, hold_hours, created_by)
  VALUES (pg_temp.asset('TP-01'), 'routine', 24, now() - interval '3 days', 'SOP-CLN-1', 72, core.current_user_id());
SELECT tst.ok('cleaning_overdue' = ANY (eng.warnings(pg_temp.asset('TP-01'))), 'a missed cleaning shows');
INSERT INTO eng.cleaning (number, asset_id, cleaning_type, sop_ref, hold_hours, done_by) VALUES ('CLN-1', pg_temp.asset('TP-01'), 'routine', 'SOP-CLN-1', 72, core.current_user_id());
SELECT tst.ok(NOT 'cleaning_overdue' = ANY (eng.warnings(pg_temp.asset('TP-01'))), 'a cleaning answers the plan');
SELECT tst.raises($$DELETE FROM eng.impact$$, 'permission denied', 'an assessment is never deleted');
SELECT tst.ok((SELECT count(*) = 12 FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = 'eng' AND c.relrowsecurity AND c.relname IN
  ('area', 'standard', 'standard_certificate', 'requirement', 'qualification_test', 'impact', 'labour', 'work_check', 'permit', 'asset_part', 'cleaning_plan', 'document_link')), 'every new table is separated by company');
SELECT set_config('app.tenant_id', tst.v('t2'), false);
SELECT tst.ok((SELECT count(*) = 0 FROM eng.impact) AND (SELECT count(*) = 0 FROM eng.permit) AND (SELECT count(*) = 0 FROM eng.area), 'another company sees nothing of it');
SELECT set_config('app.tenant_id', tst.v('t'), false);
SELECT set_config('app.reason', '', false);
SELECT tst.ok((SELECT ok FROM audit.verify_chain(core.current_tenant())), 'audit chain verifies after engineering work');
RESET ROLE;

\ir report.sql
