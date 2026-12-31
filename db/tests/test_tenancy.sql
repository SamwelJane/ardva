-- Tenancy separation, checked over the whole catalogue (so a table added later cannot be forgotten):
--   * every table that holds tenant_id has row-level security switched on and forced, with a policy,
--     or no application role can touch it at all (audit partitions and the chain head are reached only
--     through their parent and the audit functions);
--   * with company B in context, no row of company A can be seen in any table, by the application or by the
--     reporting store;
--   * the platform console's role reads no company table.
\set ON_ERROR_STOP 1
\pset tuples_only on
\pset format unaligned
\ir helpers.sql

SET ROLE ardva_platform;
INSERT INTO tst.var VALUES ('a', core.provision_tenant('ALPHA', 'Company A (test)', 'cloud', 'pharma', 'Africa/Nairobi', true,
  'admin.alpha', 'Alpha Admin', 'a@alpha.test', 'scrypt$x', 'Test Staff'));
INSERT INTO tst.var VALUES ('b', core.provision_tenant('BETA', 'Company B (test)', 'cloud', 'pharma', 'Africa/Nairobi', true,
  'admin.beta', 'Beta Admin', 'b@beta.test', 'scrypt$x', 'Test Staff'));
RESET ROLE;

CREATE TEMP TABLE tenant_tables AS
SELECT c.oid, n.nspname || '.' || c.relname AS name, c.relrowsecurity AND c.relforcerowsecurity AS forced,
       (SELECT count(*) FROM pg_policy p WHERE p.polrelid = c.oid) AS policies, c.relispartition AS part
  FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
  JOIN pg_attribute a ON a.attrelid = c.oid AND a.attname = 'tenant_id' AND NOT a.attisdropped
 WHERE c.relkind IN ('r', 'p') AND n.nspname NOT IN ('pg_catalog', 'information_schema', 'platform');
GRANT SELECT ON tenant_tables TO PUBLIC;

SELECT tst.ok((SELECT count(*) FROM tenant_tables) >= 100, 'the catalogue lists the company tables (' || (SELECT count(*) FROM tenant_tables) || ')');
SELECT tst.ok(NOT EXISTS (SELECT 1 FROM tenant_tables t WHERE NOT (t.forced AND t.policies > 0)
                AND (has_table_privilege('ardva_app', t.oid, 'SELECT') OR has_table_privilege('ardva_app', t.oid, 'INSERT')
                     OR has_table_privilege('ardva_app', t.oid, 'UPDATE') OR has_table_privilege('ardva_reporting', t.oid, 'SELECT'))),
  'every company table the application or reporting store can reach has forced row-level security with a policy: '
  || coalesce((SELECT string_agg(name, ', ') FROM tenant_tables t WHERE NOT (t.forced AND t.policies > 0)
                AND (has_table_privilege('ardva_app', t.oid, 'SELECT') OR has_table_privilege('ardva_reporting', t.oid, 'SELECT'))), 'none missing'));
SELECT tst.ok(NOT EXISTS (SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                           WHERE c.relkind IN ('r', 'p', 'v') AND n.nspname NOT IN ('pg_catalog', 'information_schema', 'platform', 'pg_toast', 'tst')
                             AND n.nspname NOT LIKE 'pg_temp%'
                             AND has_table_privilege('ardva_platform', c.oid, 'SELECT')),
  'the platform console''s role reads no company table');

-- rows of company A, seen from company B
CREATE FUNCTION pg_temp.visible(role_name text, tenant text, other text) RETURNS text
LANGUAGE plpgsql AS $$
DECLARE t record; n bigint; leaks text := '';
BEGIN
  FOR t IN SELECT name, oid FROM tenant_tables WHERE NOT part AND has_table_privilege(role_name, oid, 'SELECT') LOOP
    EXECUTE format('SET LOCAL ROLE %I', role_name);
    PERFORM set_config('app.tenant_id', tenant, true);
    EXECUTE format('SELECT count(*) FROM %s WHERE tenant_id = %L', t.name, other) INTO n;
    RESET ROLE;
    IF n > 0 THEN leaks := leaks || t.name || ' '; END IF;
  END LOOP;
  RETURN leaks;
END $$;
SELECT tst.ok((SELECT count(*) FROM core.app_user WHERE tenant_id = tst.v('a')::uuid) > 0, 'company A has records');
BEGIN;
SELECT tst.ok(pg_temp.visible('ardva_app', tst.v('b'), tst.v('a')) = '', 'the application with company B in context sees no row of company A');
SELECT tst.ok(pg_temp.visible('ardva_reporting', tst.v('b'), tst.v('a')) = '', 'nor does the reporting store');
SELECT tst.ok(pg_temp.visible('ardva_app', '', tst.v('a')) = '', 'with no company in context nothing of company A is seen');
COMMIT;
SET ROLE ardva_app;
SELECT set_config('app.tenant_id', tst.v('b'), false);
SELECT set_config('app.user_id', (SELECT id::text FROM core.app_user WHERE username = 'admin.beta'), false);
SELECT tst.raises(format($$INSERT INTO core.department (tenant_id, code, name) VALUES (%L, 'X', 'Planted in A')$$, tst.v('a')),
  'row-level security|violates', 'company B cannot write a row into company A');
UPDATE core.app_user SET full_name = 'Changed by B' WHERE tenant_id = tst.v('a')::uuid;
RESET ROLE;
SELECT tst.ok(NOT EXISTS (SELECT 1 FROM core.app_user WHERE full_name = 'Changed by B'), 'company B cannot change company A''s people');

\ir report.sql
