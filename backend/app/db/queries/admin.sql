-- Company administration: people, roles, sites, departments, settings,
-- module switches, numbering, support access, files, signatures.

-- name: list_users
SELECT u.id, u.username, u.full_name, u.email, u.mobile, u.job_title, u.department_id, d.name AS department_name,
       EXISTS (SELECT 1 FROM core.sso_identity i WHERE i.user_id = u.id AND i.unlinked_at IS NULL) AS sso_linked,
       u.status, u.mfa_enabled, u.must_change_password, u.last_sign_in_at, u.row_version,
       coalesce((SELECT json_agg(json_build_object(
                   'id', ra.id, 'role_id', r.id, 'role_code', r.code, 'role_name', r.name,
                   'department_id', ra.department_id, 'valid_from', ra.valid_from, 'valid_to', ra.valid_to)
                   ORDER BY r.name)
                   FROM core.role_assignment ra JOIN core.role r ON r.id = ra.role_id
                  WHERE ra.user_id = u.id AND ra.active), '[]'::json) AS roles
  FROM core.app_user u
  LEFT JOIN core.department d ON d.id = u.department_id
 WHERE (CAST(:search AS text) IS NULL OR u.username ILIKE '%' || :search || '%' OR u.full_name ILIKE '%' || :search || '%')
   AND (CAST(:status AS text) IS NULL OR u.status = :status)
 ORDER BY u.full_name
 LIMIT :limit OFFSET :offset

-- name: get_user
SELECT id, username, full_name, email, job_title, department_id, status, mfa_enabled,
       must_change_password, row_version
  FROM core.app_user WHERE id = :user_id

-- name: create_user
INSERT INTO core.app_user (username, full_name, email, job_title, department_id, password_hash, must_change_password)
VALUES (lower(:username), :full_name, :email, :job_title, :department_id, :password_hash, true)
RETURNING id, row_version

-- name: update_user
UPDATE core.app_user
   SET full_name = :full_name, email = :email, job_title = :job_title, department_id = :department_id
 WHERE id = :user_id AND row_version = :row_version
RETURNING row_version

-- name: set_user_mobile
UPDATE core.app_user SET mobile = :mobile WHERE id = :user_id RETURNING row_version

-- name: set_user_status
UPDATE core.app_user
   SET status = :status,
       locked_until = CASE WHEN :status = 'active' THEN NULL ELSE locked_until END,
       failed_attempts = CASE WHEN :status = 'active' THEN 0 ELSE failed_attempts END
 WHERE id = :user_id AND row_version = :row_version
RETURNING row_version

-- name: set_badge
UPDATE core.app_user SET badge_hash = :badge_hash, pin_hash = :pin_hash WHERE id = :user_id
RETURNING row_version

-- name: list_roles
SELECT id, code, name, description, permissions, is_system, active, row_version,
       (SELECT count(*) FROM core.role_assignment ra WHERE ra.role_id = r.id AND ra.active) AS holders
  FROM core.role r ORDER BY is_system DESC, name

-- name: create_role
INSERT INTO core.role (code, name, description, permissions)
VALUES (:code, :name, :description, :permissions)
RETURNING id, row_version

-- name: update_role
UPDATE core.role SET name = :name, description = :description, permissions = :permissions, active = :active
 WHERE id = :role_id AND row_version = :row_version
RETURNING row_version

-- name: assign_role
INSERT INTO core.role_assignment (user_id, role_id, department_id, valid_from, valid_to)
VALUES (:user_id, :role_id, :department_id, :valid_from, :valid_to)
RETURNING id

-- name: end_assignment
UPDATE core.role_assignment SET active = false, valid_to = least(coalesce(valid_to, current_date), current_date)
 WHERE id = :assignment_id AND active
RETURNING user_id

-- name: list_sites
SELECT id, code, name, address, active, row_version FROM core.site ORDER BY code

-- name: create_site
INSERT INTO core.site (code, name, address) VALUES (upper(:code), :name, :address) RETURNING id, row_version

-- name: list_departments
SELECT d.id, d.code, d.name, d.site_id, s.name AS site_name, d.active, d.row_version
  FROM core.department d LEFT JOIN core.site s ON s.id = d.site_id ORDER BY d.name

-- name: create_department
INSERT INTO core.department (code, name, site_id) VALUES (upper(:code), :name, :site_id) RETURNING id, row_version

-- name: update_department
UPDATE core.department SET name = :name, site_id = :site_id, active = :active
 WHERE id = :department_id AND row_version = :row_version
RETURNING row_version

-- name: get_settings
SELECT password_min_length, password_max_age_days, password_history, lockout_threshold, lockout_minutes,
       session_idle_minutes, mfa_required, signature_second_factor, row_version
  FROM core.tenant_setting

-- name: update_settings
UPDATE core.tenant_setting
   SET password_min_length = :password_min_length, password_max_age_days = :password_max_age_days,
       password_history = :password_history, lockout_threshold = :lockout_threshold,
       lockout_minutes = :lockout_minutes, session_idle_minutes = :session_idle_minutes,
       mfa_required = :mfa_required, signature_second_factor = :signature_second_factor
 WHERE row_version = :row_version
RETURNING row_version

-- name: list_modules
SELECT m.code, m.name, m.description, m.sort, tm.enabled, tm.row_version, tm.updated_at
  FROM core.tenant_module tm JOIN platform.module m ON m.code = tm.module_code
 ORDER BY m.sort

-- name: module_for_update
SELECT module_code, enabled, row_version FROM core.tenant_module WHERE module_code = :code FOR UPDATE

-- name: set_module
UPDATE core.tenant_module SET enabled = :enabled
 WHERE module_code = :code AND row_version = :row_version
RETURNING row_version

-- name: list_numbering
SELECT key, pattern, next_value, reset_yearly, counter_scope, row_version,
       (core.config_now('qms_settings', 'qms')).content -> 'numbering' ? key AS controlled
  FROM core.number_sequence ORDER BY key

-- name: create_numbering
INSERT INTO core.number_sequence (key, pattern, reset_yearly, counter_scope) VALUES (:key, :pattern, :reset_yearly, :counter_scope)
RETURNING row_version

-- name: update_numbering
UPDATE core.number_sequence SET pattern = :pattern, reset_yearly = :reset_yearly, counter_scope = :counter_scope
 WHERE key = :key AND row_version = :row_version
RETURNING row_version

-- name: list_support_grants
SELECT g.id, g.clause_ref, g.purpose, g.valid_from, g.valid_to, g.revoked_at, u.full_name AS granted_by_name,
       g.revoked_at IS NULL AND clock_timestamp() BETWEEN g.valid_from AND g.valid_to AS in_force
  FROM core.support_access_grant g JOIN core.app_user u ON u.id = g.granted_by
 ORDER BY g.valid_from DESC

-- name: create_support_grant
INSERT INTO core.support_access_grant (granted_by, clause_ref, purpose, valid_to)
VALUES (:granted_by, :clause_ref, :purpose, clock_timestamp() + make_interval(days => CAST(:days AS int)))
RETURNING id

-- name: revoke_support_grant
UPDATE core.support_access_grant SET revoked_at = clock_timestamp()
 WHERE id = :grant_id AND revoked_at IS NULL
RETURNING id

-- name: create_file
INSERT INTO core.file_object (sha256, size_bytes, content_type, original_name, storage_key, retention_class, created_by)
VALUES (:sha256, :size_bytes, :content_type, :original_name, :storage_key, :retention_class, :created_by)
RETURNING id, created_at

-- name: get_file
SELECT id, sha256, size_bytes, content_type, original_name, storage_key, retention_class, legal_hold, created_at
  FROM core.file_object WHERE id = :file_id

-- name: insert_signature
INSERT INTO core.e_signature (record_table, record_id, record_version, meaning, signer_user_id, signer_username,
                              signer_name, content_sha256, auth_method, reason)
VALUES (:record_table, :record_id, :record_version, :meaning, :signer_user_id, '', '', :content_sha256,
        :auth_method, :reason)
RETURNING id, signer_name, signer_username, signed_at

-- name: signatures_for_record
SELECT id, record_version, meaning, signer_user_id, signer_username, signer_name, signed_at,
       content_sha256, auth_method, reason
  FROM core.e_signature WHERE record_table = :record_table AND record_id = :record_id
 ORDER BY signed_at

-- name: set_signature_context
SELECT set_config('app.signature_id', CAST(:signature_id AS text), true)

-- name: set_reason
SELECT set_config('app.reason', coalesce(CAST(:reason AS text), ''), true)

-- name: get_role
SELECT id, code, name, description, permissions, is_system, active, row_version FROM core.role WHERE id = :role_id

-- name: get_department
SELECT id, code, name, site_id, active, row_version FROM core.department WHERE id = :department_id

-- name: get_numbering
SELECT key, pattern, next_value, reset_yearly, row_version FROM core.number_sequence WHERE key = :key

-- name: get_assignment
SELECT id, user_id, role_id, department_id, active FROM core.role_assignment WHERE id = :assignment_id

-- name: role_by_code
SELECT id, code, name FROM core.role WHERE code = :code

-- name: list_permissions
SELECT p.code, p.module_code, p.description FROM platform.permission p
 WHERE p.module_code IS NULL
    OR p.module_code IN (SELECT module_code FROM core.tenant_module WHERE enabled)
 ORDER BY p.module_code NULLS FIRST, p.code

-- name: all_permission_codes
SELECT code FROM platform.permission

-- name: module_enabled
SELECT enabled FROM core.tenant_module WHERE module_code = :code

-- name: add_module_roles
SELECT core.add_module_roles(:code) AS added

-- name: ensure_numbering
INSERT INTO core.number_sequence (key, pattern, reset_yearly) VALUES (:key, :pattern, false)
ON CONFLICT (tenant_id, key) DO NOTHING

-- name: next_number
SELECT core.next_number(:key) AS number

-- name: module_role_gaps
SELECT role_code, role_name, missing, new_role FROM core.module_role_gaps(:module)

-- name: sync_module_roles
SELECT core.sync_module_roles(:module)
