-- Logbook formats, paper to electronic, SOP management: database rules (0037, 0038).
\set ON_ERROR_STOP 1
\pset tuples_only on
\pset format unaligned
\ir helpers.sql

SET ROLE ardva_platform;
INSERT INTO tst.var VALUES ('t2', core.provision_tenant('BETA', 'Demo Company Beta (test)', 'cloud', 'pharma', 'Africa/Nairobi', true, 'admin.beta', 'Beta Admin', 'b@beta.test', 'scrypt$x', 'Test Staff'));
INSERT INTO tst.var VALUES ('t', core.provision_tenant('ALPHA', 'Demo Company Alpha (test)', 'cloud', 'pharma', 'Africa/Nairobi', true, 'admin.alpha', 'Alpha Admin', 'a@alpha.test', 'scrypt$x', 'Test Staff'));
SELECT tst.raises('SELECT * FROM docs.annexure', 'permission denied', 'Ardva staff do not read a company''s annexures');
SELECT tst.raises('SELECT * FROM logbook.conversion', 'permission denied', 'nor its conversions');
SELECT tst.raises('SELECT * FROM quality.risk_line', 'permission denied', 'nor its risk assessments');
RESET ROLE;
SET ROLE ardva_reporting;
SELECT tst.raises('SELECT * FROM docs.access', 'permission denied', 'the reporting role does not read who may read what');
RESET ROLE;
SET ROLE ardva_app;
SELECT set_config('app.tenant_id', tst.v('t'), false);
INSERT INTO tst.var SELECT 'a', id::text FROM core.app_user WHERE username = 'admin.alpha';
SELECT set_config('app.user_id', tst.v('a'), false), set_config('app.reason', 'Test', false);
SELECT core.add_module_roles('documents'), core.add_module_roles('quality');
INSERT INTO core.app_user (username, full_name, password_hash) VALUES ('bea.one', 'Bea One', 'scrypt$a'), ('cal.one', 'Cal One', 'scrypt$a'), ('dan.one', 'Dan One', 'scrypt$a');
INSERT INTO tst.var SELECT left(username, 1), id::text FROM core.app_user WHERE username IN ('bea.one', 'cal.one', 'dan.one');
INSERT INTO core.role_assignment (user_id, role_id) SELECT tst.v('b')::uuid, id FROM core.role WHERE code = 'doc_reviewer';
INSERT INTO core.role_assignment (user_id, role_id) SELECT tst.v('c')::uuid, id FROM core.role WHERE code = 'doc_approver';
CREATE FUNCTION pg_temp.as_user(k text) RETURNS void LANGUAGE sql AS $$ SELECT set_config('app.user_id', tst.v(k), false) $$;
CREATE FUNCTION pg_temp.sig(tbl text, rec text, meaning text) RETURNS uuid LANGUAGE sql AS $$
  INSERT INTO core.e_signature (record_table, record_id, record_version, meaning, signer_user_id, signer_username, signer_name,
    content_sha256, auth_method) VALUES (tbl, rec, (SELECT count(*) + 1 FROM core.e_signature), meaning, core.current_user_id(), '', '',
    repeat('a', 64), 'password') RETURNING id $$;
INSERT INTO core.department (code, name) VALUES ('QA', 'Quality assurance'), ('QC', 'Quality control');
INSERT INTO tst.var SELECT code, id::text FROM core.department;

-- ---- the approval chain
INSERT INTO docs.document (number, title, doc_type, group_code, department_id, created_by) VALUES ('SOP-1', 'Cleaning', 'sop', 'sop_bmr', tst.v('QA')::uuid, tst.v('a')::uuid);
INSERT INTO tst.var SELECT 'doc', id::text FROM docs.document;
INSERT INTO docs.document_version (document_id, version_no, title, body, change_summary, author_id) VALUES (tst.v('doc')::uuid, 1, 'Cleaning', 'Text', 'First issue', tst.v('a')::uuid);
INSERT INTO tst.var SELECT 'v', id::text FROM docs.document_version;
INSERT INTO docs.annexure (version_id, seq, label, title, kind, body) VALUES (tst.v('v')::uuid, 1, 'Annexure I', 'Checklist', 'text', 'Walls');
SELECT tst.raises(format($$INSERT INTO docs.annexure (version_id, seq, label, title, kind) VALUES (%L, 2, 'Annexure II', 'A form', 'form')$$, tst.v('v')), 'check constraint', 'a form annexure names its form');
SELECT tst.raises(format($$INSERT INTO docs.version_step (version_id, round, seq, label, meaning, status) VALUES (%L, 1, 1, 'Reviewed', 'reviewed', 'signed')$$, tst.v('v')), 'starts unsigned', 'no step is born signed');
INSERT INTO docs.version_step (version_id, round, seq, label, meaning) VALUES (tst.v('v')::uuid, 1, 1, 'Reviewed', 'reviewed'), (tst.v('v')::uuid, 1, 2, 'Authorised', 'approved');
UPDATE docs.document_version SET step_round = 1, status = 'in_review';
SELECT tst.raises($$UPDATE docs.document_version SET content = '{"sections": []}'$$, 'cannot be changed', 'a submitted text is closed');
SELECT tst.raises($$UPDATE docs.annexure SET body = 'Floor'$$, 'draft', 'and its annexures');
SELECT tst.raises($$UPDATE docs.version_step SET status = 'signed', signed_by = core.current_user_id(), signature_id = gen_random_uuid() WHERE seq = 1$$, 'author does not sign', 'the author signs no step');
SELECT pg_temp.as_user('b');
SELECT tst.raises(format($$UPDATE docs.version_step SET status = 'signed', signed_by = core.current_user_id(), signature_id = %L WHERE seq = 2$$, pg_temp.sig('docs.document_version', tst.v('v'), 'approved')), '.', 'a reviewer does not take the approval, nor out of turn');
SELECT tst.raises($$UPDATE docs.version_step SET status = 'signed', signed_by = core.current_user_id(), signature_id = gen_random_uuid() WHERE seq = 1$$, 'needs your signature|foreign key', 'a step needs a real signature');
UPDATE docs.version_step SET status = 'signed', signed_by = core.current_user_id(), signature_id = pg_temp.sig('docs.document_version', tst.v('v'), 'reviewed') WHERE seq = 1;
SELECT tst.raises($$UPDATE docs.version_step SET label = 'Checked' WHERE seq = 1$$, '.', 'a signed step is closed');
SELECT tst.raises($$UPDATE docs.document_version SET status = 'approved'$$, 'every step', 'no approval past an open step');

-- ---- who may read
SELECT pg_temp.as_user('a');
SELECT tst.ok(docs.may_read(tst.v('doc')::uuid, tst.v('d')::uuid, NULL), 'a normal document is read by whoever reads the company');
SELECT tst.ok(NOT docs.may_read(tst.v('doc')::uuid, tst.v('d')::uuid, ARRAY[tst.v('QC')::uuid]), 'not by another department');
UPDATE docs.document SET restricted = true;
SELECT tst.ok(NOT docs.may_read(tst.v('doc')::uuid, (SELECT id FROM core.app_user WHERE username = 'dan.one'), NULL), 'a restricted one not even with the right to read the company');
INSERT INTO docs.access (document_id, kind, user_id, reason, granted_by) SELECT tst.v('doc')::uuid, 'user', id, 'Works on it', core.current_user_id() FROM core.app_user WHERE username = 'dan.one';
SELECT tst.ok(docs.may_read(tst.v('doc')::uuid, (SELECT id FROM core.app_user WHERE username = 'dan.one'), NULL), 'until it is shared with the person');
UPDATE docs.access SET active = false;
SELECT tst.ok(NOT docs.may_read(tst.v('doc')::uuid, (SELECT id FROM core.app_user WHERE username = 'dan.one'), NULL), 'and no longer once that ends');
SELECT tst.raises(format($$INSERT INTO docs.access (document_id, kind, user_id, department_id, reason, granted_by) VALUES (%L, 'user', %L, %L, 'Two at once', %L)$$, tst.v('doc'), tst.v('a'), tst.v('QA'), tst.v('a')), 'check constraint', 'one line shares with one party');

-- ---- specimens, index reviews, copies
INSERT INTO docs.signature_specimen (user_id, initials) VALUES (core.current_user_id(), 'AA');
SELECT tst.raises($$UPDATE docs.signature_specimen SET status = 'verified'$$, 'someone else', 'nobody confirms their own specimen');
SELECT tst.raises(format($$INSERT INTO docs.signature_specimen (user_id, initials) VALUES (%L, 'BO')$$, tst.v('b')), 'their own', 'nor gives one for another');
SELECT tst.raises($$UPDATE docs.signature_specimen SET initials = 'AB'$$, 'new specimen', 'nor changes the one given');
INSERT INTO docs.index_review (number, period_start, period_end, opened_by) VALUES ('IDX-1', '2026-10-01', '2026-12-31', core.current_user_id());
INSERT INTO docs.index_review_item (review_id, document_id, number, title) SELECT id, tst.v('doc')::uuid, 'SOP-1', 'Cleaning' FROM docs.index_review;
SELECT tst.raises($$UPDATE docs.index_review SET status = 'completed', conclusion = 'All right'$$, 'every line', 'an index review looks at every line');
SELECT tst.raises($$UPDATE docs.index_review_item SET finding = 'wrong_entry'$$, 'what is wrong', 'a finding is explained');
SELECT tst.raises($$UPDATE docs.index_review_item SET title = 'Other'$$, 'as it stood', 'the line stays as it was printed');
UPDATE docs.index_review_item SET finding = 'correct';
SELECT tst.raises($$UPDATE docs.index_review SET status = 'completed', conclusion = 'All right'$$, 'signed', 'the review is signed');
UPDATE docs.index_review SET status = 'completed', conclusion = 'All right', signature_id = pg_temp.sig('docs.index_review', id::text, 'reviewed');
SELECT tst.raises($$UPDATE docs.index_review_item SET finding = 'overdue', note = 'Late after all'$$, 'completed review', 'and closed after that');
INSERT INTO docs.copy_request (number, document_id, copies, location, reason, requested_by) VALUES ('CR-1', tst.v('doc')::uuid, 1, 'Room 4', 'No screen', core.current_user_id());
SELECT tst.raises($$UPDATE docs.copy_request SET status = 'issued'$$, 'person who asks', 'nobody grants their own copies');
SELECT tst.raises($$INSERT INTO docs.copy_request (number, document_id, copies, location, reason, requested_by, lost_copy_id) SELECT 'CR-2', document_id, 1, 'Room 4', 'Lost one', requested_by, gen_random_uuid() FROM docs.copy_request$$, 'check constraint|foreign key', 'a lost copy needs its deviation');

-- ---- risk assessments
CREATE FUNCTION pg_temp.scale() RETURNS jsonb LANGUAGE sql AS $$ SELECT '{"severity": ["1","2","3"], "occurrence": ["1","2","3"], "detectability": ["1","2","3"], "bands": [{"name": "Low", "low": 1, "high": 9, "tone": "good"}, {"name": "High", "low": 10, "high": 27, "tone": "bad"}]}'::jsonb $$;
INSERT INTO quality.risk_assessment (number, title, source, purpose, scope, scales, created_by, team) VALUES ('QRM-1', 'Mixing step', 'process', 'To find what can go wrong', 'Mixing', pg_temp.scale(), core.current_user_id(), ARRAY[tst.v('b')::uuid]);
INSERT INTO tst.var SELECT 'r', id::text FROM quality.risk_assessment;
SELECT tst.raises($$UPDATE quality.risk_assessment SET status = 'in_review'$$, 'at least one', 'an empty assessment is not submitted');
SELECT tst.raises(format($$INSERT INTO quality.risk_line (assessment_id, seq, step, failure_mode, effect, cause, severity, occurrence, detectability) VALUES (%L, 1, 'Mix', 'Too short', 'Not uniform', 'Timer', 4, 1, 1)$$, tst.v('r')), 'scale', 'a score stays inside the company''s scale');
INSERT INTO quality.risk_line (assessment_id, seq, step, failure_mode, effect, cause, severity, occurrence, detectability) VALUES (tst.v('r')::uuid, 1, 'Mix', 'Too short', 'Not uniform', 'Timer', 3, 1, 2);
SELECT tst.ok((SELECT score = 6 AND quality.risk_band(pg_temp.scale(), score) ->> 'name' = 'Low' FROM quality.risk_line), 'the database works out the score and its band');
SELECT tst.raises($$UPDATE quality.risk_assessment SET scales = '{}'$$, '.', 'the scale it began with stays');
UPDATE quality.risk_assessment SET status = 'in_review', conclusion = 'The timer is good enough', submitted_at = now(), submit_signature = pg_temp.sig('quality.risk_assessment', id::text, 'authored');
SELECT tst.raises($$UPDATE quality.risk_line SET severity = 1$$, 'not edited', 'a submitted assessment is closed');
SELECT pg_temp.as_user('b');
SELECT tst.raises($$UPDATE quality.risk_assessment SET status = 'approved', approve_signature = pg_temp.sig('quality.risk_assessment', id::text, 'approved')$$, 'took no part', 'nobody of the team approves it');

-- ---- paper to electronic
SELECT pg_temp.as_user('a');
INSERT INTO logbook.template (code, version_no, name, columns, created_by) VALUES ('TEMP', 1, 'Temperature', '[{"key":"date","label":"Date","type":"date"}]', core.current_user_id());
UPDATE logbook.template SET status = 'effective';
INSERT INTO logbook.logbook (number, title, template_id, opened_by, keeping) SELECT 'LB-1', 'Cold room 1', id, core.current_user_id(), 'paper' FROM logbook.template;
INSERT INTO tst.var SELECT 'lb', id::text FROM logbook.logbook;
SELECT tst.raises(format($$INSERT INTO logbook.entry (logbook_id, seq_no, values, entered_by, needs_verification, status) VALUES (%L, 1, '{"date": "2027-01-01"}', %L, false, 'recorded')$$, tst.v('lb'), tst.v('a')), 'kept on paper', 'no electronic line in a paper book');
SELECT tst.raises($$UPDATE logbook.logbook SET keeping = 'electronic'$$, '.', 'the keeping does not change by itself');
SELECT tst.raises(format($$INSERT INTO logbook.print_run (logbook_id, first_page, last_page, printed_by) VALUES (%L, 3, 4, %L)$$, tst.v('lb'), tst.v('a')), '.', 'blank pages follow without a gap');
INSERT INTO logbook.print_run (logbook_id, first_page, last_page, printed_by) VALUES (tst.v('lb')::uuid, 1, 2, core.current_user_id());
SELECT tst.raises(format($$INSERT INTO logbook.print_run (logbook_id, first_page, last_page, printed_by) VALUES (%L, 2, 2, %L)$$, tst.v('lb'), tst.v('a')), 'printed before', 'a second print says why');
SELECT tst.raises(format($$INSERT INTO logbook.conversion (logbook_id, last_paper_page, last_paper_on, first_electronic_page, reason, evidence) VALUES (%L, 2, current_date, 4, 'Tablets came', 'Compared')$$, tst.v('lb')), 'check constraint', 'the pages go on without a gap');
SELECT tst.raises(format($$INSERT INTO logbook.conversion (logbook_id, last_paper_page, last_paper_on, first_electronic_page, reason, evidence) VALUES (%L, 2, current_date + 5, 3, 'Tablets came', 'Compared')$$, tst.v('lb')), 'future', 'nor end in the future');
INSERT INTO logbook.conversion (logbook_id, last_paper_page, last_paper_on, first_electronic_page, reason, evidence) VALUES (tst.v('lb')::uuid, 2, current_date, 3, 'Tablets came', 'Compared');
SELECT tst.raises($$UPDATE logbook.conversion SET status = 'approved', decided_by = core.current_user_id(), signature_id = pg_temp.sig('logbook.conversion', id::text, 'approved')$$, 'not the proposer', 'the one who asks does not decide');
SELECT pg_temp.as_user('c');
SELECT tst.raises($$UPDATE logbook.conversion SET status = 'approved', decided_by = core.current_user_id()$$, 'electronic signature', 'the decision is signed');
UPDATE logbook.conversion SET status = 'approved', decided_by = core.current_user_id(), signature_id = pg_temp.sig('logbook.conversion', id::text, 'approved');
SELECT tst.ok((SELECT keeping = 'electronic' FROM logbook.logbook), 'then the book is electronic');
INSERT INTO logbook.entry (logbook_id, seq_no, values, entered_by, needs_verification, status) VALUES (tst.v('lb')::uuid, 1, '{"date": "2027-01-01"}', core.current_user_id(), false, 'recorded');
SELECT tst.ok((SELECT count(*) FROM logbook.entry) = 1, 'and takes electronic lines');
SELECT tst.raises('DELETE FROM logbook.conversion', 'permission denied|not be', 'its history stays');

-- ---- another company sees none of it
SELECT set_config('app.tenant_id', tst.v('t2'), false);
SELECT tst.ok((SELECT count(*) FROM docs.annexure) + (SELECT count(*) FROM docs.version_step) + (SELECT count(*) FROM docs.access) + (SELECT count(*) FROM docs.copy_request) + (SELECT count(*) FROM docs.index_review)
  + (SELECT count(*) FROM docs.signature_specimen) + (SELECT count(*) FROM quality.risk_assessment) + (SELECT count(*) FROM quality.risk_line) + (SELECT count(*) FROM logbook.conversion) + (SELECT count(*) FROM logbook.print_run) = 0, 'another company sees none of these records');
SELECT tst.ok(NOT docs.may_read(tst.v('doc')::uuid, tst.v('a')::uuid, NULL), 'nor may it read the document');
\ir report.sql
