-- E-logbooks.

-- name: list_templates
SELECT t.id, t.code, t.version_no, t.name, t.purpose, t.status, t.verify_all, t.columns, t.header, t.library_id,
       t.created_by,
       u.full_name AS created_by_name, t.created_at, t.row_version
  FROM logbook.template t JOIN core.app_user u ON u.id = t.created_by
 WHERE (CAST(:status AS text) IS NULL OR t.status = :status)
 ORDER BY t.code, t.version_no DESC

-- name: get_template
SELECT * FROM logbook.template WHERE id = :template_id

-- name: effective_template
SELECT * FROM logbook.template WHERE code = :code AND status = 'effective'

-- name: template_max_version
SELECT coalesce(max(version_no), 0) AS n FROM logbook.template WHERE code = :code

-- name: create_template
INSERT INTO logbook.template (code, version_no, name, purpose, columns, header, library_id, verify_all, created_by)
VALUES (:code, :version_no, :name, :purpose, CAST(:columns AS jsonb), CAST(:header AS jsonb), :library_id, :verify_all,
        :created_by)
RETURNING id, version_no, row_version

-- name: update_template
UPDATE logbook.template SET name = :name, purpose = :purpose, columns = CAST(:columns AS jsonb),
       header = CAST(:header AS jsonb), verify_all = :verify_all
 WHERE id = :template_id AND status = 'draft' AND row_version = :row_version
RETURNING row_version

-- name: set_template_status
UPDATE logbook.template SET status = :status WHERE id = :template_id AND row_version = :row_version
RETURNING row_version

-- name: retire_effective_template
UPDATE logbook.template SET status = 'retired' WHERE code = :code AND status = 'effective' AND id <> :template_id

-- name: list_logbooks
SELECT l.id, l.number, l.title, l.status, l.location, l.header_values, l.department_id, dep.name AS department_name,
       t.code AS template_code, t.version_no AS template_version, t.name AS template_name, l.opened_at, l.row_version,
       (SELECT count(*) FROM logbook.entry e WHERE e.logbook_id = l.id AND e.status = 'awaiting_verification') AS awaiting
  FROM logbook.logbook l
  JOIN logbook.template t ON t.id = l.template_id
  LEFT JOIN core.department dep ON dep.id = l.department_id
 WHERE (CAST(:status AS text) IS NULL OR l.status = :status)
   AND (CAST(:departments AS uuid[]) IS NULL OR l.department_id IS NULL
        OR l.department_id = ANY (CAST(:departments AS uuid[])))
 ORDER BY l.number

-- name: get_logbook
SELECT l.*, t.code AS template_code, t.version_no AS template_version, t.name AS template_name, t.columns, t.header,
       t.verify_all, dep.name AS department_name
  FROM logbook.logbook l
  JOIN logbook.template t ON t.id = l.template_id
  LEFT JOIN core.department dep ON dep.id = l.department_id
 WHERE l.id = :logbook_id

-- name: open_logbook
INSERT INTO logbook.logbook (number, title, template_id, department_id, location, header_values, opened_by)
VALUES (:number, :title, :template_id, :department_id, :location, CAST(:header_values AS jsonb), :opened_by)
RETURNING id, number

-- name: close_logbook
UPDATE logbook.logbook SET status = 'closed', closed_by = :closed_by, closed_at = clock_timestamp()
 WHERE id = :logbook_id AND status = 'open' AND row_version = :row_version
RETURNING row_version

-- name: next_entry_no
SELECT logbook.next_entry_no(:logbook_id) AS n

-- name: add_entry
INSERT INTO logbook.entry (logbook_id, seq_no, values, comment, entered_by, needs_verification, status,
                           corrects_id, correction_reason)
VALUES (:logbook_id, :seq_no, CAST(:values AS jsonb), :comment, :entered_by, :needs_verification, :status,
        :corrects_id, :correction_reason)
RETURNING id, seq_no, status, entered_at

-- name: entries_of
SELECT e.id, e.seq_no, e.values, e.comment, e.status, e.needs_verification, e.entered_by,
       ue.full_name AS entered_by_name, e.entered_at, e.verified_by, uv.full_name AS verified_by_name, e.verified_at,
       e.corrects_id, e.correction_reason, e.row_version,
       (SELECT c.seq_no FROM logbook.entry c WHERE c.corrects_id = e.id) AS corrected_by_seq,
       e.source, e.paper_page_id, e.paper_line, e.written_on, e.written_by, pp.book_ref, pp.page_no
  FROM logbook.entry e
  JOIN core.app_user ue ON ue.id = e.entered_by
  LEFT JOIN core.app_user uv ON uv.id = e.verified_by
  LEFT JOIN logbook.paper_page pp ON pp.id = e.paper_page_id
 WHERE e.logbook_id = :logbook_id
 ORDER BY e.seq_no

-- name: get_entry
SELECT e.*, l.status AS logbook_status, l.department_id, l.number AS logbook_number
  FROM logbook.entry e JOIN logbook.logbook l ON l.id = e.logbook_id
 WHERE e.id = :entry_id

-- name: verify_entry
UPDATE logbook.entry SET status = 'verified', verified_by = :verified_by
 WHERE id = :entry_id AND status = 'awaiting_verification' AND row_version = :row_version
RETURNING row_version

-- name: mark_corrected
UPDATE logbook.entry SET status = 'corrected'
 WHERE id = :entry_id AND status <> 'corrected'
RETURNING id

-- name: awaiting_verification
SELECT e.id, e.seq_no, l.id AS logbook_id, l.number AS logbook_number, l.title, e.entered_at,
       ue.full_name AS entered_by_name
  FROM logbook.entry e
  JOIN logbook.logbook l ON l.id = e.logbook_id
  JOIN core.app_user ue ON ue.id = e.entered_by
 WHERE e.status = 'awaiting_verification' AND e.entered_by <> :user_id
   AND (e.source = 'electronic'
        OR EXISTS (SELECT 1 FROM logbook.paper_page pp WHERE pp.id = e.paper_page_id AND pp.status = 'checked'))
 ORDER BY e.entered_at
 LIMIT 200

-- name: library_categories
SELECT code, name, sort, (SELECT count(*) FROM platform.logbook_library l WHERE l.category = c.code) AS logbooks
  FROM platform.logbook_category c ORDER BY sort

-- name: library
SELECT l.id, l.category, c.name AS category_name, l.name, l.header, l.columns,
       (SELECT t.code FROM logbook.template t WHERE t.library_id = l.id ORDER BY t.version_no DESC LIMIT 1) AS imported_as
  FROM platform.logbook_library l JOIN platform.logbook_category c ON c.code = l.category
 WHERE (CAST(:category AS text) IS NULL OR l.category = :category)
 ORDER BY c.sort, string_to_array(l.id, '.')::int[]

-- name: library_entry
SELECT id, category, name, header, columns FROM platform.logbook_library WHERE id = :library_id
