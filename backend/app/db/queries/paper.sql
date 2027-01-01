-- Pages of paper logbooks: upload, reading, transcription and the check.

-- name: create_paper_page
INSERT INTO logbook.paper_page (logbook_id, book_ref, page_no, file_id, uploaded_by)
VALUES (:logbook_id, :book_ref, :page_no, :file_id, :uploaded_by)
RETURNING id, status

-- name: paper_pages_of
SELECT p.id, p.book_ref, p.page_no, p.status, p.uploaded_at, uu.full_name AS uploaded_by_name, p.read_at, p.read_error,
       p.read_confidence, p.verdict, p.match_score, p.match_detail, p.review_note, p.transcribed_at, ut.full_name AS transcribed_by_name, p.returned_reason, p.checked_at,
       uc.full_name AS checked_by_name, p.row_version,
       (SELECT count(*) FROM logbook.paper_line l WHERE l.page_id = p.id) AS lines_proposed,
       (SELECT count(*) FROM logbook.entry e WHERE e.paper_page_id = p.id AND e.corrects_id IS NULL) AS lines_transcribed
  FROM logbook.paper_page p
  JOIN core.app_user uu ON uu.id = p.uploaded_by
  LEFT JOIN core.app_user ut ON ut.id = p.transcribed_by
  LEFT JOIN core.app_user uc ON uc.id = p.checked_by
 WHERE p.logbook_id = :logbook_id
 ORDER BY p.book_ref, p.page_no

-- name: get_paper_page
SELECT p.*, l.number AS logbook_number, l.title AS logbook_title, l.department_id, l.status AS logbook_status,
       f.sha256 AS file_sha256, f.content_type AS file_content_type, f.original_name AS file_name,
       uu.full_name AS uploaded_by_name, ut.full_name AS transcribed_by_name, uc.full_name AS checked_by_name, ur.full_name AS reviewed_by_name
  FROM logbook.paper_page p
  LEFT JOIN core.app_user ur ON ur.id = p.reviewed_by
  JOIN logbook.logbook l ON l.id = p.logbook_id
  JOIN core.file_object f ON f.id = p.file_id
  JOIN core.app_user uu ON uu.id = p.uploaded_by
  LEFT JOIN core.app_user ut ON ut.id = p.transcribed_by
  LEFT JOIN core.app_user uc ON uc.id = p.checked_by
 WHERE p.id = :page_id

-- name: paper_lines_of
SELECT line_no, raw_text, proposed, confidence FROM logbook.paper_line WHERE page_id = :page_id ORDER BY line_no

-- name: paper_entries_of
SELECT e.id, e.seq_no, e.paper_line, e.values, e.comment, e.status, e.written_on, e.written_by, e.entered_by,
       ue.full_name AS entered_by_name, e.entered_at, e.corrects_id, e.correction_reason, e.row_version,
       uv.full_name AS verified_by_name
  FROM logbook.entry e
  JOIN core.app_user ue ON ue.id = e.entered_by
  LEFT JOIN core.app_user uv ON uv.id = e.verified_by
 WHERE e.paper_page_id = :page_id
 ORDER BY e.paper_line, e.seq_no

-- name: queued_pages
SELECT p.id, p.logbook_id, t.columns, t.layout, t.name AS template_name, t.format_no, t.version_no AS template_version, l.number AS logbook_number,
       f.storage_key, f.sha256, f.content_type
  FROM logbook.paper_page p
  JOIN logbook.logbook l ON l.id = p.logbook_id
  JOIN logbook.template t ON t.id = l.template_id
  JOIN core.file_object f ON f.id = p.file_id
 WHERE p.status = 'queued'
 ORDER BY p.uploaded_at
 LIMIT :limit

-- name: add_paper_line
INSERT INTO logbook.paper_line (page_id, line_no, raw_text, proposed, confidence)
VALUES (:page_id, :line_no, :raw_text, CAST(:proposed AS jsonb), CAST(:confidence AS jsonb))
RETURNING id

-- name: mark_page_read
UPDATE logbook.paper_page
   SET status = :status, verdict = :verdict, match_score = :match_score, match_detail = CAST(:match_detail AS jsonb), match_engine = :match_engine, read_engine = :read_engine, read_text = :read_text, read_confidence = :read_confidence,
       read_error = :read_error
 WHERE id = :page_id AND status = 'queued'
RETURNING id

-- name: add_paper_entry
INSERT INTO logbook.entry (logbook_id, seq_no, values, comment, entered_by, needs_verification, status, corrects_id,
                           correction_reason, source, paper_page_id, paper_line, written_on, written_by)
VALUES (:logbook_id, :seq_no, CAST(:values AS jsonb), :comment, :entered_by, true, 'awaiting_verification', :corrects_id,
        :correction_reason, 'paper', :page_id, :paper_line, :written_on, :written_by)
RETURNING id, seq_no, status

-- name: hand_over_page
UPDATE logbook.paper_page SET status = 'transcribed', transcribed_by = :transcribed_by
 WHERE id = :page_id AND status = 'read' AND row_version = :row_version
RETURNING row_version

-- name: return_page
UPDATE logbook.paper_page SET status = 'read', returned_reason = :reason
 WHERE id = :page_id AND status = 'transcribed' AND row_version = :row_version
RETURNING row_version

-- name: verify_paper_entries
UPDATE logbook.entry SET status = 'verified', verified_by = :verified_by
 WHERE paper_page_id = :page_id AND status = 'awaiting_verification'
RETURNING id

-- name: check_page
UPDATE logbook.paper_page SET status = 'checked', checked_by = :checked_by, signature_id = :signature_id
 WHERE id = :page_id AND status = 'transcribed' AND row_version = :row_version
RETURNING row_version

-- name: pages_to_check
SELECT p.id, p.book_ref, p.page_no, l.id AS logbook_id, l.number AS logbook_number, l.title, ut.full_name AS transcribed_by_name
  FROM logbook.paper_page p
  JOIN logbook.logbook l ON l.id = p.logbook_id
  JOIN core.app_user ut ON ut.id = p.transcribed_by
 WHERE p.status = 'transcribed' AND p.transcribed_by <> :user_id
 ORDER BY p.transcribed_at
 LIMIT 200

-- name: pages_to_transcribe
SELECT p.id, p.book_ref, p.page_no, l.id AS logbook_id, l.number AS logbook_number, l.title, p.returned_reason
  FROM logbook.paper_page p
  JOIN logbook.logbook l ON l.id = p.logbook_id
 WHERE p.status = 'read' AND (p.uploaded_by = :user_id OR p.transcribed_by = :user_id)
 ORDER BY p.uploaded_at
 LIMIT 200

-- name: open_pages_of
SELECT count(*) FROM logbook.paper_page WHERE logbook_id = :logbook_id AND status NOT IN ('checked', 'rejected')

-- name: paper_page_status
SELECT status FROM logbook.paper_page WHERE id = :page_id

-- name: pages_set_aside
SELECT p.id, p.book_ref, p.page_no, p.verdict, p.match_score, p.match_detail, p.uploaded_at, p.uploaded_by, uu.full_name AS uploaded_by_name,
       l.id AS logbook_id, l.number AS logbook_number, l.title, p.row_version, p.uploaded_by <> core.current_user_id() AS mine
  FROM logbook.paper_page p JOIN logbook.logbook l ON l.id = p.logbook_id JOIN core.app_user uu ON uu.id = p.uploaded_by
 WHERE p.status = 'set_aside' ORDER BY p.uploaded_at LIMIT 200

-- name: decide_set_aside
UPDATE logbook.paper_page SET status = :status, reviewed_by = core.current_user_id(), review_note = :note, moved_to_id = :moved_to_id
 WHERE id = :page_id AND status = 'set_aside' AND row_version = :row_version RETURNING row_version
