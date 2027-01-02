-- Document management and e-logbook database rules.
\set ON_ERROR_STOP 1
\pset tuples_only on
\pset format unaligned
\ir helpers.sql

SET ROLE ardva_platform;
INSERT INTO tst.var VALUES ('t', core.provision_tenant('ALPHA', 'Demo Company Alpha (test)', 'cloud', 'pharma',
  'Africa/Nairobi', true, 'admin.alpha', 'Alpha Admin', 'a@alpha.test', 'scrypt$x', 'Test Staff'));
SELECT tst.raises('SELECT * FROM docs.document', 'permission denied', 'platform console cannot read documents');
SELECT tst.raises('SELECT * FROM logbook.entry', 'permission denied', 'platform console cannot read logbook entries');
RESET ROLE;

SET ROLE ardva_app;
SELECT set_config('app.tenant_id', tst.v('t'), false);
INSERT INTO tst.var VALUES ('admin', (SELECT id::text FROM core.app_user WHERE username = 'admin.alpha'));
SELECT set_config('app.user_id', tst.v('admin'), false);
SELECT tst.ok((SELECT count(*) FROM core.role) = 6, 'a new company has only the foundation roles');
SELECT tst.ok(core.add_module_roles('documents') = 11, 'switching documents on adds its eleven standard roles');
SELECT tst.ok(core.add_module_roles('documents') = 0, 'adding module roles twice adds nothing');
INSERT INTO core.app_user (username, full_name, password_hash) VALUES
  ('author.one', 'Author One', 'scrypt$a'), ('reviewer.one', 'Reviewer One', 'scrypt$b');
INSERT INTO tst.var SELECT 'author', id::text FROM core.app_user WHERE username = 'author.one';
INSERT INTO tst.var SELECT 'reviewer', id::text FROM core.app_user WHERE username = 'reviewer.one';

-- ---- documents and versions -------------------------------------------------
INSERT INTO docs.document (number, title, group_code, doc_type, created_by)
VALUES ('SOP-0001', 'Cleaning of the granulation suite', 'sop_bmr', 'sop', tst.v('author')::uuid);
INSERT INTO tst.var SELECT 'doc', id::text FROM docs.document WHERE number = 'SOP-0001';
INSERT INTO docs.document_version (document_id, version_no, title, body, change_summary, author_id)
VALUES (tst.v('doc')::uuid, 1, 'Cleaning of the granulation suite', 'Step 1 ...', 'First issue', tst.v('author')::uuid);
INSERT INTO tst.var SELECT 'v1', id::text FROM docs.document_version WHERE version_no = 1;

SELECT tst.raises(format($$INSERT INTO docs.document_version (document_id, version_no, title, change_summary, author_id)
  VALUES (%L, 2, 'x', 'Second draft', %L)$$, tst.v('doc'), tst.v('author')), 'document_one_open',
  'only one version of a document is worked on at a time');
SELECT tst.raises(format($$UPDATE docs.document_version SET body = 'Step 1 changed' WHERE id = %L$$, tst.v('v1')),
  'reason is required', 'changing a draft needs a reason');
SELECT set_config('app.reason', 'Typo in step 1', false);
UPDATE docs.document_version SET body = 'Step 1 corrected' WHERE id = tst.v('v1')::uuid;
SELECT tst.ok((SELECT body FROM docs.document_version WHERE id = tst.v('v1')::uuid) = 'Step 1 corrected', 'a draft can be edited');
SELECT set_config('app.reason', 'Submitted for review', false);
UPDATE docs.document_version SET status = 'in_review' WHERE id = tst.v('v1')::uuid;
SELECT tst.raises(format($$UPDATE docs.document_version SET body = 'sneaky edit' WHERE id = %L$$, tst.v('v1')),
  'cannot be changed', 'a submitted version is locked');
SELECT tst.raises(format($$UPDATE docs.document_version SET author_id = %L WHERE id = %L$$, tst.v('reviewer'), tst.v('v1')),
  'keeps its document', 'the author of a version cannot be changed');
UPDATE docs.document_version SET status = 'effective', effective_at = now() WHERE id = tst.v('v1')::uuid;
INSERT INTO docs.document_version (document_id, version_no, title, change_summary, author_id)
VALUES (tst.v('doc')::uuid, 2, 'Cleaning of the granulation suite', 'Added drying time', tst.v('author')::uuid);
INSERT INTO tst.var SELECT 'v2', id::text FROM docs.document_version WHERE version_no = 2;
SELECT tst.raises(format($$UPDATE docs.document_version SET status = 'effective' WHERE id = %L$$, tst.v('v2')),
  'document_one_effective', 'only one version is effective at a time');
UPDATE docs.document_version SET status = 'superseded' WHERE id = tst.v('v1')::uuid;
UPDATE docs.document_version SET status = 'effective' WHERE id = tst.v('v2')::uuid;
SELECT tst.raises(format($$UPDATE docs.document_version SET status = 'effective' WHERE id = %L$$, tst.v('v1')),
  'cannot come back', 'a superseded version cannot become effective again');
SELECT tst.raises(format($$DELETE FROM docs.document_version WHERE id = %L$$, tst.v('v1')),
  'permission denied|cannot be deleted', 'versions cannot be deleted');
SELECT tst.ok(EXISTS (SELECT 1 FROM audit.audit_event WHERE table_name = 'docs.document_version' AND action = 'UPDATE'
  AND changes -> 'status' ->> 'new' = 'in_review' AND reason = 'Submitted for review'), 'workflow steps are in the audit trail');

INSERT INTO docs.controlled_copy (version_id, copy_no, holder, issued_by)
VALUES (tst.v('v2')::uuid, 1, 'Granulation suite', tst.v('admin')::uuid);
SELECT tst.raises(format($$INSERT INTO docs.controlled_copy (version_id, copy_no, holder, issued_by)
  VALUES (%L, 1, 'Again', %L)$$, tst.v('v2'), tst.v('admin')), 'duplicate key', 'controlled copy numbers do not repeat');
SELECT set_config('app.reason', '', false);

-- ---- logbook templates ----------------------------------------------------------
INSERT INTO logbook.template (code, version_no, name, columns, created_by) VALUES
  ('TEMP-HUM', 1, 'Temperature and humidity log',
   '[{"key":"temp","label":"Temperature","type":"number","unit":"°C","min":15,"max":25,"required":true,"critical":true}]',
   tst.v('admin')::uuid);
INSERT INTO tst.var SELECT 'tpl', id::text FROM logbook.template WHERE code = 'TEMP-HUM';
SELECT tst.raises(format($$INSERT INTO logbook.logbook (number, title, template_id, opened_by)
  VALUES ('LB-1', 'Store 1', %L, %L)$$, tst.v('tpl'), tst.v('admin')), 'approved template',
  'a logbook cannot use a draft template');
SELECT set_config('app.reason', 'Template approved', false);
UPDATE logbook.template SET status = 'effective' WHERE id = tst.v('tpl')::uuid;
SELECT tst.raises(format($$UPDATE logbook.template SET columns = '[{"key":"x"}]' WHERE id = %L$$, tst.v('tpl')),
  'cannot be changed', 'an approved template is locked');
SELECT tst.raises($$INSERT INTO logbook.template (code, version_no, name, columns, created_by)
  VALUES ('BAD', 1, 'Bad', '{}', core.current_user_id())$$, 'check', 'template columns must be a list');
SELECT set_config('app.reason', '', false);

INSERT INTO logbook.logbook (number, title, template_id, opened_by)
VALUES ('LB-0001', 'Raw material store 1', tst.v('tpl')::uuid, tst.v('admin')::uuid);
INSERT INTO tst.var SELECT 'lb', id::text FROM logbook.logbook WHERE number = 'LB-0001';

-- ---- entries ------------------------------------------------------------------------
SELECT set_config('app.user_id', tst.v('author'), false);
SELECT tst.ok(logbook.next_entry_no(tst.v('lb')::uuid) = 1, 'first entry number is 1');
SELECT tst.raises(format($$INSERT INTO logbook.entry (logbook_id, seq_no, values, entered_by, needs_verification, status)
  VALUES (%L, 1, '{"temp": 21}', %L, true, 'awaiting_verification')$$, tst.v('lb'), tst.v('reviewer')),
  'signed-in person', 'nobody makes an entry in someone else''s name');
INSERT INTO logbook.entry (logbook_id, seq_no, values, entered_by, needs_verification, status)
VALUES (tst.v('lb')::uuid, 1, '{"temp": 21}', tst.v('author')::uuid, true, 'awaiting_verification');
INSERT INTO tst.var SELECT 'e1', id::text FROM logbook.entry WHERE seq_no = 1;
SELECT tst.ok(logbook.next_entry_no(tst.v('lb')::uuid) = 2, 'the next entry number follows');
SELECT set_config('app.reason', 'Typo', false);
SELECT tst.raises(format($$UPDATE logbook.entry SET values = '{"temp": 22}' WHERE id = %L$$, tst.v('e1')),
  'record a correction', 'entry values never change');
SELECT set_config('app.reason', 'Verified', false);
SELECT tst.raises(format($$UPDATE logbook.entry SET status = 'verified', verified_by = %L WHERE id = %L$$, tst.v('author'), tst.v('e1')),
  'second person', 'the person who made an entry cannot verify it');
SELECT set_config('app.user_id', tst.v('reviewer'), false);
SELECT tst.raises(format($$UPDATE logbook.entry SET status = 'verified', verified_by = %L WHERE id = %L$$, tst.v('admin'), tst.v('e1')),
  'signed-in person', 'verification is made in the verifier''s own name');
UPDATE logbook.entry SET status = 'verified', verified_by = tst.v('reviewer')::uuid WHERE id = tst.v('e1')::uuid;
SELECT tst.ok((SELECT verified_at IS NOT NULL FROM logbook.entry WHERE id = tst.v('e1')::uuid), 'a second person verifies');

SELECT set_config('app.user_id', tst.v('author'), false);
SELECT tst.raises(format($$INSERT INTO logbook.entry (logbook_id, seq_no, values, entered_by, needs_verification, status, corrects_id)
  VALUES (%L, 2, '{"temp": 20}', %L, true, 'awaiting_verification', %L)$$, tst.v('lb'), tst.v('author'), tst.v('e1')),
  'check', 'a correction needs a reason');
INSERT INTO logbook.entry (logbook_id, seq_no, values, entered_by, needs_verification, status, corrects_id, correction_reason)
VALUES (tst.v('lb')::uuid, 2, '{"temp": 20}', tst.v('author')::uuid, true, 'awaiting_verification', tst.v('e1')::uuid,
        'Thermometer read wrongly');
SELECT set_config('app.reason', 'Corrected by entry 2', false);
UPDATE logbook.entry SET status = 'corrected' WHERE id = tst.v('e1')::uuid;
SELECT tst.raises(format($$UPDATE logbook.entry SET status = 'verified' WHERE id = %L$$, tst.v('e1')),
  'stays as it is', 'a corrected entry stays as it is');
SELECT tst.raises(format($$INSERT INTO logbook.entry (logbook_id, seq_no, values, entered_by, needs_verification, status, corrects_id, correction_reason)
  VALUES (%L, 3, '{"temp": 19}', %L, true, 'awaiting_verification', %L, 'again')$$, tst.v('lb'), tst.v('author'), tst.v('e1')),
  'entry_corrected_once', 'an entry is corrected only once');
SELECT tst.ok(EXISTS (SELECT 1 FROM audit.audit_event WHERE table_name = 'logbook.entry' AND action = 'INSERT'
  AND changes -> 'values' -> 'new' ->> 'temp' = '20'), 'entries are in the audit trail');

SELECT set_config('app.user_id', tst.v('admin'), false);
SELECT set_config('app.reason', 'Logbook full', false);
UPDATE logbook.logbook SET status = 'closed', closed_by = tst.v('admin')::uuid, closed_at = now() WHERE id = tst.v('lb')::uuid;
SELECT tst.raises(format($$SELECT logbook.next_entry_no(%L)$$, tst.v('lb')), 'open logbook', 'no entry numbers in a closed logbook');
SELECT tst.raises(format($$INSERT INTO logbook.entry (logbook_id, seq_no, values, entered_by, needs_verification, status)
  VALUES (%L, 9, '{"temp": 21}', %L, false, 'recorded')$$, tst.v('lb'), tst.v('admin')), 'open logbook', 'no entries in a closed logbook');
SELECT tst.raises(format($$UPDATE logbook.logbook SET status = 'open' WHERE id = %L$$, tst.v('lb')), 'cannot be reopened',
  'a closed logbook cannot be reopened');
SELECT set_config('app.reason', '', false);
SELECT tst.ok((SELECT ok FROM audit.verify_chain(core.current_tenant())), 'audit chain verifies after document and logbook work');
RESET ROLE;

\ir report.sql
