-- Single sign-on: the company's directory and which directory account belongs to which person.

-- name: sso_provider
SELECT issuer, client_id, client_secret_enc, trust_mfa, enabled, row_version FROM core.sso_provider

-- name: create_sso_provider
INSERT INTO core.sso_provider (issuer, client_id, client_secret_enc, trust_mfa, enabled)
VALUES (:issuer, :client_id, :client_secret_enc, :trust_mfa, :enabled)
RETURNING row_version

-- name: update_sso_provider
UPDATE core.sso_provider
   SET issuer = :issuer, client_id = :client_id, client_secret_enc = :client_secret_enc, trust_mfa = :trust_mfa,
       enabled = :enabled
 WHERE row_version = :row_version
RETURNING row_version

-- name: user_for_sso
SELECT u.id, u.username, u.status, u.must_change_password, u.mfa_enabled, s.mfa_required,
       u.locked_until IS NOT NULL AND u.locked_until <= clock_timestamp() AS lock_expired,
       u.password_changed_at < clock_timestamp() - make_interval(days => s.password_max_age_days)
         AND s.password_max_age_days > 0 AS password_expired
  FROM core.sso_identity i
  JOIN core.app_user u ON u.id = i.user_id
 CROSS JOIN core.tenant_setting s
 WHERE i.issuer = :issuer AND i.subject = :subject AND i.unlinked_at IS NULL

-- name: sso_link
SELECT id, issuer, linked_at FROM core.sso_identity WHERE user_id = :user_id AND unlinked_at IS NULL

-- name: create_sso_link
INSERT INTO core.sso_identity (user_id, issuer, subject) VALUES (:user_id, :issuer, :subject) RETURNING id

-- name: end_sso_link
UPDATE core.sso_identity SET unlinked_at = clock_timestamp()
 WHERE user_id = :user_id AND unlinked_at IS NULL
RETURNING id
