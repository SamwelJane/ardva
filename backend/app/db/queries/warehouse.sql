-- Warehouse: materials, lots, movements, counts, dispatch.

-- name: create_material
INSERT INTO stock.material (code, name, kind, unit, storage, shelf_life_months, controlled, gtin, created_by)
VALUES (:code, :name, :kind, :unit, :storage, :shelf_life_months, :controlled, :gtin, :created_by)
RETURNING id, code AS number

-- name: list_materials
SELECT m.id, m.code AS number, m.name, m.kind, m.unit, m.controlled, m.active, m.shelf_life_months, m.gtin,
       CASE WHEN m.active THEN 'active' ELSE 'inactive' END AS status,
       (SELECT coalesce(sum(stock.balance(l.id)), 0) FROM stock.lot l WHERE l.material_id = m.id AND l.status = 'released') AS available
  FROM stock.material m
 WHERE (NOT CAST(:open_only AS boolean) OR m.active)
   AND (CAST(:search AS text) IS NULL OR m.code ILIKE '%' || CAST(:search AS text) || '%'
        OR m.name ILIKE '%' || CAST(:search AS text) || '%')
 ORDER BY m.code LIMIT 500

-- name: get_material
SELECT m.*, m.code AS number, CASE WHEN m.active THEN 'active' ELSE 'inactive' END AS status, u.full_name AS created_by_name
  FROM stock.material m JOIN core.app_user u ON u.id = m.created_by WHERE m.id = :record_id

-- name: material_by_code
SELECT * FROM stock.material WHERE code = :code

-- name: update_material
UPDATE stock.material SET name = :name, storage = :storage, shelf_life_months = :shelf_life_months, active = :active, gtin = :gtin
 WHERE id = :record_id AND row_version = :row_version
RETURNING row_version

-- name: lots_of_material
SELECT l.id, l.number, l.status, l.expiry_date, l.location, stock.balance(l.id) AS balance
  FROM stock.lot l WHERE l.material_id = :record_id ORDER BY l.received_at DESC

-- name: create_lot
INSERT INTO stock.lot (number, material_id, supplier_name, supplier_lot, received_qty, received_by, expiry_date, location)
VALUES (:number, :material_id, :supplier_name, :supplier_lot, :received_qty, :received_by, :expiry_date, :location)
RETURNING id, number

-- name: add_movement
INSERT INTO stock.movement (lot_id, kind, quantity, location, reference, reason, by_id)
VALUES (:lot_id, :kind, :quantity, :location, :reference, :reason, :by_id)
RETURNING id, needs_witness

-- name: list_lots
SELECT l.id, l.number, m.code AS material_code, m.name AS material_name, m.unit, m.controlled, l.status, l.expiry_date,
       l.location, l.supplier_name, l.received_at, stock.balance(l.id) AS balance,
       l.expiry_date < current_date AS expired, l.received_by
  FROM stock.lot l JOIN stock.material m ON m.id = l.material_id
 WHERE (NOT CAST(:open_only AS boolean) OR stock.balance(l.id) > 0)
   AND (CAST(:search AS text) IS NULL OR l.number ILIKE '%' || CAST(:search AS text) || '%'
        OR m.code ILIKE '%' || CAST(:search AS text) || '%' OR l.supplier_lot = CAST(:search AS text))
 ORDER BY l.received_at DESC LIMIT 500

-- name: get_lot
SELECT l.*, m.code AS material_code, m.name AS material_name, m.unit, m.controlled, m.kind AS material_kind, m.gtin,
       stock.balance(l.id) AS balance, l.expiry_date < current_date AS expired,
       ur.full_name AS received_by_name, ud.full_name AS decided_by_name
  FROM stock.lot l
  JOIN stock.material m ON m.id = l.material_id
  JOIN core.app_user ur ON ur.id = l.received_by
  LEFT JOIN core.app_user ud ON ud.id = l.decided_by
 WHERE l.id = :record_id

-- name: lot_by_number
SELECT l.*, m.code AS material_code, m.unit FROM stock.lot l JOIN stock.material m ON m.id = l.material_id WHERE l.number = :number

-- name: decide_lot
UPDATE stock.lot SET status = :status, status_reason = :status_reason, release_basis = :release_basis,
       decided_by = :user_id, signature_id = :signature_id
 WHERE id = :record_id AND row_version = :row_version
RETURNING row_version

-- name: move_lot
UPDATE stock.lot SET location = :location WHERE id = :record_id AND row_version = :row_version
RETURNING row_version

-- name: lot_movements
SELECT mv.id, mv.kind, mv.quantity, mv.location, mv.reference, mv.reason, mv.at, u.full_name AS by_name, mv.by_id,
       mv.needs_witness, mv.witnessed_at, w.full_name AS witness_name,
       sum(mv.quantity) OVER (ORDER BY mv.at, mv.id) AS balance_after
  FROM stock.movement mv JOIN core.app_user u ON u.id = mv.by_id LEFT JOIN core.app_user w ON w.id = mv.witness_id
 WHERE mv.lot_id = :record_id ORDER BY mv.at, mv.id

-- name: get_movement
SELECT mv.*, l.number AS lot_number FROM stock.movement mv JOIN stock.lot l ON l.id = mv.lot_id
 WHERE mv.id = :child_id AND mv.lot_id = :record_id

-- name: witness_movement
UPDATE stock.movement SET witness_id = :user_id, witness_signature = :signature_id
 WHERE id = :child_id AND needs_witness AND witnessed_at IS NULL
RETURNING id

-- name: movements_to_witness
SELECT mv.id, mv.kind, mv.quantity, l.id AS lot_id, l.number AS lot_number, m.name AS material_name, u.full_name AS by_name
  FROM stock.movement mv JOIN stock.lot l ON l.id = mv.lot_id JOIN stock.material m ON m.id = l.material_id
  JOIN core.app_user u ON u.id = mv.by_id
 WHERE mv.needs_witness AND mv.witnessed_at IS NULL AND mv.by_id <> :user_id
 ORDER BY mv.at

-- name: add_count
INSERT INTO stock.stock_count (lot_id, counted_qty, system_qty, counted_by)
VALUES (:record_id, :counted_qty, 0, :counted_by)
RETURNING id, status, system_qty

-- name: lot_counts
SELECT c.id, c.system_qty, c.counted_qty, c.counted_qty - c.system_qty AS difference, c.status, c.counted_at,
       uc.full_name AS counted_by_name, c.counted_by, c.reason, ua.full_name AS approved_by_name, c.row_version
  FROM stock.stock_count c JOIN core.app_user uc ON uc.id = c.counted_by LEFT JOIN core.app_user ua ON ua.id = c.approved_by
 WHERE c.lot_id = :record_id ORDER BY c.counted_at DESC

-- name: get_count
SELECT * FROM stock.stock_count WHERE id = :child_id AND lot_id = :record_id

-- name: resolve_count
UPDATE stock.stock_count SET status = :status, approved_by = :user_id, reason = :reason
 WHERE id = :child_id AND status = 'open' AND row_version = :row_version
RETURNING row_version

-- name: counts_to_resolve
SELECT c.id, l.id AS lot_id, l.number AS lot_number, c.counted_qty - c.system_qty AS difference, u.full_name AS counted_by_name
  FROM stock.stock_count c JOIN stock.lot l ON l.id = c.lot_id JOIN core.app_user u ON u.id = c.counted_by
 WHERE c.status = 'open' AND c.counted_by <> :user_id ORDER BY c.counted_at

-- name: create_dispatch
INSERT INTO stock.dispatch (number, customer, order_ref, material_id, quantity, created_by)
VALUES (:number, :customer, :order_ref, :material_id, :quantity, :created_by)
RETURNING id, number

-- name: list_dispatches
SELECT d.id, d.number, d.customer, d.order_ref, m.code AS material_code, m.name AS material_name, d.quantity, m.unit, d.status,
       (SELECT coalesce(sum(quantity), 0) FROM stock.dispatch_line x WHERE x.dispatch_id = d.id) AS picked
  FROM stock.dispatch d JOIN stock.material m ON m.id = d.material_id
 WHERE (NOT CAST(:open_only AS boolean) OR d.status = 'open')
   AND (CAST(:search AS text) IS NULL OR d.number ILIKE '%' || CAST(:search AS text) || '%'
        OR d.customer ILIKE '%' || CAST(:search AS text) || '%')
 ORDER BY d.number DESC LIMIT 500

-- name: get_dispatch
SELECT d.*, m.code AS material_code, m.name AS material_name, m.unit, m.gtin, uc.full_name AS created_by_name, us.full_name AS shipped_by_name,
       (SELECT coalesce(sum(quantity), 0) FROM stock.dispatch_line x WHERE x.dispatch_id = d.id) AS picked
  FROM stock.dispatch d JOIN stock.material m ON m.id = d.material_id
  JOIN core.app_user uc ON uc.id = d.created_by LEFT JOIN core.app_user us ON us.id = d.shipped_by
 WHERE d.id = :record_id

-- name: dispatch_lines
SELECT x.id, x.lot_id, l.number AS lot_number, l.expiry_date, x.quantity, x.movement_id
  FROM stock.dispatch_line x JOIN stock.lot l ON l.id = x.lot_id WHERE x.dispatch_id = :record_id ORDER BY l.expiry_date

-- name: fefo_lots
SELECT l.id, l.number, l.expiry_date, stock.balance(l.id) - coalesce((SELECT sum(x.quantity) FROM stock.dispatch_line x
         JOIN stock.dispatch d ON d.id = x.dispatch_id WHERE x.lot_id = l.id AND d.status = 'open'), 0) AS free
  FROM stock.lot l
 WHERE l.material_id = :material_id AND l.status = 'released' AND l.expiry_date >= current_date
 ORDER BY l.expiry_date, l.received_at

-- name: add_dispatch_line
INSERT INTO stock.dispatch_line (dispatch_id, lot_id, quantity) VALUES (:record_id, :lot_id, :quantity) RETURNING id

-- name: set_line_movement
UPDATE stock.dispatch_line SET movement_id = :movement_id WHERE id = :child_id RETURNING id

-- name: ship_dispatch
UPDATE stock.dispatch SET status = 'shipped', shipped_by = :user_id
 WHERE id = :record_id AND status = 'open' AND row_version = :row_version
RETURNING row_version

-- name: cancel_dispatch
UPDATE stock.dispatch SET status = 'cancelled', cancel_reason = :reason
 WHERE id = :record_id AND status = 'open' AND row_version = :row_version
RETURNING row_version

-- name: dispatches_of_lot
SELECT d.number, d.customer, x.quantity, d.shipped_at
  FROM stock.dispatch_line x JOIN stock.dispatch d ON d.id = x.dispatch_id
 WHERE x.lot_id = :record_id AND d.status = 'shipped' ORDER BY d.shipped_at

-- name: lots_to_decide
SELECT l.id, l.number, m.name AS material_name, l.received_by
  FROM stock.lot l JOIN stock.material m ON m.id = l.material_id
 WHERE l.status = 'quarantine' AND l.received_by <> :user_id ORDER BY l.received_at
