-- Qualifications, visitors and training effectiveness database rules.
\set ON_ERROR_STOP 1
\pset tuples_only on
\pset format unaligned
\ir helpers.sql

SELECT tst.ok((SELECT count(*) FROM platform.logbook_library l, jsonb_array_elements(l.columns) c
  WHERE c ->> 'type' = 'calc') = 2, 'the library has its two calculated columns');

SET ROLE ardva_platform;
INSERT INTO tst.var VALUES ('t', core.provision_tenant('ALPHA', 'Demo Company Alpha (test)', 'cloud', 'pharma',
  'Africa/Nairobi', true, 'admin.alpha', 'Alpha Admin', 'a@alpha.test', 'scrypt$x', 'Test Staff'));
SELECT tst.raises('SELECT * FROM training.visit', 'permission denied', 'platform console cannot read the visitor log');
RESET ROLE;

SET ROLE ardva_app;
SELECT set_config('app.tenant_id', tst.v('t'), false);
INSERT INTO tst.var SELECT 'admin', id::text FROM core.app_user WHERE username = 'admin.alpha';
SELECT set_config('app.user_id', tst.v('admin'), false);
SELECT tst.ok(core.add_module_roles('training') = 8, 'training now brings eight standard roles');
INSERT INTO core.app_user (username, full_name, password_hash) VALUES ('operator.one', 'Operator One', 'scrypt$a');
INSERT INTO tst.var SELECT 'op', id::text FROM core.app_user WHERE username = 'operator.one';
SELECT set_config('app.reason', 'Test', false);

-- qualifications
INSERT INTO training.qualification_type (code, name, valid_months) VALUES ('GOWN-B', 'Grade B gowning', 12);
INSERT INTO tst.var SELECT 'qt', id::text FROM training.qualification_type;
INSERT INTO core.e_signature (record_table, record_id, record_version, meaning, signer_user_id, signer_username, signer_name,
  content_sha256, auth_method) VALUES ('training.qualification', 'new', 1, 'qualified', tst.v('admin')::uuid, '', '', repeat('a', 64), 'password');
INSERT INTO tst.var SELECT 'qs', id::text FROM core.e_signature WHERE meaning = 'qualified';
SELECT tst.raises(format($$INSERT INTO training.qualification (user_id, type_id, valid_until, assessor_id, signature_id, evidence)
  VALUES (%L, %L, current_date + 365, %L, %L, 'Observed gowning, plates passed')$$, tst.v('admin'), tst.v('qt'), tst.v('admin'), tst.v('qs')),
  'check', 'nobody qualifies themselves');
SELECT tst.raises(format($$INSERT INTO training.qualification (user_id, type_id, valid_until, assessor_id, signature_id, evidence)
  VALUES (%L, %L, current_date + 365, %L, %L, 'Observed')$$, tst.v('op'), tst.v('qt'), tst.v('op'), tst.v('qs')),
  'check|signed-in assessor', 'the assessor is the signed-in person');
INSERT INTO training.qualification (user_id, type_id, valid_until, assessor_id, signature_id, evidence)
VALUES (tst.v('op')::uuid, tst.v('qt')::uuid, current_date + 365, tst.v('admin')::uuid, tst.v('qs')::uuid, 'Observed gowning; plates passed');
SELECT tst.raises(format($$UPDATE training.qualification SET valid_until = current_date + 999 WHERE user_id = %L$$, tst.v('op')),
  'cannot be changed', 'a qualification cannot be extended by editing it');
SELECT tst.raises(format($$INSERT INTO training.qualification (user_id, type_id, valid_until, assessor_id, signature_id, evidence)
  VALUES (%L, %L, current_date + 365, %L, %L, 'Again')$$, tst.v('op'), tst.v('qt'), tst.v('admin'), tst.v('qs')),
  'qualification_one_active', 'one active qualification of a type per person');
SELECT tst.raises(format($$UPDATE training.qualification SET status = 'revoked' WHERE user_id = %L$$, tst.v('op')),
  'reason for revoking', 'revoking needs a reason');
UPDATE training.qualification SET status = 'revoked', revoked_reason = 'Failed settle plate' WHERE user_id = tst.v('op')::uuid;
SELECT tst.raises(format($$UPDATE training.qualification SET status = 'active' WHERE user_id = %L$$, tst.v('op')),
  'stays as it is', 'a revoked qualification stays revoked');

-- visitors
SELECT tst.raises(format($$INSERT INTO training.visit (visitor_name, purpose, host_id, areas, health_answers, health_ok,
  briefing_given, signed_in_by) VALUES ('Visitor One', 'Audit', %L, 'clean', '{"fever": true}', false, true, %L)$$,
  tst.v('admin'), tst.v('admin')), 'check', 'a visitor with a health problem does not enter clean areas');
SELECT tst.raises(format($$INSERT INTO training.visit (visitor_name, purpose, host_id, areas, health_answers, health_ok,
  briefing_given, signed_in_by) VALUES ('Visitor One', 'Audit', %L, 'gmp', '{"fever": false}', true, false, %L)$$,
  tst.v('admin'), tst.v('admin')), 'check', 'nobody enters GMP areas without the briefing');
SELECT tst.raises(format($$INSERT INTO training.visit (visitor_name, purpose, host_id, areas, health_answers, health_ok,
  briefing_given, signed_in_by) VALUES ('Visitor One', 'Audit', %L, 'office', '{}', true, false, %L)$$,
  tst.v('admin'), tst.v('op')), 'signed-in person', 'a visitor is signed in in the receptionist''s own name');
INSERT INTO training.visit (visitor_name, organisation, purpose, host_id, areas, health_answers, health_ok, briefing_given, signed_in_by)
VALUES ('Visitor One', 'Supplier Ltd', 'Supplier audit', tst.v('admin')::uuid, 'gmp', '{"fever": false}', true, true, tst.v('admin')::uuid);
SELECT tst.raises($$UPDATE training.visit SET areas = 'clean'$$, 'only the departure', 'a visit record cannot be changed');
UPDATE training.visit SET departed_at = now(), signed_out_by = tst.v('admin')::uuid;
SELECT tst.ok((SELECT departed_at IS NOT NULL FROM training.visit), 'the departure is recorded');
SELECT tst.raises($$UPDATE training.visit SET departed_at = now()$$, 'stays as it is', 'a finished visit stays as it is');

-- effectiveness
INSERT INTO docs.document (number, title, group_code, doc_type, created_by)
VALUES ('SOP-0001', 'Gowning', 'sop_bmr', 'sop', core.current_user_id());
INSERT INTO docs.document_version (document_id, version_no, title, body, change_summary, author_id)
SELECT id, 1, 'Gowning', 'Steps', 'First issue', core.current_user_id() FROM docs.document;
INSERT INTO training.assignment (user_id, document_id, version_id, source, due_date)
SELECT tst.v('op')::uuid, d.id, v.id, 'manual', current_date + 7 FROM docs.document d JOIN docs.document_version v ON v.document_id = d.id;
INSERT INTO training.assignment (user_id, document_id, version_id, source, due_date)
SELECT tst.v('op')::uuid, d.id, v.id, 'retraining', current_date + 7 FROM docs.document d JOIN docs.document_version v ON v.document_id = d.id;
SELECT tst.ok((SELECT count(*) FROM training.assignment) = 2, 'retraining is a separate assignment of the same version');
SELECT tst.raises($$INSERT INTO training.assignment (user_id, document_id, version_id, source, due_date)
  SELECT user_id, document_id, version_id, 'retraining', current_date FROM training.assignment LIMIT 1$$,
  'assignment_one_open_retraining', 'only one open retraining per version');
INSERT INTO training.effectiveness_check (assignment_id, user_id, due_date)
SELECT id, user_id, current_date + 30 FROM training.assignment WHERE source = 'manual';
SELECT set_config('app.user_id', tst.v('op'), false);
SELECT tst.raises($$UPDATE training.effectiveness_check SET status = 'effective', checked_by = core.current_user_id(),
  observation = 'All good', signature_id = (SELECT id FROM core.e_signature LIMIT 1)$$, 'never the trainee',
  'the trainee does not check their own training');
SELECT set_config('app.user_id', tst.v('admin'), false);
SELECT tst.raises($$UPDATE training.effectiveness_check SET status = 'effective', checked_by = core.current_user_id()$$,
  'observation', 'a check needs the observation and a signature');
UPDATE training.effectiveness_check SET status = 'not_effective', checked_by = core.current_user_id(),
  observation = 'Gloves changed late on two occasions', signature_id = (SELECT id FROM core.e_signature LIMIT 1);
SELECT tst.raises($$UPDATE training.effectiveness_check SET status = 'effective'$$, 'stays as it is',
  'a finished check stays as it is');
SELECT set_config('app.reason', '', false);
SELECT tst.ok((SELECT ok FROM audit.verify_chain(core.current_tenant())), 'audit chain verifies after personnel work');
RESET ROLE;

\ir report.sql
