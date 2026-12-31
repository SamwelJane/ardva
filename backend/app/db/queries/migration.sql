-- Import and migration tools (db/sql/0026_migration.sql; app/services/migration.py).

-- name: migration_targets
SELECT kind, table_name, title, module_code FROM migration.target ORDER BY title

-- name: migration_columns
SELECT a.attname AS column_name, format_type(a.atttypid, a.atttypmod) AS data_type
  FROM migration.target t JOIN pg_attribute a ON a.attrelid = t.table_name::regclass AND a.attnum > 0 AND NOT a.attisdropped
 WHERE t.kind = :kind ORDER BY a.attnum

-- name: migration_loaded_already
SELECT number FROM migration.run WHERE kind = :kind AND file_sha256 = :file_sha256 AND status = 'loaded'

-- name: migration_user
SELECT id FROM core.app_user WHERE username = lower(:value)

-- name: migration_department
SELECT id FROM core.department WHERE code = upper(:value)

-- name: migration_deviation
SELECT id FROM quality.deviation WHERE number = :value

-- name: migration_mbr
SELECT id FROM prod.mbr WHERE code = upper(:value) AND status = 'approved' ORDER BY version DESC LIMIT 1

-- name: migration_asset
SELECT id FROM eng.asset WHERE number = upper(:value)

-- name: create_migration_run
INSERT INTO migration.run (kind, source_system, file_name, file_sha256, rows, rejected, demo, created_by)
VALUES (:kind, :source_system, :file_name, :file_sha256, CAST(:rows AS jsonb), CAST(:rejected AS jsonb), CAST(:demo AS boolean), :user_id)
RETURNING id, number

-- name: list_migration_runs
SELECT r.id, r.number, r.kind, t.title AS kind_title, r.source_system, r.file_name, r.status, jsonb_array_length(r.rows) AS rows_count,
       jsonb_array_length(r.rejected) AS rejected_count, r.demo, r.created_at, u.full_name AS created_by_name
  FROM migration.run r JOIN migration.target t ON t.kind = r.kind JOIN core.app_user u ON u.id = r.created_by
 WHERE (NOT CAST(:open_only AS boolean) OR r.status IN ('prepared', 'rehearsed', 'rehearsal_failed', 'approved'))
   AND (CAST(:search AS text) IS NULL OR r.number ILIKE '%' || CAST(:search AS text) || '%' OR r.file_name ILIKE '%' || CAST(:search AS text) || '%')
 ORDER BY r.created_at DESC
 LIMIT 500

-- name: get_migration_run
SELECT r.*, t.title AS kind_title, t.table_name, jsonb_array_length(r.rows) AS rows_count, jsonb_array_length(r.rejected) AS rejected_count,
       u.full_name AS created_by_name, au.full_name AS approved_by_name
  FROM migration.run r JOIN migration.target t ON t.kind = r.kind JOIN core.app_user u ON u.id = r.created_by
  LEFT JOIN core.app_user au ON au.id = r.approved_by
 WHERE r.id = :record_id

-- name: migration_load
SELECT migration.load(:record_id, CAST(:live AS boolean))

-- name: approve_migration_run
UPDATE migration.run SET status = 'approved', approved_by = :user_id, approve_signature = :signature_id
 WHERE id = :record_id AND status = 'rehearsed' AND row_version = :row_version
RETURNING row_version

-- name: cancel_migration_run
UPDATE migration.run SET status = 'cancelled', cancel_reason = :reason
 WHERE id = :record_id AND status IN ('prepared', 'rehearsed', 'rehearsal_failed', 'approved') AND row_version = :row_version
RETURNING row_version

-- name: advance_numbering
UPDATE core.number_sequence SET next_value = greatest(next_value, CAST(:next_value AS bigint)) WHERE key = :key
RETURNING next_value

-- name: demo_history_loaded
SELECT number FROM migration.run WHERE demo AND status = 'loaded' LIMIT 1

-- name: demo_people
SELECT id FROM core.app_user WHERE status = 'active' ORDER BY username LIMIT 8

-- name: company_is_demo
SELECT is_demo FROM platform.tenant WHERE id = core.current_tenant()
