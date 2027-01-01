-- Warehouse, second part: locations, receipts, requisitions, purchasing, stocktakes, customers, orders, invoices.
-- What each record is, and its rules: db/sql/0031_supply_chain.sql.

-- ---- settings, choices --------------------------------------------------------------------------------------
-- name: supply_setting
SELECT currency, require_purchase_order, require_requisition, require_sales_order, over_receipt_pct, row_version FROM stock.setting

-- name: ensure_supply_setting
INSERT INTO stock.setting DEFAULT VALUES ON CONFLICT (tenant_id) DO NOTHING

-- name: update_supply_setting
UPDATE stock.setting SET currency = :currency, require_purchase_order = :require_purchase_order, require_requisition = :require_requisition,
       require_sales_order = :require_sales_order, over_receipt_pct = :over_receipt_pct
 WHERE row_version = :row_version
RETURNING row_version

-- name: choose_materials
SELECT id, code || ' ' || name || ' (' || unit || ')' AS label, code AS value, kind FROM stock.material WHERE active ORDER BY code

-- name: choose_locations
SELECT id, code || ' ' || name || ' (' || zone || ')' AS label, code AS value, zone FROM stock.location WHERE active ORDER BY code

-- name: choose_customers
SELECT c.id, c.number || ' ' || c.name AS label, c.id::text AS value FROM stock.customer c WHERE stock.customer_ok(c.id) ORDER BY c.name

-- name: choose_vendors
SELECT s.id, s.code || ' ' || s.name AS label, s.id::text AS value FROM quality.supplier s WHERE stock.supplier_ok(s.id) ORDER BY s.name

-- name: choose_points
SELECT id, code || ' ' || name || ' (' || kind || ')' AS label, id::text AS value FROM eng.monitoring_point WHERE active ORDER BY code

-- name: choose_purchase_requests
SELECT r.id, r.number || ' ' || m.code || ' ' || trim_scale(r.quantity) || ' ' || m.unit AS label, r.id::text AS value
  FROM stock.purchase_request r JOIN stock.material m ON m.id = r.material_id WHERE r.status = 'approved' ORDER BY r.number

-- name: choose_documents
SELECT d.id, d.number || ' ' || d.title AS label, d.id::text AS value, d.department_id FROM docs.document d
 WHERE EXISTS (SELECT 1 FROM docs.document_version v WHERE v.document_id = d.id AND v.status = 'effective') AND docs.may_read(d.id, core.current_user_id(), NULL) ORDER BY d.number

-- ---- locations ----------------------------------------------------------------------------------------------
-- name: list_locations
SELECT l.id, l.code AS number, l.name, l.zone, l.storage_class, l.restricted, l.capacity, CASE WHEN l.active THEN 'active' ELSE 'inactive' END AS status,
       (SELECT count(*) FROM stock.lot x WHERE x.location = l.code AND stock.balance(x.id) > 0) AS lots, p.code AS point_code,
       (SELECT r.level FROM eng.monitoring_result r WHERE r.point_id = l.point_id ORDER BY r.sampled_at DESC LIMIT 1) AS last_level
  FROM stock.location l LEFT JOIN eng.monitoring_point p ON p.id = l.point_id
 WHERE (NOT CAST(:open_only AS boolean) OR l.active)
   AND (CAST(:search AS text) IS NULL OR l.code ILIKE '%' || CAST(:search AS text) || '%' OR l.name ILIKE '%' || CAST(:search AS text) || '%')
 ORDER BY l.code

-- name: get_location
SELECT l.*, l.code AS number, CASE WHEN l.active THEN 'active' ELSE 'inactive' END AS status, p.code AS point_code, p.name AS point_name, p.unit AS point_unit,
       u.full_name AS created_by_name, (SELECT count(*) FROM stock.lot x WHERE x.location = l.code AND stock.balance(x.id) > 0) AS lots
  FROM stock.location l LEFT JOIN eng.monitoring_point p ON p.id = l.point_id JOIN core.app_user u ON u.id = l.created_by WHERE l.id = :record_id

-- name: location_by_code
SELECT id, code FROM stock.location WHERE code = :code

-- name: create_location
INSERT INTO stock.location (code, name, zone, storage_class, restricted, capacity, point_id, created_by)
VALUES (:code, :name, :zone, :storage_class, :restricted, :capacity, :point_id, :created_by) RETURNING id, code AS number

-- name: update_location
UPDATE stock.location SET name = :name, zone = :zone, storage_class = :storage_class, restricted = :restricted, capacity = :capacity, point_id = :point_id, active = :active
 WHERE id = :record_id AND row_version = :row_version
RETURNING row_version

-- name: lots_in_location
SELECT l.id, l.number, m.name AS material_name, m.unit, l.status, l.expiry_date, p.balance, p.available
  FROM stock.lot l JOIN stock.material m ON m.id = l.material_id JOIN stock.position p ON p.lot_id = l.id
 WHERE l.location = (SELECT code FROM stock.location WHERE id = :record_id) AND p.balance > 0 ORDER BY l.expiry_date

-- name: location_readings
SELECT r.id, r.sampled_at, r.value, p.unit, r.level, r.excursion, r.deviation_ref
  FROM eng.monitoring_result r JOIN eng.monitoring_point p ON p.id = r.point_id
 WHERE r.point_id = (SELECT point_id FROM stock.location WHERE id = :record_id) ORDER BY r.sampled_at DESC LIMIT 20

-- ---- materials: planning, sources, prices, documents ----------------------------------------------------------
-- name: plan_material
UPDATE stock.material SET category = :category, description = :description, storage_class = :storage_class, min_stock = :min_stock,
       reorder_level = :reorder_level, max_stock = :max_stock, lead_time_days = :lead_time_days
 WHERE id = :record_id AND row_version = :row_version
RETURNING row_version

-- name: material_sources
SELECT x.id, x.supplier_id, s.code AS supplier_number, s.name AS supplier_name, s.status AS supplier_status, x.manufacturer, x.status, x.proposed_by, x.reason,
       up.full_name AS proposed_by_name, ua.full_name AS approved_by_name, x.approved_at, x.row_version
  FROM stock.material_source x JOIN quality.supplier s ON s.id = x.supplier_id JOIN core.app_user up ON up.id = x.proposed_by
  LEFT JOIN core.app_user ua ON ua.id = x.approved_by
 WHERE x.material_id = :record_id ORDER BY x.status, s.name

-- name: get_material_source
SELECT x.*, s.name AS supplier_name FROM stock.material_source x JOIN quality.supplier s ON s.id = x.supplier_id WHERE x.id = :child_id AND x.material_id = :record_id

-- name: propose_source
INSERT INTO stock.material_source (material_id, supplier_id, manufacturer, proposed_by) VALUES (:record_id, :supplier_id, :manufacturer, :user_id) RETURNING id

-- name: decide_source
UPDATE stock.material_source SET status = :status, reason = :reason,
       approved_by = CASE WHEN CAST(:status AS text) = 'approved' THEN CAST(:user_id AS uuid) ELSE approved_by END, signature_id = coalesce(:signature_id, signature_id)
 WHERE id = :child_id AND row_version = :row_version
RETURNING row_version

-- name: set_price
INSERT INTO stock.price (material_id, unit_price, currency, valid_from, set_by) VALUES (:record_id, :unit_price, :currency, :valid_from, :user_id) RETURNING id

-- name: material_prices
SELECT p.id, p.unit_price, p.currency, p.valid_from, p.set_at, u.full_name AS set_by_name
  FROM stock.price p JOIN core.app_user u ON u.id = p.set_by WHERE p.material_id = :record_id ORDER BY p.valid_from DESC, p.set_at DESC

-- name: price_today
SELECT unit_price FROM stock.price WHERE material_id = :material_id AND valid_from <= current_date ORDER BY valid_from DESC, set_at DESC LIMIT 1

-- name: linked_documents
SELECT k.id, k.document_id, k.subject, d.number, d.title, d.status, d.department_id, v.version_no, v.effective_at, d.review_due
  FROM stock.document_link k JOIN docs.document d ON d.id = k.document_id AND docs.may_read(d.id, core.current_user_id(), NULL)
  LEFT JOIN docs.document_version v ON v.document_id = d.id AND v.status = 'effective'
 WHERE k.active AND (CAST(:record_id AS uuid) IS NULL AND k.subject_id IS NULL OR k.subject_id = :record_id) ORDER BY k.subject, d.number

-- name: link_document
INSERT INTO stock.document_link (subject, subject_id, document_id, linked_by) VALUES (:subject, :record_id, :document_id, :user_id) RETURNING id

-- name: unlink_document
UPDATE stock.document_link SET active = false WHERE id = :child_id AND active RETURNING id

-- ---- lots: what else belongs to them ---------------------------------------------------------------------------
-- name: retest_lot
UPDATE stock.lot SET retest_date = :retest_date, signature_id = :signature_id WHERE id = :record_id AND row_version = :row_version
RETURNING row_version

-- name: sample_approved_since
SELECT number FROM lab.sample WHERE source_kind = 'lot' AND source_ref = :number AND status = 'approved' AND sampled_at >= CAST(:since AS timestamptz)
 ORDER BY sampled_at DESC LIMIT 1

-- name: lot_reservations
SELECT r.id, q.number, q.id AS requisition_id, r.quantity, r.issued, r.quantity - r.issued AS waiting, u.full_name AS by_name, r.created_at
  FROM stock.reservation r JOIN stock.requisition_line x ON x.id = r.line_id JOIN stock.requisition q ON q.id = x.requisition_id
  JOIN core.app_user u ON u.id = r.created_by
 WHERE r.lot_id = :record_id AND NOT r.released AND r.issued < r.quantity ORDER BY r.created_at

-- name: lot_quality_records
SELECT * FROM (
  SELECT 'deviations' AS kind, d.id, d.number, d.title, d.status, d.reported_at AS at FROM quality.deviation d WHERE d.batches && CAST(:refs AS text[])
  UNION ALL
  SELECT 'complaints', c.id, c.number, c.product, c.status, c.received_at FROM quality.complaint c WHERE c.batch = ANY (CAST(:refs AS text[]))
  UNION ALL
  SELECT 'returns', r.id, r.number, r.product || ' from ' || r.customer, r.status, r.received_at FROM quality.product_return r WHERE r.batch = ANY (CAST(:refs AS text[]))
  UNION ALL
  SELECT 'recalls', r.id, r.number, r.product, r.status, r.proposed_at FROM quality.recall r WHERE r.batches && CAST(:refs AS text[])
) x ORDER BY at DESC LIMIT 100

-- name: return_by_number
SELECT id, number, batch, quantity, product, unit, status, disposition FROM quality.product_return WHERE number = :number

-- name: lot_of_batch
SELECT l.id, l.expiry_date, l.material_id FROM stock.lot l WHERE l.supplier_lot = :batch AND l.material_id = :material_id AND l.return_id IS NULL ORDER BY l.received_at LIMIT 1

-- ---- goods receipts ---------------------------------------------------------------------------------------------
-- name: list_receipts
SELECT g.id, g.number, g.supplier_name, g.delivery_note, g.status, g.received_at, u.full_name AS received_by_name, o.number AS order_number, g.deviation_ref,
       (SELECT count(*) FROM stock.lot l WHERE l.receipt_id = g.id) AS lots,
       g.status = 'inspected' AND NOT (g.packaging_intact AND g.labels_match AND g.quantity_right AND g.certificate_received AND g.transport_right) AS not_in_order
  FROM stock.goods_receipt g JOIN core.app_user u ON u.id = g.received_by LEFT JOIN stock.purchase_order o ON o.id = g.order_id
 WHERE (NOT CAST(:open_only AS boolean) OR g.status = 'received')
   AND (CAST(:search AS text) IS NULL OR g.number ILIKE '%' || CAST(:search AS text) || '%' OR g.supplier_name ILIKE '%' || CAST(:search AS text) || '%'
        OR g.delivery_note ILIKE '%' || CAST(:search AS text) || '%')
 ORDER BY g.received_at DESC LIMIT 500

-- name: get_receipt
SELECT g.*, u.full_name AS received_by_name, i.full_name AS inspected_by_name, o.number AS order_number
  FROM stock.goods_receipt g JOIN core.app_user u ON u.id = g.received_by LEFT JOIN core.app_user i ON i.id = g.inspected_by
  LEFT JOIN stock.purchase_order o ON o.id = g.order_id WHERE g.id = :record_id

-- name: create_receipt
INSERT INTO stock.goods_receipt (number, order_id, supplier_id, supplier_name, delivery_note, vehicle, arrival_temp, received_by)
VALUES (:number, :order_id, :supplier_id, :supplier_name, :delivery_note, :vehicle, :arrival_temp, :user_id) RETURNING id, number

-- name: lots_of_receipt
SELECT l.id, l.number, m.code AS material_code, m.name AS material_name, m.unit, l.received_qty, l.containers, l.supplier_lot, l.expiry_date, l.retest_date, l.location, l.status
  FROM stock.lot l JOIN stock.material m ON m.id = l.material_id WHERE l.receipt_id = :record_id ORDER BY l.number

-- name: inspect_receipt
UPDATE stock.goods_receipt SET status = 'inspected', packaging_intact = :packaging_intact, labels_match = :labels_match, quantity_right = :quantity_right,
       certificate_received = :certificate_received, transport_right = :transport_right, inspection_note = :inspection_note, deviation_ref = :deviation_ref,
       inspected_by = :user_id
 WHERE id = :record_id AND row_version = :row_version
RETURNING row_version

-- name: receipts_to_inspect
SELECT g.id, g.number, g.supplier_name, g.received_at FROM stock.goods_receipt g WHERE g.status = 'received' AND g.received_by <> :user_id ORDER BY g.received_at

-- ---- requisitions -------------------------------------------------------------------------------------------------
-- name: list_requisitions
SELECT r.id, r.number, r.purpose, r.batch_ref, r.needed_on, r.status, u.full_name AS requested_by_name, r.requested_by,
       (SELECT string_agg(m.code, ', ' ORDER BY m.code) FROM stock.requisition_line x JOIN stock.material m ON m.id = x.material_id WHERE x.requisition_id = r.id) AS materials,
       r.status IN ('requested', 'approved') AND r.needed_on < current_date AS overdue
  FROM stock.requisition r JOIN core.app_user u ON u.id = r.requested_by
 WHERE (NOT CAST(:open_only AS boolean) OR r.status IN ('requested', 'approved'))
   AND (CAST(:search AS text) IS NULL OR r.number ILIKE '%' || CAST(:search AS text) || '%' OR r.batch_ref ILIKE '%' || CAST(:search AS text) || '%')
 ORDER BY r.number DESC LIMIT 500

-- name: get_requisition
SELECT r.*, u.full_name AS requested_by_name, a.full_name AS approved_by_name, c.full_name AS closed_by_name
  FROM stock.requisition r JOIN core.app_user u ON u.id = r.requested_by LEFT JOIN core.app_user a ON a.id = r.approved_by
  LEFT JOIN core.app_user c ON c.id = r.closed_by WHERE r.id = :record_id

-- name: create_requisition
INSERT INTO stock.requisition (number, purpose, batch_ref, needed_on, note, requested_by) VALUES (:number, :purpose, :batch_ref, :needed_on, :note, :user_id) RETURNING id, number

-- name: add_requisition_line
INSERT INTO stock.requisition_line (requisition_id, material_id, quantity) VALUES (:record_id, :material_id, :quantity) RETURNING id

-- name: requisition_lines
SELECT x.id, x.material_id, m.code AS material_code, m.name AS material_name, m.unit, x.quantity,
       (SELECT coalesce(sum(r.quantity - r.issued), 0) FROM stock.reservation r WHERE r.line_id = x.id AND NOT r.released) AS reserved,
       (SELECT coalesce(-sum(v.quantity), 0) FROM stock.movement v WHERE v.requisition_line_id = x.id AND v.kind = 'issue') AS issued,
       (SELECT coalesce(sum(v.quantity), 0) FROM stock.movement v WHERE v.requisition_line_id = x.id AND v.kind = 'return')
         + (SELECT coalesce(sum(l.received_qty), 0) FROM stock.lot l WHERE l.requisition_line_id = x.id) AS returned,
       (SELECT coalesce(sum(p.available), 0) FROM stock.position p WHERE p.material_id = x.material_id) AS available
  FROM stock.requisition_line x JOIN stock.material m ON m.id = x.material_id WHERE x.requisition_id = :record_id ORDER BY m.code

-- name: requisition_reservations
SELECT r.id, r.line_id, r.lot_id, l.number AS lot_number, m.code AS material_code, m.unit, l.location, l.expiry_date, r.quantity, r.issued, r.released,
       CASE WHEN r.released THEN 0 ELSE r.quantity - r.issued END AS waiting, stock.usable(l) AS usable
  FROM stock.reservation r JOIN stock.requisition_line x ON x.id = r.line_id JOIN stock.lot l ON l.id = r.lot_id JOIN stock.material m ON m.id = l.material_id
 WHERE x.requisition_id = :record_id ORDER BY m.code, l.expiry_date

-- name: requisition_issued_lots
SELECT v.requisition_line_id AS line_id, v.lot_id, l.number AS lot_number, m.unit, stock.still_out(v.lot_id, v.requisition_line_id) AS still_out
  FROM stock.movement v JOIN stock.requisition_line x ON x.id = v.requisition_line_id JOIN stock.lot l ON l.id = v.lot_id JOIN stock.material m ON m.id = l.material_id
 WHERE x.requisition_id = :record_id AND v.kind = 'issue' GROUP BY v.requisition_line_id, v.lot_id, l.number, m.unit ORDER BY l.number

-- name: decide_requisition
UPDATE stock.requisition SET status = :status, decision_note = :note, signature_id = :signature_id,
       approved_by = CASE WHEN CAST(:status AS text) = 'cancelled' THEN NULL ELSE CAST(:user_id AS uuid) END
 WHERE id = :record_id AND status = 'requested' AND row_version = :row_version
RETURNING row_version

-- name: close_requisition
UPDATE stock.requisition SET status = 'closed', closed_by = :user_id, close_note = :note WHERE id = :record_id AND status = 'approved' AND row_version = :row_version
RETURNING row_version

-- name: add_reservation
INSERT INTO stock.reservation (line_id, lot_id, quantity, created_by) VALUES (:child_id, :lot_id, :quantity, :user_id) RETURNING id

-- name: issue_reservation
UPDATE stock.reservation SET issued = issued + :quantity WHERE id = :child_id AND NOT released AND issued + :quantity <= quantity RETURNING line_id

-- name: release_reservation
UPDATE stock.reservation SET released = true WHERE id = :child_id AND NOT released RETURNING id

-- name: batch_dispenses
SELECT EXISTS (SELECT 1 FROM prod.batch b JOIN prod.batch_step s ON s.batch_id = b.id
                WHERE b.number = :number AND b.status IN ('planned', 'in_progress') AND s.kind = 'material' AND s.status = 'pending' AND s.material_code = :code)

-- name: batch_reservations
SELECT r.id, r.line_id, r.quantity - r.issued AS waiting
  FROM stock.reservation r JOIN stock.requisition_line x ON x.id = r.line_id JOIN stock.requisition q ON q.id = x.requisition_id
 WHERE q.status = 'approved' AND q.batch_ref = :number AND r.lot_id = :lot_id AND NOT r.released AND r.issued < r.quantity ORDER BY r.created_at
   FOR UPDATE OF r

-- name: batch_requisition_line
SELECT x.id FROM stock.requisition_line x JOIN stock.requisition q ON q.id = x.requisition_id
 WHERE q.status = 'approved' AND q.batch_ref = :number AND x.material_id = :material_id ORDER BY q.requested_at LIMIT 1

-- name: requisitions_to_approve
SELECT r.id, r.number, r.purpose, r.batch_ref, r.needed_on, u.full_name AS requested_by_name FROM stock.requisition r JOIN core.app_user u ON u.id = r.requested_by
 WHERE r.status = 'requested' AND r.requested_by <> :user_id ORDER BY r.needed_on

-- name: requisitions_to_issue
SELECT r.id, r.number, r.purpose, r.batch_ref, r.needed_on FROM stock.requisition r WHERE r.status = 'approved' ORDER BY r.needed_on

-- ---- purchasing -----------------------------------------------------------------------------------------------------
-- name: list_purchase_requests
SELECT r.id, r.number, m.code AS material_code, m.name AS material_name, m.unit, r.quantity, r.needed_on, r.status, u.full_name AS requested_by_name,
       r.status IN ('requested', 'approved') AND r.needed_on < current_date AS overdue
  FROM stock.purchase_request r JOIN stock.material m ON m.id = r.material_id JOIN core.app_user u ON u.id = r.requested_by
 WHERE (NOT CAST(:open_only AS boolean) OR r.status IN ('requested', 'approved'))
   AND (CAST(:search AS text) IS NULL OR r.number ILIKE '%' || CAST(:search AS text) || '%' OR m.code ILIKE '%' || CAST(:search AS text) || '%'
        OR m.name ILIKE '%' || CAST(:search AS text) || '%')
 ORDER BY r.number DESC LIMIT 500

-- name: get_purchase_request
SELECT r.*, m.code AS material_code, m.name AS material_name, m.unit, u.full_name AS requested_by_name, d.full_name AS decided_by_name, x.order_id, x.order_number
  FROM stock.purchase_request r JOIN stock.material m ON m.id = r.material_id JOIN core.app_user u ON u.id = r.requested_by
  LEFT JOIN core.app_user d ON d.id = r.decided_by
  LEFT JOIN LATERAL (SELECT o.id AS order_id, o.number AS order_number FROM stock.purchase_line l JOIN stock.purchase_order o ON o.id = l.order_id
                      WHERE l.request_id = r.id AND NOT l.withdrawn AND o.status <> 'cancelled' LIMIT 1) x ON true
 WHERE r.id = :record_id

-- name: create_purchase_request
INSERT INTO stock.purchase_request (number, material_id, quantity, needed_on, justification, requested_by)
VALUES (:number, :material_id, :quantity, :needed_on, :justification, :user_id) RETURNING id, number

-- name: decide_purchase_request
UPDATE stock.purchase_request SET status = :status, decision_note = :note,
       decided_by = CASE WHEN CAST(:status AS text) = 'cancelled' THEN decided_by ELSE CAST(:user_id AS uuid) END
 WHERE id = :record_id AND row_version = :row_version
RETURNING row_version

-- name: mark_purchase_request
UPDATE stock.purchase_request SET status = :status WHERE id = :request_id AND status = CASE CAST(:status AS text) WHEN 'ordered' THEN 'approved' ELSE 'ordered' END
RETURNING material_id

-- name: purchase_requests_to_decide
SELECT r.id, r.number, m.name AS material_name, r.quantity, m.unit, r.needed_on FROM stock.purchase_request r JOIN stock.material m ON m.id = r.material_id
 WHERE r.status = 'requested' AND r.requested_by <> :user_id ORDER BY r.needed_on

-- name: list_purchase_orders
SELECT o.id, o.number, s.name AS supplier_name, o.expected_on, o.status, o.currency, u.full_name AS created_by_name,
       (SELECT coalesce(sum(round(x.quantity * x.unit_price, 2)), 0) FROM stock.purchase_line x WHERE x.order_id = o.id AND NOT x.withdrawn) AS order_value,
       o.status = 'approved' AND o.expected_on < current_date AS overdue
  FROM stock.purchase_order o JOIN quality.supplier s ON s.id = o.supplier_id JOIN core.app_user u ON u.id = o.created_by
 WHERE (NOT CAST(:open_only AS boolean) OR o.status IN ('draft', 'submitted', 'approved'))
   AND (CAST(:search AS text) IS NULL OR o.number ILIKE '%' || CAST(:search AS text) || '%' OR s.name ILIKE '%' || CAST(:search AS text) || '%')
 ORDER BY o.number DESC LIMIT 500

-- name: get_purchase_order
SELECT o.*, s.name AS supplier_name, s.code AS supplier_number, s.status AS supplier_status, u.full_name AS created_by_name, a.full_name AS approved_by_name,
       (SELECT coalesce(sum(round(x.quantity * x.unit_price, 2)), 0) FROM stock.purchase_line x WHERE x.order_id = o.id AND NOT x.withdrawn) AS order_value,
       (SELECT count(*) FROM stock.goods_receipt g WHERE g.order_id = o.id) AS receipts, o.status = 'approved' AND o.expected_on < current_date AS overdue
  FROM stock.purchase_order o JOIN quality.supplier s ON s.id = o.supplier_id JOIN core.app_user u ON u.id = o.created_by
  LEFT JOIN core.app_user a ON a.id = o.approved_by WHERE o.id = :record_id

-- name: create_purchase_order
INSERT INTO stock.purchase_order (number, supplier_id, expected_on, terms, currency, created_by) VALUES (:number, :supplier_id, :expected_on, :terms, :currency, :user_id)
RETURNING id, number

-- name: add_purchase_line
INSERT INTO stock.purchase_line (order_id, request_id, material_id, quantity, unit_price) VALUES (:record_id, :request_id, :material_id, :quantity, :unit_price) RETURNING id

-- name: withdraw_purchase_lines
UPDATE stock.purchase_line SET withdrawn = true WHERE order_id = :record_id AND NOT withdrawn RETURNING id

-- name: purchase_lines
SELECT x.id, x.material_id, x.request_id, r.number AS request_number, m.code AS material_code, m.name AS material_name, m.unit, m.shelf_life_months, x.quantity, x.unit_price,
       round(x.quantity * x.unit_price, 2) AS line_value, (SELECT coalesce(sum(l.received_qty), 0) FROM stock.lot l WHERE l.purchase_line_id = x.id) AS received
  FROM stock.purchase_line x JOIN stock.material m ON m.id = x.material_id LEFT JOIN stock.purchase_request r ON r.id = x.request_id
 WHERE x.order_id = :record_id AND NOT x.withdrawn ORDER BY m.code

-- name: receipts_of_order
SELECT g.id, g.number, g.received_at, g.delivery_note, g.status, (SELECT count(*) FROM stock.lot l WHERE l.receipt_id = g.id) AS lots
  FROM stock.goods_receipt g WHERE g.order_id = :record_id ORDER BY g.received_at

-- name: update_purchase_order
UPDATE stock.purchase_order SET expected_on = :expected_on, terms = :terms WHERE id = :record_id AND status = 'draft' AND row_version = :row_version
RETURNING row_version

-- name: step_purchase_order
UPDATE stock.purchase_order SET status = :status, note = coalesce(CAST(:note AS text), note),
       approved_by = CASE WHEN CAST(:status AS text) = 'approved' THEN CAST(:user_id AS uuid) ELSE approved_by END, signature_id = coalesce(:signature_id, signature_id)
 WHERE id = :record_id AND row_version = :row_version
RETURNING row_version

-- name: purchase_orders_to_approve
SELECT o.id, o.number, s.name AS supplier_name, o.expected_on FROM stock.purchase_order o JOIN quality.supplier s ON s.id = o.supplier_id
 WHERE o.status = 'submitted' AND o.created_by <> :user_id ORDER BY o.expected_on

-- ---- stocktakes --------------------------------------------------------------------------------------------------------
-- name: list_stocktakes
SELECT t.id, t.number, t.scope, t.status, t.created_at, u.full_name AS created_by_name, (SELECT count(*) FROM stock.stocktake_line x WHERE x.stocktake_id = t.id) AS lots,
       (SELECT count(*) FROM stock.stocktake_line x WHERE x.stocktake_id = t.id AND x.count_id IS NOT NULL) AS counted
  FROM stock.stocktake t JOIN core.app_user u ON u.id = t.created_by
 WHERE (NOT CAST(:open_only AS boolean) OR t.status = 'open')
   AND (CAST(:search AS text) IS NULL OR t.number ILIKE '%' || CAST(:search AS text) || '%' OR t.scope ILIKE '%' || CAST(:search AS text) || '%')
 ORDER BY t.number DESC LIMIT 500

-- name: get_stocktake
SELECT t.*, u.full_name AS created_by_name, c.full_name AS closed_by_name, (SELECT count(*) FROM stock.stocktake_line x WHERE x.stocktake_id = t.id) AS lots,
       (SELECT count(*) FROM stock.stocktake_line x WHERE x.stocktake_id = t.id AND x.count_id IS NOT NULL) AS counted
  FROM stock.stocktake t JOIN core.app_user u ON u.id = t.created_by LEFT JOIN core.app_user c ON c.id = t.closed_by WHERE t.id = :record_id

-- name: create_stocktake
INSERT INTO stock.stocktake (number, scope, created_by) VALUES (:number, :scope, :user_id) RETURNING id, number

-- name: fill_stocktake
INSERT INTO stock.stocktake_line (stocktake_id, lot_id)
SELECT :record_id, l.id FROM stock.lot l
 WHERE stock.balance(l.id) > 0 AND (CAST(:location AS text) IS NULL OR l.location = CAST(:location AS text)) AND (CAST(:material_id AS uuid) IS NULL OR l.material_id = :material_id)
RETURNING id

-- The balance is shown only after a lot is counted, so that the counter counts.
-- name: stocktake_lines
SELECT x.id, x.lot_id, l.number AS lot_number, m.code AS material_code, m.name AS material_name, m.unit, l.location, x.count_id, c.counted_qty, c.system_qty,
       c.counted_qty - c.system_qty AS difference, coalesce(c.status, 'to_count') AS status, c.counted_by, u.full_name AS counted_by_name, c.reason, c.row_version AS count_version
  FROM stock.stocktake_line x JOIN stock.lot l ON l.id = x.lot_id JOIN stock.material m ON m.id = l.material_id LEFT JOIN stock.stock_count c ON c.id = x.count_id
  LEFT JOIN core.app_user u ON u.id = c.counted_by
 WHERE x.stocktake_id = :record_id ORDER BY l.location, l.number

-- name: link_count
UPDATE stock.stocktake_line SET count_id = :count_id WHERE id = :child_id AND stocktake_id = :record_id RETURNING lot_id

-- name: finish_stocktake
UPDATE stock.stocktake SET status = :status, close_note = :note, closed_by = :user_id WHERE id = :record_id AND row_version = :row_version
RETURNING row_version

-- ---- customers ----------------------------------------------------------------------------------------------------------
-- name: list_customers
SELECT c.id, c.number, c.name, c.kind, c.licence_no, c.licence_expiry, c.next_review, c.status, c.proposed_by,
       coalesce(c.licence_expiry < current_date, false) AS licence_expired, c.status = 'approved' AND c.next_review <= current_date + 30 AS review_due
  FROM stock.customer c
 WHERE (NOT CAST(:open_only AS boolean) OR c.status <> 'suspended')
   AND (CAST(:search AS text) IS NULL OR c.number ILIKE '%' || CAST(:search AS text) || '%' OR c.name ILIKE '%' || CAST(:search AS text) || '%')
 ORDER BY c.name LIMIT 500

-- name: get_customer
SELECT c.*, p.full_name AS proposed_by_name, a.full_name AS approved_by_name, coalesce(c.licence_expiry < current_date, false) AS licence_expired,
       c.status = 'approved' AND c.next_review <= current_date + 30 AS review_due
  FROM stock.customer c JOIN core.app_user p ON p.id = c.proposed_by LEFT JOIN core.app_user a ON a.id = c.approved_by WHERE c.id = :record_id

-- name: create_customer
INSERT INTO stock.customer (number, name, kind, address, contact, licence_no, licence_expiry, payment_days, proposed_by)
VALUES (:number, :name, :kind, :address, :contact, :licence_no, :licence_expiry, :payment_days, :user_id) RETURNING id, number

-- What the approval rests on, when changed, is proposed anew by whoever changed it.
-- name: update_customer
UPDATE stock.customer c SET name = n.name, kind = n.kind, address = n.address, licence_no = n.licence_no, licence_expiry = n.licence_expiry, contact = :contact,
       payment_days = :payment_days, status = CASE WHEN n.same THEN c.status ELSE 'proposed' END,
       proposed_by = CASE WHEN n.same THEN c.proposed_by ELSE CAST(:user_id AS uuid) END
  FROM (SELECT o.id, v.*, (o.name, o.kind, o.address, o.licence_no, o.licence_expiry) IS NOT DISTINCT FROM (v.name, v.kind, v.address, v.licence_no, v.licence_expiry) AS same
          FROM stock.customer o, (SELECT CAST(:name AS text) AS name, CAST(:kind AS text) AS kind, CAST(:address AS text) AS address, CAST(:licence_no AS text) AS licence_no,
                                         CAST(:licence_expiry AS date) AS licence_expiry) v) n
 WHERE n.id = c.id AND c.id = :record_id AND c.row_version = :row_version
RETURNING c.row_version

-- name: approve_customer
UPDATE stock.customer SET status = 'approved', approval_basis = :approval_basis, next_review = :next_review, approved_by = :user_id, signature_id = :signature_id
 WHERE id = :record_id AND row_version = :row_version
RETURNING row_version

-- name: suspend_customer
UPDATE stock.customer SET status = 'suspended', suspended_reason = :reason, signature_id = :signature_id WHERE id = :record_id AND row_version = :row_version
RETURNING row_version

-- name: orders_of_customer
SELECT o.id, o.number, o.requested_on, o.status, o.created_at FROM stock.sales_order o WHERE o.customer_id = :record_id ORDER BY o.created_at DESC LIMIT 100

-- name: dispatches_of_customer
SELECT d.id, d.number, m.name AS material_name, d.quantity, m.unit, d.status, d.shipped_at FROM stock.dispatch d JOIN stock.material m ON m.id = d.material_id
 WHERE d.customer_id = :record_id ORDER BY d.created_at DESC LIMIT 100

-- name: customers_to_approve
SELECT c.id, c.number, c.name, c.kind FROM stock.customer c WHERE c.status = 'proposed' AND c.proposed_by <> :user_id ORDER BY c.updated_at

-- name: sources_to_approve
SELECT x.id, m.id AS material_id, m.code, m.name AS material_name, s.name AS supplier_name FROM stock.material_source x JOIN stock.material m ON m.id = x.material_id
  JOIN quality.supplier s ON s.id = x.supplier_id WHERE x.status = 'proposed' AND x.proposed_by <> :user_id ORDER BY x.updated_at

-- ---- quotations and sales orders -------------------------------------------------------------------------------------------
-- name: list_quotations
SELECT q.id, q.number, c.name AS customer_name, q.valid_until, q.status, q.currency, u.full_name AS created_by_name,
       (SELECT coalesce(sum(round(x.quantity * x.unit_price, 2)), 0) FROM stock.quotation_line x WHERE x.quotation_id = q.id) AS order_value,
       q.status = 'open' AND q.valid_until < current_date AS expired
  FROM stock.quotation q JOIN stock.customer c ON c.id = q.customer_id JOIN core.app_user u ON u.id = q.created_by
 WHERE (NOT CAST(:open_only AS boolean) OR q.status = 'open')
   AND (CAST(:search AS text) IS NULL OR q.number ILIKE '%' || CAST(:search AS text) || '%' OR c.name ILIKE '%' || CAST(:search AS text) || '%')
 ORDER BY q.number DESC LIMIT 500

-- name: get_quotation
SELECT q.*, c.name AS customer_name, c.number AS customer_number, c.address AS customer_address, u.full_name AS created_by_name, o.id AS order_id, o.number AS order_number,
       (SELECT coalesce(sum(round(x.quantity * x.unit_price, 2)), 0) FROM stock.quotation_line x WHERE x.quotation_id = q.id) AS order_value,
       q.status = 'open' AND q.valid_until < current_date AS expired
  FROM stock.quotation q JOIN stock.customer c ON c.id = q.customer_id JOIN core.app_user u ON u.id = q.created_by
  LEFT JOIN stock.sales_order o ON o.quotation_id = q.id WHERE q.id = :record_id

-- name: create_quotation
INSERT INTO stock.quotation (number, customer_id, valid_until, note, currency, created_by) VALUES (:number, :customer_id, :valid_until, :note, :currency, :user_id) RETURNING id, number

-- name: add_quotation_line
INSERT INTO stock.quotation_line (quotation_id, material_id, quantity, unit_price) VALUES (:record_id, :material_id, :quantity, :unit_price) RETURNING id

-- name: quotation_lines
SELECT x.id, x.material_id, m.code AS material_code, m.name AS material_name, m.unit, x.quantity, x.unit_price, round(x.quantity * x.unit_price, 2) AS line_value
  FROM stock.quotation_line x JOIN stock.material m ON m.id = x.material_id WHERE x.quotation_id = :record_id ORDER BY m.code

-- name: finish_quotation
UPDATE stock.quotation SET status = :status, decline_note = :note WHERE id = :record_id AND status = 'open' AND row_version = :row_version
RETURNING row_version

-- name: list_sales_orders
SELECT o.id, o.number, c.name AS customer_name, o.customer_ref, o.requested_on, o.status, o.currency, u.full_name AS created_by_name, x.order_value, x.ordered, x.shipped,
       o.status = 'approved' AND o.requested_on < current_date AS overdue
  FROM stock.sales_order o JOIN stock.customer c ON c.id = o.customer_id JOIN core.app_user u ON u.id = o.created_by
  LEFT JOIN LATERAL (SELECT sum(round(l.quantity * l.unit_price, 2)) AS order_value, sum(l.quantity) AS ordered,
                            sum((SELECT coalesce(sum(d.quantity), 0) FROM stock.dispatch d WHERE d.sales_line_id = l.id AND d.status = 'shipped')) AS shipped
                       FROM stock.sales_line l WHERE l.order_id = o.id) x ON true
 WHERE (NOT CAST(:open_only AS boolean) OR o.status IN ('submitted', 'approved'))
   AND (CAST(:search AS text) IS NULL OR o.number ILIKE '%' || CAST(:search AS text) || '%' OR c.name ILIKE '%' || CAST(:search AS text) || '%'
        OR o.customer_ref ILIKE '%' || CAST(:search AS text) || '%')
 ORDER BY o.number DESC LIMIT 500

-- name: get_sales_order
SELECT o.*, c.name AS customer_name, c.number AS customer_number, c.status AS customer_status, stock.customer_ok(c.id) AS customer_ok, u.full_name AS created_by_name,
       a.full_name AS approved_by_name, q.number AS quotation_number, x.order_value, x.ordered, x.shipped, o.status = 'approved' AND o.requested_on < current_date AS overdue
  FROM stock.sales_order o JOIN stock.customer c ON c.id = o.customer_id JOIN core.app_user u ON u.id = o.created_by LEFT JOIN core.app_user a ON a.id = o.approved_by
  LEFT JOIN stock.quotation q ON q.id = o.quotation_id
  LEFT JOIN LATERAL (SELECT sum(round(l.quantity * l.unit_price, 2)) AS order_value, sum(l.quantity) AS ordered,
                            sum((SELECT coalesce(sum(d.quantity), 0) FROM stock.dispatch d WHERE d.sales_line_id = l.id AND d.status = 'shipped')) AS shipped
                       FROM stock.sales_line l WHERE l.order_id = o.id) x ON true
 WHERE o.id = :record_id

-- name: create_sales_order
INSERT INTO stock.sales_order (number, customer_id, quotation_id, customer_ref, requested_on, deliver_to, currency, created_by)
VALUES (:number, :customer_id, :quotation_id, :customer_ref, :requested_on, :deliver_to, :currency, :user_id) RETURNING id, number

-- name: add_sales_line
INSERT INTO stock.sales_line (order_id, material_id, quantity, unit_price) VALUES (:record_id, :material_id, :quantity, :unit_price) RETURNING id

-- name: sales_lines
SELECT x.id, x.material_id, m.code AS material_code, m.name AS material_name, m.unit, x.quantity, x.unit_price, round(x.quantity * x.unit_price, 2) AS line_value,
       (SELECT p.unit_price FROM stock.price p WHERE p.material_id = m.id AND p.valid_from <= current_date ORDER BY p.valid_from DESC, p.set_at DESC LIMIT 1) AS list_price,
       (SELECT coalesce(sum(d.quantity), 0) FROM stock.dispatch d WHERE d.sales_line_id = x.id AND d.status <> 'cancelled') AS dispatched,
       (SELECT coalesce(sum(d.quantity), 0) FROM stock.dispatch d WHERE d.sales_line_id = x.id AND d.status = 'shipped') AS shipped,
       (SELECT coalesce(sum(p.available), 0) FROM stock.position p WHERE p.material_id = m.id) AS available
  FROM stock.sales_line x JOIN stock.material m ON m.id = x.material_id WHERE x.order_id = :record_id ORDER BY m.code

-- name: step_sales_order
UPDATE stock.sales_order SET status = :status, note = coalesce(CAST(:note AS text), note),
       approved_by = CASE WHEN CAST(:status AS text) IN ('approved', 'rejected') THEN CAST(:user_id AS uuid) ELSE approved_by END, signature_id = coalesce(:signature_id, signature_id)
 WHERE id = :record_id AND row_version = :row_version
RETURNING row_version

-- name: dispatches_of_order
SELECT d.id, d.number, m.name AS material_name, d.quantity, m.unit, d.status, d.shipped_at, d.delivered_on, d.delivery_ok, i.id AS invoice_id, i.number AS invoice_number
  FROM stock.dispatch d JOIN stock.sales_line x ON x.id = d.sales_line_id JOIN stock.material m ON m.id = d.material_id
  LEFT JOIN stock.invoice i ON i.dispatch_id = d.id AND i.status <> 'void' WHERE x.order_id = :record_id ORDER BY d.number

-- name: sales_orders_to_approve
SELECT o.id, o.number, c.name AS customer_name, o.requested_on FROM stock.sales_order o JOIN stock.customer c ON c.id = o.customer_id
 WHERE o.status = 'submitted' AND o.created_by <> :user_id ORDER BY o.requested_on

-- ---- packing, delivery, invoices ----------------------------------------------------------------------------------------------
-- name: pack_dispatch
UPDATE stock.dispatch SET packages = :packages, pack_note = :pack_note, packed_by = :user_id WHERE id = :record_id AND status = 'open' AND row_version = :row_version
RETURNING row_version

-- name: deliver_dispatch
UPDATE stock.dispatch SET delivered_on = :delivered_on, delivered_to = :delivered_to, delivery_ok = :delivery_ok, delivery_note = :note, delivery_by = :user_id
 WHERE id = :record_id AND status = 'shipped' AND delivered_on IS NULL AND row_version = :row_version
RETURNING row_version

-- name: list_invoices
SELECT i.id, i.number, c.name AS customer_name, d.number AS dispatch_number, i.issued_on, i.due_on, i.total, i.currency, i.status,
       i.total - (SELECT coalesce(sum(p.amount), 0) FROM stock.payment p WHERE p.invoice_id = i.id) AS open_amount, i.status = 'issued' AND i.due_on < current_date AS overdue
  FROM stock.invoice i JOIN stock.customer c ON c.id = i.customer_id JOIN stock.dispatch d ON d.id = i.dispatch_id
 WHERE (NOT CAST(:open_only AS boolean) OR i.status = 'issued')
   AND (CAST(:search AS text) IS NULL OR i.number ILIKE '%' || CAST(:search AS text) || '%' OR c.name ILIKE '%' || CAST(:search AS text) || '%')
 ORDER BY i.number DESC LIMIT 500

-- name: get_invoice
SELECT i.*, c.name AS customer_name, c.number AS customer_number, c.address AS customer_address, d.number AS dispatch_number, m.code AS material_code, m.name AS material_name, m.unit,
       o.id AS order_id, o.number AS order_number, u.full_name AS created_by_name, i.status = 'issued' AND i.due_on < current_date AS overdue,
       i.total - (SELECT coalesce(sum(p.amount), 0) FROM stock.payment p WHERE p.invoice_id = i.id) AS open_amount
  FROM stock.invoice i JOIN stock.customer c ON c.id = i.customer_id JOIN stock.dispatch d ON d.id = i.dispatch_id JOIN stock.material m ON m.id = d.material_id
  JOIN stock.sales_line x ON x.id = d.sales_line_id JOIN stock.sales_order o ON o.id = x.order_id JOIN core.app_user u ON u.id = i.created_by WHERE i.id = :record_id

-- name: create_invoice
INSERT INTO stock.invoice (number, dispatch_id, tax_pct, created_by, customer_id, due_on, currency, quantity, unit_price, net, tax, total)
SELECT :number, d.id, :tax_pct, :user_id, d.customer_id, current_date, 'XXX', 0, 0, 0, 0, 0 FROM stock.dispatch d WHERE d.id = :dispatch_id
RETURNING id, number

-- name: invoice_payments
SELECT p.id, p.amount, p.paid_on, p.reference, u.full_name AS recorded_by_name FROM stock.payment p JOIN core.app_user u ON u.id = p.recorded_by
 WHERE p.invoice_id = :record_id ORDER BY p.paid_on, p.recorded_at

-- name: add_payment
INSERT INTO stock.payment (invoice_id, amount, paid_on, reference, recorded_by) VALUES (:record_id, :amount, :paid_on, :reference, :user_id) RETURNING id

-- name: step_invoice
UPDATE stock.invoice SET status = :status, void_reason = :reason WHERE id = :record_id AND row_version = :row_version
RETURNING row_version

-- name: dispatches_to_invoice
SELECT d.id, d.number, d.customer, d.shipped_at FROM stock.dispatch d
 WHERE d.status = 'shipped' AND d.sales_line_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM stock.invoice i WHERE i.dispatch_id = d.id AND i.status <> 'void') ORDER BY d.shipped_at
