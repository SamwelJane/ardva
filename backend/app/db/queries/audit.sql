-- Audit trail review and verification.

-- name: search_audit
SELECT id, occurred_at, user_id, actor, action, table_name, record_id, changes, reason, signature_id
  FROM audit.audit_event
 WHERE (CAST(:table_name AS text) IS NULL OR table_name = :table_name)
   AND (CAST(:record_id AS text) IS NULL OR record_id = :record_id)
   AND (CAST(:user_id AS uuid) IS NULL OR user_id = CAST(:user_id AS uuid))
   AND (CAST(:action AS text) IS NULL OR action = :action)
   AND (CAST(:date_from AS timestamptz) IS NULL OR occurred_at >= CAST(:date_from AS timestamptz))
   AND (CAST(:date_to AS timestamptz) IS NULL OR occurred_at < CAST(:date_to AS timestamptz))
   AND (CAST(:before_id AS bigint) IS NULL OR id < CAST(:before_id AS bigint))
 ORDER BY id DESC
 LIMIT :limit

-- name: verify_chain
SELECT ok, checked, first_bad_id FROM audit.verify_chain(core.current_tenant())

-- name: export_audit
SELECT id, tenant_id, to_char(occurred_at AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.US"Z"') AS occurred_at,
       user_id, actor, action, table_name, record_id, changes, changes::text AS changes_text, reason,
       signature_id, prev_hash, hash
  FROM audit.audit_event
 WHERE (CAST(:date_from AS timestamptz) IS NULL OR occurred_at >= CAST(:date_from AS timestamptz))
   AND (CAST(:date_to AS timestamptz) IS NULL OR occurred_at < CAST(:date_to AS timestamptz))
 ORDER BY id
