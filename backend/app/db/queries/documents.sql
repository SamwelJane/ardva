-- Document management.

-- name: list_documents
SELECT d.id, d.number, d.title, d.group_code, d.doc_type, d.department_id, dep.name AS department_name,
       d.status, d.review_due, d.review_period_months, d.row_version,
       ev.version_no AS effective_version, ev.effective_at,
       ov.id AS open_version_id, ov.version_no AS open_version, ov.status AS open_status,
       d.review_due IS NOT NULL AND d.review_due <= current_date + 30 AS review_due_soon
  FROM docs.document d
  LEFT JOIN core.department dep ON dep.id = d.department_id
  LEFT JOIN docs.document_version ev ON ev.document_id = d.id AND ev.status = 'effective'
  LEFT JOIN docs.document_version ov ON ov.document_id = d.id
       AND ov.status IN ('draft', 'in_review', 'in_approval', 'approved', 'released')
 WHERE (CAST(:group_code AS text) IS NULL OR d.group_code = :group_code)
   AND (CAST(:search AS text) IS NULL OR d.number ILIKE '%' || :search || '%' OR d.title ILIKE '%' || :search || '%')
   AND (CAST(:departments AS uuid[]) IS NULL OR d.department_id IS NULL
        OR d.department_id = ANY (CAST(:departments AS uuid[])))
   AND (NOT CAST(:due_only AS boolean) OR (d.review_due IS NOT NULL AND d.review_due <= current_date + 30))
 ORDER BY d.number
 LIMIT :limit OFFSET :offset

-- name: get_document
SELECT d.*, dep.name AS department_name FROM docs.document d
  LEFT JOIN core.department dep ON dep.id = d.department_id
 WHERE d.id = :document_id

-- name: create_document
INSERT INTO docs.document (number, title, group_code, doc_type, department_id, review_period_months, created_by)
VALUES (:number, :title, :group_code, :doc_type, :department_id, :review_period_months, :created_by)
RETURNING id, number, row_version

-- name: versions_of
SELECT v.id, v.version_no, v.status, v.title, v.change_summary, v.author_id, u.full_name AS author_name,
       v.effective_from, v.effective_at, v.ended_at, v.created_at, v.row_version, v.file_id
  FROM docs.document_version v JOIN core.app_user u ON u.id = v.author_id
 WHERE v.document_id = :document_id ORDER BY v.version_no DESC

-- name: get_version
SELECT v.*, d.number, d.department_id, d.review_period_months, d.title AS document_title,
       f.sha256 AS file_sha256, f.original_name AS file_name
  FROM docs.document_version v
  JOIN docs.document d ON d.id = v.document_id
  LEFT JOIN core.file_object f ON f.id = v.file_id
 WHERE v.id = :version_id

-- name: lock_version
SELECT id, status, row_version FROM docs.document_version WHERE id = :version_id FOR UPDATE

-- name: create_version
INSERT INTO docs.document_version (document_id, version_no, title, body, file_id, change_summary, author_id)
VALUES (:document_id, :version_no, :title, :body, :file_id, :change_summary, :author_id)
RETURNING id, version_no, row_version

-- name: max_version_no
SELECT coalesce(max(version_no), 0) AS n FROM docs.document_version WHERE document_id = :document_id

-- name: update_draft
UPDATE docs.document_version SET title = :title, body = :body, file_id = :file_id, change_summary = :change_summary
 WHERE id = :version_id AND status = 'draft' AND row_version = :row_version
RETURNING row_version

-- name: set_version_status
UPDATE docs.document_version SET status = :status, effective_from = coalesce(CAST(:effective_from AS date), effective_from)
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
SELECT c.id, c.version_id, v.version_no, v.status AS version_status, c.copy_no, c.holder, c.location,
       c.status, c.issued_at, ui.full_name AS issued_by_name, c.retrieved_at, ur.full_name AS retrieved_by_name,
       c.row_version, c.status = 'issued' AND v.status <> 'effective' AS must_retrieve
  FROM docs.controlled_copy c
  JOIN docs.document_version v ON v.id = c.version_id
  JOIN core.app_user ui ON ui.id = c.issued_by
  LEFT JOIN core.app_user ur ON ur.id = c.retrieved_by
 WHERE v.document_id = :document_id
 ORDER BY v.version_no DESC, c.copy_no

-- name: next_copy_no
SELECT coalesce(max(copy_no), 0) + 1 AS n FROM docs.controlled_copy WHERE version_id = :version_id

-- name: issue_copy
INSERT INTO docs.controlled_copy (version_id, copy_no, holder, location, issued_by)
VALUES (:version_id, :copy_no, :holder, :location, :issued_by)
RETURNING id, copy_no

-- name: retrieve_copy
UPDATE docs.controlled_copy SET status = :status, retrieved_by = :retrieved_by, retrieved_at = clock_timestamp()
 WHERE id = :copy_id AND status = 'issued' AND row_version = :row_version
RETURNING id

-- name: get_copy
SELECT c.id, c.status, c.row_version, v.document_id FROM docs.controlled_copy c
  JOIN docs.document_version v ON v.id = c.version_id WHERE c.id = :copy_id
