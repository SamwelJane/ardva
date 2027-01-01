-- Company identity, QMS settings, numbering by department, deputies: database rules (0036).
\set ON_ERROR_STOP 1
\pset tuples_only on
\pset format unaligned
\ir helpers.sql

SET ROLE ardva_platform;
INSERT INTO tst.var VALUES ('t2', core.provision_tenant('BETA', 'Demo Company Beta (test)', 'cloud', 'pharma', 'Africa/Nairobi', true, 'admin.beta', 'Beta Admin', 'b@beta.test', 'scrypt$x', 'Test Staff'));
INSERT INTO tst.var VALUES ('t', core.provision_tenant('ALPHA', 'Demo Company Alpha (test)', 'cloud', 'pharma', 'Africa/Nairobi', true, 'admin.alpha', 'Alpha Admin', 'a@alpha.test', 'scrypt$x', 'Test Staff'));
SELECT tst.raises('SELECT * FROM core.config_version', 'permission denied', 'platform console does not read the configuration tables directly');
RESET ROLE;
SET ROLE ardva_app;
SELECT set_config('app.tenant_id', tst.v('t'), false);
INSERT INTO tst.var SELECT 'a', id::text FROM core.app_user WHERE username = 'admin.alpha';
SELECT set_config('app.user_id', tst.v('a'), false), set_config('app.reason', 'Test', false);
INSERT INTO core.app_user (username, full_name, password_hash) VALUES ('bea.one', 'Bea One', 'scrypt$a'), ('cal.one', 'Cal One', 'scrypt$a'), ('dan.one', 'Dan One', 'scrypt$a');
INSERT INTO tst.var SELECT left(username, 1), id::text FROM core.app_user WHERE username IN ('bea.one', 'cal.one', 'dan.one');
INSERT INTO core.role_assignment (user_id, role_id) SELECT tst.v('b')::uuid, id FROM core.role WHERE code = 'config_reviewer';
INSERT INTO core.role_assignment (user_id, role_id) SELECT tst.v('c')::uuid, id FROM core.role WHERE code = 'qa_head';
CREATE FUNCTION pg_temp.as_user(k text) RETURNS void LANGUAGE sql AS $$ SELECT set_config('app.user_id', tst.v(k), false) $$;
CREATE FUNCTION pg_temp.sig(tbl text, rec text, meaning text) RETURNS uuid LANGUAGE sql AS $$
  INSERT INTO core.e_signature (record_table, record_id, record_version, meaning, signer_user_id, signer_username, signer_name,
    content_sha256, auth_method) VALUES (tbl, rec, (SELECT count(*) + 1 FROM core.e_signature), meaning, core.current_user_id(), '', '',
    repeat('a', 64), 'password') RETURNING id $$;

INSERT INTO core.site (code, name, address) VALUES ('NBO', 'Nairobi plant', 'Enterprise Road');
INSERT INTO tst.var SELECT 'site', id::text FROM core.site;
INSERT INTO core.department (code, name, site_id) VALUES ('QA', 'Quality assurance', tst.v('site')::uuid), ('QC', 'Quality control', tst.v('site')::uuid);
INSERT INTO tst.var SELECT code, id::text FROM core.department;

-- ---- numbering
SELECT tst.raises($$INSERT INTO core.number_sequence (key, pattern, reset_yearly) VALUES ('lb', 'LOG/{NNN}', true)$$, 'need the year', 'a yearly restart needs the year in the number');
SELECT tst.raises($$INSERT INTO core.number_sequence (key, pattern, reset_yearly, counter_scope) VALUES ('lb', 'LOG/{NNN}', false, 'department')$$, 'needs {DEPT}', 'counting by department needs the department in the number');
INSERT INTO core.number_sequence (key, pattern, reset_yearly, counter_scope) VALUES ('lb', '{DEPT}/LOG/{NNN}/{YYYY}', true, 'department');
SELECT tst.ok(core.issue_number('lb', tst.v('QA')::uuid) = 'QA/LOG/001/' || to_char(now(), 'YYYY'), 'the department code is in the number');
SELECT tst.ok(core.issue_number('lb', tst.v('QA')::uuid) LIKE 'QA/LOG/002/%', 'the next one follows');
SELECT tst.ok(core.issue_number('lb', tst.v('QC')::uuid) LIKE 'QC/LOG/001/%', 'each department counts for itself');
SELECT tst.raises($$SELECT core.issue_number('lb')$$, 'choose the department', 'no department, no number');
INSERT INTO core.number_sequence (key, pattern, reset_yearly) VALUES ('plain', '{CO}-{SITE}-{SEQ:4}', false);
SELECT tst.ok(core.issue_number('plain', tst.v('QA')::uuid) = 'ALPHA-NBO-0001', 'company and site codes; the site comes from the department');

-- ---- identity: nothing controlled until the company has an approved identity
UPDATE core.site SET address = 'Enterprise Road 1' WHERE id = tst.v('site')::uuid;
SELECT tst.ok(core.identity_now(NULL, tst.v('QA')::uuid) -> 'company' ->> 'legal_name' = 'Demo Company Alpha (test)', 'before that the identity is the name the company was set up with');
CREATE FUNCTION pg_temp.propose(k text, s text, bv int, b jsonb, a jsonb, num text) RETURNS uuid LANGUAGE sql AS $$
  INSERT INTO core.config_change (number, kind, subject, title, base_version, before, after, reason, impact, effective_on)
  VALUES (num, k, s, 'Change of ' || k, bv, b, a, 'New registration', 'Every new document carries it', current_date) RETURNING id $$;
INSERT INTO tst.var SELECT 'c1', pg_temp.propose('company', 'company', 0, '{}', '{"legal_name": "Alpha Pharma Limited"}', 'CFG-1');
SELECT tst.raises($$INSERT INTO core.config_version (kind, subject, version_no, content, basis) VALUES ('company', 'company', 1, '{}', 'change')$$, 'permission denied', 'a version is only made by an approved change');
SELECT tst.raises($$UPDATE core.config_change SET status = 'in_approval'$$, 'signs the change', 'the proposer signs');
SELECT tst.raises(format($$UPDATE core.config_change SET status = 'in_approval', submit_signature = %L$$, pg_temp.sig('core.config_change', tst.v('c1'), 'authored')), 'at least one approval', 'no approval step, no submission');
INSERT INTO core.config_step (change_id, step_no, label, meaning) VALUES (tst.v('c1')::uuid, 1, 'Reviewed by', 'reviewed'), (tst.v('c1')::uuid, 2, 'Approved by', 'approved');
UPDATE core.config_change SET status = 'in_approval', submit_signature = pg_temp.sig('core.config_change', tst.v('c1'), 'authored') WHERE id = tst.v('c1')::uuid;
SELECT tst.raises($$UPDATE core.config_change SET after = '{"legal_name": "Other"}'$$, 'not edited', 'a submitted change is locked');
INSERT INTO tst.var SELECT 's' || step_no, id::text FROM core.config_step;
CREATE FUNCTION pg_temp.sgn(k text, m text) RETURNS void LANGUAGE sql AS $$
  UPDATE core.config_step SET status = 'signed', signed_by = core.current_user_id(), signature_id = pg_temp.sig('core.config_step', tst.v(k), m) WHERE id = tst.v(k)::uuid $$;
SELECT tst.raises($$SELECT pg_temp.sgn('s1', 'reviewed')$$, 'proposed the change', 'the proposer does not review');
SELECT pg_temp.as_user('b');
SELECT tst.raises($$SELECT pg_temp.sgn('s2', 'approved')$$, 'earlier step', 'steps go in order');
SELECT pg_temp.sgn('s1', 'reviewed');
SELECT tst.raises($$SELECT pg_temp.sgn('s2', 'approved')$$, 'different person', 'one person does not sign two steps');
SELECT tst.raises($$UPDATE core.config_change SET status = 'approved'$$, 'every step', 'not approved while a step waits');
SELECT pg_temp.as_user('d');
SELECT tst.raises($$SELECT pg_temp.sgn('s2', 'approved')$$, 'another person or role', 'no permission, no approval');
SELECT pg_temp.as_user('c');
SELECT pg_temp.sgn('s2', 'approved');
UPDATE core.config_change SET status = 'approved' WHERE id = tst.v('c1')::uuid;
SELECT tst.raises($$UPDATE core.config_change SET status = 'effective'$$, 'config_activate', 'a change does not become effective by itself');
SELECT tst.ok(core.config_activate(tst.v('c1')::uuid, 'Certificate of change checked') = 1, 'the first version');
SELECT tst.ok(core.identity_now(NULL, tst.v('QA')::uuid) -> 'company' ->> 'legal_name' = 'Alpha Pharma Limited', 'pages made from now on carry the new name');
SELECT tst.ok((SELECT name = 'Alpha Pharma Limited' FROM platform.tenant), 'and so does the company record');
SELECT tst.raises($$UPDATE core.config_version SET content = '{}'$$, 'permission denied', 'versions are never edited');

-- ---- sites and departments follow
SELECT pg_temp.as_user('a');
SELECT tst.raises($$UPDATE core.site SET address = 'Elsewhere'$$, 'controlled identity change', 'a site address no longer changes directly');
SELECT tst.raises($$UPDATE core.department SET code = 'QX' WHERE code = 'QC'$$, 'controlled identity change', 'nor a department code');
UPDATE core.department SET head_id = tst.v('c')::uuid WHERE code = 'QA';
SELECT tst.raises($$UPDATE core.department SET parent_id = id WHERE code = 'QA'$$, 'own', 'a department is not its own parent');
SELECT tst.ok(core.in_department(tst.v('c')::uuid, tst.v('QA')::uuid), 'the head belongs to the department');

-- ---- QMS settings drive numbering and deadlines
CREATE FUNCTION pg_temp.through(k text, s text, bv int, a jsonb, num text) RETURNS void LANGUAGE plpgsql AS $$
DECLARE c uuid; i int;
BEGIN
  PERFORM pg_temp.as_user('a');
  c := pg_temp.propose(k, s, bv, '{}', a, num);
  INSERT INTO core.config_step (change_id, step_no, label, meaning) VALUES (c, 1, 'Approved by', 'approved');
  UPDATE core.config_change SET status = 'in_approval', submit_signature = pg_temp.sig('core.config_change', c::text, 'authored') WHERE id = c;
  PERFORM pg_temp.as_user('c');
  UPDATE core.config_step SET status = 'signed', signed_by = core.current_user_id(), signature_id = pg_temp.sig('core.config_step', id::text, 'approved') WHERE change_id = c;
  UPDATE core.config_change SET status = 'approved' WHERE id = c;
  PERFORM core.config_activate(c, 'Put in place');
END $$;
SELECT pg_temp.through('qms_settings', 'qms', 0, '{"numbering": {"plain": {"pattern": "QMS-{SEQ:3}"}}, "classes": {"deviation": [{"code": "major", "n": 30, "unit": "days"}]}}', 'CFG-2');
SELECT tst.ok(core.next_number('plain') = 'QMS-002', 'the new pattern counts on; nothing already issued changes');
SELECT tst.raises($$UPDATE core.number_sequence SET pattern = 'X-{SEQ}' WHERE key = 'plain'$$, 'approved QMS settings', 'approved numbering is not edited directly');
SELECT tst.ok(core.qms_deadline('deviation', 'major', '2026-01-01') = '2026-01-31', 'thirty days for a major deviation');
SELECT tst.raises($$SELECT pg_temp.through('qms_settings', 'qms', 0, '{"numbering": {}}', 'CFG-3')$$, 'another version', 'a change written against an old version is not put into effect');
INSERT INTO quality.deviation (number, title, description, category, department_id, occurred_at, discovered_at, immediate_action, reported_by)
  VALUES ('DEV-1', 'Oven too hot', 'The drying oven ran above its limit', 'equipment', tst.v('QA')::uuid, now(), now(), 'Stopped the oven', core.current_user_id());
SELECT tst.ok((SELECT settings_version = 1 AND company_version = 1 FROM core.record_context WHERE record_table = 'quality.deviation'), 'the deviation remembers the settings it was made under');

-- ---- deputies
SELECT pg_temp.as_user('c');
SELECT tst.raises(format($$INSERT INTO core.delegation (principal_id, deputy_id, permissions, starts_on, ends_on, reason) VALUES (%L, %L, '{users.manage}', current_date, current_date, 'Leave')$$, tst.v('a'), tst.v('d')), 'their own deputy', 'nobody names a deputy for someone else');
SELECT tst.raises(format($$INSERT INTO core.delegation (principal_id, deputy_id, permissions, starts_on, ends_on, reason) VALUES (%L, %L, '{docs.approve}', current_date, current_date, 'Leave')$$, tst.v('c'), tst.v('d')), 'cannot be given', 'nobody gives what they do not have');
INSERT INTO core.delegation (principal_id, deputy_id, permissions, starts_on, ends_on, reason) VALUES (tst.v('c')::uuid, tst.v('d')::uuid, '{config.approve}', current_date, current_date + 10, 'Annual leave');
SELECT tst.ok(NOT EXISTS (SELECT 1 FROM core.user_permissions(tst.v('d')::uuid) WHERE permission = 'config.approve'), 'not before the deputy accepts');
SELECT tst.raises($$UPDATE core.delegation SET status = 'accepted'$$, 'the deputy accepts', 'nobody accepts for them');
SELECT pg_temp.as_user('d');
UPDATE core.delegation SET status = 'accepted';
SELECT tst.ok(EXISTS (SELECT 1 FROM core.user_permissions(tst.v('d')::uuid) WHERE permission = 'config.approve'), 'then the deputy may approve');
SELECT tst.ok(core.may_sign_step(tst.v('d')::uuid, 'approved', 'qa_head', NULL, 'config.review', 'config.approve'), 'also where the step asks for the role');
UPDATE core.delegation SET status = 'revoked', revoked_by = core.current_user_id(), revoked_reason = 'Back early';
SELECT tst.ok(NOT EXISTS (SELECT 1 FROM core.user_permissions(tst.v('d')::uuid) WHERE permission = 'config.approve'), 'until it ends');

-- ---- another company sees none of it
SELECT set_config('app.tenant_id', tst.v('t2'), false);
SELECT tst.ok((SELECT count(*) FROM core.config_version) + (SELECT count(*) FROM core.config_change) + (SELECT count(*) FROM core.delegation) + (SELECT count(*) FROM core.number_counter) = 0, 'another company sees no configuration');
SELECT set_config('app.user_id', '', false);
SELECT tst.raises(format($$SELECT core.config_activate(%L, 'Try it')$$, tst.v('c1')), 'not found', 'nor can it put another company''s change into effect');
\ir report.sql
