-- Sign-in, sessions, second factor and passwords.
-- Each block starts with "-- name:"; parameters are written :name.

-- name: tenant_for_code
SELECT core.tenant_id_for_code(:code) AS tenant_id

-- name: user_for_sign_in
SELECT u.id, u.username, u.full_name, u.status, u.password_hash, u.locked_until,
       u.locked_until IS NOT NULL AND u.locked_until <= clock_timestamp() AS lock_expired,
       u.must_change_password, u.mfa_enabled, u.mfa_secret_enc, u.mfa_last_step,
       u.password_changed_at < clock_timestamp() - make_interval(days => s.password_max_age_days)
         AND s.password_max_age_days > 0 AS password_expired,
       s.lockout_threshold, s.lockout_minutes, s.mfa_required, s.session_idle_minutes,
       s.signature_second_factor, s.password_min_length, s.password_history
  FROM core.app_user u CROSS JOIN core.tenant_setting s
 WHERE u.username = lower(:username)

-- name: user_for_badge
SELECT u.id, u.username, u.full_name, u.status, u.pin_hash, u.locked_until,
       u.locked_until IS NOT NULL AND u.locked_until <= clock_timestamp() AS lock_expired,
       s.lockout_threshold, s.lockout_minutes, s.session_idle_minutes
  FROM core.app_user u CROSS JOIN core.tenant_setting s
 WHERE u.badge_hash = :badge_hash

-- name: user_security
SELECT u.id, u.username, u.full_name, u.status, u.password_hash, u.pin_hash, u.mfa_enabled,
       u.mfa_secret_enc, u.mfa_last_step, s.lockout_threshold, s.lockout_minutes,
       s.signature_second_factor, s.password_min_length, s.password_history
  FROM core.app_user u CROSS JOIN core.tenant_setting s
 WHERE u.id = :user_id

-- name: record_failed_attempt
UPDATE core.app_user SET failed_attempts = failed_attempts + 1
 WHERE id = :user_id
RETURNING failed_attempts

-- name: lock_user
UPDATE core.app_user
   SET status = 'locked', locked_until = clock_timestamp() + make_interval(mins => CAST(:minutes AS int))
 WHERE id = :user_id AND status = 'active'

-- name: end_expired_lock
UPDATE core.app_user SET status = 'active', locked_until = NULL, failed_attempts = 0
 WHERE id = :user_id AND status = 'locked' AND locked_until <= clock_timestamp()

-- name: sign_in_succeeded
UPDATE core.app_user SET failed_attempts = 0, last_sign_in_at = clock_timestamp()
 WHERE id = :user_id

-- name: create_session
INSERT INTO core.session (user_id, token_hash, mfa_verified, expires_at, ip, user_agent)
VALUES (:user_id, :token_hash, :mfa_verified, clock_timestamp() + make_interval(hours => CAST(:hours AS int)),
        CAST(:ip AS inet), :user_agent)
RETURNING id

-- name: session_by_token
SELECT s.id, s.user_id, s.mfa_verified, u.username, u.full_name, u.status, u.must_change_password,
       u.mfa_enabled, st.mfa_required, st.session_idle_minutes,
       u.password_changed_at < clock_timestamp() - make_interval(days => st.password_max_age_days)
         AND st.password_max_age_days > 0 AS password_expired,
       clock_timestamp() - s.last_seen_at > make_interval(mins => st.session_idle_minutes) AS idle_expired,
       s.expires_at < clock_timestamp() AS expired
  FROM core.session s
  JOIN core.app_user u ON u.id = s.user_id
 CROSS JOIN core.tenant_setting st
 WHERE s.token_hash = :token_hash AND s.revoked_at IS NULL

-- name: touch_session
UPDATE core.session SET last_seen_at = clock_timestamp() WHERE id = :session_id

-- name: mark_session_mfa
UPDATE core.session SET mfa_verified = true WHERE id = :session_id

-- name: revoke_session
UPDATE core.session SET revoked_at = clock_timestamp() WHERE id = :session_id AND revoked_at IS NULL

-- name: revoke_user_sessions
UPDATE core.session SET revoked_at = clock_timestamp() WHERE user_id = :user_id AND revoked_at IS NULL

-- name: grants_for_user
SELECT permission, department_id FROM core.user_permissions(:user_id)

-- name: set_mfa_secret
UPDATE core.app_user SET mfa_secret_enc = :secret, mfa_enabled = false, mfa_last_step = NULL
 WHERE id = :user_id

-- name: enable_mfa
UPDATE core.app_user SET mfa_enabled = true, mfa_last_step = :step WHERE id = :user_id

-- name: set_mfa_step
UPDATE core.app_user SET mfa_last_step = :step WHERE id = :user_id

-- name: recent_password_hashes
SELECT password_hash FROM core.password_history
 WHERE user_id = :user_id ORDER BY created_at DESC LIMIT :n

-- name: set_password
UPDATE core.app_user
   SET password_hash = :hash, password_changed_at = clock_timestamp(), must_change_password = :must_change
 WHERE id = :user_id

-- name: add_password_history
INSERT INTO core.password_history (user_id, password_hash) VALUES (:user_id, :hash)

-- name: log_event
SELECT audit.log_event(:action, :table_name, :record_id, CAST(:details AS jsonb), :reason) AS id

-- name: enabled_modules
SELECT m.code, m.name, m.sort FROM core.tenant_module tm
  JOIN platform.module m ON m.code = tm.module_code
 WHERE tm.enabled ORDER BY m.sort

-- name: current_tenant
SELECT id, code, name, status, hosting, industry, time_zone, is_demo FROM platform.tenant
