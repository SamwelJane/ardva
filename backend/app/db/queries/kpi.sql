-- The KPI catalogue's calculations (backend/app/kpi). Every query returns the records behind one KPI for one
-- period, one row per record: rid (the record's id), ref (its number), kind (where it opens), in_num and in_den
-- (whether it counts in the numerator and the denominator) and amount (hours, days or a value, when the KPI
-- averages or sums). The engine works the figure out from these rows, so the figure always equals the records
-- it opens. Parameters: :start and :end bound the month as times (in the company's time zone), :start12 is
-- twelve months before; :start_date, :end_date and :start12_date are the same bounds as the company's
-- calendar dates; :as_of (a time) and :as_of_date (a date) are the month end for month-end positions, or
-- now for the month to date.

-- name: kpi_time_zone
SELECT time_zone FROM platform.tenant WHERE id = core.current_tenant()

-- KPI-01 Critical equipment qualified and in calibration (position now; saved at month end)
-- name: kpi_01
SELECT a.id AS rid, a.number AS ref, 'assets' AS kind, a.department_id AS dept,
       eng.qualification_state(a.id) IN ('qualified', 'due_soon') AND (a.calibration_days IS NULL OR coalesce(eng.calibration_due(a.id) >= current_date, false)) AS in_num,
       true AS in_den, NULL::numeric AS amount
  FROM eng.asset a WHERE a.gmp_critical AND a.status = 'active'

-- KPI-03 Audits done on schedule (12 months)
-- name: kpi_03
SELECT au.id AS rid, au.number AS ref, 'audits' AS kind, au.department_id AS dept,
       au.conducted_from IS NOT NULL AND au.conducted_from <= au.planned_on + 7 AS in_num, true AS in_den, NULL::numeric AS amount
  FROM quality.audit au
 WHERE au.status <> 'cancelled' AND au.planned_on + 7 < CAST(:end_date AS date) AND au.planned_on >= CAST(:start12_date AS date)

-- KPI-04 Critical and major findings closed on time (12 months)
-- name: kpi_04
SELECT f.audit_id AS rid, au.number || ' finding ' || f.seq AS ref, 'audits' AS kind, au.department_id AS dept,
       f.closed_at IS NOT NULL AND f.closed_at::date <= f.due_date AS in_num, true AS in_den, NULL::numeric AS amount
  FROM quality.audit_finding f JOIN quality.audit au ON au.id = f.audit_id
 WHERE f.classification IN ('critical', 'major') AND f.due_date >= CAST(:start12_date AS date) AND f.due_date < CAST(:end_date AS date)

-- KPI-05 Staff trained before doing the task (month end)
-- name: kpi_05
SELECT u.id AS rid, u.full_name AS ref, 'users' AS kind,
       NOT EXISTS (SELECT 1 FROM training.assignment x WHERE x.user_id = u.id AND x.assigned_at <= CAST(:as_of AS timestamptz)
                     AND x.status <> 'cancelled' AND x.due_date < CAST(:as_of_date AS date)
                     AND (x.completed_at IS NULL OR x.completed_at > CAST(:as_of AS timestamptz))) AS in_num,
       true AS in_den, NULL::numeric AS amount
  FROM core.app_user u
 WHERE u.status = 'active' AND EXISTS (SELECT 1 FROM training.assignment x WHERE x.user_id = u.id AND x.assigned_at <= CAST(:as_of AS timestamptz))

-- KPI-06 CAPA effectiveness checks done on time (12 months)
-- name: kpi_06
SELECT c.id AS rid, c.number AS ref, 'capas' AS kind,
       c.verified_at IS NOT NULL AND c.verified_at::date <= c.effectiveness_due AS in_num, true AS in_den, NULL::numeric AS amount
  FROM quality.capa c
 WHERE c.status <> 'cancelled' AND c.effectiveness_due >= CAST(:start12_date AS date) AND c.effectiveness_due < CAST(:end_date AS date)

-- KPI-07 Repeat deviations (and KPI-41's numerator): same place and same category within the year before
-- name: kpi_07
SELECT d.id AS rid, d.number AS ref, 'deviations' AS kind, d.department_id AS dept,
       nullif(btrim(d.location), '') IS NOT NULL  -- a repeat is in the same place: no place, no repeat
       AND EXISTS (SELECT 1 FROM quality.deviation e WHERE e.id <> d.id AND e.status <> 'cancelled' AND e.reported_at < d.reported_at
                 AND e.reported_at >= d.reported_at - interval '365 days' AND lower(btrim(e.location)) = lower(btrim(d.location))
                 AND e.category = d.category) AS in_num,
       true AS in_den, NULL::numeric AS amount
  FROM quality.deviation d
 WHERE d.status <> 'cancelled' AND d.reported_at >= CAST(:start AS timestamptz) AND d.reported_at < CAST(:end AS timestamptz)

-- KPI-08 Days to close deviations
-- name: kpi_08
SELECT d.id AS rid, d.number AS ref, 'deviations' AS kind, d.department_id AS dept, true AS in_num, true AS in_den,
       round(extract(epoch FROM d.closed_at - d.reported_at) / 86400, 2) AS amount
  FROM quality.deviation d
 WHERE d.status = 'closed' AND d.closed_at >= CAST(:start AS timestamptz) AND d.closed_at < CAST(:end AS timestamptz)

-- KPI-09 Critical findings from client audits and inspections
-- name: kpi_09
SELECT au.id AS rid, au.number || ' finding ' || f.seq AS ref, 'audits' AS kind, true AS in_num, true AS in_den, NULL::numeric AS amount
  FROM quality.audit_finding f JOIN quality.audit au ON au.id = f.audit_id
 WHERE f.classification = 'critical' AND au.kind IN ('client', 'inspection')
   AND au.conducted_to >= CAST(:start_date AS date) AND au.conducted_to < CAST(:end_date AS date)

-- KPI-12 Approved suppliers with a current re-evaluation (position now)
-- name: kpi_12
SELECT s.id AS rid, s.code AS ref, 'suppliers' AS kind, s.next_review IS NOT NULL AND s.next_review >= current_date AS in_num,
       true AS in_den, NULL::numeric AS amount
  FROM quality.supplier s WHERE s.status IN ('approved', 'conditional')

-- KPI-13 Audit programme done to plan (month end, this year's programme)
-- name: kpi_13
SELECT au.id AS rid, au.number AS ref, 'audits' AS kind,
       au.conducted_from IS NOT NULL AND au.conducted_from < (date_trunc('month', au.planned_on) + interval '1 month')::date
         AND au.conducted_from <= CAST(:as_of_date AS date) AS in_num,
       true AS in_den, NULL::numeric AS amount
  FROM quality.audit au
 WHERE au.status <> 'cancelled' AND au.kind IN ('internal', 'supplier')
   AND date_trunc('year', au.planned_on) = date_trunc('year', CAST(:as_of_date AS date) - 1)
   AND (date_trunc('month', au.planned_on) + interval '1 month') <= CAST(:as_of_date AS date)

-- KPI-14 Approved suppliers with a signed quality agreement (position now; no expiry date is kept)
-- name: kpi_14
SELECT s.id AS rid, s.code AS ref, 'suppliers' AS kind, s.quality_agreement_on IS NOT NULL AS in_num, true AS in_den, NULL::numeric AS amount
  FROM quality.supplier s WHERE s.status IN ('approved', 'conditional')

-- KPI-15 Critical calibration compliance (month end)
-- name: kpi_15
SELECT a.id AS rid, a.number AS ref, 'assets' AS kind, a.department_id AS dept,
       coalesce((SELECT max(c.performed_on) FROM eng.calibration c WHERE c.asset_id = a.id AND c.status = 'approved'
                   AND c.reviewed_at <= CAST(:as_of AS timestamptz)) + a.calibration_days >= CAST(:as_of_date AS date), false) AS in_num,
       true AS in_den, NULL::numeric AS amount
  FROM eng.asset a WHERE a.gmp_critical AND a.status = 'active' AND a.calibration_days IS NOT NULL

-- KPI-16 Qualification compliance (month end)
-- name: kpi_16
SELECT a.id AS rid, a.number AS ref, 'assets' AS kind, a.department_id AS dept,
       EXISTS (SELECT 1 FROM eng.qualification q WHERE q.asset_id = a.id AND q.stage = 'iq' AND q.status = 'approved' AND q.outcome <> 'fail'
                 AND q.approved_at <= CAST(:as_of AS timestamptz))
       AND EXISTS (SELECT 1 FROM eng.qualification q WHERE q.asset_id = a.id AND q.stage = 'oq' AND q.status = 'approved' AND q.outcome <> 'fail'
                 AND q.approved_at <= CAST(:as_of AS timestamptz))
       AND coalesce((SELECT q.outcome <> 'fail' AND q.valid_until >= CAST(:as_of_date AS date) FROM eng.qualification q
                       WHERE q.asset_id = a.id AND q.stage IN ('pq', 'requalification') AND q.status = 'approved'
                         AND q.approved_at <= CAST(:as_of AS timestamptz) ORDER BY q.executed_on DESC LIMIT 1), false) AS in_num,
       true AS in_den, NULL::numeric AS amount
  FROM eng.asset a WHERE a.gmp_critical AND a.status = 'active'

-- Breakdowns of GMP-critical equipment overlapping the month, hours inside the month (open ones to the month end).
-- Used by KPI-17, 25, 37, 38, 39 and 40.
-- name: kpi_breakdown_hours
SELECT w.id AS rid, w.number AS ref, 'work_orders' AS kind, a.department_id AS dept, w.failed_at >= CAST(:start AS timestamptz) AS in_num, true AS in_den,
       round(extract(epoch FROM least(coalesce(w.verified_at, CAST(:end AS timestamptz)), CAST(:end AS timestamptz))
                               - greatest(w.failed_at, CAST(:start AS timestamptz))) / 3600, 2) AS amount
  FROM eng.work_order w JOIN eng.asset a ON a.id = w.asset_id
 WHERE w.kind = 'breakdown' AND w.status <> 'cancelled' AND a.gmp_critical
   AND w.failed_at < CAST(:end AS timestamptz) AND coalesce(w.verified_at, 'infinity') > CAST(:start AS timestamptz)

-- name: kpi_critical_assets
SELECT count(*) FROM eng.asset a WHERE a.gmp_critical AND a.status = 'active'
   AND (CAST(:department_id AS uuid) IS NULL OR a.department_id = CAST(:department_id AS uuid))

-- KPI-18 PM compliance (position now)
-- name: kpi_18
SELECT p.id AS rid, a.number || ': ' || p.task AS ref, 'assets' AS kind, a.department_id AS dept, p.next_due >= current_date AS in_num, true AS in_den,
       NULL::numeric AS amount
  FROM eng.pm_plan p JOIN eng.asset a ON a.id = p.asset_id WHERE p.active AND a.status = 'active'

-- KPI-19 On-time deviation closure
-- name: kpi_19
SELECT d.id AS rid, d.number AS ref, 'deviations' AS kind, d.department_id AS dept, d.closed_at <= d.reported_at + interval '30 days' AS in_num, true AS in_den,
       NULL::numeric AS amount
  FROM quality.deviation d
 WHERE d.status = 'closed' AND d.closed_at >= CAST(:start AS timestamptz) AND d.closed_at < CAST(:end AS timestamptz)

-- KPI-20 CAPA effectiveness rate
-- name: kpi_20
SELECT c.id AS rid, c.number AS ref, 'capas' AS kind, c.status = 'effective' AS in_num, true AS in_den, NULL::numeric AS amount
  FROM quality.capa c
 WHERE c.status <> 'cancelled' AND c.effectiveness_due >= CAST(:start_date AS date) AND c.effectiveness_due < CAST(:end_date AS date)

-- KPI-21 Batch rejection rate
-- name: kpi_21
SELECT b.id AS rid, b.number AS ref, 'batches' AS kind, b.status = 'rejected' AS in_num, true AS in_den, NULL::numeric AS amount
  FROM prod.batch b
 WHERE b.status IN ('released', 'rejected') AND b.released_at >= CAST(:start AS timestamptz) AND b.released_at < CAST(:end AS timestamptz)

-- KPI-22 Unplanned downtime, and KPI-33 MTTR: breakdowns ended in the month, hours from failure to return to service
-- name: kpi_22
SELECT w.id AS rid, w.number AS ref, 'work_orders' AS kind, a.department_id AS dept, true AS in_num, true AS in_den,
       round(extract(epoch FROM w.verified_at - w.failed_at) / 3600, 2) AS amount
  FROM eng.work_order w JOIN eng.asset a ON a.id = w.asset_id
 WHERE w.kind = 'breakdown' AND w.status = 'verified' AND w.verified_at >= CAST(:start AS timestamptz) AND w.verified_at < CAST(:end AS timestamptz)

-- KPI-23 OOT frequency
-- name: kpi_23
SELECT o.id AS rid, o.number AS ref, 'oot' AS kind, true AS in_num, true AS in_den, NULL::numeric AS amount
  FROM lab.oot o WHERE o.opened_at >= CAST(:start AS timestamptz) AND o.opened_at < CAST(:end AS timestamptz)

-- KPI-24 Operational asset percentage (position now)
-- name: kpi_24
SELECT a.id AS rid, a.number AS ref, 'assets' AS kind, a.department_id AS dept,
       a.status = 'active' AND NOT EXISTS (SELECT 1 FROM eng.work_order w WHERE w.asset_id = a.id AND w.kind = 'breakdown'
                                            AND w.status IN ('open', 'in_progress', 'done')) AS in_num,
       true AS in_den, NULL::numeric AS amount
  FROM eng.asset a WHERE a.status <> 'retired' AND a.kind IN ('equipment', 'instrument', 'utility')

-- KPI-26 Equipment and environment alarms (alert and action readings)
-- name: kpi_26
SELECT p.id AS rid, p.code || ' ' || to_char(r.sampled_at, 'YYYY-MM-DD HH24:MI') AS ref, 'points' AS kind, true AS in_num, true AS in_den,
       r.value AS amount
  FROM eng.monitoring_result r JOIN eng.monitoring_point p ON p.id = r.point_id
 WHERE r.level <> 'within' AND r.sampled_at >= CAST(:start AS timestamptz) AND r.sampled_at < CAST(:end AS timestamptz)

-- KPI-27 Qualification and requalification overdue (position now)
-- name: kpi_27
SELECT a.id AS rid, a.number AS ref, 'assets' AS kind, a.department_id AS dept, true AS in_num, true AS in_den, NULL::numeric AS amount
  FROM eng.asset a WHERE a.gmp_critical AND a.status = 'active' AND eng.qualification_state(a.id) IN ('expired', 'not_qualified')

-- KPI-29 Repeat failure rate (90 days) and KPI-36 repeat maintenance rate (30 days)
-- name: kpi_repeat_failures
SELECT w.id AS rid, w.number AS ref, 'work_orders' AS kind,
       EXISTS (SELECT 1 FROM eng.work_order e WHERE e.id <> w.id AND e.asset_id = w.asset_id AND e.kind = 'breakdown'
                 AND lower(btrim(e.failure_cause)) = lower(btrim(w.failure_cause)) AND e.failed_at < w.failed_at
                 AND e.failed_at >= w.failed_at - make_interval(days => CAST(:days AS integer))) AS in_num,
       true AS in_den, NULL::numeric AS amount
  FROM eng.work_order w
 WHERE w.kind = 'breakdown' AND w.failure_cause IS NOT NULL AND w.failed_at >= CAST(:start AS timestamptz) AND w.failed_at < CAST(:end AS timestamptz)

-- KPI-30 Utility and environmental excursions at action level
-- name: kpi_30
SELECT p.id AS rid, p.code || ' ' || to_char(r.sampled_at, 'YYYY-MM-DD HH24:MI') AS ref, 'points' AS kind, true AS in_num, true AS in_den,
       r.value AS amount
  FROM eng.monitoring_result r JOIN eng.monitoring_point p ON p.id = r.point_id
 WHERE r.level = 'action' AND r.sampled_at >= CAST(:start AS timestamptz) AND r.sampled_at < CAST(:end AS timestamptz)

-- KPI-31 Work-order completion rate
-- name: kpi_31
SELECT w.id AS rid, w.number AS ref, 'work_orders' AS kind, w.completed_at IS NOT NULL AND w.completed_at < CAST(:end AS timestamptz) AS in_num,
       true AS in_den, NULL::numeric AS amount
  FROM eng.work_order w
 WHERE w.status <> 'cancelled' AND w.requested_at >= CAST(:start AS timestamptz) AND w.requested_at < CAST(:end AS timestamptz)

-- KPI-32 Maintenance backlog (month end)
-- name: kpi_32
SELECT w.id AS rid, w.number AS ref, 'work_orders' AS kind, true AS in_num, true AS in_den, NULL::numeric AS amount
  FROM eng.work_order w
 WHERE w.status <> 'cancelled' AND w.requested_at < CAST(:as_of AS timestamptz)
   AND (w.completed_at IS NULL OR w.completed_at >= CAST(:as_of AS timestamptz))

-- KPI-34 Emergency maintenance ratio
-- name: kpi_34
SELECT w.id AS rid, w.number AS ref, 'work_orders' AS kind, w.priority = 'urgent' AS in_num, true AS in_den, NULL::numeric AS amount
  FROM eng.work_order w WHERE w.requested_at >= CAST(:start AS timestamptz) AND w.requested_at < CAST(:end AS timestamptz)

-- KPI-42 Overdue critical quality actions (month end)
-- name: kpi_42
SELECT c.id AS rid, c.number AS ref, 'capas' AS kind, true AS in_num, true AS in_den, NULL::numeric AS amount
  FROM quality.capa c JOIN quality.deviation d ON d.id = c.deviation_id
 WHERE d.classification IN ('critical', 'major') AND c.status <> 'cancelled' AND c.due_date < CAST(:as_of_date AS date)
   AND (c.implemented_at IS NULL OR c.implemented_at >= CAST(:as_of AS timestamptz)) AND c.created_at < CAST(:as_of AS timestamptz)
UNION ALL
SELECT au.id, au.number || ' finding ' || f.seq, 'audits', true, true, NULL
  FROM quality.audit_finding f JOIN quality.audit au ON au.id = f.audit_id
 WHERE f.classification IN ('critical', 'major') AND f.due_date < CAST(:as_of_date AS date)
   AND (f.closed_at IS NULL OR f.closed_at >= CAST(:as_of AS timestamptz))
UNION ALL
SELECT c.id, c.number || ' effectiveness check', 'capas', true, true, NULL
  FROM quality.capa c
 WHERE c.status NOT IN ('cancelled') AND c.effectiveness_due < CAST(:as_of_date AS date)
   AND (c.verified_at IS NULL OR c.verified_at >= CAST(:as_of AS timestamptz)) AND c.created_at < CAST(:as_of AS timestamptz)

-- KPI-43 Batch yield (released batches, yield as a share of the planned quantity)
-- name: kpi_43
SELECT b.id AS rid, b.number AS ref, 'batches' AS kind, true AS in_num, true AS in_den, round(100 * b.yield_qty / b.planned_qty, 2) AS amount
  FROM prod.batch b
 WHERE b.status = 'released' AND b.yield_qty IS NOT NULL AND b.released_at >= CAST(:start AS timestamptz) AND b.released_at < CAST(:end AS timestamptz)

-- KPI-44 Right-first-time rate
-- name: kpi_44
SELECT b.id AS rid, b.number AS ref, 'batches' AS kind,
       cardinality(b.deviations) = 0 AND NOT EXISTS (SELECT 1 FROM prod.batch_step s WHERE s.batch_id = b.id AND s.deviation_ref IS NOT NULL) AS in_num,
       true AS in_den, NULL::numeric AS amount
  FROM prod.batch b
 WHERE b.status = 'released' AND b.released_at >= CAST(:start AS timestamptz) AND b.released_at < CAST(:end AS timestamptz)

-- KPI-45 Batch cycle time (hours from the batch record's issue to completion)
-- name: kpi_45
SELECT b.id AS rid, b.number AS ref, 'batches' AS kind, true AS in_num, true AS in_den,
       round(extract(epoch FROM b.completed_at - b.created_at) / 3600, 2) AS amount
  FROM prod.batch b WHERE b.completed_at >= CAST(:start AS timestamptz) AND b.completed_at < CAST(:end AS timestamptz)

-- KPI-46 Process deviation frequency
-- name: kpi_46
SELECT d.id AS rid, d.number AS ref, 'deviations' AS kind, d.department_id AS dept, true AS in_num, true AS in_den, NULL::numeric AS amount
  FROM quality.deviation d
 WHERE d.status <> 'cancelled' AND cardinality(d.batches) > 0 AND d.reported_at >= CAST(:start AS timestamptz) AND d.reported_at < CAST(:end AS timestamptz)

-- KPI-48 Laboratory turnaround and KPI-49 on-time testing (samples approved in the month)
-- name: kpi_48
SELECT s.id AS rid, s.number AS ref, 'samples' AS kind, s.reviewed_at <= s.sampled_at + interval '7 days' AS in_num, true AS in_den,
       round(extract(epoch FROM s.reviewed_at - s.sampled_at) / 86400, 2) AS amount
  FROM lab.sample s WHERE s.status = 'approved' AND s.reviewed_at >= CAST(:start AS timestamptz) AND s.reviewed_at < CAST(:end AS timestamptz)

-- KPI-50 OOS frequency
-- name: kpi_50
SELECT o.id AS rid, o.number AS ref, 'oos' AS kind, true AS in_num, true AS in_den, NULL::numeric AS amount
  FROM lab.oos o WHERE o.opened_at >= CAST(:start AS timestamptz) AND o.opened_at < CAST(:end AS timestamptz)

-- KPI-51 Repeat-test rate
-- name: kpi_51
SELECT s.id AS rid, s.number || ' ' || r.test_key AS ref, 'samples' AS kind,
       EXISTS (SELECT 1 FROM lab.result x WHERE x.sample_id = r.sample_id AND x.test_key = r.test_key AND x.status = 'invalidated'
                 AND x.entered_at < r.entered_at) AS in_num,
       true AS in_den, NULL::numeric AS amount
  FROM lab.result r JOIN lab.sample s ON s.id = r.sample_id
 WHERE r.entered_at >= CAST(:start AS timestamptz) AND r.entered_at < CAST(:end AS timestamptz) AND r.status = 'valid'

-- KPI-52 Instrument availability (position now)
-- name: kpi_52
SELECT a.id AS rid, a.number AS ref, 'assets' AS kind, a.department_id AS dept, eng.fit_for_use(a.id) AS in_num, true AS in_den, NULL::numeric AS amount
  FROM eng.asset a WHERE a.kind = 'instrument' AND a.status <> 'retired'

-- KPI-54 Open validation deviations (month end): deviations named by calibrations and qualifications
-- name: kpi_54
SELECT d.id AS rid, d.number AS ref, 'deviations' AS kind, true AS in_num, true AS in_den, NULL::numeric AS amount
  FROM quality.deviation d
 WHERE d.reported_at < CAST(:as_of AS timestamptz) AND (d.closed_at IS NULL OR d.closed_at >= CAST(:as_of AS timestamptz)) AND d.status <> 'cancelled'
   AND (EXISTS (SELECT 1 FROM eng.calibration c WHERE upper(c.deviation_ref) = d.number)
        OR EXISTS (SELECT 1 FROM eng.qualification q WHERE d.number = ANY (q.deviations)))

-- KPI-55 Change-control assessment compliance
-- name: kpi_55
SELECT c.id AS rid, c.number AS ref, 'changes' AS kind, c.department_id AS dept, c.assessed_at IS NOT NULL AND c.assessed_at <= c.approved_at AS in_num, true AS in_den,
       NULL::numeric AS amount
  FROM quality.change_request c WHERE c.approved_at >= CAST(:start AS timestamptz) AND c.approved_at < CAST(:end AS timestamptz)

-- KPI-56 Stock accuracy
-- name: kpi_56
SELECT l.id AS rid, l.number || ' count' AS ref, 'lots' AS kind,
       abs(c.counted_qty - c.system_qty) <= 0.005 * greatest(c.system_qty, 0) AS in_num, true AS in_den, NULL::numeric AS amount
  FROM stock.stock_count c JOIN stock.lot l ON l.id = c.lot_id
 WHERE c.counted_at >= CAST(:start AS timestamptz) AND c.counted_at < CAST(:end AS timestamptz)

-- KPI-57 Stock near expiry (month end): released lots with stock that expire within 90 days
-- name: kpi_57
SELECT l.id AS rid, l.number AS ref, 'lots' AS kind, true AS in_num, true AS in_den,
       (SELECT coalesce(sum(m.quantity), 0) FROM stock.movement m WHERE m.lot_id = l.id AND m.at < CAST(:as_of AS timestamptz)) AS amount
  FROM stock.lot l
 WHERE l.status = 'released' AND l.expiry_date >= CAST(:as_of_date AS date) AND l.expiry_date < CAST(:as_of_date AS date) + 90
   AND (SELECT coalesce(sum(m.quantity), 0) FROM stock.movement m WHERE m.lot_id = l.id AND m.at < CAST(:as_of AS timestamptz)) > 0

-- KPI-58 Receipt-to-release lead time (days from receipt to the QA decision)
-- name: kpi_58
SELECT l.id AS rid, l.number AS ref, 'lots' AS kind, true AS in_num, true AS in_den,
       round(extract(epoch FROM l.decided_at - l.received_at) / 86400, 2) AS amount
  FROM stock.lot l WHERE l.decided_at >= CAST(:start AS timestamptz) AND l.decided_at < CAST(:end AS timestamptz)

-- KPI-59 On-time, in-full delivery (shipped within 3 days of the order, fully picked)
-- name: kpi_59
SELECT d.id AS rid, d.number AS ref, 'dispatches' AS kind,
       d.shipped_at <= d.created_at + interval '3 days'
         AND (SELECT coalesce(sum(x.quantity), 0) FROM stock.dispatch_line x WHERE x.dispatch_id = d.id) = d.quantity AS in_num,
       true AS in_den, NULL::numeric AS amount
  FROM stock.dispatch d WHERE d.status = 'shipped' AND d.shipped_at >= CAST(:start AS timestamptz) AND d.shipped_at < CAST(:end AS timestamptz)

-- KPI-60 Customer returns rate: returns received ÷ orders shipped in the month
-- name: kpi_60
SELECT r.id AS rid, r.number AS ref, 'returns' AS kind, true AS in_num, false AS in_den, NULL::numeric AS amount
  FROM quality.product_return r WHERE r.received_at >= CAST(:start AS timestamptz) AND r.received_at < CAST(:end AS timestamptz)
UNION ALL
SELECT d.id, d.number, 'dispatches', false, true, NULL
  FROM stock.dispatch d WHERE d.status = 'shipped' AND d.shipped_at >= CAST(:start AS timestamptz) AND d.shipped_at < CAST(:end AS timestamptz)

-- ---- targets and saved month-end values ------------------------------------------------------------------

-- name: kpi_targets
SELECT DISTINCT ON (kpi_id) kpi_id, kind, value, reason, set_at, u.full_name AS set_by_name
  FROM analytics.kpi_target t JOIN core.app_user u ON u.id = t.set_by
 ORDER BY kpi_id, set_at DESC

-- name: kpi_target_history
SELECT t.id, t.kind, t.value, t.reason, t.set_at, u.full_name AS set_by_name
  FROM analytics.kpi_target t JOIN core.app_user u ON u.id = t.set_by WHERE t.kpi_id = :kpi_id ORDER BY t.set_at DESC

-- name: set_kpi_target
INSERT INTO analytics.kpi_target (id, kpi_id, kind, value, reason, set_by, signature_id)
VALUES (:id, :kpi_id, :kind, :value, :reason, :user_id, :signature_id)
RETURNING id

-- name: kpi_snapshots
SELECT kpi_id, month, value, numerator, denominator, state_note, records, saved_at FROM analytics.kpi_snapshot
 WHERE kpi_id = :kpi_id AND month >= :since ORDER BY month

-- name: kpi_snapshot_exists
SELECT EXISTS (SELECT 1 FROM analytics.kpi_snapshot WHERE kpi_id = :kpi_id AND month = :month)

-- name: save_kpi_snapshot
INSERT INTO analytics.kpi_snapshot (kpi_id, month, value, numerator, denominator, state_note, records, saved_by)
VALUES (:kpi_id, :month, :value, :numerator, :denominator, :state_note, CAST(:records AS jsonb), :saved_by)
ON CONFLICT (tenant_id, kpi_id, month) DO NOTHING
RETURNING id

-- ---- governance KPIs (0022) --------------------------------------------------------------------------------

-- KPI-02 Validated systems with a current periodic review (position now)
-- name: kpi_02
SELECT s.id AS rid, s.code AS ref, 'systems' AS kind, gov.next_review(s.id) >= current_date AS in_num, true AS in_den, NULL::numeric AS amount
  FROM gov.system s WHERE s.status = 'active' AND s.validated_on IS NOT NULL

-- KPI-10 Audit trail reviews on schedule
-- name: kpi_10
SELECT s.id AS rid, s.code || ' ' || to_char(r.period_from, 'YYYY-MM-DD') || ' to ' || to_char(r.period_to, 'YYYY-MM-DD') AS ref, 'systems' AS kind,
       r.done_on IS NOT NULL AND r.done_on <= r.due_date AS in_num, true AS in_den, NULL::numeric AS amount
  FROM gov.at_review r JOIN gov.system s ON s.id = r.system_id
 WHERE r.due_date >= CAST(:start_date AS date) AND r.due_date < CAST(:end_date AS date)

-- KPI-11 ALCOA+ assessments current (position now)
-- name: kpi_11
SELECT s.id AS rid, s.code AS ref, 'systems' AS kind,
       EXISTS (SELECT 1 FROM gov.alcoa_assessment a WHERE a.system_id = s.id AND a.status = 'approved' AND a.next_due >= current_date) AS in_num,
       true AS in_den, NULL::numeric AS amount
  FROM gov.system s WHERE s.status = 'active' AND s.gxp

-- KPI-53 Validation completion (position now)
-- name: kpi_53
SELECT v.id AS rid, v.code AS ref, 'vmp' AS kind,
       v.status = 'validated' AND (v.revalidation_months IS NULL OR v.validated_on + make_interval(months => v.revalidation_months) >= current_date) AS in_num,
       true AS in_den, NULL::numeric AS amount
  FROM gov.vmp_item v WHERE v.status <> 'withdrawn'

-- KPI-61 Models within their acceptance criteria (position now)
-- name: kpi_61
SELECT m.id AS rid, m.code || ' v' || m.version AS ref, 'models' AS kind,
       m.validated_on IS NOT NULL AND coalesce((SELECT x.within FROM gov.ai_monitoring x WHERE x.model_id = m.id AND x.recorded_at >= now() - interval '45 days'
                                                ORDER BY x.period DESC LIMIT 1), false) AS in_num,
       true AS in_den, NULL::numeric AS amount
  FROM gov.ai_model m WHERE m.status = 'in_use'

-- KPI-62 Model drift alerts
-- name: kpi_62
SELECT m.id AS rid, m.code || ' v' || m.version || ' ' || to_char(x.period, 'Mon YYYY') AS ref, 'models' AS kind, true AS in_num, true AS in_den,
       x.value AS amount
  FROM gov.ai_monitoring x JOIN gov.ai_model m ON m.id = x.model_id
 WHERE NOT x.within AND x.recorded_at >= CAST(:start AS timestamptz) AND x.recorded_at < CAST(:end AS timestamptz)

-- KPI-63 Page-reader outputs changed by people: paper entries whose saved values differ from what the reader proposed
-- name: kpi_63
SELECT e.id AS rid, l.number || ' entry ' || e.seq_no AS ref, 'logbooks' AS kind,
       EXISTS (SELECT 1 FROM jsonb_each(pl.proposed) p WHERE e.values -> p.key IS DISTINCT FROM p.value) AS in_num, true AS in_den,
       NULL::numeric AS amount
  FROM logbook.entry e JOIN logbook.paper_line pl ON pl.page_id = e.paper_page_id AND pl.line_no = e.paper_line
  JOIN logbook.logbook l ON l.id = e.logbook_id
 WHERE e.source = 'paper' AND e.corrects_id IS NULL AND e.entered_at >= CAST(:start AS timestamptz) AND e.entered_at < CAST(:end AS timestamptz)
