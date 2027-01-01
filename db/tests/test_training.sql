-- Logbook library, logbook headers and training database rules.
\set ON_ERROR_STOP 1
\pset tuples_only on
\pset format unaligned
\ir helpers.sql

SELECT tst.ok((SELECT count(*) FROM platform.logbook_library) = 120, 'the standard library holds 120 logbooks');
SELECT tst.ok((SELECT count(*) FROM platform.logbook_category) = 11, 'in 11 categories');
SELECT tst.ok(NOT EXISTS (SELECT 1 FROM platform.logbook_library l, jsonb_array_elements(l.columns) c
  WHERE c ->> 'type' NOT IN ('text', 'number', 'date', 'time', 'select', 'boolean', 'calc')), 'library columns use known types only');

SET ROLE ardva_platform;
INSERT INTO tst.var VALUES ('t', core.provision_tenant('ALPHA', 'Demo Company Alpha (test)', 'cloud', 'pharma',
  'Africa/Nairobi', true, 'admin.alpha', 'Alpha Admin', 'a@alpha.test', 'scrypt$x', 'Test Staff'));
SELECT tst.raises('SELECT * FROM training.assignment', 'permission denied', 'platform console cannot read training records');
RESET ROLE;

SET ROLE ardva_app;
SELECT set_config('app.tenant_id', tst.v('t'), false);
INSERT INTO tst.var SELECT 'admin', id::text FROM core.app_user WHERE username = 'admin.alpha';
SELECT set_config('app.user_id', tst.v('admin'), false);
SELECT tst.ok(core.add_module_roles('training') = 8, 'switching training on adds its eight standard roles');
INSERT INTO core.app_user (username, full_name, password_hash) VALUES ('trainee.one', 'Trainee One', 'scrypt$a');
INSERT INTO tst.var SELECT 'trainee', id::text FROM core.app_user WHERE username = 'trainee.one';

-- logbook header fields
SELECT set_config('app.reason', 'Test', false);
INSERT INTO logbook.template (code, version_no, name, columns, header, library_id, created_by)
SELECT 'STD-1-1', 1, l.name, l.columns, l.header, l.id, core.current_user_id() FROM platform.logbook_library l WHERE l.id = '1.1';
UPDATE logbook.template SET status = 'effective' WHERE code = 'STD-1-1';
SELECT tst.raises($$UPDATE logbook.template SET header = '[]' WHERE code = 'STD-1-1'$$, 'cannot be changed',
  'an approved template keeps its header');
INSERT INTO logbook.logbook (number, title, template_id, header_values, opened_by)
SELECT 'LB-1', 'Granulator 1', id, '{"equipment_name_and_id": "GR-01", "location": "Room 104"}', core.current_user_id()
  FROM logbook.template WHERE code = 'STD-1-1';
SELECT tst.raises($$UPDATE logbook.logbook SET header_values = '{"location": "Elsewhere"}' WHERE number = 'LB-1'$$,
  'keeps its template version and header', 'a logbook keeps its header values');

-- a document version with an assessment
INSERT INTO docs.document (number, title, group_code, doc_type, created_by)
VALUES ('SOP-0001', 'Gowning', 'sop_bmr', 'sop', core.current_user_id());
INSERT INTO docs.document_version (document_id, version_no, title, body, change_summary, author_id)
SELECT id, 1, 'Gowning', 'Steps', 'First issue', core.current_user_id() FROM docs.document;
INSERT INTO tst.var SELECT 'doc', id::text FROM docs.document;
INSERT INTO tst.var SELECT 'v1', id::text FROM docs.document_version;
INSERT INTO training.question (version_id, sort, text, options, correct)
VALUES (tst.v('v1')::uuid, 1, 'When do you change gloves?', '["Never", "Every hour and when torn", "Once a week"]', 1);
SELECT tst.raises(format($$INSERT INTO training.question (version_id, sort, text, options, correct)
  VALUES (%L, 2, 'Pick the right one', '["a","b"]', 2)$$, tst.v('v1')), 'check', 'the correct answer must be one of the options');
UPDATE docs.document_version SET status = 'effective';
SELECT tst.raises(format($$INSERT INTO training.question (version_id, sort, text, options, correct)
  VALUES (%L, 3, 'A late question?', '["yes","no"]', 0)$$, tst.v('v1')), 'only be changed while the version is a draft',
  'questions are locked once the version leaves draft');

INSERT INTO training.assignment (user_id, document_id, version_id, source, due_date)
VALUES (tst.v('trainee')::uuid, tst.v('doc')::uuid, tst.v('v1')::uuid, 'manual', current_date + 14);
INSERT INTO tst.var SELECT 'a1', id::text FROM training.assignment;
SELECT tst.raises(format($$INSERT INTO training.assignment (user_id, document_id, version_id, source, due_date)
  VALUES (%L, %L, %L, 'manual', current_date)$$, tst.v('trainee'), tst.v('doc'), tst.v('v1')), 'assignment_once',
  'a person is assigned a version once');

-- attempts and completion
SELECT tst.raises(format($$INSERT INTO training.attempt (assignment_id, user_id, answers, score, pass_mark, passed)
  VALUES (%L, %L, '{}', 100, 80, true)$$, tst.v('a1'), tst.v('trainee')), 'taken by the trainee',
  'nobody answers an assessment for someone else');
SELECT tst.raises(format($$UPDATE training.assignment SET status = 'completed' WHERE id = %L$$, tst.v('a1')),
  'completed by the trainee', 'nobody completes training for someone else');

SELECT set_config('app.user_id', tst.v('trainee'), false);
SELECT tst.raises(format($$UPDATE training.assignment SET status = 'completed' WHERE id = %L$$, tst.v('a1')),
  'read-and-understood signature', 'completion needs the read-and-understood signature');
INSERT INTO core.e_signature (record_table, record_id, record_version, meaning, signer_user_id, signer_username, signer_name,
  content_sha256, auth_method) VALUES ('training.assignment', tst.v('a1'), 1, 'trained', tst.v('trainee')::uuid, '', '',
  repeat('e', 64), 'password');
INSERT INTO tst.var SELECT 'sig', id::text FROM core.e_signature WHERE meaning = 'trained';
SELECT tst.raises(format($$UPDATE training.assignment SET status = 'completed', signature_id = %L WHERE id = %L$$,
  tst.v('sig'), tst.v('a1')), 'pass the assessment', 'completion needs a passed assessment when there is one');
INSERT INTO training.attempt (assignment_id, user_id, answers, score, pass_mark, passed)
VALUES (tst.v('a1')::uuid, tst.v('trainee')::uuid, '{"q1": 0}', 0, 80, false);
SELECT tst.raises($$UPDATE training.attempt SET passed = true$$, 'permission denied', 'an attempt cannot be changed');
INSERT INTO training.attempt (assignment_id, user_id, answers, score, pass_mark, passed)
VALUES (tst.v('a1')::uuid, tst.v('trainee')::uuid, '{"q1": 1}', 100, 80, true);
UPDATE training.assignment SET status = 'completed', signature_id = tst.v('sig')::uuid, score = 100 WHERE id = tst.v('a1')::uuid;
SELECT tst.ok((SELECT completed_at IS NOT NULL FROM training.assignment WHERE id = tst.v('a1')::uuid),
  'the trainee completes after passing and signing');
SELECT tst.raises(format($$UPDATE training.assignment SET status = 'cancelled', cancelled_reason = 'x y z' WHERE id = %L$$,
  tst.v('a1')), 'stays as it is', 'completed training stays as it is');
SELECT tst.raises($$DELETE FROM training.attempt$$, 'permission denied|cannot be deleted', 'attempts cannot be deleted');

SELECT set_config('app.user_id', tst.v('admin'), false);
INSERT INTO docs.document_version (document_id, version_no, title, change_summary, author_id)
SELECT id, 2, 'Gowning', 'Mask added', core.current_user_id() FROM docs.document;
INSERT INTO training.assignment (user_id, document_id, version_id, source, due_date)
SELECT tst.v('trainee')::uuid, tst.v('doc')::uuid, id, 'manual', current_date + 14 FROM docs.document_version WHERE version_no = 2;
SELECT tst.raises($$UPDATE training.assignment SET status = 'cancelled' WHERE status = 'assigned'$$, 'give a reason',
  'cancelling training needs a reason');
UPDATE training.assignment SET status = 'cancelled', cancelled_reason = 'Role ended' WHERE status = 'assigned';
SELECT tst.ok((SELECT count(*) FROM training.assignment WHERE status = 'cancelled') = 1, 'training can be cancelled with a reason');
SELECT set_config('app.reason', '', false);
SELECT tst.ok((SELECT ok FROM audit.verify_chain(core.current_tenant())), 'audit chain verifies after training work');
RESET ROLE;

\ir report.sql
