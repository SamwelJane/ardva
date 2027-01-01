-- 0034_production_lab_management.sql
-- Production and QC laboratory, third part. Around the master records, batches, samples and results of 0017 and 0018:
--   prod.setting           switches of the company, all off: production review, sample receipt, instrument on each number
--   prod.production_order  what is to be made and by when; approved by someone other than its author; batches hang on it
--   prod.batch             planned days, line, person, the bulk batch a packaging batch uses, hold, yield in percent, review
--   prod.mbr               manufacturing or packaging, yield limits, the specification that decides release, what to reconcile
--   prod.batch_step        stage, equipment used, number of in-process readings, lots and weights dispensed
--   prod.dispensing, prod.ipc_reading, prod.step_correction, prod.reconciliation
--   lab.sample             kind of sample, place, quantity, receipt, storage, due date, retention and disposal
--   lab.assignment         who tests what, by when
--   lab.result             replicates, calculation with its inputs, instrument, method version, comment
--   lab.result_correction  a transcription error, corrected with a second person; never a way around an OOS
--   lab.reagent            reagents, reference standards and solutions in the laboratory, and in which results they were used
--   prod.attachment, prod.document_link   files and controlled documents
-- It also closes gaps in the rules of 0017: a batch could be released while other samples of it were still being tested,
-- while an OOS or out-of-trend record of it was open, or on a sample tested against another product's specification.
-- Existing records are not changed; every new rule on a master record or specification applies only where it says so.
-- Run as ardva_owner.

INSERT INTO platform.permission (code, module_code, description) VALUES
  ('plan.manage',         'production', 'Write production orders and plan batches'),
  ('plan.approve',        'production', 'Approve production orders written by others'),
  ('batch.review',        'production', 'Review completed batch records for production'),
  ('sample.assign',       'production', 'Assign tests to analysts'),
  ('reagent.manage',      'production', 'Keep reagents, reference standards and solutions'),
  ('reagent.approve',     'production', 'Approve reagents, reference standards and solutions registered by others'),
  ('production.settings', 'production', 'Change the rules for production and the laboratory, and link procedures');

UPDATE platform.role_template SET permissions = permissions || ARRAY['reagent.manage'] WHERE code = 'qc_analyst';
UPDATE platform.role_template SET permissions = permissions || ARRAY['reagent.approve'] WHERE code = 'qc_reviewer';
INSERT INTO platform.role_template (code, name, description, permissions, module_code) VALUES
  ('production_planner', 'Production planner', 'Writes production orders and plans batches', ARRAY['production.read', 'plan.manage'], 'production'),
  ('production_manager', 'Production manager', 'Approves production orders and reviews completed batch records',
     ARRAY['production.read', 'plan.approve', 'batch.review', 'production.settings'], 'production'),
  ('qc_manager', 'QC manager', 'Assigns tests, reviews results and approves reagents and standards',
     ARRAY['production.read', 'sample.assign', 'result.review', 'reagent.approve', 'production.settings'], 'production');

CREATE TABLE prod.setting (
  tenant_id                  uuid PRIMARY KEY DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  require_production_review  boolean NOT NULL DEFAULT false,
  require_sample_receipt     boolean NOT NULL DEFAULT false,
  require_result_instrument  boolean NOT NULL DEFAULT false,
  updated_at                 timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version                integer NOT NULL DEFAULT 1
);

CREATE FUNCTION prod.module_on(p_code text) RETURNS boolean
LANGUAGE sql STABLE AS $$ SELECT coalesce((SELECT enabled FROM core.tenant_module WHERE module_code = p_code), false) $$;

-- ---- production orders ---------------------------------------------------------------------------------
CREATE TABLE prod.production_order (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id    uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  number       text NOT NULL,
  mbr_code     text NOT NULL,
  product      text NOT NULL,
  quantity     numeric(14, 3) NOT NULL CHECK (quantity > 0),
  unit         text NOT NULL,
  due_on       date NOT NULL,
  priority     text NOT NULL DEFAULT 'normal' CHECK (priority IN ('low', 'normal', 'high', 'urgent')),
  reference    text NOT NULL DEFAULT '',      -- sales order, forecast or campaign
  status       text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'approved', 'closed', 'cancelled')),
  created_by   uuid NOT NULL REFERENCES core.app_user (id),
  created_at   timestamptz NOT NULL DEFAULT clock_timestamp(),
  approved_by  uuid REFERENCES core.app_user (id),
  approved_at  timestamptz,
  note         text,                          -- why it was closed short or cancelled
  updated_at   timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version  integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, number)
);

ALTER TABLE prod.mbr
  ADD COLUMN kind           text NOT NULL DEFAULT 'manufacturing' CHECK (kind IN ('manufacturing', 'packaging')),
  ADD COLUMN yield_min_pct  numeric(6, 2) CHECK (yield_min_pct >= 0),
  ADD COLUMN yield_max_pct  numeric(6, 2) CHECK (yield_max_pct > 0),
  ADD COLUMN spec_code      text,             -- the specification an approved sample must have been tested to before release
  ADD COLUMN reconcile      jsonb NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(reconcile) = 'array'),  -- [{item, unit, limit_pct}]
  ADD CONSTRAINT mbr_yield_order CHECK (yield_min_pct IS NULL OR yield_max_pct IS NULL OR yield_min_pct <= yield_max_pct);

ALTER TABLE prod.batch
  ADD COLUMN order_id         uuid REFERENCES prod.production_order (id),
  ADD COLUMN source_batch_id  uuid REFERENCES prod.batch (id),       -- the bulk batch a packaging batch packs
  ADD COLUMN planned_start    date,
  ADD COLUMN planned_end      date,
  ADD COLUMN first_start      date,                                  -- the first plan, kept when the batch is moved
  ADD COLUMN first_end        date,
  ADD COLUMN moved            smallint NOT NULL DEFAULT 0,
  ADD COLUMN plan_reason      text,
  ADD COLUMN line_id          uuid REFERENCES eng.asset (id),
  ADD COLUMN assigned_to      uuid REFERENCES core.app_user (id),
  ADD COLUMN yield_pct        numeric GENERATED ALWAYS AS (round(yield_qty * 100 / planned_qty, 2)) STORED,
  ADD COLUMN yield_deviation  text,
  ADD COLUMN hold_reason      text,
  ADD COLUMN held_by          uuid REFERENCES core.app_user (id),
  ADD COLUMN held_at          timestamptz,
  ADD COLUMN reviewed_by      uuid REFERENCES core.app_user (id),
  ADD COLUMN reviewed_at      timestamptz,
  ADD COLUMN review_note      text,
  ADD COLUMN review_signature uuid REFERENCES core.e_signature (id),
  ADD CONSTRAINT batch_plan_order CHECK (planned_end >= planned_start),
  ADD CONSTRAINT batch_plan_both CHECK ((planned_start IS NULL) = (planned_end IS NULL));
CREATE INDEX batch_by_plan ON prod.batch (tenant_id, planned_start) WHERE planned_start IS NOT NULL;
CREATE INDEX batch_by_order ON prod.batch (tenant_id, order_id) WHERE order_id IS NOT NULL;

ALTER TABLE prod.batch_step
  ADD COLUMN stage          text,
  ADD COLUMN equipment      text,             -- what the master record asks for, e.g. High-shear mixer
  ADD COLUMN asset_id       uuid REFERENCES eng.asset (id),
  ADD COLUMN readings       smallint CHECK (readings BETWEEN 1 AND 200),       -- in-process readings needed before the step is done
  ADD COLUMN every_minutes  smallint CHECK (every_minutes BETWEEN 1 AND 1440);

-- One line for each lot dispensed for a step; the step then takes their sum.
CREATE TABLE prod.dispensing (
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id   uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  batch_id    uuid NOT NULL REFERENCES prod.batch (id),
  step_id     uuid NOT NULL REFERENCES prod.batch_step (id),
  lot_number  text NOT NULL CHECK (length(btrim(lot_number)) >= 1),
  gross       numeric(14, 4) CHECK (gross > 0),
  tare        numeric(14, 4) CHECK (tare >= 0),
  quantity    numeric(14, 4) NOT NULL CHECK (quantity > 0),
  asset_id    uuid REFERENCES eng.asset (id),                   -- the balance
  by_id       uuid NOT NULL REFERENCES core.app_user (id),
  at          timestamptz NOT NULL DEFAULT clock_timestamp(),
  CHECK ((gross IS NULL) = (tare IS NULL))
);
CREATE INDEX dispensing_by_step ON prod.dispensing (tenant_id, step_id);

CREATE TABLE prod.ipc_reading (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id      uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  batch_id       uuid NOT NULL REFERENCES prod.batch (id),
  step_id        uuid NOT NULL REFERENCES prod.batch_step (id),
  seq            smallint NOT NULL,
  units          numeric[] NOT NULL CHECK (cardinality(units) BETWEEN 1 AND 100),   -- each unit measured
  mean           numeric NOT NULL,
  within_limits  boolean NOT NULL,
  action         text,                        -- what was adjusted when a reading is outside its limits
  asset_id       uuid REFERENCES eng.asset (id),
  by_id          uuid NOT NULL REFERENCES core.app_user (id),
  at             timestamptz NOT NULL DEFAULT clock_timestamp(),
  UNIQUE (tenant_id, step_id, seq)
);

CREATE TABLE prod.step_correction (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id      uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  batch_id       uuid NOT NULL REFERENCES prod.batch (id),
  step_id        uuid NOT NULL REFERENCES prod.batch_step (id),
  old_value      numeric NOT NULL,
  new_value      numeric NOT NULL,
  reason         text NOT NULL CHECK (length(btrim(reason)) >= 5),
  deviation_ref  text,
  status         text NOT NULL DEFAULT 'requested' CHECK (status IN ('requested', 'approved', 'refused')),
  requested_by   uuid NOT NULL REFERENCES core.app_user (id),
  requested_at   timestamptz NOT NULL DEFAULT clock_timestamp(),
  decided_by     uuid REFERENCES core.app_user (id),
  decided_at     timestamptz,
  signature_id   uuid REFERENCES core.e_signature (id),
  updated_at     timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version    integer NOT NULL DEFAULT 1,
  CHECK (new_value <> old_value)
);
CREATE UNIQUE INDEX step_correction_one_open ON prod.step_correction (tenant_id, step_id) WHERE status = 'requested';

CREATE TABLE prod.reconciliation (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id      uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  batch_id       uuid NOT NULL REFERENCES prod.batch (id),
  item           text NOT NULL CHECK (length(btrim(item)) >= 2),
  unit           text NOT NULL,
  issued         numeric(14, 3) NOT NULL CHECK (issued > 0),
  used           numeric(14, 3) NOT NULL CHECK (used >= 0),
  sampled        numeric(14, 3) NOT NULL DEFAULT 0 CHECK (sampled >= 0),
  returned       numeric(14, 3) NOT NULL DEFAULT 0 CHECK (returned >= 0),
  destroyed      numeric(14, 3) NOT NULL DEFAULT 0 CHECK (destroyed >= 0),
  difference     numeric GENERATED ALWAYS AS (issued - used - sampled - returned - destroyed) STORED,
  difference_pct numeric GENERATED ALWAYS AS (round((issued - used - sampled - returned - destroyed) * 100 / issued, 3)) STORED,
  limit_pct      numeric(6, 3),               -- copied from the master record
  within_limit   boolean NOT NULL DEFAULT true,
  deviation_ref  text,
  status         text NOT NULL DEFAULT 'recorded' CHECK (status IN ('recorded', 'verified', 'replaced')),
  recorded_by    uuid NOT NULL REFERENCES core.app_user (id),
  recorded_at    timestamptz NOT NULL DEFAULT clock_timestamp(),
  verified_by    uuid REFERENCES core.app_user (id),
  verified_at    timestamptz,
  signature_id   uuid REFERENCES core.e_signature (id),
  updated_at     timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version    integer NOT NULL DEFAULT 1
);
CREATE UNIQUE INDEX reconciliation_one ON prod.reconciliation (tenant_id, batch_id, lower(item)) WHERE status <> 'replaced';

CREATE TABLE prod.attachment (
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id   uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  subject     text NOT NULL CHECK (subject IN ('batch', 'sample', 'reagent')),
  subject_id  uuid NOT NULL,
  file_id     uuid NOT NULL REFERENCES core.file_object (id),
  title       text NOT NULL CHECK (length(btrim(title)) >= 3),
  added_by    uuid NOT NULL REFERENCES core.app_user (id),
  added_at    timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX attachment_by_subject ON prod.attachment (tenant_id, subject, subject_id);

CREATE TABLE prod.document_link (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id    uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  subject      text NOT NULL CHECK (subject IN ('planning', 'manufacturing', 'packaging', 'in_process_control', 'sampling', 'testing', 'oos',
                                                'reagents', 'stability', 'mbr', 'spec', 'method')),
  subject_id   uuid,                          -- the master record, specification or method; none for a task
  document_id  uuid NOT NULL REFERENCES docs.document (id),
  linked_by    uuid NOT NULL REFERENCES core.app_user (id),
  linked_at    timestamptz NOT NULL DEFAULT clock_timestamp(),
  active       boolean NOT NULL DEFAULT true,
  CHECK ((subject IN ('mbr', 'spec', 'method')) = (subject_id IS NOT NULL))
);
CREATE UNIQUE INDEX prod_document_link_one ON prod.document_link (tenant_id, subject, coalesce(subject_id, '00000000-0000-0000-0000-000000000000'), document_id) WHERE active;

-- ---- laboratory --------------------------------------------------------------------------------------------
ALTER TABLE lab.spec ADD COLUMN material_code text;       -- lots of another material are not tested to it

ALTER TABLE lab.sample
  ADD COLUMN sample_type     text CHECK (sample_type IN ('raw_material', 'packaging_material', 'in_process', 'bulk', 'finished', 'stability', 'water',
                                                         'environmental', 'cleaning', 'other')),
  ADD COLUMN sampling_point  text,
  ADD COLUMN quantity        numeric(14, 3) CHECK (quantity > 0),
  ADD COLUMN unit            text,
  ADD COLUMN priority        text NOT NULL DEFAULT 'normal' CHECK (priority IN ('normal', 'urgent')),
  ADD COLUMN due_on          date,
  ADD COLUMN received_by     uuid REFERENCES core.app_user (id),
  ADD COLUMN received_at     timestamptz,
  ADD COLUMN receipt_note    text,
  ADD COLUMN storage         text,
  ADD COLUMN submitted_at    timestamptz,
  ADD COLUMN retained_qty    numeric(14, 3) CHECK (retained_qty >= 0),
  ADD COLUMN keep_until      date,
  ADD COLUMN disposed_by     uuid REFERENCES core.app_user (id),
  ADD COLUMN disposed_at     timestamptz,
  ADD COLUMN disposal_note   text;

CREATE TABLE lab.assignment (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id    uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  sample_id    uuid NOT NULL REFERENCES lab.sample (id),
  test_key     text NOT NULL,
  assigned_to  uuid NOT NULL REFERENCES core.app_user (id),
  due_on       date,
  assigned_by  uuid NOT NULL REFERENCES core.app_user (id),
  assigned_at  timestamptz NOT NULL DEFAULT clock_timestamp(),
  active       boolean NOT NULL DEFAULT true
);
CREATE UNIQUE INDEX assignment_one ON lab.assignment (tenant_id, sample_id, test_key) WHERE active;
CREATE INDEX assignment_by_person ON lab.assignment (tenant_id, assigned_to) WHERE active;

ALTER TABLE lab.result
  ADD COLUMN replicates     numeric[] CHECK (cardinality(replicates) BETWEEN 1 AND 100),
  ADD COLUMN calculation    text,
  ADD COLUMN inputs         jsonb,
  ADD COLUMN raw_value      numeric,          -- before rounding to the decimals of the specification
  ADD COLUMN rsd            numeric,
  ADD COLUMN asset_id       uuid REFERENCES eng.asset (id),
  ADD COLUMN method_number  text,             -- the approved version on the day of the test
  ADD COLUMN comment        text,
  ADD COLUMN corrects       uuid REFERENCES lab.result (id);
CREATE UNIQUE INDEX result_corrected_once ON lab.result (tenant_id, corrects) WHERE corrects IS NOT NULL;

CREATE TABLE lab.result_correction (
  id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id       uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  sample_id       uuid NOT NULL REFERENCES lab.sample (id),
  result_id       uuid NOT NULL REFERENCES lab.result (id),
  new_value       numeric,
  new_text        text,
  new_replicates  numeric[],
  new_inputs      jsonb,
  reason          text NOT NULL CHECK (length(btrim(reason)) >= 5),
  status          text NOT NULL DEFAULT 'requested' CHECK (status IN ('requested', 'approved', 'refused')),
  requested_by    uuid NOT NULL REFERENCES core.app_user (id),
  requested_at    timestamptz NOT NULL DEFAULT clock_timestamp(),
  decided_by      uuid REFERENCES core.app_user (id),
  decided_at      timestamptz,
  signature_id    uuid REFERENCES core.e_signature (id),
  updated_at      timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version     integer NOT NULL DEFAULT 1,
  CHECK (num_nonnulls(new_value, new_text, new_replicates, new_inputs) = 1)
);
CREATE UNIQUE INDEX result_correction_one_open ON lab.result_correction (tenant_id, result_id) WHERE status = 'requested';

CREATE TABLE lab.reagent (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id      uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  number         text NOT NULL,
  name           text NOT NULL CHECK (length(btrim(name)) >= 2),
  kind           text NOT NULL CHECK (kind IN ('reagent', 'reference_standard', 'working_standard', 'volumetric_solution', 'mobile_phase', 'indicator',
                                               'culture_media', 'column', 'other')),
  source         text NOT NULL CHECK (length(btrim(source)) >= 2),      -- supplier, or who prepared it
  source_lot     text NOT NULL DEFAULT '',
  lot_number     text,                        -- the warehouse lot it was taken from, when it was
  parent_id      uuid REFERENCES lab.reagent (id),                      -- prepared from, or standardised against
  preparation    text,
  received_on    date NOT NULL,
  expiry_date    date NOT NULL,
  open_days      smallint CHECK (open_days BETWEEN 1 AND 3650),         -- how long it keeps once opened
  opened_on      date,
  use_by         date GENERATED ALWAYS AS (least(expiry_date, opened_on + open_days)) STORED,
  strength       numeric CHECK (strength > 0),                          -- potency in %, or the factor of a solution
  strength_unit  text,
  storage        text NOT NULL DEFAULT '',
  status         text NOT NULL DEFAULT 'waiting' CHECK (status IN ('waiting', 'approved', 'rejected', 'finished')),
  registered_by  uuid NOT NULL REFERENCES core.app_user (id),
  approved_by    uuid REFERENCES core.app_user (id),
  approved_at    timestamptz,
  signature_id   uuid REFERENCES core.e_signature (id),
  note           text,                        -- why it was rejected or discarded
  updated_at     timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version    integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, number),
  CHECK (expiry_date >= received_on), CHECK (opened_on >= received_on), CHECK (parent_id <> id),
  CHECK ((strength IS NULL) = (strength_unit IS NULL))
);
CREATE TABLE lab.result_reagent (
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id   uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  result_id   uuid NOT NULL REFERENCES lab.result (id),
  reagent_id  uuid NOT NULL REFERENCES lab.reagent (id),
  UNIQUE (tenant_id, result_id, reagent_id)
);
CREATE INDEX result_reagent_by_reagent ON lab.result_reagent (tenant_id, reagent_id);

CREATE FUNCTION lab.reagent_ok(p uuid) RETURNS boolean
LANGUAGE sql STABLE AS $$ SELECT coalesce((SELECT status = 'approved' AND use_by >= current_date FROM lab.reagent WHERE id = p), false) $$;

-- The calculations a specification may name. Every input is kept with the result, so that anyone can repeat it.
--   external_standard   sample area / standard area x standard concentration / sample concentration x potency of the standard (%)
--   titration           (sample volume - blank volume) x factor x mg per ml / sample mass in mg x 100 (%)
--   loss_on_drying      (mass before - mass after) / (mass before - tare) x 100 (%)
CREATE FUNCTION lab.calculate(calc text, i jsonb) RETURNS numeric
LANGUAGE plpgsql IMMUTABLE AS $$
DECLARE needed text[]; k text; v jsonb := coalesce(i, '{}');
BEGIN
  needed := CASE calc WHEN 'external_standard' THEN ARRAY['sample_area', 'standard_area', 'standard_conc', 'sample_conc', 'potency']
    WHEN 'titration' THEN ARRAY['sample_volume', 'blank_volume', 'factor', 'mg_per_ml', 'sample_mg']
    WHEN 'loss_on_drying' THEN ARRAY['before', 'after', 'tare'] END;
  PERFORM quality.need(needed IS NOT NULL, 'the specification names an unknown calculation');
  FOREACH k IN ARRAY needed LOOP
    PERFORM quality.need(jsonb_typeof(v -> k) = 'number' AND (v ->> k)::numeric >= 0, format('the calculation needs %s', replace(k, '_', ' ')), 'inputs_missing');
  END LOOP;
  PERFORM quality.need(CASE calc WHEN 'external_standard' THEN (v ->> 'standard_area')::numeric > 0 AND (v ->> 'sample_conc')::numeric > 0
    WHEN 'titration' THEN (v ->> 'sample_mg')::numeric > 0 AND (v ->> 'sample_volume')::numeric >= (v ->> 'blank_volume')::numeric
    ELSE (v ->> 'before')::numeric > (v ->> 'tare')::numeric AND (v ->> 'after')::numeric BETWEEN (v ->> 'tare')::numeric AND (v ->> 'before')::numeric END,
    'these inputs cannot be right: check each one', 'inputs_missing');
  RETURN CASE calc
    WHEN 'external_standard' THEN (v ->> 'sample_area')::numeric / (v ->> 'standard_area')::numeric * (v ->> 'standard_conc')::numeric / (v ->> 'sample_conc')::numeric * (v ->> 'potency')::numeric
    WHEN 'titration' THEN ((v ->> 'sample_volume')::numeric - (v ->> 'blank_volume')::numeric) * (v ->> 'factor')::numeric * (v ->> 'mg_per_ml')::numeric / (v ->> 'sample_mg')::numeric * 100
    ELSE ((v ->> 'before')::numeric - (v ->> 'after')::numeric) / ((v ->> 'before')::numeric - (v ->> 'tare')::numeric) * 100 END;
END $$;

-- ---- rules: production ----------------------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION prod.mbr_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id();
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.author_id = me, 'a master record is written in the author''s own name');
    NEW.status := 'draft';
    RETURN NEW;
  END IF;
  PERFORM quality.need(OLD.status <> 'retired', 'a retired master record stays as it is', 'record_locked');
  PERFORM quality.need(OLD.status = 'draft' OR (NEW.steps = OLD.steps AND NEW.batch_size = OLD.batch_size AND NEW.product = OLD.product
    AND NEW.kind = OLD.kind AND NEW.reconcile = OLD.reconcile AND NEW.spec_code IS NOT DISTINCT FROM OLD.spec_code
    AND NEW.yield_min_pct IS NOT DISTINCT FROM OLD.yield_min_pct AND NEW.yield_max_pct IS NOT DISTINCT FROM OLD.yield_max_pct),
    'an approved master record is changed only by a new version', 'record_locked');
  IF OLD.status = 'draft' AND NEW.status = 'approved' THEN
    PERFORM quality.need(NEW.approved_by = me AND me <> OLD.author_id, 'a master record is approved by someone other than its author',
      'segregation_of_duties');
    PERFORM quality.need(quality.signed(NEW.signature_id, 'approved', 'prod.mbr', NEW.id), 'approval needs a signature');
    NEW.approved_at := clock_timestamp();
  ELSIF NEW.status <> OLD.status AND NOT (OLD.status = 'approved' AND NEW.status = 'retired') THEN
    RAISE EXCEPTION 'a master record cannot go from % to %', OLD.status, NEW.status USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END $$;

CREATE FUNCTION prod.order_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id();
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.created_by = me, 'a production order is written in the signed-in person''s name');
    PERFORM quality.need(EXISTS (SELECT 1 FROM prod.mbr WHERE code = NEW.mbr_code AND status = 'approved'), 'a production order names an approved master record', 'mbr_not_approved');
    NEW.status := 'draft';
    RETURN NEW;
  END IF;
  PERFORM quality.need(OLD.status IN ('draft', 'approved'), 'a closed or cancelled order stays as it is', 'record_locked');
  PERFORM quality.need((NEW.number, NEW.mbr_code, NEW.product, NEW.unit, NEW.created_by) = (OLD.number, OLD.mbr_code, OLD.product, OLD.unit, OLD.created_by)
    AND (OLD.status = 'draft' OR NEW.quantity = OLD.quantity), 'the product and an approved quantity stay the same', 'record_locked');
  IF OLD.status = 'draft' AND NEW.status = 'approved' THEN
    PERFORM quality.need(NEW.approved_by = me AND me <> OLD.created_by, 'an order is approved by someone other than its author', 'segregation_of_duties');
    NEW.approved_at := clock_timestamp();
  ELSIF NEW.status = 'closed' THEN
    PERFORM quality.need(OLD.status = 'approved' AND quality.filled(NEW.note), 'an approved order is closed with a note');
    PERFORM quality.need(NOT EXISTS (SELECT 1 FROM prod.batch WHERE order_id = NEW.id AND status NOT IN ('released', 'rejected')),
      'every batch of the order is released or rejected first', 'batches_open');
  ELSIF NEW.status = 'cancelled' THEN
    PERFORM quality.need(quality.filled(NEW.note), 'record why the order is cancelled');
    PERFORM quality.need(NOT EXISTS (SELECT 1 FROM prod.batch WHERE order_id = NEW.id), 'an order with batches is closed, not cancelled', 'batches_open');
  ELSIF NEW.status <> OLD.status THEN
    RAISE EXCEPTION 'an order cannot go from % to %', OLD.status, NEW.status USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END $$;

-- Everything 0017 checked, and: the order and bulk batch, the plan, hold, production review, reconciliation, yield limits,
-- and release only with every sample and investigation of the batch settled.
CREATE OR REPLACE FUNCTION prod.batch_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id(); m prod.mbr; cfg prod.setting;
BEGIN
  SELECT * INTO m FROM prod.mbr WHERE id = NEW.mbr_id;
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.created_by = me, 'a batch is started in the signed-in person''s name');
    PERFORM quality.need(m.status = 'approved', 'a batch is made only from an approved master record', 'mbr_not_approved');
    PERFORM quality.need(NEW.order_id IS NULL OR EXISTS (SELECT 1 FROM prod.production_order o WHERE o.id = NEW.order_id AND o.status = 'approved' AND o.mbr_code = m.code),
      'the batch belongs to an approved order for the same master record', 'order_not_approved');
    PERFORM quality.need(NEW.source_batch_id IS NULL OR (m.kind = 'packaging' AND EXISTS (SELECT 1 FROM prod.batch b JOIN prod.mbr x ON x.id = b.mbr_id
      WHERE b.id = NEW.source_batch_id AND b.status IN ('completed', 'released') AND b.hold_reason IS NULL AND x.kind = 'manufacturing')), 'a packaging batch packs a completed bulk batch', 'bulk_not_ready');
    PERFORM quality.need(m.kind = 'manufacturing' OR NEW.source_batch_id IS NOT NULL, 'a packaging batch names the bulk batch it packs', 'bulk_not_ready');
    NEW.status := 'planned'; NEW.first_start := NEW.planned_start; NEW.first_end := NEW.planned_end; NEW.moved := 0;
    NEW.hold_reason := NULL; NEW.held_by := NULL; NEW.held_at := NULL; NEW.reviewed_by := NULL; NEW.reviewed_at := NULL;
    RETURN NEW;
  END IF;
  PERFORM quality.need(OLD.status NOT IN ('released', 'rejected'), 'a released or rejected batch stays as it is', 'record_locked');
  PERFORM quality.need(NEW.number = OLD.number AND NEW.mbr_id = OLD.mbr_id AND NEW.planned_qty = OLD.planned_qty,
    'the batch number, master record and size stay the same', 'record_locked');
  PERFORM quality.need(NEW.order_id IS NOT DISTINCT FROM OLD.order_id AND NEW.source_batch_id IS NOT DISTINCT FROM OLD.source_batch_id,
    'the order and bulk batch stay the same', 'record_locked');
  PERFORM quality.need(OLD.clearance_verified_by IS NULL OR (NEW.clearance_by = OLD.clearance_by
    AND NEW.clearance_verified_by = OLD.clearance_verified_by), 'line clearance stays as signed', 'record_locked');

  -- hold: nothing goes on while a batch is held
  IF NEW.hold_reason IS DISTINCT FROM OLD.hold_reason THEN
    PERFORM quality.need(NEW.status = OLD.status, 'a hold is set or lifted on its own');
    IF OLD.hold_reason IS NULL THEN
      PERFORM quality.need(NEW.held_by = me AND quality.filled(NEW.hold_reason, 5), 'record why the batch is held');
      NEW.held_at := clock_timestamp();
    ELSE
      PERFORM quality.need(NEW.hold_reason IS NULL AND me <> OLD.held_by, 'a hold is lifted by someone other than the person who set it', 'segregation_of_duties');
      NEW.held_by := NULL; NEW.held_at := NULL;
    END IF;
    RETURN NEW;
  END IF;
  PERFORM quality.need(OLD.hold_reason IS NULL OR NEW.status = 'rejected', 'the batch is on hold', 'batch_on_hold');

  -- the plan
  IF (NEW.planned_start, NEW.planned_end, NEW.line_id, NEW.assigned_to) IS DISTINCT FROM (OLD.planned_start, OLD.planned_end, OLD.line_id, OLD.assigned_to) THEN
    PERFORM quality.need(OLD.status IN ('planned', 'in_progress'), 'a finished batch is not planned again', 'record_locked');
    PERFORM quality.need(OLD.status = 'planned' OR (NEW.planned_start IS NOT DISTINCT FROM OLD.planned_start AND NEW.line_id IS NOT DISTINCT FROM OLD.line_id),
      'the start and line of a running batch stay the same', 'record_locked');
    IF OLD.planned_start IS NULL THEN
      NEW.first_start := NEW.planned_start; NEW.first_end := NEW.planned_end;
    ELSE
      PERFORM quality.need(quality.filled(NEW.plan_reason), 'record why the plan changes');
      PERFORM quality.need(NEW.planned_start IS NOT NULL, 'a planned batch is moved, not taken out of the plan');
      NEW.first_start := OLD.first_start; NEW.first_end := OLD.first_end;
      NEW.moved := OLD.moved + CASE WHEN (NEW.planned_start, NEW.planned_end) IS DISTINCT FROM (OLD.planned_start, OLD.planned_end) THEN 1 ELSE 0 END;
    END IF;
  ELSE
    NEW.first_start := OLD.first_start; NEW.first_end := OLD.first_end; NEW.moved := OLD.moved;
  END IF;

  IF OLD.status = 'planned' AND NEW.status = 'planned' AND NEW.clearance_by IS DISTINCT FROM OLD.clearance_by THEN
    PERFORM quality.need(NEW.clearance_by = me AND quality.filled(NEW.clearance_note), 'line clearance is recorded by the person who checked the line');
    NEW.clearance_at := clock_timestamp();
  ELSIF OLD.status = 'planned' AND NEW.status = 'in_progress' THEN
    PERFORM quality.need(OLD.clearance_by IS NOT NULL AND NEW.clearance_verified_by = me AND me <> OLD.clearance_by
      AND quality.signed(NEW.clearance_signature, 'verified', 'prod.batch', NEW.id),
      'line clearance is verified, with a signature, by a second person before the batch starts', 'segregation_of_duties');
    PERFORM quality.need(m.status = 'approved', 'the master record was replaced since: start a new batch from the current version', 'mbr_not_approved');
    PERFORM quality.need(NEW.line_id IS NULL OR eng.fit_for_use(NEW.line_id), 'the line is not fit for use', 'equipment_not_fit');
    NEW.started_at := clock_timestamp();
  ELSIF OLD.status = 'in_progress' AND NEW.status = 'completed' THEN
    PERFORM quality.need(NEW.completed_by = me AND NEW.yield_qty IS NOT NULL AND NEW.yield_qty >= 0, 'record the yield');
    PERFORM quality.need(NOT EXISTS (SELECT 1 FROM prod.batch_step s WHERE s.batch_id = NEW.id
      AND (s.status = 'pending' OR (s.critical AND s.status <> 'verified'))),
      'every step is done and every critical step verified', 'steps_open');
    PERFORM quality.need(NOT EXISTS (SELECT 1 FROM prod.step_correction c WHERE c.batch_id = NEW.id AND c.status = 'requested'), 'every correction is decided first', 'corrections_open');
    PERFORM quality.need(NOT EXISTS (SELECT 1 FROM jsonb_array_elements(m.reconcile) r WHERE NOT EXISTS (SELECT 1 FROM prod.reconciliation x
      WHERE x.batch_id = NEW.id AND x.status = 'verified' AND lower(x.item) = lower(r ->> 'item'))), 'every item of the master record is reconciled and verified', 'reconciliation_open');
    PERFORM quality.need((coalesce(NEW.yield_qty * 100 / NEW.planned_qty >= m.yield_min_pct, true) AND coalesce(NEW.yield_qty * 100 / NEW.planned_qty <= m.yield_max_pct, true))
      OR quality.filled(NEW.yield_deviation), 'a yield outside its limits names its deviation', 'deviation_needed');
    NEW.completed_at := clock_timestamp();
  ELSIF OLD.status = 'completed' AND NEW.status = 'completed' AND NEW.reviewed_by IS DISTINCT FROM OLD.reviewed_by THEN
    PERFORM quality.need(OLD.reviewed_by IS NULL AND NEW.reviewed_by = me AND me <> OLD.completed_by, 'the record is reviewed once, by someone other than the person who completed it', 'segregation_of_duties');
    PERFORM quality.need(quality.signed(NEW.review_signature, 'reviewed', 'prod.batch', NEW.id), 'the review needs a signature');
    PERFORM quality.need(NOT EXISTS (SELECT 1 FROM prod.step_correction c WHERE c.batch_id = NEW.id AND c.status = 'requested'), 'every correction is decided first', 'corrections_open');
    NEW.reviewed_at := clock_timestamp();
  ELSIF OLD.status = 'completed' AND NEW.status IN ('released', 'rejected') THEN
    PERFORM quality.need(NEW.released_by = me AND me <> OLD.completed_by AND NOT EXISTS (SELECT 1 FROM prod.batch_step s
      WHERE s.batch_id = NEW.id AND me IN (s.performed_by, s.verified_by)),
      'a batch is certified by QA who took no part in making it', 'segregation_of_duties');
    PERFORM quality.need(me IS DISTINCT FROM OLD.reviewed_by, 'QA certifies the batch, not its production reviewer', 'segregation_of_duties');
    PERFORM quality.need(quality.filled(NEW.release_note, 5), 'record the basis of the decision');
    PERFORM quality.need(quality.signed(NEW.release_signature, CASE NEW.status WHEN 'released' THEN 'released' ELSE 'rejected' END,
      'prod.batch', NEW.id), 'the release decision needs a signature');
    IF NEW.status = 'released' THEN
      SELECT * INTO cfg FROM prod.setting;
      PERFORM quality.need(NOT coalesce(cfg.require_production_review, false) OR OLD.reviewed_by IS NOT NULL, 'production reviews the batch record before release', 'review_needed');
      PERFORM quality.need(NOT EXISTS (SELECT 1 FROM prod.step_correction c WHERE c.batch_id = NEW.id AND c.status = 'requested'), 'every correction is decided first', 'corrections_open');
      PERFORM quality.need(EXISTS (SELECT 1 FROM lab.sample x JOIN lab.spec y ON y.id = x.spec_id WHERE x.source_kind = 'batch' AND x.source_ref = NEW.number
        AND x.status = 'approved' AND (m.spec_code IS NULL OR y.code = m.spec_code)), 'a batch is released only with an approved QC sample tested to its specification', 'qc_needed');
      PERFORM quality.need(NOT EXISTS (SELECT 1 FROM lab.sample x WHERE x.source_kind = 'batch' AND x.source_ref = NEW.number AND x.status <> 'approved'),
        'every QC sample of the batch is approved', 'qc_needed');
      PERFORM quality.need(NOT EXISTS (SELECT 1 FROM lab.oos o JOIN lab.sample x ON x.id = o.sample_id WHERE x.source_kind = 'batch' AND x.source_ref = NEW.number AND o.status <> 'closed')
        AND NOT EXISTS (SELECT 1 FROM lab.oot t JOIN prod.batch_step p ON p.id = t.batch_step_id WHERE p.batch_id = NEW.id AND t.status <> 'closed'),
        'every OOS and out-of-trend record of the batch is closed', 'investigations_open');
      PERFORM quality.need(NEW.source_batch_id IS NULL OR (SELECT status FROM prod.batch WHERE id = NEW.source_batch_id) = 'released', 'the bulk batch is released first', 'bulk_not_ready');
    END IF;
    NEW.released_at := clock_timestamp();
  ELSIF NEW.status <> OLD.status THEN
    RAISE EXCEPTION 'a batch cannot go from % to %', OLD.status, NEW.status USING ERRCODE = 'check_violation';
  END IF;
  -- what is written once stays written
  PERFORM quality.need(OLD.completed_by IS NULL OR (NEW.yield_qty, NEW.completed_by, NEW.completed_at, NEW.deviations, NEW.yield_deviation) IS NOT DISTINCT FROM
    (OLD.yield_qty, OLD.completed_by, OLD.completed_at, OLD.deviations, OLD.yield_deviation), 'the yield and deviations stay as recorded', 'record_locked');
  PERFORM quality.need(OLD.reviewed_by IS NULL OR (NEW.reviewed_by, NEW.reviewed_at, NEW.review_note, NEW.review_signature) IS NOT DISTINCT FROM
    (OLD.reviewed_by, OLD.reviewed_at, OLD.review_note, OLD.review_signature), 'the production review stays as signed', 'record_locked');
  RETURN NEW;
END $$;

-- Everything 0017 checked, and: the equipment used, lots dispensed, in-process readings, and approved corrections.
CREATE OR REPLACE FUNCTION prod.step_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id(); b prod.batch; total numeric; lots text; taken integer; good boolean; c prod.step_correction;
BEGIN
  SELECT * INTO b FROM prod.batch WHERE id = NEW.batch_id;
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(b.status = 'planned', 'steps come from the master record when the batch is created');
    NEW.status := 'pending';
    RETURN NEW;
  END IF;
  IF OLD.status <> 'pending' AND NEW.status = OLD.status THEN     -- a correction, already approved by a second person
    PERFORM quality.need(b.status IN ('in_progress', 'completed'), 'a released or rejected batch stays as it is', 'record_locked');
    SELECT * INTO c FROM prod.step_correction x WHERE x.step_id = NEW.id AND x.status = 'approved' ORDER BY x.decided_at DESC LIMIT 1;
    PERFORM quality.need(c.id IS NOT NULL AND c.decided_by = me AND c.old_value = OLD.value AND c.new_value = NEW.value
      AND to_jsonb(NEW) - ARRAY['value', 'within_limits', 'deviation_ref', 'updated_at', 'row_version'] = to_jsonb(OLD) - ARRAY['value', 'within_limits', 'deviation_ref', 'updated_at', 'row_version'],
      'a recorded step changes only by an approved correction', 'record_locked');
    NEW.within_limits := (OLD.min_value IS NULL OR NEW.value >= OLD.min_value) AND (OLD.max_value IS NULL OR NEW.value <= OLD.max_value);
    NEW.deviation_ref := coalesce(c.deviation_ref, OLD.deviation_ref);
    PERFORM quality.need(NEW.within_limits OR quality.filled(NEW.deviation_ref), 'a value outside its limits names its deviation', 'deviation_needed');
    RETURN NEW;
  END IF;
  PERFORM quality.need(b.status = 'in_progress', 'steps are recorded while the batch is in progress', 'batch_not_started');
  PERFORM quality.need(b.hold_reason IS NULL, 'the batch is on hold', 'batch_on_hold');
  PERFORM quality.need(NEW.seq = OLD.seq AND NEW.instruction = OLD.instruction AND NEW.kind = OLD.kind
    AND NEW.min_value IS NOT DISTINCT FROM OLD.min_value AND NEW.max_value IS NOT DISTINCT FROM OLD.max_value
    AND NEW.critical = OLD.critical AND NEW.equipment IS NOT DISTINCT FROM OLD.equipment AND NEW.readings IS NOT DISTINCT FROM OLD.readings
    AND NEW.target_qty IS NOT DISTINCT FROM OLD.target_qty, 'the instruction comes from the master record', 'record_locked');
  IF OLD.status = 'pending' AND NEW.status = 'done' THEN
    PERFORM quality.need(NEW.performed_by = me, 'a step is recorded by the person who did it');
    PERFORM quality.need(NOT EXISTS (SELECT 1 FROM prod.batch_step p WHERE p.batch_id = NEW.batch_id AND p.seq < NEW.seq
      AND p.status = 'pending'), 'steps are done in order', 'step_order');
    good := true;
    IF NEW.kind = 'material' THEN
      SELECT sum(d.quantity), string_agg(DISTINCT d.lot_number, ', ') INTO total, lots FROM prod.dispensing d WHERE d.step_id = NEW.id;
      IF total IS NOT NULL THEN NEW.value := total; NEW.lot_number := lots; END IF;
    ELSIF OLD.readings IS NOT NULL THEN
      SELECT count(*), avg(r.mean), bool_and(r.within_limits) INTO taken, total, good FROM prod.ipc_reading r WHERE r.step_id = NEW.id;
      PERFORM quality.need(taken >= OLD.readings, format('%s of %s readings are taken', taken, OLD.readings), 'readings_missing');
      NEW.value := round(total, 6);
    END IF;
    PERFORM quality.need(CASE NEW.kind WHEN 'check' THEN NEW.confirmed IS TRUE WHEN 'value' THEN NEW.value IS NOT NULL
      ELSE NEW.value IS NOT NULL AND quality.filled(NEW.lot_number, 1) END, 'record what the step asks for');
    NEW.within_limits := NEW.kind = 'check' OR (good AND (OLD.min_value IS NULL OR NEW.value >= OLD.min_value)
      AND (OLD.max_value IS NULL OR NEW.value <= OLD.max_value));
    PERFORM quality.need(NEW.within_limits OR quality.filled(NEW.deviation_ref), 'a value outside its limits names its deviation',
      'deviation_needed');
    PERFORM quality.need(NEW.equipment IS NULL OR NEW.asset_id IS NOT NULL OR NOT prod.module_on('engineering'), 'name the equipment used', 'equipment_needed');
    PERFORM quality.need(NEW.asset_id IS NULL OR eng.fit_for_use(NEW.asset_id), 'the equipment is not fit for use', 'equipment_not_fit');
    NEW.performed_at := clock_timestamp();
  ELSIF OLD.status = 'done' AND NEW.status = 'verified' THEN
    PERFORM quality.need(NEW.verified_by = me AND me <> OLD.performed_by, 'a step is verified by someone other than the person who did it',
      'segregation_of_duties');
    PERFORM quality.need(NEW.value IS NOT DISTINCT FROM OLD.value AND NEW.lot_number IS NOT DISTINCT FROM OLD.lot_number
      AND NEW.performed_by = OLD.performed_by AND NEW.asset_id IS NOT DISTINCT FROM OLD.asset_id, 'verification does not change what was recorded', 'record_locked');
    PERFORM quality.need(quality.signed(NEW.signature_id, 'verified', 'prod.batch_step', NEW.id), 'verification needs a signature');
    NEW.verified_at := clock_timestamp();
  ELSE
    RAISE EXCEPTION 'a step cannot go from % to %', OLD.status, NEW.status USING ERRCODE = 'check_violation', HINT = 'record_locked';
  END IF;
  RETURN NEW;
END $$;

-- The step whose turn it is, on a running batch that is not held.
CREATE FUNCTION prod.current_step(p_step uuid, p_batch uuid) RETURNS prod.batch_step
LANGUAGE plpgsql STABLE AS $$
DECLARE s prod.batch_step; b prod.batch;
BEGIN
  SELECT * INTO s FROM prod.batch_step WHERE id = p_step AND batch_id = p_batch;
  SELECT * INTO b FROM prod.batch WHERE id = p_batch;
  PERFORM quality.need(s.id IS NOT NULL AND b.status = 'in_progress', 'steps are recorded while the batch is in progress', 'batch_not_started');
  PERFORM quality.need(b.hold_reason IS NULL, 'the batch is on hold', 'batch_on_hold');
  PERFORM quality.need(s.status = 'pending', 'the step is recorded already', 'record_locked');
  PERFORM quality.need(NOT EXISTS (SELECT 1 FROM prod.batch_step p WHERE p.batch_id = p_batch AND p.seq < s.seq AND p.status = 'pending'), 'steps are done in order', 'step_order');
  RETURN s;
END $$;

CREATE FUNCTION prod.dispensing_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE s prod.batch_step;
BEGIN
  PERFORM quality.need(TG_OP = 'INSERT', 'what was dispensed stays as recorded', 'record_locked');
  s := prod.current_step(NEW.step_id, NEW.batch_id);
  PERFORM quality.need(s.kind = 'material' AND NEW.by_id = core.current_user_id(), 'a lot is dispensed for a dispensing step, by the signed-in person');
  IF NEW.gross IS NOT NULL THEN NEW.quantity := NEW.gross - NEW.tare; END IF;
  PERFORM quality.need(NEW.quantity > 0, 'the gross weight is more than the tare', 'bad_weight');
  PERFORM quality.need(NEW.asset_id IS NULL OR eng.fit_for_use(NEW.asset_id), 'the balance is not fit for use', 'equipment_not_fit');
  NEW.at := clock_timestamp();
  RETURN NEW;
END $$;

CREATE FUNCTION prod.reading_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE s prod.batch_step;
BEGIN
  PERFORM quality.need(TG_OP = 'INSERT', 'a reading stays as recorded', 'record_locked');
  PERFORM 1 FROM prod.batch_step WHERE id = NEW.step_id FOR UPDATE;
  s := prod.current_step(NEW.step_id, NEW.batch_id);
  PERFORM quality.need(s.readings IS NOT NULL AND NEW.by_id = core.current_user_id(), 'readings are taken for an in-process control, by the signed-in person');
  PERFORM quality.need(array_position(NEW.units, NULL) IS NULL, 'enter each unit measured');
  NEW.seq := (SELECT count(*) + 1 FROM prod.ipc_reading WHERE step_id = NEW.step_id);
  NEW.mean := (SELECT avg(u) FROM unnest(NEW.units) u);
  NEW.within_limits := (s.min_value IS NULL OR NEW.mean >= s.min_value) AND (s.max_value IS NULL OR NEW.mean <= s.max_value);
  PERFORM quality.need(NEW.within_limits OR quality.filled(NEW.action, 5), 'a reading outside its limits says what was done', 'action_needed');
  PERFORM quality.need(NEW.asset_id IS NULL OR eng.fit_for_use(NEW.asset_id), 'the instrument is not fit for use', 'equipment_not_fit');
  NEW.at := clock_timestamp();
  RETURN NEW;
END $$;

CREATE FUNCTION prod.correction_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id(); s prod.batch_step; b prod.batch;
BEGIN
  SELECT * INTO s FROM prod.batch_step WHERE id = NEW.step_id AND batch_id = NEW.batch_id;
  SELECT * INTO b FROM prod.batch WHERE id = NEW.batch_id;
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.requested_by = me AND b.status IN ('in_progress', 'completed') AND s.status IN ('done', 'verified'), 'a recorded step of a batch not yet decided can be corrected', 'record_locked');
    PERFORM quality.need(s.kind = 'value' AND s.readings IS NULL, 'only a single recorded value is corrected this way; report a deviation for the rest', 'not_correctable');
    NEW.old_value := s.value; NEW.status := 'requested'; NEW.requested_at := clock_timestamp(); NEW.decided_by := NULL;
    RETURN NEW;
  END IF;
  PERFORM quality.need(OLD.status = 'requested' AND NEW.status IN ('approved', 'refused'), 'a decided correction stays as it is', 'record_locked');
  PERFORM quality.need((NEW.step_id, NEW.old_value, NEW.new_value, NEW.reason, NEW.requested_by) = (OLD.step_id, OLD.old_value, OLD.new_value, OLD.reason, OLD.requested_by), 'the request stays as written', 'record_locked');
  PERFORM quality.need(NEW.decided_by = me AND me <> OLD.requested_by, 'a correction is decided by someone other than the person who asked for it', 'segregation_of_duties');
  PERFORM quality.need(quality.signed(NEW.signature_id, CASE NEW.status WHEN 'approved' THEN 'verified' ELSE 'rejected' END, 'prod.step_correction', NEW.id), 'the decision needs a signature');
  PERFORM quality.need(NEW.status = 'refused' OR b.status IN ('in_progress', 'completed') AND b.reviewed_by IS NULL, 'the batch record is reviewed or decided already', 'record_locked');
  NEW.decided_at := clock_timestamp();
  RETURN NEW;
END $$;
CREATE FUNCTION prod.apply_correction() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  UPDATE prod.batch_step SET value = NEW.new_value WHERE id = NEW.step_id;
  RETURN NULL;
END $$;

CREATE FUNCTION prod.reconciliation_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id(); wanted jsonb;
  free text[] := ARRAY['status', 'verified_by', 'verified_at', 'signature_id', 'updated_at', 'row_version', 'difference', 'difference_pct'];  -- the last two are worked out after this
BEGIN
  PERFORM quality.need(EXISTS (SELECT 1 FROM prod.batch WHERE id = NEW.batch_id AND status = 'in_progress' AND hold_reason IS NULL), 'reconcile while the batch is in progress', 'batch_not_started');
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.recorded_by = me, 'a reconciliation is recorded in the signed-in person''s name');
    SELECT r INTO wanted FROM prod.batch b JOIN prod.mbr m ON m.id = b.mbr_id, jsonb_array_elements(m.reconcile) r WHERE b.id = NEW.batch_id AND lower(r ->> 'item') = lower(btrim(NEW.item));
    NEW.item := coalesce(wanted ->> 'item', btrim(NEW.item)); NEW.limit_pct := (wanted ->> 'limit_pct')::numeric;
    NEW.within_limit := NEW.limit_pct IS NULL OR abs((NEW.issued - NEW.used - NEW.sampled - NEW.returned - NEW.destroyed) * 100 / NEW.issued) <= NEW.limit_pct;
    PERFORM quality.need(NEW.within_limit OR quality.filled(NEW.deviation_ref), 'a difference above its limit names its deviation', 'deviation_needed');
    NEW.status := 'recorded'; NEW.recorded_at := clock_timestamp();
    RETURN NEW;
  END IF;
  PERFORM quality.need(OLD.status <> 'replaced' AND to_jsonb(NEW) - free = to_jsonb(OLD) - free, 'a reconciliation stays as recorded; record it again to replace it', 'record_locked');
  IF OLD.status = 'recorded' AND NEW.status = 'verified' THEN
    PERFORM quality.need(NEW.verified_by = me AND me <> OLD.recorded_by, 'a reconciliation is verified by a second person', 'segregation_of_duties');
    PERFORM quality.need(quality.signed(NEW.signature_id, 'verified', 'prod.reconciliation', NEW.id), 'verification needs a signature');
    NEW.verified_at := clock_timestamp();
  ELSE
    PERFORM quality.need(NEW.status = 'replaced', 'a reconciliation is verified or replaced');
  END IF;
  RETURN NEW;
END $$;

CREATE FUNCTION prod.attachment_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  PERFORM quality.need(TG_OP = 'INSERT', 'an attached file stays with its record', 'record_locked');
  PERFORM quality.need(NEW.added_by = core.current_user_id(), 'a file is attached in the signed-in person''s name');
  PERFORM quality.need(CASE NEW.subject WHEN 'batch' THEN EXISTS (SELECT 1 FROM prod.batch WHERE id = NEW.subject_id AND status NOT IN ('released', 'rejected'))
    WHEN 'sample' THEN EXISTS (SELECT 1 FROM lab.sample WHERE id = NEW.subject_id AND status IN ('testing', 'review'))
    ELSE EXISTS (SELECT 1 FROM lab.reagent WHERE id = NEW.subject_id) END, 'files are attached before the decision on the record', 'record_locked');
  NEW.added_at := clock_timestamp();
  RETURN NEW;
END $$;
CREATE FUNCTION prod.document_link_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.linked_by = core.current_user_id(), 'a document is linked in the signed-in person''s name');
  ELSE
    PERFORM quality.need(OLD.active AND NOT NEW.active AND NEW.document_id = OLD.document_id AND NEW.subject = OLD.subject AND NEW.subject_id IS NOT DISTINCT FROM OLD.subject_id,
      'a link is ended, not changed', 'record_locked');
  END IF;
  RETURN NEW;
END $$;

-- ---- rules: laboratory ----------------------------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION lab.spec_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id();
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.author_id = me, 'a specification is written in the author''s own name');
    NEW.status := 'draft';
    RETURN NEW;
  END IF;
  PERFORM quality.need(OLD.status <> 'retired', 'a retired specification stays as it is', 'record_locked');
  PERFORM quality.need(OLD.status = 'draft' OR (NEW.tests = OLD.tests AND NEW.subject = OLD.subject AND NEW.material_code IS NOT DISTINCT FROM OLD.material_code),
    'an approved specification is changed only by a new version', 'record_locked');
  IF OLD.status = 'draft' AND NEW.status = 'approved' THEN
    PERFORM quality.need(NEW.approved_by = me AND me <> OLD.author_id, 'a specification is approved by someone other than its author',
      'segregation_of_duties');
    PERFORM quality.need(quality.signed(NEW.signature_id, 'approved', 'lab.spec', NEW.id), 'approval needs a signature');
    NEW.approved_at := clock_timestamp();
  ELSIF NEW.status <> OLD.status AND NOT (OLD.status = 'approved' AND NEW.status = 'retired') THEN
    RAISE EXCEPTION 'a specification cannot go from % to %', OLD.status, NEW.status USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END $$;

-- Everything 0017 checked, and: the right material, receipt in the laboratory, corrections settled, retention and disposal.
CREATE OR REPLACE FUNCTION lab.sample_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id(); keep text[] := ARRAY['storage', 'retained_qty', 'keep_until', 'disposed_by', 'disposed_at', 'disposal_note', 'updated_at', 'row_version'];
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.sampled_by = me, 'a sample is registered in the sampler''s own name');
    PERFORM quality.need((SELECT status FROM lab.spec WHERE id = NEW.spec_id) = 'approved', 'test against an approved specification');
    PERFORM quality.need(NEW.source_kind <> 'lot' OR NOT EXISTS (SELECT 1 FROM stock.lot l JOIN stock.material m ON m.id = l.material_id JOIN lab.spec s ON s.id = NEW.spec_id
      WHERE l.number = NEW.source_ref AND s.material_code IS NOT NULL AND s.material_code <> m.code), 'the specification is for another material', 'wrong_specification');
    PERFORM quality.need(NEW.source_kind <> 'batch' OR NOT EXISTS (SELECT 1 FROM prod.batch b WHERE b.number = NEW.source_ref AND b.status IN ('released', 'rejected')),
      'the batch is decided already', 'record_locked');
    NEW.status := 'testing'; NEW.received_by := NULL; NEW.received_at := NULL; NEW.disposed_by := NULL; NEW.disposed_at := NULL;
    RETURN NEW;
  END IF;
  PERFORM quality.need(NEW.number = OLD.number AND NEW.spec_id = OLD.spec_id AND NEW.source_ref = OLD.source_ref AND NEW.source_kind = OLD.source_kind
    AND NEW.sampled_by = OLD.sampled_by AND NEW.sampled_at = OLD.sampled_at, 'the sample and its specification stay the same', 'record_locked');
  PERFORM quality.need(OLD.disposed_at IS NULL, 'a disposed sample stays as it is', 'record_locked');
  IF NEW.disposed_by IS DISTINCT FROM OLD.disposed_by THEN
    PERFORM quality.need(NEW.disposed_by = me AND OLD.status IN ('approved', 'rejected') AND quality.filled(NEW.disposal_note), 'a reviewed sample is disposed of with a note', 'record_locked');
    PERFORM quality.need(coalesce(NEW.keep_until <= current_date, true), 'the sample is kept until its retention date', 'still_retained');
    PERFORM quality.need(NOT EXISTS (SELECT 1 FROM prod.batch b WHERE NEW.source_kind = 'batch' AND b.number = NEW.source_ref AND b.status NOT IN ('released', 'rejected')),
      'the sample is kept until the batch is decided', 'still_retained');
    NEW.disposed_at := clock_timestamp();
  END IF;
  IF OLD.status IN ('approved', 'rejected') THEN
    PERFORM quality.need(to_jsonb(NEW) - keep = to_jsonb(OLD) - keep, 'a reviewed sample stays as it is', 'record_locked');
    RETURN NEW;
  END IF;
  IF NEW.received_by IS DISTINCT FROM OLD.received_by THEN
    PERFORM quality.need(OLD.received_by IS NULL AND NEW.received_by = me AND OLD.status = 'testing', 'a sample is received once, by the signed-in person', 'record_locked');
    NEW.received_at := clock_timestamp();
  END IF;
  IF OLD.status = 'testing' AND NEW.status = 'review' THEN
    PERFORM quality.need(NEW.submitted_by = me, 'a sample is submitted by the signed-in analyst');
    PERFORM quality.need(NOT EXISTS (SELECT 1 FROM jsonb_array_elements(
      (SELECT tests FROM lab.spec WHERE id = NEW.spec_id)) t WHERE NOT EXISTS (SELECT 1 FROM lab.result r
        WHERE r.sample_id = NEW.id AND r.test_key = t ->> 'key' AND r.status = 'valid')),
      'every test of the specification has a valid result', 'results_missing');
    PERFORM quality.need(NOT EXISTS (SELECT 1 FROM lab.oos o WHERE o.sample_id = NEW.id AND o.status <> 'closed'),
      'open OOS investigations are closed first', 'oos_open');
    PERFORM quality.need(NOT EXISTS (SELECT 1 FROM lab.result_correction c WHERE c.sample_id = NEW.id AND c.status = 'requested'), 'every correction is decided first', 'corrections_open');
    NEW.submitted_at := clock_timestamp();
  ELSIF OLD.status = 'review' AND NEW.status = 'testing' THEN
    PERFORM quality.need(quality.filled(NEW.review_note) AND me IS NOT NULL, 'say what the analyst must look at again');
  ELSIF OLD.status = 'review' AND NEW.status IN ('approved', 'rejected') THEN
    PERFORM quality.need(NEW.reviewed_by = me AND NOT EXISTS (SELECT 1 FROM lab.result r WHERE r.sample_id = NEW.id AND r.entered_by = me),
      'results are reviewed by someone who entered none of them', 'segregation_of_duties');
    PERFORM quality.need(NEW.status = 'rejected' OR NOT EXISTS (SELECT 1 FROM lab.result r WHERE r.sample_id = NEW.id
      AND r.status = 'valid' AND NOT r.within_spec), 'a sample with a result out of specification cannot be approved', 'out_of_spec');
    PERFORM quality.need(quality.signed(NEW.signature_id, CASE NEW.status WHEN 'approved' THEN 'reviewed' ELSE 'rejected' END,
      'lab.sample', NEW.id), 'the review needs a signature');
    NEW.reviewed_at := clock_timestamp();
  ELSIF NEW.status <> OLD.status THEN
    RAISE EXCEPTION 'a sample cannot go from % to %', OLD.status, NEW.status USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END $$;

-- Everything 0017 checked, and: receipt, assignment, instrument, method version, replicates, calculations and rounding (each worked
-- out here, not on the screen). A result out of specification is still invalidated only by its OOS investigation.
CREATE OR REPLACE FUNCTION lab.result_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE st jsonb; cfg prod.setting; sa lab.sample; c lab.result_correction; m record; raw numeric; numeric_test boolean;
BEGIN
  IF TG_OP = 'INSERT' THEN
    SELECT * INTO sa FROM lab.sample WHERE id = NEW.sample_id;
    SELECT * INTO cfg FROM prod.setting;
    SELECT x INTO st FROM jsonb_array_elements((SELECT tests FROM lab.spec WHERE id = sa.spec_id)) x WHERE x ->> 'key' = NEW.test_key;
    PERFORM quality.need(st IS NOT NULL, 'the test is in the specification');
    numeric_test := st ? 'min' OR st ? 'max';
    NEW.calculation := NULL; NEW.rsd := NULL; NEW.raw_value := NULL; NEW.within_spec := true;
    IF st ? 'calc' THEN
      NEW.calculation := st ->> 'calc'; NEW.replicates := NULL;
      raw := lab.calculate(NEW.calculation, NEW.inputs);
    ELSE
      NEW.inputs := NULL;
      PERFORM quality.need(NOT st ? 'replicates' OR coalesce(cardinality(NEW.replicates), 0) = (st ->> 'replicates')::int, format('this test needs %s replicates', st ->> 'replicates'), 'replicates_missing');
      IF NEW.replicates IS NOT NULL THEN
        PERFORM quality.need(numeric_test AND array_position(NEW.replicates, NULL) IS NULL, 'enter each replicate as a number', 'replicates_missing');
        SELECT avg(x), CASE WHEN count(*) > 1 AND avg(x) <> 0 THEN round(stddev_samp(x) * 100 / abs(avg(x)), 3) END INTO raw, NEW.rsd FROM unnest(NEW.replicates) x;
        NEW.within_spec := NOT st ? 'max_rsd' OR coalesce(NEW.rsd <= (st ->> 'max_rsd')::numeric, true);
      ELSIF numeric_test THEN
        raw := NEW.value;
      END IF;
    END IF;
    IF numeric_test THEN
      PERFORM quality.need(raw IS NOT NULL, 'this test needs a number');
      NEW.value := CASE WHEN st ? 'decimals' THEN round(raw, (st ->> 'decimals')::int) WHEN raw = NEW.value THEN NEW.value ELSE round(raw, 6) END;
      NEW.raw_value := CASE WHEN raw <> NEW.value OR NEW.calculation IS NOT NULL OR NEW.replicates IS NOT NULL THEN round(raw, 10) END;
      NEW.within_spec := NEW.within_spec AND (NOT st ? 'min' OR NEW.value >= (st ->> 'min')::numeric) AND (NOT st ? 'max' OR NEW.value <= (st ->> 'max')::numeric);
    ELSIF st ? 'expected' THEN
      NEW.within_spec := lower(btrim(coalesce(NEW.text_value, ''))) = lower(btrim(st ->> 'expected'));
    END IF;
    PERFORM quality.need(sa.status = 'testing', 'results are entered while the sample is in testing');
    IF NEW.corrects IS NOT NULL THEN        -- the analyst's corrected entry, approved by a second person
      SELECT * INTO c FROM lab.result_correction WHERE result_id = NEW.corrects AND status = 'approved';
      PERFORM quality.need(c.id IS NOT NULL AND c.decided_by = core.current_user_id() AND c.requested_by = NEW.entered_by
        AND NEW.test_key = (SELECT test_key FROM lab.result WHERE id = NEW.corrects)
        AND coalesce(NEW.replicates = c.new_replicates, NEW.inputs = c.new_inputs, lower(NEW.text_value) = lower(c.new_text), raw = c.new_value), 'a corrected result is the one that was approved', 'record_locked');
    ELSE
      PERFORM quality.need(NEW.entered_by = core.current_user_id(), 'a result is entered by the analyst who obtained it');
      PERFORM quality.need(NOT coalesce(cfg.require_sample_receipt, false) OR sa.received_at IS NOT NULL OR sa.source_kind = 'stability', 'the laboratory receives the sample first', 'not_received');
      PERFORM quality.need(NOT EXISTS (SELECT 1 FROM lab.assignment a WHERE a.sample_id = sa.id AND a.test_key = NEW.test_key AND a.active AND a.assigned_to <> NEW.entered_by),
        'the test is assigned to someone else', 'assigned_elsewhere');
      PERFORM quality.need(NEW.asset_id IS NOT NULL OR NOT prod.module_on('engineering') OR NOT (coalesce((st ->> 'instrument')::boolean, false) OR (numeric_test AND coalesce(cfg.require_result_instrument, false))),
        'name the instrument used', 'instrument_needed');
      PERFORM quality.need(NEW.asset_id IS NULL OR eng.fit_for_use(NEW.asset_id), 'the instrument is not fit for use', 'equipment_not_fit');
      SELECT bool_or(status = 'approved') AS ok, max(number) FILTER (WHERE status = 'approved') AS number INTO m FROM lab.method WHERE code = upper(st ->> 'method');
      PERFORM quality.need(coalesce(m.ok, true), 'the method has no approved version now', 'method_not_approved');
      NEW.method_number := m.number;
    END IF;
    NEW.entered_at := clock_timestamp(); NEW.status := 'valid';
    RETURN NEW;
  END IF;
  PERFORM quality.need(OLD.status = 'valid' AND NEW.status = 'invalidated'
    AND to_jsonb(NEW) - ARRAY['status', 'invalidated_reason', 'updated_at', 'row_version'] = to_jsonb(OLD) - ARRAY['status', 'invalidated_reason', 'updated_at', 'row_version'],
    'a result is never changed; only an OOS investigation can invalidate it', 'record_locked');
  PERFORM quality.need(EXISTS (SELECT 1 FROM lab.oos o WHERE o.result_id = OLD.id AND o.status = 'closed' AND o.outcome = 'invalidated')
    OR (OLD.within_spec AND EXISTS (SELECT 1 FROM lab.result_correction x WHERE x.result_id = OLD.id AND x.status = 'approved')),
    'only a closed OOS investigation with an assignable cause invalidates a result', 'oos_needed');
  PERFORM quality.need(quality.filled(NEW.invalidated_reason), 'record why the result is invalid');
  RETURN NEW;
END $$;

CREATE FUNCTION lab.result_correction_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id(); r lab.result;
BEGIN
  SELECT * INTO r FROM lab.result WHERE id = NEW.result_id AND sample_id = NEW.sample_id;
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(r.id IS NOT NULL AND r.status = 'valid' AND (SELECT status FROM lab.sample WHERE id = NEW.sample_id) = 'testing', 'a valid result is corrected while the sample is in testing', 'record_locked');
    PERFORM quality.need(NEW.requested_by = me AND r.entered_by = me, 'the analyst who entered the result asks for its correction');
    PERFORM quality.need(r.within_spec, 'a result out of specification is settled only by its OOS investigation', 'oos_needed');
    PERFORM quality.need(NOT EXISTS (SELECT 1 FROM lab.oot o WHERE o.result_id = r.id AND o.status <> 'closed'), 'its out-of-trend record is closed first', 'oot_open');
    NEW.status := 'requested'; NEW.requested_at := clock_timestamp(); NEW.decided_by := NULL;
    RETURN NEW;
  END IF;
  PERFORM quality.need(OLD.status = 'requested' AND NEW.status IN ('approved', 'refused'), 'a decided correction stays as it is', 'record_locked');
  PERFORM quality.need(to_jsonb(NEW) - ARRAY['status', 'decided_by', 'decided_at', 'signature_id', 'updated_at', 'row_version'] = to_jsonb(OLD) - ARRAY['status', 'decided_by', 'decided_at', 'signature_id', 'updated_at', 'row_version'],
    'the request stays as written', 'record_locked');
  PERFORM quality.need(NEW.decided_by = me AND me <> OLD.requested_by, 'a correction is decided by someone other than the analyst', 'segregation_of_duties');
  PERFORM quality.need(quality.signed(NEW.signature_id, CASE NEW.status WHEN 'approved' THEN 'reviewed' ELSE 'rejected' END, 'lab.result_correction', NEW.id), 'the decision needs a signature');
  NEW.decided_at := clock_timestamp();
  RETURN NEW;
END $$;

CREATE FUNCTION lab.assignment_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.assigned_by = core.current_user_id(), 'a test is assigned in the signed-in person''s name');
    PERFORM quality.need((SELECT status FROM lab.sample WHERE id = NEW.sample_id) = 'testing', 'tests are assigned while the sample is in testing', 'record_locked');
    PERFORM quality.need(EXISTS (SELECT 1 FROM lab.sample s, jsonb_array_elements((SELECT tests FROM lab.spec WHERE id = s.spec_id)) t WHERE s.id = NEW.sample_id AND t ->> 'key' = NEW.test_key),
      'the test is in the specification');
    NEW.assigned_at := clock_timestamp();
  ELSE
    PERFORM quality.need(OLD.active AND NOT NEW.active AND NEW.assigned_to = OLD.assigned_to AND NEW.test_key = OLD.test_key AND NEW.sample_id = OLD.sample_id, 'an assignment is ended, not changed', 'record_locked');
  END IF;
  RETURN NEW;
END $$;

CREATE FUNCTION lab.reagent_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id();
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.registered_by = me, 'a reagent is registered in the signed-in person''s name');
    PERFORM quality.need(NEW.parent_id IS NULL OR lab.reagent_ok(NEW.parent_id), 'it is prepared from something that is approved and in date', 'reagent_not_ok');
    NEW.status := 'waiting';
    RETURN NEW;
  END IF;
  PERFORM quality.need(OLD.status IN ('waiting', 'approved'), 'a rejected or finished reagent stays as it is', 'record_locked');
  PERFORM quality.need(to_jsonb(NEW) - ARRAY['status', 'opened_on', 'use_by', 'approved_by', 'approved_at', 'signature_id', 'note', 'updated_at', 'row_version']
    = to_jsonb(OLD) - ARRAY['status', 'opened_on', 'use_by', 'approved_by', 'approved_at', 'signature_id', 'note', 'updated_at', 'row_version'], 'what was registered stays as it is; register it again', 'record_locked');
  PERFORM quality.need(OLD.opened_on IS NULL OR NEW.opened_on = OLD.opened_on, 'the day of opening stays as recorded', 'record_locked');
  PERFORM quality.need(NEW.opened_on IS NULL OR NEW.opened_on <= current_date, 'the day of opening is not in the future');
  IF NEW.status = OLD.status THEN
    RETURN NEW;
  ELSIF OLD.status = 'waiting' AND NEW.status IN ('approved', 'rejected') THEN
    PERFORM quality.need(NEW.approved_by = me AND me <> OLD.registered_by, 'it is approved by someone other than the person who registered it', 'segregation_of_duties');
    PERFORM quality.need(quality.signed(NEW.signature_id, NEW.status, 'lab.reagent', NEW.id), 'the decision needs a signature');
    PERFORM quality.need(NEW.status = 'approved' OR quality.filled(NEW.note), 'record why it is rejected');
    PERFORM quality.need(NEW.status = 'rejected' OR NEW.expiry_date >= current_date, 'it has expired already', 'reagent_not_ok');
    NEW.approved_at := clock_timestamp();
  ELSIF NEW.status = 'finished' THEN
    PERFORM quality.need(quality.filled(NEW.note), 'record why it is discarded');
  ELSE
    RAISE EXCEPTION 'a reagent cannot go from % to %', OLD.status, NEW.status USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END $$;
CREATE FUNCTION lab.result_reagent_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  PERFORM quality.need(TG_OP = 'INSERT', 'what was used stays as recorded', 'record_locked');
  PERFORM quality.need(lab.reagent_ok(NEW.reagent_id), 'only an approved reagent or standard within its dates is used', 'reagent_not_ok');
  PERFORM quality.need(EXISTS (SELECT 1 FROM lab.result r JOIN lab.sample s ON s.id = r.sample_id WHERE r.id = NEW.result_id AND r.status = 'valid' AND s.status = 'testing'
    AND r.entered_by = core.current_user_id()), 'what was used is recorded with the result, by its analyst', 'record_locked');
  RETURN NEW;
END $$;

CREATE TRIGGER order_guard BEFORE INSERT OR UPDATE ON prod.production_order FOR EACH ROW EXECUTE FUNCTION prod.order_guard();
CREATE TRIGGER dispensing_guard BEFORE INSERT OR UPDATE ON prod.dispensing FOR EACH ROW EXECUTE FUNCTION prod.dispensing_guard();
CREATE TRIGGER reading_guard BEFORE INSERT OR UPDATE ON prod.ipc_reading FOR EACH ROW EXECUTE FUNCTION prod.reading_guard();
CREATE TRIGGER correction_guard BEFORE INSERT OR UPDATE ON prod.step_correction FOR EACH ROW EXECUTE FUNCTION prod.correction_guard();
CREATE TRIGGER apply_correction AFTER UPDATE ON prod.step_correction FOR EACH ROW WHEN (NEW.status = 'approved' AND OLD.status = 'requested') EXECUTE FUNCTION prod.apply_correction();
CREATE TRIGGER reconciliation_guard BEFORE INSERT OR UPDATE ON prod.reconciliation FOR EACH ROW EXECUTE FUNCTION prod.reconciliation_guard();
CREATE TRIGGER attachment_guard BEFORE INSERT OR UPDATE ON prod.attachment FOR EACH ROW EXECUTE FUNCTION prod.attachment_guard();
CREATE TRIGGER document_link_guard BEFORE INSERT OR UPDATE ON prod.document_link FOR EACH ROW EXECUTE FUNCTION prod.document_link_guard();
CREATE TRIGGER result_correction_guard BEFORE INSERT OR UPDATE ON lab.result_correction FOR EACH ROW EXECUTE FUNCTION lab.result_correction_guard();
CREATE TRIGGER assignment_guard BEFORE INSERT OR UPDATE ON lab.assignment FOR EACH ROW EXECUTE FUNCTION lab.assignment_guard();
CREATE TRIGGER reagent_guard BEFORE INSERT OR UPDATE ON lab.reagent FOR EACH ROW EXECUTE FUNCTION lab.reagent_guard();
CREATE TRIGGER result_reagent_guard BEFORE INSERT OR UPDATE ON lab.result_reagent FOR EACH ROW EXECUTE FUNCTION lab.result_reagent_guard();

DO $$
DECLARE t text; f text;
BEGIN
  FOREACH t IN ARRAY ARRAY['prod.setting', 'prod.production_order', 'prod.dispensing', 'prod.ipc_reading', 'prod.step_correction', 'prod.reconciliation', 'prod.attachment',
                           'prod.document_link', 'lab.assignment', 'lab.result_correction', 'lab.reagent', 'lab.result_reagent'] LOOP
    PERFORM core.enable_tenant_rls(t::regclass);
    EXECUTE format('CREATE TRIGGER audit_capture AFTER INSERT OR UPDATE ON %s FOR EACH ROW EXECUTE FUNCTION audit.capture(%L, %L)',
                   t, 'reason', CASE t WHEN 'prod.setting' THEN 'tenant_id' ELSE 'id' END);
    EXECUTE format('CREATE TRIGGER no_delete BEFORE DELETE ON %s FOR EACH ROW EXECUTE FUNCTION core.forbid_delete()', t);
    EXECUTE format('GRANT SELECT, INSERT, UPDATE ON %s TO ardva_app', t);
    EXECUTE format('GRANT SELECT ON %s TO ardva_reporting', t);
  END LOOP;
  FOREACH t IN ARRAY ARRAY['prod.setting', 'prod.production_order', 'prod.step_correction', 'prod.reconciliation', 'lab.result_correction', 'lab.reagent'] LOOP
    EXECUTE format('CREATE TRIGGER touch BEFORE UPDATE ON %s FOR EACH ROW EXECUTE FUNCTION core.touch_row()', t);
  END LOOP;
  FOR f IN SELECT p.oid::regprocedure::text FROM pg_proc p WHERE p.pronamespace IN ('prod'::regnamespace, 'lab'::regnamespace) AND p.prorettype = 'trigger'::regtype LOOP
    EXECUTE format('REVOKE ALL ON FUNCTION %s FROM PUBLIC', f);
  END LOOP;
END
$$;
REVOKE ALL ON FUNCTION prod.current_step(uuid, uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION prod.current_step(uuid, uuid) TO ardva_app;
GRANT EXECUTE ON FUNCTION prod.module_on(text), lab.reagent_ok(uuid), lab.calculate(text, jsonb) TO ardva_app, ardva_reporting;
