-- Validation testing: a protocol approved by QA before execution; scripts fixed once approved; steps recorded in
-- order by the tester and never changed; failed steps need a test deviation; QA closes deviations and the protocol,
-- and only when every script passed or its failure was accepted without a retest.
\set ON_ERROR_STOP 1
\pset tuples_only on
\pset format unaligned
\ir helpers.sql

SET ROLE ardva_platform;
INSERT INTO tst.var VALUES ('t', core.provision_tenant('ALPHA', 'Demo Company Alpha (test)', 'cloud', 'pharma',
  'Africa/Nairobi', true, 'admin.alpha', 'Alpha Admin', 'a@alpha.test', 'scrypt$x', 'Test Staff'));
SELECT tst.raises('SELECT * FROM val.protocol', 'permission denied', 'platform console cannot read validation records');
RESET ROLE;
SET ROLE ardva_app;
SELECT set_config('app.tenant_id', tst.v('t'), false);
INSERT INTO tst.var SELECT 'a', id::text FROM core.app_user WHERE username = 'admin.alpha';
SELECT set_config('app.user_id', tst.v('a'), false);
SELECT set_config('app.reason', 'Test', false);
SELECT tst.ok(core.add_module_roles('analytics') = 11, 'analytics brings its eleven roles, the validation tester among them');
INSERT INTO core.app_user (username, full_name, password_hash) VALUES ('qa.one', 'QA One', 'scrypt$a'), ('tester.one', 'Tester One', 'scrypt$a');
INSERT INTO tst.var SELECT 'b', id::text FROM core.app_user WHERE username = 'qa.one';
INSERT INTO tst.var SELECT 'c', id::text FROM core.app_user WHERE username = 'tester.one';
CREATE FUNCTION pg_temp.as_user(k text) RETURNS void LANGUAGE sql AS $$ SELECT set_config('app.user_id', tst.v(k), false) $$;
CREATE FUNCTION pg_temp.sig(tbl text, rec text, meaning text) RETURNS uuid LANGUAGE sql AS $$
  INSERT INTO core.e_signature (record_table, record_id, record_version, meaning, signer_user_id, signer_username, signer_name,
    content_sha256, auth_method) VALUES (tbl, rec, (SELECT count(*) + 1 FROM core.e_signature), meaning, core.current_user_id(), '', '',
    repeat('a', 64), 'password') RETURNING id $$;

INSERT INTO val.protocol (kind, title, purpose, scope, acceptance, template_code, template_version, author_id)
VALUES ('PQ', 'Deviations, CAPA and change control', 'Show quality events handled end to end', 'Deviation to closure',
        'Every step meets its expected result', 'PQ-QMS', '1.0', core.current_user_id());
INSERT INTO tst.var SELECT 'p', id::text FROM val.protocol;
SELECT tst.ok((SELECT number LIKE 'PQ-____-001' AND status = 'draft' FROM val.protocol), 'the protocol is numbered and starts as a draft');
SELECT tst.raises(format($$UPDATE val.protocol SET status = 'approved', approved_by = %L$$, tst.v('b')), 'at least one script', 'a protocol needs a script');
SELECT tst.raises(format($$INSERT INTO val.script (protocol_id, seq, title, objective, risk, steps) VALUES (%L, 1, 'Bad', 'x', 'H', '[{"seq": 1, "action": "Do"}]')$$, tst.v('p')),
  'expected result', 'each step has an expected result');
INSERT INTO val.script (protocol_id, seq, title, objective, requirement_refs, risk, steps)
VALUES (tst.v('p')::uuid, 1, 'Deviation to closure', 'Reported, investigated, closed', '{URS-058}', 'H',
        '[{"seq": 1, "action": "Report a deviation", "expected": "It gets a number"}, {"seq": 2, "action": "Close it as QA", "expected": "Closed with a signature"}]');
INSERT INTO tst.var SELECT 's', id::text FROM val.script;
SELECT pg_temp.as_user('c');
SELECT tst.raises(format($$INSERT INTO val.run (script_id, tester_id, environment) VALUES (%L, %L, 'Validation')$$, tst.v('s'), tst.v('c')),
  'after the protocol is approved', 'no execution before the protocol is approved');
SELECT pg_temp.as_user('a');
SELECT tst.raises(format($$UPDATE val.protocol SET status = 'approved', approved_by = %L, approve_signature = pg_temp.sig('val.protocol', %L, 'approved')$$, tst.v('a'), tst.v('p')),
  'not its author', 'the author does not approve the protocol');
SELECT pg_temp.as_user('b');
UPDATE val.protocol SET status = 'approved', approved_by = core.current_user_id(), approve_signature = pg_temp.sig('val.protocol', tst.v('p'), 'approved');
SELECT tst.ok((SELECT status = 'approved' AND approved_at IS NOT NULL FROM val.protocol), 'QA approves the protocol with a signature');
SELECT tst.raises($$UPDATE val.script SET title = 'Changed after approval'$$, 'only while the protocol is a draft', 'scripts are fixed once approved');
SELECT tst.raises($$UPDATE val.protocol SET scope = 'Wider'$$, 'not changed', 'an approved protocol is not changed');

-- first run fails at step 2
SELECT pg_temp.as_user('c');
INSERT INTO val.run (script_id, tester_id, environment) VALUES (tst.v('s')::uuid, core.current_user_id(), 'Validation, release 1.4');
INSERT INTO tst.var SELECT 'r1', id::text FROM val.run;
SELECT tst.raises(format($$INSERT INTO val.run_step (run_id, step_seq, actual, result, recorded_by) VALUES (%L, 2, 'Closed', 'pass', %L)$$, tst.v('r1'), tst.v('c')),
  'in order', 'steps are recorded in order');
INSERT INTO val.run_step (run_id, step_seq, actual, result, recorded_by) VALUES (tst.v('r1')::uuid, 1, 'DEV-0001 given', 'pass', core.current_user_id());
SELECT tst.raises($$UPDATE val.run_step SET actual = 'Edited'$$, 'never changed|permission denied', 'a recorded step is never changed');
SELECT tst.raises(format($$UPDATE val.run SET status = 'passed', execute_signature = pg_temp.sig('val.run', %L, 'executed')$$, tst.v('r1')), 'every step first', 'all steps are recorded before the run ends');
INSERT INTO val.run_step (run_id, step_seq, actual, result, recorded_by) VALUES (tst.v('r1')::uuid, 2, 'Close button missing for QA', 'fail', core.current_user_id());
SELECT tst.raises(format($$UPDATE val.run SET status = 'failed', execute_signature = pg_temp.sig('val.run', %L, 'executed')$$, tst.v('r1')), 'needs a test deviation',
  'a failed step needs a test deviation');
INSERT INTO val.test_deviation (protocol_id, run_id, step_seq, description, classification, raised_by)
VALUES (tst.v('p')::uuid, tst.v('r1')::uuid, 2, 'QA could not close the deviation: role lacked the permission', 'major', core.current_user_id());
INSERT INTO tst.var SELECT 'd', id::text FROM val.test_deviation;
SELECT tst.ok((SELECT number LIKE 'TD-PQ-____-001-01' FROM val.test_deviation), 'the test deviation is numbered within its protocol');
UPDATE val.run SET status = 'failed', execute_signature = pg_temp.sig('val.run', tst.v('r1'), 'executed') WHERE id = tst.v('r1')::uuid;
SELECT tst.ok((SELECT status = 'failed' AND completed_at IS NOT NULL FROM val.run WHERE id = tst.v('r1')::uuid), 'the tester signs the failed run');
SELECT tst.raises(format($$UPDATE val.test_deviation SET status = 'closed', impact = 'No impact', root_cause = 'Role set-up', resolution = 'Role corrected',
  retest_required = true, closed_by = %L, close_signature = pg_temp.sig('val.test_deviation', %L, 'approved')$$, tst.v('c'), tst.v('d')), 'not the person who raised',
  'the person who raised a test deviation does not close it');
SELECT pg_temp.as_user('b');
UPDATE val.test_deviation SET status = 'closed', impact = 'No product impact', root_cause = 'Role set-up', resolution = 'Permission added to the QA role',
  retest_required = true, closed_by = core.current_user_id(), close_signature = pg_temp.sig('val.test_deviation', tst.v('d'), 'approved');
SELECT tst.raises(format($$UPDATE val.protocol SET status = 'closed', result = 'accepted', conclusion = 'All scripts passed as expected',
  closed_by = %L, close_signature = pg_temp.sig('val.protocol', %L, 'approved')$$, tst.v('b'), tst.v('p')), 'passed run', 'a retest is needed before acceptance');

-- the retest passes
SELECT pg_temp.as_user('c');
INSERT INTO val.run (script_id, tester_id, environment) VALUES (tst.v('s')::uuid, core.current_user_id(), 'Validation, release 1.4');
INSERT INTO tst.var SELECT 'r2', id::text FROM val.run WHERE run_no = 2;
INSERT INTO val.run_step (run_id, step_seq, actual, result, recorded_by) VALUES
  (tst.v('r2')::uuid, 1, 'DEV-0002 given', 'pass', core.current_user_id()), (tst.v('r2')::uuid, 2, 'Closed and signed', 'pass', core.current_user_id());
UPDATE val.run SET status = 'passed', execute_signature = pg_temp.sig('val.run', tst.v('r2'), 'executed') WHERE id = tst.v('r2')::uuid;
SELECT pg_temp.as_user('b');
UPDATE val.protocol SET status = 'closed', result = 'accepted', conclusion = 'All scripts passed; TD-01 resolved and retested',
  closed_by = core.current_user_id(), close_signature = pg_temp.sig('val.protocol', tst.v('p'), 'approved');
SELECT tst.ok((SELECT status = 'closed' AND result = 'accepted' FROM val.protocol), 'QA accepts the PQ with a signature');
SELECT tst.raises($$UPDATE val.protocol SET result = 'not_accepted'$$, 'stays as it is', 'a closed protocol stays');
SELECT set_config('app.reason', '', false);
SELECT tst.ok((SELECT ok FROM audit.verify_chain(core.current_tenant())), 'audit chain verifies after validation work');
RESET ROLE;

\ir report.sql
