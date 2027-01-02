-- The look of a company's workspace: database rules (0040).
\set ON_ERROR_STOP 1
\pset tuples_only on
\pset format unaligned
\ir helpers.sql

SET ROLE ardva_platform;
INSERT INTO tst.var VALUES ('t2', core.provision_tenant('BETA', 'Demo Company Beta (test)', 'cloud', 'pharma', 'Africa/Nairobi', true, 'admin.beta', 'Beta Admin', 'b@beta.test', 'scrypt$x', 'Test Staff'));
INSERT INTO tst.var VALUES ('t', core.provision_tenant('ALPHA', 'Demo Company Alpha (test)', 'cloud', 'pharma', 'Africa/Nairobi', true, 'admin.alpha', 'Alpha Admin', 'a@alpha.test', 'scrypt$x', 'Test Staff'));
SELECT tst.raises('SELECT * FROM core.tenant_branding', 'permission denied', 'platform console does not read the branding of companies');
RESET ROLE;
SET ROLE ardva_app;

-- a picture of the other company
SELECT set_config('app.tenant_id', tst.v('t2'), false);
SELECT set_config('app.user_id', (SELECT id::text FROM core.app_user WHERE username = 'admin.beta'), false), set_config('app.reason', 'Test', false);
INSERT INTO core.file_object (sha256, size_bytes, content_type, original_name, storage_key, created_by) VALUES (repeat('b', 64), 10, 'image/png', 'beta.png', 'beta/logo', core.current_user_id());
INSERT INTO tst.var SELECT 'f2', id::text FROM core.file_object;

SELECT set_config('app.tenant_id', tst.v('t'), false);
SELECT set_config('app.user_id', (SELECT id::text FROM core.app_user WHERE username = 'admin.alpha'), false);
INSERT INTO core.file_object (sha256, size_bytes, content_type, original_name, storage_key, created_by) VALUES
  (repeat('a', 64), 10, 'image/png', 'alpha.png', 'alpha/logo', core.current_user_id()), (repeat('c', 64), 10, 'application/pdf', 'alpha.pdf', 'alpha/pdf', core.current_user_id());
INSERT INTO tst.var SELECT CASE content_type WHEN 'image/png' THEN 'f1' ELSE 'pdf' END, id::text FROM core.file_object;

SELECT tst.raises($$INSERT INTO core.tenant_branding (primary_colour) VALUES ('red; x:url(//e)')$$, 'check constraint', 'only a plain colour is stored');
SELECT tst.raises($$INSERT INTO core.tenant_branding (font) VALUES ('Comic Sans')$$, 'check constraint', 'only an approved typeface');
SELECT tst.raises(format($$INSERT INTO core.tenant_branding (logo_file_id) VALUES (%L)$$, tst.v('f2')), 'not a PNG or JPEG file of this company', 'a picture of another company is refused');
SELECT tst.raises(format($$INSERT INTO core.tenant_branding (logo_file_id) VALUES (%L)$$, tst.v('pdf')), 'not a PNG or JPEG', 'a file that is no picture is refused');
SELECT tst.raises(format($$INSERT INTO core.tenant_branding (tenant_id, primary_colour) VALUES (%L, '#123456')$$, tst.v('t2')), 'row-level security', 'no row for another company');
SELECT set_config('app.reason', '', false);
SELECT tst.raises($$INSERT INTO core.tenant_branding (primary_colour) VALUES ('#123456')$$, 'reason', 'branding needs a reason');
SELECT set_config('app.reason', 'New house colours', false);
INSERT INTO core.tenant_branding (primary_colour, logo_file_id) VALUES ('#123456', tst.v('f1')::uuid);
UPDATE core.tenant_branding SET primary_colour = '#0057ff';
SELECT tst.ok((SELECT row_version FROM core.tenant_branding) = 2, 'a change counts the version up');
SELECT tst.raises('DELETE FROM core.tenant_branding', 'permission denied|cannot be deleted', 'branding is not deleted');
SELECT tst.ok((SELECT count(*) FROM audit.audit_event WHERE table_name = 'core.tenant_branding' AND reason = 'New house colours') = 2, 'both changes are in the audit trail with the reason');

SELECT set_config('app.tenant_id', tst.v('t2'), false);
SELECT tst.ok((SELECT count(*) FROM core.tenant_branding) = 0, 'another company does not see it');
UPDATE core.tenant_branding SET primary_colour = '#000000';
SELECT set_config('app.tenant_id', tst.v('t'), false);
SELECT tst.ok((SELECT primary_colour FROM core.tenant_branding) = '#0057ff', 'and cannot change it');
\ir report.sql
