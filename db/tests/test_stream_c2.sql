-- Methods register, stability studies, out-of-trend records and serialisation: database rules.
\set ON_ERROR_STOP 1
\pset tuples_only on
\pset format unaligned
\ir helpers.sql

SET ROLE ardva_platform;
INSERT INTO tst.var VALUES ('t', core.provision_tenant('ALPHA', 'Demo Company Alpha (test)', 'cloud', 'pharma',
  'Africa/Nairobi', true, 'admin.alpha', 'Alpha Admin', 'a@alpha.test', 'scrypt$x', 'Test Staff'));
SELECT tst.raises('SELECT * FROM stock.serial', 'permission denied', 'platform console cannot read serial numbers');
RESET ROLE;
SET ROLE ardva_app;
SELECT set_config('app.tenant_id', tst.v('t'), false);
INSERT INTO tst.var SELECT 'a', id::text FROM core.app_user WHERE username = 'admin.alpha';
SELECT set_config('app.user_id', tst.v('a'), false);
SELECT set_config('app.reason', 'Test', false);
SELECT tst.ok(core.add_module_roles('warehouse') = 9 AND core.add_module_roles('production') = 8, 'nine warehouse roles and eight production roles');
SELECT tst.ok((SELECT 'oot.assess' = ANY (permissions) AND 'method.author' = ANY (permissions) FROM core.role WHERE code = 'qc_reviewer'),
  'the QC reviewer role assesses OOT and writes methods');
INSERT INTO core.app_user (username, full_name, password_hash) VALUES ('bea.one', 'Bea', 'scrypt$a'), ('cal.one', 'Cal', 'scrypt$a');
INSERT INTO tst.var SELECT 'b', id::text FROM core.app_user WHERE username = 'bea.one';
INSERT INTO tst.var SELECT 'c', id::text FROM core.app_user WHERE username = 'cal.one';
CREATE FUNCTION pg_temp.as_user(k text) RETURNS void LANGUAGE sql AS $$ SELECT set_config('app.user_id', tst.v(k), false) $$;
CREATE FUNCTION pg_temp.sig(tbl text, rec text, meaning text) RETURNS uuid LANGUAGE sql AS $$
  INSERT INTO core.e_signature (record_table, record_id, record_version, meaning, signer_user_id, signer_username, signer_name,
    content_sha256, auth_method) VALUES (tbl, rec, (SELECT count(*) + 1 FROM core.e_signature), meaning, core.current_user_id(), '', '',
    repeat('a', 64), 'password') RETURNING id $$;

-- ---- methods register
SELECT tst.raises($$INSERT INTO lab.method (code, version, title, technique, basis, reference, review_due, author_id)
  VALUES ('HPLC-01', 1, 'Assay by HPLC', 'hplc', 'validated', 'VR-001', current_date + 700, core.current_user_id())$$,
  'method_check', 'a validated method gives its validation date');
INSERT INTO lab.method (code, version, title, technique, basis, reference, validated_on, review_due, author_id)
VALUES ('HPLC-01', 1, 'Assay by HPLC', 'hplc', 'validated', 'Validation report VR-001', current_date - 30, current_date + 700, core.current_user_id());
INSERT INTO tst.var SELECT 'm', id::text FROM lab.method;
SELECT tst.raises(format($$UPDATE lab.method SET status = 'approved', approved_by = %L, signature_id = %L$$, tst.v('a'),
  pg_temp.sig('lab.method', tst.v('m'), 'approved')), 'other than its author', 'the author does not approve their own method');
SELECT pg_temp.as_user('b');
UPDATE lab.method SET status = 'approved', approved_by = core.current_user_id(), signature_id = pg_temp.sig('lab.method', tst.v('m'), 'approved');
SELECT tst.raises($$UPDATE lab.method SET reference = 'VR-002'$$, 'new version', 'an approved method changes only by a new version');

-- ---- stability study
SELECT pg_temp.as_user('a');
INSERT INTO lab.spec (code, version, subject, tests, author_id) VALUES ('SPEC-TAB', 1, 'Tablets',
  '[{"key":"assay","name":"Assay","unit":"%","min":95,"max":105,"method":"HPLC-01"}]', core.current_user_id());
INSERT INTO tst.var SELECT 'spec', id::text FROM lab.spec;
SELECT tst.raises(format($$INSERT INTO lab.stability_study (number, product, batch_ref, spec_id, study_type, condition, start_date,
  timepoints, author_id) VALUES ('STB-0', 'Tablets', 'B-1', %L, 'long_term', '25C_60RH', '2026-01-15', '{0,3,6}', %L)$$,
  tst.v('spec'), tst.v('a')), 'specification is approved', 'a protocol uses an approved specification');
SELECT pg_temp.as_user('b');
UPDATE lab.spec SET status = 'approved', approved_by = core.current_user_id(), signature_id = pg_temp.sig('lab.spec', tst.v('spec'), 'approved');
SELECT pg_temp.as_user('a');
SELECT tst.raises(format($$INSERT INTO lab.stability_study (number, product, batch_ref, spec_id, study_type, condition, start_date,
  timepoints, author_id) VALUES ('STB-0', 'Tablets', 'B-1', %L, 'long_term', '25C_60RH', '2026-01-15', '{0,6,3}', %L)$$,
  tst.v('spec'), tst.v('a')), 'increasing months', 'time points are in increasing months');
INSERT INTO lab.stability_study (number, product, batch_ref, spec_id, study_type, condition, start_date, timepoints, oot_limits, author_id)
VALUES ('STB-1', 'Tablets', 'B-1', tst.v('spec')::uuid, 'long_term', '25C_60RH', '2026-01-31', '{0,3}', '{"assay": 2}', core.current_user_id());
INSERT INTO tst.var SELECT 'st', id::text FROM lab.stability_study;
SELECT tst.raises(format($$INSERT INTO lab.stability_pull (study_id, month, due_date) VALUES (%L, 0, current_date)$$, tst.v('st')),
  'protocol is approved', 'time points are scheduled only once the protocol is approved');
SELECT pg_temp.as_user('b');
UPDATE lab.stability_study SET status = 'active', approved_by = core.current_user_id(),
  signature_id = pg_temp.sig('lab.stability_study', tst.v('st'), 'approved');
SELECT tst.raises($$UPDATE lab.stability_study SET timepoints = '{0,3,6}'$$, 'change control', 'an approved protocol is not changed');
SELECT pg_temp.as_user('a');
INSERT INTO lab.stability_pull (study_id, month, due_date) VALUES (tst.v('st')::uuid, 0, '2000-01-01'), (tst.v('st')::uuid, 3, '2000-01-01');
SELECT tst.ok((SELECT due_date FROM lab.stability_pull WHERE month = 3) = '2026-04-30', 'the database works out each due date (month ends kept)');
SELECT tst.raises(format($$INSERT INTO lab.stability_pull (study_id, month, due_date) VALUES (%L, 9, current_date)$$, tst.v('st')),
  'in the protocol', 'only the protocol''s time points are scheduled');
INSERT INTO lab.sample (number, spec_id, source_kind, source_ref, sampled_by, sampled_at)
VALUES ('S-0', tst.v('spec')::uuid, 'stability', 'STB-1 M0', core.current_user_id(), now()),
       ('S-3', tst.v('spec')::uuid, 'stability', 'STB-1 M3', core.current_user_id(), now());
UPDATE lab.stability_pull SET sample_id = (SELECT id FROM lab.sample WHERE number = 'S-0'), pulled_by = core.current_user_id() WHERE month = 0;
SELECT tst.raises($$UPDATE lab.stability_pull SET sample_id = (SELECT id FROM lab.sample WHERE number = 'S-3'), pulled_by = core.current_user_id()
  WHERE month = 0$$, 'pulled once', 'a time point is pulled once');
UPDATE lab.stability_pull SET sample_id = (SELECT id FROM lab.sample WHERE number = 'S-3'), pulled_by = core.current_user_id() WHERE month = 3;
INSERT INTO lab.result (sample_id, test_key, value, within_spec, entered_by)
SELECT id, 'assay', CASE number WHEN 'S-0' THEN 100.4 ELSE 97.6 END, true, core.current_user_id() FROM lab.sample;

-- ---- out-of-trend
INSERT INTO lab.oot (number, source, study_id, result_id, subject, value, rule, detail)
SELECT 'OOT-1', 'stability', tst.v('st')::uuid, r.id, 'STB-1 assay', r.value, 'change_from_initial', 'Changed 2.8 from 100.4; limit 2'
  FROM lab.result r JOIN lab.sample s ON s.id = r.sample_id WHERE s.number = 'S-3';
INSERT INTO tst.var SELECT 'oot', id::text FROM lab.oot;
SELECT tst.raises($$UPDATE lab.oot SET value = 99$$, 'as it was found', 'what was found stays as found');
SELECT tst.raises($$UPDATE lab.oot SET status = 'assessed', assessed_by = core.current_user_id(), assessment = 'Degradation within the expected range',
  action = 'deviation'$$, 'name the deviation', 'an OOT that leads to a deviation names it');
UPDATE lab.oot SET status = 'assessed', assessed_by = core.current_user_id(), assessment = 'Degradation trend; watch the 6-month point',
  action = 'monitor';
SELECT tst.raises(format($$UPDATE lab.oot SET status = 'closed', closed_by = %L, signature_id = %L$$, tst.v('a'),
  pg_temp.sig('lab.oot', tst.v('oot'), 'approved')), 'not the assessor', 'the assessor does not close the OOT');
SELECT tst.raises($$UPDATE lab.stability_study SET status = 'completed', completed_by = core.current_user_id(),
  conclusion = 'Stable for three months'$$, 'results reviewed', 'a study completes only when every pull is reviewed');
SELECT pg_temp.as_user('c');
UPDATE lab.oot SET status = 'closed', closed_by = core.current_user_id(), signature_id = pg_temp.sig('lab.oot', tst.v('oot'), 'approved');
SELECT tst.ok((SELECT status FROM lab.oot) = 'closed', 'QA closes the OOT with a signature');

-- ---- serialisation
SELECT pg_temp.as_user('a');
SELECT tst.ok(stock.gtin_ok('09506000134352') AND NOT stock.gtin_ok('09506000134353'), 'the GTIN check digit is checked');
SELECT tst.raises($$INSERT INTO stock.material (code, name, kind, unit, shelf_life_months, gtin, created_by)
  VALUES ('API-X', 'Active', 'active_substance', 'kg', 24, '09506000134352', core.current_user_id())$$,
  'packs of finished product', 'only finished packs carry a GTIN');
INSERT INTO stock.material (code, name, kind, unit, shelf_life_months, gtin, created_by)
VALUES ('TAB-FP', 'Tablets 30s', 'finished', 'packs', 36, '09506000134352', core.current_user_id());
INSERT INTO stock.lot (number, material_id, supplier_lot, received_qty, received_by, expiry_date, location)
SELECT 'LOT-FP', id, 'B-1', 3, core.current_user_id(), current_date + 700, 'FG-01' FROM stock.material WHERE code = 'TAB-FP';
INSERT INTO tst.var SELECT 'fp', id::text FROM stock.lot WHERE number = 'LOT-FP';
INSERT INTO stock.movement (lot_id, kind, quantity, by_id) VALUES (tst.v('fp')::uuid, 'receipt', 3, core.current_user_id());
INSERT INTO stock.serial (lot_id, gtin, serial, created_by)
SELECT tst.v('fp')::uuid, '09506000134352', s, core.current_user_id() FROM unnest(ARRAY['AAAA1111', 'BBBB2222', 'CCCC3333']) s;
SELECT tst.raises(format($$INSERT INTO stock.serial (lot_id, gtin, serial, created_by) VALUES (%L, '09506000134352', 'DDDD4444', %L)$$,
  tst.v('fp'), tst.v('a')), 'one serial number per pack', 'a lot never has more serial numbers than packs');
SELECT tst.raises($$UPDATE stock.material SET gtin = NULL WHERE code = 'TAB-FP'$$, 'fixed once serial numbers', 'the GTIN is fixed once serials exist');
SELECT tst.raises($$UPDATE stock.serial SET status = 'decommissioned', changed_by = core.current_user_id() WHERE serial = 'CCCC3333'$$,
  'why the pack', 'decommissioning needs a reason');
UPDATE stock.serial SET status = 'decommissioned', reason = 'Damaged pack', changed_by = core.current_user_id() WHERE serial = 'CCCC3333';
SELECT pg_temp.as_user('b');
UPDATE stock.lot SET status = 'released', decided_by = core.current_user_id(), release_basis = 'Batch B-1 released',
  signature_id = pg_temp.sig('stock.lot', tst.v('fp'), 'released');
SELECT pg_temp.as_user('a');
INSERT INTO stock.dispatch (number, customer, material_id, quantity, created_by)
SELECT 'DSP-1', 'Customer One', id, 2, core.current_user_id() FROM stock.material WHERE code = 'TAB-FP';
INSERT INTO tst.var SELECT 'd', id::text FROM stock.dispatch;
INSERT INTO stock.dispatch_line (dispatch_id, lot_id, quantity) VALUES (tst.v('d')::uuid, tst.v('fp')::uuid, 2);
SELECT tst.raises($$UPDATE stock.dispatch SET status = 'shipped', shipped_by = core.current_user_id()$$, 'scanned to a serial',
  'a serialised order ships only with its serial numbers');
SELECT tst.raises($$UPDATE stock.serial SET status = 'shipped', dispatch_id = (SELECT id FROM stock.dispatch), changed_by = core.current_user_id()
  WHERE serial = 'CCCC3333'$$, 'cannot go from decommissioned', 'a decommissioned pack is never shipped');
UPDATE stock.serial SET status = 'shipped', dispatch_id = tst.v('d')::uuid, changed_by = core.current_user_id() WHERE status = 'commissioned';
UPDATE stock.dispatch SET status = 'shipped', shipped_by = core.current_user_id();
SELECT tst.ok((SELECT count(*) FROM stock.serial WHERE status = 'shipped') = 2, 'the order ships with one serial number per pack');
SELECT set_config('app.reason', '', false);
SELECT tst.ok((SELECT ok FROM audit.verify_chain(core.current_tenant())), 'audit chain verifies after stability, OOT and serial work');
RESET ROLE;

\ir report.sql
