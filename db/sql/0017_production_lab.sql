-- 0017_production_lab.sql
-- Production and QC laboratory, first part.
--   prod: master batch records (approved versions), executed batch records
--         with line clearance checked by two people, steps recorded by the
--         person who did them, critical steps verified by a second person,
--         limits and deviation references, and QA release with a signature.
--   lab:  specifications (approved versions), samples, results checked against
--         the specification, OOS investigations, and the signed result review.
-- Run as ardva_owner.

INSERT INTO platform.permission (code, module_code, description) VALUES
  ('production.read',  'production', 'See batch records, specifications and samples'),
  ('mbr.author',       'production', 'Write master batch records'),
  ('mbr.approve',      'production', 'Approve master batch records and specifications (QA)'),
  ('batch.execute',    'production', 'Start batches and record steps'),
  ('batch.verify',     'production', 'Check line clearance and verify critical steps done by others'),
  ('batch.release',    'production', 'Certify and release or reject batches (QA)'),
  ('spec.author',      'production', 'Write specifications'),
  ('sample.manage',    'production', 'Register samples and submit them for review'),
  ('result.enter',     'production', 'Enter test results'),
  ('result.review',    'production', 'Review and approve or reject sample results'),
  ('oos.investigate',  'production', 'Investigate out-of-specification results'),
  ('oos.approve',      'production', 'Approve the outcome of OOS investigations (QA)');

INSERT INTO platform.role_template (code, name, description, permissions, module_code) VALUES
  ('production_operator', 'Production operator', 'Records batch steps', ARRAY['production.read', 'batch.execute'], 'production'),
  ('production_supervisor', 'Production supervisor', 'Writes master records, checks line clearance and critical steps',
     ARRAY['production.read', 'batch.execute', 'batch.verify', 'mbr.author'], 'production'),
  ('qc_analyst', 'QC analyst', 'Registers samples, enters results, investigates OOS',
     ARRAY['production.read', 'sample.manage', 'result.enter', 'oos.investigate'], 'production'),
  ('qc_reviewer', 'QC reviewer', 'Reviews results and writes specifications', ARRAY['production.read', 'result.review', 'spec.author'], 'production'),
  ('qa_batch_release', 'QA batch release', 'Approves master records, specifications and OOS outcomes; releases batches',
     ARRAY['production.read', 'mbr.approve', 'batch.release', 'oos.approve'], 'production');

CREATE SCHEMA prod AUTHORIZATION ardva_owner;
CREATE SCHEMA lab AUTHORIZATION ardva_owner;

-- ---- master batch records ------------------------------------------------------------------------
CREATE TABLE prod.mbr (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id     uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  code          text NOT NULL CHECK (code ~ '^[A-Z0-9][A-Z0-9-]{1,29}$'),
  version       smallint NOT NULL CHECK (version > 0),
  number        text GENERATED ALWAYS AS (code || ' v' || version) STORED,
  product       text NOT NULL CHECK (length(btrim(product)) >= 2),
  batch_size    numeric(14, 3) NOT NULL CHECK (batch_size > 0),
  unit          text NOT NULL,
  steps         jsonb NOT NULL CHECK (jsonb_typeof(steps) = 'array' AND jsonb_array_length(steps) > 0),
  status        text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'approved', 'retired')),
  author_id     uuid NOT NULL REFERENCES core.app_user (id),
  approved_by   uuid REFERENCES core.app_user (id),
  approved_at   timestamptz,
  signature_id  uuid REFERENCES core.e_signature (id),
  updated_at    timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version   integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, code, version)
);
CREATE UNIQUE INDEX mbr_one_approved ON prod.mbr (tenant_id, code) WHERE status = 'approved';

CREATE TABLE prod.batch (
  id                   uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id            uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  number               text NOT NULL,
  mbr_id               uuid NOT NULL REFERENCES prod.mbr (id),
  planned_qty          numeric(14, 3) NOT NULL CHECK (planned_qty > 0),
  status               text NOT NULL DEFAULT 'planned'
                         CHECK (status IN ('planned', 'in_progress', 'completed', 'released', 'rejected')),
  created_by           uuid NOT NULL REFERENCES core.app_user (id),
  clearance_by         uuid REFERENCES core.app_user (id),
  clearance_at         timestamptz,
  clearance_note       text,
  clearance_verified_by uuid REFERENCES core.app_user (id),
  clearance_signature  uuid REFERENCES core.e_signature (id),
  started_at           timestamptz,
  yield_qty            numeric(14, 3),
  completed_by         uuid REFERENCES core.app_user (id),
  completed_at         timestamptz,
  deviations           text[] NOT NULL DEFAULT '{}',
  release_note         text,
  released_by          uuid REFERENCES core.app_user (id),
  released_at          timestamptz,
  release_signature    uuid REFERENCES core.e_signature (id),
  updated_at           timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version          integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, number)
);

CREATE TABLE prod.batch_step (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id      uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  batch_id       uuid NOT NULL REFERENCES prod.batch (id),
  seq            smallint NOT NULL CHECK (seq > 0),
  instruction    text NOT NULL,
  kind           text NOT NULL CHECK (kind IN ('check', 'value', 'material')),
  unit           text,
  min_value      numeric,
  max_value      numeric,
  material_code  text,
  target_qty     numeric(14, 3),
  critical       boolean NOT NULL DEFAULT false,
  status         text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'done', 'verified')),
  value          numeric,
  lot_number     text,
  confirmed      boolean,
  within_limits  boolean,
  deviation_ref  text,
  comment        text,
  performed_by   uuid REFERENCES core.app_user (id),
  performed_at   timestamptz,
  verified_by    uuid REFERENCES core.app_user (id),
  verified_at    timestamptz,
  signature_id   uuid REFERENCES core.e_signature (id),
  updated_at     timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version    integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, batch_id, seq)
);

CREATE FUNCTION prod.mbr_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id();
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.author_id = me, 'a master record is written in the author''s own name');
    NEW.status := 'draft';
    RETURN NEW;
  END IF;
  PERFORM quality.need(OLD.status <> 'retired', 'a retired master record stays as it is', 'record_locked');
  PERFORM quality.need(OLD.status = 'draft' OR (NEW.steps = OLD.steps AND NEW.batch_size = OLD.batch_size AND NEW.product = OLD.product),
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

CREATE FUNCTION prod.batch_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id();
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.created_by = me, 'a batch is started in the signed-in person''s name');
    PERFORM quality.need((SELECT status FROM prod.mbr WHERE id = NEW.mbr_id) = 'approved', 'a batch is made only from an approved master record',
      'mbr_not_approved');
    NEW.status := 'planned';
    RETURN NEW;
  END IF;
  PERFORM quality.need(OLD.status NOT IN ('released', 'rejected'), 'a released or rejected batch stays as it is', 'record_locked');
  PERFORM quality.need(NEW.number = OLD.number AND NEW.mbr_id = OLD.mbr_id AND NEW.planned_qty = OLD.planned_qty,
    'the batch number, master record and size stay the same', 'record_locked');
  PERFORM quality.need(OLD.clearance_verified_by IS NULL OR (NEW.clearance_by = OLD.clearance_by
    AND NEW.clearance_verified_by = OLD.clearance_verified_by), 'line clearance stays as signed', 'record_locked');
  IF OLD.status = 'planned' AND NEW.status = 'planned' AND NEW.clearance_by IS DISTINCT FROM OLD.clearance_by THEN
    PERFORM quality.need(NEW.clearance_by = me AND quality.filled(NEW.clearance_note), 'line clearance is recorded by the person who checked the line');
    NEW.clearance_at := clock_timestamp();
  ELSIF OLD.status = 'planned' AND NEW.status = 'in_progress' THEN
    PERFORM quality.need(OLD.clearance_by IS NOT NULL AND NEW.clearance_verified_by = me AND me <> OLD.clearance_by
      AND quality.signed(NEW.clearance_signature, 'verified', 'prod.batch', NEW.id),
      'line clearance is verified, with a signature, by a second person before the batch starts', 'segregation_of_duties');
    NEW.started_at := clock_timestamp();
  ELSIF OLD.status = 'in_progress' AND NEW.status = 'completed' THEN
    PERFORM quality.need(NEW.completed_by = me AND NEW.yield_qty IS NOT NULL AND NEW.yield_qty >= 0, 'record the yield');
    PERFORM quality.need(NOT EXISTS (SELECT 1 FROM prod.batch_step s WHERE s.batch_id = NEW.id
      AND (s.status = 'pending' OR (s.critical AND s.status <> 'verified'))),
      'every step is done and every critical step verified', 'steps_open');
    NEW.completed_at := clock_timestamp();
  ELSIF OLD.status = 'completed' AND NEW.status IN ('released', 'rejected') THEN
    PERFORM quality.need(NEW.released_by = me AND me <> OLD.completed_by AND NOT EXISTS (SELECT 1 FROM prod.batch_step s
      WHERE s.batch_id = NEW.id AND me IN (s.performed_by, s.verified_by)),
      'a batch is certified by QA who took no part in making it', 'segregation_of_duties');
    PERFORM quality.need(quality.filled(NEW.release_note, 5), 'record the basis of the decision');
    PERFORM quality.need(quality.signed(NEW.release_signature, CASE NEW.status WHEN 'released' THEN 'released' ELSE 'rejected' END,
      'prod.batch', NEW.id), 'the release decision needs a signature');
    NEW.released_at := clock_timestamp();
  ELSIF NEW.status <> OLD.status THEN
    RAISE EXCEPTION 'a batch cannot go from % to %', OLD.status, NEW.status USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END $$;

-- Steps are done in order, by the person who did them; a value outside its
-- limits names its deviation; a critical step is verified by someone else.
CREATE FUNCTION prod.step_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id(); bstatus text;
BEGIN
  SELECT status INTO bstatus FROM prod.batch WHERE id = NEW.batch_id;
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(bstatus = 'planned', 'steps come from the master record when the batch is created');
    NEW.status := 'pending';
    RETURN NEW;
  END IF;
  PERFORM quality.need(bstatus = 'in_progress', 'steps are recorded while the batch is in progress', 'batch_not_started');
  PERFORM quality.need(NEW.seq = OLD.seq AND NEW.instruction = OLD.instruction AND NEW.kind = OLD.kind
    AND NEW.min_value IS NOT DISTINCT FROM OLD.min_value AND NEW.max_value IS NOT DISTINCT FROM OLD.max_value
    AND NEW.critical = OLD.critical, 'the instruction comes from the master record', 'record_locked');
  IF OLD.status = 'pending' AND NEW.status = 'done' THEN
    PERFORM quality.need(NEW.performed_by = me, 'a step is recorded by the person who did it');
    PERFORM quality.need(NOT EXISTS (SELECT 1 FROM prod.batch_step p WHERE p.batch_id = NEW.batch_id AND p.seq < NEW.seq
      AND p.status = 'pending'), 'steps are done in order', 'step_order');
    PERFORM quality.need(CASE NEW.kind WHEN 'check' THEN NEW.confirmed IS TRUE WHEN 'value' THEN NEW.value IS NOT NULL
      ELSE NEW.value IS NOT NULL AND quality.filled(NEW.lot_number, 1) END, 'record what the step asks for');
    NEW.within_limits := NEW.kind = 'check' OR ((OLD.min_value IS NULL OR NEW.value >= OLD.min_value)
      AND (OLD.max_value IS NULL OR NEW.value <= OLD.max_value));
    PERFORM quality.need(NEW.within_limits OR quality.filled(NEW.deviation_ref), 'a value outside its limits names its deviation',
      'deviation_needed');
    NEW.performed_at := clock_timestamp();
  ELSIF OLD.status = 'done' AND NEW.status = 'verified' THEN
    PERFORM quality.need(NEW.verified_by = me AND me <> OLD.performed_by, 'a step is verified by someone other than the person who did it',
      'segregation_of_duties');
    PERFORM quality.need(NEW.value IS NOT DISTINCT FROM OLD.value AND NEW.lot_number IS NOT DISTINCT FROM OLD.lot_number
      AND NEW.performed_by = OLD.performed_by, 'verification does not change what was recorded', 'record_locked');
    PERFORM quality.need(quality.signed(NEW.signature_id, 'verified', 'prod.batch_step', NEW.id), 'verification needs a signature');
    NEW.verified_at := clock_timestamp();
  ELSE
    RAISE EXCEPTION 'a step cannot go from % to %', OLD.status, NEW.status USING ERRCODE = 'check_violation', HINT = 'record_locked';
  END IF;
  RETURN NEW;
END $$;

-- ---- laboratory ----------------------------------------------------------------------------------------
CREATE TABLE lab.spec (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id     uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  code          text NOT NULL CHECK (code ~ '^[A-Z0-9][A-Z0-9-]{1,29}$'),
  version       smallint NOT NULL CHECK (version > 0),
  number        text GENERATED ALWAYS AS (code || ' v' || version) STORED,
  subject       text NOT NULL CHECK (length(btrim(subject)) >= 2),
  tests         jsonb NOT NULL CHECK (jsonb_typeof(tests) = 'array' AND jsonb_array_length(tests) > 0),
  status        text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'approved', 'retired')),
  author_id     uuid NOT NULL REFERENCES core.app_user (id),
  approved_by   uuid REFERENCES core.app_user (id),
  approved_at   timestamptz,
  signature_id  uuid REFERENCES core.e_signature (id),
  updated_at    timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version   integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, code, version)
);
CREATE UNIQUE INDEX spec_one_approved ON lab.spec (tenant_id, code) WHERE status = 'approved';

CREATE TABLE lab.sample (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id     uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  number        text NOT NULL,
  spec_id       uuid NOT NULL REFERENCES lab.spec (id),
  source_kind   text NOT NULL CHECK (source_kind IN ('lot', 'batch', 'stability', 'other')),
  source_ref    text NOT NULL CHECK (length(btrim(source_ref)) >= 1),
  sampled_by    uuid NOT NULL REFERENCES core.app_user (id),
  sampled_at    timestamptz NOT NULL,
  status        text NOT NULL DEFAULT 'testing' CHECK (status IN ('testing', 'review', 'approved', 'rejected')),
  submitted_by  uuid REFERENCES core.app_user (id),
  reviewed_by   uuid REFERENCES core.app_user (id),
  reviewed_at   timestamptz,
  review_note   text,
  signature_id  uuid REFERENCES core.e_signature (id),
  updated_at    timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version   integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, number)
);
CREATE INDEX sample_by_source ON lab.sample (tenant_id, source_kind, source_ref);

CREATE TABLE lab.result (
  id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id          uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  sample_id          uuid NOT NULL REFERENCES lab.sample (id),
  test_key           text NOT NULL,
  value              numeric,
  text_value         text,
  within_spec        boolean NOT NULL,
  entered_by         uuid NOT NULL REFERENCES core.app_user (id),
  entered_at         timestamptz NOT NULL DEFAULT clock_timestamp(),
  status             text NOT NULL DEFAULT 'valid' CHECK (status IN ('valid', 'invalidated')),
  invalidated_reason text,
  updated_at         timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version        integer NOT NULL DEFAULT 1,
  CHECK (value IS NOT NULL OR text_value IS NOT NULL)
);
CREATE UNIQUE INDEX result_one_valid ON lab.result (sample_id, test_key) WHERE status = 'valid';

CREATE TABLE lab.oos (
  id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id        uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  number           text NOT NULL,
  sample_id        uuid NOT NULL REFERENCES lab.sample (id),
  result_id        uuid NOT NULL UNIQUE REFERENCES lab.result (id),
  status           text NOT NULL DEFAULT 'phase1' CHECK (status IN ('phase1', 'phase2', 'approval', 'closed')),
  opened_at        timestamptz NOT NULL DEFAULT clock_timestamp(),
  investigator_id  uuid REFERENCES core.app_user (id),
  phase1           text,
  assignable_cause boolean,
  phase2           text,
  outcome          text CHECK (outcome IN ('invalidated', 'confirmed')),
  conclusion       text,
  deviation_ref    text,
  approved_by      uuid REFERENCES core.app_user (id),
  approved_at      timestamptz,
  signature_id     uuid REFERENCES core.e_signature (id),
  updated_at       timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version      integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, number),
  CHECK (outcome IS DISTINCT FROM 'invalidated' OR assignable_cause IS TRUE)
);

CREATE FUNCTION lab.spec_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id();
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.author_id = me, 'a specification is written in the author''s own name');
    NEW.status := 'draft';
    RETURN NEW;
  END IF;
  PERFORM quality.need(OLD.status <> 'retired', 'a retired specification stays as it is', 'record_locked');
  PERFORM quality.need(OLD.status = 'draft' OR (NEW.tests = OLD.tests AND NEW.subject = OLD.subject),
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

CREATE FUNCTION lab.sample_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id();
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.sampled_by = me, 'a sample is registered in the sampler''s own name');
    PERFORM quality.need((SELECT status FROM lab.spec WHERE id = NEW.spec_id) = 'approved', 'test against an approved specification');
    NEW.status := 'testing';
    RETURN NEW;
  END IF;
  PERFORM quality.need(OLD.status NOT IN ('approved', 'rejected'), 'a reviewed sample stays as it is', 'record_locked');
  PERFORM quality.need(NEW.number = OLD.number AND NEW.spec_id = OLD.spec_id AND NEW.source_ref = OLD.source_ref,
    'the sample and its specification stay the same', 'record_locked');
  IF OLD.status = 'testing' AND NEW.status = 'review' THEN
    PERFORM quality.need(NEW.submitted_by = me, 'a sample is submitted by the signed-in analyst');
    PERFORM quality.need(NOT EXISTS (SELECT 1 FROM jsonb_array_elements(
      (SELECT tests FROM lab.spec WHERE id = NEW.spec_id)) t WHERE NOT EXISTS (SELECT 1 FROM lab.result r
        WHERE r.sample_id = NEW.id AND r.test_key = t ->> 'key' AND r.status = 'valid')),
      'every test of the specification has a valid result', 'results_missing');
    PERFORM quality.need(NOT EXISTS (SELECT 1 FROM lab.oos o WHERE o.sample_id = NEW.id AND o.status <> 'closed'),
      'open OOS investigations are closed first', 'oos_open');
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

-- Results are written once. Only a closed OOS investigation that found an
-- assignable laboratory error invalidates a result; a result out of
-- specification always opens an investigation (done by the service in the
-- same transaction, checked here when the sample is submitted).
CREATE FUNCTION lab.result_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE st jsonb;
BEGIN
  IF TG_OP = 'INSERT' THEN
    SELECT x INTO st FROM lab.sample s, jsonb_array_elements((SELECT tests FROM lab.spec WHERE id = s.spec_id)) x
     WHERE s.id = NEW.sample_id AND x ->> 'key' = NEW.test_key;
    -- The database, not the screen, decides whether the result meets the specification.
    IF st ? 'min' OR st ? 'max' THEN
      PERFORM quality.need(NEW.value IS NOT NULL, 'this test needs a number');
      NEW.within_spec := (NOT st ? 'min' OR NEW.value >= (st ->> 'min')::numeric) AND (NOT st ? 'max' OR NEW.value <= (st ->> 'max')::numeric);
    ELSIF st ? 'expected' THEN
      NEW.within_spec := lower(btrim(coalesce(NEW.text_value, ''))) = lower(btrim(st ->> 'expected'));
    END IF;
    PERFORM quality.need(NEW.entered_by = core.current_user_id(), 'a result is entered by the analyst who obtained it');
    PERFORM quality.need((SELECT status FROM lab.sample WHERE id = NEW.sample_id) = 'testing', 'results are entered while the sample is in testing');
    PERFORM quality.need(EXISTS (SELECT 1 FROM lab.sample s, jsonb_array_elements((SELECT tests FROM lab.spec WHERE id = s.spec_id)) t
      WHERE s.id = NEW.sample_id AND t ->> 'key' = NEW.test_key), 'the test is in the specification');
    NEW.entered_at := clock_timestamp(); NEW.status := 'valid';
    RETURN NEW;
  END IF;
  PERFORM quality.need(OLD.status = 'valid' AND NEW.status = 'invalidated' AND NEW.value IS NOT DISTINCT FROM OLD.value
    AND NEW.text_value IS NOT DISTINCT FROM OLD.text_value AND NEW.entered_by = OLD.entered_by,
    'a result is never changed; only an OOS investigation can invalidate it', 'record_locked');
  PERFORM quality.need(EXISTS (SELECT 1 FROM lab.oos o WHERE o.result_id = OLD.id AND o.status = 'closed' AND o.outcome = 'invalidated'),
    'only a closed OOS investigation with an assignable cause invalidates a result', 'oos_needed');
  PERFORM quality.need(quality.filled(NEW.invalidated_reason), 'record why the result is invalid');
  RETURN NEW;
END $$;

CREATE FUNCTION lab.oos_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id();
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NOT (SELECT within_spec FROM lab.result WHERE id = NEW.result_id), 'an OOS investigation is for a result out of specification');
    NEW.status := 'phase1';
    RETURN NEW;
  END IF;
  PERFORM quality.need(OLD.status <> 'closed', 'a closed OOS investigation stays as it is', 'record_locked');
  PERFORM quality.need(NEW.result_id = OLD.result_id AND NEW.number = OLD.number, 'the investigated result stays the same', 'record_locked');
  IF NEW.status = OLD.status THEN
    RETURN NEW;
  ELSIF OLD.status = 'phase1' AND NEW.status IN ('phase2', 'approval') THEN
    PERFORM quality.need(NEW.investigator_id = me AND quality.filled(NEW.phase1, 10) AND NEW.assignable_cause IS NOT NULL,
      'phase I records the laboratory investigation and whether an assignable cause was found');
    PERFORM quality.need(NEW.status = 'phase2' OR NEW.assignable_cause, 'without an assignable laboratory cause the investigation goes to phase II');
  ELSIF OLD.status = 'phase2' AND NEW.status = 'approval' THEN
    PERFORM quality.need(NEW.investigator_id = me AND quality.filled(NEW.phase2, 10), 'phase II records the full investigation');
  ELSIF OLD.status = 'approval' AND NEW.status = 'closed' THEN
    PERFORM quality.need(NEW.approved_by = me AND me <> OLD.investigator_id
      AND NOT EXISTS (SELECT 1 FROM lab.result r WHERE r.id = OLD.result_id AND r.entered_by = me),
      'QA approves the outcome, not the investigator or the analyst', 'segregation_of_duties');
    PERFORM quality.need(quality.signed(NEW.signature_id, 'approved', 'lab.oos', NEW.id), 'approval needs a signature');
    NEW.approved_at := clock_timestamp();
  ELSIF OLD.status = 'approval' AND NEW.status = 'phase2' THEN
    PERFORM quality.need(me IS NOT NULL AND me <> OLD.investigator_id, 'the approver returns the investigation');
  ELSE
    RAISE EXCEPTION 'an OOS investigation cannot go from % to %', OLD.status, NEW.status USING ERRCODE = 'check_violation';
  END IF;
  IF NEW.status = 'approval' THEN
    PERFORM quality.need(NEW.outcome IS NOT NULL AND quality.filled(NEW.conclusion, 5), 'record the outcome and conclusion');
    PERFORM quality.need(NEW.outcome = 'invalidated' OR quality.filled(NEW.deviation_ref), 'a confirmed OOS names its deviation',
      'deviation_needed');
  END IF;
  RETURN NEW;
END $$;

CREATE TRIGGER mbr_guard BEFORE INSERT OR UPDATE ON prod.mbr FOR EACH ROW EXECUTE FUNCTION prod.mbr_guard();
CREATE TRIGGER batch_guard BEFORE INSERT OR UPDATE ON prod.batch FOR EACH ROW EXECUTE FUNCTION prod.batch_guard();
CREATE TRIGGER step_guard BEFORE INSERT OR UPDATE ON prod.batch_step FOR EACH ROW EXECUTE FUNCTION prod.step_guard();
CREATE TRIGGER spec_guard BEFORE INSERT OR UPDATE ON lab.spec FOR EACH ROW EXECUTE FUNCTION lab.spec_guard();
CREATE TRIGGER sample_guard BEFORE INSERT OR UPDATE ON lab.sample FOR EACH ROW EXECUTE FUNCTION lab.sample_guard();
CREATE TRIGGER result_guard BEFORE INSERT OR UPDATE ON lab.result FOR EACH ROW EXECUTE FUNCTION lab.result_guard();
CREATE TRIGGER oos_guard BEFORE INSERT OR UPDATE ON lab.oos FOR EACH ROW EXECUTE FUNCTION lab.oos_guard();

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['prod.mbr', 'prod.batch', 'prod.batch_step', 'lab.spec', 'lab.sample', 'lab.result', 'lab.oos'] LOOP
    PERFORM core.enable_tenant_rls(t::regclass);
    EXECUTE format('CREATE TRIGGER touch BEFORE UPDATE ON %s FOR EACH ROW EXECUTE FUNCTION core.touch_row()', t);
    EXECUTE format('CREATE TRIGGER audit_capture AFTER INSERT OR UPDATE ON %s '
                   'FOR EACH ROW EXECUTE FUNCTION audit.capture(%L, %L)', t, 'reason', 'id');
    EXECUTE format('CREATE TRIGGER no_delete BEFORE DELETE ON %s FOR EACH ROW EXECUTE FUNCTION core.forbid_delete()', t);
  END LOOP;
END
$$;

REVOKE ALL ON FUNCTION prod.mbr_guard(), prod.batch_guard(), prod.step_guard(), lab.spec_guard(), lab.sample_guard(),
  lab.result_guard(), lab.oos_guard() FROM PUBLIC;
GRANT USAGE ON SCHEMA prod, lab TO ardva_app, ardva_reporting;
GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA prod TO ardva_app;
GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA lab TO ardva_app;
GRANT SELECT ON ALL TABLES IN SCHEMA prod, lab TO ardva_reporting;
