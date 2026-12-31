-- Integrations: API keys, webhooks, notification rules, the outbox and the outbound API (db/sql/0027).

-- name: key_for_prefix
SELECT tenant_id, key_id, key_sha256, scopes, usable, name FROM integration.key_for_prefix(:prefix)

-- name: create_api_key
INSERT INTO integration.api_key (name, prefix, key_sha256, scopes, expires_on, created_by)
VALUES (:name, :prefix, :key_sha256, CAST(:scopes AS text[]), :expires_on, :user_id)
RETURNING id

-- name: list_api_keys
SELECT k.id, k.name, k.prefix, k.scopes, k.expires_on, k.created_at, k.last_used_at, k.revoked_at, k.revoke_reason, k.row_version,
       u.full_name AS created_by_name, k.revoked_at IS NULL AND k.expires_on >= current_date AS usable,
       (SELECT count(*) FROM integration.api_access a WHERE a.key_id = k.id AND a.at >= now() - interval '30 days') AS calls_30_days
  FROM integration.api_key k JOIN core.app_user u ON u.id = k.created_by ORDER BY k.created_at DESC

-- name: revoke_api_key
UPDATE integration.api_key SET revoked_at = clock_timestamp(), revoked_by = :user_id, revoke_reason = :reason
 WHERE id = :key_id AND revoked_at IS NULL AND row_version = :row_version
RETURNING row_version

-- name: touch_api_key
UPDATE integration.api_key SET last_used_at = clock_timestamp() WHERE id = :key_id AND (last_used_at IS NULL OR last_used_at < now() - interval '1 minute')

-- name: log_api_access
INSERT INTO integration.api_access (key_id, method, path, status, rows) VALUES (:key_id, :method, :path, :status, :rows)

-- name: create_webhook
INSERT INTO integration.webhook (id, name, url, events, secret_enc, created_by)
VALUES (:id, :name, :url, CAST(:events AS text[]), :secret_enc, :user_id)
RETURNING id

-- name: list_webhooks
SELECT w.id, w.name, w.url, w.events, w.active, w.created_at, w.row_version, u.full_name AS created_by_name,
       (SELECT count(*) FROM integration.outbox o WHERE o.webhook_id = w.id AND o.status = 'pending') AS pending,
       (SELECT count(*) FROM integration.outbox o WHERE o.webhook_id = w.id AND o.status = 'dead') AS dead
  FROM integration.webhook w JOIN core.app_user u ON u.id = w.created_by ORDER BY w.created_at DESC

-- name: set_webhook_active
UPDATE integration.webhook SET active = CAST(:active AS boolean) WHERE id = :webhook_id AND row_version = :row_version
RETURNING row_version

-- name: test_webhook
SELECT integration.test_webhook(:webhook_id)

-- name: create_notify_rule
INSERT INTO integration.notify_rule (event, channel, role_code, created_by) VALUES (:event, :channel, :role_code, :user_id)
RETURNING id

-- name: list_notify_rules
SELECT r.id, r.event, r.channel, r.role_code, ro.name AS role_name, r.active, r.row_version
  FROM integration.notify_rule r LEFT JOIN core.role ro ON ro.code = r.role_code ORDER BY r.event, r.channel

-- name: set_notify_rule_active
UPDATE integration.notify_rule SET active = CAST(:active AS boolean) WHERE id = :rule_id AND row_version = :row_version
RETURNING row_version

-- name: recent_outbox
SELECT o.id, o.channel, coalesce(w.name, o.address) AS target, o.event, o.payload, o.status, o.attempts, o.last_error, o.created_at, o.sent_at
  FROM integration.outbox o LEFT JOIN integration.webhook w ON w.id = o.webhook_id ORDER BY o.created_at DESC LIMIT 100

-- name: outbox_due
SELECT o.id, o.channel, o.webhook_id, o.address, o.event, o.payload, o.attempts, w.url, w.secret_enc
  FROM integration.outbox o LEFT JOIN integration.webhook w ON w.id = o.webhook_id
 WHERE o.status = 'pending' AND o.next_attempt_at <= now() ORDER BY o.created_at LIMIT :limit
   FOR UPDATE OF o SKIP LOCKED

-- name: outbox_sent
UPDATE integration.outbox SET status = 'sent', attempts = attempts + 1, last_error = NULL WHERE id = :outbox_id

-- name: outbox_failed
UPDATE integration.outbox SET attempts = attempts + 1, last_error = left(:error, 500),
       status = CASE WHEN CAST(:dead AS boolean) THEN 'dead' ELSE 'pending' END,
       next_attempt_at = clock_timestamp() + make_interval(mins => CAST(:wait_minutes AS integer))
 WHERE id = :outbox_id

-- name: company_name
SELECT name FROM platform.tenant WHERE id = core.current_tenant()

-- name: ext_batches
SELECT b.number, m.product, b.status, b.planned_qty, b.yield_qty, m.unit, b.started_at, b.completed_at, b.released_at
  FROM prod.batch b JOIN prod.mbr m ON m.id = b.mbr_id
 WHERE (CAST(:status AS text) IS NULL OR b.status = CAST(:status AS text))
   AND (CAST(:since AS timestamptz) IS NULL OR coalesce(b.released_at, b.completed_at, b.started_at, b.created_at) >= CAST(:since AS timestamptz))
 ORDER BY b.number LIMIT 1000

-- name: ext_deviations
SELECT d.number, d.title, d.category, d.classification, d.status, dep.code AS department, d.reported_at, d.due_date, d.closed_at
  FROM quality.deviation d LEFT JOIN core.department dep ON dep.id = d.department_id
 WHERE d.status <> 'cancelled' AND (CAST(:since AS timestamptz) IS NULL OR d.reported_at >= CAST(:since AS timestamptz))
 ORDER BY d.reported_at LIMIT 1000

-- name: ext_lots
SELECT l.number, m.code AS material_code, m.name AS material_name, l.status, l.expiry_date, stock.balance(l.id) AS balance, m.unit
  FROM stock.lot l JOIN stock.material m ON m.id = l.material_id
 WHERE (CAST(:status AS text) IS NULL OR l.status = CAST(:status AS text))
 ORDER BY l.number LIMIT 1000

-- name: webhook_exists
SELECT id FROM integration.webhook WHERE id = :webhook_id

-- name: notify_rule_exists
SELECT id FROM integration.notify_rule WHERE id = :rule_id
