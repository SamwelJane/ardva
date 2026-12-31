-- Numbered reports: a fixed snapshot with its SHA-256, numbered by revision, signed prepared -> reviewed ->
-- approved by three different people; a later approved revision supersedes the earlier one.
\set ON_ERROR_STOP 1
\pset tuples_only on
\pset format unaligned
\ir helpers.sql

SET ROLE ardva_platform;
INSERT INTO tst.var VALUES ('t', core.provision_tenant('ALPHA', 'Demo Company Alpha (test)', 'cloud', 'pharma',
  'Africa/Nairobi', true, 'admin.alpha', 'Alpha Admin', 'a@alpha.test', 'scrypt$x', 'Test Staff'));
SELECT tst.raises('SELECT * FROM analytics.report', 'permission denied', 'platform console cannot read company reports');
RESET ROLE;
SET ROLE ardva_app;
SELECT set_config('app.tenant_id', tst.v('t'), false);
INSERT INTO tst.var SELECT 'a', id::text FROM core.app_user WHERE username = 'admin.alpha';
SELECT set_config('app.user_id', tst.v('a'), false);
SELECT set_config('app.reason', 'Test', false);
SELECT tst.ok(core.add_module_roles('analytics') = 11, 'analytics brings its eleven roles, report author, reviewer and approver among them');
INSERT INTO core.app_user (username, full_name, password_hash) VALUES ('bea.one', 'Bea', 'scrypt$a'), ('cal.one', 'Cal', 'scrypt$a');
INSERT INTO tst.var SELECT 'b', id::text FROM core.app_user WHERE username = 'bea.one';
INSERT INTO tst.var SELECT 'c', id::text FROM core.app_user WHERE username = 'cal.one';
CREATE FUNCTION pg_temp.as_user(k text) RETURNS void LANGUAGE sql AS $$ SELECT set_config('app.user_id', tst.v(k), false) $$;
CREATE FUNCTION pg_temp.sig(rec text, meaning text) RETURNS uuid LANGUAGE sql AS $$
  INSERT INTO core.e_signature (record_table, record_id, record_version, meaning, signer_user_id, signer_username, signer_name,
    content_sha256, auth_method) VALUES ('analytics.report', rec, (SELECT count(*) + 1 FROM core.e_signature), meaning, core.current_user_id(), '', '',
    repeat('a', 64), 'password') RETURNING id $$;
INSERT INTO tst.var VALUES ('m0', to_char(date_trunc('month', current_date) - interval '1 month', 'YYYY-MM-DD')),
                           ('m1', to_char(date_trunc('month', current_date) - interval '1 day', 'YYYY-MM-DD'));

SELECT tst.raises($$INSERT INTO analytics.report (code, title, period_start, period_end, content, created_by)
  VALUES ('RPT-512', 'Monthly QMS performance report', date_trunc('month', current_date), (date_trunc('month', current_date) + interval '1 month - 1 day')::date, '{}', core.current_user_id())$$,
  'period that has ended', 'a report covers a period that has ended');
SELECT tst.raises(format($$INSERT INTO analytics.report (code, title, period_start, period_end, content, created_by)
  VALUES ('RPT-512', 'Monthly QMS performance report', %L::date + 3, %L, '{}', core.current_user_id())$$, tst.v('m0'), tst.v('m1')),
  'whole months', 'a report covers whole months');
SELECT tst.raises($$INSERT INTO analytics.report (code, title, period_start, period_end, content, created_by)
  VALUES ('RPT-513', 'Annual quality report', '2025-03-01', '2026-02-28', '{}', core.current_user_id())$$,
  'calendar year', 'the annual report covers a calendar year');
INSERT INTO analytics.report (code, title, period_start, period_end, content, created_by, number, revision, status)
VALUES ('RPT-512', 'Monthly QMS performance report', tst.v('m0')::date, tst.v('m1')::date, '{"kpis": [{"id": "KPI-19", "value": 95}]}',
        core.current_user_id(), 'mine', 7, 'approved');
INSERT INTO tst.var SELECT 'r1', id::text FROM analytics.report;
SELECT tst.ok((SELECT number = 'RPT-512-' || to_char(tst.v('m0')::date, 'YYYY-MM') || '-R1' AND revision = 1 AND status = 'draft'
  AND content_sha256 = encode(sha256(convert_to(content::text, 'UTF8')), 'hex') FROM analytics.report),
  'the database numbers the report, sets the revision and the SHA-256, and starts it as a draft');
SELECT tst.raises($$UPDATE analytics.report SET content = '{"kpis": [{"id": "KPI-19", "value": 99}]}'$$, 'never change',
  'the figures of a report never change');
SELECT tst.raises($$UPDATE analytics.report SET status = 'approved'$$, 'cannot go from draft to approved', 'no step is skipped');
SELECT pg_temp.as_user('b');
SELECT tst.raises(format($$UPDATE analytics.report SET status = 'prepared', prepared_by = %L, prepare_signature = pg_temp.sig(%L, 'authored')$$,
  tst.v('b'), tst.v('r1')), 'person who prepared', 'only the author signs it as prepared');
SELECT pg_temp.as_user('a');
SELECT tst.raises(format($$UPDATE analytics.report SET status = 'prepared', prepared_by = %L$$, tst.v('a')), 'needs a signature',
  'preparing needs a signature');
UPDATE analytics.report SET status = 'prepared', prepared_by = core.current_user_id(), prepare_signature = pg_temp.sig(tst.v('r1'), 'authored');
SELECT tst.raises(format($$UPDATE analytics.report SET status = 'reviewed', reviewed_by = %L, review_signature = pg_temp.sig(%L, 'reviewed')$$,
  tst.v('a'), tst.v('r1')), 'another person|author of a record cannot', 'the author does not review');
SELECT pg_temp.as_user('b');
UPDATE analytics.report SET status = 'reviewed', reviewed_by = core.current_user_id(), review_signature = pg_temp.sig(tst.v('r1'), 'reviewed');
SELECT tst.raises(format($$UPDATE analytics.report SET status = 'approved', approved_by = %L, approve_signature = pg_temp.sig(%L, 'approved')$$,
  tst.v('b'), tst.v('r1')), 'third person', 'the reviewer does not approve');
SELECT pg_temp.as_user('c');
UPDATE analytics.report SET status = 'approved', approved_by = core.current_user_id(), approve_signature = pg_temp.sig(tst.v('r1'), 'approved');
SELECT tst.ok((SELECT status = 'approved' AND approved_at IS NOT NULL FROM analytics.report), 'three people signed: the report is approved');
SELECT tst.raises($$UPDATE analytics.report SET status = 'withdrawn', withdrawn_reason = 'Wrong month'$$, 'cannot go from approved',
  'an approved report is not withdrawn');
SELECT tst.raises($$UPDATE analytics.report SET status = 'superseded'$$, 'later revision', 'only a later approved revision supersedes it');

-- a second revision for the same month
SELECT pg_temp.as_user('a');
INSERT INTO analytics.report (code, title, period_start, period_end, content, created_by)
VALUES ('RPT-512', 'Monthly QMS performance report', tst.v('m0')::date, tst.v('m1')::date, '{"kpis": [{"id": "KPI-19", "value": 96}]}', core.current_user_id());
INSERT INTO tst.var SELECT 'r2', id::text FROM analytics.report WHERE revision = 2;
SELECT tst.ok((SELECT number LIKE '%-R2' FROM analytics.report WHERE revision = 2), 'preparing again gives the next revision');
UPDATE analytics.report SET status = 'prepared', prepared_by = core.current_user_id(), prepare_signature = pg_temp.sig(tst.v('r2'), 'authored')
 WHERE id = tst.v('r2')::uuid;
SELECT pg_temp.as_user('c');
UPDATE analytics.report SET status = 'reviewed', reviewed_by = core.current_user_id(), review_signature = pg_temp.sig(tst.v('r2'), 'reviewed')
 WHERE id = tst.v('r2')::uuid;
SELECT pg_temp.as_user('b');
UPDATE analytics.report SET status = 'approved', approved_by = core.current_user_id(), approve_signature = pg_temp.sig(tst.v('r2'), 'approved')
 WHERE id = tst.v('r2')::uuid;
SELECT tst.ok((SELECT string_agg(status, ',' ORDER BY revision) FROM analytics.report) = 'superseded,approved',
  'approving revision 2 supersedes revision 1');
SELECT tst.raises($$DELETE FROM analytics.report$$, 'not allowed|permission denied', 'reports are never deleted');
INSERT INTO analytics.report (code, title, period_start, period_end, content, created_by)
VALUES ('RPT-515', 'Management review KPI pack', tst.v('m0')::date - interval '2 months', tst.v('m1')::date, '{}', core.current_user_id());
SELECT tst.ok((SELECT number = 'RPT-515-' || to_char(tst.v('m0')::date - interval '2 months', 'YYYYMM') || '-' || to_char(tst.v('m0')::date, 'YYYYMM') || '-R1'
  FROM analytics.report WHERE code = 'RPT-515'), 'a management review pack is numbered by its months');
UPDATE analytics.report SET status = 'withdrawn', withdrawn_reason = 'Prepared for the wrong quarter' WHERE code = 'RPT-515';
SELECT tst.ok((SELECT status = 'withdrawn' FROM analytics.report WHERE code = 'RPT-515'), 'an unapproved report can be withdrawn with a reason');
SELECT set_config('app.reason', '', false);
SELECT tst.ok((SELECT ok FROM audit.verify_chain(core.current_tenant())), 'audit chain verifies after report work');
RESET ROLE;

\ir report.sql
