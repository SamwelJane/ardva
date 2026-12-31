-- 0016_warehouse.sql
-- Warehouse, materials and sales, first part: material masters, lots with
-- their QA status, stock movements (the balance is the sum, never typed),
-- witnessed movements of controlled substances, cycle counts with a second
-- person for any adjustment, and dispatch of released finished product to
-- customers (which also tells a recall who received a batch). Run as ardva_owner.

INSERT INTO platform.permission (code, module_code, description) VALUES
  ('stock.read',          'warehouse', 'See materials, lots, stock and dispatches'),
  ('material.manage',     'warehouse', 'Create and change material masters'),
  ('stock.receive',       'warehouse', 'Receive deliveries into quarantine'),
  ('stock.move',          'warehouse', 'Issue, return, transfer and destroy stock'),
  ('stock.count',         'warehouse', 'Count stock and approve count adjustments made by others'),
  ('lot.release',         'warehouse', 'Release, reject or block lots (QA)'),
  ('controlled.witness',  'warehouse', 'Witness movements of controlled substances'),
  ('dispatch.manage',     'warehouse', 'Pick and ship customer orders');

INSERT INTO platform.role_template (code, name, description, permissions, module_code) VALUES
  ('warehouse_operator', 'Warehouse operator', 'Receives, moves, counts and ships stock',
     ARRAY['stock.read', 'stock.receive', 'stock.move', 'stock.count', 'dispatch.manage'], 'warehouse'),
  ('material_controller', 'Material controller', 'Keeps the material masters', ARRAY['stock.read', 'material.manage'], 'warehouse'),
  ('qa_lot_release', 'QA lot release', 'Releases, rejects and blocks lots', ARRAY['stock.read', 'lot.release'], 'warehouse'),
  ('controlled_witness', 'Controlled substance witness', 'Witnesses movements of controlled substances',
     ARRAY['stock.read', 'controlled.witness'], 'warehouse');

CREATE SCHEMA stock AUTHORIZATION ardva_owner;

CREATE TABLE stock.material (
  id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id          uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  code               text NOT NULL CHECK (code ~ '^[A-Z0-9][A-Z0-9-]{1,29}$'),
  name               text NOT NULL CHECK (length(btrim(name)) >= 2),
  kind               text NOT NULL CHECK (kind IN ('active_substance', 'excipient', 'packaging', 'intermediate', 'finished', 'other')),
  unit               text NOT NULL CHECK (unit IN ('kg', 'g', 'mg', 'l', 'ml', 'units', 'packs')),
  storage            text NOT NULL DEFAULT '',
  shelf_life_months  smallint NOT NULL CHECK (shelf_life_months BETWEEN 1 AND 120),
  controlled         boolean NOT NULL DEFAULT false,
  active             boolean NOT NULL DEFAULT true,
  created_by         uuid NOT NULL REFERENCES core.app_user (id),
  updated_at         timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version        integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, code)
);

CREATE TABLE stock.lot (
  id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id       uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  number          text NOT NULL,
  material_id     uuid NOT NULL REFERENCES stock.material (id),
  supplier_name   text NOT NULL DEFAULT '',
  supplier_lot    text NOT NULL DEFAULT '',
  received_qty    numeric(14, 3) NOT NULL CHECK (received_qty > 0),
  received_at     timestamptz NOT NULL DEFAULT clock_timestamp(),
  received_by     uuid NOT NULL REFERENCES core.app_user (id),
  expiry_date     date NOT NULL,
  location        text NOT NULL CHECK (length(btrim(location)) >= 1),
  status          text NOT NULL DEFAULT 'quarantine' CHECK (status IN ('quarantine', 'released', 'rejected', 'blocked')),
  status_reason   text,
  release_basis   text,
  decided_by      uuid REFERENCES core.app_user (id),
  decided_at      timestamptz,
  signature_id    uuid REFERENCES core.e_signature (id),
  updated_at      timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version     integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, number)
);
CREATE INDEX lot_by_material ON stock.lot (material_id, status, expiry_date);

CREATE TABLE stock.movement (
  id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id          uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  lot_id             uuid NOT NULL REFERENCES stock.lot (id),
  kind               text NOT NULL CHECK (kind IN ('receipt', 'issue', 'return', 'transfer', 'adjustment', 'dispatch', 'destruction')),
  quantity           numeric(14, 3) NOT NULL,
  location           text,
  reference          text,
  reason             text,
  by_id              uuid NOT NULL REFERENCES core.app_user (id),
  at                 timestamptz NOT NULL DEFAULT clock_timestamp(),
  needs_witness      boolean NOT NULL DEFAULT false,
  witness_id         uuid REFERENCES core.app_user (id),
  witnessed_at       timestamptz,
  witness_signature  uuid REFERENCES core.e_signature (id),
  CHECK (kind IN ('transfer') OR quantity <> 0),
  CHECK ((kind IN ('receipt', 'return') AND quantity > 0) OR (kind IN ('issue', 'dispatch', 'destruction') AND quantity < 0)
         OR kind IN ('adjustment', 'transfer'))
);
CREATE INDEX movement_by_lot ON stock.movement (lot_id, at);
CREATE INDEX movement_to_witness ON stock.movement (tenant_id) WHERE needs_witness AND witnessed_at IS NULL;

CREATE TABLE stock.stock_count (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id     uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  lot_id        uuid NOT NULL REFERENCES stock.lot (id),
  system_qty    numeric(14, 3) NOT NULL,
  counted_qty   numeric(14, 3) NOT NULL CHECK (counted_qty >= 0),
  counted_by    uuid NOT NULL REFERENCES core.app_user (id),
  counted_at    timestamptz NOT NULL DEFAULT clock_timestamp(),
  status        text NOT NULL DEFAULT 'open' CHECK (status IN ('matched', 'open', 'adjusted', 'recount')),
  reason        text,
  approved_by   uuid REFERENCES core.app_user (id),
  approved_at   timestamptz,
  updated_at    timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version   integer NOT NULL DEFAULT 1
);

CREATE TABLE stock.dispatch (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id    uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  number       text NOT NULL,
  customer     text NOT NULL CHECK (length(btrim(customer)) >= 2),
  order_ref    text NOT NULL DEFAULT '',
  material_id  uuid NOT NULL REFERENCES stock.material (id),
  quantity     numeric(14, 3) NOT NULL CHECK (quantity > 0),
  status       text NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'shipped', 'cancelled')),
  created_by   uuid NOT NULL REFERENCES core.app_user (id),
  shipped_by   uuid REFERENCES core.app_user (id),
  shipped_at   timestamptz,
  cancel_reason text,
  updated_at   timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version  integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, number)
);

CREATE TABLE stock.dispatch_line (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id    uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  dispatch_id  uuid NOT NULL REFERENCES stock.dispatch (id),
  lot_id       uuid NOT NULL REFERENCES stock.lot (id),
  quantity     numeric(14, 3) NOT NULL CHECK (quantity > 0),
  movement_id  uuid REFERENCES stock.movement (id),
  UNIQUE (tenant_id, dispatch_id, lot_id)
);

-- ---- rules ---------------------------------------------------------------------------------------
CREATE FUNCTION stock.balance(p_lot uuid) RETURNS numeric
LANGUAGE sql STABLE AS $$ SELECT coalesce(sum(quantity), 0) FROM stock.movement WHERE lot_id = p_lot $$;

CREATE FUNCTION stock.material_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.created_by = core.current_user_id(), 'a material is created in the signed-in person''s name');
    RETURN NEW;
  END IF;
  PERFORM quality.need(NEW.code = OLD.code AND NEW.created_by = OLD.created_by, 'the material code stays the same', 'record_locked');
  PERFORM quality.need((NEW.unit = OLD.unit AND NEW.controlled = OLD.controlled AND NEW.kind = OLD.kind)
    OR NOT EXISTS (SELECT 1 FROM stock.lot l WHERE l.material_id = NEW.id),
    'the unit, kind and controlled status are fixed once lots exist', 'record_locked');
  RETURN NEW;
END $$;

CREATE FUNCTION stock.lot_guard() RETURNS trigger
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
  PERFORM quality.need(OLD.status <> 'rejected', 'a rejected lot stays rejected', 'record_locked');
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

-- Movements are written once. Stock leaves only a released, unexpired lot
-- (destruction excepted), never below zero; a controlled substance waits for
-- its witness.
CREATE FUNCTION stock.movement_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id(); l record;
BEGIN
  IF TG_OP = 'UPDATE' THEN
    PERFORM quality.need(OLD.witnessed_at IS NULL AND NEW.lot_id = OLD.lot_id AND NEW.kind = OLD.kind AND NEW.quantity = OLD.quantity
      AND NEW.by_id = OLD.by_id AND NEW.at = OLD.at AND NEW.reference IS NOT DISTINCT FROM OLD.reference,
      'a stock movement is never changed; record another movement', 'record_locked');
    PERFORM quality.need(OLD.needs_witness AND NEW.witness_id = me AND me <> OLD.by_id
      AND quality.signed(NEW.witness_signature, 'witnessed', 'stock.movement', NEW.id),
      'a controlled movement is witnessed, with a signature, by someone other than the person who made it', 'segregation_of_duties');
    NEW.witnessed_at := clock_timestamp();
    RETURN NEW;
  END IF;
  SELECT lt.status, lt.expiry_date, m.controlled INTO l FROM stock.lot lt JOIN stock.material m ON m.id = lt.material_id WHERE lt.id = NEW.lot_id;
  PERFORM quality.need(NEW.by_id = me, 'a movement is recorded in the signed-in person''s name');
  PERFORM quality.need(NEW.kind <> 'receipt' OR NOT EXISTS (SELECT 1 FROM stock.movement x WHERE x.lot_id = NEW.lot_id AND x.kind = 'receipt'),
    'a lot is received once');
  PERFORM quality.need(NEW.kind NOT IN ('issue', 'dispatch') OR (l.status = 'released' AND l.expiry_date >= current_date),
    'only released lots within their expiry date leave the warehouse', 'lot_not_released');
  PERFORM quality.need(NEW.kind NOT IN ('adjustment', 'destruction', 'return') OR quality.filled(NEW.reason), 'give the reason for this movement');
  PERFORM quality.need(stock.balance(NEW.lot_id) + NEW.quantity >= 0, 'there is not that much in stock', 'insufficient_stock');
  NEW.needs_witness := coalesce(l.controlled, false) AND NEW.kind <> 'transfer';
  NEW.at := clock_timestamp(); NEW.witness_id := NULL; NEW.witnessed_at := NULL; NEW.witness_signature := NULL;
  RETURN NEW;
END $$;

CREATE FUNCTION stock.count_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id();
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.counted_by = me, 'a count is recorded in the counter''s own name');
    NEW.system_qty := stock.balance(NEW.lot_id);
    NEW.status := CASE WHEN NEW.counted_qty = NEW.system_qty THEN 'matched' ELSE 'open' END;
    RETURN NEW;
  END IF;
  PERFORM quality.need(OLD.status = 'open', 'a finished count stays as it is', 'record_locked');
  PERFORM quality.need(NEW.counted_qty = OLD.counted_qty AND NEW.system_qty = OLD.system_qty AND NEW.counted_by = OLD.counted_by,
    'what was counted stays as counted', 'record_locked');
  PERFORM quality.need(NEW.approved_by = me AND me <> OLD.counted_by AND quality.filled(NEW.reason),
    'a difference is resolved, with a reason, by someone other than the counter', 'segregation_of_duties');
  NEW.approved_at := clock_timestamp();
  RETURN NEW;
END $$;

CREATE FUNCTION stock.dispatch_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.created_by = core.current_user_id(), 'an order is entered in the signed-in person''s name');
    PERFORM quality.need((SELECT kind FROM stock.material WHERE id = NEW.material_id) = 'finished', 'only finished product is dispatched');
    NEW.status := 'open';
    RETURN NEW;
  END IF;
  PERFORM quality.need(OLD.status = 'open', 'a shipped or cancelled order stays as it is', 'record_locked');
  PERFORM quality.need(NEW.number = OLD.number AND NEW.customer = OLD.customer AND NEW.material_id = OLD.material_id,
    'the customer and product stay as ordered', 'record_locked');
  IF NEW.status = 'shipped' THEN
    PERFORM quality.need(NEW.shipped_by = core.current_user_id(), 'an order is shipped by the signed-in person');
    PERFORM quality.need((SELECT coalesce(sum(quantity), 0) FROM stock.dispatch_line WHERE dispatch_id = NEW.id) = NEW.quantity,
      'the picked quantity equals the ordered quantity', 'pick_incomplete');
    NEW.shipped_at := clock_timestamp();
  ELSIF NEW.status = 'cancelled' THEN
    PERFORM quality.need(quality.filled(NEW.cancel_reason), 'say why the order is cancelled');
  END IF;
  RETURN NEW;
END $$;

CREATE FUNCTION stock.dispatch_line_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  PERFORM quality.need((SELECT status FROM stock.dispatch WHERE id = NEW.dispatch_id) = 'open', 'lines are picked while the order is open');
  PERFORM quality.need((SELECT material_id FROM stock.lot WHERE id = NEW.lot_id) = (SELECT material_id FROM stock.dispatch WHERE id = NEW.dispatch_id),
    'the lot is of the ordered product');
  IF TG_OP = 'UPDATE' THEN
    PERFORM quality.need(NEW.lot_id = OLD.lot_id AND NEW.quantity = OLD.quantity AND OLD.movement_id IS NULL, 'a picked line stays as picked');
  END IF;
  RETURN NEW;
END $$;

CREATE TRIGGER material_guard BEFORE INSERT OR UPDATE ON stock.material FOR EACH ROW EXECUTE FUNCTION stock.material_guard();
CREATE TRIGGER lot_guard BEFORE INSERT OR UPDATE ON stock.lot FOR EACH ROW EXECUTE FUNCTION stock.lot_guard();
CREATE TRIGGER movement_guard BEFORE INSERT OR UPDATE ON stock.movement FOR EACH ROW EXECUTE FUNCTION stock.movement_guard();
CREATE TRIGGER count_guard BEFORE INSERT OR UPDATE ON stock.stock_count FOR EACH ROW EXECUTE FUNCTION stock.count_guard();
CREATE TRIGGER dispatch_guard BEFORE INSERT OR UPDATE ON stock.dispatch FOR EACH ROW EXECUTE FUNCTION stock.dispatch_guard();
CREATE TRIGGER dispatch_line_guard BEFORE INSERT OR UPDATE ON stock.dispatch_line FOR EACH ROW EXECUTE FUNCTION stock.dispatch_line_guard();

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['stock.material', 'stock.lot', 'stock.movement', 'stock.stock_count', 'stock.dispatch',
                           'stock.dispatch_line'] LOOP
    PERFORM core.enable_tenant_rls(t::regclass);
    EXECUTE format('CREATE TRIGGER audit_capture AFTER INSERT OR UPDATE ON %s '
                   'FOR EACH ROW EXECUTE FUNCTION audit.capture(%L, %L)', t, 'reason', 'id');
    EXECUTE format('CREATE TRIGGER no_delete BEFORE DELETE ON %s FOR EACH ROW EXECUTE FUNCTION core.forbid_delete()', t);
  END LOOP;
  FOREACH t IN ARRAY ARRAY['stock.material', 'stock.lot', 'stock.stock_count', 'stock.dispatch'] LOOP
    EXECUTE format('CREATE TRIGGER touch BEFORE UPDATE ON %s FOR EACH ROW EXECUTE FUNCTION core.touch_row()', t);
  END LOOP;
END
$$;

REVOKE ALL ON FUNCTION stock.material_guard(), stock.lot_guard(), stock.movement_guard(), stock.count_guard(),
  stock.dispatch_guard(), stock.dispatch_line_guard() FROM PUBLIC;
GRANT USAGE ON SCHEMA stock TO ardva_app, ardva_reporting;
GRANT EXECUTE ON FUNCTION stock.balance(uuid) TO ardva_app, ardva_reporting;
GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA stock TO ardva_app;
GRANT SELECT ON ALL TABLES IN SCHEMA stock TO ardva_reporting;
