-- E-logbooks.

-- name: list_templates
SELECT t.id, t.code, t.version_no, t.name, t.purpose, t.status, t.verify_all, t.columns, t.header, t.library_id,
       t.created_by,
       t.layout, t.instructions, t.department_id, t.governing_document_id, t.form_no, t.format_no, t.governing_number, t.governing_version,
       t.effective_at, t.ended_at, t.change_reason, t.quality_change_id, t.origin, d.number AS governing_document_number, d.title AS governing_document_title,
       u.full_name AS created_by_name, t.created_at, t.row_version
  FROM logbook.template t JOIN core.app_user u ON u.id = t.created_by LEFT JOIN docs.document d ON d.id = t.governing_document_id
 WHERE (CAST(:status AS text) IS NULL OR t.status = :status)
 ORDER BY t.code, t.version_no DESC

-- name: get_template
SELECT * FROM logbook.template WHERE id = :template_id

-- name: effective_template
SELECT * FROM logbook.template WHERE code = :code AND status = 'effective'

-- name: template_max_version
SELECT coalesce(max(version_no), 0) AS n FROM logbook.template WHERE code = :code

-- name: create_template
INSERT INTO logbook.template (code, version_no, name, purpose, columns, header, library_id, verify_all, created_by, layout, instructions, department_id,
       governing_document_id, form_no, change_reason, quality_change_id, origin)
VALUES (:code, :version_no, :name, :purpose, CAST(:columns AS jsonb), CAST(:header AS jsonb), :library_id, :verify_all,
        :created_by, CAST(:layout AS jsonb), :instructions, :department_id, :governing_document_id, :form_no, :change_reason, :quality_change_id, CAST(:origin AS jsonb))
RETURNING id, version_no, row_version

-- name: update_template
UPDATE logbook.template SET name = :name, purpose = :purpose, columns = CAST(:columns AS jsonb),
       header = CAST(:header AS jsonb), verify_all = :verify_all, layout = CAST(:layout AS jsonb), instructions = :instructions,
       department_id = :department_id, governing_document_id = :governing_document_id, form_no = :form_no, change_reason = :change_reason,
       quality_change_id = :quality_change_id
 WHERE id = :template_id AND status = 'draft' AND row_version = :row_version
RETURNING row_version

-- name: set_template_status
UPDATE logbook.template SET status = :status WHERE id = :template_id AND row_version = :row_version
RETURNING row_version

-- name: retire_effective_template
UPDATE logbook.template SET status = 'retired' WHERE code = :code AND status = 'effective' AND id <> :template_id

-- name: list_logbooks
SELECT l.id, l.number, l.title, l.status, l.location, l.header_values, l.department_id, dep.name AS department_name,
       t.code AS template_code, t.version_no AS template_version, t.name AS template_name, t.format_no, l.book_no, l.keeping, l.opened_at, l.row_version,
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
       t.verify_all, dep.name AS department_name, t.layout, t.instructions, t.format_no, t.effective_at AS template_effective_at,
       ast.number AS asset_number, ast.name AS asset_name, st.name AS site_name, prev.number AS continues_number, nxt.number AS continued_by_number, nxt.id AS continued_by_id
  FROM logbook.logbook l
  LEFT JOIN eng.asset ast ON ast.id = l.asset_id LEFT JOIN core.site st ON st.id = l.site_id
  LEFT JOIN logbook.logbook prev ON prev.id = l.continues_id LEFT JOIN logbook.logbook nxt ON nxt.continues_id = l.id
  JOIN logbook.template t ON t.id = l.template_id
  LEFT JOIN core.department dep ON dep.id = l.department_id
 WHERE l.id = :logbook_id

-- name: open_logbook
INSERT INTO logbook.logbook (number, title, template_id, department_id, location, header_values, opened_by, site_id, asset_id, keeping, continues_id)
VALUES (:number, :title, :template_id, :department_id, :location, CAST(:header_values AS jsonb), :opened_by, :site_id, :asset_id, :keeping, :continues_id)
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
SELECT code, name, sort, (SELECT count(*) FROM platform.logbook_library l WHERE l.category = c.code AND l.available) AS logbooks
  FROM platform.logbook_category c ORDER BY sort

-- name: library
SELECT l.id, l.category, c.name AS category_name, l.name, l.header, l.columns, l.version_no, l.purpose, l.layout, l.instructions, l.department, l.governing_sop,
       (SELECT t.code FROM logbook.template t WHERE t.library_id = l.id ORDER BY t.version_no DESC LIMIT 1) AS imported_as
  FROM platform.logbook_library l JOIN platform.logbook_category c ON c.code = l.category
 WHERE l.available AND (CAST(:category AS text) IS NULL OR l.category = :category)
 ORDER BY c.sort, string_to_array(l.id, '.')::int[]

-- name: library_entry
SELECT id, category, name, header, columns, version_no, purpose, layout, instructions FROM platform.logbook_library WHERE id = :library_id AND available

-- name: template_draft_of
SELECT count(*) AS n FROM logbook.template WHERE code = :code AND status = 'draft'

-- name: quality_change_state
SELECT id, number, status FROM quality.change_request WHERE id = :change_id

-- name: identity_periods
SELECT starts_at, identity FROM logbook.identity_period WHERE logbook_id = :logbook_id ORDER BY starts_at

-- name: print_runs
SELECT r.id, r.first_page, r.last_page, r.replaces, r.printed_at, u.full_name AS printed_by_name
  FROM logbook.print_run r JOIN core.app_user u ON u.id = r.printed_by WHERE r.logbook_id = :logbook_id ORDER BY r.printed_at

-- name: add_print_run
INSERT INTO logbook.print_run (logbook_id, first_page, last_page, replaces) VALUES (:logbook_id, :first_page, :last_page, :replaces) RETURNING id

-- name: conversion_of
SELECT c.*, u.full_name AS proposed_by_name, d.full_name AS decided_by_name
  FROM logbook.conversion c JOIN core.app_user u ON u.id = c.proposed_by LEFT JOIN core.app_user d ON d.id = c.decided_by
 WHERE c.logbook_id = :logbook_id ORDER BY c.proposed_at DESC

-- name: get_conversion
SELECT c.*, l.number AS logbook_number, l.department_id FROM logbook.conversion c JOIN logbook.logbook l ON l.id = c.logbook_id WHERE c.id = :conversion_id

-- name: create_conversion
INSERT INTO logbook.conversion (logbook_id, paper_book_ref, last_paper_page, last_paper_on, first_electronic_page, reason, evidence)
VALUES (:logbook_id, :paper_book_ref, :last_paper_page, :last_paper_on, :last_paper_page + 1, :reason, :evidence) RETURNING id, row_version

-- name: decide_conversion
UPDATE logbook.conversion SET status = :status, decided_by = core.current_user_id(), decision_note = :note, signature_id = :signature_id
 WHERE id = :conversion_id AND status = 'proposed' RETURNING row_version

-- name: conversions_open
SELECT c.id, c.logbook_id, l.number AS logbook_number, l.title, c.last_paper_page, c.proposed_at, u.full_name AS proposed_by_name
  FROM logbook.conversion c JOIN logbook.logbook l ON l.id = c.logbook_id JOIN core.app_user u ON u.id = c.proposed_by
 WHERE c.status = 'proposed' AND c.proposed_by <> core.current_user_id() ORDER BY c.proposed_at

-- name: format_reviews
SELECT r.id, r.kind, r.subject, r.subject_name, r.document_id, d.number AS document_number, d.title AS document_title, v.version_no, r.status, r.note,
       u.full_name AS decided_by_name, r.decided_at, r.created_at, r.row_version
  FROM docs.format_review r JOIN docs.document d ON d.id = r.document_id JOIN docs.document_version v ON v.id = r.version_id
  LEFT JOIN core.app_user u ON u.id = r.decided_by
 WHERE NOT CAST(:open_only AS boolean) OR r.status = 'open' ORDER BY r.created_at DESC LIMIT 500

-- name: decide_format_review
UPDATE docs.format_review SET status = :status, note = :note, decided_by = core.current_user_id()
 WHERE id = :review_id AND status = 'open' AND row_version = :row_version RETURNING row_version

-- name: template_print
SELECT t.*, d.number AS governing_document_number FROM logbook.template t LEFT JOIN docs.document d ON d.id = t.governing_document_id WHERE t.id = :template_id
