-- Document output, company layout, tasks and the worker.

-- name: ensure_layout
INSERT INTO docs.layout (display_name) SELECT name FROM platform.tenant ON CONFLICT (tenant_id) DO NOTHING

-- name: get_layout
SELECT l.display_name, l.address, l.footer_text, l.row_version, t.time_zone
  FROM docs.layout l JOIN platform.tenant t ON t.id = l.tenant_id

-- name: update_layout
UPDATE docs.layout SET display_name = :display_name, address = :address, footer_text = :footer_text
 WHERE row_version = :row_version
RETURNING row_version

-- name: copy_for_print
SELECT c.id, c.version_id, c.copy_no, c.holder, c.location, c.status FROM docs.controlled_copy c WHERE c.id = :copy_id

-- name: user_names
SELECT full_name, username FROM core.app_user WHERE id = :user_id

-- name: signature_by_id
SELECT id, meaning, signer_user_id, signer_name, signer_username, signed_at, reason FROM core.e_signature
 WHERE id = :signature_id

-- name: worker_tenants
SELECT id FROM core.worker_tenants() AS id

-- name: tasks_versions
SELECT v.id AS version_id, d.id AS document_id, d.number, d.title, v.version_no, v.edition, v.status, v.updated_at, s.label AS step, s.due_date,
       coalesce(s.due_date < current_date, false) AS overdue
  FROM docs.document_version v JOIN docs.document d ON d.id = v.document_id
  LEFT JOIN LATERAL (SELECT x.* FROM docs.version_step x WHERE x.version_id = v.id AND x.round = v.step_round AND x.status = 'waiting' ORDER BY x.seq LIMIT 1) s ON true
 WHERE (s.id IS NULL OR core.may_sign_step(CAST(:user_id AS uuid), s.meaning, s.role_code, s.user_id, 'docs.review', 'docs.approve'))
   AND ((v.status = 'in_review' AND CAST(:can_review AS boolean))
     OR (v.status = 'in_approval' AND CAST(:can_approve AS boolean))
     OR (v.status = 'approved' AND CAST(:can_release AS boolean)))
   AND NOT EXISTS (SELECT 1 FROM core.e_signature s
                    WHERE s.record_table = 'docs.document_version' AND s.record_id = v.id::text
                      AND s.signer_user_id = :user_id
                      AND s.meaning IN ('authored', 'reviewed', 'approved', 'released'))
 ORDER BY v.updated_at
 LIMIT 50

-- name: tasks_drafts
SELECT v.id AS version_id, d.id AS document_id, d.number, d.title, v.version_no, v.updated_at,
       (SELECT a.reason FROM audit.audit_event a
         WHERE a.table_name = 'docs.document_version' AND a.record_id = v.id::text AND a.action = 'UPDATE'
           AND a.changes -> 'status' ->> 'new' = 'draft'
         ORDER BY a.id DESC LIMIT 1) AS returned_reason
  FROM docs.document_version v JOIN docs.document d ON d.id = v.document_id
 WHERE v.status = 'draft' AND v.author_id = :user_id
 ORDER BY v.updated_at
 LIMIT 50

-- name: tasks_templates
SELECT id, code, version_no, name, created_at FROM logbook.template
 WHERE status = 'draft' AND created_by <> :user_id
 ORDER BY created_at
 LIMIT 50

-- name: tasks_copies
SELECT c.id, d.id AS document_id, d.number, v.version_no, c.copy_no, c.holder
  FROM docs.controlled_copy c
  JOIN docs.document_version v ON v.id = c.version_id
  JOIN docs.document d ON d.id = v.document_id
 WHERE c.status = 'issued' AND v.status <> 'effective'
 ORDER BY d.number, c.copy_no
 LIMIT 50
