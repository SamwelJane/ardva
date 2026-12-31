-- 0020_facility.sql
-- Facility and engineering, second part (schema eng).
--   monitoring_point   environmental monitoring (viable and non-viable particles, temperature, humidity,
--                      pressure differentials by grade) and utilities (purified water, WFI, compressed air,
--                      HVAC) with alert and action limits and a sampling frequency
--   monitoring_result  one reading; the database decides within, alert or action; a reading is never
--                      changed; an alert or action reading is an excursion, assessed by QC and closed by QA
--                      with a signature, never by the assessor; an action excursion names its deviation
--   cleaning           cleaning of equipment and rooms to an SOP, checked by a second person; the clean
--                      hold time runs from the check
--   pest_station / pest_check   stations and their checks; high activity records the action taken
--   waste              waste stored -> handed to the contractor (hazardous waste with its consignment
--                      note) -> destruction or disposal certificate received
-- Run as ardva_owner.

INSERT INTO platform.permission (code, module_code, description) VALUES
  ('em.manage',       'engineering', 'Set up monitoring points and their limits'),
  ('em.record',       'engineering', 'Record monitoring readings and pest control checks'),
  ('em.assess',       'engineering', 'Assess excursions of monitoring readings (QC)'),
  ('em.close',        'engineering', 'Close assessed excursions (QA)'),
  ('cleaning.record', 'engineering', 'Record cleaning'),
  ('cleaning.verify', 'engineering', 'Check cleaning done by others'),
  ('waste.manage',    'engineering', 'Record waste, its hand-over and certificates');

INSERT INTO platform.role_template (code, name, description, permissions, module_code) VALUES
  ('em_sampler', 'Monitoring sampler', 'Takes environmental and utility readings and pest control checks',
     ARRAY['eng.read', 'em.record'], 'engineering'),
  ('em_reviewer', 'Monitoring reviewer', 'Sets up monitoring points and assesses excursions (QC microbiology)',
     ARRAY['eng.read', 'em.manage', 'em.assess'], 'engineering'),
  ('cleaning_operator', 'Cleaning operator', 'Cleans equipment and rooms to the SOP', ARRAY['eng.read', 'cleaning.record'], 'engineering');
UPDATE platform.role_template SET permissions = permissions || ARRAY['em.close'] WHERE code = 'qa_engineering';
UPDATE platform.role_template SET permissions = permissions || ARRAY['cleaning.verify'] WHERE code = 'engineering_supervisor';
UPDATE platform.role_template SET permissions = permissions || ARRAY['waste.manage'] WHERE code = 'engineering_planner';

CREATE TABLE eng.monitoring_point (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id      uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  code           text NOT NULL CHECK (code ~ '^[A-Z0-9][A-Z0-9-]{1,29}$'),
  name           text NOT NULL CHECK (length(btrim(name)) >= 3),
  area           text NOT NULL,
  grade          text NOT NULL CHECK (grade IN ('A', 'B', 'C', 'D', 'CNC', 'utility')),
  kind           text NOT NULL CHECK (kind IN ('viable', 'non_viable', 'temperature', 'humidity', 'pressure', 'conductivity', 'toc',
                                               'water_micro', 'endotoxin', 'air_quality', 'other')),
  unit           text NOT NULL,
  direction      text NOT NULL CHECK (direction IN ('upper', 'lower', 'both')),
  alert_low      numeric, alert_high numeric, action_low numeric, action_high numeric,
  frequency_days integer NOT NULL CHECK (frequency_days BETWEEN 1 AND 366),
  asset_id       uuid REFERENCES eng.asset (id),
  active         boolean NOT NULL DEFAULT true,
  created_by     uuid NOT NULL REFERENCES core.app_user (id),
  updated_at     timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version    integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, code),
  CHECK ((direction IN ('upper', 'both')) = (action_high IS NOT NULL)),
  CHECK ((direction IN ('lower', 'both')) = (action_low IS NOT NULL)),
  CHECK (alert_high IS NULL OR action_high IS NULL OR alert_high <= action_high),
  CHECK (alert_low IS NULL OR action_low IS NULL OR alert_low >= action_low)
);

CREATE TABLE eng.monitoring_result (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id      uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  point_id       uuid NOT NULL REFERENCES eng.monitoring_point (id),
  sampled_at     timestamptz NOT NULL,
  value          numeric NOT NULL,
  level          text NOT NULL CHECK (level IN ('within', 'alert', 'action')),
  comment        text,
  entered_by     uuid NOT NULL REFERENCES core.app_user (id),
  entered_at     timestamptz NOT NULL DEFAULT clock_timestamp(),
  excursion      text NOT NULL DEFAULT 'none' CHECK (excursion IN ('none', 'open', 'assessed', 'closed')),
  assessment     text,
  deviation_ref  text,
  assessed_by    uuid REFERENCES core.app_user (id),
  assessed_at    timestamptz,
  closed_by      uuid REFERENCES core.app_user (id),
  closed_at      timestamptz,
  signature_id   uuid REFERENCES core.e_signature (id),
  updated_at     timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version    integer NOT NULL DEFAULT 1
);
CREATE INDEX monitoring_result_point ON eng.monitoring_result (point_id, sampled_at);

CREATE TABLE eng.cleaning (
  id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id        uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  number           text NOT NULL,
  asset_id         uuid NOT NULL REFERENCES eng.asset (id),
  cleaning_type    text NOT NULL CHECK (cleaning_type IN ('routine', 'change_over', 'major', 'after_maintenance')),
  previous_product text,
  sop_ref          text NOT NULL CHECK (length(btrim(sop_ref)) >= 3),
  agent            text,
  hold_hours       integer NOT NULL CHECK (hold_hours BETWEEN 1 AND 2160),
  done_by          uuid NOT NULL REFERENCES core.app_user (id),
  done_at          timestamptz NOT NULL DEFAULT clock_timestamp(),
  status           text NOT NULL DEFAULT 'done' CHECK (status IN ('done', 'checked', 'failed')),
  checked_by       uuid REFERENCES core.app_user (id),
  checked_at       timestamptz,
  check_note       text,
  clean_until      timestamptz,
  updated_at       timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version      integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, number)
);

CREATE TABLE eng.pest_station (
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id   uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  code        text NOT NULL CHECK (code ~ '^[A-Z0-9][A-Z0-9-]{1,29}$'),
  location    text NOT NULL,
  kind        text NOT NULL CHECK (kind IN ('rodent_bait', 'rodent_trap', 'insect_light', 'glue_board', 'pheromone')),
  zone        text NOT NULL CHECK (zone IN ('external', 'internal_non_gmp', 'internal_gmp')),
  active      boolean NOT NULL DEFAULT true,
  created_by  uuid NOT NULL REFERENCES core.app_user (id),
  updated_at  timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, code),
  CHECK (zone <> 'internal_gmp' OR kind <> 'rodent_bait')
);

CREATE TABLE eng.pest_check (
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id   uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  station_id  uuid NOT NULL REFERENCES eng.pest_station (id),
  checked_at  timestamptz NOT NULL DEFAULT clock_timestamp(),
  activity    text NOT NULL CHECK (activity IN ('none', 'low', 'high')),
  count       integer CHECK (count >= 0),
  action      text,
  checked_by  uuid NOT NULL REFERENCES core.app_user (id),
  CHECK (activity <> 'high' OR length(btrim(coalesce(action, ''))) >= 5)
);

CREATE TABLE eng.waste (
  id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id        uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  number           text NOT NULL,
  category         text NOT NULL CHECK (category IN ('hazardous_chemical', 'pharmaceutical', 'biological', 'controlled_drug',
                                                     'general', 'recyclable')),
  description      text NOT NULL CHECK (length(btrim(description)) >= 3),
  quantity         numeric(14, 3) NOT NULL CHECK (quantity > 0),
  unit             text NOT NULL CHECK (unit IN ('kg', 'l', 'units', 'containers')),
  source_ref       text,
  location         text NOT NULL,
  status           text NOT NULL DEFAULT 'stored' CHECK (status IN ('stored', 'handed_over', 'closed')),
  recorded_by      uuid NOT NULL REFERENCES core.app_user (id),
  recorded_at      timestamptz NOT NULL DEFAULT clock_timestamp(),
  contractor       text,
  consignment_note text,
  handed_over_at   timestamptz,
  handed_over_by   uuid REFERENCES core.app_user (id),
  certificate_ref  text,
  closed_by        uuid REFERENCES core.app_user (id),
  closed_at        timestamptz,
  updated_at       timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version      integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, number)
);

-- ---- guards ------------------------------------------------------------------------------------------
CREATE FUNCTION eng.level_of(p eng.monitoring_point, v numeric) RETURNS text
LANGUAGE sql IMMUTABLE AS $$
  SELECT CASE WHEN (p.action_high IS NOT NULL AND v > p.action_high) OR (p.action_low IS NOT NULL AND v < p.action_low) THEN 'action'
              WHEN (p.alert_high IS NOT NULL AND v > p.alert_high) OR (p.alert_low IS NOT NULL AND v < p.alert_low) THEN 'alert'
              ELSE 'within' END
$$;

CREATE FUNCTION eng.point_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.created_by = core.current_user_id(), 'a point is set up in the signed-in person''s name');
    RETURN NEW;
  END IF;
  PERFORM quality.need(NEW.code = OLD.code AND NEW.kind = OLD.kind AND NEW.unit = OLD.unit AND NEW.direction = OLD.direction,
    'what a point measures stays the same; set up a new point instead', 'record_locked');
  RETURN NEW;
END $$;

CREATE FUNCTION eng.result_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id();
DECLARE pt eng.monitoring_point;
BEGIN
  SELECT * INTO pt FROM eng.monitoring_point WHERE id = NEW.point_id;
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.entered_by = me, 'a reading is entered by the person who took it');
    PERFORM quality.need(pt.active, 'the point is in use');
    PERFORM quality.need(NEW.sampled_at <= clock_timestamp() + interval '5 minutes', 'the reading has been taken');
    NEW.level := eng.level_of(pt, NEW.value);
    NEW.excursion := CASE WHEN NEW.level = 'within' THEN 'none' ELSE 'open' END;
    NEW.entered_at := clock_timestamp();
    RETURN NEW;
  END IF;
  PERFORM quality.need(NEW.value = OLD.value AND NEW.sampled_at = OLD.sampled_at AND NEW.level = OLD.level AND NEW.point_id = OLD.point_id
    AND NEW.entered_by = OLD.entered_by, 'a reading is never changed', 'record_locked');
  IF NEW.excursion = OLD.excursion THEN
    PERFORM quality.need(NEW.assessment IS NOT DISTINCT FROM OLD.assessment AND NEW.deviation_ref IS NOT DISTINCT FROM OLD.deviation_ref,
      'an excursion moves only by its next step', 'record_locked');
  ELSIF OLD.excursion = 'open' AND NEW.excursion = 'assessed' THEN
    PERFORM quality.need(NEW.assessed_by = me AND quality.filled(NEW.assessment, 10), 'the assessment records the cause and the impact');
    PERFORM quality.need(OLD.level <> 'action' OR quality.filled(NEW.deviation_ref), 'an action-level excursion names its deviation',
      'deviation_needed');
    NEW.assessed_at := clock_timestamp();
  ELSIF OLD.excursion = 'assessed' AND NEW.excursion = 'closed' THEN
    PERFORM quality.need(NEW.closed_by = me AND me <> OLD.assessed_by, 'QA closes the excursion, not the assessor', 'segregation_of_duties');
    PERFORM quality.need(quality.signed(NEW.signature_id, 'approved', 'eng.monitoring_result', NEW.id), 'closing needs a signature');
    NEW.closed_at := clock_timestamp();
  ELSIF OLD.excursion = 'assessed' AND NEW.excursion = 'open' THEN
    PERFORM quality.need(me <> OLD.assessed_by, 'QA returns the assessment');
    NEW.assessed_by := NULL; NEW.assessed_at := NULL;
  ELSE
    RAISE EXCEPTION 'an excursion cannot go from % to %', OLD.excursion, NEW.excursion USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END $$;

CREATE FUNCTION eng.cleaning_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id();
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.done_by = me, 'cleaning is recorded by the person who cleaned');
    PERFORM quality.need(NEW.cleaning_type <> 'change_over' OR quality.filled(NEW.previous_product, 2), 'a change-over names the previous product');
    NEW.status := 'done'; NEW.done_at := clock_timestamp(); NEW.clean_until := NULL;
    RETURN NEW;
  END IF;
  PERFORM quality.need(OLD.status = 'done', 'a checked cleaning stays as it is', 'record_locked');
  PERFORM quality.need(NEW.asset_id = OLD.asset_id AND NEW.done_by = OLD.done_by AND NEW.done_at = OLD.done_at AND NEW.sop_ref = OLD.sop_ref
    AND NEW.hold_hours = OLD.hold_hours, 'the cleaning stays as recorded', 'record_locked');
  PERFORM quality.need(NEW.checked_by = me AND me <> OLD.done_by, 'cleaning is checked by someone other than who cleaned', 'segregation_of_duties');
  PERFORM quality.need(NEW.status = 'checked' OR quality.filled(NEW.check_note, 5), 'record what was not clean');
  NEW.checked_at := clock_timestamp();
  NEW.clean_until := CASE WHEN NEW.status = 'checked' THEN NEW.checked_at + make_interval(hours => OLD.hold_hours) END;
  RETURN NEW;
END $$;

CREATE FUNCTION eng.pest_check_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  PERFORM quality.need(TG_OP = 'INSERT', 'a pest control check is never changed', 'record_locked');
  PERFORM quality.need(NEW.checked_by = core.current_user_id(), 'a check is recorded by the person who did it');
  PERFORM quality.need((SELECT active FROM eng.pest_station WHERE id = NEW.station_id), 'the station is in use');
  RETURN NEW;
END $$;

CREATE FUNCTION eng.waste_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id();
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.recorded_by = me, 'waste is recorded in the signed-in person''s name');
    NEW.status := 'stored';
    RETURN NEW;
  END IF;
  PERFORM quality.need(OLD.status <> 'closed', 'closed waste records stay as they are', 'record_locked');
  PERFORM quality.need(NEW.category = OLD.category AND NEW.quantity = OLD.quantity AND NEW.description = OLD.description,
    'what was recorded stays as recorded', 'record_locked');
  IF OLD.status = 'stored' AND NEW.status = 'handed_over' THEN
    PERFORM quality.need(NEW.handed_over_by = me AND quality.filled(NEW.contractor, 2), 'name the licensed contractor');
    PERFORM quality.need(NEW.category IN ('general', 'recyclable') OR quality.filled(NEW.consignment_note, 3),
      'hazardous, pharmaceutical, biological and controlled-drug waste leaves with its consignment note', 'consignment_needed');
    NEW.handed_over_at := clock_timestamp();
  ELSIF OLD.status = 'handed_over' AND NEW.status = 'closed' THEN
    PERFORM quality.need(NEW.closed_by = me, 'closed in the signed-in person''s name');
    PERFORM quality.need(NEW.category IN ('general', 'recyclable') OR quality.filled(NEW.certificate_ref, 3),
      'record the destruction or disposal certificate', 'certificate_needed');
    NEW.closed_at := clock_timestamp();
  ELSIF NEW.status <> OLD.status THEN
    RAISE EXCEPTION 'a waste record cannot go from % to %', OLD.status, NEW.status USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END $$;

CREATE TRIGGER point_guard BEFORE INSERT OR UPDATE ON eng.monitoring_point FOR EACH ROW EXECUTE FUNCTION eng.point_guard();
CREATE TRIGGER result_guard BEFORE INSERT OR UPDATE ON eng.monitoring_result FOR EACH ROW EXECUTE FUNCTION eng.result_guard();
CREATE TRIGGER cleaning_guard BEFORE INSERT OR UPDATE ON eng.cleaning FOR EACH ROW EXECUTE FUNCTION eng.cleaning_guard();
CREATE TRIGGER pest_check_guard BEFORE INSERT OR UPDATE ON eng.pest_check FOR EACH ROW EXECUTE FUNCTION eng.pest_check_guard();
CREATE TRIGGER waste_guard BEFORE INSERT OR UPDATE ON eng.waste FOR EACH ROW EXECUTE FUNCTION eng.waste_guard();

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['eng.monitoring_point', 'eng.monitoring_result', 'eng.cleaning', 'eng.pest_station', 'eng.pest_check', 'eng.waste'] LOOP
    PERFORM core.enable_tenant_rls(t::regclass);
    EXECUTE format('CREATE TRIGGER audit_capture AFTER INSERT OR UPDATE ON %s '
                   'FOR EACH ROW EXECUTE FUNCTION audit.capture(%L, %L)', t, 'reason', 'id');
    EXECUTE format('CREATE TRIGGER no_delete BEFORE DELETE ON %s FOR EACH ROW EXECUTE FUNCTION core.forbid_delete()', t);
  END LOOP;
  FOREACH t IN ARRAY ARRAY['eng.monitoring_point', 'eng.monitoring_result', 'eng.cleaning', 'eng.pest_station', 'eng.waste'] LOOP
    EXECUTE format('CREATE TRIGGER touch BEFORE UPDATE ON %s FOR EACH ROW EXECUTE FUNCTION core.touch_row()', t);
  END LOOP;
END
$$;

REVOKE ALL ON FUNCTION eng.point_guard(), eng.result_guard(), eng.cleaning_guard(), eng.pest_check_guard(), eng.waste_guard() FROM PUBLIC;
GRANT SELECT, INSERT, UPDATE ON eng.monitoring_point, eng.monitoring_result, eng.cleaning, eng.pest_station, eng.pest_check, eng.waste TO ardva_app;
GRANT SELECT ON eng.monitoring_point, eng.monitoring_result, eng.cleaning, eng.pest_station, eng.pest_check, eng.waste TO ardva_reporting;
GRANT EXECUTE ON FUNCTION eng.level_of(eng.monitoring_point, numeric) TO ardva_app, ardva_reporting;
