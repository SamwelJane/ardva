-- The Ardva console: what staff may see and do, and what stays with the company (0039).
\set ON_ERROR_STOP 1
\pset tuples_only on
\pset format unaligned
\ir helpers.sql

SET ROLE ardva_platform;
INSERT INTO tst.var VALUES ('t', core.provision_tenant('ALPHA', 'Demo Company Alpha (test)', 'cloud', 'pharma', 'Africa/Nairobi', true, 'admin.alpha', 'Alpha Admin', 'a@alpha.test', 'scrypt$x', 'Test Staff'));
INSERT INTO tst.var VALUES ('t2', core.provision_tenant('BETA', 'Demo Company Beta (test)', 'cloud', 'pharma', 'Africa/Nairobi', true, 'admin.beta', 'Beta Admin', 'b@beta.test', 'scrypt$x', 'Test Staff'));
INSERT INTO platform.staff (email, full_name, password_hash, role) VALUES ('root@ardva.example', 'Root', 'scrypt$x', 'support');
SELECT tst.ok((SELECT role = 'super_admin' FROM platform.staff), 'the first member of staff is the super administrator');
INSERT INTO platform.staff (email, full_name, password_hash, role) VALUES ('tpl@ardva.example', 'Tina', 'scrypt$x', 'templates'), ('sup@ardva.example', 'Sam', 'scrypt$x', 'support'), ('con@ardva.example', 'Connie', 'scrypt$x', 'consultant'), ('tp2@ardva.example', 'Tom', 'scrypt$x', 'templates');
INSERT INTO tst.var SELECT split_part(email, '@', 1), id::text FROM platform.staff;
CREATE FUNCTION pg_temp.as_staff(k text) RETURNS void LANGUAGE sql AS $$ SELECT set_config('app.staff_id', tst.v(k), false) $$;

-- ---- staff accounts
SELECT pg_temp.as_staff('sup');
SELECT tst.raises($$INSERT INTO platform.staff (email, full_name, password_hash, role) VALUES ('x@ardva.example', 'X', 'scrypt$x', 'super_admin')$$, 'super administrator', 'support does not add staff');
SELECT tst.raises($$UPDATE platform.staff SET role = 'super_admin' WHERE id = platform.current_staff()$$, 'super administrator', 'nor give itself a role');
SELECT pg_temp.as_staff('root');
SELECT tst.raises($$UPDATE platform.staff SET role = 'support' WHERE id = platform.current_staff()$$, 'their own role', 'a super administrator does not change their own');

-- ---- companies
SELECT tst.ok((SELECT count(*) FROM platform.tenant) = 2, 'the super administrator sees every company');
SELECT pg_temp.as_staff('con');
SELECT tst.ok((SELECT count(*) FROM platform.tenant) = 0, 'a consultant sees none until assigned');
SELECT tst.raises(format($$SELECT platform.company_setup(%L)$$, tst.v('t')), 'not assigned', 'not by asking for it either');
SELECT pg_temp.as_staff('root');
INSERT INTO platform.staff_company (staff_id, tenant_id, purpose, ends_on, created_by) VALUES (tst.v('con')::uuid, tst.v('t')::uuid, 'Setting up the logbooks', current_date + 30, platform.current_staff());
SELECT pg_temp.as_staff('con');
SELECT tst.ok((SELECT array_agg(code) FROM platform.tenant) = '{ALPHA}', 'then the one they were assigned to');
SELECT tst.raises('SELECT * FROM docs.document', 'permission denied', 'never its documents');
SELECT tst.raises('SELECT * FROM quality.deviation', 'permission denied', 'nor its quality records');
SELECT tst.raises('SELECT * FROM logbook.entry', 'permission denied', 'nor its logbook entries');
SELECT tst.raises($$UPDATE logbook.template SET status = 'effective'$$, 'permission denied', 'nor approves a format');
SELECT tst.raises($$INSERT INTO core.e_signature (record_table, record_id, record_version, meaning, signer_user_id, signer_username, signer_name, content_sha256, auth_method) VALUES ('x', 'x', 1, 'approved', gen_random_uuid(), '', '', repeat('a', 64), 'password')$$, 'permission denied', 'nor signs for anybody');

-- ---- entitlements
SELECT pg_temp.as_staff('root');
INSERT INTO platform.entitlement (tenant_id, module_code, allowed, reason, changed_by) VALUES (tst.v('t')::uuid, 'analytics', false, 'Not in the agreement', platform.current_staff());
RESET ROLE;
SET ROLE ardva_app;
SELECT set_config('app.tenant_id', tst.v('t'), false), set_config('app.staff_id', '', false), set_config('app.reason', 'Test', false);
INSERT INTO tst.var SELECT 'a', id::text FROM core.app_user WHERE username = 'admin.alpha';
SELECT set_config('app.user_id', tst.v('a'), false);
SELECT tst.raises($$UPDATE core.tenant_module SET enabled = true WHERE module_code = 'analytics'$$, 'agreement', 'a module outside the agreement is not switched on');
SELECT tst.raises($$UPDATE platform.entitlement SET allowed = true$$, 'permission denied', 'the company does not change its own agreement');

-- ---- requests and adaptations
INSERT INTO platform.logbook_request (tenant_id, kind, title, description, reason, requested_by, requested_by_name) VALUES (tst.v('t')::uuid, 'new', 'Alcohol log', 'A daily record of alcohol', 'Excise', core.current_user_id(), 'Alpha Admin');
INSERT INTO tst.var SELECT 'q', id::text FROM platform.logbook_request;
SELECT tst.raises($$UPDATE platform.logbook_request SET status = 'approved'$$, '.', 'a company does not skip the steps');
UPDATE platform.logbook_request SET status = 'submitted', submitted_at = now();
SELECT tst.raises($$UPDATE platform.logbook_request SET title = 'Something else'$$, 'draft', 'a request that was sent is not rewritten');
RESET ROLE;
SET ROLE ardva_platform;
SELECT set_config('app.user_id', '', false), set_config('app.tenant_id', '', false), pg_temp.as_staff('tpl');
UPDATE platform.logbook_request SET status = 'received';
SELECT tst.raises($$UPDATE platform.logbook_request SET status = 'in_development'$$, '.', 'Ardva does not skip the review');
UPDATE platform.logbook_request SET status = 'under_review';
UPDATE platform.logbook_request SET status = 'accepted';
UPDATE platform.logbook_request SET status = 'in_development';
INSERT INTO platform.adaptation (tenant_id, request_id, name, columns, original, created_by, created_by_name) VALUES (tst.v('t')::uuid, tst.v('q')::uuid, 'Alcohol log', '[{"key":"d","label":"Date","type":"date"}]', '{}', platform.current_staff(), 'Tina');
SELECT tst.raises($$UPDATE platform.adaptation SET status = 'approved'$$, 'only the company', 'Ardva does not approve its own work for a company');
SELECT tst.raises($$UPDATE platform.logbook_request SET status = 'approved'$$, '.', 'nor its request');
UPDATE platform.adaptation SET status = 'submitted', submitted_at = now(), submitted_by_name = 'Tina';
SELECT tst.raises($$UPDATE platform.adaptation SET name = 'Another name'$$, 'not edited', 'what the company looks at does not change under its eyes');
SELECT tst.raises($$DELETE FROM platform.request_event$$, 'permission denied|cannot|not be', 'nothing said is taken back');
SELECT pg_temp.as_staff('sup');
SELECT tst.raises(format($$INSERT INTO platform.adaptation (tenant_id, name, columns, original, created_by, created_by_name) VALUES (%L, 'Mine', '[{"key":"d"}]', '{}', platform.current_staff(), 'Sam')$$, tst.v('t')), '.', 'support prepares no logbooks');
SELECT pg_temp.as_staff('con');
SELECT tst.ok((SELECT count(*) FROM platform.logbook_request) = 1, 'the consultant of the company sees its request');
SELECT pg_temp.as_staff('root');
UPDATE platform.staff_company SET active = false;
SELECT pg_temp.as_staff('con');
SELECT tst.ok((SELECT count(*) FROM platform.logbook_request) + (SELECT count(*) FROM platform.adaptation) = 0, 'and not after the assignment ends');
RESET ROLE;
SET ROLE ardva_app;
SELECT set_config('app.staff_id', '', false), set_config('app.tenant_id', tst.v('t2'), false);
SELECT tst.ok((SELECT count(*) FROM platform.logbook_request) + (SELECT count(*) FROM platform.adaptation) + (SELECT count(*) FROM platform.agreement) + (SELECT count(*) FROM platform.entitlement) = 0, 'another company sees no requests, adaptations or agreements');
\ir report.sql
