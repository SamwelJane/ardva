-- Warehouse figures, reports and traceability. Read only; every figure is counted from the records as they stand.

-- name: supply_counts
SELECT (SELECT count(*) FROM stock.lot l WHERE l.status = 'quarantine' AND stock.balance(l.id) > 0) AS quarantine,
       (SELECT count(*) FROM stock.lot l WHERE l.status IN ('rejected', 'blocked') AND stock.balance(l.id) > 0) AS rejected,
       (SELECT count(*) FROM stock.lot l WHERE l.expiry_date < current_date AND stock.balance(l.id) > 0) AS expired,
       (SELECT count(*) FROM stock.lot l WHERE l.expiry_date BETWEEN current_date AND current_date + 90 AND stock.balance(l.id) > 0) AS expiring,
       (SELECT count(*) FROM stock.lot l WHERE l.retest_date < current_date + 30 AND l.status IN ('released', 'quarantine') AND stock.balance(l.id) > 0) AS retest,
       (SELECT count(*) FROM stock.goods_receipt WHERE status = 'received') AS to_inspect,
       (SELECT count(*) FROM stock.requisition WHERE status = 'requested') AS requisitions_waiting,
       (SELECT count(*) FROM stock.requisition WHERE status = 'approved') AS requisitions_open,
       (SELECT count(*) FROM stock.purchase_request WHERE status = 'requested') AS purchase_requests,
       (SELECT count(*) FROM stock.purchase_order WHERE status = 'submitted') AS purchase_waiting,
       (SELECT count(*) FROM stock.purchase_order WHERE status = 'approved') AS purchase_open,
       (SELECT count(*) FROM stock.purchase_order WHERE status = 'approved' AND expected_on < current_date) AS purchase_late,
       (SELECT count(*) FROM stock.sales_order WHERE status = 'submitted') AS sales_waiting,
       (SELECT count(*) FROM stock.sales_order WHERE status = 'approved') AS sales_open,
       (SELECT count(*) FROM stock.sales_order WHERE status = 'approved' AND requested_on < current_date) AS sales_late,
       (SELECT count(*) FROM stock.dispatch WHERE status = 'open') AS dispatches_open,
       (SELECT count(*) FROM stock.dispatch WHERE status = 'shipped' AND sales_line_id IS NOT NULL AND delivered_on IS NULL) AS in_transit,
       (SELECT count(DISTINCT lot_id) FROM stock.stock_count WHERE status = 'open') AS count_differences,
       (SELECT count(DISTINCT lot_id) FROM stock.movement WHERE needs_witness AND witnessed_at IS NULL) AS to_witness,
       (SELECT count(*) FROM stock.invoice WHERE status = 'issued') AS invoices_open,
       (SELECT count(*) FROM stock.invoice WHERE status = 'issued' AND due_on < current_date) AS invoices_late,
       (SELECT count(*) FROM stock.customer WHERE status = 'proposed') AS customers_waiting,
       (SELECT count(*) FROM stock.location l WHERE l.active AND (SELECT r.level FROM eng.monitoring_result r WHERE r.point_id = l.point_id ORDER BY r.sampled_at DESC LIMIT 1) = 'action') AS excursions

-- name: stock_months
SELECT to_char(g.m, 'YYYY-MM') AS month, count(v.id) FILTER (WHERE v.kind = 'receipt') AS receipts, count(v.id) FILTER (WHERE v.kind = 'issue') AS issues, count(v.id) FILTER (WHERE v.kind = 'dispatch') AS dispatches
  FROM generate_series(date_trunc('month', now() AT TIME ZONE :tz) - interval '11 months', date_trunc('month', now() AT TIME ZONE :tz), interval '1 month') AS g(m)
  LEFT JOIN stock.movement v ON date_trunc('month', v.at AT TIME ZONE :tz) = g.m GROUP BY g.m ORDER BY g.m

-- One row a material. Physical stock is split into parts that do not overlap: available, reserved, quarantine, rejected or blocked, expired or past retest.
-- name: stock_register
SELECT m.id, m.code, m.name, m.kind, m.unit, m.category, m.active, m.controlled, m.storage_class, coalesce(s.lots, 0) AS lots, coalesce(s.physical, 0) AS physical, coalesce(s.available, 0) AS available,
       coalesce(s.reserved, 0) AS reserved, coalesce(s.quarantine, 0) AS quarantine, coalesce(s.rejected, 0) AS rejected, coalesce(s.expired, 0) AS expired,
       coalesce(i.issued, 0) AS issued_30, s.next_expiry, s.stock_value, coalesce(s.unpriced, 0) AS unpriced, m.min_stock, m.reorder_level, m.max_stock,
       CASE WHEN NOT m.active THEN NULL WHEN coalesce(s.available, 0) < m.min_stock THEN 'below_minimum' WHEN coalesce(s.available, 0) <= m.reorder_level THEN 'reorder'
            WHEN coalesce(s.physical, 0) > m.max_stock THEN 'above_maximum' END AS level
  FROM stock.material m
  LEFT JOIN (SELECT p.material_id, count(*) FILTER (WHERE p.balance > 0) AS lots, sum(p.balance) AS physical, sum(p.available) AS available,
                    sum(p.balance - p.available) FILTER (WHERE p.usable) AS reserved,
                    sum(p.balance) FILTER (WHERE l.status = 'quarantine' AND l.expiry_date >= current_date) AS quarantine,
                    sum(p.balance) FILTER (WHERE l.status IN ('rejected', 'blocked')) AS rejected,
                    sum(p.balance) FILTER (WHERE NOT p.usable AND (l.status = 'released' OR l.status = 'quarantine' AND l.expiry_date < current_date)) AS expired,
                    min(l.expiry_date) FILTER (WHERE p.available > 0) AS next_expiry, sum(round(p.balance * l.unit_cost, 2)) AS stock_value,
                    count(*) FILTER (WHERE p.balance > 0 AND l.unit_cost IS NULL) AS unpriced
               FROM stock.position p JOIN stock.lot l ON l.id = p.lot_id GROUP BY p.material_id) s ON s.material_id = m.id
  LEFT JOIN (SELECT l.material_id, -sum(v.quantity) AS issued FROM stock.movement v JOIN stock.lot l ON l.id = v.lot_id
              WHERE v.kind IN ('issue', 'return', 'dispatch') AND v.at >= now() - interval '30 days' GROUP BY l.material_id) i ON i.material_id = m.id
 ORDER BY m.code

-- ---- reports: every one takes the period, and says in the service whether it is current, past or a forecast ----------------------
-- name: report_stock
SELECT l.number AS lot, m.code, m.name, l.status, l.location, l.expiry_date, l.retest_date, p.balance AS physical, p.reserved, p.available, m.unit, l.unit_cost,
       round(p.balance * l.unit_cost, 2) AS stock_value, l.id AS "_id", 'lots' AS "_kind"
  FROM stock.position p JOIN stock.lot l ON l.id = p.lot_id JOIN stock.material m ON m.id = l.material_id WHERE p.balance > 0 ORDER BY m.code, l.expiry_date

-- name: report_movements
SELECT v.at, v.kind, l.number AS lot, m.code, m.name, v.quantity, m.unit, v.reference, v.reason, u.full_name AS "by", w.full_name AS witness, l.id AS "_id", 'lots' AS "_kind"
  FROM stock.movement v JOIN stock.lot l ON l.id = v.lot_id JOIN stock.material m ON m.id = l.material_id JOIN core.app_user u ON u.id = v.by_id
  LEFT JOIN core.app_user w ON w.id = v.witness_id
 WHERE v.at >= CAST(:date_from AS date) AND v.at < CAST(:date_to AS date) + 1 ORDER BY v.at DESC LIMIT 20000

-- name: report_consumption
SELECT m.code, m.name, m.unit, -coalesce(sum(v.quantity) FILTER (WHERE v.kind = 'issue'), 0) AS issued, coalesce(sum(v.quantity) FILTER (WHERE v.kind = 'return'), 0) AS returned,
       -coalesce(sum(v.quantity) FILTER (WHERE v.kind = 'dispatch'), 0) AS dispatched, -coalesce(sum(v.quantity) FILTER (WHERE v.kind = 'destruction'), 0) AS destroyed,
       coalesce(sum(v.quantity) FILTER (WHERE v.kind = 'adjustment'), 0) AS adjusted, m.id AS "_id", 'materials' AS "_kind"
  FROM stock.movement v JOIN stock.lot l ON l.id = v.lot_id JOIN stock.material m ON m.id = l.material_id
 WHERE v.at >= CAST(:date_from AS date) AND v.at < CAST(:date_to AS date) + 1 AND v.kind NOT IN ('receipt', 'transfer') GROUP BY m.id ORDER BY m.code

-- name: report_expiry
SELECT l.number AS lot, m.code, m.name, l.status, l.location, l.expiry_date, l.expiry_date - current_date AS days_left, l.retest_date, p.balance AS physical, m.unit, l.id AS "_id", 'lots' AS "_kind"
  FROM stock.position p JOIN stock.lot l ON l.id = p.lot_id JOIN stock.material m ON m.id = l.material_id
 WHERE p.balance > 0 AND (l.expiry_date <= current_date + 180 OR l.retest_date <= current_date + 90) ORDER BY least(l.expiry_date, l.retest_date)

-- name: report_slow
SELECT l.number AS lot, m.code, m.name, l.status, l.location, p.balance AS physical, m.unit, x.last_out, current_date - coalesce(x.last_out, l.received_at)::date AS days_still,
       l.expiry_date, l.id AS "_id", 'lots' AS "_kind"
  FROM stock.position p JOIN stock.lot l ON l.id = p.lot_id JOIN stock.material m ON m.id = l.material_id
  LEFT JOIN LATERAL (SELECT max(v.at) AS last_out FROM stock.movement v WHERE v.lot_id = l.id AND v.kind IN ('issue', 'dispatch')) x ON true
 WHERE p.balance > 0 AND coalesce(x.last_out, l.received_at) < now() - interval '90 days' ORDER BY days_still DESC

-- name: report_counts
SELECT c.counted_at, l.number AS lot, m.code, m.name, c.system_qty, c.counted_qty, c.counted_qty - c.system_qty AS difference, m.unit, c.status, u.full_name AS counted_by, a.full_name AS resolved_by,
       c.reason, l.id AS "_id", 'lots' AS "_kind"
  FROM stock.stock_count c JOIN stock.lot l ON l.id = c.lot_id JOIN stock.material m ON m.id = l.material_id JOIN core.app_user u ON u.id = c.counted_by
  LEFT JOIN core.app_user a ON a.id = c.approved_by
 WHERE c.counted_at >= CAST(:date_from AS date) AND c.counted_at < CAST(:date_to AS date) + 1 ORDER BY c.counted_at DESC

-- On time: the first delivery on an order came no later than the day expected.
-- name: report_suppliers
SELECT s.code AS supplier, s.name, s.status, count(DISTINCT o.id) AS orders, count(DISTINCT o.id) FILTER (WHERE f.first_day IS NOT NULL) AS delivered,
       count(DISTINCT o.id) FILTER (WHERE f.first_day <= o.expected_on) AS on_time,
       (SELECT count(*) FROM stock.lot l WHERE l.supplier_id = s.id AND l.received_at >= CAST(:date_from AS date) AND l.received_at < CAST(:date_to AS date) + 1) AS lots,
       (SELECT count(*) FROM stock.lot l WHERE l.supplier_id = s.id AND l.status = 'rejected' AND l.received_at >= CAST(:date_from AS date) AND l.received_at < CAST(:date_to AS date) + 1) AS lots_rejected,
       (SELECT count(*) FROM stock.goods_receipt g WHERE g.supplier_id = s.id AND g.status = 'inspected' AND g.received_at >= CAST(:date_from AS date) AND g.received_at < CAST(:date_to AS date) + 1
           AND NOT (g.packaging_intact AND g.labels_match AND g.quantity_right AND g.certificate_received AND g.transport_right)) AS deliveries_not_in_order
  FROM quality.supplier s LEFT JOIN stock.purchase_order o ON o.supplier_id = s.id AND o.approved_at >= CAST(:date_from AS date) AND o.approved_at < CAST(:date_to AS date) + 1
  LEFT JOIN LATERAL (SELECT min(g.received_at)::date AS first_day FROM stock.goods_receipt g WHERE g.order_id = o.id) f ON true
 GROUP BY s.id HAVING count(o.id) > 0 OR EXISTS (SELECT 1 FROM stock.lot l WHERE l.supplier_id = s.id) ORDER BY s.name

-- name: report_purchases
SELECT o.number AS "order", s.name AS supplier, o.status, o.expected_on, m.code, m.name, x.quantity AS ordered, (SELECT coalesce(sum(l.received_qty), 0) FROM stock.lot l WHERE l.purchase_line_id = x.id) AS received,
       m.unit, x.unit_price, round(x.quantity * x.unit_price, 2) AS line_value, o.currency, o.id AS "_id", 'purchase_orders' AS "_kind"
  FROM stock.purchase_line x JOIN stock.purchase_order o ON o.id = x.order_id JOIN quality.supplier s ON s.id = o.supplier_id JOIN stock.material m ON m.id = x.material_id
 WHERE NOT x.withdrawn AND o.created_at >= CAST(:date_from AS date) AND o.created_at < CAST(:date_to AS date) + 1 ORDER BY o.number, m.code

-- name: report_sales
SELECT d.number AS dispatch, d.shipped_at, d.customer, m.code, m.name, d.quantity, m.unit, o.number AS "order", x.unit_price, round(d.quantity * x.unit_price, 2) AS line_value, o.currency,
       d.delivered_on, d.delivery_ok, i.number AS invoice, d.id AS "_id", 'dispatches' AS "_kind"
  FROM stock.dispatch d JOIN stock.material m ON m.id = d.material_id LEFT JOIN stock.sales_line x ON x.id = d.sales_line_id LEFT JOIN stock.sales_order o ON o.id = x.order_id
  LEFT JOIN stock.invoice i ON i.dispatch_id = d.id AND i.status <> 'void'
 WHERE d.status = 'shipped' AND d.shipped_at >= CAST(:date_from AS date) AND d.shipped_at < CAST(:date_to AS date) + 1 ORDER BY d.shipped_at DESC

-- Use a day is the net issues and dispatches of the last 90 days divided by 90 (or by the days since the first movement when shorter, at least 30).
-- name: report_reorder
WITH used AS (SELECT l.material_id, greatest(-sum(v.quantity) FILTER (WHERE v.kind IN ('issue', 'return', 'dispatch') AND v.at >= now() - interval '90 days'), 0)
                       / least(90, greatest(30, current_date - min(v.at)::date)) AS per_day FROM stock.movement v JOIN stock.lot l ON l.id = v.lot_id GROUP BY l.material_id),
     has AS (SELECT p.material_id, sum(p.available) AS available, sum(p.balance) FILTER (WHERE l.status = 'quarantine' AND l.expiry_date >= current_date) AS quarantine
               FROM stock.position p JOIN stock.lot l ON l.id = p.lot_id GROUP BY p.material_id),
     due AS (SELECT x.material_id, sum(greatest(x.quantity - (SELECT coalesce(sum(l.received_qty), 0) FROM stock.lot l WHERE l.purchase_line_id = x.id), 0)) AS on_order
               FROM stock.purchase_line x JOIN stock.purchase_order o ON o.id = x.order_id WHERE o.status = 'approved' AND NOT x.withdrawn GROUP BY x.material_id)
SELECT m.code, m.name,
       CASE WHEN coalesce(h.available, 0) + coalesce(h.quarantine, 0) + coalesce(d.on_order, 0) <= m.reorder_level THEN 'order now'
            WHEN u.per_day > 0 AND coalesce(h.available, 0) + coalesce(h.quarantine, 0) + coalesce(d.on_order, 0) < u.per_day * m.lead_time_days THEN 'runs out before a delivery' ELSE '' END AS advice,
       CASE WHEN coalesce(h.available, 0) + coalesce(h.quarantine, 0) + coalesce(d.on_order, 0) <= m.reorder_level
            THEN greatest(m.max_stock - coalesce(h.available, 0) - coalesce(h.quarantine, 0) - coalesce(d.on_order, 0), 0) END AS suggested_quantity,
       coalesce(h.available, 0) AS available, coalesce(h.quarantine, 0) AS quarantine, coalesce(d.on_order, 0) AS on_order, m.unit, m.reorder_level, m.max_stock, m.lead_time_days,
       round(coalesce(u.per_day, 0), 3) AS use_per_day, CASE WHEN u.per_day > 0 THEN floor(coalesce(h.available, 0) / u.per_day)::int END AS days_of_cover, m.id AS "_id", 'materials' AS "_kind"
  FROM stock.material m LEFT JOIN used u ON u.material_id = m.id LEFT JOIN has h ON h.material_id = m.id LEFT JOIN due d ON d.material_id = m.id
 WHERE m.active ORDER BY (CASE WHEN coalesce(h.available, 0) + coalesce(h.quarantine, 0) + coalesce(d.on_order, 0) <= m.reorder_level THEN 0 ELSE 1 END), days_of_cover NULLS LAST, m.code

-- Lots taken first expiry first at the material's present use; what is left of a lot at its expiry date is at risk.
-- name: report_expiry_risk
WITH used AS (SELECT l.material_id, greatest(-sum(v.quantity) FILTER (WHERE v.kind IN ('issue', 'return', 'dispatch') AND v.at >= now() - interval '90 days'), 0)
                       / least(90, greatest(30, current_date - min(v.at)::date)) AS per_day FROM stock.movement v JOIN stock.lot l ON l.id = v.lot_id GROUP BY l.material_id),
     q AS (SELECT l.id, l.number, l.material_id, l.expiry_date, p.balance, sum(p.balance) OVER (PARTITION BY l.material_id ORDER BY l.expiry_date, l.received_at, l.id) AS upto
             FROM stock.position p JOIN stock.lot l ON l.id = p.lot_id WHERE p.usable AND p.balance > 0)
SELECT q.number AS lot, m.code, m.name, q.expiry_date, q.balance AS physical, round(coalesce(u.per_day, 0), 3) AS use_per_day,
       round(least(q.balance, q.upto - coalesce(u.per_day, 0) * (q.expiry_date - current_date)), 3) AS left_at_expiry, m.unit, q.id AS "_id", 'lots' AS "_kind"
  FROM q JOIN stock.material m ON m.id = q.material_id LEFT JOIN used u ON u.material_id = q.material_id
 WHERE q.expiry_date <= current_date + 365 AND q.upto > coalesce(u.per_day, 0) * (q.expiry_date - current_date) ORDER BY q.expiry_date

-- ---- traceability ---------------------------------------------------------------------------------------------------------------------
-- name: trace_start
SELECT l.id FROM stock.lot l WHERE l.number = :number OR (l.supplier_lot <> '' AND upper(l.supplier_lot) = :number)
UNION SELECT x.lot_id FROM stock.dispatch_line x JOIN stock.dispatch d ON d.id = x.dispatch_id WHERE d.number = :number
UNION SELECT l.id FROM stock.lot l JOIN stock.goods_receipt g ON g.id = l.receipt_id WHERE g.number = :number
UNION SELECT s.lot_id FROM stock.serial s WHERE s.serial = :number
LIMIT 200

-- name: trace_lots
SELECT l.id, l.number, l.status, m.code AS material_code, m.name AS material_name, m.kind AS material_kind, m.unit, l.supplier_name, l.supplier_lot, l.received_qty, l.received_at, l.expiry_date,
       l.location, stock.balance(l.id) AS balance, l.parent_lot_id, pa.number AS parent_number, g.id AS receipt_id, g.number AS receipt_number, o.id AS order_id, o.number AS order_number,
       b.id AS batch_id, b.number AS batch_number, b.status AS batch_status, rt.number AS return_number
  FROM stock.lot l JOIN stock.material m ON m.id = l.material_id LEFT JOIN stock.lot pa ON pa.id = l.parent_lot_id LEFT JOIN stock.goods_receipt g ON g.id = l.receipt_id
  LEFT JOIN stock.purchase_line x ON x.id = l.purchase_line_id LEFT JOIN stock.purchase_order o ON o.id = x.order_id
  LEFT JOIN prod.batch b ON b.number = l.supplier_lot AND m.kind IN ('finished', 'intermediate') LEFT JOIN quality.product_return rt ON rt.id = l.return_id
 WHERE l.id = ANY (CAST(:ids AS uuid[])) ORDER BY l.number

-- A batch used a lot when its record says so, when the lot was issued on a requisition for it, or when an issue names the batch as what it was for.
-- name: trace_uses
SELECT DISTINCT u.lot_id, u.batch, b.id AS batch_id, b.status AS batch_status, r.product FROM (
    SELECT l.id AS lot_id, b.number AS batch FROM prod.batch_step s JOIN prod.batch b ON b.id = s.batch_id JOIN stock.lot l ON l.number = s.lot_number WHERE s.kind = 'material'
    UNION SELECT v.lot_id, q.batch_ref FROM stock.movement v JOIN stock.requisition_line x ON x.id = v.requisition_line_id JOIN stock.requisition q ON q.id = x.requisition_id
           WHERE v.kind = 'issue' AND q.batch_ref IS NOT NULL
    UNION SELECT v.lot_id, b.number FROM stock.movement v JOIN prod.batch b ON b.number = upper(btrim(v.reference)) WHERE v.kind = 'issue') u
  LEFT JOIN prod.batch b ON b.number = u.batch LEFT JOIN prod.mbr r ON r.id = b.mbr_id
 WHERE u.lot_id = ANY (CAST(:ids AS uuid[])) OR u.batch = ANY (CAST(:batches AS text[])) ORDER BY u.batch

-- name: trace_made
SELECT l.id, l.supplier_lot AS batch, l.parent_lot_id FROM stock.lot l JOIN stock.material m ON m.id = l.material_id
 WHERE (m.kind IN ('finished', 'intermediate') AND l.supplier_lot = ANY (CAST(:batches AS text[]))) OR l.parent_lot_id = ANY (CAST(:ids AS uuid[]))

-- name: trace_shipments
SELECT x.lot_id, l.number AS lot_number, d.id AS dispatch_id, d.number AS dispatch_number, d.customer, c.id AS customer_id, c.contact, x.quantity, m.unit, d.shipped_at, d.delivered_on, o.number AS sales_order
  FROM stock.dispatch_line x JOIN stock.dispatch d ON d.id = x.dispatch_id JOIN stock.lot l ON l.id = x.lot_id JOIN stock.material m ON m.id = l.material_id
  LEFT JOIN stock.customer c ON c.id = d.customer_id LEFT JOIN stock.sales_line s ON s.id = d.sales_line_id LEFT JOIN stock.sales_order o ON o.id = s.order_id
 WHERE d.status = 'shipped' AND x.lot_id = ANY (CAST(:ids AS uuid[])) ORDER BY d.shipped_at

-- The line, the equipment of the steps, the balances used for dispensing and for the in-process checks.
-- name: trace_equipment
SELECT b.number AS batch, a.id AS asset_id, a.number, a.name, array_to_string(array_agg(DISTINCT x.use ORDER BY x.use), ', ') AS used_for, min(x.at) AS first_at, max(x.at) AS last_at FROM (
    SELECT y.id AS batch_id, y.line_id AS asset_id, 'line' AS use, y.started_at AS at FROM prod.batch y WHERE y.started_at IS NOT NULL
    UNION ALL SELECT s.batch_id, s.asset_id, coalesce(s.stage, 'step'), s.performed_at FROM prod.batch_step s WHERE s.performed_at IS NOT NULL
    UNION ALL SELECT d.batch_id, d.asset_id, 'dispensing', d.at FROM prod.dispensing d
    UNION ALL SELECT r.batch_id, r.asset_id, 'in-process check', r.at FROM prod.ipc_reading r) x
  JOIN prod.batch b ON b.id = x.batch_id JOIN eng.asset a ON a.id = x.asset_id
 WHERE b.number = ANY (CAST(:batches AS text[])) GROUP BY b.number, a.id, a.number, a.name ORDER BY b.number, a.number

-- name: trace_samples
SELECT s.id, s.number, s.source_kind, s.source_ref, s.status, s.sampled_at, s.reviewed_at, p.code AS specification FROM lab.sample s JOIN lab.spec p ON p.id = s.spec_id
 WHERE s.source_ref = ANY (CAST(:refs AS text[])) ORDER BY s.sampled_at

-- ---- reading a code ----------------------------------------------------------------------------------------------------------------------
-- name: scan_number
SELECT 'lots' AS kind, id, number FROM stock.lot WHERE number = :number
UNION ALL SELECT 'locations', id, code FROM stock.location WHERE code = :number
UNION ALL SELECT 'materials', id, code FROM stock.material WHERE code = :number
UNION ALL SELECT 'dispatches', id, number FROM stock.dispatch WHERE number = :number
UNION ALL SELECT 'receipts', id, number FROM stock.goods_receipt WHERE number = :number
UNION ALL SELECT 'requisitions', id, number FROM stock.requisition WHERE number = :number
UNION ALL SELECT 'purchase_orders', id, number FROM stock.purchase_order WHERE number = :number
UNION ALL SELECT 'orders', id, number FROM stock.sales_order WHERE number = :number
UNION ALL SELECT 'stocktakes', id, number FROM stock.stocktake WHERE number = :number

-- name: scan_supplier_lot
SELECT 'lots' AS kind, id, number FROM stock.lot WHERE upper(supplier_lot) = :number AND supplier_lot <> '' ORDER BY received_at DESC LIMIT 10

-- name: scan_pack
SELECT 'lots' AS kind, l.id, l.number FROM stock.lot l JOIN stock.material m ON m.id = l.material_id
 WHERE m.gtin = :gtin AND (upper(l.supplier_lot) = :batch OR l.number = :batch)
