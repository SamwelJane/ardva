-- 0019_engineering.sql
-- Facility and engineering, first part (schema eng).
--   asset          equipment, instruments, utilities, rooms and computer systems; GMP-critical or not;
--                  calibration interval; whether it is fit for use is worked out by eng.fit_for_use()
--   calibration    points with nominal, as-found, as-left and tolerance; the database decides pass or
--                  out of tolerance; out of tolerance names the deviation that assesses the impact;
--                  reviewed with a signature by someone other than the technician
--   qualification  DQ, IQ, OQ, PQ and requalification with protocol and report; approved by QA with a
--                  signature, not by the author; PQ and requalification say how long they are valid
--   pm_plan        preventive maintenance tasks per asset with an interval; the next due date moves on
--                  when the work order is verified
--   work_order     preventive, breakdown, corrective and modification work: open -> in progress -> done
--                  -> verified (signed for GMP-critical assets, not by the technician) or cancelled;
--                  a modification names its change control; a breakdown records when it failed
-- Run as ardva_owner.

INSERT INTO platform.permission (code, module_code, description) VALUES
  ('eng.read',              'engineering', 'See assets, calibration, qualification and maintenance'),
  ('asset.manage',          'engineering', 'Register and change assets and their maintenance plans'),
  ('calibration.perform',   'engineering', 'Record calibrations'),
  ('calibration.review',    'engineering', 'Review and approve calibrations done by others'),
  ('qualification.manage',  'engineering', 'Write qualification records'),
  ('qualification.approve', 'engineering', 'Approve qualification records (QA)'),
  ('maintenance.request',   'engineering', 'Report breakdowns and request work'),
  ('maintenance.perform',   'engineering', 'Carry out and record maintenance work'),
  ('maintenance.verify',    'engineering', 'Verify maintenance work done by others and return assets to service');

INSERT INTO platform.role_template (code, name, description, permissions, module_code) VALUES
  ('maintenance_technician', 'Maintenance technician', 'Carries out maintenance and calibration',
     ARRAY['eng.read', 'maintenance.request', 'maintenance.perform', 'calibration.perform'], 'engineering'),
  ('engineering_planner', 'Engineering planner', 'Keeps the asset register and the maintenance plans',
     ARRAY['eng.read', 'asset.manage', 'maintenance.request'], 'engineering'),
  ('engineering_supervisor', 'Engineering supervisor', 'Verifies maintenance and reviews calibrations',
     ARRAY['eng.read', 'maintenance.request', 'maintenance.verify', 'calibration.review'], 'engineering'),
  ('validation_engineer', 'Validation engineer', 'Writes qualification records', ARRAY['eng.read', 'qualification.manage'], 'engineering'),
  ('qa_engineering', 'QA engineering approver', 'Approves qualification and reviews calibrations',
     ARRAY['eng.read', 'qualification.approve', 'calibration.review'], 'engineering'),
  ('equipment_user', 'Equipment user', 'Reports breakdowns', ARRAY['eng.read', 'maintenance.request'], 'engineering');

CREATE SCHEMA eng AUTHORIZATION ardva_owner;

CREATE TABLE eng.asset (
  id                    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id             uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  number                text NOT NULL CHECK (number ~ '^[A-Z0-9][A-Z0-9-]{1,29}$'),
  name                  text NOT NULL CHECK (length(btrim(name)) >= 2),
  kind                  text NOT NULL CHECK (kind IN ('equipment', 'instrument', 'utility', 'room', 'computer_system')),
  location              text NOT NULL CHECK (length(btrim(location)) >= 1),
  department_id         uuid REFERENCES core.department (id),
  manufacturer          text,
  model                 text,
  serial_no             text,
  gmp_critical          boolean NOT NULL,
  calibration_days      integer CHECK (calibration_days BETWEEN 7 AND 1830),
  status                text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'out_of_service', 'retired')),
  status_reason         text,
  created_by            uuid NOT NULL REFERENCES core.app_user (id),
  updated_at            timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version           integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, number)
);

CREATE TABLE eng.calibration (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id      uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  number         text NOT NULL,
  asset_id       uuid NOT NULL REFERENCES eng.asset (id),
  points         jsonb NOT NULL CHECK (jsonb_typeof(points) = 'array' AND jsonb_array_length(points) BETWEEN 1 AND 50),
  standard_ref   text NOT NULL CHECK (length(btrim(standard_ref)) >= 3),
  performed_by   uuid NOT NULL REFERENCES core.app_user (id),
  performed_on   date NOT NULL,
  result         text NOT NULL CHECK (result IN ('pass', 'out_of_tolerance')),
  as_left_ok     boolean NOT NULL,
  deviation_ref  text,
  status         text NOT NULL DEFAULT 'recorded' CHECK (status IN ('recorded', 'approved', 'rejected')),
  reviewed_by    uuid REFERENCES core.app_user (id),
  reviewed_at    timestamptz,
  review_note    text,
  signature_id   uuid REFERENCES core.e_signature (id),
  updated_at     timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version    integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, number)
);

CREATE TABLE eng.qualification (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id     uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  number        text NOT NULL,
  asset_id      uuid NOT NULL REFERENCES eng.asset (id),
  stage         text NOT NULL CHECK (stage IN ('dq', 'iq', 'oq', 'pq', 'requalification')),
  protocol_ref  text NOT NULL CHECK (length(btrim(protocol_ref)) >= 3),
  report_ref    text NOT NULL CHECK (length(btrim(report_ref)) >= 3),
  executed_on   date NOT NULL,
  outcome       text NOT NULL CHECK (outcome IN ('pass', 'pass_with_deviations', 'fail')),
  deviations    text[] NOT NULL DEFAULT '{}',
  valid_until   date,
  summary       text NOT NULL CHECK (length(btrim(summary)) >= 10),
  status        text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'approved', 'rejected')),
  author_id     uuid NOT NULL REFERENCES core.app_user (id),
  approved_by   uuid REFERENCES core.app_user (id),
  approved_at   timestamptz,
  approval_note text,
  signature_id  uuid REFERENCES core.e_signature (id),
  updated_at    timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version   integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, number),
  CHECK ((stage IN ('pq', 'requalification')) = (valid_until IS NOT NULL)),
  CHECK (outcome <> 'pass_with_deviations' OR cardinality(deviations) > 0)
);

CREATE TABLE eng.pm_plan (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id     uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  asset_id      uuid NOT NULL REFERENCES eng.asset (id),
  task          text NOT NULL CHECK (length(btrim(task)) >= 5),
  interval_days integer NOT NULL CHECK (interval_days BETWEEN 1 AND 1830),
  next_due      date NOT NULL,
  active        boolean NOT NULL DEFAULT true,
  created_by    uuid NOT NULL REFERENCES core.app_user (id),
  updated_at    timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version   integer NOT NULL DEFAULT 1
);

CREATE TABLE eng.work_order (
  id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id       uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  number          text NOT NULL,
  asset_id        uuid NOT NULL REFERENCES eng.asset (id),
  kind            text NOT NULL CHECK (kind IN ('preventive', 'breakdown', 'corrective', 'modification')),
  pm_plan_id      uuid REFERENCES eng.pm_plan (id),
  description     text NOT NULL CHECK (length(btrim(description)) >= 5),
  priority        text NOT NULL CHECK (priority IN ('low', 'normal', 'high', 'urgent')),
  failed_at       timestamptz,
  change_ref      text,
  requested_by    uuid NOT NULL REFERENCES core.app_user (id),
  requested_at    timestamptz NOT NULL DEFAULT clock_timestamp(),
  status          text NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'in_progress', 'done', 'verified', 'cancelled')),
  assigned_to     uuid REFERENCES core.app_user (id),
  started_at      timestamptz,
  performed_by    uuid REFERENCES core.app_user (id),
  completed_at    timestamptz,
  work_done       text,
  parts_used      text,
  failure_cause   text,
  gmp_impact      boolean,
  verified_by     uuid REFERENCES core.app_user (id),
  verified_at     timestamptz,
  verify_note     text,
  signature_id    uuid REFERENCES core.e_signature (id),
  cancel_reason   text,
  updated_at      timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version     integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, number),
  CHECK ((kind = 'preventive') = (pm_plan_id IS NOT NULL)),
  CHECK (kind <> 'breakdown' OR failed_at IS NOT NULL),
  CHECK (kind <> 'modification' OR change_ref IS NOT NULL)
);
CREATE INDEX work_order_asset ON eng.work_order (asset_id, kind, status);

-- ---- what follows from the records ---------------------------------------------------------------
CREATE FUNCTION eng.calibration_due(a uuid) RETURNS date
LANGUAGE sql STABLE AS $$
  SELECT CASE WHEN x.calibration_days IS NULL THEN NULL
              -- approval needs the instrument within tolerance as left, so the last approved calibration counts
              ELSE (SELECT max(c.performed_on) FROM eng.calibration c WHERE c.asset_id = a AND c.status = 'approved') + x.calibration_days END
    FROM eng.asset x WHERE x.id = a
$$;

CREATE FUNCTION eng.qualified_until(a uuid) RETURNS date
LANGUAGE sql STABLE AS $$
  SELECT CASE WHEN NOT EXISTS (SELECT 1 FROM eng.qualification q WHERE q.asset_id = a AND q.stage = 'iq' AND q.status = 'approved' AND q.outcome <> 'fail')
                OR NOT EXISTS (SELECT 1 FROM eng.qualification q WHERE q.asset_id = a AND q.stage = 'oq' AND q.status = 'approved' AND q.outcome <> 'fail')
              THEN NULL
              ELSE (SELECT q.valid_until FROM eng.qualification q WHERE q.asset_id = a AND q.stage IN ('pq', 'requalification')
                      AND q.status = 'approved' ORDER BY q.executed_on DESC, q.approved_at DESC LIMIT 1) END
$$;

-- The latest PQ or requalification decides: a failed one leaves the asset unqualified until a new one passes.
CREATE FUNCTION eng.qualification_state(a uuid) RETURNS text
LANGUAGE sql STABLE AS $$
  WITH last AS (SELECT q.outcome, q.valid_until FROM eng.qualification q WHERE q.asset_id = a AND q.stage IN ('pq', 'requalification')
                  AND q.status = 'approved' ORDER BY q.executed_on DESC, q.approved_at DESC LIMIT 1)
  SELECT CASE WHEN NOT (SELECT gmp_critical FROM eng.asset WHERE id = a) THEN 'not_required'
              WHEN eng.qualified_until(a) IS NULL OR (SELECT outcome FROM last) = 'fail' THEN 'not_qualified'
              WHEN (SELECT valid_until FROM last) < current_date THEN 'expired'
              WHEN (SELECT valid_until FROM last) < current_date + 60 THEN 'due_soon'
              ELSE 'qualified' END
$$;

CREATE FUNCTION eng.fit_for_use(a uuid) RETURNS boolean
LANGUAGE sql STABLE AS $$
  SELECT x.status = 'active'
     AND (x.calibration_days IS NULL OR coalesce(eng.calibration_due(a) >= current_date, false))
     AND eng.qualification_state(a) IN ('not_required', 'qualified', 'due_soon')
     AND NOT EXISTS (SELECT 1 FROM eng.work_order w WHERE w.asset_id = a AND w.kind = 'breakdown' AND w.status IN ('open', 'in_progress', 'done'))
    FROM eng.asset x WHERE x.id = a
$$;

-- ---- guards ------------------------------------------------------------------------------------------
CREATE FUNCTION eng.asset_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.created_by = core.current_user_id(), 'an asset is registered in the signed-in person''s name');
    NEW.status := 'active';
    RETURN NEW;
  END IF;
  PERFORM quality.need(OLD.status <> 'retired', 'a retired asset stays as it is', 'record_locked');
  PERFORM quality.need(NEW.number = OLD.number AND NEW.created_by = OLD.created_by, 'the asset number stays the same', 'record_locked');
  PERFORM quality.need(NEW.gmp_critical = OLD.gmp_critical OR NOT EXISTS (SELECT 1 FROM eng.qualification q WHERE q.asset_id = NEW.id),
    'whether an asset is GMP-critical is changed only through change control before qualification', 'record_locked');
  IF NEW.status <> OLD.status THEN
    PERFORM quality.need(quality.filled(NEW.status_reason, 5), 'record why the asset''s status changes');
  END IF;
  RETURN NEW;
END $$;

CREATE FUNCTION eng.calibration_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id();
DECLARE p jsonb;
DECLARE found_ok boolean := true;
DECLARE left_ok boolean := true;
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.performed_by = me, 'a calibration is recorded by the technician who did it');
    PERFORM quality.need(NEW.performed_on <= current_date, 'a calibration is recorded after it is done');
    PERFORM quality.need((SELECT calibration_days IS NOT NULL AND status <> 'retired' FROM eng.asset WHERE id = NEW.asset_id),
      'the asset is calibrated and in use');
    FOR p IN SELECT * FROM jsonb_array_elements(NEW.points) LOOP
      PERFORM quality.need(jsonb_typeof(p -> 'nominal') = 'number' AND jsonb_typeof(p -> 'as_found') = 'number'
        AND jsonb_typeof(p -> 'tolerance') = 'number' AND (p ->> 'tolerance')::numeric > 0
        AND (p -> 'as_left' IS NULL OR jsonb_typeof(p -> 'as_left') IN ('number', 'null')),
        'each point gives the nominal value, the as-found reading and a positive tolerance');
      found_ok := found_ok AND abs((p ->> 'as_found')::numeric - (p ->> 'nominal')::numeric) <= (p ->> 'tolerance')::numeric;
      left_ok := left_ok AND abs(coalesce((p ->> 'as_left')::numeric, (p ->> 'as_found')::numeric) - (p ->> 'nominal')::numeric)
                             <= (p ->> 'tolerance')::numeric;
    END LOOP;
    NEW.result := CASE WHEN found_ok THEN 'pass' ELSE 'out_of_tolerance' END;
    NEW.as_left_ok := left_ok;
    PERFORM quality.need(found_ok OR quality.filled(NEW.deviation_ref), 'an out-of-tolerance calibration names the deviation that assesses its impact',
      'deviation_needed');
    NEW.status := 'recorded';
    RETURN NEW;
  END IF;
  PERFORM quality.need(OLD.status = 'recorded', 'a reviewed calibration stays as it is', 'record_locked');
  PERFORM quality.need(NEW.points = OLD.points AND NEW.result = OLD.result AND NEW.performed_by = OLD.performed_by
    AND NEW.performed_on = OLD.performed_on AND NEW.standard_ref = OLD.standard_ref, 'the readings stay as recorded', 'record_locked');
  IF NEW.status IN ('approved', 'rejected') THEN
    PERFORM quality.need(NEW.reviewed_by = me AND me <> OLD.performed_by, 'a calibration is reviewed by someone other than the technician',
      'segregation_of_duties');
    PERFORM quality.need(quality.signed(NEW.signature_id, CASE NEW.status WHEN 'approved' THEN 'approved' ELSE 'rejected' END,
      'eng.calibration', NEW.id), 'the review needs a signature');
    PERFORM quality.need(NEW.status = 'rejected' OR OLD.as_left_ok, 'an instrument still out of tolerance after adjustment is not approved for use',
      'as_left_out');
    PERFORM quality.need(NEW.status = 'approved' OR quality.filled(NEW.review_note, 5), 'record why the calibration is rejected');
    NEW.reviewed_at := clock_timestamp();
  END IF;
  RETURN NEW;
END $$;

CREATE FUNCTION eng.qualification_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id();
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.author_id = me, 'a qualification record is written in the author''s own name');
    PERFORM quality.need((SELECT gmp_critical AND status <> 'retired' FROM eng.asset WHERE id = NEW.asset_id),
      'qualification is for GMP-critical assets in use');
    PERFORM quality.need(NEW.executed_on <= current_date, 'a qualification is recorded after it is executed');
    PERFORM quality.need(NEW.valid_until IS NULL OR NEW.valid_until > NEW.executed_on, 'it is valid after it was executed');
    PERFORM quality.need(NEW.stage NOT IN ('oq', 'pq') OR EXISTS (SELECT 1 FROM eng.qualification q WHERE q.asset_id = NEW.asset_id
      AND q.status = 'approved' AND q.outcome <> 'fail' AND q.stage = CASE NEW.stage WHEN 'oq' THEN 'iq' ELSE 'oq' END),
      'each stage follows an approved earlier stage (IQ before OQ, OQ before PQ)', 'stage_order');
    NEW.status := 'draft';
    RETURN NEW;
  END IF;
  PERFORM quality.need(OLD.status = 'draft', 'an approved qualification record stays as it is', 'record_locked');
  IF NEW.status IN ('approved', 'rejected') THEN
    PERFORM quality.need(NEW.approved_by = me AND me <> OLD.author_id, 'QA approves the record, not its author', 'segregation_of_duties');
    PERFORM quality.need(quality.signed(NEW.signature_id, CASE NEW.status WHEN 'approved' THEN 'approved' ELSE 'rejected' END,
      'eng.qualification', NEW.id), 'the decision needs a signature');
    PERFORM quality.need(NEW.status = 'approved' OR quality.filled(NEW.approval_note, 5), 'record why it is rejected');
    NEW.approved_at := clock_timestamp();
  END IF;
  RETURN NEW;
END $$;

CREATE FUNCTION eng.work_order_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id();
DECLARE critical boolean;
BEGIN
  SELECT gmp_critical INTO critical FROM eng.asset WHERE id = NEW.asset_id;
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.requested_by = me, 'work is requested in the signed-in person''s name');
    PERFORM quality.need(NEW.failed_at IS NULL OR NEW.failed_at <= clock_timestamp(), 'the failure has happened');
    PERFORM quality.need(NEW.pm_plan_id IS NULL OR (SELECT asset_id = NEW.asset_id AND active FROM eng.pm_plan WHERE id = NEW.pm_plan_id),
      'the maintenance plan is the asset''s and in use');
    NEW.status := 'open';
    RETURN NEW;
  END IF;
  PERFORM quality.need(OLD.status NOT IN ('verified', 'cancelled'), 'finished work stays as it is', 'record_locked');
  PERFORM quality.need(NEW.asset_id = OLD.asset_id AND NEW.kind = OLD.kind AND NEW.description = OLD.description
    AND NEW.failed_at IS NOT DISTINCT FROM OLD.failed_at AND NEW.requested_by = OLD.requested_by, 'the request stays as made', 'record_locked');
  IF NEW.status = OLD.status THEN
    RETURN NEW;
  ELSIF OLD.status = 'open' AND NEW.status = 'in_progress' THEN
    NEW.started_at := clock_timestamp();
  ELSIF OLD.status = 'in_progress' AND NEW.status = 'done' THEN
    PERFORM quality.need(NEW.performed_by = me AND quality.filled(NEW.work_done, 10) AND NEW.gmp_impact IS NOT NULL,
      'record the work done and whether it affects GMP');
    PERFORM quality.need(OLD.kind <> 'breakdown' OR quality.filled(NEW.failure_cause, 3), 'record the cause of the breakdown');
    NEW.completed_at := clock_timestamp();
  ELSIF OLD.status = 'done' AND NEW.status = 'verified' THEN
    PERFORM quality.need(NEW.verified_by = me AND me <> OLD.performed_by, 'the work is verified by someone other than who did it',
      'segregation_of_duties');
    PERFORM quality.need(NOT critical OR quality.signed(NEW.signature_id, 'verified', 'eng.work_order', NEW.id),
      'returning a GMP-critical asset to service needs a signature');
    NEW.verified_at := clock_timestamp();
  ELSIF OLD.status = 'done' AND NEW.status = 'in_progress' THEN
    PERFORM quality.need(me <> OLD.performed_by AND quality.filled(NEW.verify_note, 5), 'the verifier returns the work with a reason');
    NEW.completed_at := NULL;
  ELSIF NEW.status = 'cancelled' THEN
    PERFORM quality.need(OLD.status IN ('open', 'in_progress') AND quality.filled(NEW.cancel_reason, 5), 'record why the work is cancelled');
    PERFORM quality.need(OLD.kind <> 'preventive', 'planned maintenance is done or rescheduled, not cancelled', 'pm_not_cancelled');
  ELSE
    RAISE EXCEPTION 'a work order cannot go from % to %', OLD.status, NEW.status USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END $$;

-- Verified preventive work moves its plan on from the day the work was done.
CREATE FUNCTION eng.work_order_after() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.status = 'verified' AND OLD.status <> 'verified' AND NEW.pm_plan_id IS NOT NULL THEN
    UPDATE eng.pm_plan SET next_due = (NEW.completed_at AT TIME ZONE 'UTC')::date + interval_days WHERE id = NEW.pm_plan_id;
  END IF;
  RETURN NULL;
END $$;

CREATE FUNCTION eng.pm_plan_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.created_by = core.current_user_id(), 'a plan is made in the signed-in person''s name');
  ELSE
    PERFORM quality.need(NEW.asset_id = OLD.asset_id, 'a plan stays with its asset', 'record_locked');
  END IF;
  RETURN NEW;
END $$;

CREATE TRIGGER asset_guard BEFORE INSERT OR UPDATE ON eng.asset FOR EACH ROW EXECUTE FUNCTION eng.asset_guard();
CREATE TRIGGER calibration_guard BEFORE INSERT OR UPDATE ON eng.calibration FOR EACH ROW EXECUTE FUNCTION eng.calibration_guard();
CREATE TRIGGER qualification_guard BEFORE INSERT OR UPDATE ON eng.qualification FOR EACH ROW EXECUTE FUNCTION eng.qualification_guard();
CREATE TRIGGER pm_plan_guard BEFORE INSERT OR UPDATE ON eng.pm_plan FOR EACH ROW EXECUTE FUNCTION eng.pm_plan_guard();
CREATE TRIGGER work_order_guard BEFORE INSERT OR UPDATE ON eng.work_order FOR EACH ROW EXECUTE FUNCTION eng.work_order_guard();
CREATE TRIGGER work_order_after AFTER UPDATE ON eng.work_order FOR EACH ROW EXECUTE FUNCTION eng.work_order_after();

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['eng.asset', 'eng.calibration', 'eng.qualification', 'eng.pm_plan', 'eng.work_order'] LOOP
    PERFORM core.enable_tenant_rls(t::regclass);
    EXECUTE format('CREATE TRIGGER touch BEFORE UPDATE ON %s FOR EACH ROW EXECUTE FUNCTION core.touch_row()', t);
    EXECUTE format('CREATE TRIGGER audit_capture AFTER INSERT OR UPDATE ON %s '
                   'FOR EACH ROW EXECUTE FUNCTION audit.capture(%L, %L)', t, 'reason', 'id');
    EXECUTE format('CREATE TRIGGER no_delete BEFORE DELETE ON %s FOR EACH ROW EXECUTE FUNCTION core.forbid_delete()', t);
  END LOOP;
END
$$;

REVOKE ALL ON FUNCTION eng.asset_guard(), eng.calibration_guard(), eng.qualification_guard(), eng.pm_plan_guard(),
  eng.work_order_guard(), eng.work_order_after() FROM PUBLIC;
GRANT USAGE ON SCHEMA eng TO ardva_app, ardva_reporting;
GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA eng TO ardva_app;
GRANT SELECT ON ALL TABLES IN SCHEMA eng TO ardva_reporting;
GRANT EXECUTE ON FUNCTION eng.calibration_due(uuid), eng.qualified_until(uuid), eng.qualification_state(uuid), eng.fit_for_use(uuid)
  TO ardva_app, ardva_reporting;
