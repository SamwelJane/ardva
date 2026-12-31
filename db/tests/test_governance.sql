-- Governance: systems, data integrity reviews, the validation master plan, AI models and imports.
\set ON_ERROR_STOP 1
\pset tuples_only on
\pset format unaligned
\ir helpers.sql

SET ROLE ardva_platform;
INSERT INTO tst.var VALUES ('t', core.provision_tenant('ALPHA', 'Demo Company Alpha (test)', 'cloud', 'pharma',
  'Africa/Nairobi', true, 'admin.alpha', 'Alpha Admin', 'a@alpha.test', 'scrypt$x', 'Test Staff'));
SELECT tst.raises('SELECT * FROM gov.ai_model', 'permission denied', 'platform console cannot read the AI register');
RESET ROLE;
SET ROLE ardva_app;
SELECT set_config('app.tenant_id', tst.v('t'), false);
INSERT INTO tst.var SELECT 'a', id::text FROM core.app_user WHERE username = 'admin.alpha';
SELECT set_config('app.user_id', tst.v('a'), false);
SELECT set_config('app.reason', 'Test', false);
SELECT tst.ok(core.add_module_roles('analytics') = 11, 'analytics brings its eleven roles');
INSERT INTO core.app_user (username, full_name, password_hash) VALUES ('bea.one', 'Bea', 'scrypt$a'), ('cal.one', 'Cal', 'scrypt$a');
INSERT INTO tst.var SELECT 'b', id::text FROM core.app_user WHERE username = 'bea.one';
INSERT INTO tst.var SELECT 'c', id::text FROM core.app_user WHERE username = 'cal.one';
CREATE FUNCTION pg_temp.as_user(k text) RETURNS void LANGUAGE sql AS $$ SELECT set_config('app.user_id', tst.v(k), false) $$;
CREATE FUNCTION pg_temp.sig(tbl text, rec text, meaning text) RETURNS uuid LANGUAGE sql AS $$
  INSERT INTO core.e_signature (record_table, record_id, record_version, meaning, signer_user_id, signer_username, signer_name,
    content_sha256, auth_method) VALUES (tbl, rec, (SELECT count(*) + 1 FROM core.e_signature), meaning, core.current_user_id(), '', '',
    repeat('a', 64), 'password') RETURNING id $$;

INSERT INTO gov.system (code, name, gamp_category, gxp, owner_id, validated_on, review_months, at_review_months, created_by)
VALUES ('LIMS', 'Laboratory system', 4, true, core.current_user_id(), current_date - 400, 12, 3, core.current_user_id());
INSERT INTO tst.var SELECT 'sys', id::text FROM gov.system;
SELECT tst.ok(gov.next_review(tst.v('sys')::uuid) = (current_date - 400 + interval '12 months')::date AND gov.next_review(tst.v('sys')::uuid) < current_date,
  'the periodic review is overdue a year after validation');
SELECT tst.raises($$INSERT INTO gov.system (code, name, gamp_category, gxp, owner_id, review_months, created_by)
  VALUES ('ERP', 'ERP', 4, true, core.current_user_id(), 12, core.current_user_id())$$, 'system_check', 'a GxP system has an audit trail review interval');
INSERT INTO gov.system_review (system_id, reviewed_on, outcome, summary, reviewed_by)
VALUES (tst.v('sys')::uuid, current_date, 'remains_validated', 'Changes, incidents, access and backups reviewed', core.current_user_id());
INSERT INTO tst.var SELECT 'rev', id::text FROM gov.system_review;
SELECT tst.raises(format($$UPDATE gov.system_review SET status = 'approved', approved_by = %L, signature_id = %L$$, tst.v('a'),
  pg_temp.sig('gov.system_review', tst.v('rev'), 'approved')), 'not the reviewer', 'the reviewer does not approve their review');
SELECT pg_temp.as_user('b');
UPDATE gov.system_review SET status = 'approved', approved_by = core.current_user_id(), signature_id = pg_temp.sig('gov.system_review', tst.v('rev'), 'approved');
SELECT tst.ok(gov.next_review(tst.v('sys')::uuid) = (current_date + interval '12 months')::date, 'the next review runs from the approved review');

-- audit trail review
SELECT pg_temp.as_user('a');
INSERT INTO gov.at_review (system_id, period_from, period_to, due_date, planned_by)
VALUES (tst.v('sys')::uuid, current_date - 90, current_date - 1, current_date + 14, core.current_user_id());
INSERT INTO tst.var SELECT 'at', id::text FROM gov.at_review;
SELECT tst.raises(format($$UPDATE gov.at_review SET status = 'done', reviewed_by = %L, outcome = 'issues_found', findings = 'Shared login found', signature_id = %L$$,
  tst.v('a'), pg_temp.sig('gov.at_review', tst.v('at'), 'reviewed')), 'name their deviation', 'issues found name their deviation');
UPDATE gov.at_review SET status = 'done', reviewed_by = core.current_user_id(), outcome = 'issues_found', findings = 'Shared login found on one bench',
  deviation_ref = 'DEV-2026-0060', signature_id = pg_temp.sig('gov.at_review', tst.v('at'), 'reviewed');
SELECT tst.raises($$UPDATE gov.at_review SET findings = 'Nothing'$$, 'stays as it is', 'a recorded audit trail review stays as it is');

-- ALCOA+
SELECT tst.raises(format($$INSERT INTO gov.alcoa_assessment (system_id, assessed_on, scores, next_due, assessed_by)
  VALUES (%L, current_date, '{"attributable":"met"}', current_date + 365, %L)$$, tst.v('sys'), tst.v('a')), 'scored met, partly or not met',
  'all nine ALCOA+ principles are scored');
SELECT tst.raises(format($$INSERT INTO gov.alcoa_assessment (system_id, assessed_on, scores, next_due, assessed_by) VALUES (%L, current_date,
  '{"attributable":"partly","legible":"met","contemporaneous":"met","original":"met","accurate":"met","complete":"met","consistent":"met","enduring":"met","available":"met"}',
  current_date + 365, %L)$$, tst.v('sys'), tst.v('a')), 'records the actions', 'a principle not fully met records its actions');

-- AI register
SELECT tst.raises($$INSERT INTO gov.ai_model (code, version, name, intended_use, gmp_use, learning, human_review, hosting, metric, threshold, owner_id)
  VALUES ('OCR', '1', 'Page reader', 'Reads handwritten logbook pages for transcription', true, true, true, 'Ardva servers', 'field accuracy', 0.95,
  core.current_user_id())$$, 'ai_model_check', 'a learning model is not used in a GMP decision');
INSERT INTO gov.ai_model (code, version, name, intended_use, gmp_use, learning, human_review, hosting, metric, threshold, owner_id)
VALUES ('OCR', '1', 'Page reader', 'Reads handwritten logbook pages for transcription', true, false, true, 'Ardva servers', 'field accuracy', 0.95,
        core.current_user_id());
INSERT INTO tst.var SELECT 'm', id::text FROM gov.ai_model;
SELECT pg_temp.as_user('b');
SELECT tst.raises(format($$UPDATE gov.ai_model SET status = 'in_use', approved_by = %L, signature_id = %L$$, tst.v('b'),
  pg_temp.sig('gov.ai_model', tst.v('m'), 'approved')), 'validated first', 'a GMP model is validated before use');
UPDATE gov.ai_model SET validation_ref = 'VR-OCR-1', validated_on = current_date - 5;
UPDATE gov.ai_model SET status = 'in_use', approved_by = core.current_user_id(), signature_id = pg_temp.sig('gov.ai_model', tst.v('m'), 'approved');
SELECT tst.raises($$UPDATE gov.ai_model SET threshold = 0.5$$, 'new version', 'a model in use changes only as a new version');
SELECT pg_temp.as_user('a');
INSERT INTO gov.ai_monitoring (model_id, period, value, sample_size, within, recorded_by)
VALUES (tst.v('m')::uuid, date_trunc('month', current_date)::date, 0.91, 400, true, core.current_user_id());
SELECT tst.ok((SELECT NOT within AND alert = 'open' FROM gov.ai_monitoring), 'the database decides the drift alert');
SELECT tst.raises($$UPDATE gov.ai_monitoring SET alert = 'closed', alert_note = 'Retrained the users on scanning', closed_by = core.current_user_id()$$,
  'not the model owner', 'the model owner does not close their own alert');

-- imports
INSERT INTO gov.import_run (number, source, file_name, sha256, rows_total, rows_imported, rows_rejected, imported_by)
VALUES ('IMP-1', 'bms_alarms', 'alarms.csv', repeat('a', 64), 3, 2, 1, core.current_user_id());
SELECT tst.raises($$INSERT INTO gov.import_run (number, source, file_name, sha256, rows_total, rows_imported, rows_rejected, imported_by)
  VALUES ('IMP-2', 'bms_alarms', 'alarms-copy.csv', repeat('a', 64), 3, 3, 0, core.current_user_id())$$, 'duplicate key', 'the same file is never imported twice');
SELECT tst.raises($$UPDATE gov.import_run SET rows_imported = 3, rows_rejected = 0$$, 'never changed', 'an import record is never changed');
SELECT set_config('app.reason', '', false);
SELECT tst.ok((SELECT ok FROM audit.verify_chain(core.current_tenant())), 'audit chain verifies after governance work');
RESET ROLE;

\ir report.sql
