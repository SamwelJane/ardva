-- Facility and engineering (0019).

-- ---- assets --------------------------------------------------------------------------------------

-- name: create_asset
INSERT INTO eng.asset (number, name, kind, location, department_id, manufacturer, model, serial_no, gmp_critical, calibration_days, created_by)
VALUES (:number, :name, :kind, :location, :department_id, :manufacturer, :model, :serial_no, :gmp_critical, :calibration_days, :created_by)
RETURNING id, number

-- name: asset_by_number
SELECT * FROM eng.asset WHERE number = :number

-- name: list_assets
SELECT a.id, a.number, a.name, a.kind, a.location, a.gmp_critical, a.status, a.calibration_days, eng.calibration_due(a.id) AS calibration_due,
       eng.qualification_state(a.id) AS qualification, eng.fit_for_use(a.id) AS fit_for_use, d.name AS department_name
  FROM eng.asset a LEFT JOIN core.department d ON d.id = a.department_id
 WHERE (NOT CAST(:open_only AS boolean) OR a.status <> 'retired')
   AND (CAST(:search AS text) IS NULL OR a.number ILIKE '%' || CAST(:search AS text) || '%' OR a.name ILIKE '%' || CAST(:search AS text) || '%'
        OR a.location ILIKE '%' || CAST(:search AS text) || '%')
 ORDER BY a.number
 LIMIT 1000

-- name: get_asset
SELECT a.*, eng.calibration_due(a.id) AS calibration_due, eng.qualified_until(a.id) AS qualified_until,
       eng.qualification_state(a.id) AS qualification, eng.fit_for_use(a.id) AS fit_for_use, d.name AS department_name,
       u.full_name AS created_by_name
  FROM eng.asset a LEFT JOIN core.department d ON d.id = a.department_id JOIN core.app_user u ON u.id = a.created_by
 WHERE a.id = :record_id

-- name: update_asset
UPDATE eng.asset SET name = :name, location = :location, manufacturer = :manufacturer, model = :model, serial_no = :serial_no,
       calibration_days = :calibration_days
 WHERE id = :record_id AND row_version = :row_version
RETURNING row_version

-- name: set_asset_status
UPDATE eng.asset SET status = :status, status_reason = :reason
 WHERE id = :record_id AND row_version = :row_version AND status <> 'retired'
RETURNING row_version

-- name: asset_plans
SELECT p.id, p.task, p.interval_days, p.next_due, p.active, p.row_version, p.next_due < current_date AS overdue,
       (SELECT w.number FROM eng.work_order w WHERE w.pm_plan_id = p.id AND w.status IN ('open', 'in_progress', 'done') LIMIT 1) AS open_work
  FROM eng.pm_plan p WHERE p.asset_id = :record_id ORDER BY p.next_due

-- name: add_plan
INSERT INTO eng.pm_plan (asset_id, task, interval_days, next_due, created_by)
VALUES (:record_id, :task, :interval_days, :next_due, :user_id)
RETURNING id

-- name: get_plan
SELECT * FROM eng.pm_plan WHERE id = :child_id AND asset_id = :record_id

-- name: stop_plan
UPDATE eng.pm_plan SET active = false WHERE id = :child_id AND asset_id = :record_id AND active AND row_version = :row_version
RETURNING row_version

-- name: asset_calibrations
SELECT c.id, c.number, c.performed_on, c.result, c.as_left_ok, c.status, c.deviation_ref, u.full_name AS performed_by_name
  FROM eng.calibration c JOIN core.app_user u ON u.id = c.performed_by WHERE c.asset_id = :record_id ORDER BY c.performed_on DESC

-- name: asset_qualifications
SELECT q.id, q.number, q.stage, q.executed_on, q.outcome, q.valid_until, q.status
  FROM eng.qualification q WHERE q.asset_id = :record_id ORDER BY q.executed_on DESC

-- name: asset_work
SELECT w.id, w.number, w.kind, w.description, w.status, w.requested_at, w.completed_at, w.failed_at
  FROM eng.work_order w WHERE w.asset_id = :record_id ORDER BY w.requested_at DESC LIMIT 200

-- ---- calibrations --------------------------------------------------------------------------------

-- name: create_calibration
INSERT INTO eng.calibration (number, asset_id, points, standard_ref, performed_by, performed_on, result, as_left_ok, deviation_ref)
VALUES (:number, :asset_id, CAST(:points AS jsonb), :standard_ref, :user_id, :performed_on, 'pass', true, :deviation_ref)
RETURNING id, number, result, as_left_ok

-- name: list_calibrations
SELECT c.id, c.number, a.number AS asset_number, a.name AS asset_name, c.performed_on, c.result, c.as_left_ok, c.status,
       c.performed_by, u.full_name AS performed_by_name
  FROM eng.calibration c JOIN eng.asset a ON a.id = c.asset_id JOIN core.app_user u ON u.id = c.performed_by
 WHERE (NOT CAST(:open_only AS boolean) OR c.status = 'recorded')
   AND (CAST(:search AS text) IS NULL OR c.number ILIKE '%' || CAST(:search AS text) || '%' OR a.number ILIKE '%' || CAST(:search AS text) || '%')
 ORDER BY c.performed_on DESC, c.number DESC
 LIMIT 500

-- name: get_calibration
SELECT c.*, a.number AS asset_number, a.name AS asset_name, a.calibration_days, u.full_name AS performed_by_name,
       ur.full_name AS reviewed_by_name
  FROM eng.calibration c JOIN eng.asset a ON a.id = c.asset_id JOIN core.app_user u ON u.id = c.performed_by
  LEFT JOIN core.app_user ur ON ur.id = c.reviewed_by
 WHERE c.id = :record_id

-- name: review_calibration
UPDATE eng.calibration SET status = :status, reviewed_by = :user_id, signature_id = :signature_id, review_note = :review_note
 WHERE id = :record_id AND status = 'recorded' AND row_version = :row_version
RETURNING row_version

-- ---- qualifications ------------------------------------------------------------------------------

-- name: create_eq_qualification
INSERT INTO eng.qualification (number, asset_id, stage, protocol_ref, report_ref, executed_on, outcome, deviations, valid_until, summary, author_id)
VALUES (:number, :asset_id, :stage, :protocol_ref, :report_ref, :executed_on, :outcome, CAST(:deviations AS text[]), :valid_until, :summary, :user_id)
RETURNING id, number

-- name: list_eq_qualifications
SELECT q.id, q.number, a.number AS asset_number, a.name AS asset_name, q.stage, q.executed_on, q.outcome, q.valid_until, q.status, q.author_id
  FROM eng.qualification q JOIN eng.asset a ON a.id = q.asset_id
 WHERE (NOT CAST(:open_only AS boolean) OR q.status = 'draft')
   AND (CAST(:search AS text) IS NULL OR q.number ILIKE '%' || CAST(:search AS text) || '%' OR a.number ILIKE '%' || CAST(:search AS text) || '%')
 ORDER BY q.executed_on DESC, q.number DESC
 LIMIT 500

-- name: get_eq_qualification
SELECT q.*, a.number AS asset_number, a.name AS asset_name, u.full_name AS author_name, ua.full_name AS approved_by_name
  FROM eng.qualification q JOIN eng.asset a ON a.id = q.asset_id JOIN core.app_user u ON u.id = q.author_id
  LEFT JOIN core.app_user ua ON ua.id = q.approved_by
 WHERE q.id = :record_id

-- name: decide_eq_qualification
UPDATE eng.qualification SET status = :status, approved_by = :user_id, signature_id = :signature_id, approval_note = :approval_note
 WHERE id = :record_id AND status = 'draft' AND row_version = :row_version
RETURNING row_version

-- ---- work orders ---------------------------------------------------------------------------------

-- name: create_work_order
INSERT INTO eng.work_order (number, asset_id, kind, pm_plan_id, description, priority, failed_at, change_ref, requested_by)
VALUES (:number, :asset_id, :kind, :pm_plan_id, :description, :priority, :failed_at, :change_ref, :user_id)
RETURNING id, number

-- name: list_work_orders
SELECT w.id, w.number, a.number AS asset_number, a.name AS asset_name, a.gmp_critical, w.kind, w.description, w.priority, w.status,
       w.requested_at, w.performed_by, w.assigned_to, ua.full_name AS assigned_to_name
  FROM eng.work_order w JOIN eng.asset a ON a.id = w.asset_id LEFT JOIN core.app_user ua ON ua.id = w.assigned_to
 WHERE (NOT CAST(:open_only AS boolean) OR w.status IN ('open', 'in_progress', 'done'))
   AND (CAST(:search AS text) IS NULL OR w.number ILIKE '%' || CAST(:search AS text) || '%' OR a.number ILIKE '%' || CAST(:search AS text) || '%'
        OR w.description ILIKE '%' || CAST(:search AS text) || '%')
 ORDER BY CASE w.priority WHEN 'urgent' THEN 0 WHEN 'high' THEN 1 WHEN 'normal' THEN 2 ELSE 3 END, w.requested_at DESC
 LIMIT 500

-- name: get_work_order
SELECT w.*, a.number AS asset_number, a.name AS asset_name, a.gmp_critical, p.task AS plan_task,
       ur.full_name AS requested_by_name, ua.full_name AS assigned_to_name, up.full_name AS performed_by_name, uv.full_name AS verified_by_name,
       CASE WHEN w.kind = 'breakdown' AND w.verified_at IS NOT NULL
            THEN round(extract(epoch FROM (w.verified_at - w.failed_at)) / 3600, 2) END AS downtime_hours
  FROM eng.work_order w JOIN eng.asset a ON a.id = w.asset_id LEFT JOIN eng.pm_plan p ON p.id = w.pm_plan_id
  JOIN core.app_user ur ON ur.id = w.requested_by LEFT JOIN core.app_user ua ON ua.id = w.assigned_to
  LEFT JOIN core.app_user up ON up.id = w.performed_by LEFT JOIN core.app_user uv ON uv.id = w.verified_by
 WHERE w.id = :record_id

-- name: start_work
UPDATE eng.work_order SET status = 'in_progress', assigned_to = :user_id
 WHERE id = :record_id AND status = 'open' AND row_version = :row_version
RETURNING row_version

-- name: complete_work
UPDATE eng.work_order SET status = 'done', performed_by = :user_id, work_done = :work_done, parts_used = :parts_used,
       failure_cause = :failure_cause, gmp_impact = :gmp_impact
 WHERE id = :record_id AND status = 'in_progress' AND row_version = :row_version
RETURNING row_version

-- name: verify_work
UPDATE eng.work_order SET status = 'verified', verified_by = :user_id, signature_id = :signature_id, verify_note = :verify_note
 WHERE id = :record_id AND status = 'done' AND row_version = :row_version
RETURNING row_version

-- name: return_work
UPDATE eng.work_order SET status = 'in_progress', verify_note = :verify_note
 WHERE id = :record_id AND status = 'done' AND row_version = :row_version
RETURNING row_version

-- name: cancel_work
UPDATE eng.work_order SET status = 'cancelled', cancel_reason = :reason
 WHERE id = :record_id AND status IN ('open', 'in_progress') AND row_version = :row_version
RETURNING row_version

-- ---- Waiting for you -------------------------------------------------------------------------------

-- name: calibrations_due
SELECT a.id, a.number, a.name, eng.calibration_due(a.id) AS due, coalesce(eng.calibration_due(a.id) < current_date, true) AS overdue
  FROM eng.asset a
 WHERE a.status = 'active' AND a.calibration_days IS NOT NULL
   AND coalesce(eng.calibration_due(a.id) <= current_date + 14, true)
   AND NOT EXISTS (SELECT 1 FROM eng.calibration c WHERE c.asset_id = a.id AND c.status = 'recorded')
 ORDER BY 4 NULLS FIRST

-- name: requalification_due
SELECT a.id, a.number, a.name, eng.qualified_until(a.id) AS valid_until, eng.qualification_state(a.id) AS state
  FROM eng.asset a
 WHERE a.status = 'active' AND a.gmp_critical AND eng.qualification_state(a.id) IN ('due_soon', 'expired', 'not_qualified')
 ORDER BY 4 NULLS FIRST

-- name: pm_due
SELECT p.id, p.task, p.next_due, a.id AS asset_id, a.number AS asset_number, a.name AS asset_name, p.next_due < current_date AS overdue
  FROM eng.pm_plan p JOIN eng.asset a ON a.id = p.asset_id
 WHERE p.active AND a.status = 'active' AND p.next_due <= current_date + 7
   AND NOT EXISTS (SELECT 1 FROM eng.work_order w WHERE w.pm_plan_id = p.id AND w.status IN ('open', 'in_progress', 'done'))
 ORDER BY p.next_due

-- name: reliability_breakdowns
SELECT a.id AS asset_id, a.number, a.name, w.failed_at, w.verified_at
  FROM eng.work_order w JOIN eng.asset a ON a.id = w.asset_id
 WHERE w.kind = 'breakdown' AND w.status = 'verified' AND w.failed_at >= :since
 ORDER BY a.number, w.failed_at

-- ---- monitoring (0020) -----------------------------------------------------------------------------

-- name: create_point
INSERT INTO eng.monitoring_point (code, name, area, grade, kind, unit, direction, alert_low, alert_high, action_low, action_high,
                                  frequency_days, asset_id, created_by)
VALUES (:number, :name, :area, :grade, :kind, :unit, :direction, :alert_low, :alert_high, :action_low, :action_high, :frequency_days,
        :asset_id, :user_id)
RETURNING id, code AS number

-- name: point_by_code
SELECT * FROM eng.monitoring_point WHERE code = :code

-- name: list_points
SELECT p.id, p.code AS number, p.name, p.area, p.grade, p.kind, p.unit, p.frequency_days, p.active,
       CASE WHEN p.active THEN 'active' ELSE 'inactive' END AS status,
       (SELECT max(r.sampled_at) FROM eng.monitoring_result r WHERE r.point_id = p.id) AS last_sampled,
       (SELECT count(*) FROM eng.monitoring_result r WHERE r.point_id = p.id AND r.excursion IN ('open', 'assessed')) AS open_excursions
  FROM eng.monitoring_point p
 WHERE (NOT CAST(:open_only AS boolean) OR p.active)
   AND (CAST(:search AS text) IS NULL OR p.code ILIKE '%' || CAST(:search AS text) || '%' OR p.area ILIKE '%' || CAST(:search AS text) || '%')
 ORDER BY p.area, p.code
 LIMIT 1000

-- name: get_point
SELECT p.*, p.code AS number, CASE WHEN p.active THEN 'active' ELSE 'inactive' END AS status, a.number AS asset_number,
       (SELECT max(r.sampled_at) FROM eng.monitoring_result r WHERE r.point_id = p.id) AS last_sampled
  FROM eng.monitoring_point p LEFT JOIN eng.asset a ON a.id = p.asset_id WHERE p.id = :record_id

-- name: point_results
SELECT r.id, r.sampled_at, r.value, r.level, r.comment, r.excursion, r.assessment, r.deviation_ref, r.entered_by, r.assessed_by,
       u.full_name AS entered_by_name, ua.full_name AS assessed_by_name, uc.full_name AS closed_by_name, r.row_version
  FROM eng.monitoring_result r JOIN core.app_user u ON u.id = r.entered_by
  LEFT JOIN core.app_user ua ON ua.id = r.assessed_by LEFT JOIN core.app_user uc ON uc.id = r.closed_by
 WHERE r.point_id = :record_id
 ORDER BY r.sampled_at DESC
 LIMIT 200

-- name: add_monitoring_result
INSERT INTO eng.monitoring_result (point_id, sampled_at, value, level, comment, entered_by)
VALUES (:record_id, :sampled_at, :value, 'within', :comment, :user_id)
RETURNING id, level, excursion

-- name: get_result
SELECT * FROM eng.monitoring_result WHERE id = :child_id AND point_id = :record_id

-- name: assess_excursion
UPDATE eng.monitoring_result SET excursion = 'assessed', assessed_by = :user_id, assessment = :assessment, deviation_ref = :deviation_ref
 WHERE id = :child_id AND point_id = :record_id AND excursion = 'open' AND row_version = :row_version
RETURNING row_version

-- name: close_excursion
UPDATE eng.monitoring_result SET excursion = 'closed', closed_by = :user_id, signature_id = :signature_id
 WHERE id = :child_id AND point_id = :record_id AND excursion = 'assessed' AND row_version = :row_version
RETURNING row_version

-- name: return_excursion
UPDATE eng.monitoring_result SET excursion = 'open'
 WHERE id = :child_id AND point_id = :record_id AND excursion = 'assessed' AND row_version = :row_version
RETURNING row_version

-- name: set_point_active
UPDATE eng.monitoring_point SET active = :active WHERE id = :record_id AND row_version = :row_version
RETURNING row_version

-- name: excursions
SELECT r.id AS result_id, p.id, p.code AS number, p.name, p.area, r.value, p.unit, r.level, r.sampled_at, r.excursion, r.assessed_by
  FROM eng.monitoring_result r JOIN eng.monitoring_point p ON p.id = r.point_id
 WHERE r.excursion = :excursion
 ORDER BY r.sampled_at

-- name: monitoring_due
SELECT p.id, p.code AS number, p.name, p.area,
       (SELECT max(r.sampled_at) FROM eng.monitoring_result r WHERE r.point_id = p.id) AS last_sampled
  FROM eng.monitoring_point p
 WHERE p.active AND coalesce((SELECT max(r.sampled_at) FROM eng.monitoring_result r WHERE r.point_id = p.id)
                             + make_interval(days => p.frequency_days) <= now(), true)
 ORDER BY 5 NULLS FIRST, p.code

-- ---- cleaning ----------------------------------------------------------------------------------------

-- name: create_cleaning
INSERT INTO eng.cleaning (number, asset_id, cleaning_type, previous_product, sop_ref, agent, hold_hours, done_by)
VALUES (:number, :asset_id, :cleaning_type, :previous_product, :sop_ref, :agent, :hold_hours, :user_id)
RETURNING id, number

-- name: list_cleanings
SELECT c.id, c.number, a.number AS asset_number, a.name AS asset_name, c.cleaning_type, c.done_at, c.status, c.clean_until, c.done_by,
       u.full_name AS done_by_name, c.status = 'checked' AND c.clean_until < now() AS expired
  FROM eng.cleaning c JOIN eng.asset a ON a.id = c.asset_id JOIN core.app_user u ON u.id = c.done_by
 WHERE (NOT CAST(:open_only AS boolean) OR c.status = 'done')
   AND (CAST(:search AS text) IS NULL OR c.number ILIKE '%' || CAST(:search AS text) || '%' OR a.number ILIKE '%' || CAST(:search AS text) || '%')
 ORDER BY c.done_at DESC
 LIMIT 500

-- name: get_cleaning
SELECT c.*, a.number AS asset_number, a.name AS asset_name, u.full_name AS done_by_name, uc.full_name AS checked_by_name,
       c.status = 'checked' AND c.clean_until < now() AS expired
  FROM eng.cleaning c JOIN eng.asset a ON a.id = c.asset_id JOIN core.app_user u ON u.id = c.done_by
  LEFT JOIN core.app_user uc ON uc.id = c.checked_by
 WHERE c.id = :record_id

-- name: check_cleaning
UPDATE eng.cleaning SET status = :status, checked_by = :user_id, check_note = :check_note
 WHERE id = :record_id AND status = 'done' AND row_version = :row_version
RETURNING row_version

-- name: latest_cleaning
SELECT c.number, c.status, c.clean_until, c.clean_until >= now() AS clean FROM eng.cleaning c
 WHERE c.asset_id = :record_id ORDER BY c.done_at DESC LIMIT 1

-- ---- pest control -------------------------------------------------------------------------------------

-- name: create_station
INSERT INTO eng.pest_station (code, location, kind, zone, created_by) VALUES (:number, :location, :kind, :zone, :user_id)
RETURNING id, code AS number

-- name: station_by_code
SELECT * FROM eng.pest_station WHERE code = :code

-- name: list_stations
SELECT s.id, s.code AS number, s.location, s.kind, s.zone, CASE WHEN s.active THEN 'active' ELSE 'inactive' END AS status,
       (SELECT max(c.checked_at) FROM eng.pest_check c WHERE c.station_id = s.id) AS last_checked,
       (SELECT c.activity FROM eng.pest_check c WHERE c.station_id = s.id ORDER BY c.checked_at DESC LIMIT 1) AS last_activity
  FROM eng.pest_station s
 WHERE (NOT CAST(:open_only AS boolean) OR s.active)
   AND (CAST(:search AS text) IS NULL OR s.code ILIKE '%' || CAST(:search AS text) || '%' OR s.location ILIKE '%' || CAST(:search AS text) || '%')
 ORDER BY s.code
 LIMIT 1000

-- name: get_station
SELECT s.*, s.code AS number, CASE WHEN s.active THEN 'active' ELSE 'inactive' END AS status FROM eng.pest_station s WHERE s.id = :record_id

-- name: add_pest_check
INSERT INTO eng.pest_check (station_id, activity, count, action, checked_by) VALUES (:record_id, :activity, :count, :action, :user_id)
RETURNING id

-- name: station_checks
SELECT c.id, c.checked_at, c.activity, c.count, c.action, u.full_name AS checked_by_name
  FROM eng.pest_check c JOIN core.app_user u ON u.id = c.checked_by WHERE c.station_id = :record_id ORDER BY c.checked_at DESC LIMIT 200

-- name: set_station_active
UPDATE eng.pest_station SET active = :active WHERE id = :record_id AND row_version = :row_version
RETURNING row_version

-- ---- waste ---------------------------------------------------------------------------------------------

-- name: create_waste
INSERT INTO eng.waste (number, category, description, quantity, unit, source_ref, location, recorded_by)
VALUES (:number, :category, :description, :quantity, :unit, :source_ref, :location, :user_id)
RETURNING id, number

-- name: list_waste
SELECT w.id, w.number, w.category, w.description, w.quantity, w.unit, w.status, w.recorded_at, w.contractor
  FROM eng.waste w
 WHERE (NOT CAST(:open_only AS boolean) OR w.status <> 'closed')
   AND (CAST(:search AS text) IS NULL OR w.number ILIKE '%' || CAST(:search AS text) || '%' OR w.description ILIKE '%' || CAST(:search AS text) || '%')
 ORDER BY w.recorded_at DESC
 LIMIT 500

-- name: get_waste
SELECT w.*, u.full_name AS recorded_by_name, uh.full_name AS handed_over_by_name, uc.full_name AS closed_by_name
  FROM eng.waste w JOIN core.app_user u ON u.id = w.recorded_by
  LEFT JOIN core.app_user uh ON uh.id = w.handed_over_by LEFT JOIN core.app_user uc ON uc.id = w.closed_by
 WHERE w.id = :record_id

-- name: hand_over_waste
UPDATE eng.waste SET status = 'handed_over', handed_over_by = :user_id, contractor = :contractor, consignment_note = :consignment_note
 WHERE id = :record_id AND status = 'stored' AND row_version = :row_version
RETURNING row_version

-- name: close_waste
UPDATE eng.waste SET status = 'closed', closed_by = :user_id, certificate_ref = :certificate_ref
 WHERE id = :record_id AND status = 'handed_over' AND row_version = :row_version
RETURNING row_version
