-- The dashboards' own charts and "Needs attention" lists (backend/app/kpi/extras.py). Months are the
-- company's: :tz is its time zone, :since and :end bound the twelve months shown, :as_of is the period end.
-- :department_id (or NULL) limits records that carry a department.

-- name: ex_deviations_raised
SELECT to_char(d.reported_at AT TIME ZONE :tz, 'YYYY-MM') AS month, count(*) AS n FROM quality.deviation d
 WHERE d.status <> 'cancelled' AND d.reported_at >= CAST(:since AS timestamptz) AND d.reported_at < CAST(:end AS timestamptz)
   AND (CAST(:department_id AS uuid) IS NULL OR d.department_id = CAST(:department_id AS uuid))
 GROUP BY 1

-- name: ex_deviations_closed
SELECT to_char(d.closed_at AT TIME ZONE :tz, 'YYYY-MM') AS month, count(*) AS n FROM quality.deviation d
 WHERE d.status = 'closed' AND d.closed_at >= CAST(:since AS timestamptz) AND d.closed_at < CAST(:end AS timestamptz)
   AND (CAST(:department_id AS uuid) IS NULL OR d.department_id = CAST(:department_id AS uuid))
 GROUP BY 1

-- name: ex_batches_decided
SELECT to_char(b.released_at AT TIME ZONE :tz, 'YYYY-MM') AS month, b.status AS part, count(*) AS n FROM prod.batch b
 WHERE b.status IN ('released', 'rejected') AND b.released_at >= CAST(:since AS timestamptz) AND b.released_at < CAST(:end AS timestamptz)
 GROUP BY 1, 2

-- name: ex_work_raised
SELECT to_char(w.requested_at AT TIME ZONE :tz, 'YYYY-MM') AS month,
       CASE WHEN w.priority = 'urgent' THEN 'Emergency' WHEN w.priority = 'high' THEN 'Urgent' ELSE 'Planned' END AS part, count(*) AS n
  FROM eng.work_order w JOIN eng.asset a ON a.id = w.asset_id
 WHERE w.requested_at >= CAST(:since AS timestamptz) AND w.requested_at < CAST(:end AS timestamptz)
   AND (CAST(:department_id AS uuid) IS NULL OR a.department_id = CAST(:department_id AS uuid))
 GROUP BY 1, 2

-- name: ex_work_completed
SELECT to_char(w.completed_at AT TIME ZONE :tz, 'YYYY-MM') AS month, count(*) AS n
  FROM eng.work_order w JOIN eng.asset a ON a.id = w.asset_id
 WHERE w.completed_at >= CAST(:since AS timestamptz) AND w.completed_at < CAST(:end AS timestamptz)
   AND (CAST(:department_id AS uuid) IS NULL OR a.department_id = CAST(:department_id AS uuid))
 GROUP BY 1

-- name: ex_oos_by_month
SELECT to_char(o.opened_at AT TIME ZONE :tz, 'YYYY-MM') AS month, count(*) AS n FROM lab.oos o
 WHERE o.opened_at >= CAST(:since AS timestamptz) AND o.opened_at < CAST(:end AS timestamptz) GROUP BY 1

-- name: ex_oot_by_month
SELECT to_char(o.opened_at AT TIME ZONE :tz, 'YYYY-MM') AS month, count(*) AS n FROM lab.oot o
 WHERE o.opened_at >= CAST(:since AS timestamptz) AND o.opened_at < CAST(:end AS timestamptz) GROUP BY 1

-- name: ex_samples_approved
SELECT to_char(s.reviewed_at AT TIME ZONE :tz, 'YYYY-MM') AS month, count(*) AS n FROM lab.sample s
 WHERE s.status = 'approved' AND s.reviewed_at >= CAST(:since AS timestamptz) AND s.reviewed_at < CAST(:end AS timestamptz) GROUP BY 1

-- name: ex_alarms_by_month
SELECT to_char(r.sampled_at AT TIME ZONE :tz, 'YYYY-MM') AS month, count(*) AS n FROM eng.monitoring_result r
 WHERE r.level <> 'within' AND r.sampled_at >= CAST(:since AS timestamptz) AND r.sampled_at < CAST(:end AS timestamptz) GROUP BY 1

-- name: ex_open_by_age
-- Open at the period end: raised before it and not closed (deviations) or implemented (CAPA) by then.
SELECT CASE WHEN age <= 30 THEN '0–30' WHEN age <= 60 THEN '31–60' WHEN age <= 90 THEN '61–90' ELSE 'over 90' END AS band, what, count(*) AS n
  FROM (SELECT 'Deviations' AS what, extract(day FROM CAST(:as_of AS timestamptz) - d.reported_at) AS age
          FROM quality.deviation d
         WHERE d.status <> 'cancelled' AND d.reported_at < CAST(:as_of AS timestamptz)
           AND (d.closed_at IS NULL OR d.closed_at >= CAST(:as_of AS timestamptz))
           AND (CAST(:department_id AS uuid) IS NULL OR d.department_id = CAST(:department_id AS uuid))
        UNION ALL
        SELECT 'CAPA', extract(day FROM CAST(:as_of AS timestamptz) - c.created_at)
          FROM quality.capa c
         WHERE c.status <> 'cancelled' AND c.created_at < CAST(:as_of AS timestamptz)
           AND (c.implemented_at IS NULL OR c.implemented_at >= CAST(:as_of AS timestamptz))) x
 GROUP BY 1, 2

-- name: ex_deviations_by_department
SELECT coalesce(dep.name, 'No department') AS label, count(*) AS n
  FROM quality.deviation d LEFT JOIN core.department dep ON dep.id = d.department_id
 WHERE d.status <> 'cancelled' AND d.reported_at >= CAST(:since AS timestamptz) AND d.reported_at < CAST(:end AS timestamptz)
 GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT 10

-- name: ex_breakdowns_by_cause
SELECT coalesce(lower(btrim(w.failure_cause)), 'not coded') AS label, count(*) AS n
  FROM eng.work_order w JOIN eng.asset a ON a.id = w.asset_id
 WHERE w.kind = 'breakdown' AND w.status <> 'cancelled' AND w.failed_at >= CAST(:since AS timestamptz) AND w.failed_at < CAST(:end AS timestamptz)
   AND (CAST(:department_id AS uuid) IS NULL OR a.department_id = CAST(:department_id AS uuid))
 GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT 10

-- name: ex_breakdown_hours_by_asset
SELECT a.number || ' ' || a.name AS label,
       round(sum(extract(epoch FROM least(coalesce(w.verified_at, CAST(:end AS timestamptz)), CAST(:end AS timestamptz))
                               - greatest(w.failed_at, CAST(:since AS timestamptz))) / 3600)::numeric, 1) AS n
  FROM eng.work_order w JOIN eng.asset a ON a.id = w.asset_id
 WHERE w.kind = 'breakdown' AND w.status <> 'cancelled' AND w.failed_at < CAST(:end AS timestamptz)
   AND coalesce(w.verified_at, 'infinity') > CAST(:since AS timestamptz)
   AND (CAST(:department_id AS uuid) IS NULL OR a.department_id = CAST(:department_id AS uuid))
 GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT 5

-- name: ex_overdue_engineering
SELECT 'Calibration' AS label, count(*) AS n FROM eng.asset a
 WHERE a.status = 'active' AND a.calibration_days IS NOT NULL AND coalesce(eng.calibration_due(a.id) < current_date, true)
   AND (CAST(:department_id AS uuid) IS NULL OR a.department_id = CAST(:department_id AS uuid))
UNION ALL
SELECT 'Qualification', count(*) FROM eng.asset a
 WHERE a.status = 'active' AND a.gmp_critical AND eng.qualification_state(a.id) IN ('expired', 'not_qualified')
   AND (CAST(:department_id AS uuid) IS NULL OR a.department_id = CAST(:department_id AS uuid))
UNION ALL
SELECT 'Requalification due', count(*) FROM eng.asset a
 WHERE a.status = 'active' AND a.gmp_critical AND eng.qualification_state(a.id) = 'due_soon'
   AND (CAST(:department_id AS uuid) IS NULL OR a.department_id = CAST(:department_id AS uuid))
UNION ALL
SELECT 'Preventive maintenance', count(*) FROM eng.pm_plan p JOIN eng.asset a ON a.id = p.asset_id
 WHERE p.active AND a.status = 'active' AND p.next_due < current_date
   AND (CAST(:department_id AS uuid) IS NULL OR a.department_id = CAST(:department_id AS uuid))

-- name: ex_yield_by_product
SELECT m.product, b.number, b.status, round(100 * b.yield_qty / b.planned_qty, 2) AS value
  FROM prod.batch b JOIN prod.mbr m ON m.id = b.mbr_id
 WHERE b.status IN ('released', 'rejected') AND b.yield_qty IS NOT NULL AND b.released_at >= CAST(:since AS timestamptz) AND b.released_at < CAST(:end AS timestamptz)
 ORDER BY m.product, b.released_at

-- name: ex_control_options
SELECT sp.code, sp.subject, t ->> 'key' AS test_key, t ->> 'name' AS test_name, t ->> 'unit' AS unit,
       (t ->> 'min')::numeric AS min, (t ->> 'max')::numeric AS max
  FROM lab.spec sp, jsonb_array_elements(sp.tests) t
 WHERE sp.status = 'approved' AND (t ? 'min' OR t ? 'max')
   AND EXISTS (SELECT 1 FROM lab.sample s WHERE s.spec_id = sp.id AND s.source_kind = 'batch')
 ORDER BY sp.code, t ->> 'name'

-- name: ex_control_points
SELECT s.source_ref AS label, r.value
  FROM lab.result r JOIN lab.sample s ON s.id = r.sample_id JOIN lab.spec sp ON sp.id = s.spec_id
 WHERE sp.code = :code AND r.test_key = :test_key AND r.status = 'valid' AND s.source_kind = 'batch' AND r.value IS NOT NULL
   AND r.entered_at < CAST(:end AS timestamptz)
 ORDER BY r.entered_at
 LIMIT 100

-- name: ex_vmp_status
SELECT state AS label, count(*) AS n FROM (
  SELECT CASE WHEN v.status = 'validated' AND v.revalidation_months IS NOT NULL
                   AND v.validated_on + make_interval(months => v.revalidation_months) < current_date THEN 'overdue'
              WHEN v.status = 'validated' AND v.revalidation_months IS NOT NULL
                   AND v.validated_on + make_interval(months => v.revalidation_months) < current_date + 90 THEN 'due within 90 days'
              WHEN v.status = 'validated' THEN 'validated'
              WHEN v.planned_by_date < current_date THEN 'overdue'
              ELSE 'current' END AS state
    FROM gov.vmp_item v WHERE v.status <> 'withdrawn') x
 GROUP BY 1

-- name: ex_reviews_coming_due
SELECT to_char(gov.next_review(s.id), 'YYYY-MM') AS month, count(*) AS n FROM gov.system s
 WHERE s.status = 'active' AND s.validated_on IS NOT NULL AND gov.next_review(s.id) >= date_trunc('month', current_date)
   AND gov.next_review(s.id) < date_trunc('month', current_date) + interval '6 months'
 GROUP BY 1

-- name: ex_lots_expiring
SELECT to_char(l.expiry_date, 'YYYY-MM') AS month, count(*) AS n FROM stock.lot l
 WHERE l.status = 'released' AND stock.balance(l.id) > 0 AND l.expiry_date >= date_trunc('month', current_date)
   AND l.expiry_date < date_trunc('month', current_date) + interval '6 months'
 GROUP BY 1

-- name: ex_deviations_by_department_month
SELECT coalesce(dep.name, 'No department') AS label, to_char(d.reported_at AT TIME ZONE :tz, 'YYYY-MM') AS month, count(*) AS n
  FROM quality.deviation d LEFT JOIN core.department dep ON dep.id = d.department_id
 WHERE d.status <> 'cancelled' AND d.reported_at >= CAST(:since AS timestamptz) AND d.reported_at < CAST(:end AS timestamptz)
   AND (CAST(:department_id AS uuid) IS NULL OR d.department_id = CAST(:department_id AS uuid))
 GROUP BY 1, 2

-- name: ex_deviations_by_product
SELECT m.product AS label, count(DISTINCT d.id) AS n
  FROM quality.deviation d JOIN prod.batch b ON d.number = ANY (b.deviations) JOIN prod.mbr m ON m.id = b.mbr_id
 WHERE d.status <> 'cancelled' AND d.reported_at >= CAST(:since AS timestamptz) AND d.reported_at < CAST(:end AS timestamptz)
 GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT 10

-- name: ex_samples_by_age
SELECT CASE WHEN age <= 3 THEN '0–3' WHEN age <= 7 THEN '4–7' WHEN age <= 14 THEN '8–14' ELSE 'over 14' END AS band, status, count(*) AS n
  FROM (SELECT extract(day FROM now() - s.sampled_at) AS age, s.status FROM lab.sample s WHERE s.status IN ('testing', 'review')) x GROUP BY 1, 2

-- name: ex_calibrations_coming_due
SELECT to_char(eng.calibration_due(a.id), 'YYYY-MM') AS month, count(*) AS n FROM eng.asset a
 WHERE a.status = 'active' AND a.calibration_days IS NOT NULL AND eng.calibration_due(a.id) >= date_trunc('month', current_date)
   AND eng.calibration_due(a.id) < date_trunc('month', current_date) + interval '6 months'
   AND (CAST(:department_id AS uuid) IS NULL OR a.department_id = CAST(:department_id AS uuid))
 GROUP BY 1

-- name: ex_backlog_by_age
SELECT CASE WHEN age <= 30 THEN '0–30' WHEN age <= 60 THEN '31–60' WHEN age <= 90 THEN '61–90' ELSE 'over 90' END AS band,
       CASE WHEN kind = 'preventive' THEN 'Planned maintenance' ELSE 'Repairs and other work' END AS what, count(*) AS n
  FROM (SELECT extract(day FROM now() - w.requested_at) AS age, w.kind FROM eng.work_order w JOIN eng.asset a ON a.id = w.asset_id
         WHERE w.status IN ('open', 'in_progress') AND (CAST(:department_id AS uuid) IS NULL OR a.department_id = CAST(:department_id AS uuid))) x
 GROUP BY 1, 2

-- name: ex_lots_by_status
SELECT l.status AS label, count(*) AS n FROM stock.lot l WHERE stock.balance(l.id) > 0 GROUP BY 1

-- name: ex_model_checks
SELECT to_char(x.period, 'YYYY-MM') AS month, x.within, count(*) AS n FROM gov.ai_monitoring x
 WHERE x.period >= CAST(:start_date AS date) AND x.period < CAST(:end_date AS date) GROUP BY 1, 2

-- name: ex_models_by_status
SELECT CASE WHEN m.status = 'in_use' AND m.gmp_use THEN 'In use, GMP' WHEN m.status = 'in_use' THEN 'In use, not GMP' WHEN m.status = 'draft' THEN 'Not approved yet' ELSE 'Retired' END AS label,
       count(*) AS n FROM gov.ai_model m GROUP BY 1

-- name: ex_protocols_by_status
SELECT p.kind, CASE WHEN p.status = 'closed' THEN coalesce(p.result, 'accepted') ELSE p.status END AS state, count(*) AS n
  FROM val.protocol p WHERE p.status <> 'cancelled' GROUP BY 1, 2

-- ---- Needs attention ---------------------------------------------------------------------------------------

-- name: na_open_critical_deviations
SELECT d.id AS rid, d.number AS ref, 'deviations' AS kind, d.title AS detail FROM quality.deviation d
 WHERE d.classification = 'critical' AND d.status NOT IN ('closed', 'cancelled')
   AND (CAST(:department_id AS uuid) IS NULL OR d.department_id = CAST(:department_id AS uuid)) ORDER BY d.reported_at LIMIT 10

-- name: na_batches_waiting
SELECT b.id AS rid, b.number AS ref, 'batches' AS kind, 'Completed ' || to_char(b.completed_at AT TIME ZONE :tz, 'DD Mon') || ', waiting for QA' AS detail
  FROM prod.batch b WHERE b.status = 'completed' ORDER BY b.completed_at LIMIT 10

-- name: na_changes_waiting
SELECT c.id AS rid, c.number AS ref, 'changes' AS kind, c.title AS detail FROM quality.change_request c WHERE c.status = 'approval'
 ORDER BY c.proposed_at LIMIT 10

-- name: na_capa_overdue
SELECT c.id AS rid, c.number AS ref, 'capas' AS kind, 'Due ' || to_char(c.due_date, 'DD Mon YYYY') || ': ' || left(c.action, 80) AS detail
  FROM quality.capa c WHERE c.status = 'open' AND c.due_date < current_date ORDER BY c.due_date LIMIT 10

-- name: na_effectiveness_overdue
SELECT c.id AS rid, c.number AS ref, 'capas' AS kind, 'Effectiveness check due ' || to_char(c.effectiveness_due, 'DD Mon YYYY') AS detail
  FROM quality.capa c WHERE c.status = 'implemented' AND c.effectiveness_due < current_date ORDER BY c.effectiveness_due LIMIT 10

-- name: na_findings_overdue
SELECT au.id AS rid, au.number || ' finding ' || f.seq AS ref, 'audits' AS kind, 'Due ' || to_char(f.due_date, 'DD Mon YYYY') AS detail
  FROM quality.audit_finding f JOIN quality.audit au ON au.id = f.audit_id
 WHERE f.status <> 'closed' AND f.due_date < current_date ORDER BY f.due_date LIMIT 10

-- name: na_training_overdue
SELECT u.id AS rid, u.full_name AS ref, 'users' AS kind, count(*) || ' training overdue' AS detail
  FROM training.assignment x JOIN core.app_user u ON u.id = x.user_id
 WHERE x.status NOT IN ('completed', 'cancelled') AND x.due_date < current_date AND u.status <> 'disabled' GROUP BY u.id, u.full_name ORDER BY count(*) DESC LIMIT 10

-- name: na_calibration_overdue
SELECT a.id AS rid, a.number AS ref, 'assets' AS kind,
       CASE WHEN eng.calibration_due(a.id) IS NULL THEN 'Never calibrated' ELSE 'Calibration due ' || to_char(eng.calibration_due(a.id), 'DD Mon YYYY') END AS detail
  FROM eng.asset a WHERE a.status = 'active' AND a.calibration_days IS NOT NULL AND coalesce(eng.calibration_due(a.id) < current_date, true)
   AND (CAST(:department_id AS uuid) IS NULL OR a.department_id = CAST(:department_id AS uuid)) LIMIT 10

-- name: na_qualification_issues
SELECT a.id AS rid, a.number AS ref, 'assets' AS kind, replace(eng.qualification_state(a.id), '_', ' ') AS detail
  FROM eng.asset a WHERE a.status = 'active' AND a.gmp_critical AND eng.qualification_state(a.id) IN ('expired', 'not_qualified', 'due_soon')
   AND (CAST(:department_id AS uuid) IS NULL OR a.department_id = CAST(:department_id AS uuid)) LIMIT 10

-- name: na_open_breakdowns
SELECT w.id AS rid, w.number AS ref, 'work_orders' AS kind, a.number || ': ' || left(w.description, 70) AS detail
  FROM eng.work_order w JOIN eng.asset a ON a.id = w.asset_id
 WHERE w.kind = 'breakdown' AND w.status IN ('open', 'in_progress', 'done') AND a.gmp_critical
   AND (CAST(:department_id AS uuid) IS NULL OR a.department_id = CAST(:department_id AS uuid)) ORDER BY w.failed_at LIMIT 10

-- name: na_emergency_open
SELECT w.id AS rid, w.number AS ref, 'work_orders' AS kind, a.number || ': ' || left(w.description, 70) AS detail
  FROM eng.work_order w JOIN eng.asset a ON a.id = w.asset_id WHERE w.priority = 'urgent' AND w.status IN ('open', 'in_progress', 'done')
   AND (CAST(:department_id AS uuid) IS NULL OR a.department_id = CAST(:department_id AS uuid)) ORDER BY w.requested_at LIMIT 10

-- name: na_pm_overdue
SELECT a.id AS rid, a.number AS ref, 'assets' AS kind, p.task || ', due ' || to_char(p.next_due, 'DD Mon YYYY') AS detail
  FROM eng.pm_plan p JOIN eng.asset a ON a.id = p.asset_id WHERE p.active AND a.status = 'active' AND p.next_due < current_date
   AND (CAST(:department_id AS uuid) IS NULL OR a.department_id = CAST(:department_id AS uuid)) ORDER BY p.next_due LIMIT 10

-- name: na_repeat_failures
SELECT w.id AS rid, w.number AS ref, 'work_orders' AS kind, a.number || ': ' || w.failure_cause AS detail
  FROM eng.work_order w JOIN eng.asset a ON a.id = w.asset_id
 WHERE w.kind = 'breakdown' AND w.failed_at >= now() - interval '90 days' AND w.failure_cause IS NOT NULL
   AND EXISTS (SELECT 1 FROM eng.work_order e WHERE e.id <> w.id AND e.asset_id = w.asset_id AND e.kind = 'breakdown'
                 AND lower(btrim(e.failure_cause)) = lower(btrim(w.failure_cause)) AND e.failed_at < w.failed_at
                 AND e.failed_at >= w.failed_at - interval '90 days')
 ORDER BY w.failed_at DESC LIMIT 10

-- name: na_batches_open_deviations
SELECT b.id AS rid, b.number AS ref, 'batches' AS kind, 'Open: ' || string_agg(d.number, ', ') AS detail
  FROM prod.batch b JOIN quality.deviation d ON d.number = ANY (b.deviations) AND d.status NOT IN ('closed', 'cancelled')
 WHERE b.status IN ('in_progress', 'completed') GROUP BY b.id, b.number LIMIT 10

-- name: na_samples_late
SELECT s.id AS rid, s.number AS ref, 'samples' AS kind, s.source_ref || ', logged ' || to_char(s.sampled_at AT TIME ZONE :tz, 'DD Mon') AS detail
  FROM lab.sample s WHERE s.status IN ('testing', 'review') AND s.sampled_at < now() - interval '7 days' ORDER BY s.sampled_at LIMIT 10

-- name: na_oos_open
SELECT o.id AS rid, o.number AS ref, 'oos' AS kind, replace(o.status, '1', ' I') AS detail FROM lab.oos o WHERE o.status <> 'closed'
 ORDER BY o.opened_at LIMIT 10

-- name: na_reviews_overdue
SELECT s.id AS rid, s.code AS ref, 'systems' AS kind, 'Periodic review due ' || to_char(gov.next_review(s.id), 'DD Mon YYYY') AS detail
  FROM gov.system s WHERE s.status = 'active' AND s.validated_on IS NOT NULL AND gov.next_review(s.id) < current_date LIMIT 10

-- name: na_at_reviews_overdue
SELECT s.id AS rid, s.code AS ref, 'systems' AS kind, 'Audit trail review due ' || to_char(r.due_date, 'DD Mon YYYY') AS detail
  FROM gov.at_review r JOIN gov.system s ON s.id = r.system_id WHERE r.status = 'due' AND r.due_date < current_date LIMIT 10

-- name: na_models_monitoring
SELECT m.id AS rid, m.code || ' v' || m.version AS ref, 'models' AS kind, 'No monitoring in the last 45 days' AS detail
  FROM gov.ai_model m WHERE m.status = 'in_use'
   AND NOT EXISTS (SELECT 1 FROM gov.ai_monitoring x WHERE x.model_id = m.id AND x.recorded_at >= now() - interval '45 days') LIMIT 10

-- name: na_drift_alerts
SELECT m.id AS rid, m.code || ' v' || m.version AS ref, 'models' AS kind, 'Drift alert ' || to_char(x.period, 'Mon YYYY') AS detail
  FROM gov.ai_monitoring x JOIN gov.ai_model m ON m.id = x.model_id WHERE x.alert = 'open' LIMIT 10

-- name: na_quarantine_long
SELECT l.id AS rid, l.number AS ref, 'lots' AS kind, 'In quarantine since ' || to_char(l.received_at AT TIME ZONE :tz, 'DD Mon') AS detail
  FROM stock.lot l WHERE l.status = 'quarantine' AND l.received_at < now() - interval '10 days' ORDER BY l.received_at LIMIT 10

-- name: na_lots_expiring
SELECT l.id AS rid, l.number AS ref, 'lots' AS kind, 'Expires ' || to_char(l.expiry_date, 'DD Mon YYYY') AS detail
  FROM stock.lot l WHERE l.status = 'released' AND stock.balance(l.id) > 0 AND l.expiry_date < current_date + 90 ORDER BY l.expiry_date LIMIT 10

-- name: na_suppliers_agreement
SELECT s.id AS rid, s.code AS ref, 'suppliers' AS kind, s.name || ': no quality agreement on file' AS detail
  FROM quality.supplier s WHERE s.status IN ('approved', 'conditional') AND s.quality_agreement_on IS NULL LIMIT 10
