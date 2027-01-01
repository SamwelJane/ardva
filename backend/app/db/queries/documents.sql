-- Document management.

-- name: list_documents
SELECT d.id, d.number, d.title, d.group_code, d.doc_type, d.department_id, dep.name AS department_name,
       d.status, d.review_due, d.review_period_months, d.row_version, d.restricted, d.site_wide, d.site_id,
       ev.version_no AS effective_version, ev.edition AS effective_edition, ev.effective_at,
       ov.id AS open_version_id, ov.version_no AS open_version, ov.edition AS open_edition, ov.status AS open_status,
       d.review_due IS NOT NULL AND d.review_due <= current_date + 30 AS review_due_soon,
       coalesce(d.review_due < current_date, false) AS review_overdue,
       greatest(d.updated_at, ev.updated_at, ov.updated_at) AS changed_at,
       count(*) OVER () AS total_count
  FROM docs.document d
  LEFT JOIN core.department dep ON dep.id = d.department_id
  LEFT JOIN docs.document_version ev ON ev.document_id = d.id AND ev.status = 'effective'
  LEFT JOIN docs.document_version ov ON ov.document_id = d.id
       AND ov.status IN ('draft', 'in_review', 'in_approval', 'approved', 'released')
 WHERE (CAST(:group_code AS text) IS NULL OR d.group_code = :group_code)
   AND (CAST(:search AS text) IS NULL OR d.number ILIKE '%' || :search || '%' OR d.title ILIKE '%' || :search || '%'
        OR dep.name ILIKE '%' || :search || '%'
        OR (CAST(:in_content AS boolean) AND ev.body ILIKE '%' || :search || '%'))
   AND (CAST(:doc_type AS text) IS NULL OR d.doc_type = :doc_type)
   AND (CAST(:department_id AS uuid) IS NULL OR d.department_id = CAST(:department_id AS uuid))
   AND (CAST(:state AS text) IS NULL
        OR (:state = 'effective' AND ev.id IS NOT NULL)
        OR (:state = 'in_progress' AND ov.id IS NOT NULL)
        OR (:state = 'overdue' AND d.review_due < current_date)
        OR (:state IN ('new', 'retired') AND d.status = :state)
        OR (:state IN ('draft', 'in_review', 'in_approval', 'approved', 'released') AND ov.status = :state))
   AND ((NOT d.restricted AND (CAST(:departments AS uuid[]) IS NULL OR d.department_id IS NULL OR d.site_wide
         OR d.department_id = ANY (CAST(:departments AS uuid[]))))
        OR docs.may_read(d.id, core.current_user_id(), CAST(:departments AS uuid[])))
   AND (NOT CAST(:due_only AS boolean) OR (d.review_due IS NOT NULL AND d.review_due <= current_date + 30))
 ORDER BY CASE WHEN NOT CAST(:descending AS boolean) THEN
            CASE CAST(:sort AS text) WHEN 'title' THEN lower(d.title) WHEN 'department' THEN lower(dep.name)
              WHEN 'effective' THEN to_char(ev.effective_at, 'YYYYMMDDHH24MISS') WHEN 'review' THEN to_char(d.review_due, 'YYYYMMDD')
              WHEN 'changed' THEN to_char(greatest(d.updated_at, ev.updated_at, ov.updated_at), 'YYYYMMDDHH24MISS') ELSE d.number END
          END ASC NULLS LAST,
          CASE WHEN CAST(:descending AS boolean) THEN
            CASE CAST(:sort AS text) WHEN 'title' THEN lower(d.title) WHEN 'department' THEN lower(dep.name)
              WHEN 'effective' THEN to_char(ev.effective_at, 'YYYYMMDDHH24MISS') WHEN 'review' THEN to_char(d.review_due, 'YYYYMMDD')
              WHEN 'changed' THEN to_char(greatest(d.updated_at, ev.updated_at, ov.updated_at), 'YYYYMMDDHH24MISS') ELSE d.number END
          END DESC NULLS LAST,
          d.number
 LIMIT :limit OFFSET :offset

-- name: documents_summary
-- How many documents stand where, for the departments the person may read.
SELECT count(*) AS total,
       count(*) FILTER (WHERE d.status = 'effective') AS effective,
       count(*) FILTER (WHERE d.status = 'retired') AS retired,
       count(*) FILTER (WHERE ov.status = 'draft') AS draft,
       count(*) FILTER (WHERE ov.status = 'in_review') AS in_review,
       count(*) FILTER (WHERE ov.status = 'in_approval') AS in_approval,
       count(*) FILTER (WHERE ov.status = 'approved') AS approved,
       count(*) FILTER (WHERE ov.status = 'released') AS released,
       count(*) FILTER (WHERE d.review_due < current_date) AS review_overdue,
       count(*) FILTER (WHERE d.review_due BETWEEN current_date AND current_date + 30) AS review_soon
  FROM docs.document d
  LEFT JOIN docs.document_version ov ON ov.document_id = d.id
       AND ov.status IN ('draft', 'in_review', 'in_approval', 'approved', 'released')
 WHERE ((NOT d.restricted AND (CAST(:departments AS uuid[]) IS NULL OR d.department_id IS NULL OR d.site_wide
         OR d.department_id = ANY (CAST(:departments AS uuid[]))))
        OR docs.may_read(d.id, core.current_user_id(), CAST(:departments AS uuid[])))

-- name: last_return
-- Why a draft came back from review, approval or release: the reason kept in the audit trail.
SELECT occurred_at, actor, reason FROM audit.audit_event
 WHERE table_name = 'docs.document_version' AND record_id = :record_id AND action = 'UPDATE'
   AND changes -> 'status' ->> 'new' = 'draft'
 ORDER BY id DESC LIMIT 1

-- name: get_document
SELECT d.*, dep.name AS department_name, dep.head_id AS department_head_id, st.name AS site_name FROM docs.document d
  LEFT JOIN core.department dep ON dep.id = d.department_id LEFT JOIN core.site st ON st.id = d.site_id
 WHERE d.id = :document_id

-- name: create_document
INSERT INTO docs.document (number, title, group_code, doc_type, department_id, review_period_months, created_by, site_id, site_wide, restricted)
VALUES (:number, :title, :group_code, :doc_type, :department_id, :review_period_months, :created_by, :site_id, :site_wide, :restricted)
RETURNING id, number, row_version

-- name: versions_of
SELECT v.id, v.version_no, v.status, v.title, v.change_summary, v.author_id, u.full_name AS author_name,
       v.effective_from, v.effective_at, v.ended_at, v.created_at, v.row_version, v.file_id, v.edition, v.template_id, v.step_round,
       t.subject AS template_code, t.version_no AS template_version, t.content ->> 'name' AS template_name, v.quality_change_id, q.number AS quality_change_number
  FROM docs.document_version v JOIN core.app_user u ON u.id = v.author_id LEFT JOIN core.config_version t ON t.id = v.template_id
  LEFT JOIN quality.change_request q ON q.id = v.quality_change_id
 WHERE v.document_id = :document_id ORDER BY v.version_no DESC

-- name: get_version
SELECT v.*, d.number, d.department_id, d.review_period_months, d.title AS document_title, d.doc_type, d.site_id, d.review_due,
       t.subject AS template_code, t.version_no AS template_version, t.content AS template,
       f.sha256 AS file_sha256, f.original_name AS file_name
  FROM docs.document_version v
  JOIN docs.document d ON d.id = v.document_id
  LEFT JOIN core.file_object f ON f.id = v.file_id LEFT JOIN core.config_version t ON t.id = v.template_id
 WHERE v.id = :version_id

-- name: lock_version
SELECT id, status, row_version FROM docs.document_version WHERE id = :version_id FOR UPDATE

-- name: create_version
INSERT INTO docs.document_version (document_id, version_no, title, body, file_id, change_summary, author_id, edition, template_id, content, quality_change_id)
VALUES (:document_id, :version_no, :title, :body, :file_id, :change_summary, :author_id, :edition, :template_id, CAST(:content AS jsonb), :quality_change_id)
RETURNING id, version_no, row_version

-- name: max_version_no
SELECT coalesce(max(version_no), 0) AS n FROM docs.document_version WHERE document_id = :document_id

-- name: update_draft
UPDATE docs.document_version SET title = :title, body = :body, file_id = :file_id, change_summary = :change_summary,
       content = CAST(:content AS jsonb), template_id = :template_id, quality_change_id = :quality_change_id
 WHERE id = :version_id AND status = 'draft' AND row_version = :row_version
RETURNING row_version

-- name: set_version_status
UPDATE docs.document_version SET status = :status, effective_from = coalesce(CAST(:effective_from AS date), effective_from),
       step_round = coalesce(CAST(:step_round AS integer), step_round)
 WHERE id = :version_id AND row_version = :row_version
RETURNING row_version

-- name: make_effective
UPDATE docs.document_version SET status = 'effective', effective_at = clock_timestamp()
 WHERE id = :version_id AND status = 'released'
RETURNING document_id

-- name: supersede_effective
UPDATE docs.document_version SET status = 'superseded', ended_at = clock_timestamp()
 WHERE document_id = :document_id AND status = 'effective' AND id <> :version_id
RETURNING id

-- name: end_version
UPDATE docs.document_version SET status = 'retired', ended_at = clock_timestamp()
 WHERE id = :version_id AND status = 'effective'
RETURNING id

-- name: document_effective
UPDATE docs.document
   SET status = 'effective', title = :title,
       review_due = (current_date + make_interval(months => review_period_months))::date
 WHERE id = :document_id

-- name: document_retired
UPDATE docs.document SET status = 'retired', review_due = NULL WHERE id = :document_id

-- name: due_for_activation
SELECT v.id FROM docs.document_version v
 WHERE v.status = 'released' AND v.effective_from <= current_date
 ORDER BY v.effective_from

-- name: version_signatures
SELECT s.meaning, s.signer_user_id, s.signer_name, s.signer_username, s.signed_at, s.record_version, s.reason
  FROM core.e_signature s
 WHERE s.record_table = 'docs.document_version' AND s.record_id = :record_id
 ORDER BY s.signed_at

-- name: list_copies
SELECT c.id, c.version_id, v.version_no, v.edition, v.status AS version_status, c.copy_no, c.holder, c.location, c.department_id, dp.name AS department_name,
       c.received_at, uc.full_name AS received_by_name, c.retrieval_note, c.destroyed_at, ud.full_name AS destroyed_by_name, r.number AS request_number, c.issued_by,
       c.status, c.issued_at, ui.full_name AS issued_by_name, c.retrieved_at, ur.full_name AS retrieved_by_name,
       c.row_version, c.status = 'issued' AND v.status <> 'effective' AS must_retrieve
  FROM docs.controlled_copy c
  JOIN docs.document_version v ON v.id = c.version_id
  JOIN core.app_user ui ON ui.id = c.issued_by
  LEFT JOIN core.app_user ur ON ur.id = c.retrieved_by LEFT JOIN core.app_user uc ON uc.id = c.received_by LEFT JOIN core.app_user ud ON ud.id = c.destroyed_by
  LEFT JOIN core.department dp ON dp.id = c.department_id LEFT JOIN docs.copy_request r ON r.id = c.request_id
 WHERE v.document_id = :document_id
 ORDER BY v.version_no DESC, c.copy_no

-- name: next_copy_no
SELECT coalesce(max(copy_no), 0) + 1 AS n FROM docs.controlled_copy WHERE version_id = :version_id

-- name: issue_copy
INSERT INTO docs.controlled_copy (version_id, copy_no, holder, location, issued_by, department_id, request_id)
VALUES (:version_id, :copy_no, :holder, :location, :issued_by, :department_id, :request_id)
RETURNING id, copy_no

-- name: retrieve_copy
UPDATE docs.controlled_copy SET status = :status, retrieved_by = :retrieved_by, retrieved_at = clock_timestamp(), retrieval_note = :note
 WHERE id = :copy_id AND status = 'issued' AND row_version = :row_version
RETURNING id

-- name: get_copy
SELECT c.id, c.status, c.row_version, v.document_id, c.issued_by, c.received_at, c.destroyed_at FROM docs.controlled_copy c
  JOIN docs.document_version v ON v.id = c.version_id WHERE c.id = :copy_id
