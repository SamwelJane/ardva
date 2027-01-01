-- Warehouse, second part: the controls hold in the database itself, whatever a program asks for.
\set ON_ERROR_STOP 1
\pset tuples_only on
\pset format unaligned
\ir helpers.sql

SET ROLE ardva_platform;
INSERT INTO tst.var VALUES ('t', core.provision_tenant('ALPHA', 'Demo Company Alpha (test)', 'cloud', 'pharma', 'Africa/Nairobi', true, 'admin.alpha', 'Alpha Admin', 'a@alpha.test', 'scrypt$x', 'Test Staff'));
INSERT INTO tst.var VALUES ('t2', core.provision_tenant('BETA', 'Demo Company Beta (test)', 'cloud', 'pharma', 'Africa/Nairobi', true, 'admin.beta', 'Beta Admin', 'b@beta.test', 'scrypt$x', 'Test Staff'));
SELECT tst.raises('SELECT * FROM stock.customer', 'permission denied', 'platform console cannot read customers');
SELECT tst.raises('SELECT * FROM stock.purchase_order', 'permission denied', 'platform console cannot read purchase orders');
RESET ROLE;
SET ROLE ardva_app;
SELECT set_config('app.tenant_id', tst.v('t'), false);
INSERT INTO tst.var SELECT 'a', id::text FROM core.app_user WHERE username = 'admin.alpha';
SELECT set_config('app.user_id', tst.v('a'), false), set_config('app.reason', 'Test', false);
SELECT tst.ok(core.add_module_roles('warehouse') = 9, 'nine warehouse roles');
INSERT INTO core.app_user (username, full_name, password_hash) VALUES ('bea.one', 'Bea', 'scrypt$a');
INSERT INTO tst.var SELECT 'b', id::text FROM core.app_user WHERE username = 'bea.one';
CREATE FUNCTION pg_temp.as_user(k text) RETURNS void LANGUAGE sql AS $$ SELECT set_config('app.user_id', tst.v(k), false) $$;
CREATE FUNCTION pg_temp.sig(tbl text, rec text, meaning text) RETURNS uuid LANGUAGE sql AS $$
  INSERT INTO core.e_signature (record_table, record_id, record_version, meaning, signer_user_id, signer_username, signer_name, content_sha256, auth_method)
  VALUES (tbl, rec, (SELECT count(*) + 1 FROM core.e_signature), meaning, core.current_user_id(), '', '', repeat('a', 64), 'password') RETURNING id $$;

-- ---- locations
INSERT INTO stock.material (code, name, kind, unit, storage, shelf_life_months, controlled, created_by) VALUES ('RAW-1', 'Raw one', 'excipient', 'kg', '', 24, false, core.current_user_id());
INSERT INTO tst.var SELECT 'm', id::text FROM stock.material;
INSERT INTO stock.location (code, name, zone, created_by) VALUES ('Q-01', 'Quarantine', 'quarantine', core.current_user_id()), ('A-01', 'Released', 'released', core.current_user_id()), ('R-01', 'Rejects', 'rejected', core.current_user_id());
SELECT tst.raises($$INSERT INTO stock.location (code, name, zone, created_by) VALUES ('X-1', 'Else', 'general', tst.v('b')::uuid)$$, 'signed-in person', 'a location is set up in one''s own name');
CREATE FUNCTION pg_temp.lot(n text, loc text) RETURNS void LANGUAGE sql AS $$
  INSERT INTO stock.lot (number, material_id, supplier_name, supplier_lot, received_qty, received_by, expiry_date, location) VALUES (n, tst.v('m')::uuid, 'S', 'S1', 100, core.current_user_id(), current_date + 400, loc);
  INSERT INTO stock.movement (lot_id, kind, quantity, by_id) SELECT id, 'receipt', 100, core.current_user_id() FROM stock.lot WHERE number = n;
  INSERT INTO tst.var SELECT n, id::text FROM stock.lot WHERE number = n $$;
SELECT tst.raises($$SELECT pg_temp.lot('L0', 'NOWHERE')$$, 'register', 'a lot is kept in a registered location');
SELECT tst.raises($$SELECT pg_temp.lot('L0', 'A-01')$$, '.', 'a lot in quarantine is not received among released stock');
SELECT pg_temp.lot('L1', 'Q-01');
SELECT tst.raises($$UPDATE stock.location SET zone = 'released' WHERE code = 'Q-01'$$, '.', 'the zone of a location with stock does not change');
SELECT tst.raises($$INSERT INTO stock.movement (lot_id, kind, quantity, by_id) VALUES (tst.v('L1')::uuid, 'issue', -1, core.current_user_id())$$, 'released', 'stock in quarantine is not issued');
SELECT tst.raises(format($$UPDATE stock.lot SET status = 'released', decided_by = core.current_user_id(), signature_id = %L WHERE number = 'L1'$$, pg_temp.sig('stock.lot', tst.v('L1'), 'released')), '.', 'the receiver does not release the lot');
SELECT pg_temp.as_user('b');
UPDATE stock.lot SET status = 'released', decided_by = core.current_user_id(), release_basis = 'Certificate', signature_id = pg_temp.sig('stock.lot', tst.v('L1'), 'released') WHERE number = 'L1';
UPDATE stock.lot SET location = 'A-01' WHERE number = 'L1';
SELECT tst.ok((SELECT available = 100 AND reserved = 0 FROM stock.position WHERE lot_id = tst.v('L1')::uuid), 'a released lot is available');

-- ---- requisitions and reservations
SELECT pg_temp.as_user('a');
INSERT INTO stock.requisition (number, purpose, needed_on, requested_by) VALUES ('MRQ-1', 'laboratory', current_date, core.current_user_id());
INSERT INTO tst.var SELECT 'r', id::text FROM stock.requisition;
INSERT INTO stock.requisition_line (requisition_id, material_id, quantity) VALUES (tst.v('r')::uuid, tst.v('m')::uuid, 60);
INSERT INTO tst.var SELECT 'rl', id::text FROM stock.requisition_line;
SELECT tst.raises(format($$UPDATE stock.requisition SET status = 'approved', approved_by = core.current_user_id(), signature_id = %L$$, pg_temp.sig('stock.requisition', tst.v('r'), 'approved')), 'other than its requester', 'nobody approves their own requisition');
SELECT tst.raises($$INSERT INTO stock.reservation (line_id, lot_id, quantity, created_by) VALUES (tst.v('rl')::uuid, tst.v('L1')::uuid, 10, core.current_user_id())$$, 'approved requisition', 'nothing is reserved before approval');
SELECT pg_temp.as_user('b');
SELECT tst.raises($$UPDATE stock.requisition SET status = 'approved', approved_by = core.current_user_id()$$, 'signature', 'approval needs a signature');
UPDATE stock.requisition SET status = 'approved', approved_by = core.current_user_id(), signature_id = pg_temp.sig('stock.requisition', tst.v('r'), 'approved');
SELECT tst.raises($$INSERT INTO stock.reservation (line_id, lot_id, quantity, created_by) VALUES (tst.v('rl')::uuid, tst.v('L1')::uuid, 61, core.current_user_id())$$, 'more is reserved than was approved', 'no more is reserved than approved');
INSERT INTO stock.reservation (line_id, lot_id, quantity, created_by) VALUES (tst.v('rl')::uuid, tst.v('L1')::uuid, 60, core.current_user_id());
SELECT tst.raises($$INSERT INTO stock.movement (lot_id, kind, quantity, reference, by_id) VALUES (tst.v('L1')::uuid, 'issue', -41, 'X', core.current_user_id())$$, 'reserved', 'reserved stock is not issued to somebody else');
INSERT INTO stock.movement (lot_id, kind, quantity, reference, by_id) VALUES (tst.v('L1')::uuid, 'issue', -40, 'X', core.current_user_id());
SELECT tst.raises($$INSERT INTO stock.movement (lot_id, kind, quantity, reason, by_id) VALUES (tst.v('L1')::uuid, 'return', 41, 'Back', core.current_user_id())$$, 'more comes back', 'no more comes back than went out');
SELECT tst.raises($$INSERT INTO stock.movement (lot_id, kind, quantity, by_id) VALUES (tst.v('L1')::uuid, 'adjustment', -1, core.current_user_id())$$, 'reason', 'an adjustment gives its reason');
SELECT tst.raises($$UPDATE stock.movement SET quantity = -1 WHERE kind = 'issue'$$, '.', 'a movement is never rewritten');
SELECT tst.raises('DELETE FROM stock.requisition', '.', 'a requisition is never deleted');

-- ---- money, customers, sales
SELECT pg_temp.as_user('a');
INSERT INTO stock.customer (number, name, kind, address, licence_expiry, proposed_by) VALUES ('CUS-1', 'City Pharmacy', 'pharmacy', 'Main road', current_date + 100, core.current_user_id());
INSERT INTO tst.var SELECT 'c', id::text FROM stock.customer;
SELECT tst.raises($$INSERT INTO stock.sales_order (number, customer_id, requested_on, deliver_to, currency, created_by) VALUES ('SO-1', tst.v('c')::uuid, current_date, 'Main road', 'KES', core.current_user_id())$$, 'currency', 'no amounts before the currency is chosen');
SELECT tst.raises(format($$UPDATE stock.customer SET status = 'approved', approved_by = core.current_user_id(), approval_basis = 'Licence seen today', next_review = current_date + 300, signature_id = %L$$, pg_temp.sig('stock.customer', tst.v('c'), 'approved')), 'other than', 'nobody approves the customer they proposed');
INSERT INTO stock.setting (currency) VALUES ('KES');
INSERT INTO stock.sales_order (number, customer_id, requested_on, deliver_to, currency, created_by) VALUES ('SO-1', tst.v('c')::uuid, current_date, 'Main road', 'KES', core.current_user_id());
INSERT INTO tst.var SELECT 'so', id::text FROM stock.sales_order;
SELECT tst.raises($$INSERT INTO stock.sales_line (order_id, material_id, quantity, unit_price) VALUES (tst.v('so')::uuid, tst.v('m')::uuid, 1, 1)$$, 'finished product', 'raw material is not sold');
SELECT pg_temp.as_user('b');
SELECT tst.raises(format($$UPDATE stock.sales_order SET status = 'approved', approved_by = core.current_user_id(), signature_id = %L$$, pg_temp.sig('stock.sales_order', tst.v('so'), 'approved')), 'customer is not approved', 'no order is approved for a customer that is not');
UPDATE stock.customer SET status = 'approved', approved_by = core.current_user_id(), approval_basis = 'Licence seen today', next_review = current_date + 300, signature_id = pg_temp.sig('stock.customer', tst.v('c'), 'approved');
UPDATE stock.sales_order SET status = 'approved', approved_by = core.current_user_id(), signature_id = pg_temp.sig('stock.sales_order', tst.v('so'), 'approved');
SELECT tst.raises($$UPDATE stock.sales_order SET deliver_to = 'Elsewhere'$$, '.', 'an approved order stays as entered');

-- ---- one company never sees another's records; the audit trail is whole
SELECT set_config('app.tenant_id', tst.v('t2'), false);
SELECT tst.ok((SELECT count(*) FROM stock.customer) + (SELECT count(*) FROM stock.location) + (SELECT count(*) FROM stock.requisition) + (SELECT count(*) FROM stock.sales_order) + (SELECT count(*) FROM stock.position) = 0,
  'another company sees none of it');
SELECT set_config('app.tenant_id', tst.v('t'), false);
SELECT tst.ok((SELECT count(DISTINCT table_name) >= 6 FROM audit.audit_event WHERE table_name IN ('stock.location', 'stock.requisition', 'stock.reservation', 'stock.customer', 'stock.sales_order', 'stock.setting')), 'every kind is in the audit trail');
SELECT tst.ok((SELECT ok FROM audit.verify_chain(core.current_tenant())), 'the audit chain verifies');
RESET ROLE;

\ir report.sql
