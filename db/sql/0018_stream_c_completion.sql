-- 0018_stream_c_completion.sql
-- Production, QC laboratory and warehouse, second part.
--   lab.method           analytical methods register (approved versions, validation basis, review date)
--   lab.stability_study  stability protocols (product, batch, condition, time points, OOT limits), approved by QA
--   lab.stability_pull   one row per time point; the pull creates the QC sample
--   lab.oot              out-of-trend results (stability and process), assessed by QC, closed by QA with a signature
--   stock.serial         serial numbers per pack of finished product, commissioned, shipped or decommissioned
-- Run as ardva_owner.

INSERT INTO platform.permission (code, module_code, description) VALUES
  ('method.author',    'production', 'Write entries in the analytical methods register'),
  ('stability.manage', 'production', 'Write stability protocols and pull stability samples'),
  ('oot.assess',       'production', 'Assess out-of-trend results'),
  ('serial.manage',    'warehouse',  'Commission and decommission serial numbers');

-- New duties go to the matching standard roles (companies that switched the module on earlier add them under Roles).
UPDATE platform.role_template SET permissions = permissions || ARRAY['method.author', 'stability.manage', 'oot.assess']
 WHERE code = 'qc_reviewer';
UPDATE platform.role_template SET permissions = permissions || ARRAY['stability.manage'] WHERE code = 'qc_analyst';
UPDATE platform.role_template SET permissions = permissions || ARRAY['serial.manage']
 WHERE code IN ('warehouse_operator', 'material_controller');

-- ---- analytical methods register -----------------------------------------------------------------
CREATE TABLE lab.method (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id     uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  code          text NOT NULL CHECK (code ~ '^[A-Z0-9][A-Z0-9-]{1,29}$'),
  version       smallint NOT NULL CHECK (version > 0),
  number        text GENERATED ALWAYS AS (code || ' v' || version) STORED,
  title         text NOT NULL CHECK (length(btrim(title)) >= 3),
  technique     text NOT NULL CHECK (technique IN ('hplc', 'gc', 'titration', 'uv_vis', 'ir', 'karl_fischer', 'dissolution',
                                                   'microbiology', 'physical', 'other')),
  basis         text NOT NULL CHECK (basis IN ('compendial', 'validated', 'verified', 'transferred')),
  reference     text NOT NULL CHECK (length(btrim(reference)) >= 3),
  validated_on  date,
  review_due    date NOT NULL,
  status        text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'approved', 'retired')),
  author_id     uuid NOT NULL REFERENCES core.app_user (id),
  approved_by   uuid REFERENCES core.app_user (id),
  approved_at   timestamptz,
  signature_id  uuid REFERENCES core.e_signature (id),
  updated_at    timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version   integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, code, version),
  CHECK (basis = 'compendial' OR validated_on IS NOT NULL)
);
CREATE UNIQUE INDEX method_one_approved ON lab.method (tenant_id, code) WHERE status = 'approved';

CREATE FUNCTION lab.method_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id();
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.author_id = me, 'a method is entered in the author''s own name');
    NEW.status := 'draft';
    RETURN NEW;
  END IF;
  PERFORM quality.need(OLD.status <> 'retired', 'a retired method stays as it is', 'record_locked');
  PERFORM quality.need(OLD.status = 'draft' OR (NEW.title = OLD.title AND NEW.technique = OLD.technique AND NEW.basis = OLD.basis
    AND NEW.reference = OLD.reference AND NEW.validated_on IS NOT DISTINCT FROM OLD.validated_on AND NEW.review_due = OLD.review_due),
    'an approved method is changed only by a new version', 'record_locked');
  IF OLD.status = 'draft' AND NEW.status = 'approved' THEN
    PERFORM quality.need(NEW.approved_by = me AND me <> OLD.author_id, 'a method is approved by someone other than its author',
      'segregation_of_duties');
    PERFORM quality.need(quality.signed(NEW.signature_id, 'approved', 'lab.method', NEW.id), 'approval needs a signature');
    PERFORM quality.need(NEW.review_due > current_date, 'the review date is in the future');
    NEW.approved_at := clock_timestamp();
  ELSIF NEW.status <> OLD.status AND NOT (OLD.status = 'approved' AND NEW.status = 'retired') THEN
    RAISE EXCEPTION 'a method cannot go from % to %', OLD.status, NEW.status USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END $$;

-- ---- stability studies ---------------------------------------------------------------------------
CREATE TABLE lab.stability_study (
  id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id        uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  number           text NOT NULL,
  product          text NOT NULL CHECK (length(btrim(product)) >= 2),
  batch_ref        text NOT NULL CHECK (length(btrim(batch_ref)) >= 1),
  spec_id          uuid NOT NULL REFERENCES lab.spec (id),
  study_type       text NOT NULL CHECK (study_type IN ('long_term', 'intermediate', 'accelerated', 'ongoing', 'in_use', 'photostability')),
  condition        text NOT NULL CHECK (condition IN ('25C_60RH', '30C_65RH', '30C_75RH', '40C_75RH', '5C', 'minus20C', 'other')),
  condition_note   text,
  start_date       date NOT NULL,
  timepoints       smallint[] NOT NULL CHECK (cardinality(timepoints) BETWEEN 1 AND 30),
  oot_limits       jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(oot_limits) = 'object'),
  status           text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'active', 'completed', 'cancelled')),
  author_id        uuid NOT NULL REFERENCES core.app_user (id),
  approved_by      uuid REFERENCES core.app_user (id),
  approved_at      timestamptz,
  signature_id     uuid REFERENCES core.e_signature (id),
  completed_by     uuid REFERENCES core.app_user (id),
  completed_at     timestamptz,
  conclusion       text,
  cancel_reason    text,
  updated_at       timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version      integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, number),
  CHECK (condition <> 'other' OR condition_note IS NOT NULL)
);

CREATE TABLE lab.stability_pull (
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id   uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  study_id    uuid NOT NULL REFERENCES lab.stability_study (id),
  month       smallint NOT NULL CHECK (month BETWEEN 0 AND 120),
  due_date    date NOT NULL,
  sample_id   uuid REFERENCES lab.sample (id),
  pulled_by   uuid REFERENCES core.app_user (id),
  pulled_at   timestamptz,
  updated_at  timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, study_id, month)
);

CREATE FUNCTION lab.study_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id();
DECLARE prev smallint := -1;
DECLARE m smallint;
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.author_id = me, 'a protocol is written in the author''s own name');
    PERFORM quality.need((SELECT status FROM lab.spec WHERE id = NEW.spec_id) = 'approved', 'the specification is approved');
    FOREACH m IN ARRAY NEW.timepoints LOOP
      PERFORM quality.need(m > prev, 'time points are given in increasing months');
      prev := m;
    END LOOP;
    PERFORM quality.need(NOT EXISTS (SELECT 1 FROM jsonb_each(NEW.oot_limits) e WHERE jsonb_typeof(e.value) <> 'number'
      OR (e.value)::text::numeric <= 0), 'each OOT limit is a positive number');
    NEW.status := 'draft';
    RETURN NEW;
  END IF;
  PERFORM quality.need(OLD.status IN ('draft', 'active'), 'a finished study stays as it is', 'record_locked');
  PERFORM quality.need(OLD.status = 'draft' OR (NEW.product = OLD.product AND NEW.batch_ref = OLD.batch_ref
    AND NEW.spec_id = OLD.spec_id AND NEW.condition = OLD.condition AND NEW.start_date = OLD.start_date
    AND NEW.timepoints = OLD.timepoints AND NEW.oot_limits = OLD.oot_limits),
    'an approved protocol is changed only through change control and a new study', 'record_locked');
  IF NEW.status = OLD.status THEN
    RETURN NEW;
  ELSIF OLD.status = 'draft' AND NEW.status = 'active' THEN
    PERFORM quality.need(NEW.approved_by = me AND me <> OLD.author_id, 'a protocol is approved by someone other than its author',
      'segregation_of_duties');
    PERFORM quality.need(quality.signed(NEW.signature_id, 'approved', 'lab.stability_study', NEW.id), 'approval needs a signature');
    NEW.approved_at := clock_timestamp();
  ELSIF OLD.status = 'active' AND NEW.status = 'completed' THEN
    PERFORM quality.need(NEW.completed_by = me AND quality.filled(NEW.conclusion, 10), 'record the conclusion of the study');
    PERFORM quality.need(NOT EXISTS (SELECT 1 FROM lab.stability_pull p LEFT JOIN lab.sample s ON s.id = p.sample_id
      WHERE p.study_id = NEW.id AND (s.id IS NULL OR s.status NOT IN ('approved', 'rejected'))),
      'every time point is pulled and its results reviewed', 'pulls_open');
    PERFORM quality.need(NOT EXISTS (SELECT 1 FROM lab.oot o WHERE o.study_id = NEW.id AND o.status <> 'closed'),
      'every out-of-trend result is closed', 'oot_open');
    NEW.completed_at := clock_timestamp();
  ELSIF NEW.status = 'cancelled' THEN
    PERFORM quality.need(quality.filled(NEW.cancel_reason, 5), 'record why the study is cancelled');
    NEW.completed_by := me; NEW.completed_at := clock_timestamp();
  ELSE
    RAISE EXCEPTION 'a study cannot go from % to %', OLD.status, NEW.status USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END $$;

CREATE FUNCTION lab.pull_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE st lab.stability_study;
BEGIN
  SELECT * INTO st FROM lab.stability_study WHERE id = NEW.study_id;
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(st.status = 'active', 'time points are scheduled when the protocol is approved');
    PERFORM quality.need(NEW.month = ANY (st.timepoints), 'the time point is in the protocol');
    NEW.due_date := (st.start_date + make_interval(months => NEW.month))::date;
    NEW.sample_id := NULL; NEW.pulled_by := NULL; NEW.pulled_at := NULL;
    RETURN NEW;
  END IF;
  PERFORM quality.need(NEW.study_id = OLD.study_id AND NEW.month = OLD.month AND NEW.due_date = OLD.due_date,
    'a time point stays as scheduled', 'record_locked');
  PERFORM quality.need(OLD.sample_id IS NULL AND NEW.sample_id IS NOT NULL, 'a time point is pulled once', 'record_locked');
  PERFORM quality.need(st.status = 'active', 'samples are pulled while the study is active');
  PERFORM quality.need(NEW.pulled_by = core.current_user_id(), 'the pull is recorded by the person who pulled it');
  PERFORM quality.need(EXISTS (SELECT 1 FROM lab.sample s WHERE s.id = NEW.sample_id AND s.source_kind = 'stability'
    AND s.spec_id = st.spec_id), 'the sample is a stability sample against the protocol''s specification');
  NEW.pulled_at := clock_timestamp();
  RETURN NEW;
END $$;

-- ---- out-of-trend results ------------------------------------------------------------------------
CREATE TABLE lab.oot (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id      uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  number         text NOT NULL,
  source         text NOT NULL CHECK (source IN ('stability', 'process')),
  study_id       uuid REFERENCES lab.stability_study (id),
  result_id      uuid REFERENCES lab.result (id),
  batch_step_id  uuid REFERENCES prod.batch_step (id),
  subject        text NOT NULL,
  value          numeric NOT NULL,
  rule           text NOT NULL,
  detail         text NOT NULL,
  status         text NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'assessed', 'closed')),
  opened_at      timestamptz NOT NULL DEFAULT clock_timestamp(),
  assessment     text,
  action         text CHECK (action IN ('none', 'monitor', 'deviation')),
  deviation_ref  text,
  assessed_by    uuid REFERENCES core.app_user (id),
  assessed_at    timestamptz,
  closed_by      uuid REFERENCES core.app_user (id),
  closed_at      timestamptz,
  signature_id   uuid REFERENCES core.e_signature (id),
  updated_at     timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version    integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, number),
  CHECK ((source = 'stability' AND result_id IS NOT NULL AND study_id IS NOT NULL) OR (source = 'process' AND batch_step_id IS NOT NULL))
);
CREATE UNIQUE INDEX oot_once_per_result ON lab.oot (tenant_id, result_id) WHERE result_id IS NOT NULL;
CREATE UNIQUE INDEX oot_once_per_step ON lab.oot (tenant_id, batch_step_id) WHERE batch_step_id IS NOT NULL;

CREATE FUNCTION lab.oot_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id();
BEGIN
  IF TG_OP = 'INSERT' THEN
    NEW.status := 'open'; NEW.opened_at := clock_timestamp();
    PERFORM quality.need(NEW.result_id IS NULL OR (SELECT status FROM lab.result WHERE id = NEW.result_id) = 'valid',
      'an out-of-trend record is for a valid result');
    PERFORM quality.need(NEW.batch_step_id IS NULL OR (SELECT status FROM prod.batch_step WHERE id = NEW.batch_step_id) <> 'pending',
      'an out-of-trend record is for a recorded value');
    RETURN NEW;
  END IF;
  PERFORM quality.need(OLD.status <> 'closed', 'a closed out-of-trend record stays as it is', 'record_locked');
  PERFORM quality.need(NEW.value = OLD.value AND NEW.rule = OLD.rule AND NEW.detail = OLD.detail AND NEW.subject = OLD.subject
    AND NEW.result_id IS NOT DISTINCT FROM OLD.result_id AND NEW.batch_step_id IS NOT DISTINCT FROM OLD.batch_step_id,
    'what was found stays as it was found', 'record_locked');
  IF NEW.status = OLD.status THEN
    RETURN NEW;
  ELSIF OLD.status = 'open' AND NEW.status = 'assessed' THEN
    PERFORM quality.need(NEW.assessed_by = me AND quality.filled(NEW.assessment, 10) AND NEW.action IS NOT NULL,
      'the assessment records the cause and what follows');
    PERFORM quality.need(NEW.action <> 'deviation' OR quality.filled(NEW.deviation_ref), 'name the deviation', 'deviation_needed');
    NEW.assessed_at := clock_timestamp();
  ELSIF OLD.status = 'assessed' AND NEW.status = 'closed' THEN
    PERFORM quality.need(NEW.closed_by = me AND me <> OLD.assessed_by, 'QA closes the record, not the assessor', 'segregation_of_duties');
    PERFORM quality.need(quality.signed(NEW.signature_id, 'approved', 'lab.oot', NEW.id), 'closing needs a signature');
    NEW.closed_at := clock_timestamp();
  ELSIF OLD.status = 'assessed' AND NEW.status = 'open' THEN
    PERFORM quality.need(me IS NOT NULL AND me <> OLD.assessed_by, 'QA returns the assessment');
    NEW.assessed_by := NULL; NEW.assessed_at := NULL;
  ELSE
    RAISE EXCEPTION 'an out-of-trend record cannot go from % to %', OLD.status, NEW.status USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END $$;

-- ---- serialisation -------------------------------------------------------------------------------
ALTER TABLE stock.material ADD COLUMN gtin text CHECK (gtin ~ '^[0-9]{14}$');
CREATE UNIQUE INDEX material_gtin ON stock.material (tenant_id, gtin) WHERE gtin IS NOT NULL;

-- GS1 check digit: weights 3,1,3,... from the right of the first 13 digits.
CREATE FUNCTION stock.gtin_ok(g text) RETURNS boolean
LANGUAGE sql IMMUTABLE AS $$
  SELECT g ~ '^[0-9]{14}$' AND (10 - (SELECT sum(substr(g, i, 1)::int * CASE WHEN i % 2 = 1 THEN 3 ELSE 1 END)
                                      FROM generate_series(1, 13) i) % 10) % 10 = substr(g, 14, 1)::int
$$;

CREATE TABLE stock.serial (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id    uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  lot_id       uuid NOT NULL REFERENCES stock.lot (id),
  gtin         text NOT NULL,
  serial       text NOT NULL CHECK (serial ~ '^[A-Z0-9]{8,20}$'),
  status       text NOT NULL DEFAULT 'commissioned' CHECK (status IN ('commissioned', 'shipped', 'decommissioned')),
  dispatch_id  uuid REFERENCES stock.dispatch (id),
  reason       text,
  created_by   uuid NOT NULL REFERENCES core.app_user (id),
  created_at   timestamptz NOT NULL DEFAULT clock_timestamp(),
  changed_by   uuid REFERENCES core.app_user (id),
  changed_at   timestamptz,
  updated_at   timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version  integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, gtin, serial)
);
CREATE INDEX serial_lot ON stock.serial (lot_id, status);

CREATE FUNCTION stock.material_gtin_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.gtin IS NOT NULL THEN
    PERFORM quality.need(stock.gtin_ok(NEW.gtin), 'the GTIN''s check digit is wrong');
    PERFORM quality.need(NEW.kind = 'finished' AND NEW.unit IN ('packs', 'units'), 'serial numbers are for packs of finished product');
  END IF;
  IF TG_OP = 'UPDATE' THEN
    PERFORM quality.need(NEW.gtin IS NOT DISTINCT FROM OLD.gtin
      OR NOT EXISTS (SELECT 1 FROM stock.serial s JOIN stock.lot l ON l.id = s.lot_id WHERE l.material_id = NEW.id),
      'the GTIN is fixed once serial numbers exist', 'record_locked');
  END IF;
  RETURN NEW;
END $$;

CREATE FUNCTION stock.serial_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id();
DECLARE l record;
BEGIN
  SELECT lot.status, lot.received_qty, m.gtin INTO l FROM stock.lot lot JOIN stock.material m ON m.id = lot.material_id
   WHERE lot.id = NEW.lot_id;
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.created_by = me, 'serial numbers are commissioned in the signed-in person''s name');
    PERFORM quality.need(l.gtin IS NOT NULL AND NEW.gtin = l.gtin, 'the product has a GTIN and the serial carries it');
    PERFORM quality.need(l.status <> 'rejected', 'a rejected lot gets no serial numbers');
    PERFORM quality.need((SELECT count(*) FROM stock.serial s WHERE s.lot_id = NEW.lot_id) < l.received_qty,
      'a lot has at most one serial number per pack', 'too_many_serials');
    NEW.status := 'commissioned'; NEW.dispatch_id := NULL;
    RETURN NEW;
  END IF;
  PERFORM quality.need(NEW.serial = OLD.serial AND NEW.gtin = OLD.gtin AND NEW.lot_id = OLD.lot_id AND NEW.created_by = OLD.created_by,
    'a serial number stays as issued', 'record_locked');
  PERFORM quality.need(NEW.changed_by = me, 'the change is recorded in the signed-in person''s name');
  IF OLD.status = 'commissioned' AND NEW.status = 'shipped' THEN
    PERFORM quality.need(EXISTS (SELECT 1 FROM stock.dispatch_line x WHERE x.dispatch_id = NEW.dispatch_id AND x.lot_id = NEW.lot_id),
      'the pack is shipped on an order that took its lot');
  ELSIF OLD.status = 'commissioned' AND NEW.status = 'decommissioned' THEN
    PERFORM quality.need(quality.filled(NEW.reason, 3) AND NEW.dispatch_id IS NULL, 'record why the pack is decommissioned');
  ELSE
    RAISE EXCEPTION 'a serial number cannot go from % to %', OLD.status, NEW.status USING ERRCODE = 'check_violation';
  END IF;
  NEW.changed_at := clock_timestamp();
  RETURN NEW;
END $$;

-- A serialised product ships only with one shipped serial number per pack.
CREATE FUNCTION stock.dispatch_serial_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.status = 'shipped' AND OLD.status <> 'shipped' AND (SELECT gtin FROM stock.material WHERE id = NEW.material_id) IS NOT NULL THEN
    PERFORM quality.need((SELECT count(*) FROM stock.serial s WHERE s.dispatch_id = NEW.id AND s.status = 'shipped') = NEW.quantity,
      'every pack on the order is scanned to a serial number', 'serials_missing');
  END IF;
  RETURN NEW;
END $$;

CREATE TRIGGER method_guard BEFORE INSERT OR UPDATE ON lab.method FOR EACH ROW EXECUTE FUNCTION lab.method_guard();
CREATE TRIGGER study_guard BEFORE INSERT OR UPDATE ON lab.stability_study FOR EACH ROW EXECUTE FUNCTION lab.study_guard();
CREATE TRIGGER pull_guard BEFORE INSERT OR UPDATE ON lab.stability_pull FOR EACH ROW EXECUTE FUNCTION lab.pull_guard();
CREATE TRIGGER oot_guard BEFORE INSERT OR UPDATE ON lab.oot FOR EACH ROW EXECUTE FUNCTION lab.oot_guard();
CREATE TRIGGER material_gtin_guard BEFORE INSERT OR UPDATE ON stock.material FOR EACH ROW EXECUTE FUNCTION stock.material_gtin_guard();
CREATE TRIGGER serial_guard BEFORE INSERT OR UPDATE ON stock.serial FOR EACH ROW EXECUTE FUNCTION stock.serial_guard();
CREATE TRIGGER dispatch_serial_guard BEFORE UPDATE ON stock.dispatch FOR EACH ROW EXECUTE FUNCTION stock.dispatch_serial_guard();

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['lab.method', 'lab.stability_study', 'lab.stability_pull', 'lab.oot', 'stock.serial'] LOOP
    PERFORM core.enable_tenant_rls(t::regclass);
    EXECUTE format('CREATE TRIGGER touch BEFORE UPDATE ON %s FOR EACH ROW EXECUTE FUNCTION core.touch_row()', t);
    EXECUTE format('CREATE TRIGGER audit_capture AFTER INSERT OR UPDATE ON %s '
                   'FOR EACH ROW EXECUTE FUNCTION audit.capture(%L, %L)', t, 'reason', 'id');
    EXECUTE format('CREATE TRIGGER no_delete BEFORE DELETE ON %s FOR EACH ROW EXECUTE FUNCTION core.forbid_delete()', t);
  END LOOP;
END
$$;

REVOKE ALL ON FUNCTION lab.method_guard(), lab.study_guard(), lab.pull_guard(), lab.oot_guard(), stock.material_gtin_guard(),
  stock.serial_guard(), stock.dispatch_serial_guard() FROM PUBLIC;
GRANT SELECT, INSERT, UPDATE ON lab.method, lab.stability_study, lab.stability_pull, lab.oot, stock.serial TO ardva_app;
GRANT SELECT ON lab.method, lab.stability_study, lab.stability_pull, lab.oot, stock.serial TO ardva_reporting;
GRANT EXECUTE ON FUNCTION stock.gtin_ok(text) TO ardva_app, ardva_reporting;
