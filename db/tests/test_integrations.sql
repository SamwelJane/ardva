-- Integrations: events written to the outbox in the same transaction as the change, for the webhooks that want
-- them and the people a rule names; what is sent never changes; API keys keep only their hash and stay revoked.
\set ON_ERROR_STOP 1
\pset tuples_only on
\pset format unaligned
\ir helpers.sql

SET ROLE ardva_platform;
INSERT INTO tst.var VALUES ('t', core.provision_tenant('ALPHA', 'Demo Company Alpha (test)', 'cloud', 'pharma',
  'Africa/Nairobi', true, 'admin.alpha', 'Alpha Admin', 'a@alpha.test', 'scrypt$x', 'Test Staff'));
SELECT tst.raises('SELECT * FROM integration.outbox', 'permission denied', 'platform console cannot read the outbox');
RESET ROLE;
SET ROLE ardva_app;
SELECT set_config('app.tenant_id', tst.v('t'), false);
INSERT INTO tst.var SELECT 'a', id::text FROM core.app_user WHERE username = 'admin.alpha';
SELECT set_config('app.user_id', tst.v('a'), false);
SELECT set_config('app.reason', 'Test', false);
SELECT core.add_module_roles('quality');
UPDATE core.app_user SET mobile = '+254700000001' WHERE id = tst.v('a')::uuid;
SELECT tst.raises($$UPDATE core.app_user SET mobile = '0700 000' WHERE username = 'admin.alpha'$$, 'app_user_mobile_check', 'a mobile number is written in full with the country code');
INSERT INTO core.role_assignment (user_id, role_id) SELECT tst.v('a')::uuid, id FROM core.role WHERE code = 'qa_reviewer' LIMIT 1;
INSERT INTO tst.var SELECT 'role', code FROM core.role r JOIN core.role_assignment ra ON ra.role_id = r.id WHERE ra.user_id = tst.v('a')::uuid AND r.code <> 'company_admin' LIMIT 1;

SELECT tst.raises($$INSERT INTO integration.webhook (name, url, events, secret_enc, created_by)
  VALUES ('Client ERP', 'http://erp.example/hook', '{deviation.closed}', 'x', core.current_user_id())$$, 'webhook_url_check', 'webhooks are HTTPS only');
INSERT INTO integration.webhook (name, url, events, secret_enc, created_by)
VALUES ('Client ERP', 'https://erp.example/hook', '{deviation.reported,deviation.closed}', 'sealed', core.current_user_id());
INSERT INTO integration.notify_rule (event, channel, role_code, created_by) VALUES
  ('deviation.reported', 'email', tst.v('role'), core.current_user_id()), ('deviation.reported', 'sms', tst.v('role'), core.current_user_id());
SELECT tst.raises($$INSERT INTO integration.outbox (channel, address, event, payload) VALUES ('email', 'x@y.z', 'deviation.closed', '{}')$$,
  'permission denied', 'nobody writes to the outbox directly: only events do');

INSERT INTO quality.deviation (number, title, description, category, occurred_at, discovered_at, immediate_action, reported_by)
VALUES ('DEV-1', 'Temperature high', 'Cold room at 9 C for two hours', 'equipment', now() - interval '3 hours', now() - interval '1 hour',
        'Stock moved to cold room 2', core.current_user_id());
SELECT tst.ok((SELECT array_agg(channel || ':' || coalesce(address, 'hook') ORDER BY channel) FROM integration.outbox)
  = ARRAY['email:a@alpha.test', 'sms:+254700000001', 'webhook:hook'], 'reporting a deviation queues the webhook, the email and the SMS');
SELECT tst.ok((SELECT bool_and(payload ->> 'number' = 'DEV-1' AND NOT payload ? 'reported_by' AND NOT payload ? 'description') FROM integration.outbox),
  'the message names the record, not the people or the details');
SELECT tst.raises($$UPDATE integration.outbox SET payload = '{}'$$, 'permission denied|never changes', 'what is sent never changes');
UPDATE integration.outbox SET status = 'sent', attempts = 1 WHERE channel = 'email';
SELECT tst.ok((SELECT sent_at IS NOT NULL FROM integration.outbox WHERE channel = 'email'), 'a sent message records when');
SELECT tst.raises($$UPDATE integration.outbox SET status = 'pending', attempts = 2 WHERE channel = 'email'$$, 'stays as it is', 'a sent message stays sent');
UPDATE integration.outbox SET attempts = 1, last_error = 'gateway timeout' WHERE channel = 'sms';
SELECT tst.raises($$UPDATE integration.outbox SET attempts = 0 WHERE channel = 'sms'$$, 'only count up', 'attempts only count up');
SELECT tst.ok((SELECT integration.test_webhook(id) IS NOT NULL FROM integration.webhook), 'a test message can be sent to a webhook');

-- API keys
INSERT INTO integration.api_key (name, prefix, key_sha256, scopes, expires_on, created_by)
VALUES ('Client BI', 'abcdefghij', repeat('b', 64), '{kpis.read}', current_date + 90, core.current_user_id());
SELECT tst.raises($$INSERT INTO integration.api_key (name, prefix, key_sha256, scopes, expires_on, created_by)
  VALUES ('Too wide', 'abcdefghik', repeat('c', 64), '{kpis.write}', current_date + 90, core.current_user_id())$$, 'api_key_scopes_check', 'keys only read');
SELECT tst.raises($$INSERT INTO integration.api_key (name, prefix, key_sha256, scopes, expires_on, created_by)
  VALUES ('Forever', 'abcdefghil', repeat('d', 64), '{kpis.read}', current_date + 400, core.current_user_id())$$, 'check', 'a key lasts at most a year');
SELECT tst.ok((SELECT usable AND key_sha256 = repeat('b', 64) FROM integration.key_for_prefix('abcdefghij')), 'a key is found by its prefix');
SELECT tst.raises($$UPDATE integration.api_key SET scopes = '{kpis.read,batches.read}'$$, 'never changes', 'a key''s scopes never change');
UPDATE integration.api_key SET revoked_at = now(), revoked_by = core.current_user_id(), revoke_reason = 'Contract ended';
SELECT tst.ok((SELECT NOT usable FROM integration.key_for_prefix('abcdefghij')), 'a revoked key is not usable');
SELECT tst.raises($$UPDATE integration.api_key SET revoked_at = NULL$$, 'stays revoked', 'a revoked key stays revoked');
INSERT INTO integration.api_access (key_id, method, path, status, rows) SELECT id, 'GET', '/api/ext/v1/kpis', 200, 63 FROM integration.api_key;
SELECT tst.raises($$UPDATE integration.api_access SET status = 500$$, 'permission denied|never changed', 'the access log is never changed');
SELECT set_config('app.reason', '', false);
SELECT tst.ok((SELECT ok FROM audit.verify_chain(core.current_tenant())), 'audit chain verifies after integration work');
RESET ROLE;

\ir report.sql
