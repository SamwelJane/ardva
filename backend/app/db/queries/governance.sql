-- Computerised systems, data integrity programme, validation master plan, AI register and imports (0022).

-- ---- systems -------------------------------------------------------------------------------------------

-- name: create_system
INSERT INTO gov.system (code, name, gamp_category, gxp, owner_id, validated_on, review_months, at_review_months, created_by)
VALUES (:number, :name, :gamp_category, :gxp, :owner_id, :validated_on, :review_months, :at_review_months, :user_id)
RETURNING id, code AS number

-- name: system_by_code
SELECT * FROM gov.system WHERE code = :code

-- name: list_systems
SELECT s.id, s.code AS number, s.name, s.gamp_category, s.gxp, s.validated_on, s.status, gov.next_review(s.id) AS next_review,
       gov.next_review(s.id) < current_date AS review_overdue, u.full_name AS owner_name,
       (SELECT max(a.next_due) FROM gov.alcoa_assessment a WHERE a.system_id = s.id AND a.status = 'approved') AS alcoa_due
  FROM gov.system s JOIN core.app_user u ON u.id = s.owner_id
 WHERE (NOT CAST(:open_only AS boolean) OR s.status = 'active')
   AND (CAST(:search AS text) IS NULL OR s.code ILIKE '%' || CAST(:search AS text) || '%' OR s.name ILIKE '%' || CAST(:search AS text) || '%')
 ORDER BY s.code
 LIMIT 500

-- name: get_system
SELECT s.*, s.code AS number, gov.next_review(s.id) AS next_review, gov.next_review(s.id) < current_date AS review_overdue,
       u.full_name AS owner_name
  FROM gov.system s JOIN core.app_user u ON u.id = s.owner_id WHERE s.id = :record_id

-- name: retire_system
UPDATE gov.system SET status = 'retired' WHERE id = :record_id AND status = 'active' AND row_version = :row_version
RETURNING row_version

-- name: system_reviews
SELECT r.id, r.reviewed_on, r.outcome, r.summary, r.change_ref, r.status, r.reviewed_by, u.full_name AS reviewed_by_name,
       ua.full_name AS approved_by_name, r.row_version
  FROM gov.system_review r JOIN core.app_user u ON u.id = r.reviewed_by LEFT JOIN core.app_user ua ON ua.id = r.approved_by
 WHERE r.system_id = :record_id ORDER BY r.reviewed_on DESC

-- name: add_system_review
INSERT INTO gov.system_review (system_id, reviewed_on, outcome, summary, change_ref, reviewed_by)
VALUES (:record_id, :reviewed_on, :outcome, :summary, :change_ref, :user_id) RETURNING id

-- name: get_system_review
SELECT * FROM gov.system_review WHERE id = :child_id AND system_id = :record_id

-- name: approve_system_review
UPDATE gov.system_review SET status = 'approved', approved_by = :user_id, signature_id = :signature_id
 WHERE id = :child_id AND system_id = :record_id AND status = 'recorded' AND row_version = :row_version
RETURNING row_version

-- name: system_at_reviews
SELECT r.id, r.period_from, r.period_to, r.due_date, r.status, r.done_on, r.outcome, r.findings, r.deviation_ref,
       u.full_name AS reviewed_by_name, r.row_version, r.status = 'due' AND r.due_date < current_date AS overdue
  FROM gov.at_review r LEFT JOIN core.app_user u ON u.id = r.reviewed_by WHERE r.system_id = :record_id ORDER BY r.period_from DESC

-- name: plan_at_review
INSERT INTO gov.at_review (system_id, period_from, period_to, due_date, planned_by)
VALUES (:record_id, :period_from, :period_to, :due_date, :user_id) RETURNING id

-- name: get_at_review
SELECT * FROM gov.at_review WHERE id = :child_id AND system_id = :record_id

-- name: record_at_review
UPDATE gov.at_review SET status = 'done', reviewed_by = :user_id, outcome = :outcome, findings = :findings, deviation_ref = :deviation_ref,
       signature_id = :signature_id
 WHERE id = :child_id AND system_id = :record_id AND status = 'due' AND row_version = :row_version
RETURNING row_version

-- name: system_alcoa
SELECT a.id, a.assessed_on, a.scores, a.actions, a.next_due, a.status, a.assessed_by, u.full_name AS assessed_by_name,
       ua.full_name AS approved_by_name, a.row_version
  FROM gov.alcoa_assessment a JOIN core.app_user u ON u.id = a.assessed_by LEFT JOIN core.app_user ua ON ua.id = a.approved_by
 WHERE a.system_id = :record_id ORDER BY a.assessed_on DESC

-- name: add_alcoa
INSERT INTO gov.alcoa_assessment (system_id, assessed_on, scores, actions, next_due, assessed_by)
VALUES (:record_id, :assessed_on, CAST(:scores AS jsonb), :actions, :next_due, :user_id) RETURNING id

-- name: get_alcoa
SELECT * FROM gov.alcoa_assessment WHERE id = :child_id AND system_id = :record_id

-- name: approve_alcoa
UPDATE gov.alcoa_assessment SET status = 'approved', approved_by = :user_id, signature_id = :signature_id
 WHERE id = :child_id AND system_id = :record_id AND status = 'recorded' AND row_version = :row_version
RETURNING row_version

-- name: reviews_to_approve
SELECT r.id AS child_id, s.id, s.code AS number, s.name, 'periodic review' AS what, r.reviewed_by, u.full_name AS by_name
  FROM gov.system_review r JOIN gov.system s ON s.id = r.system_id JOIN core.app_user u ON u.id = r.reviewed_by WHERE r.status = 'recorded'
UNION ALL
SELECT a.id, s.id, s.code, s.name, 'ALCOA+ assessment', a.assessed_by, u.full_name
  FROM gov.alcoa_assessment a JOIN gov.system s ON s.id = a.system_id JOIN core.app_user u ON u.id = a.assessed_by WHERE a.status = 'recorded'

-- name: at_reviews_due
SELECT s.id, s.code AS number, s.name, r.due_date, r.due_date < current_date AS overdue
  FROM gov.at_review r JOIN gov.system s ON s.id = r.system_id
 WHERE r.status = 'due' AND r.due_date <= current_date + 14 ORDER BY r.due_date

-- name: periodic_reviews_due
SELECT s.id, s.code AS number, s.name, gov.next_review(s.id) AS next_review
  FROM gov.system s WHERE s.status = 'active' AND s.validated_on IS NOT NULL AND gov.next_review(s.id) <= current_date + 60
 ORDER BY 4

-- ---- validation master plan -------------------------------------------------------------------------------

-- name: create_vmp_item
INSERT INTO gov.vmp_item (code, title, kind, subject_ref, planned_by_date, revalidation_months, created_by)
VALUES (:number, :title, :kind, :subject_ref, :planned_by_date, :revalidation_months, :user_id)
RETURNING id, code AS number

-- name: vmp_by_code
SELECT * FROM gov.vmp_item WHERE code = :code

-- name: list_vmp
SELECT v.id, v.code AS number, v.title, v.kind, v.subject_ref, v.status, v.planned_by_date, v.validated_on, v.revalidation_months,
       CASE WHEN v.status = 'validated' AND v.revalidation_months IS NOT NULL
            THEN (v.validated_on + make_interval(months => v.revalidation_months))::date END AS revalidation_due,
       CASE WHEN v.status = 'withdrawn' THEN 'withdrawn'
            WHEN v.status = 'validated' AND v.revalidation_months IS NOT NULL
                 AND v.validated_on + make_interval(months => v.revalidation_months) < current_date THEN 'overdue'
            WHEN v.status = 'validated' AND v.revalidation_months IS NOT NULL
                 AND v.validated_on + make_interval(months => v.revalidation_months) < current_date + 90 THEN 'due_soon'
            WHEN v.status = 'validated' THEN 'validated'
            WHEN v.planned_by_date < current_date THEN 'overdue'
            ELSE v.status END AS state
  FROM gov.vmp_item v
 WHERE (NOT CAST(:open_only AS boolean) OR v.status <> 'withdrawn')
   AND (CAST(:search AS text) IS NULL OR v.code ILIKE '%' || CAST(:search AS text) || '%' OR v.title ILIKE '%' || CAST(:search AS text) || '%')
 ORDER BY v.code
 LIMIT 1000

-- name: get_vmp_item
SELECT v.*, v.code AS number, u.full_name AS created_by_name,
       CASE WHEN v.status = 'validated' AND v.revalidation_months IS NOT NULL
            THEN (v.validated_on + make_interval(months => v.revalidation_months))::date END AS revalidation_due
  FROM gov.vmp_item v JOIN core.app_user u ON u.id = v.created_by WHERE v.id = :record_id

-- name: set_vmp_status
UPDATE gov.vmp_item SET status = :status, validated_on = :validated_on, report_ref = :report_ref
 WHERE id = :record_id AND row_version = :row_version
RETURNING row_version

-- ---- AI register ----------------------------------------------------------------------------------------------

-- name: create_model
INSERT INTO gov.ai_model (code, version, name, intended_use, gmp_use, learning, human_review, generative, hosting, metric, threshold,
                          higher_is_better, owner_id)
VALUES (:code, :version, :name, :intended_use, :gmp_use, :learning, :human_review, :generative, :hosting, :metric, :threshold,
        :higher_is_better, :user_id)
RETURNING id, code || ' v' || version AS number

-- name: model_exists
SELECT EXISTS (SELECT 1 FROM gov.ai_model WHERE code = :code AND version = :version)

-- name: list_models
SELECT m.id, m.code || ' v' || m.version AS number, m.name, m.gmp_use, m.status, m.metric, m.threshold, m.owner_id,
       (SELECT x.period FROM gov.ai_monitoring x WHERE x.model_id = m.id ORDER BY x.period DESC LIMIT 1) AS last_period,
       (SELECT count(*) FROM gov.ai_monitoring x WHERE x.model_id = m.id AND x.alert = 'open') AS open_alerts
  FROM gov.ai_model m
 WHERE (NOT CAST(:open_only AS boolean) OR m.status <> 'retired')
   AND (CAST(:search AS text) IS NULL OR m.code ILIKE '%' || CAST(:search AS text) || '%' OR m.name ILIKE '%' || CAST(:search AS text) || '%')
 ORDER BY m.code, m.version
 LIMIT 500

-- name: get_model
SELECT m.*, m.code || ' v' || m.version AS number, u.full_name AS owner_name, ua.full_name AS approved_by_name
  FROM gov.ai_model m JOIN core.app_user u ON u.id = m.owner_id LEFT JOIN core.app_user ua ON ua.id = m.approved_by WHERE m.id = :record_id

-- name: set_model_validation
UPDATE gov.ai_model SET validation_ref = :validation_ref, validated_on = :validated_on
 WHERE id = :record_id AND status = 'draft' AND row_version = :row_version
RETURNING row_version

-- name: approve_model
UPDATE gov.ai_model SET status = 'in_use', approved_by = :user_id, signature_id = :signature_id
 WHERE id = :record_id AND status = 'draft' AND row_version = :row_version
RETURNING row_version

-- name: retire_model
UPDATE gov.ai_model SET status = 'retired', retired_reason = :reason WHERE id = :record_id AND status <> 'retired' AND row_version = :row_version
RETURNING row_version

-- name: model_monitoring
SELECT x.id, x.period, x.value, x.sample_size, x.within, x.alert, x.alert_note, x.recorded_at, u.full_name AS recorded_by_name,
       uc.full_name AS closed_by_name, x.row_version
  FROM gov.ai_monitoring x JOIN core.app_user u ON u.id = x.recorded_by LEFT JOIN core.app_user uc ON uc.id = x.closed_by
 WHERE x.model_id = :record_id ORDER BY x.period DESC

-- name: add_monitoring
INSERT INTO gov.ai_monitoring (model_id, period, value, sample_size, within, recorded_by)
VALUES (:record_id, :period, :value, :sample_size, true, :user_id) RETURNING id, within, alert

-- name: get_monitoring
SELECT * FROM gov.ai_monitoring WHERE id = :child_id AND model_id = :record_id

-- name: close_alert
UPDATE gov.ai_monitoring SET alert = 'closed', alert_note = :note, closed_by = :user_id
 WHERE id = :child_id AND model_id = :record_id AND alert = 'open' AND row_version = :row_version
RETURNING row_version

-- name: drift_alerts
SELECT m.id, m.code || ' v' || m.version AS number, m.name, x.period, x.value, m.metric
  FROM gov.ai_monitoring x JOIN gov.ai_model m ON m.id = x.model_id WHERE x.alert = 'open' ORDER BY x.period

-- name: models_without_monitoring
SELECT m.id, m.code || ' v' || m.version AS number, m.name
  FROM gov.ai_model m
 WHERE m.status = 'in_use' AND NOT EXISTS (SELECT 1 FROM gov.ai_monitoring x WHERE x.model_id = m.id AND x.recorded_at >= now() - interval '45 days')

-- ---- imports ------------------------------------------------------------------------------------------------------

-- name: import_exists
SELECT number FROM gov.import_run WHERE source = :source AND sha256 = :sha256

-- name: create_import
INSERT INTO gov.import_run (number, source, file_name, sha256, rows_total, rows_imported, rows_rejected, rejected, imported_by)
VALUES (:number, :source, :file_name, :sha256, :rows_total, :rows_imported, :rows_rejected, CAST(:rejected AS jsonb), :user_id)
RETURNING id, number

-- name: list_imports
SELECT i.id, i.number, i.source, i.file_name, i.rows_total, i.rows_imported, i.rows_rejected, i.imported_at, u.full_name AS imported_by_name,
       'done' AS status
  FROM gov.import_run i JOIN core.app_user u ON u.id = i.imported_by
 WHERE (CAST(:open_only AS boolean) IS NOT NULL)
   AND (CAST(:search AS text) IS NULL OR i.number ILIKE '%' || CAST(:search AS text) || '%' OR i.file_name ILIKE '%' || CAST(:search AS text) || '%')
 ORDER BY i.imported_at DESC
 LIMIT 500

-- name: get_import
SELECT i.*, 'done' AS status, u.full_name AS imported_by_name FROM gov.import_run i JOIN core.app_user u ON u.id = i.imported_by
 WHERE i.id = :record_id

-- name: point_code_exists
SELECT id, active FROM eng.monitoring_point WHERE code = :code

-- name: reading_exists
SELECT EXISTS (SELECT 1 FROM eng.monitoring_result WHERE point_id = :point_id AND sampled_at = :sampled_at)
