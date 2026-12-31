-- Document layout and the scheduled worker's access.
\set ON_ERROR_STOP 1
\pset tuples_only on
\pset format unaligned
\ir helpers.sql

SET ROLE ardva_platform;
INSERT INTO tst.var VALUES ('t', core.provision_tenant('ALPHA', 'Demo Company Alpha (test)', 'cloud', 'pharma',
  'Africa/Nairobi', true, 'admin.alpha', 'Alpha Admin', 'a@alpha.test', 'scrypt$x', 'Test Staff'));
INSERT INTO tst.var VALUES ('t2', core.provision_tenant('BETA', 'Demo Company Beta (test)', 'cloud', 'pharma',
  'Africa/Nairobi', true, 'admin.beta', 'Beta Admin', 'b@beta.test', 'scrypt$y', 'Test Staff'));
UPDATE platform.tenant SET status = 'suspended' WHERE code = 'BETA';
RESET ROLE;

SET ROLE ardva_app;
SELECT tst.raises('SELECT * FROM core.worker_tenants()', 'permission denied', 'the application cannot list companies');
RESET ROLE;

SET ROLE ardva_worker;
SELECT tst.ok((SELECT count(*) FROM core.worker_tenants()) = 1, 'the worker lists active companies only');
SELECT tst.ok((SELECT count(*) FROM core.app_user) = 0, 'the worker sees no company records without a company set');
SELECT set_config('app.tenant_id', tst.v('t'), false);
SELECT tst.ok((SELECT count(*) FROM core.app_user) = 1, 'with a company set, the worker sees only that company');
SELECT tst.raises($$UPDATE audit.audit_event SET reason = 'x'$$, 'permission denied', 'the worker cannot change the audit trail');
RESET ROLE;

SET ROLE ardva_app;
SELECT set_config('app.tenant_id', tst.v('t'), false);
SELECT set_config('app.user_id', (SELECT id::text FROM core.app_user), false);
INSERT INTO docs.layout (display_name) SELECT name FROM platform.tenant;
SELECT tst.raises($$UPDATE docs.layout SET footer_text = 'Form DOC-01'$$, 'reason is required', 'changing the layout needs a reason');
SELECT set_config('app.reason', 'Company header', false);
UPDATE docs.layout SET footer_text = 'Form DOC-01';
SELECT tst.ok(EXISTS (SELECT 1 FROM audit.audit_event WHERE table_name = 'docs.layout' AND action = 'UPDATE'),
  'layout changes are in the audit trail');
SELECT tst.ok(core.add_module_roles('documents') = 11, 'module roles are still added once');
RESET ROLE;

\ir report.sql
