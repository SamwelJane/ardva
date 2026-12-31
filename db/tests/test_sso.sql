-- Single sign-on: HTTPS issuers only; a person links only their own directory account; one account belongs to one
-- person; links never change or disappear; one company never sees another's.
\set ON_ERROR_STOP 1
\pset tuples_only on
\pset format unaligned
\ir helpers.sql

SET ROLE ardva_platform;
INSERT INTO tst.var VALUES ('t', core.provision_tenant('ALPHA', 'Demo Company Alpha (test)', 'cloud', 'pharma',
  'Africa/Nairobi', true, 'admin.alpha', 'Alpha Admin', 'a@alpha.test', 'scrypt$x', 'Test Staff'));
INSERT INTO tst.var VALUES ('t2', core.provision_tenant('BETA', 'Demo Company Beta (test)', 'cloud', 'pharma',
  'Africa/Nairobi', true, 'admin.beta', 'Beta Admin', 'b@beta.test', 'scrypt$x', 'Test Staff'));
SELECT tst.raises('SELECT * FROM core.sso_provider', 'permission denied', 'platform console cannot read a company''s directory settings');
RESET ROLE;
SET ROLE ardva_reporting;
SELECT tst.raises('SELECT * FROM core.sso_provider', 'permission denied', 'nor can the reporting store');
RESET ROLE;
SET ROLE ardva_app;
SELECT set_config('app.tenant_id', tst.v('t'), false);
INSERT INTO tst.var SELECT 'a', id::text FROM core.app_user WHERE username = 'admin.alpha';
SELECT set_config('app.user_id', tst.v('a'), false);
INSERT INTO core.app_user (username, full_name, password_hash) VALUES ('second.person', 'Second Person', 'scrypt$x');
INSERT INTO tst.var SELECT 'b', id::text FROM core.app_user WHERE username = 'second.person';

SELECT tst.raises($$INSERT INTO core.sso_provider (issuer, client_id) VALUES ('http://login.example', 'x')$$, 'sso_provider_issuer_check', 'the directory is reached over HTTPS only');
SELECT tst.raises($$INSERT INTO core.sso_provider (issuer, client_id) VALUES ('https://user@login.example', 'x')$$, 'sso_provider_issuer_check', 'the address carries no credentials');
INSERT INTO core.sso_provider (issuer, client_id, client_secret_enc) VALUES ('https://login.example/t', 'ardva', 'sealed');
SELECT tst.ok((SELECT NOT enabled AND NOT trust_mfa FROM core.sso_provider), 'off, and the second factor still asked here, until someone decides otherwise');
SELECT tst.raises($$INSERT INTO core.sso_provider (issuer, client_id) VALUES ('https://other.example', 'x')$$, 'sso_provider_pkey', 'one directory per company');
SELECT tst.raises($$UPDATE core.sso_provider SET enabled = true$$, 'reason is required', 'a change needs a reason');

INSERT INTO core.sso_identity (user_id, issuer, subject) VALUES (tst.v('a')::uuid, 'https://login.example/t', 'sub-1');
SELECT tst.raises(format($$INSERT INTO core.sso_identity (user_id, issuer, subject) VALUES (%L, 'https://login.example/t', 'sub-2')$$, tst.v('b')),
  'signed-in person only', 'nobody links an account for someone else');
SELECT tst.raises(format($$INSERT INTO core.sso_identity (user_id, issuer, subject) VALUES (%L, 'https://login.example/t', 'sub-9')$$, tst.v('a')),
  'sso_identity_person', 'one directory account per person');
SELECT set_config('app.user_id', tst.v('b'), false);
SELECT tst.raises(format($$INSERT INTO core.sso_identity (user_id, issuer, subject) VALUES (%L, 'https://login.example/t', 'sub-1')$$, tst.v('b')),
  'sso_identity_subject', 'one directory account belongs to one person');
SELECT set_config('app.user_id', tst.v('a'), false);
SELECT set_config('app.reason', 'Left the directory', false);
SELECT tst.raises($$UPDATE core.sso_identity SET subject = 'sub-3'$$, 'never changes', 'a link never changes');
SELECT tst.raises($$DELETE FROM core.sso_identity$$, 'permission denied|cannot be deleted|delete', 'a link is never deleted');
UPDATE core.sso_identity SET unlinked_at = now();
SELECT tst.raises($$UPDATE core.sso_identity SET unlinked_at = NULL$$, 'stays unlinked', 'an unlinked account stays unlinked');
INSERT INTO core.sso_identity (user_id, issuer, subject) VALUES (tst.v('a')::uuid, 'https://login.example/t', 'sub-1');
SELECT tst.ok((SELECT count(*) = 2 FROM core.sso_identity), 'it can be linked again, as a new link');
SELECT tst.ok((SELECT count(*) = 3 FROM audit.audit_event WHERE table_name = 'core.sso_identity'), 'linking and unlinking are in the audit trail');

SELECT set_config('app.tenant_id', tst.v('t2'), false);
SELECT tst.ok((SELECT count(*) = 0 FROM core.sso_provider) AND (SELECT count(*) = 0 FROM core.sso_identity), 'another company sees neither the directory nor the links');
RESET ROLE;

\ir report.sql
