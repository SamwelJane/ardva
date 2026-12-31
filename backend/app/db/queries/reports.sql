-- Numbered management reports (db/sql/0023_reports.sql; app/services/reports.py).

-- name: create_report
INSERT INTO analytics.report (code, title, period_start, period_end, content, created_by)
VALUES (:code, :title, :period_start, :period_end, CAST(:content AS jsonb), :user_id)
RETURNING id, number

-- name: list_reports
SELECT r.id, r.number, r.code, r.title, r.period_start, r.period_end, r.revision, r.status, r.created_at, r.approved_at,
       u.full_name AS created_by_name
  FROM analytics.report r JOIN core.app_user u ON u.id = r.created_by
 WHERE (NOT CAST(:open_only AS boolean) OR r.status IN ('draft', 'prepared', 'reviewed'))
   AND (CAST(:search AS text) IS NULL OR r.number ILIKE '%' || CAST(:search AS text) || '%' OR r.title ILIKE '%' || CAST(:search AS text) || '%')
 ORDER BY r.period_end DESC, r.code, r.revision DESC
 LIMIT 500

-- name: get_report
SELECT r.*, u.full_name AS created_by_name, pu.full_name AS prepared_by_name, ru.full_name AS reviewed_by_name,
       au.full_name AS approved_by_name
  FROM analytics.report r JOIN core.app_user u ON u.id = r.created_by
  LEFT JOIN core.app_user pu ON pu.id = r.prepared_by LEFT JOIN core.app_user ru ON ru.id = r.reviewed_by
  LEFT JOIN core.app_user au ON au.id = r.approved_by
 WHERE r.id = :record_id

-- name: prepare_report
UPDATE analytics.report SET status = 'prepared', prepared_by = :user_id, prepare_signature = :signature_id
 WHERE id = :record_id AND status = 'draft' AND row_version = :row_version
RETURNING row_version

-- name: review_report
UPDATE analytics.report SET status = 'reviewed', reviewed_by = :user_id, review_signature = :signature_id, review_note = :note
 WHERE id = :record_id AND status = 'prepared' AND row_version = :row_version
RETURNING row_version

-- name: approve_report
UPDATE analytics.report SET status = 'approved', approved_by = :user_id, approve_signature = :signature_id
 WHERE id = :record_id AND status = 'reviewed' AND row_version = :row_version
RETURNING row_version

-- name: withdraw_report
UPDATE analytics.report SET status = 'withdrawn', withdrawn_reason = :reason
 WHERE id = :record_id AND status IN ('draft', 'prepared', 'reviewed') AND row_version = :row_version
RETURNING row_version

-- name: report_signatures
SELECT s.meaning, s.signer_name, s.signer_username, s.signed_at, s.reason
  FROM core.e_signature s WHERE s.record_table = 'analytics.report' AND s.record_id = :record_id ORDER BY s.signed_at

-- name: report_content_ok
SELECT content_sha256 = encode(sha256(convert_to(content::text, 'UTF8')), 'hex') FROM analytics.report WHERE id = :record_id
