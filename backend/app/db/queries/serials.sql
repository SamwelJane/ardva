-- Serial numbers of finished packs (0018) and the shipments a recall needs.

-- name: add_serials
WITH ins AS (
  INSERT INTO stock.serial (lot_id, gtin, serial, created_by)
  SELECT :record_id, :gtin, s, :user_id FROM unnest(CAST(:serials AS text[])) s
  RETURNING id)
SELECT count(*) FROM ins

-- name: serial_counts
SELECT count(*) AS total, count(*) FILTER (WHERE status = 'commissioned') AS commissioned,
       count(*) FILTER (WHERE status = 'shipped') AS shipped, count(*) FILTER (WHERE status = 'decommissioned') AS decommissioned
  FROM stock.serial WHERE lot_id = :record_id

-- name: lot_serials
SELECT s.id, s.serial, s.gtin, s.status, s.reason, s.created_at, s.changed_at, d.number AS dispatch_number, u.full_name AS changed_by_name
  FROM stock.serial s LEFT JOIN stock.dispatch d ON d.id = s.dispatch_id LEFT JOIN core.app_user u ON u.id = s.changed_by
 WHERE s.lot_id = :record_id
 ORDER BY s.created_at, s.serial
 LIMIT 500

-- name: decommission_serial
UPDATE stock.serial SET status = 'decommissioned', reason = :reason, changed_by = :user_id
 WHERE lot_id = :record_id AND serial = :serial AND status = 'commissioned'
RETURNING row_version

-- name: ship_serials
WITH pick AS (
  SELECT id FROM stock.serial WHERE lot_id = :lot_id AND status = 'commissioned' ORDER BY created_at, serial LIMIT :quantity FOR UPDATE),
upd AS (
  UPDATE stock.serial s SET status = 'shipped', dispatch_id = :record_id, changed_by = :user_id FROM pick WHERE s.id = pick.id
  RETURNING s.id)
SELECT count(*) FROM upd

-- name: dispatch_serials
SELECT s.serial, s.gtin, l.number AS lot_number FROM stock.serial s JOIN stock.lot l ON l.id = s.lot_id
 WHERE s.dispatch_id = :record_id ORDER BY l.number, s.serial LIMIT 2000

-- name: verify_serial
SELECT s.serial, s.gtin, s.status, l.number AS lot_number, l.expiry_date, l.status AS lot_status, m.name AS product,
       l.expiry_date < current_date AS expired
  FROM stock.serial s JOIN stock.lot l ON l.id = s.lot_id JOIN stock.material m ON m.id = l.material_id
 WHERE s.gtin = :gtin AND s.serial = :serial

-- name: shipments_of_batches
SELECT d.customer, CASE WHEN l.number = ANY (CAST(:batches AS text[])) THEN l.number ELSE l.supplier_lot END AS batch,
       sum(x.quantity) AS quantity
  FROM stock.dispatch_line x JOIN stock.dispatch d ON d.id = x.dispatch_id JOIN stock.lot l ON l.id = x.lot_id
 WHERE d.status = 'shipped' AND (l.number = ANY (CAST(:batches AS text[])) OR l.supplier_lot = ANY (CAST(:batches AS text[])))
 GROUP BY 1, 2
 ORDER BY 1, 2
