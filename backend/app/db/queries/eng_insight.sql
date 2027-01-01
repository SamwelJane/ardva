-- Figures, calendar, utilities, reports and scanning of facility and engineering (0033). Nothing here changes a record.

-- name: eng_counts
WITH a AS MATERIALIZED (SELECT x.id, x.status, x.kind, x.gmp_critical, x.criticality, x.area_id, x.calibration_days, eng.calibration_due(x.id) AS due, eng.qualification_state(x.id) AS q, eng.blocks(x.id) AS blocks,
                               eng.warnings(x.id) AS warnings FROM eng.asset x WHERE x.status <> 'retired')
SELECT (SELECT count(*) FROM a) AS assets, (SELECT count(*) FROM a WHERE cardinality(blocks) > 0) AS not_fit, (SELECT count(*) FROM a WHERE status = 'out_of_service') AS out_of_service,
       (SELECT count(*) FROM a WHERE gmp_critical AND cardinality(blocks) > 0) AS critical_not_fit, (SELECT count(*) FROM a WHERE gmp_critical) AS critical,
       (SELECT count(*) FROM a WHERE 'under_maintenance' = ANY (blocks)) AS under_maintenance,
       (SELECT count(*) FROM a WHERE eng.condition(blocks, warnings) = 'awaiting_release') AS awaiting_release,
       (SELECT count(*) FROM a WHERE kind = 'utility') AS utilities, (SELECT count(*) FROM a WHERE kind = 'utility' AND cardinality(blocks) > 0) AS utilities_not_fit,
       (SELECT count(*) FROM a WHERE status = 'active' AND calibration_days IS NOT NULL AND coalesce(due < current_date, true)) AS calibration_overdue,
       (SELECT count(*) FROM a WHERE status = 'active' AND due BETWEEN current_date AND current_date + 30) AS calibration_soon,
       (SELECT count(*) FROM a WHERE status = 'active' AND calibration_days IS NOT NULL) AS calibrated,
       (SELECT count(*) FROM a WHERE status = 'active' AND q IN ('expired', 'not_qualified')) AS not_qualified, (SELECT count(*) FROM a WHERE status = 'active' AND q = 'due_soon') AS qualification_soon,
       (SELECT count(*) FROM a WHERE gmp_critical AND criticality IS NULL) AS not_rated, (SELECT count(*) FROM a WHERE area_id IS NULL) AS no_area,
       (SELECT count(*) FROM eng.calibration WHERE status = 'recorded') AS calibrations_to_review, (SELECT count(*) FROM eng.qualification WHERE status = 'draft') AS qualifications_to_approve,
       (SELECT count(*) FROM eng.impact WHERE status = 'open') AS impacts_to_assess, (SELECT count(*) FROM eng.impact WHERE status = 'open' AND raised_at < now() - interval '5 days') AS impacts_late,
       (SELECT count(*) FROM eng.impact WHERE status = 'assessed') AS impacts_to_close,
       (SELECT count(*) FROM eng.pm_plan p JOIN a ON a.id = p.asset_id WHERE p.active AND a.status = 'active' AND p.next_due < current_date) AS maintenance_overdue,
       (SELECT count(*) FROM eng.pm_plan p JOIN a ON a.id = p.asset_id WHERE p.active AND a.status = 'active' AND p.next_due BETWEEN current_date AND current_date + 14) AS maintenance_soon,
       w.*, m.*, c.*, s.*, z.*
  FROM (SELECT count(*) FILTER (WHERE status IN ('open', 'in_progress')) AS work_open, count(*) FILTER (WHERE status IN ('open', 'in_progress') AND kind = 'breakdown') AS breakdowns,
               count(*) FILTER (WHERE status = 'open' AND planned_by IS NULL AND NOT on_hold) AS work_to_plan, count(*) FILTER (WHERE on_hold) AS on_hold, count(*) FILTER (WHERE status = 'done') AS work_to_verify,
               count(*) FILTER (WHERE status IN ('open', 'in_progress') AND coalesce(due_on, planned_on) < current_date) AS work_overdue,
               coalesce(sum(planned_hours) FILTER (WHERE status IN ('open', 'in_progress')), 0) AS backlog_hours FROM eng.work_order) w,
       (SELECT count(*) AS excursions, count(*) FILTER (WHERE excursion = 'open' AND sampled_at < now() - interval '2 days') AS excursions_late FROM eng.monitoring_result WHERE excursion IN ('open', 'assessed')) m,
       (SELECT count(*) AS cleaning_overdue FROM eng.cleaning_plan p JOIN a ON a.id = p.asset_id WHERE p.active AND a.status = 'active' AND eng.cleaning_due(p) < now()) c,
       (SELECT count(*) AS cleanings_to_check FROM eng.cleaning WHERE status = 'done') s,
       (SELECT (SELECT count(*) FROM eng.monitoring_point p WHERE p.active AND coalesce((SELECT max(r.sampled_at) FROM eng.monitoring_result r WHERE r.point_id = p.id) + make_interval(days => p.frequency_days) <= now(), true)) AS points_due,
               (SELECT count(*) FROM eng.pest_station p WHERE p.active AND p.check_days IS NOT NULL AND coalesce((SELECT max(k.checked_at) FROM eng.pest_check k WHERE k.station_id = p.id) + make_interval(days => p.check_days) < now(), true)) AS pest_overdue,
               (SELECT count(*) FROM eng.waste WHERE status = 'stored') AS waste_stored,
               (SELECT count(*) FROM eng.waste WHERE status = 'handed_over' AND category NOT IN ('general', 'recyclable') AND handed_over_at < now() - interval '30 days') AS certificates_late,
               (SELECT count(*) FROM eng.permit WHERE status IN ('requested', 'issued')) AS permits_open, (SELECT count(*) FROM eng.permit WHERE status = 'issued' AND valid_to < now()) AS permits_over,
               (SELECT count(*) FROM eng.standard WHERE status = 'active') AS standards,
               (SELECT count(*) FROM eng.standard x WHERE x.status = 'active' AND coalesce(eng.standard_valid_until(x.id) <= current_date + 30, true)) AS standards_expiring,
               (SELECT count(*) FROM eng.area WHERE active) AS areas) z

-- The assets that matter most among those that may not be used now.
-- name: eng_attention
SELECT * FROM (SELECT a.id, a.number, a.name, a.location, a.criticality, a.gmp_critical, eng.blocks(a.id) AS blocks, eng.condition(eng.blocks(a.id), '{}') AS condition FROM eng.asset a WHERE a.status <> 'retired') x
 WHERE cardinality(blocks) > 0 ORDER BY CASE criticality WHEN 'high' THEN 0 WHEN 'medium' THEN 1 WHEN 'low' THEN 3 ELSE 2 END, gmp_critical DESC, number LIMIT 8

-- name: eng_months
SELECT to_char(g.m, 'YYYY-MM') AS month, (SELECT count(*) FROM eng.work_order w WHERE w.status <> 'cancelled' AND date_trunc('month', w.requested_at AT TIME ZONE :tz) = g.m) AS raised,
       (SELECT count(*) FROM eng.work_order w WHERE w.status = 'verified' AND date_trunc('month', w.verified_at AT TIME ZONE :tz) = g.m) AS finished,
       (SELECT count(*) FROM eng.work_order w WHERE w.kind = 'breakdown' AND w.status <> 'cancelled' AND date_trunc('month', w.failed_at AT TIME ZONE :tz) = g.m) AS breakdowns
  FROM generate_series(date_trunc('month', now() AT TIME ZONE :tz) - interval '11 months', date_trunc('month', now() AT TIME ZONE :tz), interval '1 month') AS g(m) ORDER BY g.m

-- Everything with a date in the period, and with late_only everything whose date has passed and that is still open.
-- name: eng_calendar
SELECT * FROM (
  SELECT 'calibration' AS kind, 'assets' AS record, a.id, a.number AS ref, 'Calibrate ' || a.name AS title, eng.calibration_due(a.id) AS on_date, eng.calibration_due(a.id) < current_date AS late
    FROM eng.asset a WHERE a.status = 'active' AND a.calibration_days IS NOT NULL
  UNION ALL SELECT 'qualification', 'assets', a.id, a.number, 'Requalify ' || a.name, eng.qualified_until(a.id), eng.qualified_until(a.id) < current_date FROM eng.asset a WHERE a.status = 'active' AND a.gmp_critical
  UNION ALL SELECT p.kind, 'assets', a.id, a.number, p.task, p.next_due, p.next_due < current_date FROM eng.pm_plan p JOIN eng.asset a ON a.id = p.asset_id WHERE p.active AND a.status = 'active'
     AND NOT EXISTS (SELECT 1 FROM eng.work_order w WHERE w.pm_plan_id = p.id AND w.status IN ('open', 'in_progress', 'done'))
  UNION ALL SELECT 'work', 'work_orders', w.id, w.number, a.number || ': ' || left(w.description, 120), coalesce(w.planned_on, w.due_on), coalesce(w.due_on, w.planned_on) < current_date
    FROM eng.work_order w JOIN eng.asset a ON a.id = w.asset_id WHERE w.status IN ('open', 'in_progress')
  UNION ALL SELECT 'cleaning', 'assets', a.id, a.number, 'Clean ' || a.name || ' (' || p.cleaning_type || ')', (eng.cleaning_due(p) AT TIME ZONE :tz)::date, eng.cleaning_due(p) < now()
    FROM eng.cleaning_plan p JOIN eng.asset a ON a.id = p.asset_id WHERE p.active AND a.status = 'active'
  UNION ALL SELECT 'monitoring', 'points', p.id, p.code, p.name, x.on_date, x.on_date < current_date FROM eng.monitoring_point p CROSS JOIN LATERAL
    (SELECT ((max(r.sampled_at) + make_interval(days => p.frequency_days)) AT TIME ZONE :tz)::date AS on_date FROM eng.monitoring_result r WHERE r.point_id = p.id) x WHERE p.active
  UNION ALL SELECT 'pest', 'stations', s.id, s.code, s.location, x.on_date, x.on_date < current_date FROM eng.pest_station s CROSS JOIN LATERAL
    (SELECT ((max(c.checked_at) + make_interval(days => s.check_days)) AT TIME ZONE :tz)::date AS on_date FROM eng.pest_check c WHERE c.station_id = s.id) x WHERE s.active AND s.check_days IS NOT NULL
  UNION ALL SELECT 'standard', 'standards', s.id, s.number, 'Certificate of ' || s.name || ' ends', eng.standard_valid_until(s.id), eng.standard_valid_until(s.id) < current_date FROM eng.standard s WHERE s.status = 'active'
  UNION ALL SELECT 'warranty', 'assets', a.id, a.number, 'Warranty of ' || a.name || ' ends', a.warranty_until, false FROM eng.asset a WHERE a.status <> 'retired' AND a.warranty_until IS NOT NULL
  UNION ALL SELECT 'replacement', 'assets', a.id, a.number, 'Replace ' || a.name, a.replace_on, a.replace_on < current_date FROM eng.asset a WHERE a.status <> 'retired' AND a.replace_on IS NOT NULL
) x WHERE on_date IS NOT NULL AND CASE WHEN CAST(:late_only AS boolean) THEN late ELSE on_date BETWEEN CAST(:date_from AS date) AND CAST(:date_to AS date) END ORDER BY on_date, kind, ref LIMIT 2000

-- name: eng_utilities
SELECT a.id, a.number, a.name, a.location, a.gmp_critical, a.criticality, s.blocks, s.warnings, eng.condition(s.blocks, s.warnings) AS condition
  FROM eng.asset a CROSS JOIN LATERAL (SELECT eng.blocks(a.id) AS blocks, eng.warnings(a.id) AS warnings) s WHERE a.kind = 'utility' AND a.status <> 'retired' ORDER BY a.number
-- name: eng_utility_points
SELECT p.id, p.code AS number, p.name, p.area, p.kind, p.unit, p.asset_id, p.alert_low, p.alert_high, p.action_low, p.action_high, r.value, r.level, r.source, r.sampled_at,
       coalesce(r.sampled_at + make_interval(days => p.frequency_days) <= now(), true) AS overdue, (SELECT count(*) FROM eng.monitoring_result e WHERE e.point_id = p.id AND e.excursion IN ('open', 'assessed')) AS open_excursions
  FROM eng.monitoring_point p LEFT JOIN eng.asset a ON a.id = p.asset_id
  LEFT JOIN LATERAL (SELECT x.value, x.level, x.source, x.sampled_at FROM eng.monitoring_result x WHERE x.point_id = p.id ORDER BY x.sampled_at DESC LIMIT 1) r ON true
 WHERE p.active AND (a.kind = 'utility' OR (p.asset_id IS NULL AND p.grade = 'utility')) ORDER BY p.code

-- name: eng_scan
SELECT 'assets' AS kind, id, number, name AS title FROM eng.asset WHERE number = :number
UNION ALL SELECT 'work_orders', id, number, left(description, 120) FROM eng.work_order WHERE number = :number
UNION ALL SELECT 'points', id, code, name FROM eng.monitoring_point WHERE code = :number
UNION ALL SELECT 'stations', id, code, location FROM eng.pest_station WHERE code = :number
UNION ALL SELECT 'areas', id, code, name FROM eng.area WHERE code = :number
UNION ALL SELECT 'standards', id, number, name FROM eng.standard WHERE number = :number
UNION ALL SELECT 'permits', id, number, kind FROM eng.permit WHERE number = :number
UNION ALL SELECT 'waste', id, number, description FROM eng.waste WHERE number = :number
-- name: scan_serial_no
SELECT 'assets' AS kind, id, number, name AS title FROM eng.asset WHERE upper(serial_no) = :number ORDER BY number LIMIT 10

-- ---- reports: the first column opens the record (_kind, _id) ------------------------------------------------------------
-- name: eng_report_assets
SELECT a.id AS _id, 'assets' AS _kind, a.number, a.name, a.kind, a.location, a.criticality, a.gmp_critical, a.status, array_to_string(eng.blocks(a.id), ', ') AS not_fit_because, eng.calibration_due(a.id) AS calibration_due,
       eng.qualification_state(a.id) AS qualification, eng.qualified_until(a.id) AS qualified_until, a.commissioned_on, a.warranty_until, a.replace_on
  FROM eng.asset a WHERE a.status <> 'retired' ORDER BY a.number
-- name: eng_report_calibration
SELECT a.id AS _id, 'assets' AS _kind, a.number, a.name, a.location, a.calibration_days AS every_days, max(c.performed_on) AS last_done, eng.calibration_due(a.id) AS due, eng.calibration_due(a.id) - current_date AS days_left,
       count(c.id) FILTER (WHERE c.result = 'out_of_tolerance') AS times_out_of_tolerance
  FROM eng.asset a LEFT JOIN eng.calibration c ON c.asset_id = a.id AND c.status = 'approved' WHERE a.status = 'active' AND a.calibration_days IS NOT NULL GROUP BY a.id ORDER BY 8 NULLS FIRST
-- name: eng_report_plans
SELECT a.id AS _id, 'assets' AS _kind, a.number, a.name, p.kind, p.task, p.interval_days AS every_days, p.next_due, p.next_due - current_date AS days_left, p.planned_hours,
       (SELECT w.number FROM eng.work_order w WHERE w.pm_plan_id = p.id AND w.status IN ('open', 'in_progress', 'done') LIMIT 1) AS open_work
  FROM eng.pm_plan p JOIN eng.asset a ON a.id = p.asset_id WHERE p.active ORDER BY p.next_due
-- name: eng_report_backlog
SELECT w.id AS _id, 'work_orders' AS _kind, w.number, a.number AS asset, w.kind, w.priority, w.description, w.status, w.on_hold, w.hold_reason, u.full_name AS assigned_to, w.planned_on, w.due_on, w.planned_hours,
       current_date - w.requested_at::date AS days_open
  FROM eng.work_order w JOIN eng.asset a ON a.id = w.asset_id LEFT JOIN core.app_user u ON u.id = w.assigned_to WHERE w.status IN ('open', 'in_progress', 'done') ORDER BY w.requested_at
-- name: eng_report_parts
SELECT a.id AS _id, 'assets' AS _kind, a.number, a.name AS asset, m.code AS part, m.name AS part_name, x.quantity AS needed, m.unit, s.available, m.min_stock, s.available < x.quantity AS too_few
  FROM eng.asset_part x JOIN eng.asset a ON a.id = x.asset_id JOIN stock.material m ON m.id = x.material_id
 CROSS JOIN LATERAL (SELECT coalesce(sum(p.available), 0) AS available FROM stock.position p WHERE p.material_id = m.id) s WHERE x.active AND a.status <> 'retired' ORDER BY 11 DESC, a.number, m.code
-- name: eng_report_work
SELECT w.id AS _id, 'work_orders' AS _kind, w.number, a.number AS asset, w.kind, w.description, w.failed_at, w.started_at, w.verified_at, CASE WHEN w.kind = 'breakdown' THEN round(extract(epoch FROM w.verified_at - w.failed_at) / 3600, 1) END AS downtime_hours,
       (SELECT sum(l.hours) FROM eng.labour l WHERE l.work_order_id = w.id) AS labour_hours, w.failure_cause, w.work_done, s.name AS contractor, w.gmp_impact
  FROM eng.work_order w JOIN eng.asset a ON a.id = w.asset_id LEFT JOIN quality.supplier s ON s.id = w.contractor_id
 WHERE w.status = 'verified' AND w.verified_at >= CAST(:date_from AS date) AND w.verified_at < CAST(:date_to AS date) + 1 ORDER BY w.verified_at DESC LIMIT 5000
-- name: eng_report_recurring
SELECT a.id AS _id, 'assets' AS _kind, a.number, a.name, lower(btrim(w.failure_cause)) AS cause, count(*) AS breakdowns, min(w.failed_at)::date AS first, max(w.failed_at)::date AS last,
       round((sum(extract(epoch FROM w.verified_at - w.failed_at)) / 3600)::numeric, 1) AS downtime_hours
  FROM eng.work_order w JOIN eng.asset a ON a.id = w.asset_id WHERE w.kind = 'breakdown' AND w.status <> 'cancelled' AND w.failure_cause IS NOT NULL
   AND w.failed_at >= CAST(:date_from AS date) AND w.failed_at < CAST(:date_to AS date) + 1 GROUP BY a.id, 5 HAVING count(*) > 1 ORDER BY 6 DESC, a.number
-- name: eng_report_labour
SELECT coalesce(u.full_name, l.outside) AS person, l.person_id IS NULL AS outside, w.kind, count(DISTINCT w.id) AS work_orders, sum(l.hours) AS hours
  FROM eng.labour l JOIN eng.work_order w ON w.id = l.work_order_id LEFT JOIN core.app_user u ON u.id = l.person_id
 WHERE l.worked_on BETWEEN CAST(:date_from AS date) AND CAST(:date_to AS date) GROUP BY 1, 2, 3 ORDER BY 1, 3
-- name: eng_report_contractors
SELECT s.id AS _id, 'suppliers' AS _kind, s.name AS contractor, s.status, count(*) AS work_orders, count(*) FILTER (WHERE w.status = 'verified') AS verified,
       count(*) FILTER (WHERE w.completed_at::date > w.due_on) AS done_late, count(*) FILTER (WHERE w.verify_note IS NOT NULL AND w.status = 'in_progress') AS returned_now
  FROM eng.work_order w JOIN quality.supplier s ON s.id = w.contractor_id WHERE w.requested_at >= CAST(:date_from AS date) AND w.requested_at < CAST(:date_to AS date) + 1 GROUP BY s.id ORDER BY 5 DESC
-- name: eng_report_excursions
SELECT p.id AS _id, 'points' AS _kind, p.code AS number, p.name, p.area, r.sampled_at, r.value, p.unit, r.level, r.source, r.excursion, r.deviation_ref, round(extract(epoch FROM r.assessed_at - r.sampled_at) / 86400, 1) AS days_to_assess
  FROM eng.monitoring_result r JOIN eng.monitoring_point p ON p.id = r.point_id WHERE r.level <> 'within' AND r.sampled_at >= CAST(:date_from AS date) AND r.sampled_at < CAST(:date_to AS date) + 1 ORDER BY r.sampled_at DESC LIMIT 5000
-- A gap longer than the plan allows, with one tenth of grace, between two cleanings of the same kind or since the last one.
-- name: eng_report_cleaning
SELECT x._id, 'assets' AS _kind, x.number, x.name, x.cleaning_type, x.every_hours, x.previous, x.next, round(extract(epoch FROM coalesce(x.next, now()) - x.previous) / 3600 - x.every_hours, 1) AS hours_late
  FROM (SELECT a.id AS _id, a.number, a.name, p.cleaning_type, p.every_hours, g.previous, lead(g.previous) OVER (PARTITION BY p.id ORDER BY g.previous) AS next
          FROM eng.cleaning_plan p JOIN eng.asset a ON a.id = p.asset_id CROSS JOIN LATERAL
               (SELECT p.starts_at AS previous
                UNION SELECT c.done_at FROM eng.cleaning c WHERE c.asset_id = p.asset_id AND c.status <> 'failed' AND c.cleaning_type IN (p.cleaning_type, 'major') AND c.done_at >= p.starts_at) g WHERE p.active) x
 WHERE coalesce(x.next, now()) - x.previous > make_interval(hours => x.every_hours) * 1.1 AND coalesce(x.next, now()) >= CAST(:date_from AS date) AND x.previous < CAST(:date_to AS date) + 1 ORDER BY 9 DESC LIMIT 2000
-- name: eng_report_pest
SELECT to_char(c.checked_at, 'YYYY-MM') AS month, s.zone, count(*) AS checks, count(*) FILTER (WHERE c.activity = 'low') AS low, count(*) FILTER (WHERE c.activity = 'high') AS high, coalesce(sum(c.count), 0) AS caught
  FROM eng.pest_check c JOIN eng.pest_station s ON s.id = c.station_id WHERE c.checked_at >= CAST(:date_from AS date) AND c.checked_at < CAST(:date_to AS date) + 1 GROUP BY 1, 2 ORDER BY 1 DESC, 2
-- name: eng_report_waste
SELECT w.id AS _id, 'waste' AS _kind, w.number, w.category, w.description, w.quantity, w.unit, w.status, w.recorded_at, w.contractor, s.status AS contractor_status, w.consignment_note, w.certificate_ref
  FROM eng.waste w LEFT JOIN quality.supplier s ON s.id = w.contractor_id WHERE w.recorded_at >= CAST(:date_from AS date) AND w.recorded_at < CAST(:date_to AS date) + 1 ORDER BY w.recorded_at DESC LIMIT 5000
-- What the plans ask for in the next 90 days if nothing changes: each plan is counted as often as its interval fits.
-- name: eng_report_ahead
SELECT to_char(d.on_date, 'IYYY "week" IW') AS week, count(*) FILTER (WHERE x.kind = 'maintenance') AS maintenance, count(*) FILTER (WHERE x.kind = 'inspection') AS inspections, count(*) FILTER (WHERE x.kind = 'calibration') AS calibrations,
       coalesce(sum(x.hours), 0) AS planned_hours, count(*) FILTER (WHERE x.kind <> 'calibration' AND x.hours IS NULL) AS plans_without_hours
  FROM (SELECT p.kind, greatest(p.next_due, current_date) AS first, p.interval_days AS days, p.planned_hours AS hours FROM eng.pm_plan p JOIN eng.asset a ON a.id = p.asset_id WHERE p.active AND a.status = 'active'
        UNION ALL SELECT 'calibration', greatest(coalesce(eng.calibration_due(a.id), current_date), current_date), a.calibration_days, NULL FROM eng.asset a WHERE a.status = 'active' AND a.calibration_days IS NOT NULL) x
 CROSS JOIN LATERAL (SELECT g::date AS on_date FROM generate_series(x.first::timestamp, current_date + interval '90 days', make_interval(days => x.days)) g) d GROUP BY 1 ORDER BY 1
