-- Codes, labels and scans: database rules (0042).
\set ON_ERROR_STOP 1
\pset tuples_only on
\pset format unaligned
\ir helpers.sql

SET ROLE ardva_platform;
INSERT INTO tst.var VALUES ('t2', core.provision_tenant('BETA', 'Demo Company Beta (test)', 'cloud', 'pharma', 'Africa/Nairobi', true, 'admin.beta', 'Beta Admin', 'b@beta.test', 'scrypt$x', 'Test Staff'));
INSERT INTO tst.var VALUES ('t', core.provision_tenant('ALPHA', 'Demo Company Alpha (test)', 'cloud', 'pharma', 'Africa/Nairobi', true, 'admin.alpha', 'Alpha Admin', 'a@alpha.test', 'scrypt$x', 'Test Staff'));
SELECT tst.raises('SELECT * FROM ident.code', 'permission denied', 'the platform console does not read the codes of companies');
SELECT tst.raises($$SELECT ident.public_company('X')$$, 'permission denied', 'nor ask whose a code is');
RESET ROLE;
SET ROLE ardva_app;

CREATE FUNCTION pg_temp.company(k text, u text) RETURNS void LANGUAGE sql AS $$
  SELECT set_config('app.tenant_id', tst.v(k), false); SELECT set_config('app.user_id', (SELECT id::text FROM core.app_user WHERE username = u), false); SELECT set_config('app.reason', '', false) $$;
SELECT pg_temp.company('t2', 'admin.beta');
INSERT INTO stock.material (code, name, kind, unit, storage, shelf_life_months, controlled, gtin, created_by) VALUES ('BETA-1', 'Beta product', 'finished', 'packs', 'Below 25 C', 24, false, '09506000134352', core.current_user_id());
INSERT INTO tst.var SELECT 'm2', id::text FROM stock.material;
INSERT INTO ident.code (token, kind, record_id, symbology, content, lookup, number, title, public) SELECT 'BBBBBBBBBBBBBBBB', 'materials', id, 'gs1_datamatrix', '(01)09506000134352', '(01)09506000134352', code, name, true FROM stock.material;
INSERT INTO tst.var SELECT 'c2', id::text FROM ident.code;

SELECT pg_temp.company('t', 'admin.alpha');
INSERT INTO stock.material (code, name, kind, unit, storage, shelf_life_months, controlled, gtin, created_by) VALUES
  ('PARA-500', 'Paracetamol 500 mg', 'finished', 'packs', 'Below 25 C', 36, false, '09506000134352', core.current_user_id()), ('API-1', 'Paracetamol', 'active_substance', 'kg', 'Dry', 24, false, NULL, core.current_user_id());
INSERT INTO tst.var SELECT CASE code WHEN 'API-1' THEN 'raw' ELSE 'm' END, id::text FROM stock.material;

CREATE FUNCTION pg_temp.add(tok text, rec text, sym text, look text, pub boolean DEFAULT false) RETURNS text LANGUAGE sql AS $$
  SELECT format('INSERT INTO ident.code (token, kind, record_id, symbology, content, lookup, number, title, public) VALUES (%L, %L, %L, %L, %L, %L, %L, %L, %L)',
                tok, 'materials', tst.v(rec), sym, look, look, 'X', 'X', pub) $$;
SELECT tst.raises(pg_temp.add('short', 'm', 'qr', 'short'), 'check constraint', 'a token has its full length');
SELECT tst.raises(pg_temp.add('AAAAAAAAAAAAAAA1', 'm2', 'qr', 'AAAAAAAAAAAAAAA1'), 'record of the code was not found', 'a code for a record of another company is refused');
SELECT tst.raises(pg_temp.add('AAAAAAAAAAAAAAA1', 'raw', 'qr', 'AAAAAAAAAAAAAAA1', true), 'only the codes of finished products', 'a raw material is never public');
SELECT tst.raises(pg_temp.add('BBBBBBBBBBBBBBBB', 'm', 'qr', 'BBBBBBBBBBBBBBBB'), 'duplicate key', 'a token exists once, also across companies');
SELECT tst.raises(format($$INSERT INTO ident.code (tenant_id, token, kind, record_id, symbology, content, lookup, number, title) VALUES (%L, 'AAAAAAAAAAAAAAA1', 'materials', %L, 'qr', 'x', 'x', 'x', 'x')$$, tst.v('t2'), tst.v('m2')), 'not found|row-level security', 'no code for another company');

DO $$ BEGIN EXECUTE pg_temp.add('AAAAAAAAAAAAAAA1', 'm', 'qr', 'AAAAAAAAAAAAAAA1'); EXECUTE pg_temp.add('AAAAAAAAAAAAAAA2', 'm', 'gs1_datamatrix', '(01)09506000134352'); END $$;
INSERT INTO tst.var SELECT CASE symbology WHEN 'qr' THEN 'qr' ELSE 'dm' END, id::text FROM ident.code;
SELECT tst.raises(pg_temp.add('AAAAAAAAAAAAAAA3', 'm', 'qr', 'AAAAAAAAAAAAAAA3'), 'code_in_use', 'one code of a kind in use for a record');
SELECT tst.raises($$UPDATE ident.code SET content = 'other' WHERE symbology = 'qr'$$, 'cannot be changed', 'what a code stands for stays');
SELECT tst.raises(format($$UPDATE ident.code SET record_id = %L WHERE symbology = 'qr'$$, tst.v('raw')), 'cannot be changed', 'a code cannot be moved to another record');
SELECT tst.raises($$UPDATE ident.code SET status = 'suspended' WHERE symbology = 'qr'$$, 'reason is required', 'a status needs a reason');
SELECT tst.raises($$UPDATE ident.code SET public = true WHERE symbology = 'qr'$$, 'reason is required', 'making a code public needs a reason');
SELECT tst.raises('DELETE FROM ident.code', 'permission denied|cannot be deleted', 'codes are not deleted');

-- printing
CREATE FUNCTION pg_temp.print(k text, why text, serials text[] DEFAULT '{}') RETURNS text LANGUAGE sql AS $$
  SELECT format('INSERT INTO ident.print_job (run_id, code_id, layout, format, copies, serials, reason, sha256) VALUES (gen_random_uuid(), %L, %L, %L, 1, %L, %L, repeat(%L, 64))', tst.v(k), '{}', 'pdf', serials, why, 'a') $$;
DO $$ BEGIN EXECUTE pg_temp.print('qr', NULL); EXECUTE pg_temp.print('dm', NULL, '{S1,S2}'); EXECUTE pg_temp.print('dm', NULL, '{S3}'); END $$;
SELECT tst.raises(pg_temp.print('qr', NULL), 'say why', 'labels are made again only with a reason');
SELECT tst.raises(pg_temp.print('dm', NULL, '{S3,S4}'), 'say why', 'also when one of several serial numbers was printed before');
DO $$ BEGIN EXECUTE pg_temp.print('qr', 'The label was damaged'); END $$;
SELECT tst.ok((SELECT count(*) FROM ident.print_job WHERE again) = 1, 'the database marks what was made again');
SELECT tst.raises($$UPDATE ident.print_job SET copies = 5$$, 'permission denied|cannot be changed', 'a print record stays as it is');
SELECT tst.raises(pg_temp.print('c2', NULL), 'not found', 'a label of a code of another company is refused');

-- status
SELECT set_config('app.reason', 'Labels were lost', false);
UPDATE ident.code SET status = 'suspended' WHERE id = tst.v('qr')::uuid;
SELECT tst.raises(pg_temp.print('qr', 'again'), 'is not printed', 'a suspended code is not printed');
UPDATE ident.code SET status = 'active' WHERE id = tst.v('qr')::uuid;
SELECT tst.ok((SELECT status_reason = 'Labels were lost' AND status_by IS NOT NULL AND status_at IS NOT NULL FROM ident.code WHERE id = tst.v('qr')::uuid), 'who, when and why come from the database');
SELECT tst.ok(ident.replace_code(tst.v('qr')::uuid, 99, gen_random_uuid(), 'AAAAAAAAAAAAAAA4', 'n', 'n', 'x', 'x') IS NULL, 'an old version is not replaced');
SELECT tst.raises(format($$SELECT ident.replace_code(%L, 1, gen_random_uuid(), 'AAAAAAAAAAAAAAA4', '(01)09506000134352', '(01)09506000134352', 'x', 'x')$$, tst.v('dm')), 'same as the old one', 'a replacement with the same bars is refused');
SELECT tst.ok(ident.replace_code(tst.v('qr')::uuid, (SELECT row_version FROM ident.code WHERE id = tst.v('qr')::uuid), gen_random_uuid(), 'AAAAAAAAAAAAAAA4', 'AAAAAAAAAAAAAAA4', 'AAAAAAAAAAAAAAA4', 'x', 'x') IS NOT NULL, 'a code is replaced');
SELECT tst.ok((SELECT o.status = 'replaced' AND n.token = 'AAAAAAAAAAAAAAA4' AND n.status = 'active' FROM ident.code o JOIN ident.code n ON n.id = o.replaced_by WHERE o.id = tst.v('qr')::uuid), 'the old one points to the new one');
SELECT tst.raises(format($$UPDATE ident.code SET status = 'active', replaced_by = NULL WHERE id = %L$$, tst.v('qr')), 'cannot become', 'a replaced code stays replaced');
SELECT tst.raises(format($q$DO $x$ BEGIN UPDATE ident.code SET status = 'replaced', replaced_by = %L WHERE id = %L; SET CONSTRAINTS ALL IMMEDIATE; END $x$$q$, tst.v('qr'), tst.v('dm')), 'another one of the same record', 'a code is not replaced by one of another kind');
UPDATE ident.code SET status = 'revoked' WHERE id = tst.v('dm')::uuid;
SELECT tst.raises(pg_temp.add('AAAAAAAAAAAAAAA5', 'm', 'gs1_128', '(01)09506000134352'), 'not issued again', 'a revoked identity is not issued again, in no kind of code');
SELECT tst.raises(format($$UPDATE ident.code SET status = 'active' WHERE id = %L$$, tst.v('dm')), 'cannot become', 'a revoked code stays revoked');
SELECT tst.ok((SELECT count(*) FROM audit.audit_event WHERE table_name = 'ident.code' AND reason = 'Labels were lost') >= 4, 'every step is in the audit trail with its reason');
SELECT tst.ok((SELECT count(*) FROM audit.audit_event WHERE table_name = 'ident.print_job') = 4, 'and every print');

-- scans
INSERT INTO ident.scan (code_id, text, outcome, method, scanned_at) VALUES (tst.v('dm')::uuid, 'x', 'stop', 'camera', '2001-01-01');
SELECT tst.ok((SELECT scanned_at > now() - interval '1 hour' FROM ident.scan), 'the time of a scan is that of the server');
SELECT tst.raises(format($$INSERT INTO ident.scan (code_id, text, outcome, method) VALUES (%L, 'x', 'ok', 'camera')$$, tst.v('c2')), 'not found', 'a scan cannot name a code of another company');
SELECT tst.raises($$INSERT INTO ident.scan (text, outcome, method) VALUES ('x', 'ok', 'public')$$, 'check constraint', 'a public scan names nobody');
SELECT tst.raises($$DELETE FROM ident.scan$$, 'permission denied|cannot be changed', 'scans are not deleted');

-- people without an account
SELECT tst.raises($$INSERT INTO ident.template (name, kind, width_mm, height_mm, dpi, symbology, fields) VALUES ('Too small', 'lots', 1, 1, 203, 'qr', '{}')$$, 'check constraint', 'a label has a possible size');
SELECT tst.ok(ident.public_company('(01)09506000134352') IS NULL, 'nothing is public before a company switches it on');
SELECT pg_temp.company('t2', 'admin.beta');
SELECT tst.raises($$INSERT INTO ident.setting (public_enabled) VALUES (true)$$, 'reason is required', 'switching it on needs a reason');
SELECT set_config('app.reason', 'Customers asked for it', false);
INSERT INTO ident.setting (public_enabled) VALUES (true);
SELECT set_config('app.tenant_id', '', false), set_config('app.user_id', '', false);
SELECT tst.ok(ident.public_company('(01)09506000134352')::text = tst.v('t2'), 'the company is found before one is in context');
SELECT tst.ok(ident.public_company('AAAAAAAAAAAAAAA4') IS NULL, 'not for a code that is not public');
SELECT tst.ok((SELECT count(*) FROM ident.code) = 0, 'and no code is readable without a company');
SELECT pg_temp.company('t', 'admin.alpha');
SELECT set_config('app.reason', 'Customers asked for it', false);
INSERT INTO ident.setting (public_enabled) VALUES (true);
UPDATE ident.code SET public = true WHERE id = tst.v('dm')::uuid;
SELECT tst.ok(ident.public_company('(01)09506000134352') IS NULL, 'when two companies claim one GTIN, neither is named');
SELECT tst.ok((SELECT count(*) FROM ident.code WHERE id = tst.v('c2')::uuid) = 0, 'a company does not see the codes of another');
\ir report.sql
