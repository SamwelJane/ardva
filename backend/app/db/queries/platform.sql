-- Platform console (connects as ardva_platform; configuration only).

-- name: staff_for_sign_in
SELECT id, email, full_name, password_hash, mfa_enabled, mfa_secret_enc, mfa_last_step, status,
       failed_attempts, locked_until, locked_until IS NOT NULL AND locked_until <= clock_timestamp() AS lock_expired
  FROM platform.staff WHERE email = lower(:email)

-- name: staff_failed
UPDATE platform.staff SET failed_attempts = failed_attempts + 1,
       status = CASE WHEN failed_attempts + 1 >= 5 THEN 'locked' ELSE status END,
       locked_until = CASE WHEN failed_attempts + 1 >= 5 THEN clock_timestamp() + interval '30 minutes' ELSE locked_until END
 WHERE id = :staff_id
RETURNING status

-- name: staff_unlock_expired
UPDATE platform.staff SET status = 'active', failed_attempts = 0, locked_until = NULL
 WHERE id = :staff_id AND status = 'locked' AND locked_until <= clock_timestamp()

-- name: staff_ok
UPDATE platform.staff SET failed_attempts = 0 WHERE id = :staff_id

-- name: staff_set_mfa_step
UPDATE platform.staff SET mfa_last_step = :step WHERE id = :staff_id

-- name: staff_create_session
INSERT INTO platform.staff_session (staff_id, token_hash, mfa_verified, expires_at)
VALUES (:staff_id, :token_hash, :mfa_verified, clock_timestamp() + interval '8 hours')
RETURNING id

-- name: staff_session
SELECT ss.id, ss.staff_id, ss.mfa_verified, s.email, s.full_name, s.status, s.mfa_enabled, s.mfa_secret_enc,
       s.mfa_last_step, s.role, s.must_change_password,
       clock_timestamp() - ss.last_seen_at > interval '15 minutes' AS idle_expired,
       ss.expires_at < clock_timestamp() AS expired
  FROM platform.staff_session ss JOIN platform.staff s ON s.id = ss.staff_id
 WHERE ss.token_hash = :token_hash AND ss.revoked_at IS NULL

-- name: staff_touch
UPDATE platform.staff_session SET last_seen_at = clock_timestamp() WHERE id = :session_id

-- name: staff_session_mfa
UPDATE platform.staff_session SET mfa_verified = true WHERE id = :session_id

-- name: staff_revoke
UPDATE platform.staff_session SET revoked_at = clock_timestamp() WHERE id = :session_id

-- name: platform_event
INSERT INTO platform.platform_event (staff_id, actor, action, target, details, tenant_id)
VALUES (:staff_id, :actor, :action, :target, CAST(:details AS jsonb), CAST(:tenant_id AS uuid))

-- name: list_tenants
SELECT id, code, name, status, hosting, industry, time_zone, is_demo, created_at, row_version
  FROM platform.tenant ORDER BY name

-- name: provision_tenant
SELECT core.provision_tenant(:code, :name, :hosting, :industry, :time_zone, :is_demo, lower(:admin_username),
                             :admin_full_name, :admin_email, :admin_password_hash, :staff_name) AS tenant_id

-- name: set_tenant_status
UPDATE platform.tenant SET status = :status WHERE id = :tenant_id AND row_version = :row_version
RETURNING row_version

-- name: list_catalogue
SELECT code, name, description, sort FROM platform.module ORDER BY sort
