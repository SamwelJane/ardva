-- 0034: orders, planning, hold, equipment, weighing, in-process readings, corrections, reconciliation, yield limits, release;
-- sample receipt, assignment, calculations, replicates, rounding, reagents, corrections of results, retention.
\set ON_ERROR_STOP 1
\pset tuples_only on
\pset format unaligned
\ir helpers.sql

SET ROLE ardva_platform;
INSERT INTO tst.var VALUES ('t', core.provision_tenant('ALPHA', 'Demo Company Alpha (test)', 'cloud', 'pharma',
  'Africa/Nairobi', true, 'admin.alpha', 'Alpha Admin', 'a@alpha.test', 'scrypt$x', 'Test Staff'));
SELECT tst.raises('SELECT * FROM lab.reagent', 'permission denied', 'platform console cannot read the laboratory');
RESET ROLE;
SET ROLE ardva_app;
SELECT set_config('app.tenant_id', tst.v('t'), false);
INSERT INTO tst.var SELECT 'a', id::text FROM core.app_user WHERE username = 'admin.alpha';
SELECT set_config('app.user_id', tst.v('a'), false);
SELECT set_config('app.reason', 'Test', false);
CREATE FUNCTION pg_temp.as_user(k text) RETURNS void LANGUAGE sql AS $$ SELECT set_config('app.user_id', tst.v(k), false) $$;
CREATE FUNCTION pg_temp.sig(tbl text, rec text, meaning text) RETURNS uuid LANGUAGE sql AS $$
  INSERT INTO core.e_signature (record_table, record_id, record_version, meaning, signer_user_id, signer_username, signer_name,
    content_sha256, auth_method) VALUES (tbl, rec, (SELECT count(*) + 1 FROM core.e_signature), meaning, core.current_user_id(), '', '',
    repeat('a', 64), 'password') RETURNING id $$;
SELECT tst.ok(core.add_module_roles('production') = 8, 'eight production roles');
INSERT INTO core.app_user (username, full_name, password_hash) VALUES ('bea.one', 'Bea', 'scrypt$a'), ('cal.one', 'Cal', 'scrypt$a'), ('dan.one', 'Dan', 'scrypt$a');
INSERT INTO tst.var SELECT 'b', id::text FROM core.app_user WHERE username = 'bea.one';
INSERT INTO tst.var SELECT 'c', id::text FROM core.app_user WHERE username = 'cal.one';
INSERT INTO tst.var SELECT 'd', id::text FROM core.app_user WHERE username = 'dan.one';
UPDATE core.tenant_module SET enabled = true WHERE module_code IN ('engineering', 'production');
INSERT INTO prod.setting DEFAULT VALUES;

-- equipment of the engineering register: one usable, one out of service
INSERT INTO eng.asset (number, name, kind, location, gmp_critical, created_by) VALUES
  ('LINE-1', 'Tablet line 1', 'equipment', 'Hall A', false, core.current_user_id()), ('BAL-1', 'Balance', 'instrument', 'Dispensary', false, core.current_user_id()),
  ('MIX-9', 'Old mixer', 'equipment', 'Hall A', false, core.current_user_id());
UPDATE eng.asset SET status = 'out_of_service', status_reason = 'Bearing worn' WHERE number = 'MIX-9';
INSERT INTO tst.var SELECT number, id::text FROM eng.asset;

-- ---- master record, order, batch
INSERT INTO prod.mbr (code, version, product, batch_size, unit, steps, author_id, yield_min_pct, yield_max_pct, spec_code, reconcile) VALUES
  ('TAB', 1, 'Tablet', 1000, 'units', '[{"seq":1}]', core.current_user_id(), 95, 101, 'SP-TAB', '[{"item":"Foil","unit":"kg","limit_pct":2}]');
INSERT INTO tst.var SELECT 'mbr', id::text FROM prod.mbr;
SELECT tst.raises(format($$INSERT INTO prod.production_order (number, mbr_code, product, quantity, unit, due_on, created_by) VALUES ('MO-0', 'TAB', 'Tablet', 1000, 'units', current_date, %L)$$, tst.v('a')),
  'approved master record', 'no order for an unapproved master record');
SELECT pg_temp.as_user('b');
UPDATE prod.mbr SET status = 'approved', approved_by = core.current_user_id(), signature_id = pg_temp.sig('prod.mbr', tst.v('mbr'), 'approved');
SELECT tst.raises($$UPDATE prod.mbr SET yield_min_pct = 10$$, 'new version', 'yield limits of an approved record change only by a new version');
SELECT pg_temp.as_user('a');
INSERT INTO prod.production_order (number, mbr_code, product, quantity, unit, due_on, created_by) VALUES ('MO-1', 'TAB', 'Tablet', 1000, 'units', current_date + 20, core.current_user_id());
INSERT INTO tst.var SELECT 'mo', id::text FROM prod.production_order;
SELECT tst.raises(format($$INSERT INTO prod.batch (number, mbr_id, planned_qty, created_by, order_id) VALUES ('B-0', %L, 1000, %L, %L)$$, tst.v('mbr'), tst.v('a'), tst.v('mo')), 'approved order', 'no batch on an unapproved order');
SELECT tst.raises(format($$UPDATE prod.production_order SET status = 'approved', approved_by = %L$$, tst.v('a')), 'other than its author', 'the author does not approve their order');
SELECT pg_temp.as_user('b');
UPDATE prod.production_order SET status = 'approved', approved_by = core.current_user_id();
SELECT pg_temp.as_user('a');
INSERT INTO prod.batch (number, mbr_id, planned_qty, created_by, order_id, planned_start, planned_end, line_id)
VALUES ('B-1', tst.v('mbr')::uuid, 1000, core.current_user_id(), tst.v('mo')::uuid, current_date, current_date + 2, tst.v('LINE-1')::uuid);
INSERT INTO tst.var SELECT 'bt', id::text FROM prod.batch;
SELECT tst.raises($$UPDATE prod.batch SET planned_start = current_date + 1, planned_end = current_date + 3$$, 'why the plan changes', 'a batch is moved with a reason');
UPDATE prod.batch SET planned_start = current_date + 1, planned_end = current_date + 3, plan_reason = 'Late granulate';
SELECT tst.ok((SELECT first_start = current_date AND first_end = current_date + 2 AND moved = 1 FROM prod.batch), 'the first plan is kept when a batch is moved');
SELECT tst.raises(format($$UPDATE prod.production_order SET status = 'cancelled', note = 'Not needed' WHERE id = %L$$, tst.v('mo')), 'closed, not cancelled', 'an order with batches is not cancelled');
INSERT INTO prod.batch_step (batch_id, seq, instruction, kind, unit, min_value, max_value, critical, material_code, target_qty, equipment, readings) VALUES
  (tst.v('bt')::uuid, 1, 'Dispense', 'material', 'kg', 9.9, 10.1, false, 'API', 10, NULL, NULL), (tst.v('bt')::uuid, 2, 'Mix', 'value', 'min', 9, 11, false, NULL, NULL, 'Mixer', NULL),
  (tst.v('bt')::uuid, 3, 'Tablet weight', 'value', 'mg', 95, 105, false, NULL, NULL, NULL, 2);
INSERT INTO tst.var SELECT 'st' || seq, id::text FROM prod.batch_step;
UPDATE prod.batch SET clearance_by = core.current_user_id(), clearance_note = 'Line empty and clean';
SELECT pg_temp.as_user('b');
UPDATE prod.batch SET status = 'in_progress', clearance_verified_by = core.current_user_id(), clearance_signature = pg_temp.sig('prod.batch', tst.v('bt'), 'verified');

-- hold
UPDATE prod.batch SET hold_reason = 'Temperature alarm in the hall', held_by = core.current_user_id();
SELECT pg_temp.as_user('a');
SELECT tst.raises(format($$INSERT INTO prod.dispensing (batch_id, step_id, lot_number, quantity, by_id) VALUES (%L, %L, 'L1', 5, %L)$$, tst.v('bt'), tst.v('st1'), tst.v('a')), 'on hold', 'nothing is recorded on a held batch');
UPDATE prod.batch SET hold_reason = NULL;
SELECT tst.ok((SELECT held_by IS NULL FROM prod.batch), 'a second person lifts the hold');

-- weighing: two lots, the net weight worked out here
SELECT tst.raises(format($$INSERT INTO prod.dispensing (batch_id, step_id, lot_number, quantity, by_id) VALUES (%L, %L, 'L1', 5, %L)$$, tst.v('bt'), tst.v('st2'), tst.v('a')), 'in order', 'only the step whose turn it is');
INSERT INTO prod.dispensing (batch_id, step_id, lot_number, gross, tare, quantity, asset_id, by_id) VALUES (tst.v('bt')::uuid, tst.v('st1')::uuid, 'L1', 6.5, 0.5, 99, tst.v('BAL-1')::uuid, core.current_user_id());
INSERT INTO prod.dispensing (batch_id, step_id, lot_number, quantity, by_id) VALUES (tst.v('bt')::uuid, tst.v('st1')::uuid, 'L2', 4.5, core.current_user_id());
SELECT tst.raises(format($$UPDATE prod.batch_step SET status = 'done', performed_by = %L WHERE seq = 1$$, tst.v('a')), 'names its deviation', '10.5 kg against 9.9 to 10.1 needs a deviation');
UPDATE prod.batch_step SET status = 'done', performed_by = core.current_user_id(), deviation_ref = 'DEV-1' WHERE seq = 1;
SELECT tst.ok((SELECT value = 10.5 AND lot_number = 'L1, L2' AND NOT within_limits FROM prod.batch_step WHERE seq = 1), 'the step takes the sum and the lots of its weighings');
SELECT tst.raises($$UPDATE prod.dispensing SET quantity = 1$$, 'stays as recorded', 'a weighing is never changed');

-- equipment
SELECT tst.raises(format($$UPDATE prod.batch_step SET status = 'done', performed_by = %L, value = 10 WHERE seq = 2$$, tst.v('a')), 'name the equipment', 'the equipment the master record asks for is named');
SELECT tst.raises(format($$UPDATE prod.batch_step SET status = 'done', performed_by = %L, value = 10, asset_id = %L WHERE seq = 2$$, tst.v('a'), tst.v('MIX-9')), 'not fit for use', 'equipment out of service is refused');
UPDATE prod.batch_step SET status = 'done', performed_by = core.current_user_id(), value = 10, asset_id = tst.v('LINE-1')::uuid WHERE seq = 2;

-- in-process readings
INSERT INTO prod.ipc_reading (batch_id, step_id, seq, units, mean, within_limits, by_id) VALUES (tst.v('bt')::uuid, tst.v('st3')::uuid, 9, '{100,102,101}', 0, false, core.current_user_id());
SELECT tst.ok((SELECT seq = 1 AND mean = 101 AND within_limits FROM prod.ipc_reading), 'the mean and the verdict of a reading are worked out by the database');
SELECT tst.raises(format($$UPDATE prod.batch_step SET status = 'done', performed_by = %L WHERE seq = 3$$, tst.v('a')), '1 of 2 readings', 'the step waits for its readings');
SELECT tst.raises(format($$INSERT INTO prod.ipc_reading (batch_id, step_id, seq, units, mean, within_limits, by_id) VALUES (%L, %L, 1, '{110}', 0, true, %L)$$, tst.v('bt'), tst.v('st3'), tst.v('a')), 'says what was done', 'a reading outside its limits needs its action');
INSERT INTO prod.ipc_reading (batch_id, step_id, seq, units, mean, within_limits, action, by_id) VALUES (tst.v('bt')::uuid, tst.v('st3')::uuid, 1, '{107}', 0, true, 'Fill depth reduced', core.current_user_id());
SELECT tst.raises(format($$UPDATE prod.batch_step SET status = 'done', performed_by = %L WHERE seq = 3$$, tst.v('a')), 'names its deviation', 'one reading outside the limits needs a deviation although the mean is within');
UPDATE prod.batch_step SET status = 'done', performed_by = core.current_user_id(), deviation_ref = 'DEV-2' WHERE seq = 3;
SELECT tst.ok((SELECT value = 104 AND NOT within_limits FROM prod.batch_step WHERE seq = 3), 'the step takes the mean of its readings');

-- corrections of a recorded value
SELECT tst.raises($$UPDATE prod.batch_step SET value = 9.5 WHERE seq = 2$$, 'approved correction', 'a recorded value does not change on its own');
INSERT INTO prod.step_correction (batch_id, step_id, old_value, new_value, reason, requested_by) VALUES (tst.v('bt')::uuid, tst.v('st2')::uuid, 0, 10.5, 'Digits read wrongly', core.current_user_id());
INSERT INTO tst.var SELECT 'cor', id::text FROM prod.step_correction;
SELECT tst.raises(format($$INSERT INTO prod.step_correction (batch_id, step_id, old_value, new_value, reason, requested_by) VALUES (%L, %L, 0, 9, 'Weighed again', %L)$$, tst.v('bt'), tst.v('st1'), tst.v('a')), 'report a deviation', 'a dispensed quantity is not corrected this way');
SELECT tst.raises(format($$UPDATE prod.step_correction SET status = 'approved', decided_by = %L, signature_id = %L$$, tst.v('a'), pg_temp.sig('prod.step_correction', tst.v('cor'), 'verified')), 'someone other', 'nobody approves their own correction');
SELECT pg_temp.as_user('b');
UPDATE prod.step_correction SET status = 'approved', decided_by = core.current_user_id(), signature_id = pg_temp.sig('prod.step_correction', tst.v('cor'), 'verified');
SELECT tst.ok((SELECT value = 10.5 FROM prod.batch_step WHERE seq = 2) AND (SELECT old_value = 10 FROM prod.step_correction), 'the corrected value is in the step and the original in the correction');

-- reconciliation and yield
SELECT pg_temp.as_user('a');
SELECT tst.raises(format($$UPDATE prod.batch SET status = 'completed', completed_by = %L, yield_qty = 980$$, tst.v('a')), 'reconciled and verified', 'a batch completes only when its items are reconciled');
SELECT tst.raises(format($$INSERT INTO prod.reconciliation (batch_id, item, unit, issued, used, recorded_by) VALUES (%L, 'foil', 'kg', 100, 90, %L)$$, tst.v('bt'), tst.v('a')), 'names its deviation', 'a difference above the limit needs a deviation');
INSERT INTO prod.reconciliation (batch_id, item, unit, issued, used, returned, destroyed, recorded_by) VALUES (tst.v('bt')::uuid, 'foil', 'kg', 100, 90, 5, 4, core.current_user_id());
INSERT INTO tst.var SELECT 'rec', id::text FROM prod.reconciliation;
SELECT tst.ok((SELECT difference = 1 AND difference_pct = 1 AND limit_pct = 2 AND item = 'Foil' FROM prod.reconciliation), 'the difference and its limit are worked out by the database');
SELECT pg_temp.as_user('b');
UPDATE prod.reconciliation SET status = 'verified', verified_by = core.current_user_id(), signature_id = pg_temp.sig('prod.reconciliation', tst.v('rec'), 'verified');
SELECT pg_temp.as_user('a');
SELECT tst.raises(format($$UPDATE prod.batch SET status = 'completed', completed_by = %L, yield_qty = 900$$, tst.v('a')), 'yield outside its limits', '90 % against 95 to 101 % needs a deviation');
UPDATE prod.batch SET status = 'completed', completed_by = core.current_user_id(), yield_qty = 980, deviations = ARRAY['DEV-1', 'DEV-2'];
SELECT tst.ok((SELECT yield_pct = 98 FROM prod.batch), 'the yield in percent is worked out from the planned quantity');
SELECT tst.raises($$UPDATE prod.batch SET yield_qty = 990$$, 'stay as recorded', 'the yield of a completed batch stays');

-- ---- laboratory
INSERT INTO lab.spec (code, version, subject, tests, author_id) SELECT c, 1, 'Tablet', '[{"key":"assay","name":"Assay","min":95,"max":105,"calc":"external_standard","decimals":1},
  {"key":"diss","name":"Dissolution","min":80,"replicates":3,"max_rsd":10},{"key":"look","name":"Appearance","expected":"white"},{"key":"lod","name":"Loss on drying","max":2,"decimals":1}]', core.current_user_id() FROM unnest(ARRAY['SP-TAB', 'SP-OTHER']) c;
INSERT INTO tst.var SELECT code, id::text FROM lab.spec;
SELECT pg_temp.as_user('b');
UPDATE lab.spec SET status = 'approved', approved_by = core.current_user_id(), signature_id = pg_temp.sig('lab.spec', id::text, 'approved');
UPDATE prod.setting SET require_sample_receipt = true, require_production_review = true;
SELECT pg_temp.as_user('a');
INSERT INTO lab.sample (number, spec_id, source_kind, source_ref, sampled_by, sampled_at) VALUES ('S-1', tst.v('SP-TAB')::uuid, 'batch', 'B-1', core.current_user_id(), now());
INSERT INTO tst.var SELECT 's', id::text FROM lab.sample;
SELECT tst.raises(format($$INSERT INTO lab.result (sample_id, test_key, text_value, within_spec, entered_by) VALUES (%L, 'look', 'white', true, %L)$$, tst.v('s'), tst.v('a')), 'receives the sample first', 'with the switch on, a sample is received before it is tested');
UPDATE lab.sample SET received_by = core.current_user_id(), receipt_note = 'Sealed, 50 units', storage = 'Fridge 2';
INSERT INTO lab.assignment (sample_id, test_key, assigned_to, assigned_by) VALUES (tst.v('s')::uuid, 'look', tst.v('b')::uuid, core.current_user_id());
SELECT tst.raises(format($$INSERT INTO lab.result (sample_id, test_key, text_value, within_spec, entered_by) VALUES (%L, 'look', 'white', true, %L)$$, tst.v('s'), tst.v('a')), 'assigned to someone else', 'a test is done by the analyst it is assigned to');
UPDATE lab.assignment SET active = false;
INSERT INTO lab.result (sample_id, test_key, text_value, within_spec, entered_by) VALUES (tst.v('s')::uuid, 'look', 'White', true, core.current_user_id());
SELECT tst.raises(format($$INSERT INTO lab.result (sample_id, test_key, value, within_spec, entered_by) VALUES (%L, 'assay', 100, true, %L)$$, tst.v('s'), tst.v('a')), 'needs sample area', 'a calculated test is not typed in');
INSERT INTO lab.result (sample_id, test_key, value, inputs, within_spec, entered_by) VALUES (tst.v('s')::uuid, 'assay', 50,
  '{"sample_area":994.6,"standard_area":1000,"standard_conc":0.5,"sample_conc":0.5,"potency":99.8}', true, core.current_user_id());
SELECT tst.ok((SELECT value = 99.3 AND raw_value = 99.26108 AND within_spec FROM lab.result WHERE test_key = 'assay'), 'assay: 994.6/1000 x 0.5/0.5 x 99.8 = 99.26108, reported as 99.3');
SELECT tst.raises(format($$INSERT INTO lab.result (sample_id, test_key, replicates, within_spec, entered_by) VALUES (%L, 'diss', '{90,91}', true, %L)$$, tst.v('s'), tst.v('a')), 'needs 3 replicates', 'the number of replicates is that of the specification');
INSERT INTO lab.result (sample_id, test_key, replicates, within_spec, entered_by) VALUES (tst.v('s')::uuid, 'diss', '{90,92,94}', true, core.current_user_id());
SELECT tst.ok((SELECT value = 92 AND rsd = 2.174 FROM lab.result WHERE test_key = 'diss'), 'mean 92, relative standard deviation 2.174 %');
INSERT INTO lab.result (sample_id, test_key, value, within_spec, entered_by) VALUES (tst.v('s')::uuid, 'lod', 1.54, true, core.current_user_id());
SELECT tst.ok((SELECT value = 1.5 AND raw_value = 1.54 FROM lab.result WHERE test_key = 'lod'), 'a typed result is rounded to the decimals of the specification and the entry kept');
SELECT tst.ok(lab.calculate('titration', '{"sample_volume":20.5,"blank_volume":0.5,"factor":1.01,"mg_per_ml":10,"sample_mg":200}') = 101, 'titration: 20 ml x 1.01 x 10 mg/ml / 200 mg = 101 %');
SELECT tst.ok(lab.calculate('loss_on_drying', '{"before":30,"after":29.8,"tare":20}') = 2, 'loss on drying: 0.2 g of 10 g = 2 %');
SELECT tst.raises($$SELECT lab.calculate('titration', '{"sample_volume":20,"blank_volume":0,"factor":1,"mg_per_ml":10,"sample_mg":0}')$$, 'check each one', 'a sample mass of zero is refused');

-- a transcription error
INSERT INTO lab.result_correction (sample_id, result_id, new_value, reason, requested_by) SELECT sample_id, id, 1.74, 'Digits swapped on entry', core.current_user_id() FROM lab.result WHERE test_key = 'lod';
INSERT INTO tst.var SELECT 'rc', id::text FROM lab.result_correction;
SELECT tst.raises($$UPDATE lab.sample SET status = 'review', submitted_by = core.current_user_id()$$, 'correction is decided', 'a sample waits for its corrections');
SELECT tst.raises(format($$UPDATE lab.result_correction SET status = 'approved', decided_by = %L, signature_id = %L$$, tst.v('a'), pg_temp.sig('lab.result_correction', tst.v('rc'), 'reviewed')), 'other than the analyst', 'the analyst does not approve their own correction');
SELECT pg_temp.as_user('b');
UPDATE lab.result_correction SET status = 'approved', decided_by = core.current_user_id(), signature_id = pg_temp.sig('lab.result_correction', tst.v('rc'), 'reviewed');
UPDATE lab.result SET status = 'invalidated', invalidated_reason = 'Corrected: digits swapped on entry' WHERE test_key = 'lod';
INSERT INTO tst.var SELECT 'old', id::text FROM lab.result WHERE test_key = 'lod';
SELECT tst.raises(format($$INSERT INTO lab.result (sample_id, test_key, value, within_spec, entered_by, corrects) VALUES (%L, 'lod', 1.1, true, %L, %L)$$, tst.v('s'), tst.v('a'), tst.v('old')), 'the one that was approved', 'only the approved value replaces the original');
INSERT INTO lab.result (sample_id, test_key, value, within_spec, entered_by, corrects) VALUES (tst.v('s')::uuid, 'lod', 1.74, true, tst.v('a')::uuid, tst.v('old')::uuid);
SELECT tst.ok((SELECT count(*) = 2 AND count(*) FILTER (WHERE status = 'valid' AND value = 1.7) = 1 FROM lab.result WHERE test_key = 'lod'), 'both the original and the corrected result are kept');

-- reagents
SELECT pg_temp.as_user('a');
INSERT INTO lab.reagent (number, name, kind, source, received_on, expiry_date, open_days, strength, strength_unit, registered_by) VALUES
  ('LR-1', 'Paracetamol RS', 'reference_standard', 'EDQM', current_date - 40, current_date + 300, 30, 99.8, '%', core.current_user_id());
INSERT INTO tst.var SELECT 'lr', id::text FROM lab.reagent;
SELECT tst.raises(format($$INSERT INTO lab.result_reagent (result_id, reagent_id) SELECT id, %L FROM lab.result WHERE test_key = 'assay'$$, tst.v('lr')), 'approved reagent', 'a standard is not used before it is approved');
SELECT pg_temp.as_user('b');
UPDATE lab.reagent SET status = 'approved', approved_by = core.current_user_id(), signature_id = pg_temp.sig('lab.reagent', tst.v('lr'), 'approved');
SELECT pg_temp.as_user('a');
INSERT INTO lab.result_reagent (result_id, reagent_id) SELECT id, tst.v('lr')::uuid FROM lab.result WHERE test_key = 'assay';
UPDATE lab.reagent SET opened_on = current_date - 31;
SELECT tst.ok((SELECT use_by = current_date - 1 FROM lab.reagent) AND NOT lab.reagent_ok(tst.v('lr')::uuid), 'once opened it keeps 30 days, not until its expiry date');
SELECT tst.raises($$UPDATE lab.reagent SET strength = 100$$, 'register it again', 'the strength of a registered standard stays');
SELECT tst.raises(format($$INSERT INTO lab.result_reagent (result_id, reagent_id) SELECT id, %L FROM lab.result WHERE test_key = 'diss'$$, tst.v('lr')), 'within its dates', 'a standard past its use-by date is refused');

-- ---- release waits for every sample, investigation and review
INSERT INTO lab.sample (number, spec_id, source_kind, source_ref, sampled_by, sampled_at) VALUES ('S-2', tst.v('SP-OTHER')::uuid, 'batch', 'B-1', core.current_user_id(), now());
UPDATE lab.sample SET status = 'review', submitted_by = core.current_user_id() WHERE number = 'S-1';
SELECT pg_temp.as_user('b');
UPDATE lab.sample SET status = 'approved', reviewed_by = core.current_user_id(), signature_id = pg_temp.sig('lab.sample', tst.v('s'), 'reviewed') WHERE number = 'S-1';
SELECT pg_temp.as_user('d');
SELECT tst.raises(format($$UPDATE prod.batch SET status = 'released', released_by = %L, release_note = 'In order', release_signature = %L$$, tst.v('d'), pg_temp.sig('prod.batch', tst.v('bt'), 'released')), 'reviews the batch record', 'with the switch on, production reviews first');
SELECT pg_temp.as_user('c');
UPDATE prod.batch SET reviewed_by = core.current_user_id(), review_note = 'Complete', review_signature = pg_temp.sig('prod.batch', tst.v('bt'), 'reviewed');
SELECT tst.raises(format($$UPDATE prod.batch SET status = 'released', released_by = %L, release_note = 'In order', release_signature = %L$$, tst.v('c'), pg_temp.sig('prod.batch', tst.v('bt'), 'released')), 'not its production reviewer', 'the production reviewer does not certify');
SELECT pg_temp.as_user('d');
SELECT tst.raises(format($$UPDATE prod.batch SET status = 'released', released_by = %L, release_note = 'In order', release_signature = %L$$, tst.v('d'), pg_temp.sig('prod.batch', tst.v('bt'), 'released')), 'every QC sample', 'a sample still in testing stops the release');
SELECT pg_temp.as_user('a');
SELECT tst.raises($$UPDATE lab.sample SET disposed_by = core.current_user_id(), disposal_note = 'Waste' WHERE number = 'S-1'$$, 'until the batch is decided', 'a sample is kept while its batch waits');
UPDATE lab.sample SET received_by = core.current_user_id() WHERE number = 'S-2';
INSERT INTO lab.result (sample_id, test_key, inputs, within_spec, entered_by) SELECT id, 'assay', '{"sample_area":800,"standard_area":1000,"standard_conc":1,"sample_conc":1,"potency":100}', true, core.current_user_id() FROM lab.sample WHERE number = 'S-2';
SELECT tst.ok((SELECT NOT within_spec FROM lab.result WHERE value = 80), 'the database finds 80.0 % out of specification');
SELECT tst.raises(format($$INSERT INTO lab.result_correction (sample_id, result_id, new_value, reason, requested_by) SELECT sample_id, id, 99, 'Typing error', %L FROM lab.result WHERE value = 80$$, tst.v('a')), 'only by its OOS', 'a result out of specification is never corrected away');
SELECT set_config('app.reason', '', false);
SELECT tst.ok((SELECT ok FROM audit.verify_chain(core.current_tenant())), 'the audit chain verifies');
RESET ROLE;

\ir report.sql
