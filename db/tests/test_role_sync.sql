-- Role sync: a company that switched a module on before a release gets the release's new template
-- permissions and roles added, and keeps what it changed itself.
\set ON_ERROR_STOP 1
\pset tuples_only on
\pset format unaligned
\ir helpers.sql

SET ROLE ardva_platform;
INSERT INTO tst.var VALUES ('t', core.provision_tenant('ALPHA', 'Demo Company Alpha (test)', 'cloud', 'pharma',
  'Africa/Nairobi', true, 'admin.alpha', 'Alpha Admin', 'a@alpha.test', 'scrypt$x', 'Test Staff'));
RESET ROLE;
SET ROLE ardva_app;
SELECT set_config('app.tenant_id', tst.v('t'), false);
SELECT set_config('app.user_id', (SELECT id::text FROM core.app_user WHERE username = 'admin.alpha'), false);
SELECT set_config('app.reason', 'Test', false);
SELECT tst.raises($$SELECT core.sync_module_roles('analytics')$$, 'switched off', 'no sync for a module that is off');
UPDATE core.tenant_module SET enabled = true WHERE module_code = 'analytics';
SELECT core.add_module_roles('analytics');
-- as if the company had switched analytics on before the report roles and before report.prepare was in report_author
UPDATE core.role SET permissions = array_remove(permissions, 'report.prepare') || ARRAY['analytics.read'] WHERE code = 'report_author';
UPDATE core.role SET permissions = array_append(permissions, 'docs.read') WHERE code = 'kpi_owner';
RESET ROLE;
INSERT INTO platform.role_template (code, name, description, permissions, module_code)
VALUES ('test_release_role', 'Release role (test)', 'Added by a later release', ARRAY['analytics.read'], 'analytics');
SET ROLE ardva_app;
SELECT tst.ok((SELECT array_agg(role_code || ':' || array_to_string(missing, '+') || ':' || new_role ORDER BY role_code)
                 FROM core.module_role_gaps('analytics')) = ARRAY['report_author:report.prepare:false', 'test_release_role:analytics.read:true'],
  'the gaps list the missing permission and the new role, nothing else');
SELECT set_config('app.reason', '', false);
SELECT tst.raises($$SELECT core.sync_module_roles('analytics')$$, 'needs a reason', 'a sync needs a reason');
SELECT set_config('app.reason', 'Release 1.3 role sync', false);
SELECT tst.ok(core.sync_module_roles('analytics') = 2, 'one role extended and one role added');
SELECT tst.ok((SELECT 'report.prepare' = ANY (permissions) FROM core.role WHERE code = 'report_author'), 'the missing permission is added');
SELECT tst.ok((SELECT 'docs.read' = ANY (permissions) FROM core.role WHERE code = 'kpi_owner'), 'what the company added stays');
SELECT tst.ok(NOT EXISTS (SELECT 1 FROM core.module_role_gaps('analytics')), 'nothing left to sync');
SELECT tst.ok(core.sync_module_roles('analytics') = 0, 'a second sync changes nothing');
SELECT tst.ok((SELECT count(*) FROM audit.audit_event WHERE table_name = 'core.role' AND reason = 'Release 1.3 role sync') >= 2,
  'the sync is in the audit trail with its reason');
SELECT set_config('app.reason', '', false);
SELECT tst.ok((SELECT ok FROM audit.verify_chain(core.current_tenant())), 'audit chain verifies after the sync');
RESET ROLE;
DELETE FROM platform.role_template WHERE code = 'test_release_role';

\ir report.sql
