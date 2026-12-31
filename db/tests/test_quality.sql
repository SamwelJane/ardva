-- Deviations and CAPA: database rules.
\set ON_ERROR_STOP 1
\pset tuples_only on
\pset format unaligned
\ir helpers.sql

SET ROLE ardva_platform;
INSERT INTO tst.var VALUES ('t', core.provision_tenant('ALPHA', 'Demo Company Alpha (test)', 'cloud', 'pharma',
  'Africa/Nairobi', true, 'admin.alpha', 'Alpha Admin', 'a@alpha.test', 'scrypt$x', 'Test Staff'));
SELECT tst.raises('SELECT * FROM quality.deviation', 'permission denied', 'platform console cannot read deviations');
RESET ROLE;

SET ROLE ardva_app;
SELECT set_config('app.tenant_id', tst.v('t'), false);
INSERT INTO tst.var SELECT 'qa', id::text FROM core.app_user WHERE username = 'admin.alpha';
SELECT set_config('app.user_id', tst.v('qa'), false);
SELECT set_config('app.reason', 'Test', false);
SELECT tst.ok(core.add_module_roles('quality') = 10, 'quality brings its ten standard roles');
INSERT INTO core.app_user (username, full_name, password_hash) VALUES ('op.one', 'Operator One', 'scrypt$a'),
  ('inv.one', 'Investigator One', 'scrypt$a'), ('appr.one', 'Approver One', 'scrypt$a');
INSERT INTO tst.var SELECT 'op', id::text FROM core.app_user WHERE username = 'op.one';
INSERT INTO tst.var SELECT 'inv', id::text FROM core.app_user WHERE username = 'inv.one';
INSERT INTO tst.var SELECT 'appr', id::text FROM core.app_user WHERE username = 'appr.one';

-- report
SELECT set_config('app.user_id', tst.v('op'), false);
SELECT tst.raises(format($$INSERT INTO quality.deviation (number, title, description, category, occurred_at, discovered_at,
  immediate_action, reported_by) VALUES ('DEV-1', 'Temperature high', 'Cold room at 9 C for two hours', 'equipment',
  now() - interval '3 hours', now() - interval '1 hour', 'Stock moved to cold room 2', %L)$$, tst.v('qa')),
  'own name', 'a deviation is reported in the reporter''s own name');
SELECT tst.raises($$INSERT INTO quality.deviation (number, title, description, category, occurred_at, discovered_at,
  immediate_action, reported_by) VALUES ('DEV-1', 'Temperature high', 'Cold room at 9 C for two hours', 'equipment',
  now(), now() - interval '1 hour', 'Stock moved', core.current_user_id())$$,
  'deviation_check', 'it is discovered after it happened');
INSERT INTO quality.deviation (number, title, description, category, occurred_at, discovered_at, immediate_action,
                               reported_by, batches, status, classification)
VALUES ('DEV-2027-0001', 'Cold room 1 above 8 °C', 'Cold room 1 read 9.4 °C for two hours overnight', 'equipment',
        now() - interval '10 hours', now() - interval '2 hours', 'Stock quarantined and moved to cold room 2',
        core.current_user_id(), ARRAY['B1001', 'B1002'], 'closed', 'minor');
INSERT INTO tst.var SELECT 'dev', id::text FROM quality.deviation;
SELECT tst.ok((SELECT status = 'reported' AND classification IS NULL FROM quality.deviation),
  'a new deviation always starts as reported, unclassified');
SELECT tst.raises($$UPDATE quality.deviation SET description = 'Something else entirely'$$, 'stays as it was reported',
  'what was reported cannot be rewritten');

-- triage
SELECT set_config('app.user_id', tst.v('qa'), false);
SELECT tst.raises(format($$UPDATE quality.deviation SET status = 'investigation', classification = 'major', investigator_id = %L,
  due_date = current_date + 30, triaged_by = %L$$, tst.v('inv'), tst.v('qa')), 'why the deviation',
  'classification needs its reason');
SELECT tst.raises(format($$UPDATE quality.deviation SET status = 'investigation', triaged_by = %L,
  classification_reason = 'Product may be affected'$$, tst.v('qa')), 'deviation_check', 'investigation needs a class, investigator and due date');
UPDATE quality.deviation SET status = 'investigation', classification = 'major', investigator_id = tst.v('inv')::uuid,
  due_date = current_date + 30, triaged_by = core.current_user_id(),
  classification_reason = 'Two released batches stored out of range';
SELECT tst.ok((SELECT triaged_at IS NOT NULL FROM quality.deviation), 'the triage time is recorded');
SELECT tst.raises($$UPDATE quality.deviation SET root_cause = 'QA writes the cause'$$, 'written by its investigator',
  'only the investigator writes the investigation');

-- investigation
SELECT set_config('app.user_id', tst.v('inv'), false);
UPDATE quality.deviation SET root_cause_method = 'five_whys', root_cause_category = 'equipment',
  root_cause = 'Door seal worn; door did not close fully after loading', product_impact = 'Stability data covers 2 h at 9.4 °C',
  other_batches = 'No other batches in the room', conclusion = 'No impact on quality; replace seal';
SELECT tst.raises($$UPDATE quality.deviation SET status = 'approval'$$, 'needs a CAPA',
  'a major deviation needs a CAPA or a reason');
SELECT set_config('app.user_id', tst.v('qa'), false);
SELECT tst.raises(format($$INSERT INTO quality.capa (number, source, kind, action, owner_id, due_date, effectiveness_criteria,
  effectiveness_due, created_by) VALUES ('CAPA-1', 'deviation', 'corrective', 'Replace the door seal', %L, current_date + 14,
  'No door alarms for 3 months', current_date + 104, %L)$$, tst.v('inv'), tst.v('qa')), 'capa_check',
  'a deviation CAPA names its deviation');
INSERT INTO quality.capa (number, source, deviation_id, kind, action, owner_id, due_date, effectiveness_criteria,
                          effectiveness_due, created_by, status)
VALUES ('CAPA-2027-0001', 'deviation', tst.v('dev')::uuid, 'corrective', 'Replace the door seal of cold room 1',
        tst.v('inv')::uuid, current_date + 14, 'No temperature excursion or door alarm for 3 months', current_date + 104,
        core.current_user_id(), 'effective');
INSERT INTO tst.var SELECT 'capa', id::text FROM quality.capa;
SELECT tst.ok((SELECT status FROM quality.capa) = 'open', 'a new CAPA always starts open');
SELECT set_config('app.user_id', tst.v('inv'), false);
UPDATE quality.deviation SET status = 'approval';
SELECT tst.ok((SELECT submitted_at IS NOT NULL FROM quality.deviation), 'the investigation is submitted');
SELECT tst.raises($$UPDATE quality.deviation SET conclusion = 'Changed my mind'$$, 'written by its investigator|waiting for approval',
  'a submitted investigation is locked');

-- return and approval
SELECT tst.raises($$UPDATE quality.deviation SET status = 'investigation', returned_reason = 'More'$$, 'returned by its approver',
  'the investigator cannot return their own investigation');
SELECT set_config('app.user_id', tst.v('appr'), false);
UPDATE quality.deviation SET status = 'investigation', returned_reason = 'Add the data logger print-out';
SELECT set_config('app.user_id', tst.v('inv'), false);
UPDATE quality.deviation SET status = 'approval';
SELECT set_config('app.user_id', tst.v('op'), false);
INSERT INTO core.e_signature (record_table, record_id, record_version, meaning, signer_user_id, signer_username, signer_name,
  content_sha256, auth_method) VALUES ('quality.deviation', tst.v('dev'), 1, 'approved', tst.v('op')::uuid, '', '', repeat('a', 64), 'password');
SELECT tst.raises(format($$UPDATE quality.deviation SET status = 'closed', closed_by = %L,
  signature_id = (SELECT id FROM core.e_signature WHERE signer_user_id = %L)$$, tst.v('op'), tst.v('op')),
  'neither reported nor investigated', 'the reporter cannot close their own deviation');
SELECT set_config('app.user_id', tst.v('appr'), false);
SELECT tst.raises(format($$UPDATE quality.deviation SET status = 'closed', closed_by = %L$$, tst.v('appr')), 'signature',
  'closing needs a signature');
INSERT INTO core.e_signature (record_table, record_id, record_version, meaning, signer_user_id, signer_username, signer_name,
  content_sha256, auth_method) VALUES ('quality.deviation', tst.v('dev'), 2, 'approved', tst.v('appr')::uuid, '', '', repeat('b', 64), 'password');
UPDATE quality.deviation SET status = 'closed', closed_by = core.current_user_id(),
  signature_id = (SELECT id FROM core.e_signature WHERE signer_user_id = tst.v('appr')::uuid);
SELECT tst.ok((SELECT status = 'closed' AND closed_at IS NOT NULL FROM quality.deviation), 'the deviation is closed');
SELECT tst.raises($$UPDATE quality.deviation SET title = 'Renamed after closing'$$, 'stays as it is', 'a closed deviation stays as it is');

-- CAPA life cycle (it goes on after the deviation is closed)
SELECT tst.raises($$UPDATE quality.capa SET action = 'Something easier'$$, 'cannot be changed', 'the planned action is fixed');
SELECT set_config('app.user_id', tst.v('qa'), false);
SELECT tst.raises($$UPDATE quality.capa SET status = 'implemented', implementation = 'QA did it instead'$$, 'by its owner',
  'only the owner records the CAPA as done');
SELECT set_config('app.user_id', tst.v('inv'), false);
UPDATE quality.capa SET status = 'implemented', implementation = 'Seal replaced by engineering, work order WO-118';
SELECT tst.raises(format($$UPDATE quality.capa SET status = 'effective', verified_by = %L, effectiveness_result = 'Fine by me, all good'$$,
  tst.v('inv')), 'someone other than the CAPA owner', 'the owner does not verify their own CAPA');
SELECT set_config('app.user_id', tst.v('qa'), false);
SELECT tst.raises(format($$UPDATE quality.capa SET status = 'effective', verified_by = %L, effectiveness_result = 'No alarms for 3 months'$$,
  tst.v('qa')), 'signature', 'effectiveness needs a signature');
INSERT INTO core.e_signature (record_table, record_id, record_version, meaning, signer_user_id, signer_username, signer_name,
  content_sha256, auth_method) VALUES ('quality.capa', tst.v('capa'), 2, 'verified', tst.v('qa')::uuid, '', '', repeat('c', 64), 'password');
UPDATE quality.capa SET status = 'effective', verified_by = core.current_user_id(),
  effectiveness_result = 'No excursion or door alarm from January to March',
  signature_id = (SELECT id FROM core.e_signature WHERE record_table = 'quality.capa');
SELECT tst.raises($$UPDATE quality.capa SET status = 'open'$$, 'stays as it is', 'a verified CAPA stays as it is');
SELECT tst.raises($$DELETE FROM quality.deviation$$, 'not allowed|cannot be deleted|permission denied', 'deviations are never deleted');
SELECT set_config('app.reason', '', false);
SELECT tst.ok((SELECT ok FROM audit.verify_chain(core.current_tenant())), 'audit chain verifies after quality work');
RESET ROLE;

\ir report.sql
