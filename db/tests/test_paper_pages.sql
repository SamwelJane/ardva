-- Paper logbook pages: upload, reading, transcription and the signed check.
\set ON_ERROR_STOP 1
\pset tuples_only on
\pset format unaligned
\ir helpers.sql

SET ROLE ardva_platform;
INSERT INTO tst.var VALUES ('t', core.provision_tenant('ALPHA', 'Demo Company Alpha (test)', 'cloud', 'pharma',
  'Africa/Nairobi', true, 'admin.alpha', 'Alpha Admin', 'a@alpha.test', 'scrypt$x', 'Test Staff'));
SELECT tst.raises('SELECT * FROM logbook.paper_page', 'permission denied', 'platform console cannot read paper pages');
RESET ROLE;

SET ROLE ardva_app;
SELECT set_config('app.tenant_id', tst.v('t'), false);
INSERT INTO tst.var SELECT 'admin', id::text FROM core.app_user WHERE username = 'admin.alpha';
SELECT set_config('app.user_id', tst.v('admin'), false);
SELECT set_config('app.reason', 'Test', false);
SELECT tst.ok(core.add_module_roles('documents') = 11, 'documents brings the logbook transcriber role');
INSERT INTO core.app_user (username, full_name, password_hash) VALUES ('checker.one', 'Checker One', 'scrypt$a');
INSERT INTO tst.var SELECT 'chk', id::text FROM core.app_user WHERE username = 'checker.one';

INSERT INTO logbook.template (code, version_no, name, columns, created_by)
VALUES ('TEMP', 1, 'Temperature', '[{"key":"date","label":"Date","type":"date"},{"key":"temp","label":"Temperature","type":"number"}]',
        core.current_user_id());
UPDATE logbook.template SET status = 'effective';
INSERT INTO logbook.logbook (number, title, template_id, opened_by)
SELECT 'LB-00001', 'Cold room 1', id, core.current_user_id() FROM logbook.template;
INSERT INTO tst.var SELECT 'lb', id::text FROM logbook.logbook;
INSERT INTO core.file_object (sha256, size_bytes, content_type, original_name, storage_key, created_by)
VALUES (repeat('a', 64), 1000, 'image/png', 'page-1.png', 'alpha/page-1', core.current_user_id());
INSERT INTO tst.var SELECT 'file', id::text FROM core.file_object;

SELECT tst.raises(format($$INSERT INTO logbook.paper_page (logbook_id, page_no, file_id, uploaded_by) VALUES (%L, 1, %L, %L)$$,
  tst.v('lb'), tst.v('file'), tst.v('chk')), 'signed-in person', 'a page is uploaded in the uploader''s own name');
INSERT INTO logbook.paper_page (logbook_id, book_ref, page_no, file_id, uploaded_by, status)
VALUES (tst.v('lb')::uuid, 'Book 1', 1, tst.v('file')::uuid, core.current_user_id(), 'checked');
INSERT INTO tst.var SELECT 'pg', id::text FROM logbook.paper_page;
SELECT tst.ok((SELECT status FROM logbook.paper_page) = 'queued', 'a new page always starts in the reading queue');
SELECT tst.raises(format($$INSERT INTO logbook.paper_page (logbook_id, book_ref, page_no, file_id, uploaded_by)
  VALUES (%L, 'Book 1', 1, %L, %L)$$, tst.v('lb'), tst.v('file'), tst.v('admin')), 'duplicate key', 'each page of a book once');
SELECT tst.raises($$UPDATE logbook.paper_page SET file_id = gen_random_uuid()$$, 'cannot be changed', 'the page image cannot be swapped');
SELECT tst.raises(format($$INSERT INTO logbook.entry (logbook_id, seq_no, values, entered_by, needs_verification, status, source,
  paper_page_id, paper_line, written_by) VALUES (%L, 1, '{"temp": 4}', %L, false, 'recorded', 'paper', %L, 1, 'J.K.')$$,
  tst.v('lb'), tst.v('admin'), tst.v('pg')), 'being transcribed', 'no paper lines before the page is read');

-- the reader (the worker has no signed-in user)
SELECT set_config('app.user_id', '', false), set_config('app.actor', 'Page reader', false);
INSERT INTO logbook.paper_line (page_id, line_no, raw_text, proposed, confidence)
VALUES (tst.v('pg')::uuid, 1, '02/01/2027 4.1', '{"date": "2027-01-02", "temp": 4.1}', '{"date": 91, "temp": 88}');
SELECT tst.raises($$UPDATE logbook.paper_page SET status = 'read'$$, 'which reader', 'reading records the engine');
UPDATE logbook.paper_page SET status = 'read', read_engine = 'tesseract 5.3.4', read_text = '02/01/2027 4.1', read_confidence = 89.5;
SELECT tst.raises($$UPDATE logbook.paper_line SET proposed = '{}'$$, 'kept as it was', 'what the reader proposed is never changed');
SELECT tst.raises(format($$INSERT INTO logbook.paper_line (page_id, line_no, raw_text, proposed, confidence)
  VALUES (%L, 2, 'x', '{}', '{}')$$, tst.v('pg')), 'being read', 'no proposals after reading');
SELECT tst.raises($$UPDATE logbook.paper_page SET read_text = 'changed', returned_reason = 'x'$$, 'kept as it was|without a step',
  'what the reader found is kept');

-- transcription
SELECT set_config('app.user_id', tst.v('admin'), false);
SELECT tst.raises(format($$INSERT INTO logbook.entry (logbook_id, seq_no, values, entered_by, needs_verification, status, source,
  paper_page_id, paper_line) VALUES (%L, 1, '{"temp": 4.1}', %L, false, 'recorded', 'paper', %L, 1)$$,
  tst.v('lb'), tst.v('admin'), tst.v('pg')), 'entry_paper_provenance', 'a paper entry says who wrote it on paper');
INSERT INTO logbook.entry (logbook_id, seq_no, values, entered_by, needs_verification, status, source, paper_page_id,
                           paper_line, written_on, written_by)
VALUES (tst.v('lb')::uuid, 1, '{"date": "2027-01-02", "temp": 4.1}', core.current_user_id(), false, 'recorded', 'paper',
        tst.v('pg')::uuid, 1, '2027-01-02', 'J.K.');
SELECT tst.ok((SELECT status = 'awaiting_verification' AND needs_verification FROM logbook.entry WHERE seq_no = 1),
  'every paper entry waits for a second person');
SELECT tst.raises(format($$INSERT INTO logbook.entry (logbook_id, seq_no, values, entered_by, needs_verification, status, source,
  paper_page_id, paper_line, written_by) VALUES (%L, 2, '{"temp": 5}', %L, true, 'awaiting_verification', 'paper', %L, 1, 'J.K.')$$,
  tst.v('lb'), tst.v('admin'), tst.v('pg')), 'entry_one_per_paper_line', 'each line of a page is transcribed once');
SELECT tst.raises($$UPDATE logbook.entry SET written_by = 'Someone else'$$, 'cannot be changed', 'provenance never changes');
INSERT INTO logbook.entry (logbook_id, seq_no, values, entered_by, needs_verification, status)
VALUES (tst.v('lb')::uuid, 2, '{"temp": 4.3}', core.current_user_id(), false, 'recorded');
SELECT tst.ok((SELECT source FROM logbook.entry WHERE seq_no = 2) = 'electronic' , 'electronic and paper entries share one sequence');
UPDATE logbook.paper_page SET status = 'transcribed', transcribed_by = core.current_user_id();
SELECT tst.raises(format($$INSERT INTO logbook.entry (logbook_id, seq_no, values, entered_by, needs_verification, status, source,
  paper_page_id, paper_line, written_by) VALUES (%L, 3, '{"temp": 5}', %L, true, 'awaiting_verification', 'paper', %L, 2, 'J.K.')$$,
  tst.v('lb'), tst.v('admin'), tst.v('pg')), 'being transcribed', 'no new lines once the page is handed over');

-- the check
SELECT tst.raises($$UPDATE logbook.paper_page SET status = 'read', returned_reason = 'Line 2 missing'$$, 'returned by the person',
  'the transcriber cannot return their own page');
SELECT set_config('app.user_id', tst.v('chk'), false);
SELECT tst.raises($$UPDATE logbook.paper_page SET status = 'read'$$, 'say what is missing', 'returning needs a reason');
UPDATE logbook.paper_page SET status = 'read', returned_reason = 'Line 2 is missing';
SELECT set_config('app.user_id', tst.v('admin'), false);
INSERT INTO logbook.entry (logbook_id, seq_no, values, entered_by, needs_verification, status, source, paper_page_id,
                           paper_line, written_on, written_by)
VALUES (tst.v('lb')::uuid, 3, '{"date": "2027-01-03", "temp": 4.9}', core.current_user_id(), true, 'awaiting_verification',
        'paper', tst.v('pg')::uuid, 2, '2027-01-03', 'J.K.');
UPDATE logbook.paper_page SET status = 'transcribed', transcribed_by = core.current_user_id();
SELECT tst.ok((SELECT returned_reason IS NULL FROM logbook.paper_page), 'handing over again clears the return reason');
SELECT set_config('app.user_id', tst.v('chk'), false);
INSERT INTO core.e_signature (record_table, record_id, record_version, meaning, signer_user_id, signer_username, signer_name,
  content_sha256, auth_method) VALUES ('logbook.paper_page', tst.v('pg'), 1, 'verified', tst.v('chk')::uuid, '', '', repeat('b', 64), 'password');
INSERT INTO tst.var SELECT 'sig', id::text FROM core.e_signature WHERE record_table = 'logbook.paper_page';
SELECT tst.raises(format($$UPDATE logbook.paper_page SET status = 'checked', checked_by = %L, signature_id = %L$$, tst.v('chk'), tst.v('sig')),
  'every entry of the page is verified', 'a page is checked only when all its entries are verified');
UPDATE logbook.entry SET status = 'verified', verified_by = core.current_user_id() WHERE paper_page_id = tst.v('pg')::uuid;
SELECT tst.raises($$UPDATE logbook.paper_page SET status = 'checked', checked_by = core.current_user_id()$$, 'signature',
  'checking needs the checker''s signature');
UPDATE logbook.paper_page SET status = 'checked', checked_by = core.current_user_id(), signature_id = tst.v('sig')::uuid;
SELECT tst.ok((SELECT status = 'checked' AND checked_at IS NOT NULL FROM logbook.paper_page), 'the page is checked and signed');
SELECT tst.raises($$UPDATE logbook.paper_page SET status = 'read', returned_reason = 'Again'$$, 'stays as it is',
  'a checked page stays as it is');
SELECT set_config('app.user_id', tst.v('admin'), false);
INSERT INTO logbook.entry (logbook_id, seq_no, values, entered_by, needs_verification, status, source, paper_page_id,
                           paper_line, written_on, written_by, corrects_id, correction_reason)
SELECT tst.v('lb')::uuid, 4, '{"date": "2027-01-03", "temp": 4.8}', core.current_user_id(), true, 'awaiting_verification',
       'paper', tst.v('pg')::uuid, 2, '2027-01-03', 'J.K.', id, 'Read 4.9 but the page says 4.8'
  FROM logbook.entry WHERE seq_no = 3;
SELECT tst.ok((SELECT count(*) FROM logbook.entry WHERE paper_page_id = tst.v('pg')::uuid) = 3,
  'a mistake found later is corrected as a new entry for the same line');
SELECT tst.raises($$DELETE FROM logbook.paper_page$$, 'not allowed|cannot be deleted|permission denied', 'pages are never deleted');
SELECT set_config('app.reason', '', false);
SELECT tst.ok((SELECT ok FROM audit.verify_chain(core.current_tenant())), 'audit chain verifies after paper work');
RESET ROLE;

\ir report.sql
