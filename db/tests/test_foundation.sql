-- Foundation database tests: tenancy, platform separation, audit trail,
-- signatures, numbering. Run by db/tests/run.sh on a freshly migrated database.
-- Each check records one row in tst.result; the runner prints them.
\set ON_ERROR_STOP 1
\pset tuples_only on
\pset format unaligned

\ir helpers.sql


-- Password hashes here are placeholders: the database never checks passwords.
-- ===========================================================================
-- 1. Provisioning by the platform console
-- ===========================================================================
SET ROLE ardva_platform;
INSERT INTO tst.var VALUES ('ta', core.provision_tenant('ALPHA', 'Demo Company Alpha (test)', 'cloud', 'pharma',
  'Africa/Nairobi', true, 'admin.alpha', 'Alpha Administrator', 'admin@alpha.test', 'scrypt$x', 'Test Staff'));
INSERT INTO tst.var VALUES ('tb', core.provision_tenant('BETA', 'Demo Company Beta (test)', 'on_premise', 'pharma',
  'Africa/Nairobi', true, 'admin.beta', 'Beta Administrator', 'admin@beta.test', 'scrypt$y', 'Test Staff'));
SELECT tst.ok((SELECT count(*) FROM platform.tenant) = 2, 'platform console sees both companies');
SELECT tst.raises('SELECT * FROM core.app_user', 'permission denied', 'platform console cannot read company users');
SELECT tst.raises('SELECT * FROM audit.audit_event', 'permission denied', 'platform console cannot read the audit trail');
SELECT tst.raises('SELECT * FROM core.e_signature', 'permission denied', 'platform console cannot read signatures');
SELECT tst.raises($$SELECT core.provision_tenant('GAMMA','Gamma','cloud','pharma','UTC',false,'adm','Adm X','a@b.co','h','')$$,
  'must be named', 'provisioning needs a named Ardva staff member');
RESET ROLE;

-- ===========================================================================
-- 2. Module catalogue: seven modules, the foundation is not one of them
-- ===========================================================================
SELECT tst.ok((SELECT count(*) FROM platform.module) = 7, 'seven modules in the catalogue');
SELECT tst.ok(NOT EXISTS (SELECT 1 FROM platform.module WHERE code ILIKE '%found%' OR name ILIKE '%found%'),
  'the foundation is not listed as a module');

-- ===========================================================================
-- 3. Tenancy with row-level security
-- ===========================================================================
SET ROLE ardva_app;
SELECT tst.ok((SELECT count(*) FROM core.app_user) = 0, 'no company set: no rows visible');
SELECT tst.ok((SELECT count(*) FROM platform.tenant) = 0, 'no company set: no company visible');

SELECT set_config('app.tenant_id', tst.v('ta'), false);
SELECT tst.ok((SELECT count(*) FROM core.app_user) = 1, 'company A sees only its own user');
SELECT tst.ok((SELECT username FROM core.app_user) = 'admin.alpha', 'company A sees its administrator');
SELECT tst.ok((SELECT count(*) FROM platform.tenant) = 1 AND (SELECT code FROM platform.tenant) = 'ALPHA',
  'company A sees only its own company row');
SELECT tst.ok((SELECT count(*) FROM core.tenant_module) = 7 AND NOT EXISTS (SELECT 1 FROM core.tenant_module WHERE enabled),
  'new company has seven module switches, all off');
SELECT tst.ok((SELECT count(*) FROM core.role WHERE is_system) = 5, 'new company has the five standard roles');
SELECT tst.ok(EXISTS (SELECT 1 FROM core.user_permissions((SELECT id FROM core.app_user)) WHERE permission = 'users.manage'),
  'first administrator holds users.manage');

INSERT INTO tst.var VALUES ('ua', (SELECT id::text FROM core.app_user WHERE username = 'admin.alpha'));
SELECT set_config('app.user_id', tst.v('ua'), false);

SELECT tst.raises(format($$INSERT INTO core.department (tenant_id, code, name) VALUES (%L, 'QA', 'Quality')$$, tst.v('tb')),
  'row-level security', 'company A cannot write a row for company B');
INSERT INTO core.department (code, name) VALUES ('QA', 'Quality assurance'), ('PRD', 'Production');
SELECT tst.raises(format($$UPDATE core.department SET tenant_id = %L WHERE code = 'QA'$$, tst.v('tb')),
  'row-level security', 'company A cannot move a row to company B');

SELECT set_config('app.tenant_id', tst.v('tb'), false);
SELECT set_config('app.user_id', '', false);
SELECT tst.ok((SELECT count(*) FROM core.department) = 0, 'company B does not see company A departments');
SELECT tst.raises($$INSERT INTO core.department (code, name) VALUES ('QA', 'Quality')$$,
  'signed-in user or a named actor', 'a change without a user or actor is refused');

-- ===========================================================================
-- 4. Audit trail: capture, reasons, no deletes, append-only
-- ===========================================================================
SELECT set_config('app.tenant_id', tst.v('ta'), false);
SELECT set_config('app.user_id', tst.v('ua'), false);
SELECT tst.ok(EXISTS (SELECT 1 FROM audit.audit_event WHERE actor = 'Ardva platform: Test Staff' AND table_name = 'core.app_user'),
  'provisioning is in the audit trail under the staff name');
SELECT tst.ok(EXISTS (SELECT 1 FROM audit.audit_event WHERE table_name = 'core.department' AND action = 'INSERT'
  AND changes -> 'name' ->> 'new' = 'Quality assurance' AND actor LIKE 'admin.alpha (%'), 'department creation captured with the user');

SELECT tst.raises($$UPDATE core.app_user SET full_name = 'Alpha Admin' WHERE username = 'admin.alpha'$$,
  'reason is required', 'changing a person without a reason is refused');
SELECT set_config('app.reason', 'Name corrected to match HR record', false);
UPDATE core.app_user SET full_name = 'Alpha Admin' WHERE username = 'admin.alpha';
SELECT tst.ok(EXISTS (SELECT 1 FROM audit.audit_event WHERE action = 'UPDATE' AND table_name = 'core.app_user'
  AND changes -> 'full_name' ->> 'old' = 'Alpha Administrator' AND changes -> 'full_name' ->> 'new' = 'Alpha Admin'
  AND reason = 'Name corrected to match HR record'), 'update captured with old value, new value and reason');
SELECT tst.ok((SELECT row_version FROM core.app_user WHERE username = 'admin.alpha') = 2, 'row version increases on update');

SELECT set_config('app.reason', 'Password changed by the user', false);
UPDATE core.app_user SET password_hash = 'scrypt$new' WHERE username = 'admin.alpha';
SELECT tst.ok(EXISTS (SELECT 1 FROM audit.audit_event WHERE changes -> 'password_hash' ->> 'changed' = 'true')
  AND NOT EXISTS (SELECT 1 FROM audit.audit_event WHERE changes::text LIKE '%scrypt$new%'),
  'password change is recorded without the hash');
SELECT set_config('app.reason', '', false);

SELECT tst.ok(
  (SELECT count(*) FROM audit.audit_event) =
  (SELECT count(*) FROM audit.audit_event WHERE true) AND
  NOT EXISTS (SELECT 1 FROM (SELECT count(*) c FROM audit.audit_event WHERE tenant_id <> core.current_tenant()) x WHERE c > 0),
  'company A reads only its own audit events');

UPDATE core.app_user SET failed_attempts = 1 WHERE username = 'admin.alpha';
SELECT tst.ok(NOT EXISTS (SELECT 1 FROM audit.audit_event WHERE changes ? 'failed_attempts'),
  'bookkeeping-only updates are not audited and need no reason');

SELECT tst.raises($$DELETE FROM core.department WHERE code = 'PRD'$$, 'permission denied|cannot be deleted', 'records cannot be deleted');
SELECT tst.raises($$UPDATE audit.audit_event SET reason = 'x'$$, 'permission denied', 'application cannot change audit events');
SELECT tst.raises($$DELETE FROM audit.audit_event$$, 'permission denied', 'application cannot delete audit events');
SELECT tst.raises($$INSERT INTO audit.audit_event (tenant_id, occurred_at, actor, action, prev_hash, hash)
  VALUES (core.current_tenant(), now(), 'x', 'INSERT', 'x', 'x')$$, 'permission denied', 'application cannot write audit events directly');
SELECT tst.raises($$SELECT audit.append('INSERT','core.x','1','{}',NULL,NULL)$$, 'permission denied', 'application cannot call the raw append');
SELECT tst.raises($$SELECT audit.log_event('UPDATE','core.app_user','1','{}',NULL)$$, 'cannot be logged directly',
  'row-change actions cannot be forged through log_event');
SELECT tst.ok(audit.log_event('SIGN_IN', 'auth', tst.v('ua'), '{"ip":"10.0.0.1"}', NULL) > 0, 'a sign-in event can be logged');
RESET ROLE;

SET ROLE ardva_owner;
SELECT set_config('app.tenant_id', tst.v('ta'), false);
SELECT tst.raises($$UPDATE audit.audit_event SET reason = 'x'$$, 'cannot be changed', 'the owner cannot change audit events');
SELECT tst.raises($$DELETE FROM audit.audit_event$$, 'cannot be changed', 'the owner cannot delete audit events');
SELECT tst.raises($$TRUNCATE audit.audit_event$$, 'cannot be changed', 'the owner cannot truncate the audit trail');
RESET ROLE;

-- ===========================================================================
-- 5. Hash chain verification and tamper detection
-- ===========================================================================
SET ROLE ardva_app;
SELECT set_config('app.tenant_id', tst.v('ta'), false);
SELECT tst.ok((SELECT ok FROM audit.verify_chain(core.current_tenant())), 'company A audit chain verifies');
SELECT tst.raises(format($$SELECT * FROM audit.verify_chain(%L)$$, tst.v('tb')), 'only verify its own', 'a company cannot verify another company''s chain');
SELECT tst.raises('SELECT * FROM audit.audit_event_default', 'permission denied', 'application cannot read partitions directly');
RESET ROLE;
SELECT tst.ok(NOT EXISTS (SELECT 1 FROM audit.audit_event_default), 'events land in monthly partitions, not the default one');

-- A database superuser can switch triggers off; the hash chain still exposes the change.
ALTER TABLE audit.audit_event DISABLE TRIGGER audit_event_no_update;
SET session_replication_role = replica;
UPDATE audit.audit_event SET reason = 'tampered'
 WHERE id = (SELECT min(id) FROM audit.audit_event WHERE tenant_id = tst.v('ta')::uuid AND action = 'UPDATE');
SET session_replication_role = origin;
ALTER TABLE audit.audit_event ENABLE TRIGGER audit_event_no_update;
SET ROLE ardva_app;
SELECT set_config('app.tenant_id', tst.v('ta'), false);
SELECT tst.ok((SELECT NOT ok AND first_bad_id IS NOT NULL FROM audit.verify_chain(core.current_tenant())),
  'a changed audit event is detected by the hash chain');
SELECT set_config('app.tenant_id', tst.v('tb'), false);
SELECT tst.ok((SELECT ok FROM audit.verify_chain(core.current_tenant())), 'company B chain is unaffected');
RESET ROLE;

-- ===========================================================================
-- 6. Electronic signatures
-- ===========================================================================
SET ROLE ardva_app;
SELECT set_config('app.tenant_id', tst.v('tb'), false);
INSERT INTO tst.var VALUES ('ub', (SELECT id::text FROM core.app_user WHERE username = 'admin.beta'));
SELECT set_config('app.user_id', tst.v('ub'), false);
INSERT INTO core.app_user (username, full_name, password_hash) VALUES ('qa.reviewer', 'QA Reviewer', 'scrypt$z');
INSERT INTO tst.var VALUES ('ub2', (SELECT id::text FROM core.app_user WHERE username = 'qa.reviewer'));

SELECT tst.raises(format($$INSERT INTO core.e_signature (record_table, record_id, record_version, meaning, signer_user_id,
  signer_username, signer_name, content_sha256, auth_method) VALUES ('quality.deviation','D1',1,'authored',%L,'x','x',repeat('a',64),'password')$$,
  tst.v('ub2')), 'signed-in person', 'nobody can sign in another person''s name');

INSERT INTO core.e_signature (record_table, record_id, record_version, meaning, signer_user_id, signer_username,
  signer_name, content_sha256, auth_method, reason)
VALUES ('quality.deviation', 'D1', 1, 'authored', tst.v('ub')::uuid, 'ignored', 'ignored', repeat('a', 64), 'password', 'Raised');
SELECT tst.ok((SELECT signer_name FROM core.e_signature WHERE meaning = 'authored') = 'Beta Administrator',
  'signer name is taken from the account, not from the request');

SELECT tst.raises(format($$INSERT INTO core.e_signature (record_table, record_id, record_version, meaning, signer_user_id,
  signer_username, signer_name, content_sha256, auth_method) VALUES ('quality.deviation','D1',1,'approved',%L,'x','x',repeat('a',64),'password')$$,
  tst.v('ub')), 'author of a record cannot approved', 'the author cannot approve their own record');

SELECT set_config('app.user_id', tst.v('ub2'), false);
INSERT INTO core.e_signature (record_table, record_id, record_version, meaning, signer_user_id, signer_username,
  signer_name, content_sha256, auth_method)
VALUES ('quality.deviation', 'D1', 1, 'approved', tst.v('ub2')::uuid, 'x', 'x', repeat('a', 64), 'password_totp');
SELECT tst.ok((SELECT count(*) FROM core.e_signature) = 2, 'a second person approves');
SELECT tst.ok(EXISTS (SELECT 1 FROM audit.audit_event a JOIN core.e_signature s ON s.id = a.signature_id
  WHERE a.action = 'SIGN' AND s.meaning = 'approved' AND a.changes ->> 'meaning' = 'approved'),
  'each signature is in the audit trail, linked by its id');
SELECT tst.raises($$UPDATE core.e_signature SET meaning = 'rejected'$$, 'permission denied', 'application cannot change a signature');
SELECT tst.raises($$DELETE FROM core.e_signature$$, 'permission denied', 'application cannot delete a signature');
RESET ROLE;
SET ROLE ardva_owner;
SELECT set_config('app.tenant_id', tst.v('tb'), false);
SELECT tst.raises($$UPDATE core.e_signature SET meaning = 'rejected'$$, 'cannot be changed', 'the owner cannot change a signature');
RESET ROLE;

SET ROLE ardva_app;
SELECT set_config('app.tenant_id', tst.v('tb'), false);
SELECT set_config('app.user_id', tst.v('ub'), false);
SELECT set_config('app.reason', 'Left the company', false);
UPDATE core.app_user SET status = 'disabled' WHERE username = 'qa.reviewer';
SELECT set_config('app.user_id', tst.v('ub2'), false);
SELECT tst.raises(format($$INSERT INTO core.e_signature (record_table, record_id, record_version, meaning, signer_user_id,
  signer_username, signer_name, content_sha256, auth_method) VALUES ('quality.deviation','D2',1,'reviewed',%L,'x','x',repeat('b',64),'password')$$,
  tst.v('ub2')), 'inactive or locked', 'a disabled account cannot sign');
SELECT set_config('app.reason', '', false);
RESET ROLE;

-- ===========================================================================
-- 7. Numbering, roles, files
-- ===========================================================================
SET ROLE ardva_app;
SELECT set_config('app.tenant_id', tst.v('ta'), false);
SELECT set_config('app.user_id', tst.v('ua'), false);
INSERT INTO core.number_sequence (key, pattern) VALUES ('quality.deviation', 'DEV-{YYYY}-{SEQ:4}');
SELECT tst.ok(core.next_number('quality.deviation') = 'DEV-' || to_char(now() AT TIME ZONE 'UTC', 'YYYY') || '-0001', 'first number');
SELECT tst.ok(core.next_number('quality.deviation') = 'DEV-' || to_char(now() AT TIME ZONE 'UTC', 'YYYY') || '-0002', 'second number');
SELECT tst.ok(core.format_number('{SEQ:3}/{YYYY}', 12345, '2027-03-01') = '12345/2027', 'a number longer than its width is not cut');
SELECT tst.raises($$SELECT core.next_number('nope.key')$$, 'no numbering', 'an unknown numbering key is refused');

SELECT tst.raises($$INSERT INTO core.role (code, name, permissions) VALUES ('bad', 'Bad', ARRAY['root.everything'])$$,
  'unknown permission', 'a role cannot hold an unknown permission');
INSERT INTO core.role (code, name, permissions) VALUES ('doc_controller', 'Document controller', ARRAY['files.upload']);
SELECT tst.ok(EXISTS (SELECT 1 FROM core.role WHERE code = 'doc_controller'), 'a company role with known permissions is accepted');

INSERT INTO core.file_object (sha256, size_bytes, content_type, original_name, storage_key, created_by)
VALUES (repeat('c', 64), 10, 'application/pdf', 'scan.pdf', 'alpha/2027/scan.pdf', tst.v('ua')::uuid);
SELECT tst.raises($$UPDATE core.file_object SET sha256 = repeat('d', 64)$$, 'file facts cannot be changed', 'file checksum cannot be changed');
SELECT set_config('app.reason', 'Legal hold for inspection', false);
UPDATE core.file_object SET legal_hold = true;
SELECT tst.ok((SELECT legal_hold FROM core.file_object), 'legal hold can be set with a reason');
SELECT set_config('app.reason', '', false);

SELECT tst.ok((SELECT ok FROM audit.verify_chain(core.current_tenant())) = false, 'tampered chain of company A stays flagged');
SELECT set_config('app.tenant_id', tst.v('tb'), false);
SELECT tst.ok((SELECT ok FROM audit.verify_chain(core.current_tenant())), 'company B chain verifies after signatures and changes');
RESET ROLE;

\ir report.sql
