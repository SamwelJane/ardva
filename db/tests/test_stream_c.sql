-- Warehouse, production and QC laboratory: database rules.
\set ON_ERROR_STOP 1
\pset tuples_only on
\pset format unaligned
\ir helpers.sql

SET ROLE ardva_platform;
INSERT INTO tst.var VALUES ('t', core.provision_tenant('ALPHA', 'Demo Company Alpha (test)', 'cloud', 'pharma',
  'Africa/Nairobi', true, 'admin.alpha', 'Alpha Admin', 'a@alpha.test', 'scrypt$x', 'Test Staff'));
SELECT tst.raises('SELECT * FROM stock.lot', 'permission denied', 'platform console cannot read stock');
RESET ROLE;
SET ROLE ardva_app;
SELECT set_config('app.tenant_id', tst.v('t'), false);
INSERT INTO tst.var SELECT 'a', id::text FROM core.app_user WHERE username = 'admin.alpha';
SELECT set_config('app.user_id', tst.v('a'), false);
SELECT set_config('app.reason', 'Test', false);
SELECT tst.ok(core.add_module_roles('warehouse') = 9 AND core.add_module_roles('production') = 8, 'warehouse and production bring their roles');
INSERT INTO core.app_user (username, full_name, password_hash) VALUES ('bea.one', 'Bea', 'scrypt$a'), ('cal.one', 'Cal', 'scrypt$a');
INSERT INTO tst.var SELECT 'b', id::text FROM core.app_user WHERE username = 'bea.one';
INSERT INTO tst.var SELECT 'c', id::text FROM core.app_user WHERE username = 'cal.one';
CREATE FUNCTION pg_temp.as_user(k text) RETURNS void LANGUAGE sql AS $$ SELECT set_config('app.user_id', tst.v(k), false) $$;
CREATE FUNCTION pg_temp.sig(tbl text, rec text, meaning text) RETURNS uuid LANGUAGE sql AS $$
  INSERT INTO core.e_signature (record_table, record_id, record_version, meaning, signer_user_id, signer_username, signer_name,
    content_sha256, auth_method) VALUES (tbl, rec, (SELECT count(*) + 1 FROM core.e_signature), meaning, core.current_user_id(), '', '',
    repeat('a', 64), 'password') RETURNING id $$;

-- ---- warehouse
INSERT INTO stock.material (code, name, kind, unit, shelf_life_months, controlled, created_by) VALUES
  ('PARA-API', 'Paracetamol', 'active_substance', 'kg', 36, false, core.current_user_id()),
  ('MORPH-API', 'Morphine sulfate', 'active_substance', 'g', 24, true, core.current_user_id()),
  ('PARA-500', 'Paracetamol 500 mg tablets', 'finished', 'packs', 36, false, core.current_user_id());
INSERT INTO stock.lot (number, material_id, supplier_lot, received_qty, received_by, expiry_date, location)
SELECT 'LOT-1', id, 'S-77', 100, core.current_user_id(), current_date + 700, 'Q-01' FROM stock.material WHERE code = 'PARA-API';
INSERT INTO tst.var SELECT 'lot', id::text FROM stock.lot WHERE number = 'LOT-1';
INSERT INTO stock.movement (lot_id, kind, quantity, by_id) VALUES (tst.v('lot')::uuid, 'receipt', 100, core.current_user_id());
SELECT tst.ok(stock.balance(tst.v('lot')::uuid) = 100, 'the balance is the sum of movements');
SELECT tst.raises(format($$INSERT INTO stock.movement (lot_id, kind, quantity, by_id) VALUES (%L, 'issue', -10, %L)$$, tst.v('lot'), tst.v('a')),
  'only released lots', 'nothing is issued from quarantine');
SELECT tst.raises($$UPDATE stock.material SET unit = 'g' WHERE code = 'PARA-API'$$, 'fixed once lots exist', 'the unit is fixed once lots exist');
SELECT tst.raises(format($$UPDATE stock.lot SET status = 'released', decided_by = %L, release_basis = 'S-1 approved', signature_id = %L$$,
  tst.v('a'), pg_temp.sig('stock.lot', tst.v('lot'), 'released')), 'someone other than its receiver', 'the receiver does not release the lot');
SELECT pg_temp.as_user('b');
UPDATE stock.lot SET status = 'released', decided_by = core.current_user_id(), release_basis = 'Sample S-1 approved',
  signature_id = pg_temp.sig('stock.lot', tst.v('lot'), 'released');
INSERT INTO stock.movement (lot_id, kind, quantity, reference, by_id) VALUES (tst.v('lot')::uuid, 'issue', -40, 'B-1', core.current_user_id());
SELECT tst.raises(format($$INSERT INTO stock.movement (lot_id, kind, quantity, by_id) VALUES (%L, 'issue', -70, %L)$$, tst.v('lot'), tst.v('b')),
  'not that much', 'stock never goes below zero');
SELECT tst.raises($$UPDATE stock.movement SET quantity = -30 WHERE kind = 'issue'$$, 'never changed', 'movements are never changed');
INSERT INTO stock.stock_count (lot_id, counted_qty, system_qty, counted_by) VALUES (tst.v('lot')::uuid, 58, 0, core.current_user_id());
SELECT tst.ok((SELECT status = 'open' AND system_qty = 60 FROM stock.stock_count), 'a count takes the system quantity itself and flags a difference');
SELECT tst.raises($$UPDATE stock.stock_count SET status = 'adjusted', approved_by = core.current_user_id(), reason = 'Spillage'$$,
  'someone other than the counter', 'the counter does not approve their own difference');
-- controlled substance
INSERT INTO stock.lot (number, material_id, received_qty, received_by, expiry_date, location)
SELECT 'LOT-2', id, 50, core.current_user_id(), current_date + 300, 'CD-SAFE' FROM stock.material WHERE code = 'MORPH-API';
INSERT INTO tst.var SELECT 'cd', id::text FROM stock.lot WHERE number = 'LOT-2';
INSERT INTO stock.movement (lot_id, kind, quantity, by_id) VALUES (tst.v('cd')::uuid, 'receipt', 50, core.current_user_id());
INSERT INTO tst.var SELECT 'mv', id::text FROM stock.movement WHERE lot_id = tst.v('cd')::uuid;
SELECT tst.ok((SELECT needs_witness FROM stock.movement WHERE id = tst.v('mv')::uuid), 'a controlled substance movement waits for a witness');
SELECT tst.raises(format($$UPDATE stock.movement SET witness_id = %L, witness_signature = %L WHERE id = %L$$, tst.v('b'),
  pg_temp.sig('stock.movement', tst.v('mv'), 'witnessed'), tst.v('mv')), 'someone other than the person', 'nobody witnesses their own movement');
SELECT pg_temp.as_user('c');
UPDATE stock.movement SET witness_id = core.current_user_id(), witness_signature = pg_temp.sig('stock.movement', tst.v('mv'), 'witnessed')
 WHERE id = tst.v('mv')::uuid;
SELECT tst.ok((SELECT witnessed_at IS NOT NULL FROM stock.movement WHERE id = tst.v('mv')::uuid), 'the witness signs the movement');

-- ---- production
SELECT pg_temp.as_user('a');
INSERT INTO prod.mbr (code, version, product, batch_size, unit, steps, author_id) VALUES ('PARA-500', 1, 'Paracetamol 500 mg tablets', 100000, 'tablets',
  '[{"seq":1,"instruction":"Dispense paracetamol","kind":"material","material_code":"PARA-API","qty":50,"unit":"kg","critical":true},
    {"seq":2,"instruction":"Granulate","kind":"check"},{"seq":3,"instruction":"Tablet weight","kind":"value","unit":"mg","min":540,"max":560}]',
  core.current_user_id());
INSERT INTO tst.var SELECT 'mbr', id::text FROM prod.mbr;
SELECT tst.raises(format($$INSERT INTO prod.batch (number, mbr_id, planned_qty, created_by) VALUES ('B-0', %L, 100000, %L)$$,
  tst.v('mbr'), tst.v('a')), 'approved master record', 'no batch from an unapproved master record');
SELECT pg_temp.as_user('b');
UPDATE prod.mbr SET status = 'approved', approved_by = core.current_user_id(), signature_id = pg_temp.sig('prod.mbr', tst.v('mbr'), 'approved');
SELECT tst.raises($$UPDATE prod.mbr SET batch_size = 1$$, 'new version', 'an approved master record changes only by a new version');
SELECT pg_temp.as_user('a');
INSERT INTO prod.batch (number, mbr_id, planned_qty, created_by) VALUES ('B-1', tst.v('mbr')::uuid, 100000, core.current_user_id());
INSERT INTO tst.var SELECT 'bt', id::text FROM prod.batch;
INSERT INTO prod.batch_step (batch_id, seq, instruction, kind, unit, min_value, max_value, material_code, target_qty, critical)
SELECT tst.v('bt')::uuid, (s->>'seq')::int, s->>'instruction', s->>'kind', s->>'unit', (s->>'min')::numeric, (s->>'max')::numeric,
       s->>'material_code', (s->>'qty')::numeric, coalesce((s->>'critical')::boolean, false)
  FROM prod.mbr, jsonb_array_elements(steps) s;
SELECT tst.raises($$UPDATE prod.batch_step SET status = 'done', performed_by = core.current_user_id(), confirmed = true WHERE seq = 2$$,
  'in progress', 'no steps before the batch starts');
UPDATE prod.batch SET clearance_by = core.current_user_id(), clearance_note = 'Line empty, previous product removed, clean status label OK';
SELECT tst.raises(format($$UPDATE prod.batch SET status = 'in_progress', clearance_verified_by = %L, clearance_signature = %L$$,
  tst.v('a'), pg_temp.sig('prod.batch', tst.v('bt'), 'verified')), 'second person', 'line clearance is verified by a second person');
SELECT pg_temp.as_user('b');
UPDATE prod.batch SET status = 'in_progress', clearance_verified_by = core.current_user_id(),
  clearance_signature = pg_temp.sig('prod.batch', tst.v('bt'), 'verified');
SELECT pg_temp.as_user('a');
SELECT tst.raises($$UPDATE prod.batch_step SET status = 'done', performed_by = core.current_user_id(), confirmed = true WHERE seq = 2$$,
  'in order', 'steps are done in order');
UPDATE prod.batch_step SET status = 'done', performed_by = core.current_user_id(), value = 50.2, lot_number = 'LOT-1' WHERE seq = 1;
UPDATE prod.batch_step SET status = 'done', performed_by = core.current_user_id(), confirmed = true WHERE seq = 2;
SELECT tst.raises($$UPDATE prod.batch_step SET status = 'done', performed_by = core.current_user_id(), value = 575 WHERE seq = 3$$,
  'names its deviation', 'a value outside its limits names its deviation');
UPDATE prod.batch_step SET status = 'done', performed_by = core.current_user_id(), value = 575, deviation_ref = 'DEV-2026-0009' WHERE seq = 3;
SELECT tst.ok((SELECT NOT within_limits FROM prod.batch_step WHERE seq = 3), 'the database works out whether the value is within limits');
SELECT tst.raises($$UPDATE prod.batch SET status = 'completed', completed_by = core.current_user_id(), yield_qty = 98000$$,
  'critical step verified', 'a batch completes only when critical steps are verified');
SELECT pg_temp.as_user('b');
UPDATE prod.batch_step SET status = 'verified', verified_by = core.current_user_id(),
  signature_id = pg_temp.sig('prod.batch_step', (SELECT id::text FROM prod.batch_step WHERE seq = 1), 'verified') WHERE seq = 1;
SELECT pg_temp.as_user('a');
UPDATE prod.batch SET status = 'completed', completed_by = core.current_user_id(), yield_qty = 98000, deviations = ARRAY['DEV-2026-0009'];
SELECT pg_temp.as_user('b');
SELECT tst.raises(format($$UPDATE prod.batch SET status = 'released', released_by = %L, release_note = 'All in order',
  release_signature = %L$$, tst.v('b'), pg_temp.sig('prod.batch', tst.v('bt'), 'released')), 'took no part', 'QA who verified a step does not release');
SELECT pg_temp.as_user('c');
SELECT tst.raises(format($$UPDATE prod.batch SET status = 'released', released_by = %L, release_note = 'Record reviewed',
  release_signature = %L$$, tst.v('c'), pg_temp.sig('prod.batch', tst.v('bt'), 'released')), 'approved QC sample', 'no release without an approved QC sample');

-- ---- laboratory
SELECT pg_temp.as_user('a');
INSERT INTO lab.spec (code, version, subject, tests, author_id) VALUES ('SPEC-PARA', 1, 'Paracetamol API',
  '[{"key":"assay","name":"Assay","unit":"%","min":99,"max":101},{"key":"appearance","name":"Appearance","expected":"White powder"}]', core.current_user_id());
INSERT INTO tst.var SELECT 'spec', id::text FROM lab.spec;
SELECT pg_temp.as_user('b');
UPDATE lab.spec SET status = 'approved', approved_by = core.current_user_id(), signature_id = pg_temp.sig('lab.spec', tst.v('spec'), 'approved');
SELECT pg_temp.as_user('a');
INSERT INTO lab.sample (number, spec_id, source_kind, source_ref, sampled_by, sampled_at)
VALUES ('S-1', tst.v('spec')::uuid, 'lot', 'LOT-1', core.current_user_id(), now());
INSERT INTO tst.var SELECT 's', id::text FROM lab.sample;
INSERT INTO lab.result (sample_id, test_key, value, within_spec, entered_by) VALUES (tst.v('s')::uuid, 'assay', 97.5, true, core.current_user_id());
SELECT tst.ok((SELECT NOT within_spec FROM lab.result WHERE test_key = 'assay'), 'the database decides that 97.5% is out of specification');
INSERT INTO lab.result (sample_id, test_key, text_value, within_spec, entered_by) VALUES (tst.v('s')::uuid, 'appearance', 'White powder', true, core.current_user_id());
SELECT tst.raises($$UPDATE lab.result SET value = 99.5 WHERE test_key = 'assay'$$, 'never changed', 'a result is never changed');
INSERT INTO lab.oos (number, sample_id, result_id) SELECT 'OOS-1', sample_id, id FROM lab.result WHERE test_key = 'assay';
SELECT tst.raises($$UPDATE lab.sample SET status = 'review', submitted_by = core.current_user_id()$$, 'OOS investigations are closed first',
  'a sample with an open OOS is not submitted');
UPDATE lab.oos SET status = 'approval', investigator_id = core.current_user_id(), phase1 = 'Dilution error found in the worksheet',
  assignable_cause = true, outcome = 'invalidated', conclusion = 'Retest the original solution';
SELECT pg_temp.as_user('c');
UPDATE lab.oos SET status = 'closed', approved_by = core.current_user_id(), signature_id = pg_temp.sig('lab.oos', (SELECT id::text FROM lab.oos), 'approved');
UPDATE lab.result SET status = 'invalidated', invalidated_reason = 'OOS-1: dilution error' WHERE test_key = 'assay';
SELECT pg_temp.as_user('a');
INSERT INTO lab.result (sample_id, test_key, value, within_spec, entered_by) VALUES (tst.v('s')::uuid, 'assay', 99.8, true, core.current_user_id());
UPDATE lab.sample SET status = 'review', submitted_by = core.current_user_id();
SELECT tst.raises(format($$UPDATE lab.sample SET status = 'approved', reviewed_by = %L, signature_id = %L$$, tst.v('a'),
  pg_temp.sig('lab.sample', tst.v('s'), 'reviewed')), 'entered none', 'the analyst does not review their own results');
SELECT pg_temp.as_user('b');
UPDATE lab.sample SET status = 'approved', reviewed_by = core.current_user_id(), signature_id = pg_temp.sig('lab.sample', tst.v('s'), 'reviewed');
SELECT tst.ok((SELECT status FROM lab.sample) = 'approved', 'the sample is approved after the invalidated result was retested');
-- the batch is released on its own approved sample
SELECT pg_temp.as_user('a');
INSERT INTO lab.sample (number, spec_id, source_kind, source_ref, sampled_by, sampled_at)
VALUES ('S-2', tst.v('spec')::uuid, 'batch', 'B-1', core.current_user_id(), now());
INSERT INTO tst.var SELECT 's2', id::text FROM lab.sample WHERE number = 'S-2';
INSERT INTO lab.result (sample_id, test_key, value, within_spec, entered_by) VALUES (tst.v('s2')::uuid, 'assay', 99.9, true, core.current_user_id());
INSERT INTO lab.result (sample_id, test_key, text_value, within_spec, entered_by) VALUES (tst.v('s2')::uuid, 'appearance', 'White powder', true, core.current_user_id());
UPDATE lab.sample SET status = 'review', submitted_by = core.current_user_id() WHERE number = 'S-2';
SELECT pg_temp.as_user('b');
UPDATE lab.sample SET status = 'approved', reviewed_by = core.current_user_id(), signature_id = pg_temp.sig('lab.sample', tst.v('s2'), 'reviewed') WHERE number = 'S-2';
SELECT pg_temp.as_user('c');
UPDATE prod.batch SET status = 'released', released_by = core.current_user_id(), release_note = 'Record reviewed; DEV-2026-0009 closed; QC approved',
  release_signature = pg_temp.sig('prod.batch', tst.v('bt'), 'released');
SELECT tst.ok((SELECT status FROM prod.batch) = 'released', 'the batch is released');
SELECT set_config('app.reason', '', false);
SELECT tst.ok((SELECT ok FROM audit.verify_chain(core.current_tenant())), 'audit chain verifies after warehouse, production and lab work');
RESET ROLE;

\ir report.sql
