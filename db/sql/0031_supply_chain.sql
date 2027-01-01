-- 0031_supply_chain.sql
-- Warehouse, materials and sales, second part. Around the lots, movements, counts and dispatches of 0016:
--   setting            the company's currency and three switches (purchase order, requisition, sales order needed)
--   location           register of storage locations: zone, storage class, restricted, capacity, monitoring point
--   material_source    suppliers approved for a material, signed by QA
--   goods_receipt      a delivery with its lots, inspected by a second person before any of its lots is released
--   requisition        material requested, approved, reserved first expiry first, issued, returned, reconciled
--   purchase_request, purchase_order   asked for, ordered, approved with a signature, received against its lines
--   stocktake          a blind count of an area, made of the counts of 0016
--   customer, price, quotation, sales_order   who may be supplied, at what price; an order is fulfilled by dispatches
--   invoice, payment   for a shipped dispatch; not a ledger
--   document_link      controlled documents for a task, a material or a location
-- It also closes ways around the rules of 0016: a return is never more than was issued, issue leaves reserved stock
-- alone, a lot is locked while it is moved, a supplier the register does not approve cannot deliver, and material past
-- its retest date is not used. A rejected lot can now be moved (to the store for rejected goods). Existing records are not changed. Run as ardva_owner.

INSERT INTO platform.permission (code, module_code, description) VALUES
  ('trade.read',          'warehouse', 'See purchase and sales prices, stock value and invoices'),
  ('location.manage',     'warehouse', 'Set up storage locations and link procedures'),
  ('source.approve',      'warehouse', 'Approve suppliers for a material (QA)'),
  ('requisition.create',  'warehouse', 'Request material from the warehouse'),
  ('requisition.approve', 'warehouse', 'Approve material requisitions made by others'),
  ('purchase.request',    'warehouse', 'Ask for material to be bought'),
  ('purchase.manage',     'warehouse', 'Write purchase orders'),
  ('purchase.approve',    'warehouse', 'Approve purchase requests and orders written by others'),
  ('customer.manage',     'warehouse', 'Propose customers and keep their details'),
  ('customer.approve',    'warehouse', 'Approve and suspend customers (QA)'),
  ('sales.manage',        'warehouse', 'Write quotations and sales orders'),
  ('sales.approve',       'warehouse', 'Approve sales orders written by others'),
  ('price.manage',        'warehouse', 'Set sales prices'),
  ('invoice.manage',      'warehouse', 'Issue invoices and record payments'),
  ('supply.settings',     'warehouse', 'Set the currency and which orders are needed');

UPDATE platform.role_template SET permissions = permissions || ARRAY['purchase.request'] WHERE code = 'warehouse_operator';
UPDATE platform.role_template SET permissions = permissions || ARRAY['location.manage', 'purchase.request', 'requisition.approve'] WHERE code = 'material_controller';
UPDATE platform.role_template SET permissions = permissions || ARRAY['source.approve', 'customer.approve'] WHERE code = 'qa_lot_release';
INSERT INTO platform.role_template (code, name, description, permissions, module_code) VALUES
  ('material_requester', 'Material requester', 'Requests material from the warehouse', ARRAY['stock.read', 'requisition.create'], 'warehouse'),
  ('purchasing_officer', 'Purchasing officer', 'Writes purchase orders', ARRAY['stock.read', 'trade.read', 'purchase.request', 'purchase.manage'], 'warehouse'),
  ('sales_officer', 'Sales officer', 'Keeps customers, quotations and sales orders', ARRAY['stock.read', 'trade.read', 'customer.manage', 'sales.manage'], 'warehouse'),
  ('invoicing_officer', 'Invoicing officer', 'Issues invoices and records payments', ARRAY['stock.read', 'trade.read', 'invoice.manage'], 'warehouse'),
  ('supply_manager', 'Supply manager', 'Approves purchase and sales orders, sets prices and supply rules',
     ARRAY['stock.read', 'trade.read', 'purchase.approve', 'requisition.approve', 'sales.approve', 'price.manage', 'supply.settings'], 'warehouse');

-- ---- tables --------------------------------------------------------------------------------------
CREATE TABLE stock.setting (
  tenant_id               uuid PRIMARY KEY DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  currency                text CHECK (currency ~ '^[A-Z]{3}$'),  -- no default: money is not recorded before it is set
  require_purchase_order  boolean NOT NULL DEFAULT false,
  require_requisition     boolean NOT NULL DEFAULT false,
  require_sales_order     boolean NOT NULL DEFAULT false,
  over_receipt_pct        numeric(4, 1) NOT NULL DEFAULT 0 CHECK (over_receipt_pct BETWEEN 0 AND 20),
  updated_at              timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version             integer NOT NULL DEFAULT 1
);

CREATE TABLE stock.location (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id      uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  code           text NOT NULL CHECK (code ~ '^[A-Z0-9][A-Z0-9.-]{0,29}$'),
  name           text NOT NULL CHECK (length(btrim(name)) >= 2),
  zone           text NOT NULL CHECK (zone IN ('general', 'quarantine', 'released', 'rejected', 'returns', 'dispatch')),
  storage_class  text CHECK (storage_class IN ('ambient', 'cool', 'cold', 'frozen')),
  restricted     boolean NOT NULL DEFAULT false,
  capacity       integer CHECK (capacity > 0),            -- lots that fit
  point_id       uuid REFERENCES eng.monitoring_point (id),
  active         boolean NOT NULL DEFAULT true,
  created_by     uuid NOT NULL REFERENCES core.app_user (id),
  updated_at     timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version    integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, code)
);

ALTER TABLE stock.material
  ADD COLUMN category        text NOT NULL DEFAULT '',
  ADD COLUMN description     text NOT NULL DEFAULT '',
  ADD COLUMN storage_class   text CHECK (storage_class IN ('ambient', 'cool', 'cold', 'frozen')),
  ADD COLUMN min_stock       numeric(14, 3) CHECK (min_stock >= 0),
  ADD COLUMN reorder_level   numeric(14, 3) CHECK (reorder_level >= 0),
  ADD COLUMN max_stock       numeric(14, 3) CHECK (max_stock > 0),
  ADD COLUMN lead_time_days  smallint CHECK (lead_time_days BETWEEN 0 AND 730),
  ADD CONSTRAINT material_levels CHECK (coalesce(min_stock, 0) <= coalesce(reorder_level, max_stock, min_stock, 0)
                                    AND (reorder_level IS NULL OR max_stock IS NULL OR reorder_level <= max_stock));

CREATE TABLE stock.material_source (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id     uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  material_id   uuid NOT NULL REFERENCES stock.material (id),
  supplier_id   uuid NOT NULL REFERENCES quality.supplier (id),
  manufacturer  text NOT NULL DEFAULT '',
  status        text NOT NULL DEFAULT 'proposed' CHECK (status IN ('proposed', 'approved', 'withdrawn')),
  proposed_by   uuid NOT NULL REFERENCES core.app_user (id),
  approved_by   uuid REFERENCES core.app_user (id),
  approved_at   timestamptz,
  signature_id  uuid REFERENCES core.e_signature (id),
  reason        text,
  updated_at    timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version   integer NOT NULL DEFAULT 1
);
CREATE UNIQUE INDEX material_source_one ON stock.material_source (tenant_id, material_id, supplier_id) WHERE status <> 'withdrawn';

CREATE TABLE stock.purchase_request (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id      uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  number         text NOT NULL,
  material_id    uuid NOT NULL REFERENCES stock.material (id),
  quantity       numeric(14, 3) NOT NULL CHECK (quantity > 0),
  needed_on      date NOT NULL,
  justification  text NOT NULL CHECK (length(btrim(justification)) >= 3),
  status         text NOT NULL DEFAULT 'requested' CHECK (status IN ('requested', 'approved', 'ordered', 'rejected', 'cancelled')),
  requested_by   uuid NOT NULL REFERENCES core.app_user (id),
  requested_at   timestamptz NOT NULL DEFAULT clock_timestamp(),
  decided_by     uuid REFERENCES core.app_user (id),
  decided_at     timestamptz,
  decision_note  text,
  updated_at     timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version    integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, number)
);

CREATE TABLE stock.purchase_order (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id     uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  number        text NOT NULL,
  supplier_id   uuid NOT NULL REFERENCES quality.supplier (id),
  expected_on   date NOT NULL,
  terms         text NOT NULL DEFAULT '',
  currency      text NOT NULL CHECK (currency ~ '^[A-Z]{3}$'),
  status        text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'submitted', 'approved', 'received', 'closed', 'cancelled')),
  created_by    uuid NOT NULL REFERENCES core.app_user (id),
  created_at    timestamptz NOT NULL DEFAULT clock_timestamp(),
  approved_by   uuid REFERENCES core.app_user (id),
  approved_at   timestamptz,
  signature_id  uuid REFERENCES core.e_signature (id),
  note          text,     -- why it was returned, closed short or cancelled
  updated_at    timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version   integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, number)
);
CREATE TABLE stock.purchase_line (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id    uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  order_id     uuid NOT NULL REFERENCES stock.purchase_order (id),
  request_id   uuid REFERENCES stock.purchase_request (id),
  material_id  uuid NOT NULL REFERENCES stock.material (id),
  quantity     numeric(14, 3) NOT NULL CHECK (quantity > 0),
  unit_price   numeric(14, 4) NOT NULL CHECK (unit_price >= 0),
  withdrawn    boolean NOT NULL DEFAULT false             -- replaced while the order was a draft
);
CREATE INDEX purchase_line_order ON stock.purchase_line (order_id);

CREATE TABLE stock.goods_receipt (
  id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id         uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  number            text NOT NULL,
  order_id          uuid REFERENCES stock.purchase_order (id),
  supplier_id       uuid REFERENCES quality.supplier (id),
  supplier_name     text NOT NULL CHECK (length(btrim(supplier_name)) >= 2),
  delivery_note     text NOT NULL DEFAULT '',
  vehicle           text NOT NULL DEFAULT '',
  arrival_temp      numeric(5, 1),
  status            text NOT NULL DEFAULT 'received' CHECK (status IN ('received', 'inspected')),
  received_by       uuid NOT NULL REFERENCES core.app_user (id),
  received_at       timestamptz NOT NULL DEFAULT clock_timestamp(),
  packaging_intact  boolean, labels_match boolean, quantity_right boolean, certificate_received boolean, transport_right boolean,
  inspection_note   text,
  deviation_ref     text,
  inspected_by      uuid REFERENCES core.app_user (id),
  inspected_at      timestamptz,
  updated_at        timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version       integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, number)
);

CREATE TABLE stock.requisition (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id     uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  number        text NOT NULL,
  purpose       text NOT NULL CHECK (purpose IN ('production', 'packing', 'laboratory', 'development', 'maintenance', 'other')),
  batch_ref     text,
  needed_on     date NOT NULL,
  note          text NOT NULL DEFAULT '',
  status        text NOT NULL DEFAULT 'requested' CHECK (status IN ('requested', 'approved', 'closed', 'rejected', 'cancelled')),
  requested_by  uuid NOT NULL REFERENCES core.app_user (id),
  requested_at  timestamptz NOT NULL DEFAULT clock_timestamp(),
  approved_by   uuid REFERENCES core.app_user (id),
  approved_at   timestamptz,
  signature_id  uuid REFERENCES core.e_signature (id),
  decision_note text,
  closed_by     uuid REFERENCES core.app_user (id),
  closed_at     timestamptz,
  close_note    text,
  updated_at    timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version   integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, number),
  CHECK (purpose NOT IN ('production', 'packing') OR batch_ref IS NOT NULL)
);
CREATE TABLE stock.requisition_line (
  id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id       uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  requisition_id  uuid NOT NULL REFERENCES stock.requisition (id),
  material_id     uuid NOT NULL REFERENCES stock.material (id),
  quantity        numeric(14, 3) NOT NULL CHECK (quantity > 0),
  UNIQUE (tenant_id, requisition_id, material_id)
);
CREATE TABLE stock.reservation (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id    uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  line_id      uuid NOT NULL REFERENCES stock.requisition_line (id),
  lot_id       uuid NOT NULL REFERENCES stock.lot (id),
  quantity     numeric(14, 3) NOT NULL CHECK (quantity > 0),
  issued       numeric(14, 3) NOT NULL DEFAULT 0 CHECK (issued >= 0),
  released     boolean NOT NULL DEFAULT false,            -- given back without being issued
  created_by   uuid NOT NULL REFERENCES core.app_user (id),
  created_at   timestamptz NOT NULL DEFAULT clock_timestamp(),
  CHECK (issued <= quantity)
);
CREATE INDEX reservation_lot ON stock.reservation (lot_id) WHERE NOT released;
CREATE INDEX reservation_line ON stock.reservation (line_id);

ALTER TABLE stock.lot
  ADD COLUMN receipt_id           uuid REFERENCES stock.goods_receipt (id),
  ADD COLUMN purchase_line_id     uuid REFERENCES stock.purchase_line (id),
  ADD COLUMN supplier_id          uuid REFERENCES quality.supplier (id),
  ADD COLUMN unit_cost            numeric(14, 4) CHECK (unit_cost >= 0),
  ADD COLUMN containers           integer CHECK (containers > 0),
  ADD COLUMN manufactured_on      date,
  ADD COLUMN retest_date          date,
  ADD COLUMN retested_at          timestamptz,
  ADD COLUMN parent_lot_id        uuid REFERENCES stock.lot (id),
  ADD COLUMN requisition_line_id  uuid REFERENCES stock.requisition_line (id),
  ADD COLUMN return_id            uuid REFERENCES quality.product_return (id);
CREATE INDEX lot_receipt ON stock.lot (receipt_id) WHERE receipt_id IS NOT NULL;
CREATE INDEX lot_purchase_line ON stock.lot (purchase_line_id) WHERE purchase_line_id IS NOT NULL;
CREATE INDEX lot_parent ON stock.lot (parent_lot_id) WHERE parent_lot_id IS NOT NULL;
CREATE INDEX lot_supplier_lot ON stock.lot (tenant_id, supplier_lot);
ALTER TABLE stock.movement ADD COLUMN requisition_line_id uuid REFERENCES stock.requisition_line (id);
CREATE INDEX movement_issued_for ON stock.movement (tenant_id, upper(btrim(reference))) WHERE kind = 'issue';
CREATE INDEX movement_requisition ON stock.movement (requisition_line_id) WHERE requisition_line_id IS NOT NULL;

CREATE TABLE stock.stocktake (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id    uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  number       text NOT NULL,
  scope        text NOT NULL CHECK (length(btrim(scope)) >= 2),
  status       text NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'closed', 'cancelled')),
  created_by   uuid NOT NULL REFERENCES core.app_user (id),
  created_at   timestamptz NOT NULL DEFAULT clock_timestamp(),
  closed_by    uuid REFERENCES core.app_user (id),
  closed_at    timestamptz,
  close_note   text,
  updated_at   timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version  integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, number)
);
CREATE TABLE stock.stocktake_line (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id     uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  stocktake_id  uuid NOT NULL REFERENCES stock.stocktake (id),
  lot_id        uuid NOT NULL REFERENCES stock.lot (id),
  count_id      uuid REFERENCES stock.stock_count (id),
  UNIQUE (tenant_id, stocktake_id, lot_id)
);

CREATE TABLE stock.customer (
  id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id        uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  number           text NOT NULL,
  name             text NOT NULL CHECK (length(btrim(name)) >= 2),
  kind             text NOT NULL CHECK (kind IN ('wholesaler', 'pharmacy', 'hospital', 'government', 'export', 'other')),
  address          text NOT NULL CHECK (length(btrim(address)) >= 3),
  contact          text NOT NULL DEFAULT '',
  licence_no       text NOT NULL DEFAULT '',
  licence_expiry   date,
  payment_days     smallint NOT NULL DEFAULT 30 CHECK (payment_days BETWEEN 0 AND 365),
  status           text NOT NULL DEFAULT 'proposed' CHECK (status IN ('proposed', 'approved', 'suspended')),
  proposed_by      uuid NOT NULL REFERENCES core.app_user (id),
  approval_basis   text,
  approved_by      uuid REFERENCES core.app_user (id),
  approved_at      timestamptz,
  next_review      date,
  suspended_reason text,
  signature_id     uuid REFERENCES core.e_signature (id),
  updated_at       timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version      integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, number)
);
CREATE UNIQUE INDEX customer_name ON stock.customer (tenant_id, lower(name));

CREATE TABLE stock.price (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id    uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  material_id  uuid NOT NULL REFERENCES stock.material (id),
  unit_price   numeric(14, 4) NOT NULL CHECK (unit_price >= 0),
  currency     text NOT NULL,
  valid_from   date NOT NULL,
  set_by       uuid NOT NULL REFERENCES core.app_user (id),
  set_at       timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX price_current ON stock.price (material_id, valid_from DESC, set_at DESC);

CREATE TABLE stock.quotation (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id     uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  number        text NOT NULL,
  customer_id   uuid NOT NULL REFERENCES stock.customer (id),
  valid_until   date NOT NULL,
  note          text NOT NULL DEFAULT '',
  currency      text NOT NULL,
  status        text NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'accepted', 'declined')),
  created_by    uuid NOT NULL REFERENCES core.app_user (id),
  created_at    timestamptz NOT NULL DEFAULT clock_timestamp(),
  decline_note  text,
  updated_at    timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version   integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, number)
);
CREATE TABLE stock.quotation_line (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id     uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  quotation_id  uuid NOT NULL REFERENCES stock.quotation (id),
  material_id   uuid NOT NULL REFERENCES stock.material (id),
  quantity      numeric(14, 3) NOT NULL CHECK (quantity > 0),
  unit_price    numeric(14, 4) NOT NULL CHECK (unit_price >= 0),
  UNIQUE (tenant_id, quotation_id, material_id)
);

CREATE TABLE stock.sales_order (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id      uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  number         text NOT NULL,
  customer_id    uuid NOT NULL REFERENCES stock.customer (id),
  quotation_id   uuid REFERENCES stock.quotation (id),
  customer_ref   text NOT NULL DEFAULT '',
  requested_on   date NOT NULL,
  deliver_to     text NOT NULL CHECK (length(btrim(deliver_to)) >= 3),
  currency       text NOT NULL,
  status         text NOT NULL DEFAULT 'submitted' CHECK (status IN ('submitted', 'approved', 'completed', 'rejected', 'cancelled')),
  created_by     uuid NOT NULL REFERENCES core.app_user (id),
  created_at     timestamptz NOT NULL DEFAULT clock_timestamp(),
  approved_by    uuid REFERENCES core.app_user (id),
  approved_at    timestamptz,
  signature_id   uuid REFERENCES core.e_signature (id),
  completed_at   timestamptz,
  note           text,     -- why it was rejected, cancelled or completed short
  updated_at     timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version    integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, number)
);
CREATE TABLE stock.sales_line (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id    uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  order_id     uuid NOT NULL REFERENCES stock.sales_order (id),
  material_id  uuid NOT NULL REFERENCES stock.material (id),
  quantity     numeric(14, 3) NOT NULL CHECK (quantity > 0),
  unit_price   numeric(14, 4) NOT NULL CHECK (unit_price >= 0),
  UNIQUE (tenant_id, order_id, material_id)
);

ALTER TABLE stock.dispatch
  ADD COLUMN customer_id     uuid REFERENCES stock.customer (id),
  ADD COLUMN sales_line_id   uuid REFERENCES stock.sales_line (id),
  ADD COLUMN packages        integer CHECK (packages > 0),
  ADD COLUMN pack_note       text,
  ADD COLUMN packed_by       uuid REFERENCES core.app_user (id),
  ADD COLUMN packed_at       timestamptz,
  ADD COLUMN carrier         text,
  ADD COLUMN vehicle         text,
  ADD COLUMN transport_note  text,
  ADD COLUMN delivered_on    date,
  ADD COLUMN delivered_to    text,
  ADD COLUMN delivery_ok     boolean,
  ADD COLUMN delivery_note   text,
  ADD COLUMN delivery_by     uuid REFERENCES core.app_user (id);
CREATE INDEX dispatch_sales_line ON stock.dispatch (sales_line_id) WHERE sales_line_id IS NOT NULL;

CREATE TABLE stock.invoice (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id    uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  number       text NOT NULL,
  dispatch_id  uuid NOT NULL REFERENCES stock.dispatch (id),
  customer_id  uuid NOT NULL REFERENCES stock.customer (id),
  issued_on    date NOT NULL DEFAULT current_date,
  due_on       date NOT NULL,
  currency     text NOT NULL,
  quantity     numeric(14, 3) NOT NULL,
  unit_price   numeric(14, 4) NOT NULL,
  tax_pct      numeric(5, 2) NOT NULL CHECK (tax_pct BETWEEN 0 AND 100),
  net          numeric(16, 2) NOT NULL,
  tax          numeric(16, 2) NOT NULL,
  total        numeric(16, 2) NOT NULL,
  status       text NOT NULL DEFAULT 'issued' CHECK (status IN ('issued', 'paid', 'void')),
  created_by   uuid NOT NULL REFERENCES core.app_user (id),
  void_reason  text,
  updated_at   timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version  integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, number)
);
CREATE UNIQUE INDEX invoice_one ON stock.invoice (tenant_id, dispatch_id) WHERE status <> 'void';
CREATE TABLE stock.payment (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id    uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  invoice_id   uuid NOT NULL REFERENCES stock.invoice (id),
  amount       numeric(16, 2) NOT NULL CHECK (amount > 0),
  paid_on      date NOT NULL,
  reference    text NOT NULL CHECK (length(btrim(reference)) >= 2),
  recorded_by  uuid NOT NULL REFERENCES core.app_user (id),
  recorded_at  timestamptz NOT NULL DEFAULT clock_timestamp()
);

CREATE TABLE stock.document_link (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id    uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  subject      text NOT NULL CHECK (subject IN ('receiving', 'storage', 'stocktaking', 'dispensing', 'dispatch', 'returns', 'material', 'location')),
  subject_id   uuid,
  document_id  uuid NOT NULL REFERENCES docs.document (id),
  active       boolean NOT NULL DEFAULT true,
  linked_by    uuid NOT NULL REFERENCES core.app_user (id),
  linked_at    timestamptz NOT NULL DEFAULT clock_timestamp(),
  CHECK ((subject IN ('material', 'location')) = (subject_id IS NOT NULL))
);
CREATE UNIQUE INDEX document_link_one ON stock.document_link
  (tenant_id, subject, coalesce(subject_id, '00000000-0000-0000-0000-000000000000'), document_id) WHERE active;

-- ---- what the rules need to know -----------------------------------------------------------------
-- Promised to an approved requisition or picked for an open order, and still on the shelf.
CREATE FUNCTION stock.reserved(p_lot uuid) RETURNS numeric
LANGUAGE sql STABLE AS $$
  SELECT coalesce((SELECT sum(r.quantity - r.issued) FROM stock.reservation r WHERE r.lot_id = p_lot AND NOT r.released), 0)
       + coalesce((SELECT sum(x.quantity) FROM stock.dispatch_line x JOIN stock.dispatch d ON d.id = x.dispatch_id
                    WHERE x.lot_id = p_lot AND d.status = 'open'), 0)
$$;
-- May be used today: released by QA, not expired, not past its retest date.
CREATE FUNCTION stock.usable(l stock.lot) RETURNS boolean
LANGUAGE sql STABLE AS $$
  SELECT l.status = 'released' AND l.expiry_date >= current_date AND coalesce(l.retest_date >= current_date, true)
$$;
CREATE FUNCTION stock.supplier_ok(p_supplier uuid) RETURNS boolean
LANGUAGE sql STABLE AS $$
  SELECT EXISTS (SELECT 1 FROM quality.supplier s WHERE s.id = p_supplier AND s.status IN ('approved', 'conditional'))
$$;
-- A material with approved sources is bought only from those.
CREATE FUNCTION stock.source_ok(p_material uuid, p_supplier uuid) RETURNS boolean
LANGUAGE sql STABLE AS $$
  SELECT NOT EXISTS (SELECT 1 FROM stock.material_source m WHERE m.material_id = p_material AND m.status = 'approved')
      OR EXISTS (SELECT 1 FROM stock.material_source m WHERE m.material_id = p_material AND m.supplier_id = p_supplier AND m.status = 'approved')
$$;
CREATE FUNCTION stock.customer_ok(p_customer uuid) RETURNS boolean
LANGUAGE sql STABLE AS $$
  SELECT EXISTS (SELECT 1 FROM stock.customer c WHERE c.id = p_customer AND c.status = 'approved'
                    AND coalesce(c.licence_expiry >= current_date, true))
$$;
-- Issued from a lot and not yet back, on one requisition line or (line null) altogether.
CREATE FUNCTION stock.still_out(p_lot uuid, p_line uuid) RETURNS numeric
LANGUAGE sql STABLE AS $$
  SELECT coalesce((SELECT -sum(m.quantity) FROM stock.movement m WHERE m.lot_id = p_lot AND m.kind IN ('issue', 'return')
                      AND (p_line IS NULL OR m.requisition_line_id = p_line)), 0)
       - coalesce((SELECT sum(c.received_qty) FROM stock.lot c WHERE c.parent_lot_id = p_lot
                      AND (p_line IS NULL OR c.requisition_line_id = p_line)), 0)
$$;

-- Each lot as it stands: physical, reserved and available quantity. The reader's own row security applies.
CREATE VIEW stock.position WITH (security_invoker = true) AS
  SELECT l.id AS lot_id, l.tenant_id, l.material_id, b.balance, r.reserved, stock.usable(l) AS usable,
         CASE WHEN stock.usable(l) THEN greatest(b.balance - r.reserved, 0) ELSE 0 END AS available
    FROM stock.lot l CROSS JOIN LATERAL (SELECT stock.balance(l.id) AS balance) b CROSS JOIN LATERAL (SELECT stock.reserved(l.id) AS reserved) r;

-- ---- rules: locations ----------------------------------------------------------------------------
-- Checked once a company has registered locations; before that a location stays free text, as in 0016.
CREATE FUNCTION stock.lot_location_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE loc stock.location; m stock.material; st text;
BEGIN
  IF TG_OP = 'UPDATE' AND NEW.location = OLD.location THEN RETURN NEW; END IF;
  IF NOT EXISTS (SELECT 1 FROM stock.location WHERE active) THEN RETURN NEW; END IF;
  NEW.location := upper(btrim(NEW.location));
  SELECT * INTO loc FROM stock.location WHERE code = NEW.location AND active FOR UPDATE;
  PERFORM quality.need(FOUND, 'choose a storage location from the register', 'unknown_location');
  SELECT * INTO m FROM stock.material WHERE id = NEW.material_id;
  st := CASE WHEN TG_OP = 'INSERT' THEN 'quarantine' ELSE NEW.status END;
  PERFORM quality.need(CASE st WHEN 'released' THEN loc.zone IN ('general', 'released', 'dispatch') WHEN 'rejected' THEN loc.zone = 'rejected'
      ELSE loc.zone IN ('general', 'quarantine', 'returns') END,
    format('a lot that is %s is not stored in a %s zone', CASE st WHEN 'quarantine' THEN 'in quarantine' ELSE st END, loc.zone), 'wrong_zone');
  PERFORM quality.need(loc.storage_class IS NULL OR m.storage_class IS NULL OR loc.storage_class = m.storage_class,
    'the storage conditions of this location are not those of the material', 'wrong_storage');
  PERFORM quality.need(NOT m.controlled OR loc.restricted, 'a controlled substance is stored in a restricted location', 'not_restricted');
  PERFORM quality.need(loc.capacity IS NULL OR (SELECT count(*) FROM stock.lot x WHERE x.location = loc.code AND x.id <> NEW.id
      AND stock.balance(x.id) > 0) < loc.capacity, 'the location is full', 'location_full');
  RETURN NEW;
END $$;

CREATE FUNCTION stock.location_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.created_by = core.current_user_id(), 'a location is set up in the signed-in person''s name');
    RETURN NEW;
  END IF;
  PERFORM quality.need(NEW.code = OLD.code AND NEW.created_by = OLD.created_by, 'the location code stays the same', 'record_locked');
  PERFORM quality.need((NEW.active AND NEW.zone = OLD.zone AND NEW.storage_class IS NOT DISTINCT FROM OLD.storage_class AND NEW.restricted = OLD.restricted)
    OR NOT EXISTS (SELECT 1 FROM stock.lot l WHERE l.location = OLD.code AND stock.balance(l.id) > 0),
    'move the stock out first: zone, storage class and access change only while the location is empty', 'location_in_use');
  RETURN NEW;
END $$;

-- ---- rules: lots and movements -------------------------------------------------------------------
-- The rule of 0016, except that a rejected lot can be moved: before, it could not even be taken to the store for rejected goods.
CREATE OR REPLACE FUNCTION stock.lot_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id();
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.received_by = me, 'a delivery is received in the signed-in person''s name');
    PERFORM quality.need((SELECT active FROM stock.material WHERE id = NEW.material_id), 'the material is no longer in use');
    NEW.status := 'quarantine'; NEW.received_at := clock_timestamp();
    RETURN NEW;
  END IF;
  PERFORM quality.need(NEW.number = OLD.number AND NEW.material_id = OLD.material_id AND NEW.received_qty = OLD.received_qty
    AND NEW.received_by = OLD.received_by AND NEW.received_at = OLD.received_at AND NEW.supplier_lot = OLD.supplier_lot,
    'what was received stays as it was recorded', 'record_locked');
  PERFORM quality.need(OLD.status <> 'rejected' OR (NEW.status = 'rejected' AND (NEW.expiry_date, NEW.status_reason, NEW.signature_id, NEW.decided_by, NEW.release_basis)
    IS NOT DISTINCT FROM (OLD.expiry_date, OLD.status_reason, OLD.signature_id, OLD.decided_by, OLD.release_basis)), 'a rejected lot stays rejected', 'record_locked');
  IF NEW.status <> OLD.status THEN
    PERFORM quality.need(NEW.decided_by = me, 'the lot status is decided by the signed-in person');
    PERFORM quality.need(NEW.status <> 'released' OR (me <> OLD.received_by AND NEW.expiry_date > current_date
      AND quality.filled(NEW.release_basis)), 'a lot is released by someone other than its receiver, before expiry, on a recorded basis',
      'segregation_of_duties');
    PERFORM quality.need(NEW.status = 'released' OR quality.filled(NEW.status_reason), 'say why the lot is rejected or blocked');
    PERFORM quality.need(quality.signed(NEW.signature_id, CASE WHEN NEW.status = 'released' THEN 'released' ELSE 'rejected' END,
      'stock.lot', NEW.id) AND NEW.signature_id IS DISTINCT FROM OLD.signature_id, 'a lot status decision needs a signature');
    NEW.decided_at := clock_timestamp();
  ELSE
    PERFORM quality.need(NEW.expiry_date = OLD.expiry_date OR OLD.status = 'quarantine', 'the expiry date is fixed once the lot is released');
  END IF;
  RETURN NEW;
END $$;

-- Where a lot comes from, beside stock.lot_guard of 0016.
CREATE FUNCTION stock.lot_origin_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE s stock.setting; m stock.material; r record; parent stock.lot; got numeric;
BEGIN
  IF TG_OP = 'UPDATE' THEN
    PERFORM quality.need((NEW.receipt_id, NEW.purchase_line_id, NEW.supplier_id, NEW.unit_cost, NEW.parent_lot_id, NEW.requisition_line_id, NEW.return_id, NEW.manufactured_on)
      IS NOT DISTINCT FROM (OLD.receipt_id, OLD.purchase_line_id, OLD.supplier_id, OLD.unit_cost, OLD.parent_lot_id, OLD.requisition_line_id, OLD.return_id, OLD.manufactured_on),
      'where a lot came from stays as it was recorded', 'record_locked');
    IF NEW.status = 'released' AND OLD.status <> 'released' THEN
      PERFORM quality.need(OLD.receipt_id IS NULL OR EXISTS (SELECT 1 FROM stock.goods_receipt g WHERE g.id = OLD.receipt_id AND g.status = 'inspected'),
        'the delivery is inspected before its lots are released', 'inspection_needed');
      PERFORM quality.need(coalesce(NEW.retest_date >= current_date, true), 'the lot is past its retest date', 'retest_due');
    END IF;
    IF NEW.retest_date IS DISTINCT FROM OLD.retest_date THEN
      PERFORM quality.need(OLD.retest_date IS NOT NULL AND NEW.retest_date > current_date AND NEW.retest_date <= NEW.expiry_date
        AND NEW.status = OLD.status AND quality.signed(NEW.signature_id, 'released', 'stock.lot', NEW.id) AND NEW.signature_id IS DISTINCT FROM OLD.signature_id,
        'a retest date is extended by QA with a signature, to a date before expiry', 'retest_signature');
      NEW.retested_at := clock_timestamp();
    END IF;
    RETURN NEW;
  END IF;
  SELECT * INTO m FROM stock.material WHERE id = NEW.material_id;
  SELECT * INTO s FROM stock.setting;
  PERFORM quality.need(NEW.retest_date IS NULL OR NEW.retest_date <= NEW.expiry_date, 'the retest date is not after the expiry date');
  IF NEW.parent_lot_id IS NOT NULL THEN  -- opened containers back from use
    SELECT * INTO parent FROM stock.lot WHERE id = NEW.parent_lot_id FOR UPDATE;
    PERFORM quality.need(parent.material_id = NEW.material_id AND parent.expiry_date = NEW.expiry_date AND parent.supplier_lot = NEW.supplier_lot
      AND NEW.received_qty <= stock.still_out(NEW.parent_lot_id, NEW.requisition_line_id), 'no more comes back than was issued from the lot', 'more_than_issued');
    RETURN NEW;
  END IF;
  IF NEW.return_id IS NOT NULL THEN  -- product back from a customer, after QA decided it may go back to stock
    SELECT * INTO r FROM quality.product_return WHERE id = NEW.return_id FOR UPDATE;
    PERFORM quality.need(r.disposition = 'return_to_stock' AND r.status IN ('decided', 'completed') AND r.batch = NEW.supplier_lot,
      'returned product goes back to stock only when QA decided so', 'return_not_decided');
    SELECT coalesce(sum(received_qty), 0) INTO got FROM stock.lot WHERE return_id = NEW.return_id;
    PERFORM quality.need(got + NEW.received_qty <= r.quantity, 'no more goes back to stock than was returned', 'more_than_returned');
    RETURN NEW;
  END IF;
  IF NEW.purchase_line_id IS NOT NULL THEN
    SELECT o.status, o.supplier_id, p.material_id, p.quantity INTO r
      FROM stock.purchase_line p JOIN stock.purchase_order o ON o.id = p.order_id WHERE p.id = NEW.purchase_line_id AND NOT p.withdrawn FOR UPDATE OF p;
    PERFORM quality.need(r.status = 'approved' AND r.material_id = NEW.material_id AND r.supplier_id = NEW.supplier_id,
      'goods are received against an approved order for this material and supplier', 'order_not_approved');
    SELECT coalesce(sum(received_qty), 0) INTO got FROM stock.lot WHERE purchase_line_id = NEW.purchase_line_id;
    PERFORM quality.need(got + NEW.received_qty <= r.quantity * (1 + coalesce(s.over_receipt_pct, 0) / 100),
      'more is delivered than was ordered and the company allows', 'over_delivery');
  ELSE
    PERFORM quality.need(NOT coalesce(s.require_purchase_order, false) OR m.kind NOT IN ('active_substance', 'excipient', 'packaging'),
      'bought material is received against a purchase order', 'order_needed');
  END IF;
  PERFORM quality.need(NOT EXISTS (SELECT 1 FROM quality.supplier q WHERE (q.id = NEW.supplier_id OR lower(q.name) = lower(btrim(NEW.supplier_name)))
      AND q.status NOT IN ('approved', 'conditional')), 'the supplier register does not approve this supplier', 'supplier_not_approved');
  PERFORM quality.need(NEW.supplier_id IS NULL OR stock.source_ok(NEW.material_id, NEW.supplier_id),
    'this supplier is not an approved source of the material', 'source_not_approved');
  RETURN NEW;
END $$;

-- The movement rules of 0016, with the lot locked while it is moved, reserved stock left alone, returns limited to
-- what was issued, the retest date, and the requisition behind an issue.
CREATE OR REPLACE FUNCTION stock.movement_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id(); l stock.lot; m stock.material; q record;
BEGIN
  IF TG_OP = 'UPDATE' THEN
    PERFORM quality.need(OLD.witnessed_at IS NULL AND NEW.lot_id = OLD.lot_id AND NEW.kind = OLD.kind AND NEW.quantity = OLD.quantity
      AND NEW.by_id = OLD.by_id AND NEW.at = OLD.at AND NEW.reference IS NOT DISTINCT FROM OLD.reference
      AND NEW.requisition_line_id IS NOT DISTINCT FROM OLD.requisition_line_id AND NEW.reason IS NOT DISTINCT FROM OLD.reason,
      'a stock movement is never changed; record another movement', 'record_locked');
    PERFORM quality.need(OLD.needs_witness AND NEW.witness_id = me AND me <> OLD.by_id
      AND quality.signed(NEW.witness_signature, 'witnessed', 'stock.movement', NEW.id),
      'a controlled movement is witnessed, with a signature, by someone other than the person who made it', 'segregation_of_duties');
    NEW.witnessed_at := clock_timestamp();
    RETURN NEW;
  END IF;
  SELECT * INTO l FROM stock.lot WHERE id = NEW.lot_id FOR UPDATE;  -- movements of one lot wait for each other
  SELECT * INTO m FROM stock.material WHERE id = l.material_id;
  PERFORM quality.need(NEW.by_id = me, 'a movement is recorded in the signed-in person''s name');
  PERFORM quality.need(NEW.kind <> 'receipt' OR NOT EXISTS (SELECT 1 FROM stock.movement x WHERE x.lot_id = NEW.lot_id AND x.kind = 'receipt'),
    'a lot is received once');
  PERFORM quality.need(NEW.kind NOT IN ('issue', 'dispatch') OR (l.status = 'released' AND l.expiry_date >= current_date),
    'only released lots within their expiry date leave the warehouse', 'lot_not_released');
  PERFORM quality.need(NEW.kind NOT IN ('issue', 'dispatch') OR stock.usable(l), 'the lot is past its retest date', 'retest_due');
  PERFORM quality.need(NEW.kind NOT IN ('adjustment', 'destruction', 'return') OR quality.filled(NEW.reason), 'give the reason for this movement');
  PERFORM quality.need(stock.balance(NEW.lot_id) + NEW.quantity >= 0, 'there is not that much in stock', 'insufficient_stock');
  IF NEW.kind = 'issue' THEN
    PERFORM quality.need(stock.balance(NEW.lot_id) + NEW.quantity >= stock.reserved(NEW.lot_id), 'the rest of this lot is reserved', 'stock_reserved');
    PERFORM quality.need(NEW.requisition_line_id IS NOT NULL OR NOT coalesce((SELECT require_requisition FROM stock.setting), false),
      'material is issued on an approved requisition', 'requisition_needed');
  ELSIF NEW.kind = 'return' THEN
    PERFORM quality.need(NEW.quantity <= stock.still_out(NEW.lot_id, NEW.requisition_line_id), 'no more comes back than was issued from the lot', 'more_than_issued');
  END IF;
  IF NEW.requisition_line_id IS NOT NULL THEN
    SELECT x.material_id, r.status INTO q FROM stock.requisition_line x JOIN stock.requisition r ON r.id = x.requisition_id WHERE x.id = NEW.requisition_line_id;
    PERFORM quality.need(NEW.kind IN ('issue', 'return') AND q.material_id = l.material_id AND q.status = 'approved',
      'the requisition is approved and asks for this material', 'requisition_not_approved');
  END IF;
  NEW.needs_witness := coalesce(m.controlled, false) AND NEW.kind <> 'transfer';
  NEW.at := clock_timestamp(); NEW.witness_id := NULL; NEW.witnessed_at := NULL; NEW.witness_signature := NULL;
  RETURN NEW;
END $$;

-- ---- rules: sources, receipts --------------------------------------------------------------------
CREATE FUNCTION stock.source_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id();
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.proposed_by = me, 'a source is proposed in the signed-in person''s name');
    NEW.status := 'proposed';
    RETURN NEW;
  END IF;
  PERFORM quality.need(OLD.status <> 'withdrawn' AND NEW.material_id = OLD.material_id AND NEW.supplier_id = OLD.supplier_id
    AND NEW.manufacturer = OLD.manufacturer AND NEW.proposed_by = OLD.proposed_by, 'a source stays as proposed; propose another', 'record_locked');
  IF NEW.status = 'approved' THEN
    PERFORM quality.need(OLD.status = 'proposed' AND NEW.approved_by = me AND me <> OLD.proposed_by, 'a source is approved by someone other than its proposer', 'segregation_of_duties');
    PERFORM quality.need(stock.supplier_ok(OLD.supplier_id), 'the supplier register does not approve this supplier', 'supplier_not_approved');
    PERFORM quality.need(quality.signed(NEW.signature_id, 'approved', 'stock.material_source', NEW.id), 'the approval needs a signature');
    NEW.approved_at := clock_timestamp();
  ELSE
    PERFORM quality.need(NEW.status = 'withdrawn' AND quality.filled(NEW.reason), 'say why the source is withdrawn');
  END IF;
  RETURN NEW;
END $$;

CREATE FUNCTION stock.receipt_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id();
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.received_by = me, 'a delivery is received in the signed-in person''s name');
    PERFORM quality.need(NEW.supplier_id IS NULL OR stock.supplier_ok(NEW.supplier_id), 'the supplier register does not approve this supplier', 'supplier_not_approved');
    NEW.status := 'received'; NEW.received_at := clock_timestamp();
    RETURN NEW;
  END IF;
  PERFORM quality.need(OLD.status = 'received', 'an inspected delivery stays as it was recorded', 'record_locked');
  PERFORM quality.need((NEW.number, NEW.order_id, NEW.supplier_id, NEW.supplier_name, NEW.delivery_note, NEW.vehicle, NEW.arrival_temp, NEW.received_by, NEW.received_at)
    IS NOT DISTINCT FROM (OLD.number, OLD.order_id, OLD.supplier_id, OLD.supplier_name, OLD.delivery_note, OLD.vehicle, OLD.arrival_temp, OLD.received_by, OLD.received_at),
    'what was received stays as it was recorded', 'record_locked');
  PERFORM quality.need(NEW.status = 'inspected' AND NEW.inspected_by = me AND me <> OLD.received_by,
    'a delivery is inspected by someone other than the person who received it', 'segregation_of_duties');
  PERFORM quality.need((NEW.packaging_intact AND NEW.labels_match AND NEW.quantity_right AND NEW.certificate_received AND NEW.transport_right) IS NOT NULL,
    'answer every check');
  PERFORM quality.need((NEW.packaging_intact AND NEW.labels_match AND NEW.quantity_right AND NEW.certificate_received AND NEW.transport_right)
    OR quality.filled(NEW.inspection_note, 10), 'describe what was not in order');
  NEW.inspected_at := clock_timestamp();
  RETURN NEW;
END $$;

-- ---- rules: requisitions -------------------------------------------------------------------------
CREATE FUNCTION stock.requisition_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id();
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.requested_by = me, 'material is requested in the signed-in person''s name');
    NEW.status := 'requested';
    RETURN NEW;
  END IF;
  PERFORM quality.need((NEW.number, NEW.purpose, NEW.batch_ref, NEW.needed_on, NEW.requested_by) IS NOT DISTINCT FROM
    (OLD.number, OLD.purpose, OLD.batch_ref, OLD.needed_on, OLD.requested_by), 'a requisition stays as requested', 'record_locked');
  IF OLD.status = 'requested' AND NEW.status IN ('approved', 'rejected') THEN
    PERFORM quality.need(NEW.approved_by = me AND me <> OLD.requested_by, 'a requisition is decided by someone other than its requester', 'segregation_of_duties');
    PERFORM quality.need(CASE WHEN NEW.status = 'approved' THEN quality.signed(NEW.signature_id, 'approved', 'stock.requisition', NEW.id)
      ELSE quality.filled(NEW.decision_note) END, 'an approval needs a signature, a refusal its reason');
    NEW.approved_at := clock_timestamp();
  ELSIF OLD.status = 'requested' AND NEW.status = 'cancelled' THEN
    PERFORM quality.need(quality.filled(NEW.decision_note), 'say why it is cancelled');
  ELSIF OLD.status = 'approved' AND NEW.status = 'closed' THEN
    PERFORM quality.need(NEW.closed_by = me, 'a requisition is closed by the signed-in person');
    PERFORM quality.need(NOT EXISTS (SELECT 1 FROM stock.reservation r JOIN stock.requisition_line x ON x.id = r.line_id
      WHERE x.requisition_id = NEW.id AND NOT r.released AND r.issued < r.quantity), 'reserved stock is issued or given back first', 'still_reserved');
    NEW.closed_at := clock_timestamp();
  ELSE
    RAISE EXCEPTION 'a requisition cannot go from % to %', OLD.status, NEW.status USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END $$;

CREATE FUNCTION stock.reservation_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE l stock.lot; q record; held numeric;
BEGIN
  IF TG_OP = 'UPDATE' THEN
    PERFORM quality.need(NEW.line_id = OLD.line_id AND NEW.lot_id = OLD.lot_id AND NEW.quantity = OLD.quantity AND NEW.issued >= OLD.issued
      AND NOT OLD.released, 'a reservation is issued or given back, not changed', 'record_locked');
    RETURN NEW;
  END IF;
  SELECT * INTO l FROM stock.lot WHERE id = NEW.lot_id FOR UPDATE;
  SELECT x.material_id, x.quantity, r.status INTO q FROM stock.requisition_line x JOIN stock.requisition r ON r.id = x.requisition_id WHERE x.id = NEW.line_id FOR UPDATE OF x;
  PERFORM quality.need(NEW.created_by = core.current_user_id() AND NEW.issued = 0, 'stock is reserved in the signed-in person''s name');
  PERFORM quality.need(q.status = 'approved' AND q.material_id = l.material_id, 'stock is reserved for an approved requisition of this material', 'requisition_not_approved');
  PERFORM quality.need(stock.usable(l), 'only released lots within their expiry and retest dates are reserved', 'lot_not_released');
  PERFORM quality.need(NEW.quantity <= stock.balance(l.id) - stock.reserved(l.id), 'there is not that much available in the lot', 'insufficient_stock');
  SELECT coalesce(sum(CASE WHEN released THEN issued ELSE quantity END), 0) INTO held FROM stock.reservation WHERE line_id = NEW.line_id;
  PERFORM quality.need(held + NEW.quantity <= q.quantity, 'no more is reserved than was approved', 'more_than_approved');
  RETURN NEW;
END $$;

-- ---- rules: purchasing ---------------------------------------------------------------------------
CREATE FUNCTION stock.purchase_request_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id();
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.requested_by = me, 'a purchase is requested in the signed-in person''s name');
    NEW.status := 'requested';
    RETURN NEW;
  END IF;
  PERFORM quality.need((NEW.number, NEW.material_id, NEW.quantity, NEW.needed_on, NEW.justification, NEW.requested_by) IS NOT DISTINCT FROM
    (OLD.number, OLD.material_id, OLD.quantity, OLD.needed_on, OLD.justification, OLD.requested_by), 'a request stays as made', 'record_locked');
  PERFORM quality.need((OLD.status = 'requested' AND NEW.status IN ('approved', 'rejected', 'cancelled')) OR (OLD.status = 'approved' AND NEW.status IN ('ordered', 'cancelled'))
    OR (OLD.status = 'ordered' AND NEW.status = 'approved'), 'the request is not at this step', 'record_locked');
  IF OLD.status = 'requested' AND NEW.status IN ('approved', 'rejected') THEN
    PERFORM quality.need(NEW.decided_by = me AND me <> OLD.requested_by, 'a request is decided by someone other than its requester', 'segregation_of_duties');
    NEW.decided_at := clock_timestamp();
  END IF;
  PERFORM quality.need(NEW.status NOT IN ('rejected', 'cancelled') OR quality.filled(NEW.decision_note), 'give the reason');
  RETURN NEW;
END $$;

CREATE FUNCTION stock.purchase_order_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id();
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.created_by = me, 'an order is written in the signed-in person''s name');
    PERFORM quality.need(NEW.currency = (SELECT currency FROM stock.setting), 'set the company''s currency first', 'currency_needed');
    NEW.status := 'draft';
    RETURN NEW;
  END IF;
  PERFORM quality.need(NEW.number = OLD.number AND NEW.supplier_id = OLD.supplier_id AND NEW.created_by = OLD.created_by AND NEW.currency = OLD.currency,
    'the supplier stays as ordered', 'record_locked');
  PERFORM quality.need(OLD.status = 'draft' OR (NEW.expected_on = OLD.expected_on AND NEW.terms = OLD.terms), 'an order is changed only while it is a draft', 'record_locked');
  PERFORM quality.need(NEW.status = OLD.status AND OLD.status = 'draft' OR (OLD.status, NEW.status) IN (('draft', 'submitted'), ('submitted', 'approved'), ('submitted', 'draft'),
    ('approved', 'received'), ('approved', 'closed'), ('draft', 'cancelled'), ('submitted', 'cancelled'), ('approved', 'cancelled')), 'the order is not at this step', 'record_locked');
  IF NEW.status = 'submitted' THEN
    PERFORM quality.need(EXISTS (SELECT 1 FROM stock.purchase_line WHERE order_id = NEW.id AND NOT withdrawn), 'an order has at least one line');
  ELSIF NEW.status = 'approved' THEN
    PERFORM quality.need(NEW.approved_by = me AND me <> OLD.created_by, 'an order is approved by someone other than its writer', 'segregation_of_duties');
    PERFORM quality.need(stock.supplier_ok(OLD.supplier_id), 'the supplier register does not approve this supplier', 'supplier_not_approved');
    PERFORM quality.need(NOT EXISTS (SELECT 1 FROM stock.purchase_line x WHERE x.order_id = NEW.id AND NOT x.withdrawn AND NOT stock.source_ok(x.material_id, OLD.supplier_id)),
      'this supplier is not an approved source of every material on the order', 'source_not_approved');
    PERFORM quality.need(quality.signed(NEW.signature_id, 'approved', 'stock.purchase_order', NEW.id), 'the approval needs a signature');
    NEW.approved_at := clock_timestamp();
  ELSIF NEW.status = 'cancelled' THEN
    PERFORM quality.need(NOT EXISTS (SELECT 1 FROM stock.goods_receipt g WHERE g.order_id = NEW.id), 'goods have arrived on this order; close it instead', 'already_received');
  END IF;
  PERFORM quality.need(NEW.status NOT IN ('closed', 'cancelled') AND NOT (OLD.status = 'submitted' AND NEW.status = 'draft') OR quality.filled(NEW.note), 'give the reason');
  RETURN NEW;
END $$;

CREATE FUNCTION stock.purchase_line_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  PERFORM quality.need((SELECT status FROM stock.purchase_order WHERE id = NEW.order_id) = 'draft', 'lines change only while the order is a draft', 'record_locked');
  IF TG_OP = 'UPDATE' THEN
    PERFORM quality.need(NEW.withdrawn AND NOT OLD.withdrawn AND (NEW.order_id, NEW.material_id, NEW.quantity, NEW.unit_price, NEW.request_id) IS NOT DISTINCT FROM
      (OLD.order_id, OLD.material_id, OLD.quantity, OLD.unit_price, OLD.request_id), 'a line is replaced, not changed', 'record_locked');
  END IF;
  RETURN NEW;
END $$;

-- ---- rules: stocktakes ---------------------------------------------------------------------------
CREATE FUNCTION stock.stocktake_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.created_by = core.current_user_id(), 'a stocktake is opened in the signed-in person''s name');
    NEW.status := 'open';
    RETURN NEW;
  END IF;
  PERFORM quality.need(OLD.status = 'open' AND NEW.status IN ('closed', 'cancelled') AND NEW.scope = OLD.scope AND NEW.number = OLD.number,
    'a finished stocktake stays as it is', 'record_locked');
  PERFORM quality.need(NEW.closed_by = core.current_user_id(), 'a stocktake is closed by the signed-in person');
  IF NEW.status = 'closed' THEN
    PERFORM quality.need(NOT EXISTS (SELECT 1 FROM stock.stocktake_line x LEFT JOIN stock.stock_count c ON c.id = x.count_id
      WHERE x.stocktake_id = NEW.id AND (c.id IS NULL OR c.status IN ('open', 'recount'))), 'every lot is counted and every difference resolved first', 'count_incomplete');
  ELSE
    PERFORM quality.need(quality.filled(NEW.close_note), 'say why it is cancelled');
  END IF;
  NEW.closed_at := clock_timestamp();
  RETURN NEW;
END $$;
CREATE FUNCTION stock.stocktake_line_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  PERFORM quality.need((SELECT status FROM stock.stocktake WHERE id = NEW.stocktake_id) = 'open', 'the stocktake is finished', 'record_locked');
  IF TG_OP = 'UPDATE' THEN
    PERFORM quality.need(NEW.lot_id = OLD.lot_id AND NEW.stocktake_id = OLD.stocktake_id
      AND (OLD.count_id IS NULL OR (SELECT status FROM stock.stock_count WHERE id = OLD.count_id) = 'recount')
      AND (SELECT lot_id FROM stock.stock_count WHERE id = NEW.count_id) = NEW.lot_id, 'a lot is counted again only when a recount was asked for', 'already_counted');
  END IF;
  RETURN NEW;
END $$;

-- ---- rules: customers, orders, dispatch ----------------------------------------------------------
CREATE FUNCTION stock.customer_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id();
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.proposed_by = me, 'a customer is proposed in the signed-in person''s name');
    NEW.status := 'proposed';
    RETURN NEW;
  END IF;
  -- Whoever changes the details proposes them anew, so somebody else approves them.
  PERFORM quality.need(NEW.number = OLD.number AND (NEW.proposed_by = OLD.proposed_by OR (NEW.status = 'proposed' AND NEW.proposed_by = me)),
    'the customer number stays the same', 'record_locked');
  PERFORM quality.need((NEW.name, NEW.kind, NEW.address, NEW.licence_no, NEW.licence_expiry) IS NOT DISTINCT FROM (OLD.name, OLD.kind, OLD.address, OLD.licence_no, OLD.licence_expiry)
    OR NEW.proposed_by = me, 'details are changed in the signed-in person''s name');
  -- What the approval rests on changes only together with a new approval.
  PERFORM quality.need(OLD.status = 'proposed' OR (NEW.name, NEW.kind, NEW.address, NEW.licence_no, NEW.licence_expiry) IS NOT DISTINCT FROM
      (OLD.name, OLD.kind, OLD.address, OLD.licence_no, OLD.licence_expiry) OR NEW.status = 'proposed', 'changed details need a new approval', 'reapproval_needed');
  IF NEW.status = 'approved' AND (OLD.status <> 'approved' OR NEW.signature_id IS DISTINCT FROM OLD.signature_id) THEN
    PERFORM quality.need(NEW.approved_by = me AND me <> OLD.proposed_by, 'a customer is approved by someone other than the person who proposed it', 'segregation_of_duties');
    PERFORM quality.need(quality.filled(NEW.approval_basis, 10), 'record how the customer''s authorisation was checked');
    PERFORM quality.need(coalesce(NEW.licence_expiry >= current_date, true), 'the customer''s licence has expired', 'licence_expired');
    PERFORM quality.need(NEW.next_review > current_date, 'set the next review');
    PERFORM quality.need(quality.signed(NEW.signature_id, 'approved', 'stock.customer', NEW.id) AND NEW.signature_id IS DISTINCT FROM OLD.signature_id, 'the approval needs a signature');
    NEW.approved_at := clock_timestamp(); NEW.suspended_reason := NULL;
  ELSIF NEW.status = 'suspended' AND OLD.status <> 'suspended' THEN
    PERFORM quality.need(quality.filled(NEW.suspended_reason) AND quality.signed(NEW.signature_id, 'rejected', 'stock.customer', NEW.id), 'suspending needs a reason and a signature');
  END IF;
  RETURN NEW;
END $$;

CREATE FUNCTION stock.price_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  PERFORM quality.need(NEW.set_by = core.current_user_id(), 'a price is set in the signed-in person''s name');
  PERFORM quality.need((SELECT kind FROM stock.material WHERE id = NEW.material_id) = 'finished', 'only finished product has a sales price');
  PERFORM quality.need(NEW.currency = (SELECT currency FROM stock.setting), 'set the company''s currency first', 'currency_needed');
  PERFORM quality.need(NEW.valid_from >= current_date, 'a price starts today or later');
  RETURN NEW;
END $$;

CREATE FUNCTION stock.quotation_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.created_by = core.current_user_id(), 'a quotation is written in the signed-in person''s name');
    PERFORM quality.need(NEW.currency = (SELECT currency FROM stock.setting), 'set the company''s currency first', 'currency_needed');
    NEW.status := 'open';
    RETURN NEW;
  END IF;
  PERFORM quality.need(OLD.status = 'open' AND NEW.status IN ('accepted', 'declined') AND (NEW.number, NEW.customer_id, NEW.valid_until, NEW.currency) = (OLD.number, OLD.customer_id, OLD.valid_until, OLD.currency),
    'a quotation stays as written', 'record_locked');
  PERFORM quality.need(NEW.status <> 'accepted' OR OLD.valid_until >= current_date, 'the quotation has expired', 'quotation_expired');
  PERFORM quality.need(NEW.status <> 'declined' OR quality.filled(NEW.decline_note), 'say why it was declined');
  RETURN NEW;
END $$;

CREATE FUNCTION stock.sales_order_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id();
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.created_by = me, 'an order is entered in the signed-in person''s name');
    PERFORM quality.need(NEW.currency = (SELECT currency FROM stock.setting), 'set the company''s currency first', 'currency_needed');
    NEW.status := 'submitted';
    RETURN NEW;
  END IF;
  PERFORM quality.need((NEW.number, NEW.customer_id, NEW.customer_ref, NEW.requested_on, NEW.deliver_to, NEW.currency, NEW.created_by) =
    (OLD.number, OLD.customer_id, OLD.customer_ref, OLD.requested_on, OLD.deliver_to, OLD.currency, OLD.created_by), 'an order stays as entered', 'record_locked');
  PERFORM quality.need((OLD.status, NEW.status) IN (('submitted', 'approved'), ('submitted', 'rejected'), ('submitted', 'cancelled'), ('approved', 'cancelled'), ('approved', 'completed')),
    'the order is not at this step', 'record_locked');
  IF NEW.status IN ('approved', 'rejected') THEN
    PERFORM quality.need(NEW.approved_by = me AND me <> OLD.created_by, 'an order is decided by someone other than the person who entered it', 'segregation_of_duties');
    NEW.approved_at := clock_timestamp();
  END IF;
  IF NEW.status = 'approved' THEN
    PERFORM quality.need(stock.customer_ok(OLD.customer_id), 'the customer is not approved, or its licence has expired', 'customer_not_approved');
    PERFORM quality.need(quality.signed(NEW.signature_id, 'approved', 'stock.sales_order', NEW.id), 'the approval needs a signature');
  ELSIF NEW.status = 'cancelled' THEN
    PERFORM quality.need(NOT EXISTS (SELECT 1 FROM stock.dispatch d JOIN stock.sales_line x ON x.id = d.sales_line_id WHERE x.order_id = NEW.id AND d.status <> 'cancelled'),
      'cancel its open dispatches first; an order with shipped goods is completed instead', 'already_dispatched');
  ELSIF NEW.status = 'completed' THEN
    PERFORM quality.need(NOT EXISTS (SELECT 1 FROM stock.dispatch d JOIN stock.sales_line x ON x.id = d.sales_line_id WHERE x.order_id = NEW.id AND d.status = 'open'),
      'ship or cancel its open dispatches first', 'dispatch_open');
    PERFORM quality.need(quality.filled(NEW.note) OR NOT EXISTS (SELECT 1 FROM stock.sales_line x WHERE x.order_id = NEW.id AND x.quantity >
      (SELECT coalesce(sum(d.quantity), 0) FROM stock.dispatch d WHERE d.sales_line_id = x.id AND d.status = 'shipped')), 'say why the order is completed short');
    NEW.completed_at := clock_timestamp();
  END IF;
  PERFORM quality.need(NEW.status NOT IN ('rejected', 'cancelled') OR quality.filled(NEW.note), 'give the reason');
  RETURN NEW;
END $$;

-- Lines of quotations and sales orders: finished product, written with the record and never changed.
CREATE FUNCTION stock.trade_line_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  PERFORM quality.need(TG_OP = 'INSERT', 'a line stays as written', 'record_locked');
  PERFORM quality.need((SELECT kind = 'finished' AND active FROM stock.material WHERE id = NEW.material_id), 'only finished product in use is sold');
  IF TG_TABLE_NAME = 'sales_line' THEN
    PERFORM quality.need((SELECT status FROM stock.sales_order WHERE id = NEW.order_id) = 'submitted', 'an order stays as entered', 'record_locked');
  ELSE
    PERFORM quality.need((SELECT status FROM stock.quotation WHERE id = NEW.quotation_id) = 'open', 'a quotation stays as written', 'record_locked');
  END IF;
  RETURN NEW;
END $$;

-- The dispatch rules of 0016, with the sales order and customer behind it, packing, and the delivery recorded once.
CREATE OR REPLACE FUNCTION stock.dispatch_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id(); o record; c stock.customer; sent numeric;
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.created_by = me, 'an order is entered in the signed-in person''s name');
    PERFORM quality.need((SELECT kind FROM stock.material WHERE id = NEW.material_id) = 'finished', 'only finished product is dispatched');
    IF NEW.sales_line_id IS NOT NULL THEN
      SELECT s.status, s.customer_id, x.material_id, x.quantity INTO o FROM stock.sales_line x JOIN stock.sales_order s ON s.id = x.order_id
       WHERE x.id = NEW.sales_line_id FOR UPDATE OF x;
      PERFORM quality.need(o.status = 'approved' AND o.material_id = NEW.material_id AND o.customer_id = NEW.customer_id,
        'goods are dispatched on an approved sales order for this product and customer', 'order_not_approved');
      SELECT coalesce(sum(quantity), 0) INTO sent FROM stock.dispatch WHERE sales_line_id = NEW.sales_line_id AND status <> 'cancelled';
      PERFORM quality.need(sent + NEW.quantity <= o.quantity, 'no more is dispatched than was ordered', 'more_than_ordered');
    ELSE
      PERFORM quality.need(NOT coalesce((SELECT require_sales_order FROM stock.setting), false), 'goods are dispatched on an approved sales order', 'order_needed');
    END IF;
    SELECT * INTO c FROM stock.customer WHERE id = NEW.customer_id OR (NEW.customer_id IS NULL AND lower(name) = lower(btrim(NEW.customer)));
    PERFORM quality.need(c.id IS NULL OR stock.customer_ok(c.id), 'the customer is not approved, or its licence has expired', 'customer_not_approved');
    NEW.customer_id := c.id;
    NEW.status := 'open';
    RETURN NEW;
  END IF;
  PERFORM quality.need((NEW.number, NEW.customer, NEW.material_id, NEW.quantity, NEW.customer_id, NEW.sales_line_id) IS NOT DISTINCT FROM
    (OLD.number, OLD.customer, OLD.material_id, OLD.quantity, OLD.customer_id, OLD.sales_line_id), 'the customer and product stay as ordered', 'record_locked');
  IF OLD.status = 'shipped' AND NEW.status = 'shipped' AND OLD.delivered_on IS NULL AND NEW.delivered_on IS NOT NULL THEN
    PERFORM quality.need((NEW.packages, NEW.carrier, NEW.vehicle, NEW.shipped_by, NEW.shipped_at, NEW.packed_by) IS NOT DISTINCT FROM
      (OLD.packages, OLD.carrier, OLD.vehicle, OLD.shipped_by, OLD.shipped_at, OLD.packed_by), 'a shipped order stays as it is', 'record_locked');
    PERFORM quality.need(NEW.delivery_by = me AND quality.filled(NEW.delivered_to, 2) AND NEW.delivery_ok IS NOT NULL AND NEW.delivered_on <= current_date
      AND NEW.delivered_on >= OLD.shipped_at::date - 1, 'record who received the goods, when, and in what condition');
    PERFORM quality.need(NEW.delivery_ok OR quality.filled(NEW.delivery_note, 10), 'describe what was wrong with the delivery');
    RETURN NEW;
  END IF;
  PERFORM quality.need(OLD.status = 'open', 'a shipped or cancelled order stays as it is', 'record_locked');
  PERFORM quality.need(NEW.delivered_on IS NULL, 'a delivery is recorded after shipping');
  IF NEW.packed_by IS DISTINCT FROM OLD.packed_by THEN
    PERFORM quality.need(NEW.packed_by = me AND NEW.packages IS NOT NULL AND (SELECT coalesce(sum(quantity), 0) FROM stock.dispatch_line WHERE dispatch_id = NEW.id) = NEW.quantity,
      'the whole order is picked before it is packed', 'pick_incomplete');
    NEW.packed_at := clock_timestamp();
  END IF;
  IF NEW.status = 'shipped' THEN
    PERFORM quality.need(NEW.shipped_by = me, 'an order is shipped by the signed-in person');
    PERFORM quality.need((SELECT coalesce(sum(quantity), 0) FROM stock.dispatch_line WHERE dispatch_id = NEW.id) = NEW.quantity,
      'the picked quantity equals the ordered quantity', 'pick_incomplete');
    PERFORM quality.need(NEW.sales_line_id IS NULL OR NEW.packed_by IS NOT NULL, 'the order is packed before it is shipped', 'not_packed');
    PERFORM quality.need(NEW.customer_id IS NULL OR stock.customer_ok(NEW.customer_id), 'the customer is not approved, or its licence has expired', 'customer_not_approved');
    NEW.shipped_at := clock_timestamp();
  ELSIF NEW.status = 'cancelled' THEN
    PERFORM quality.need(quality.filled(NEW.cancel_reason), 'say why the order is cancelled');
  END IF;
  RETURN NEW;
END $$;

-- What is picked is available: released, in date, and not promised to someone else.
CREATE FUNCTION stock.dispatch_line_stock_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE l stock.lot;
BEGIN
  SELECT * INTO l FROM stock.lot WHERE id = NEW.lot_id FOR UPDATE;
  PERFORM quality.need(stock.usable(l), 'only released lots within their expiry and retest dates are picked', 'lot_not_released');
  PERFORM quality.need(NEW.quantity <= stock.balance(l.id) - stock.reserved(l.id), 'there is not that much available in the lot', 'insufficient_stock');
  RETURN NEW;
END $$;

-- ---- rules: invoices -----------------------------------------------------------------------------
CREATE FUNCTION stock.invoice_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE d record; paid numeric;
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.created_by = core.current_user_id(), 'an invoice is issued in the signed-in person''s name');
    SELECT x.quantity, x.status, x.customer_id, s.unit_price, o.currency, c.payment_days INTO d
      FROM stock.dispatch x JOIN stock.sales_line s ON s.id = x.sales_line_id JOIN stock.sales_order o ON o.id = s.order_id JOIN stock.customer c ON c.id = x.customer_id
     WHERE x.id = NEW.dispatch_id;
    PERFORM quality.need(d.status = 'shipped', 'an invoice is for goods shipped on a sales order', 'not_shipped');
    -- The amounts are worked out here, from the order, never typed.
    NEW.customer_id := d.customer_id; NEW.currency := d.currency; NEW.quantity := d.quantity; NEW.unit_price := d.unit_price;
    NEW.issued_on := current_date; NEW.due_on := current_date + d.payment_days;
    NEW.net := round(d.quantity * d.unit_price, 2); NEW.tax := round(NEW.net * NEW.tax_pct / 100, 2); NEW.total := NEW.net + NEW.tax;
    NEW.status := 'issued';
    RETURN NEW;
  END IF;
  PERFORM quality.need(OLD.status = 'issued' AND (NEW.number, NEW.dispatch_id, NEW.customer_id, NEW.total, NEW.tax_pct, NEW.net, NEW.tax, NEW.due_on, NEW.issued_on, NEW.quantity, NEW.unit_price, NEW.currency)
    = (OLD.number, OLD.dispatch_id, OLD.customer_id, OLD.total, OLD.tax_pct, OLD.net, OLD.tax, OLD.due_on, OLD.issued_on, OLD.quantity, OLD.unit_price, OLD.currency), 'an issued invoice stays as it is', 'record_locked');
  SELECT coalesce(sum(amount), 0) INTO paid FROM stock.payment WHERE invoice_id = NEW.id;
  PERFORM quality.need(NEW.status <> 'paid' OR paid = NEW.total, 'an invoice is paid when the payments equal its total');
  PERFORM quality.need(NEW.status <> 'void' OR (paid = 0 AND quality.filled(NEW.void_reason)), 'an invoice without payments is voided with a reason', 'has_payments');
  RETURN NEW;
END $$;
CREATE FUNCTION stock.payment_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE i stock.invoice; paid numeric;
BEGIN
  PERFORM quality.need(TG_OP = 'INSERT', 'a payment stays as recorded', 'record_locked');
  SELECT * INTO i FROM stock.invoice WHERE id = NEW.invoice_id FOR UPDATE;
  SELECT coalesce(sum(amount), 0) INTO paid FROM stock.payment WHERE invoice_id = NEW.invoice_id;
  PERFORM quality.need(NEW.recorded_by = core.current_user_id() AND i.status = 'issued', 'payments are recorded on an open invoice', 'record_locked');
  PERFORM quality.need(NEW.paid_on <= current_date AND paid + NEW.amount <= i.total, 'a payment is not in the future and not more than is still open', 'more_than_open');
  RETURN NEW;
END $$;

CREATE FUNCTION stock.setting_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  PERFORM quality.need(NEW.currency IS NOT DISTINCT FROM OLD.currency OR OLD.currency IS NULL
    OR NOT (EXISTS (SELECT 1 FROM stock.purchase_order) OR EXISTS (SELECT 1 FROM stock.price) OR EXISTS (SELECT 1 FROM stock.sales_order) OR EXISTS (SELECT 1 FROM stock.quotation)),
    'the currency is fixed once orders or prices use it', 'currency_in_use');
  RETURN NEW;
END $$;
-- A link to a controlled document is ended, never changed.
CREATE FUNCTION stock.document_link_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.linked_by = core.current_user_id(), 'a document is linked in the signed-in person''s name');
  ELSE
    PERFORM quality.need(OLD.active AND NOT NEW.active AND NEW.document_id = OLD.document_id AND NEW.subject = OLD.subject, 'a link is ended, not changed', 'record_locked');
  END IF;
  RETURN NEW;
END $$;

CREATE TRIGGER lot_location_guard BEFORE INSERT OR UPDATE OF location ON stock.lot FOR EACH ROW EXECUTE FUNCTION stock.lot_location_guard();
CREATE TRIGGER lot_origin_guard BEFORE INSERT OR UPDATE ON stock.lot FOR EACH ROW EXECUTE FUNCTION stock.lot_origin_guard();
CREATE TRIGGER location_guard BEFORE INSERT OR UPDATE ON stock.location FOR EACH ROW EXECUTE FUNCTION stock.location_guard();
CREATE TRIGGER source_guard BEFORE INSERT OR UPDATE ON stock.material_source FOR EACH ROW EXECUTE FUNCTION stock.source_guard();
CREATE TRIGGER receipt_guard BEFORE INSERT OR UPDATE ON stock.goods_receipt FOR EACH ROW EXECUTE FUNCTION stock.receipt_guard();
CREATE TRIGGER requisition_guard BEFORE INSERT OR UPDATE ON stock.requisition FOR EACH ROW EXECUTE FUNCTION stock.requisition_guard();
CREATE TRIGGER reservation_guard BEFORE INSERT OR UPDATE ON stock.reservation FOR EACH ROW EXECUTE FUNCTION stock.reservation_guard();
CREATE TRIGGER purchase_request_guard BEFORE INSERT OR UPDATE ON stock.purchase_request FOR EACH ROW EXECUTE FUNCTION stock.purchase_request_guard();
CREATE TRIGGER purchase_order_guard BEFORE INSERT OR UPDATE ON stock.purchase_order FOR EACH ROW EXECUTE FUNCTION stock.purchase_order_guard();
CREATE TRIGGER purchase_line_guard BEFORE INSERT OR UPDATE ON stock.purchase_line FOR EACH ROW EXECUTE FUNCTION stock.purchase_line_guard();
CREATE TRIGGER stocktake_guard BEFORE INSERT OR UPDATE ON stock.stocktake FOR EACH ROW EXECUTE FUNCTION stock.stocktake_guard();
CREATE TRIGGER stocktake_line_guard BEFORE INSERT OR UPDATE ON stock.stocktake_line FOR EACH ROW EXECUTE FUNCTION stock.stocktake_line_guard();
CREATE TRIGGER customer_guard BEFORE INSERT OR UPDATE ON stock.customer FOR EACH ROW EXECUTE FUNCTION stock.customer_guard();
CREATE TRIGGER price_guard BEFORE INSERT ON stock.price FOR EACH ROW EXECUTE FUNCTION stock.price_guard();
CREATE TRIGGER quotation_guard BEFORE INSERT OR UPDATE ON stock.quotation FOR EACH ROW EXECUTE FUNCTION stock.quotation_guard();
CREATE TRIGGER sales_order_guard BEFORE INSERT OR UPDATE ON stock.sales_order FOR EACH ROW EXECUTE FUNCTION stock.sales_order_guard();
CREATE TRIGGER sales_line_guard BEFORE INSERT OR UPDATE ON stock.sales_line FOR EACH ROW EXECUTE FUNCTION stock.trade_line_guard();
CREATE TRIGGER quotation_line_guard BEFORE INSERT OR UPDATE ON stock.quotation_line FOR EACH ROW EXECUTE FUNCTION stock.trade_line_guard();
CREATE TRIGGER dispatch_line_stock_guard BEFORE INSERT ON stock.dispatch_line FOR EACH ROW EXECUTE FUNCTION stock.dispatch_line_stock_guard();
CREATE TRIGGER invoice_guard BEFORE INSERT OR UPDATE ON stock.invoice FOR EACH ROW EXECUTE FUNCTION stock.invoice_guard();
CREATE TRIGGER payment_guard BEFORE INSERT OR UPDATE ON stock.payment FOR EACH ROW EXECUTE FUNCTION stock.payment_guard();
CREATE TRIGGER setting_guard BEFORE UPDATE ON stock.setting FOR EACH ROW EXECUTE FUNCTION stock.setting_guard();
CREATE TRIGGER document_link_guard BEFORE INSERT OR UPDATE ON stock.document_link FOR EACH ROW EXECUTE FUNCTION stock.document_link_guard();

DO $$
DECLARE t text; f text;
BEGIN
  FOREACH t IN ARRAY ARRAY['setting', 'location', 'material_source', 'purchase_request', 'purchase_order', 'purchase_line', 'goods_receipt', 'requisition',
                           'requisition_line', 'reservation', 'stocktake', 'stocktake_line', 'customer', 'price', 'quotation', 'quotation_line',
                           'sales_order', 'sales_line', 'invoice', 'payment', 'document_link'] LOOP
    PERFORM core.enable_tenant_rls(('stock.' || t)::regclass);
    EXECUTE format('CREATE TRIGGER audit_capture AFTER INSERT OR UPDATE ON stock.%I FOR EACH ROW EXECUTE FUNCTION audit.capture(%L, %L)',
                   t, 'reason', CASE t WHEN 'setting' THEN 'tenant_id' ELSE 'id' END);
    EXECUTE format('CREATE TRIGGER no_delete BEFORE DELETE ON stock.%I FOR EACH ROW EXECUTE FUNCTION core.forbid_delete()', t);
    EXECUTE format('GRANT SELECT, INSERT, UPDATE ON stock.%I TO ardva_app', t);
    EXECUTE format('GRANT SELECT ON stock.%I TO ardva_reporting', t);
  END LOOP;
  FOREACH t IN ARRAY ARRAY['setting', 'location', 'material_source', 'purchase_request', 'purchase_order', 'goods_receipt', 'requisition', 'stocktake',
                           'customer', 'quotation', 'sales_order', 'invoice'] LOOP
    EXECUTE format('CREATE TRIGGER touch BEFORE UPDATE ON stock.%I FOR EACH ROW EXECUTE FUNCTION core.touch_row()', t);
  END LOOP;
  FOR f IN SELECT p.oid::regprocedure::text FROM pg_proc p WHERE p.pronamespace = 'stock'::regnamespace AND p.prorettype = 'trigger'::regtype LOOP
    EXECUTE format('REVOKE ALL ON FUNCTION %s FROM PUBLIC', f);
  END LOOP;
END
$$;
GRANT EXECUTE ON FUNCTION stock.reserved(uuid), stock.usable(stock.lot), stock.supplier_ok(uuid), stock.source_ok(uuid, uuid), stock.customer_ok(uuid),
  stock.still_out(uuid, uuid) TO ardva_app, ardva_reporting;
GRANT SELECT ON stock.position TO ardva_app, ardva_reporting;
