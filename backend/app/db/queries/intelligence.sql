-- Intelligence, analysis, forecast and data quality screens (app/services/intelligence.py, analysis.py and
-- data_trust.py; tables in db/sql/0032). Queries named ex_ or na_ are read as the reporting role, like the
-- dashboards. A check named na_dq_ lists records that weaken a figure: rid, ref, kind, detail.

-- name: ex_target_changes
SELECT kpi_id, kind, value, set_at FROM analytics.kpi_target ORDER BY kpi_id, set_at

-- name: ex_governance_now
SELECT DISTINCT ON (g.kpi_id) g.kpi_id, g.version_no, g.purpose, g.owner_id, o.full_name AS owner_name, g.department_id, d.name AS department_name,
       g.warning_value, g.critical_value, g.definition_hash, g.reason, g.effective_from, a.full_name AS approved_by_name
  FROM analytics.kpi_governance g JOIN core.app_user o ON o.id = g.owner_id JOIN core.app_user a ON a.id = g.approved_by
  LEFT JOIN core.department d ON d.id = g.department_id
 ORDER BY g.kpi_id, g.version_no DESC

-- name: ex_governance_history
SELECT g.id, g.version_no, g.purpose, o.full_name AS owner_name, d.name AS department_name, g.warning_value, g.critical_value, g.definition_hash,
       g.reason, g.effective_from, a.full_name AS approved_by_name
  FROM analytics.kpi_governance g JOIN core.app_user o ON o.id = g.owner_id JOIN core.app_user a ON a.id = g.approved_by
  LEFT JOIN core.department d ON d.id = g.department_id
 WHERE g.kpi_id = :kpi_id ORDER BY g.version_no DESC

-- name: agree_kpi_definition
INSERT INTO analytics.kpi_governance (id, kpi_id, version_no, purpose, owner_id, department_id, warning_value, critical_value, definition_hash,
                                      reason, approved_by, signature_id)
VALUES (:id, :kpi_id, 1, :purpose, :owner_id, :department_id, :warning_value, :critical_value, :definition_hash, :reason, :user_id, :signature_id)
RETURNING id, version_no

-- name: ex_active_people
SELECT id, full_name, job_title FROM core.app_user WHERE status = 'active' ORDER BY full_name

-- name: ex_data_sources
SELECT DISTINCT ON (s.source) s.source, s.version_no, s.owner_id, o.full_name AS owner_name, s.max_age_days, s.note, s.reason, s.effective_from,
       b.full_name AS set_by_name
  FROM analytics.data_source s JOIN core.app_user o ON o.id = s.owner_id JOIN core.app_user b ON b.id = s.set_by
 ORDER BY s.source, s.version_no DESC

-- name: record_data_source
INSERT INTO analytics.data_source (source, version_no, owner_id, max_age_days, note, reason, set_by)
VALUES (:source, 1, :owner_id, :max_age_days, :note, :reason, :user_id) RETURNING id, version_no

-- name: ex_last_changes
SELECT table_name, changed_at FROM analytics.last_changes(CAST(:tables AS text[]))

-- name: ex_saved_views
SELECT id, kind, target, label, created_at FROM analytics.saved_view WHERE user_id = CAST(:user_id AS uuid) AND active ORDER BY created_at

-- name: save_view
INSERT INTO analytics.saved_view (user_id, kind, target, label) VALUES (:user_id, :kind, :target, :label)
ON CONFLICT (tenant_id, user_id, kind, target) DO UPDATE SET active = true, label = excluded.label RETURNING id

-- name: drop_view
UPDATE analytics.saved_view SET active = false WHERE id = CAST(:id AS uuid) AND user_id = CAST(:user_id AS uuid) RETURNING id

-- name: ex_saved_months
SELECT kpi_id, to_char(month, 'YYYY-MM') AS month FROM analytics.kpi_snapshot WHERE month >= CAST(:start_date AS date)

-- name: ex_management_actions
SELECT c.id AS rid, c.number AS ref, 'capas' AS kind, c.action AS detail, c.status, c.due_date, o.full_name AS owner_name,
       c.status = 'open' AND c.due_date < current_date AS overdue
  FROM quality.capa c JOIN core.app_user o ON o.id = c.owner_id
 WHERE c.source = 'management_review' AND c.status <> 'cancelled' ORDER BY c.status <> 'open', c.due_date LIMIT 50

-- ---- series for the analysis screen --------------------------------------------------------------------------

-- name: ex_test_points
SELECT s.source_ref AS label, r.value, r.entered_at AS at, s.id AS rid, 'samples' AS kind
  FROM lab.result r JOIN lab.sample s ON s.id = r.sample_id JOIN lab.spec sp ON sp.id = s.spec_id
 WHERE sp.code = :code AND r.test_key = :test_key AND r.status = 'valid' AND s.source_kind = 'batch' AND r.value IS NOT NULL
   AND r.entered_at >= CAST(:since AS timestamptz) AND r.entered_at < CAST(:end AS timestamptz)
 ORDER BY r.entered_at LIMIT 1000

-- name: ex_yield_points
SELECT b.number AS label, round(100 * b.yield_qty / b.planned_qty, 2) AS value, b.released_at AS at, b.id AS rid, 'batches' AS kind
  FROM prod.batch b JOIN prod.mbr m ON m.id = b.mbr_id
 WHERE m.product = :product AND b.status IN ('released', 'rejected') AND b.yield_qty IS NOT NULL
   AND b.released_at >= CAST(:since AS timestamptz) AND b.released_at < CAST(:end AS timestamptz)
 ORDER BY b.released_at LIMIT 1000

-- name: ex_yield_products
SELECT m.product, count(*) AS n FROM prod.batch b JOIN prod.mbr m ON m.id = b.mbr_id
 WHERE b.status IN ('released', 'rejected') AND b.yield_qty IS NOT NULL GROUP BY 1 ORDER BY 1

-- name: ex_monitoring_options
SELECT p.id, p.code, p.name, p.area, p.unit, p.action_low, p.action_high, count(r.id) AS n
  FROM eng.monitoring_point p JOIN eng.monitoring_result r ON r.point_id = p.id GROUP BY p.id ORDER BY p.code

-- name: ex_monitoring_points
SELECT to_char(r.sampled_at AT TIME ZONE :tz, 'DD Mon YY') AS label, r.value, r.sampled_at AS at, p.id AS rid, 'points' AS kind
  FROM eng.monitoring_result r JOIN eng.monitoring_point p ON p.id = r.point_id
 WHERE p.code = :code AND r.sampled_at >= CAST(:since AS timestamptz) AND r.sampled_at < CAST(:end AS timestamptz)
 ORDER BY r.sampled_at DESC LIMIT 1000

-- ---- Pareto groups ---------------------------------------------------------------------------------------------

-- name: ex_group_deviation_category
SELECT d.category AS label, count(*) AS n FROM quality.deviation d
 WHERE d.status <> 'cancelled' AND d.reported_at >= CAST(:since AS timestamptz) AND d.reported_at < CAST(:end AS timestamptz)
   AND (CAST(:department_id AS uuid) IS NULL OR d.department_id = CAST(:department_id AS uuid)) GROUP BY 1

-- name: ex_group_root_cause
SELECT coalesce(replace(d.root_cause_category, '_', ' '), 'not decided yet') AS label, count(*) AS n FROM quality.deviation d
 WHERE d.status <> 'cancelled' AND d.reported_at >= CAST(:since AS timestamptz) AND d.reported_at < CAST(:end AS timestamptz)
   AND (CAST(:department_id AS uuid) IS NULL OR d.department_id = CAST(:department_id AS uuid)) GROUP BY 1

-- name: ex_group_deviation_department
SELECT coalesce(p.name, 'no department') AS label, count(*) AS n FROM quality.deviation d LEFT JOIN core.department p ON p.id = d.department_id
 WHERE d.status <> 'cancelled' AND d.reported_at >= CAST(:since AS timestamptz) AND d.reported_at < CAST(:end AS timestamptz)
   AND (CAST(:department_id AS uuid) IS NULL OR d.department_id = CAST(:department_id AS uuid)) GROUP BY 1

-- name: ex_group_complaint_category
SELECT replace(c.category, '_', ' ') AS label, count(*) AS n FROM quality.complaint c
 WHERE c.received_at >= CAST(:since AS timestamptz) AND c.received_at < CAST(:end AS timestamptz) GROUP BY 1

-- name: ex_group_finding_class
SELECT f.classification AS label, count(*) AS n FROM quality.audit_finding f JOIN quality.audit a ON a.id = f.audit_id
 WHERE a.conducted_from >= CAST(:start_date AS date) AND a.conducted_from < CAST(:end_date AS date) GROUP BY 1

-- name: ex_group_change_type
SELECT replace(c.change_type, '_', ' ') AS label, count(*) AS n FROM quality.change_request c
 WHERE c.proposed_at >= CAST(:since AS timestamptz) AND c.proposed_at < CAST(:end AS timestamptz)
   AND (CAST(:department_id AS uuid) IS NULL OR c.department_id = CAST(:department_id AS uuid)) GROUP BY 1

-- name: ex_group_oos_test
SELECT coalesce((SELECT t ->> 'name' FROM lab.spec sp, jsonb_array_elements(sp.tests) t WHERE sp.id = s.spec_id AND t ->> 'key' = x.test_key LIMIT 1), x.test_key, 'test not named') AS label,
       count(*) AS n
  FROM lab.oos o JOIN lab.sample s ON s.id = o.sample_id
  LEFT JOIN LATERAL (SELECT r.test_key FROM lab.result r WHERE r.sample_id = s.id AND r.id = o.result_id) x ON true
 WHERE o.opened_at >= CAST(:since AS timestamptz) AND o.opened_at < CAST(:end AS timestamptz) GROUP BY 1

-- name: ex_group_breakdown_cause
SELECT coalesce(lower(btrim(w.failure_cause)), 'not coded') AS label, count(*) AS n FROM eng.work_order w JOIN eng.asset a ON a.id = w.asset_id
 WHERE w.kind = 'breakdown' AND w.status <> 'cancelled' AND w.failed_at >= CAST(:since AS timestamptz) AND w.failed_at < CAST(:end AS timestamptz)
   AND (CAST(:department_id AS uuid) IS NULL OR a.department_id = CAST(:department_id AS uuid)) GROUP BY 1

-- name: ex_group_breakdown_asset
SELECT a.number || ' ' || a.name AS label, count(*) AS n FROM eng.work_order w JOIN eng.asset a ON a.id = w.asset_id
 WHERE w.kind = 'breakdown' AND w.status <> 'cancelled' AND w.failed_at >= CAST(:since AS timestamptz) AND w.failed_at < CAST(:end AS timestamptz)
   AND (CAST(:department_id AS uuid) IS NULL OR a.department_id = CAST(:department_id AS uuid)) GROUP BY 1

-- ---- rates and recurrence ------------------------------------------------------------------------------------------

-- name: ex_failures_by_asset
SELECT a.id AS rid, a.number AS ref, 'assets' AS kind, a.name, a.gmp_critical, count(*) AS n, max(w.failed_at) AS last_at
  FROM eng.work_order w JOIN eng.asset a ON a.id = w.asset_id
 WHERE w.kind = 'breakdown' AND w.status <> 'cancelled' AND a.status = 'active'
   AND w.failed_at >= CAST(:since AS timestamptz) AND w.failed_at < CAST(:end AS timestamptz)
 GROUP BY a.id HAVING count(*) >= 2 ORDER BY 6 DESC, 2 LIMIT 20

-- name: ex_recurring_deviations
SELECT lower(btrim(d.location)) AS place, min(btrim(d.location)) AS location, d.category, count(*) AS n, max(d.reported_at) AS last_at,
       (array_agg(d.id ORDER BY d.reported_at DESC))[1] AS rid, (array_agg(d.number ORDER BY d.reported_at DESC))[1:10] AS numbers
  FROM quality.deviation d
 WHERE d.status <> 'cancelled' AND nullif(btrim(d.location), '') IS NOT NULL
   AND d.reported_at >= CAST(:since AS timestamptz) AND d.reported_at < CAST(:end AS timestamptz)
 GROUP BY 1, 3 HAVING count(*) >= 2 ORDER BY 4 DESC, 1, 3 LIMIT 20

-- name: ex_method_register
SELECT id, code, version, status, gmp_use, validated_on FROM gov.ai_model WHERE code = :code ORDER BY status = 'in_use' DESC, updated_at DESC LIMIT 1

-- ---- data quality -------------------------------------------------------------------------------------------------------

-- name: na_dq_deviation_department
SELECT d.id AS rid, d.number AS ref, 'deviations' AS kind, 'No department' AS detail, count(*) OVER () AS total
  FROM quality.deviation d WHERE d.department_id IS NULL AND d.status <> 'cancelled' AND d.reported_at >= CAST(:since AS timestamptz)
 ORDER BY d.reported_at DESC LIMIT 25

-- name: na_dq_deviation_place
SELECT d.id AS rid, d.number AS ref, 'deviations' AS kind, 'No place given, so a repeat cannot be recognised' AS detail, count(*) OVER () AS total
  FROM quality.deviation d WHERE nullif(btrim(d.location), '') IS NULL AND d.status <> 'cancelled' AND d.reported_at >= CAST(:since AS timestamptz)
 ORDER BY d.reported_at DESC LIMIT 25

-- name: na_dq_breakdown_cause
SELECT w.id AS rid, w.number AS ref, 'work_orders' AS kind, a.number || ': repaired without a failure cause' AS detail, count(*) OVER () AS total
  FROM eng.work_order w JOIN eng.asset a ON a.id = w.asset_id
 WHERE w.kind = 'breakdown' AND w.status IN ('done', 'verified') AND nullif(btrim(w.failure_cause), '') IS NULL AND w.failed_at >= CAST(:since AS timestamptz)
 ORDER BY w.failed_at DESC LIMIT 25

-- name: na_dq_breakdown_order
SELECT w.id AS rid, w.number AS ref, 'work_orders' AS kind, a.number || ': verified before it failed' AS detail, count(*) OVER () AS total
  FROM eng.work_order w JOIN eng.asset a ON a.id = w.asset_id
 WHERE w.kind = 'breakdown' AND w.verified_at < w.failed_at AND w.failed_at >= CAST(:since AS timestamptz) ORDER BY w.failed_at DESC LIMIT 25

-- name: na_dq_batch_yield
SELECT b.id AS rid, b.number AS ref, 'batches' AS kind, 'Decided without an actual yield' AS detail, count(*) OVER () AS total
  FROM prod.batch b WHERE b.status IN ('released', 'rejected') AND b.yield_qty IS NULL AND b.released_at >= CAST(:since AS timestamptz)
 ORDER BY b.released_at DESC LIMIT 25

-- name: na_dq_batch_deviation
SELECT b.id AS rid, b.number AS ref, 'batches' AS kind, 'Names ' || x.ref || ', which is not in the deviation register' AS detail, count(*) OVER () AS total
  FROM prod.batch b CROSS JOIN LATERAL unnest(b.deviations) AS x(ref)
 WHERE NOT EXISTS (SELECT 1 FROM quality.deviation d WHERE d.number = x.ref) AND b.created_at >= CAST(:since AS timestamptz) ORDER BY b.number LIMIT 25

-- name: na_dq_asset_department
SELECT a.id AS rid, a.number AS ref, 'assets' AS kind, 'GMP-critical, no department' AS detail, count(*) OVER () AS total
  FROM eng.asset a WHERE a.status = 'active' AND a.gmp_critical AND a.department_id IS NULL ORDER BY a.number LIMIT 25

-- name: na_dq_supplier_review
SELECT s.id AS rid, s.code AS ref, 'suppliers' AS kind, s.name || ': approved without a next review date' AS detail, count(*) OVER () AS total
  FROM quality.supplier s WHERE s.status IN ('approved', 'conditional') AND s.next_review IS NULL ORDER BY s.code LIMIT 25

-- name: na_dq_silent_points
SELECT p.id AS rid, p.code AS ref, 'points' AS kind, coalesce('Last reading ' || to_char(max(r.sampled_at) AT TIME ZONE :tz, 'DD Mon YYYY'), 'No reading yet')
       || ', due every ' || p.frequency_days || ' days' AS detail, count(*) OVER () AS total
  FROM eng.monitoring_point p LEFT JOIN eng.monitoring_result r ON r.point_id = p.id
 WHERE p.active GROUP BY p.id HAVING coalesce(max(r.sampled_at), '-infinity') < now() - make_interval(days => 2 * p.frequency_days) ORDER BY p.code LIMIT 25

-- name: na_dq_duplicate_orders
SELECT (array_agg(d.id ORDER BY d.created_at))[1] AS rid, string_agg(d.number, ', ' ORDER BY d.created_at) AS ref, 'dispatches' AS kind,
       'Same customer, order, product and quantity' AS detail, count(*) OVER () AS total
  FROM stock.dispatch d WHERE d.status <> 'cancelled' AND btrim(d.order_ref) <> '' AND d.created_at >= CAST(:since AS timestamptz)
 GROUP BY lower(btrim(d.customer)), lower(btrim(d.order_ref)), d.material_id, d.quantity HAVING count(*) > 1 ORDER BY 2 LIMIT 25

-- name: na_dq_rejected_rows
SELECT i.id AS rid, i.number AS ref, 'imports' AS kind, i.rows_rejected || ' of ' || i.rows_total || ' rows not taken from ' || i.file_name AS detail, count(*) OVER () AS total
  FROM gov.import_run i WHERE i.rows_rejected > 0 AND i.imported_at >= CAST(:since AS timestamptz) ORDER BY i.imported_at DESC LIMIT 25

-- ---- data operations ------------------------------------------------------------------------------------------------------

-- name: ex_import_runs
SELECT i.id, i.number, i.source, i.file_name, i.rows_total, i.rows_imported, i.rows_rejected, i.imported_at, u.full_name AS imported_by_name
  FROM gov.import_run i JOIN core.app_user u ON u.id = i.imported_by ORDER BY i.imported_at DESC LIMIT 20

-- name: ex_import_rejected
SELECT number, source, file_name, rejected FROM gov.import_run WHERE id = CAST(:record_id AS uuid)

-- name: recent_loads
SELECT r.id, r.number, r.kind, r.source_system, r.file_name, r.status, r.demo, jsonb_array_length(r.rows) AS rows_total,
       jsonb_array_length(r.rejected) AS rows_rejected, r.created_at, r.loaded_at
  FROM migration.run r ORDER BY r.created_at DESC LIMIT 20

-- name: outbox_state
SELECT o.channel, coalesce(w.name, o.channel) AS name, count(*) FILTER (WHERE o.status = 'pending') AS pending, count(*) FILTER (WHERE o.status = 'dead') AS dead,
       count(*) FILTER (WHERE o.status = 'sent' AND o.sent_at >= now() - interval '30 days') AS sent_30_days,
       max(o.sent_at) AS last_sent_at, min(o.created_at) FILTER (WHERE o.status = 'pending') AS oldest_pending_at
  FROM integration.outbox o LEFT JOIN integration.webhook w ON w.id = o.webhook_id GROUP BY 1, 2 ORDER BY 2

-- name: dead_messages
SELECT o.id, coalesce(w.name, o.channel) AS name, o.event, o.attempts, o.last_error, o.created_at
  FROM integration.outbox o LEFT JOIN integration.webhook w ON w.id = o.webhook_id WHERE o.status = 'dead' ORDER BY o.created_at DESC LIMIT 20

-- name: keys_state
SELECT name, prefix, expires_on, last_used_at, revoked_at IS NULL AND expires_on >= current_date AS usable, expires_on - current_date AS days_left
  FROM integration.api_key WHERE revoked_at IS NULL ORDER BY expires_on

-- name: ex_report_periods
SELECT r.id, r.code, r.number, r.revision, r.status, r.period_start, r.period_end, r.approved_at
  FROM analytics.report r WHERE r.status NOT IN ('withdrawn', 'superseded') ORDER BY r.period_start DESC, r.revision DESC

-- name: dispatch_already
SELECT d.number FROM stock.dispatch d WHERE d.status <> 'cancelled' AND lower(btrim(d.customer)) = lower(btrim(:customer))
   AND lower(btrim(d.order_ref)) = lower(btrim(:order_ref)) AND d.material_id = CAST(:material_id AS uuid) AND d.quantity = CAST(:quantity AS numeric)
 ORDER BY d.created_at LIMIT 1
