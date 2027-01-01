-- Home and the search box: counts of the records as they stand today, and records found by number or name.
-- Read only. Each count uses the same conditions as the list it opens, so the figure and the list agree.

-- name: overview_quality
SELECT dv.*, cp.*, cc.*, cm.*, au.*, fi.*, su.*, rc.*, rt.*
  FROM (SELECT count(*) FILTER (WHERE status IN ('reported', 'investigation', 'approval')) AS deviations_open,
               count(*) FILTER (WHERE status IN ('reported', 'investigation', 'approval') AND classification = 'critical') AS deviations_critical,
               count(*) FILTER (WHERE status IN ('reported', 'investigation', 'approval') AND due_date < current_date) AS deviations_overdue,
               count(*) FILTER (WHERE status = 'reported') AS deviations_to_classify,
               count(*) FILTER (WHERE status = 'approval') AS deviations_to_approve
          FROM quality.deviation) dv,
       (SELECT count(*) FILTER (WHERE status = 'open') AS capas_open,
               count(*) FILTER (WHERE status = 'open' AND due_date < current_date) AS capas_overdue,
               count(*) FILTER (WHERE status = 'implemented') AS capas_to_check,
               count(*) FILTER (WHERE status = 'implemented' AND effectiveness_due <= current_date) AS capas_check_due
          FROM quality.capa) cp,
       (SELECT count(*) FILTER (WHERE status NOT IN ('closed', 'rejected')) AS changes_open,
               count(*) FILTER (WHERE status = 'proposed') AS changes_to_assess,
               count(*) FILTER (WHERE status = 'approval') AS changes_to_decide
          FROM quality.change_request) cc,
       (SELECT count(*) FILTER (WHERE status <> 'closed') AS complaints_open,
               count(*) FILTER (WHERE status <> 'closed' AND due_date < current_date) AS complaints_overdue
          FROM quality.complaint) cm,
       (SELECT count(*) FILTER (WHERE status = 'planned' AND planned_on BETWEEN current_date AND current_date + 60) AS audits_upcoming,
               count(*) FILTER (WHERE status = 'planned' AND planned_on < current_date) AS audits_late
          FROM quality.audit) au,
       (SELECT count(*) FILTER (WHERE status <> 'closed') AS findings_open,
               count(*) FILTER (WHERE status <> 'closed' AND due_date < current_date) AS findings_overdue
          FROM quality.audit_finding) fi,
       (SELECT count(*) FILTER (WHERE status IN ('approved', 'conditional') AND next_review <= current_date + 30) AS suppliers_review_due
          FROM quality.supplier) su,
       (SELECT count(*) FILTER (WHERE status IN ('proposed', 'in_progress') AND NOT is_mock) AS recalls_open FROM quality.recall) rc,
       (SELECT count(*) FILTER (WHERE status = 'quarantine') AS returns_to_decide FROM quality.product_return) rt

-- name: overview_deviation_months
SELECT m.month, count(d.id) AS reported,
       count(d.id) FILTER (WHERE d.classification = 'minor') AS minor, count(d.id) FILTER (WHERE d.classification = 'major') AS major,
       count(d.id) FILTER (WHERE d.classification = 'critical') AS critical, count(d.id) FILTER (WHERE d.classification IS NULL) AS unclassified
  FROM (SELECT to_char(g, 'YYYY-MM') AS month
          FROM generate_series(date_trunc('month', now() AT TIME ZONE CAST(:tz AS text)) - interval '11 months',
                               date_trunc('month', now() AT TIME ZONE CAST(:tz AS text)), interval '1 month') g) m
  LEFT JOIN quality.deviation d ON d.status <> 'cancelled' AND to_char(d.reported_at AT TIME ZONE CAST(:tz AS text), 'YYYY-MM') = m.month
 GROUP BY m.month ORDER BY m.month

-- name: overview_capa_months
SELECT m.month,
       (SELECT count(*) FROM quality.capa c WHERE to_char(c.implemented_at AT TIME ZONE CAST(:tz AS text), 'YYYY-MM') = m.month) AS implemented,
       (SELECT count(*) FROM quality.capa c WHERE to_char(c.verified_at AT TIME ZONE CAST(:tz AS text), 'YYYY-MM') = m.month AND c.status = 'effective') AS effective,
       (SELECT count(*) FROM quality.capa c WHERE to_char(c.verified_at AT TIME ZONE CAST(:tz AS text), 'YYYY-MM') = m.month AND c.status = 'not_effective') AS not_effective
  FROM (SELECT to_char(g, 'YYYY-MM') AS month
          FROM generate_series(date_trunc('month', now() AT TIME ZONE CAST(:tz AS text)) - interval '11 months',
                               date_trunc('month', now() AT TIME ZONE CAST(:tz AS text)), interval '1 month') g) m
 ORDER BY m.month

-- name: overview_open_by_department
SELECT coalesce(dep.name, 'No department') AS label, count(*) AS n
  FROM quality.deviation d LEFT JOIN core.department dep ON dep.id = d.department_id
 WHERE d.status IN ('reported', 'investigation', 'approval')
 GROUP BY 1 ORDER BY n DESC, 1 LIMIT 8

-- name: overview_recurring
SELECT d.category, d.root_cause_category, count(*) AS n
  FROM quality.deviation d
 WHERE d.status <> 'cancelled' AND d.root_cause_category IS NOT NULL AND d.reported_at >= now() - interval '12 months'
 GROUP BY 1, 2 HAVING count(*) > 1 ORDER BY n DESC, 1, 2 LIMIT 5

-- name: overview_production
SELECT b.*, s.*, o.*, t.*, p.*
  FROM (SELECT count(*) FILTER (WHERE status = 'planned') AS batches_planned, count(*) FILTER (WHERE status = 'in_progress') AS batches_running,
               count(*) FILTER (WHERE status = 'completed') AS batches_to_release FROM prod.batch) b,
       (SELECT count(*) FILTER (WHERE status = 'testing') AS samples_testing, count(*) FILTER (WHERE status = 'review') AS samples_to_review FROM lab.sample) s,
       (SELECT count(*) FILTER (WHERE status <> 'closed') AS oos_open, count(*) FILTER (WHERE status = 'approval') AS oos_to_approve FROM lab.oos) o,
       (SELECT count(*) FILTER (WHERE status <> 'closed') AS oot_open FROM lab.oot) t,
       (SELECT count(*) FILTER (WHERE x.due_date < current_date) AS pulls_overdue
          FROM lab.stability_pull x JOIN lab.stability_study st ON st.id = x.study_id WHERE x.sample_id IS NULL AND st.status = 'active') p

-- name: overview_engineering
SELECT a.*, w.*, p.*, m.*
  FROM (SELECT count(*) AS assets_active, count(*) FILTER (WHERE NOT eng.fit_for_use(id)) AS assets_not_fit,
               count(*) FILTER (WHERE calibration_days IS NOT NULL AND coalesce(eng.calibration_due(id) < current_date, true)) AS calibrations_overdue
          FROM eng.asset WHERE status = 'active') a,
       (SELECT count(*) FILTER (WHERE status IN ('open', 'in_progress')) AS work_open, count(*) FILTER (WHERE status = 'done') AS work_to_verify,
               count(*) FILTER (WHERE status IN ('open', 'in_progress') AND kind = 'breakdown') AS breakdowns_open FROM eng.work_order) w,
       (SELECT count(*) AS maintenance_overdue FROM eng.pm_plan pl JOIN eng.asset s ON s.id = pl.asset_id
         WHERE pl.active AND s.status = 'active' AND pl.next_due < current_date) p,
       (SELECT count(*) AS excursions_open FROM eng.monitoring_result WHERE excursion IN ('open', 'assessed')) m

-- name: overview_training
SELECT count(*) AS assigned, count(*) FILTER (WHERE a.status = 'completed') AS done,
       count(*) FILTER (WHERE a.status = 'assigned' AND a.due_date < current_date) AS overdue,
       count(*) FILTER (WHERE a.status = 'assigned' AND a.due_date >= current_date) AS pending
  FROM training.assignment a JOIN docs.document_version v ON v.id = a.version_id JOIN core.app_user u ON u.id = a.user_id
 WHERE a.status <> 'cancelled' AND v.status = 'effective' AND u.status <> 'disabled'

-- name: overview_warehouse
SELECT count(*) FILTER (WHERE status = 'quarantine') AS lots_quarantine, count(*) FILTER (WHERE status = 'blocked') AS lots_blocked,
       count(*) FILTER (WHERE status = 'released' AND expiry_date < current_date AND stock.balance(id) > 0) AS lots_expired,
       (SELECT count(*) FROM stock.dispatch WHERE status = 'open') AS dispatches_open
  FROM stock.lot

-- name: find_quality_records
SELECT * FROM (
  (SELECT 'deviations' AS kind, d.id, d.number, d.title, d.status FROM quality.deviation d
    WHERE (CAST(:can_read AS boolean) OR d.reported_by = :user_id)
      AND (d.number ILIKE :words OR d.title ILIKE :words OR EXISTS (SELECT 1 FROM unnest(d.batches) b WHERE b ILIKE :words))
    ORDER BY d.reported_at DESC LIMIT 5)
  UNION ALL
  (SELECT 'capas', c.id, c.number, left(c.action, 120), c.status FROM quality.capa c
    WHERE (CAST(:can_read AS boolean) OR c.owner_id = :user_id) AND (c.number ILIKE :words OR c.action ILIKE :words)
    ORDER BY c.created_at DESC LIMIT 5)
  UNION ALL
  (SELECT 'changes', c.id, c.number, c.title, c.status FROM quality.change_request c
    WHERE CAST(:can_read AS boolean) AND (c.number ILIKE :words OR c.title ILIKE :words) ORDER BY c.proposed_at DESC LIMIT 5)
  UNION ALL
  (SELECT 'complaints', c.id, c.number, c.product || coalesce(' batch ' || c.batch, ''), c.status FROM quality.complaint c
    WHERE CAST(:can_read AS boolean) AND (c.number ILIKE :words OR c.product ILIKE :words OR c.batch ILIKE :words) ORDER BY c.received_at DESC LIMIT 5)
  UNION ALL
  (SELECT 'returns', r.id, r.number, r.product || ' batch ' || r.batch, r.status FROM quality.product_return r
    WHERE CAST(:can_read AS boolean) AND (r.number ILIKE :words OR r.product ILIKE :words OR r.batch ILIKE :words) ORDER BY r.received_at DESC LIMIT 5)
  UNION ALL
  (SELECT 'recalls', r.id, r.number, r.product, r.status FROM quality.recall r
    WHERE CAST(:can_read AS boolean) AND (r.number ILIKE :words OR r.product ILIKE :words) ORDER BY r.proposed_at DESC LIMIT 5)
  UNION ALL
  (SELECT 'audits', a.id, a.number, a.title, a.status FROM quality.audit a
    WHERE CAST(:can_read AS boolean) AND (a.number ILIKE :words OR a.title ILIKE :words) ORDER BY a.planned_on DESC LIMIT 5)
  UNION ALL
  (SELECT 'suppliers', s.id, s.code, s.name, s.status FROM quality.supplier s
    WHERE CAST(:can_read AS boolean) AND (s.code ILIKE :words OR s.name ILIKE :words OR s.materials ILIKE :words) ORDER BY s.name LIMIT 5)
) found

-- name: find_production_records
SELECT * FROM (
  (SELECT 'batches' AS kind, b.id, b.number, m.product AS title, b.status FROM prod.batch b JOIN prod.mbr m ON m.id = b.mbr_id
    WHERE b.number ILIKE :words OR m.product ILIKE :words ORDER BY b.number DESC LIMIT 5)
  UNION ALL
  (SELECT 'samples', sa.id, sa.number, sa.source_ref, sa.status FROM lab.sample sa
    WHERE sa.number ILIKE :words OR sa.source_ref ILIKE :words ORDER BY sa.sampled_at DESC LIMIT 5)
  UNION ALL
  (SELECT 'oos', o.id, o.number, sa.source_ref, o.status FROM lab.oos o JOIN lab.sample sa ON sa.id = o.sample_id
    WHERE o.number ILIKE :words OR sa.source_ref ILIKE :words ORDER BY o.opened_at DESC LIMIT 5)
  UNION ALL
  (SELECT 'oot', o.id, o.number, o.subject, o.status FROM lab.oot o
    WHERE o.number ILIKE :words OR o.subject ILIKE :words ORDER BY o.opened_at DESC LIMIT 5)
  UNION ALL
  (SELECT 'production_orders', po.id, po.number, po.product, po.status FROM prod.production_order po
    WHERE po.number ILIKE :words OR po.product ILIKE :words OR po.reference ILIKE :words ORDER BY po.number DESC LIMIT 5)
  UNION ALL
  (SELECT 'reagents', rg.id, rg.number, rg.name, rg.status FROM lab.reagent rg
    WHERE rg.number ILIKE :words OR rg.name ILIKE :words OR rg.source_lot ILIKE :words ORDER BY rg.number DESC LIMIT 5)
) found

-- name: find_warehouse_records
SELECT * FROM (
  (SELECT 'lots' AS kind, l.id, l.number, m.name AS title, l.status FROM stock.lot l JOIN stock.material m ON m.id = l.material_id
    WHERE l.number ILIKE :words OR l.supplier_lot ILIKE :words OR m.name ILIKE :words OR m.code ILIKE :words ORDER BY l.received_at DESC LIMIT 5)
  UNION ALL
  (SELECT 'materials', m.id, m.code, m.name, CASE WHEN m.active THEN 'active' ELSE 'inactive' END FROM stock.material m WHERE m.code ILIKE :words OR m.name ILIKE :words ORDER BY m.code LIMIT 3)
  UNION ALL
  (SELECT 'locations', l.id, l.code, l.name, CASE WHEN l.active THEN 'active' ELSE 'inactive' END FROM stock.location l WHERE l.code ILIKE :words OR l.name ILIKE :words ORDER BY l.code LIMIT 3)
  UNION ALL
  (SELECT 'dispatches', d.id, d.number, d.customer, d.status FROM stock.dispatch d WHERE d.number ILIKE :words OR d.customer ILIKE :words ORDER BY d.created_at DESC LIMIT 3)
  UNION ALL
  (SELECT 'receipts', g.id, g.number, g.supplier_name, g.status FROM stock.goods_receipt g WHERE g.number ILIKE :words OR g.supplier_name ILIKE :words OR g.delivery_note ILIKE :words
    ORDER BY g.received_at DESC LIMIT 3)
  UNION ALL
  (SELECT 'requisitions', r.id, r.number, r.purpose || coalesce(' for ' || r.batch_ref, ''), r.status FROM stock.requisition r WHERE r.number ILIKE :words OR r.batch_ref ILIKE :words
    ORDER BY r.requested_at DESC LIMIT 3)
  UNION ALL
  (SELECT 'purchase_orders', o.id, o.number, s.name, o.status FROM stock.purchase_order o JOIN quality.supplier s ON s.id = o.supplier_id
    WHERE o.number ILIKE :words OR s.name ILIKE :words ORDER BY o.created_at DESC LIMIT 3)
  UNION ALL
  (SELECT 'customers', c.id, c.number, c.name, c.status FROM stock.customer c WHERE c.number ILIKE :words OR c.name ILIKE :words ORDER BY c.name LIMIT 3)
  UNION ALL
  (SELECT 'orders', o.id, o.number, c.name, o.status FROM stock.sales_order o JOIN stock.customer c ON c.id = o.customer_id
    WHERE o.number ILIKE :words OR c.name ILIKE :words OR o.customer_ref ILIKE :words ORDER BY o.created_at DESC LIMIT 3)
) found

-- name: find_engineering_records
SELECT * FROM (
  (SELECT 'assets' AS kind, a.id, a.number, a.name AS title, a.status FROM eng.asset a
    WHERE a.number ILIKE :words OR a.name ILIKE :words ORDER BY a.number LIMIT 5)
  UNION ALL
  (SELECT 'work_orders', w.id, w.number, left(w.description, 120), w.status FROM eng.work_order w
    WHERE w.number ILIKE :words OR w.description ILIKE :words ORDER BY w.requested_at DESC LIMIT 5)
  UNION ALL
  (SELECT 'calibrations', c.id, c.number, a.number || ' ' || a.name, c.status FROM eng.calibration c JOIN eng.asset a ON a.id = c.asset_id
    WHERE c.number ILIKE :words OR c.certificate_ref ILIKE :words ORDER BY c.performed_on DESC LIMIT 3)
  UNION ALL
  (SELECT 'qualifications', q.id, q.number, a.number || ' ' || upper(q.stage), q.status FROM eng.qualification q JOIN eng.asset a ON a.id = q.asset_id
    WHERE q.number ILIKE :words OR q.protocol_ref ILIKE :words ORDER BY q.executed_on DESC LIMIT 3)
  UNION ALL
  (SELECT 'points', p.id, p.code, p.name, CASE WHEN p.active THEN 'active' ELSE 'inactive' END FROM eng.monitoring_point p WHERE p.code ILIKE :words OR p.name ILIKE :words ORDER BY p.code LIMIT 3)
  UNION ALL
  (SELECT 'areas', r.id, r.code, r.name, CASE WHEN r.active THEN 'active' ELSE 'inactive' END FROM eng.area r WHERE r.code ILIKE :words OR r.name ILIKE :words ORDER BY r.code LIMIT 3)
  UNION ALL
  (SELECT 'standards', s.id, s.number, s.name, s.status FROM eng.standard s WHERE s.number ILIKE :words OR s.name ILIKE :words ORDER BY s.number LIMIT 3)
  UNION ALL
  (SELECT 'impacts', i.id, i.number, a.number || ': ' || left(i.description, 100), i.status FROM eng.impact i JOIN eng.asset a ON a.id = i.asset_id
    WHERE i.number ILIKE :words ORDER BY i.raised_at DESC LIMIT 3)
  UNION ALL
  (SELECT 'permits', p.id, p.number, replace(p.kind, '_', ' '), p.status FROM eng.permit p WHERE p.number ILIKE :words ORDER BY p.requested_at DESC LIMIT 3)
) found
