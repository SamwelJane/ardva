-- Training management: courses, sessions, attempts, practical training, authorisation, exceptions, needs, and the check on the work.
\set ON_ERROR_STOP 1
\pset tuples_only on
\pset format unaligned
\ir helpers.sql

CREATE FUNCTION tst.be(p_username text) RETURNS void LANGUAGE sql AS $$
  SELECT set_config('app.user_id', (SELECT id::text FROM core.app_user WHERE username = p_username), false) $$;
CREATE FUNCTION tst.sig(p_meaning text, p_table text, p_rec text) RETURNS uuid LANGUAGE sql AS $$
  INSERT INTO core.e_signature (record_table, record_id, record_version, meaning, signer_user_id, signer_username, signer_name, content_sha256, auth_method)
  VALUES (p_table, p_rec, (SELECT count(*) + 1 FROM core.e_signature), p_meaning, core.current_user_id(), '', '', repeat('a', 64), 'password') RETURNING id $$;
CREATE FUNCTION tst.keep(p_key text, p_value text) RETURNS void LANGUAGE sql AS $$ INSERT INTO tst.var VALUES (p_key, p_value) $$;
GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA tst TO PUBLIC;

SET ROLE ardva_platform;
INSERT INTO tst.var VALUES ('t', core.provision_tenant('ALPHA', 'Demo Company Alpha (test)', 'cloud', 'pharma',
  'Africa/Nairobi', true, 'admin.alpha', 'Alpha Admin', 'a@alpha.test', 'scrypt$x', 'Test Staff'));
INSERT INTO tst.var VALUES ('t2', core.provision_tenant('BETA', 'Demo Company Beta (test)', 'cloud', 'pharma',
  'Africa/Nairobi', true, 'admin.beta', 'Beta Admin', 'b@beta.test', 'scrypt$x', 'Test Staff'));
SELECT tst.raises('SELECT * FROM training.enrolment', 'permission denied', 'platform console cannot read training records');
RESET ROLE;

SET ROLE ardva_app;
SELECT set_config('app.tenant_id', tst.v('t'), false);
SELECT tst.be('admin.alpha');
SELECT set_config('app.reason', 'Test', false);
SELECT tst.ok(core.add_module_roles('training') = 8, 'training brings eight standard roles');
INSERT INTO core.app_user (username, full_name, password_hash) SELECT u, initcap(replace(u, '.', ' ')), 'scrypt$a' FROM unnest(ARRAY['author.one', 'qa.one', 'trainer.one', 'assessor.one', 'op.one', 'op.two']) u;
INSERT INTO tst.var SELECT username, id::text FROM core.app_user;
UPDATE core.tenant_module SET enabled = true WHERE module_code IN ('training', 'documents', 'quality', 'engineering');

-- ---- the employee file
INSERT INTO training.profile (user_id, supervisor_id) VALUES (tst.v('op.one')::uuid, tst.v('trainer.one')::uuid), (tst.v('trainer.one')::uuid, tst.v('qa.one')::uuid);
SELECT tst.raises(format('INSERT INTO training.profile (user_id, supervisor_id) VALUES (%L, %L)', tst.v('qa.one'), tst.v('op.one')), 'own supervisor', 'supervisors never run in a circle');

-- ---- courses: draft, submitted, approved by somebody else, locked
SELECT tst.be('author.one');
INSERT INTO training.course (code, title, category, format, objectives, max_attempts, author_id) VALUES ('GMP-BASIC', 'GMP basics', 'gmp', 'self_study', 'Knows the ten rules of GMP', 2, tst.v('author.one')::uuid);
SELECT tst.keep('c1', (SELECT id::text FROM training.course));
INSERT INTO training.course_item (course_id, sort, kind, title, body) VALUES (tst.v('c1')::uuid, 1, 'text', 'Rules', 'Write it down when you do it.');
SELECT tst.raises(format($$INSERT INTO training.course_item (course_id, sort, kind, title, url) VALUES (%L, 2, 'link', 'Bad', 'javascript:alert(1)')$$, tst.v('c1')), 'check', 'a link is a web address over https');
INSERT INTO training.course_question (course_id, sort, kind, text, options, correct, points) VALUES (tst.v('c1')::uuid, 1, 'single', 'When do you write it down?', '["Now","Later","Never"]', 0, 1);
INSERT INTO training.course_question (course_id, sort, kind, text, options, correct, points) VALUES (tst.v('c1')::uuid, 2, 'true_false', 'A correction hides the old value.', '["True","False"]', 1, 1);
INSERT INTO training.course_question (course_id, sort, kind, text, guidance, points) VALUES (tst.v('c1')::uuid, 3, 'short', 'Why do we keep records?', 'Traceability, patient safety', 2);
SELECT tst.raises(format($$INSERT INTO training.course_question (course_id, sort, kind, text, options, correct) VALUES (%L, 4, 'single', 'Which one is right?', '["A","B"]', 5)$$, tst.v('c1')), 'check', 'the right answer is one of the answers');
SELECT tst.raises($$UPDATE training.course SET status = 'approved'$$, 'does not follow', 'a draft is submitted before it is approved');
UPDATE training.course SET status = 'submitted';
SELECT tst.raises(format($$INSERT INTO training.course_item (course_id, sort, kind, title, body) VALUES (%L, 2, 'text', 'More', 'More text here')$$, tst.v('c1')), 'only while the course is a draft', 'a submitted course is locked');
SELECT tst.raises(format($$UPDATE training.course SET status = 'approved', approved_by = %L, signature_id = tst.sig('approved', 'training.course', %L)$$, tst.v('author.one'), tst.v('c1')), 'nobody approves what they wrote', 'the author does not approve');
SELECT tst.be('qa.one');
SELECT tst.raises(format($$UPDATE training.course SET status = 'approved', approved_by = %L$$, tst.v('qa.one')), 'signature', 'approval needs a signature');
UPDATE training.course SET status = 'approved', approved_by = tst.v('qa.one')::uuid, signature_id = tst.sig('approved', 'training.course', tst.v('c1'));
SELECT tst.raises($$UPDATE training.course SET pass_mark = 10$$, 'only a draft', 'an approved course cannot be changed');

-- ---- enrolment, attempts, marking, completion
SELECT tst.ok((SELECT state FROM training.course_state(tst.v('op.one')::uuid, 'GMP-BASIC')) = 'missing', 'nothing assigned: missing');
INSERT INTO training.enrolment (user_id, course_id, source, due_date) VALUES (tst.v('op.one')::uuid, tst.v('c1')::uuid, 'manual', current_date + 7);
SELECT tst.keep('e1', (SELECT id::text FROM training.enrolment));
SELECT tst.raises(format($$INSERT INTO training.enrolment (user_id, course_id, source, due_date) VALUES (%L, %L, 'manual', current_date)$$, tst.v('op.one'), tst.v('c1')), 'enrolment_one_open', 'one open training on a course');
SELECT tst.raises(format($$INSERT INTO training.course_attempt (enrolment_id, user_id, attempt_no, pass_mark, questions) SELECT %L, %L, 1, 1, array_agg(id) FROM training.course_question$$, tst.v('e1'), tst.v('qa.one')), 'taken by the trainee', 'nobody takes an assessment for somebody else');
SELECT tst.be('op.one');
SELECT tst.raises(format($$UPDATE training.enrolment SET status = 'completed', certificate_no = 'X', signature_id = tst.sig('trained', 'training.enrolment', %L)$$, tst.v('e1')), 'pass the assessment', 'completion follows the assessment');
INSERT INTO training.course_attempt (enrolment_id, user_id, attempt_no, pass_mark, questions) SELECT tst.v('e1')::uuid, tst.v('op.one')::uuid, 9, 1, array_agg(id) FROM training.course_question;
SELECT tst.ok((SELECT attempt_no = 1 AND pass_mark = 80 FROM training.course_attempt), 'attempt number and pass mark come from the course, not from the caller');
UPDATE training.course_attempt SET status = 'to_mark', answers = (SELECT jsonb_object_agg(id::text, CASE kind WHEN 'short' THEN '"So that we can trace"'::jsonb ELSE to_jsonb(correct) END) FROM training.course_question), score = 100, passed = true;
SELECT tst.ok((SELECT status = 'to_mark' FROM training.course_attempt), 'written answers wait for a marker');
SELECT tst.raises($$UPDATE training.course_attempt SET status = 'marked', marked_by = core.current_user_id()$$, 'marked by somebody else', 'nobody marks their own answers');
SELECT tst.be('trainer.one');
SELECT tst.raises($$UPDATE training.course_attempt SET status = 'marked', marked_by = core.current_user_id(), marks = (SELECT jsonb_object_agg(id::text, 9) FROM training.course_question WHERE kind = 'short')$$, 'between 0 and its points', 'marks stay within the points');
UPDATE training.course_attempt SET status = 'marked', marked_by = core.current_user_id(), marks = (SELECT jsonb_object_agg(id::text, 1) FROM training.course_question WHERE kind = 'short');
SELECT tst.ok((SELECT score = 75 AND NOT passed FROM training.course_attempt), 'the database adds up the score: 3 of 4 points is 75, not passed');
SELECT tst.raises($$UPDATE training.course_attempt SET status = 'marked', marked_by = core.current_user_id(), passed = true$$, 'stays as it is', 'a marked attempt cannot be changed');
SELECT tst.be('op.one');
INSERT INTO training.course_attempt (enrolment_id, user_id, attempt_no, pass_mark, questions) SELECT tst.v('e1')::uuid, tst.v('op.one')::uuid, 1, 1, array_agg(id) FROM training.course_question WHERE kind <> 'short';
UPDATE training.course_attempt SET status = 'to_mark', answers = '{}' WHERE status = 'started';
SELECT tst.ok((SELECT status = 'marked' AND score = 0 FROM training.course_attempt WHERE attempt_no = 2), 'an assessment without written answers is marked at once');
SELECT tst.raises(format($$INSERT INTO training.course_attempt (enrolment_id, user_id, attempt_no, pass_mark, questions) SELECT %L, %L, 1, 1, array_agg(id) FROM training.course_question$$, tst.v('e1'), tst.v('op.one')), 'every attempt is used', 'no more attempts than the course allows');
SELECT tst.ok((SELECT state FROM training.course_state(tst.v('op.one')::uuid, 'GMP-BASIC')) = 'failed', 'all attempts used: failed');
SELECT tst.raises($$UPDATE training.enrolment SET extra_attempts = 1$$, 'gives themselves', 'nobody gives themselves another attempt');
SELECT tst.raises($$UPDATE training.course_attempt SET status = 'void', voided_by = core.current_user_id(), void_reason = 'I was tired' WHERE attempt_no = 2$$, 'own attempt void', 'nobody voids their own attempt');
SELECT tst.be('trainer.one');
UPDATE training.course_attempt SET status = 'void', voided_by = core.current_user_id(), void_reason = 'The screen failed' WHERE attempt_no = 2;
SELECT tst.ok((SELECT score = 0 FROM training.course_attempt WHERE attempt_no = 2), 'a void attempt stays on file with its score');
SELECT tst.be('op.one');
INSERT INTO training.course_attempt (enrolment_id, user_id, attempt_no, pass_mark, questions) SELECT tst.v('e1')::uuid, tst.v('op.one')::uuid, 1, 1, array_agg(id) FROM training.course_question WHERE kind <> 'short';
UPDATE training.course_attempt SET status = 'to_mark', answers = (SELECT jsonb_object_agg(id::text, correct) FROM training.course_question WHERE kind <> 'short') WHERE status = 'started';
SELECT tst.raises(format($$UPDATE training.enrolment SET status = 'completed', certificate_no = 'X', signature_id = tst.sig('approved', 'training.enrolment', %L)$$, tst.v('e1')), 'signature', 'the signature says "trained"');
UPDATE training.enrolment SET status = 'completed', certificate_no = 'TC-1', signature_id = tst.sig('trained', 'training.enrolment', tst.v('e1'));
SELECT tst.ok((SELECT score = 100 AND completed_at IS NOT NULL FROM training.enrolment), 'completed with the score of the passed attempt');
SELECT tst.ok((SELECT state FROM training.course_state(tst.v('op.one')::uuid, 'GMP-BASIC')) = 'done', 'the course is done');
SELECT tst.raises($$UPDATE training.enrolment SET status = 'cancelled', cancelled_reason = 'Not wanted'$$, 'stays as it is', 'completed training stays');

-- ---- a new version of the course
SELECT tst.be('author.one');
INSERT INTO training.course (code, version_no, title, category, format, objectives, retrain, change_note, author_id) VALUES ('GMP-BASIC', 2, 'GMP basics', 'gmp', 'classroom', 'Knows the ten rules of GMP', true, 'New chapter on data integrity', tst.v('author.one')::uuid);
SELECT tst.keep('c2', (SELECT id::text FROM training.course WHERE version_no = 2));
UPDATE training.course SET status = 'submitted' WHERE version_no = 2;
SELECT tst.be('qa.one');
UPDATE training.course SET status = 'superseded' WHERE version_no = 1;
UPDATE training.course SET status = 'approved', approved_by = tst.v('qa.one')::uuid, signature_id = tst.sig('approved', 'training.course', tst.v('c2')) WHERE version_no = 2;
SELECT tst.ok((SELECT state FROM training.course_state(tst.v('op.one')::uuid, 'GMP-BASIC')) = 'missing', 'a version that needs retraining takes the old completion away');

-- ---- sessions: attendance is not completion
INSERT INTO training.session (number, course_id, place, starts_at, ends_at, trainer_id, capacity, created_by)
  VALUES ('TS-1', tst.v('c2')::uuid, 'Room 1', now() - interval '2 hours', now() - interval '1 hour', tst.v('trainer.one')::uuid, 1, tst.v('qa.one')::uuid);
SELECT tst.keep('s1', (SELECT id::text FROM training.session));
SELECT tst.raises(format($$INSERT INTO training.session_person (session_id, user_id) VALUES (%L, %L)$$, tst.v('s1'), tst.v('trainer.one')), 'not a participant', 'the trainer does not attend their own session');
INSERT INTO training.enrolment (user_id, course_id, source, due_date) VALUES (tst.v('op.one')::uuid, tst.v('c2')::uuid, 'session', current_date + 7);
SELECT tst.keep('e2', (SELECT id::text FROM training.enrolment WHERE status = 'assigned'));
INSERT INTO training.session_person (session_id, user_id) VALUES (tst.v('s1')::uuid, tst.v('op.one')::uuid);
SELECT tst.raises(format($$INSERT INTO training.session_person (session_id, user_id) VALUES (%L, %L)$$, tst.v('s1'), tst.v('op.two')), 'full', 'a session never holds more than its places');
SELECT tst.raises(format($$UPDATE training.session SET status = 'held', held_by = %L, signature_id = tst.sig('witnessed', 'training.session', %L)$$, tst.v('qa.one'), tst.v('s1')), 'signed by the trainer', 'only the trainer signs attendance');
SELECT tst.be('trainer.one');
SELECT tst.raises(format($$UPDATE training.session SET status = 'held', held_by = %L, signature_id = tst.sig('witnessed', 'training.session', %L)$$, tst.v('trainer.one'), tst.v('s1')), 'nobody is marked', 'attendance is marked before it is signed');
SELECT tst.be('op.one');
SELECT tst.raises(format($$UPDATE training.enrolment SET status = 'completed', certificate_no = 'TC-2', signature_id = tst.sig('trained', 'training.enrolment', %L) WHERE id = %L$$, tst.v('e2'), tst.v('e2')), 'attendance first', 'no completion without signed attendance');
SELECT tst.be('trainer.one');
UPDATE training.session_person SET status = 'attended';
UPDATE training.session SET status = 'held', held_by = tst.v('trainer.one')::uuid, signature_id = tst.sig('witnessed', 'training.session', tst.v('s1'));
SELECT tst.ok((SELECT status = 'assigned' FROM training.enrolment WHERE id = tst.v('e2')::uuid), 'attendance alone completes nothing');
SELECT tst.raises($$UPDATE training.session SET place = 'Room 2'$$, 'stays as it is', 'a held session stays as it is');
SELECT tst.raises($$UPDATE training.session_person SET status = 'absent'$$, 'gives its reason', 'a correction of signed attendance gives its reason');
SELECT tst.be('op.one');
UPDATE training.session_person SET feedback_score = 4, feedback_text = 'Clear';
SELECT tst.raises($$UPDATE training.session_person SET feedback_score = 1$$, 'once', 'feedback is given once');
UPDATE training.enrolment SET status = 'completed', certificate_no = 'TC-2', signature_id = tst.sig('trained', 'training.enrolment', tst.v('e2')) WHERE id = tst.v('e2')::uuid;
SELECT tst.be('trainer.one');
SELECT tst.raises($$UPDATE training.session_person SET status = 'absent', note = 'Signed the wrong name'$$, 'raise a deviation', 'attendance behind a completed course is not changed quietly');

-- ---- documents: impact of a new version
SELECT tst.be('author.one');
INSERT INTO docs.document (number, title, group_code, doc_type, created_by) VALUES ('SOP-0001', 'Line clearance', 'sop_bmr', 'sop', core.current_user_id());
SELECT tst.keep('d', (SELECT id::text FROM docs.document));
INSERT INTO docs.document_version (document_id, version_no, title, body, change_summary, author_id) SELECT id, 1, title, 'Body', 'First issue', core.current_user_id() FROM docs.document;
SELECT tst.keep('v1', (SELECT id::text FROM docs.document_version));
RESET ROLE;
ALTER TABLE docs.document_version DISABLE TRIGGER USER;
UPDATE docs.document_version SET status = 'effective';
SET ROLE ardva_app;
SELECT tst.raises(format($$INSERT INTO training.version_impact (version_id, decision, reason, decided_by, signature_id) VALUES (%L, 'no_retrain', 'Spelling only, no change', %L, tst.sig('approved', 'training.version_impact', 'x'))$$, tst.v('v1'), tst.v('qa.one')), 'first version', 'the first version is always trained');
INSERT INTO training.assignment (user_id, document_id, version_id, source, due_date) VALUES (tst.v('op.one')::uuid, tst.v('d')::uuid, tst.v('v1')::uuid, 'manual', current_date + 7);
SELECT tst.be('op.one');
UPDATE training.assignment SET status = 'completed', signature_id = tst.sig('trained', 'training.assignment', (SELECT id::text FROM training.assignment));
SELECT tst.ok((SELECT state FROM training.document_state(tst.v('op.one')::uuid, tst.v('d')::uuid)) = 'done', 'trained on the effective version');
RESET ROLE;
SELECT set_config('app.tenant_id', tst.v('t'), false);
INSERT INTO docs.document_version (tenant_id, document_id, version_no, title, body, change_summary, author_id, status) VALUES (tst.v('t')::uuid, tst.v('d')::uuid, 2, 'Line clearance', 'Body 2', 'Spelling', tst.v('author.one')::uuid, 'approved');
SELECT tst.keep('v2', (SELECT id::text FROM docs.document_version WHERE version_no = 2));
SET ROLE ardva_app;
SELECT tst.keep('i', gen_random_uuid()::text);
SELECT tst.be('author.one');
SELECT tst.raises(format($$INSERT INTO training.version_impact (id, version_id, decision, reason, decided_by, signature_id) VALUES (%L, %L, 'no_retrain', 'Spelling only, no change', %L, tst.sig('approved', 'training.version_impact', %L))$$, tst.v('i'), tst.v('v2'), tst.v('author.one'), tst.v('i')), 'does not decide', 'the author does not decide that nobody needs training');
SELECT tst.be('qa.one');
INSERT INTO training.version_impact (id, version_id, decision, reason, decided_by, signature_id) VALUES (tst.v('i')::uuid, tst.v('v2')::uuid, 'no_retrain', 'Spelling only, no change', tst.v('qa.one')::uuid, tst.sig('approved', 'training.version_impact', tst.v('i')));
RESET ROLE;
UPDATE docs.document_version SET status = 'superseded' WHERE version_no = 1; UPDATE docs.document_version SET status = 'effective' WHERE version_no = 2;
SET ROLE ardva_app;
SELECT tst.ok((SELECT state FROM training.document_state(tst.v('op.one')::uuid, tst.v('d')::uuid)) = 'done', 'no retraining needed: training on version 1 counts for version 2');
SELECT tst.ok((SELECT state FROM training.document_state(tst.v('op.two')::uuid, tst.v('d')::uuid)) = 'missing', 'a person who was never trained still needs it');
RESET ROLE;
INSERT INTO docs.document_version (tenant_id, document_id, version_no, title, body, change_summary, author_id, status) VALUES (tst.v('t')::uuid, tst.v('d')::uuid, 3, 'Line clearance', 'Body 3', 'New step', tst.v('author.one')::uuid, 'approved');
UPDATE docs.document_version SET status = 'superseded' WHERE version_no = 2; UPDATE docs.document_version SET status = 'effective' WHERE version_no = 3;
SET ROLE ardva_app;
SELECT tst.ok((SELECT state FROM training.document_state(tst.v('op.one')::uuid, tst.v('d')::uuid)) = 'missing', 'without a decision a new version needs training');
INSERT INTO training.assignment (user_id, document_id, version_id, source, due_date) SELECT tst.v('op.one')::uuid, document_id, id, 'curriculum', current_date + 7 FROM docs.document_version WHERE version_no = 3;
SELECT tst.ok((SELECT state FROM training.document_state(tst.v('op.one')::uuid, tst.v('d')::uuid)) = 'updating', 'trained before, new version open and not late: updating');

-- ---- exceptions
SELECT tst.be('trainer.one');
INSERT INTO training.waiver (number, kind, user_id, course_code, reason, valid_until, requested_by) VALUES ('TW-1', 'waiver', tst.v('op.two')::uuid, 'GMP-BASIC', 'Teaches this course elsewhere', current_date + 90, tst.v('trainer.one')::uuid);
SELECT tst.keep('w', (SELECT id::text FROM training.waiver));
SELECT tst.raises(format($$UPDATE training.waiver SET status = 'approved', decided_by = %L, signature_id = tst.sig('approved', 'training.waiver', %L)$$, tst.v('trainer.one'), tst.v('w')), 'somebody other', 'nobody approves an exception they asked for');
SELECT tst.be('op.two');
SELECT tst.raises(format($$UPDATE training.waiver SET status = 'approved', decided_by = %L, signature_id = tst.sig('approved', 'training.waiver', %L)$$, tst.v('op.two'), tst.v('w')), 'somebody other', 'nobody approves their own exception');
SELECT tst.be('qa.one');
UPDATE training.waiver SET status = 'approved', decided_by = tst.v('qa.one')::uuid, signature_id = tst.sig('approved', 'training.waiver', tst.v('w'));
SELECT tst.ok((SELECT state FROM training.course_state(tst.v('op.two')::uuid, 'GMP-BASIC')) = 'waived', 'an approved exception counts');
UPDATE training.waiver SET status = 'ended', end_reason = 'No longer needed';
SELECT tst.ok((SELECT state FROM training.course_state(tst.v('op.two')::uuid, 'GMP-BASIC')) = 'missing', 'an ended exception does not');

-- ---- activity, practical training, authorisation, and the check on the work
SELECT tst.be('author.one');
INSERT INTO training.activity (code, title, category, risk, description, checklist, criteria, min_runs, valid_months, operation, scope_ref, author_id)
  VALUES ('CLEAN-MIX', 'Cleaning of the mixer', 'cleaning', 'critical', 'Cleans the mixer after use', '[{"text":"Isolates the mixer","critical":true},{"text":"Labels it clean","critical":false}]', 'Every point is met', 1, 12, 'cleaning', 'eq-1', tst.v('author.one')::uuid);
SELECT tst.keep('a', (SELECT id::text FROM training.activity));
INSERT INTO training.activity_need (activity_id, course_code) VALUES (tst.v('a')::uuid, 'GMP-BASIC');
UPDATE training.activity SET status = 'submitted';
INSERT INTO eng.asset (number, name, kind, location, gmp_critical, created_by) VALUES ('EQ-1', 'Mixer', 'equipment', 'Room 1', false, core.current_user_id());
SELECT tst.be('op.one');
INSERT INTO eng.cleaning (number, asset_id, cleaning_type, sop_ref, hold_hours, done_by) SELECT 'CLN-1', id, 'routine', 'SOP-0001', 24, core.current_user_id() FROM eng.asset;
SELECT tst.ok((SELECT count(*) = 1 FROM eng.cleaning), 'nothing is refused while no activity is approved');
SELECT tst.be('qa.one');
UPDATE training.activity SET status = 'approved', approved_by = tst.v('qa.one')::uuid, signature_id = tst.sig('approved', 'training.activity', tst.v('a'));
SELECT tst.be('op.one');
SELECT tst.raises($$INSERT INTO eng.cleaning (number, asset_id, cleaning_type, sop_ref, hold_hours, done_by) SELECT 'CLN-2', id, 'routine', 'SOP-0001', 24, core.current_user_id() FROM eng.asset$$, 'needs an authorisation', 'the work is refused without the authorisation');
SELECT tst.be('trainer.one');
SELECT tst.raises(format($$INSERT INTO training.practical (number, activity_id, user_id, trainer_id, due_date, opened_by) VALUES ('P0', %L, %L, %L, current_date, %L)$$, tst.v('a'), tst.v('trainer.one'), tst.v('trainer.one'), tst.v('trainer.one')), 'nobody trains themselves', 'nobody trains themselves');
INSERT INTO training.practical (number, activity_id, user_id, trainer_id, due_date, opened_by) VALUES ('OJT-1', tst.v('a')::uuid, tst.v('op.one')::uuid, tst.v('trainer.one')::uuid, current_date + 7, tst.v('trainer.one')::uuid);
SELECT tst.keep('p', (SELECT id::text FROM training.practical));
SELECT tst.ok((SELECT state FROM training.activity_state(tst.v('op.one')::uuid, 'CLEAN-MIX')) = 'in_training', 'practical training is open');
SELECT tst.be('op.one');
SELECT tst.raises(format($$UPDATE training.practical SET status = 'ready', trainee_signature = tst.sig('trained', 'training.practical', %L)$$, tst.v('p')), 'supervised runs', 'the runs come first');
SELECT tst.raises(format($$INSERT INTO training.practical_run (practical_id, done_on, note, recorded_by) VALUES (%L, current_date, 'I did it alone', %L)$$, tst.v('p'), tst.v('op.one')), 'who supervised it', 'the trainee does not record their own supervised run');
SELECT tst.be('trainer.one');
INSERT INTO training.practical_run (practical_id, done_on, note, recorded_by, trainer_authorised) VALUES (tst.v('p')::uuid, current_date, 'Cleaned under supervision', tst.v('trainer.one')::uuid, true);
SELECT tst.ok((SELECT NOT trainer_authorised FROM training.practical_run), 'whether the trainer is authorised is looked up, not typed');
SELECT tst.be('op.one');
UPDATE training.practical SET status = 'ready', trainee_signature = tst.sig('trained', 'training.practical', tst.v('p'));
SELECT tst.raises(format($$UPDATE training.practical SET status = 'competent', assessor_id = %L$$, tst.v('op.one')), 'assesses themselves', 'nobody assesses themselves');
SELECT tst.be('trainer.one');
SELECT tst.raises(format($$UPDATE training.practical SET status = 'competent', assessor_id = %L$$, tst.v('trainer.one')), 'assessor is not the trainer', 'critical activity: the trainer does not assess');
SELECT tst.be('assessor.one');
SELECT tst.raises(format($$UPDATE training.practical SET status = 'competent', assessor_id = %L, results = '[{"result":"not_applicable"},{"result":"met"}]', outcome_note = 'Watched it', signature_id = tst.sig('qualified', 'training.practical', %L)$$, tst.v('assessor.one'), tst.v('p')), 'critical point', 'a critical point is never "not applicable"');
UPDATE training.practical SET status = 'competent', assessor_id = tst.v('assessor.one')::uuid, results = '[{"result":"met"},{"result":"met"}]', outcome_note = 'Watched the whole cleaning', signature_id = tst.sig('qualified', 'training.practical', tst.v('p'));
SELECT tst.ok((SELECT state FROM training.activity_state(tst.v('op.one')::uuid, 'CLEAN-MIX')) = 'competent', 'competent is not authorised');
SELECT tst.be('op.one');
SELECT tst.raises($$INSERT INTO eng.cleaning (number, asset_id, cleaning_type, sop_ref, hold_hours, done_by) SELECT 'CLN-2', id, 'routine', 'SOP-0001', 24, core.current_user_id() FROM eng.asset$$, 'not authorised yet', 'competent alone does not open the work');
SELECT tst.keep('z', gen_random_uuid()::text);
SELECT tst.be('assessor.one');
SELECT tst.raises(format($$INSERT INTO training.authorisation (id, number, user_id, activity_id, practical_id, valid_until, granted_by, signature_id) VALUES (%L, 'AUT-0', %L, %L, %L, current_date + 100, %L, tst.sig('approved', 'training.authorisation', %L))$$, tst.v('z'), tst.v('op.one'), tst.v('a'), tst.v('p'), tst.v('assessor.one'), tst.v('z')), 'other than themselves and the assessor', 'the assessor does not authorise');
SELECT tst.be('qa.one');
SELECT tst.raises(format($$INSERT INTO training.authorisation (id, number, user_id, activity_id, practical_id, valid_until, granted_by, signature_id) VALUES (%L, 'AUT-0', %L, %L, %L, current_date + 1000, %L, tst.sig('approved', 'training.authorisation', %L))$$, tst.v('z'), tst.v('op.one'), tst.v('a'), tst.v('p'), tst.v('qa.one'), tst.v('z')), 'validity of the assessment', 'an authorisation does not outlive the assessment');
INSERT INTO training.authorisation (id, number, user_id, activity_id, practical_id, valid_until, granted_by, signature_id) VALUES (tst.v('z')::uuid, 'AUT-1', tst.v('op.one')::uuid, tst.v('a')::uuid, tst.v('p')::uuid, current_date + 300, tst.v('qa.one')::uuid, tst.sig('approved', 'training.authorisation', tst.v('z')));
SELECT tst.ok(training.may_perform(tst.v('op.one')::uuid, 'CLEAN-MIX'), 'authorised');
SELECT tst.be('op.one');
INSERT INTO eng.cleaning (number, asset_id, cleaning_type, sop_ref, hold_hours, done_by) SELECT 'CLN-2', id, 'routine', 'SOP-0001', 24, core.current_user_id() FROM eng.asset;
SELECT tst.ok((SELECT count(*) = 2 FROM eng.cleaning), 'the authorised person does the work');
INSERT INTO eng.asset (number, name, kind, location, gmp_critical, created_by) VALUES ('EQ-2', 'Sieve', 'equipment', 'Room 1', false, core.current_user_id());
SELECT tst.be('op.two');
INSERT INTO eng.cleaning (number, asset_id, cleaning_type, sop_ref, hold_hours, done_by) SELECT 'CLN-3', id, 'routine', 'SOP-0001', 24, core.current_user_id() FROM eng.asset WHERE number = 'EQ-2';
SELECT tst.ok((SELECT count(*) = 3 FROM eng.cleaning), 'other equipment is not affected');
SELECT tst.be('qa.one');
SELECT tst.raises($$UPDATE training.authorisation SET valid_until = current_date + 900, status = 'suspended', status_reason = 'x y z', status_by = core.current_user_id()$$, 'cannot be changed', 'an authorisation is not extended by editing');
UPDATE training.authorisation SET status = 'suspended', status_reason = 'Deviation under investigation', status_by = core.current_user_id();
SELECT tst.ok(NOT training.may_perform(tst.v('op.one')::uuid, 'CLEAN-MIX'), 'suspended: not allowed');
SELECT tst.raises($$UPDATE training.authorisation SET status = 'active', status_reason = 'All good again', status_by = core.current_user_id()$$, 'signature', 'restoring needs a signature');
UPDATE training.authorisation SET status = 'active', status_reason = 'Investigation closed', status_by = core.current_user_id(), restored_signature = tst.sig('approved', 'training.authorisation', tst.v('z'));
INSERT INTO training.enrolment (user_id, course_id, source, due_date) VALUES (tst.v('op.one')::uuid, tst.v('c2')::uuid, 'refresher', current_date + 1);
SELECT tst.ok((SELECT state FROM training.activity_state(tst.v('op.one')::uuid, 'CLEAN-MIX')) = 'attention', 'an open refresher warns and does not stop the work');
UPDATE training.enrolment SET due_date = current_date - 1 WHERE status = 'assigned';
SELECT tst.ok((SELECT state FROM training.activity_state(tst.v('op.one')::uuid, 'CLEAN-MIX')) = 'lapsed', 'late training stops the work it belongs to');

-- ---- training needs
SELECT tst.be('trainer.one');
INSERT INTO training.need (number, source, title, detail, raised_by) VALUES ('TN-1', 'performance', 'Labels left off twice', 'The clean label was missing twice this week', tst.v('trainer.one')::uuid);
SELECT tst.raises($$UPDATE training.need SET status = 'training', decided_by = core.current_user_id(), decide_note = 'Refresh the course', due_date = current_date + 7$$, 'one document or course', 'a decision for training names the training');
UPDATE training.need SET status = 'no_training', decided_by = core.current_user_id(), decide_note = 'The label printer was broken; not a training matter';
SELECT tst.raises($$UPDATE training.need SET status = 'training'$$, 'does not follow', 'a decision stays');
INSERT INTO quality.change_request (number, title, description, justification, change_type, proposed_by) VALUES ('CC-1', 'New labels', 'Seed change description', 'Seed justification', 'other', core.current_user_id());
RESET ROLE;
ALTER TABLE quality.change_request DISABLE TRIGGER USER; ALTER TABLE quality.change_request ENABLE TRIGGER raise_training_need;
UPDATE quality.change_request SET status = 'implementation', training_needed = true;
SET ROLE ardva_app;
SELECT tst.ok((SELECT count(*) = 1 FROM training.need WHERE source = 'change' AND source_ref = 'CC-1' AND status = 'open'), 'a change that needs training raises the question once');

-- ---- records stay, and stay inside the company
SELECT tst.raises('DELETE FROM training.enrolment', 'permission denied', 'training records are never deleted');
SELECT tst.ok((SELECT count(*) > 0 FROM audit.audit_event WHERE table_name = 'training.authorisation'), 'the audit trail has the authorisation');
SELECT set_config('app.tenant_id', tst.v('t2'), false);
SELECT tst.ok((SELECT count(*) FROM training.enrolment) = 0 AND (SELECT count(*) FROM training.activity) = 0 AND (SELECT count(*) FROM training.requirement) = 0, 'another company sees nothing');
SELECT set_config('app.tenant_id', tst.v('t'), false);
SELECT tst.ok((SELECT ok FROM audit.verify_chain(core.current_tenant())), 'audit chain verifies after training work');
RESET ROLE;
\ir report.sql
