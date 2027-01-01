-- 0033_engineering_management.sql
-- Facility and engineering, third part (schema eng). Adds to 0019 and 0020; no column, state or function of theirs is renamed.
--   area                      site, building, floor, room; assets and monitoring points stand in one
--   standard, standard_certificate   reference standards with every certificate; a calibration names one valid on its day
--   requirement, qualification_test  what an asset must do, and the tests that show it (traceability)
--   impact                    after GMP work, a change, a move or a failed calibration: assessed by validation, closed by QA
--                             with a signature; ends in no effect, recalibration or requalification, which is then awaited
--   labour, work_check        hours and checklist answers of a work order
--   permit                    permit to work with its isolation points, issued by someone other than who asked
--   asset_part                which warehouse materials are spare parts of an asset (the warehouse holds the stock)
--   cleaning_plan             how often an asset is cleaned, so that a missed cleaning shows
--   document_link             controlled documents of an asset, an area or a kind of work
-- eng.blocks() names every reason why an asset is not fit for use; eng.fit_for_use() is true when there is none.
-- It closes ways around the rules of 0019 and 0020 (F1 to F9 in docs/ux/08-engineering-assessment.md). Existing records
-- are not changed. Run as ardva_owner.

INSERT INTO platform.permission (code, module_code, description) VALUES
  ('maintenance.plan', 'engineering', 'Accept, plan and assign work orders'),
  ('permit.issue',     'engineering', 'Issue and close permits to work asked for by others');
UPDATE platform.role_template SET permissions = permissions || ARRAY['maintenance.plan'] WHERE code = 'engineering_planner';
UPDATE platform.role_template SET permissions = permissions || ARRAY['maintenance.plan', 'permit.issue'] WHERE code = 'engineering_supervisor';

-- ---- new tables ------------------------------------------------------------------------------------
CREATE TABLE eng.area (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id     uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  code          text NOT NULL CHECK (code ~ '^[A-Z0-9][A-Z0-9-]{0,29}$'),
  name          text NOT NULL CHECK (length(btrim(name)) >= 2),
  kind          text NOT NULL CHECK (kind IN ('site', 'building', 'floor', 'room')),
  parent_id     uuid REFERENCES eng.area (id),
  grade         text CHECK (grade IN ('A', 'B', 'C', 'D', 'CNC')),
  purpose       text,
  department_id uuid REFERENCES core.department (id),
  active        boolean NOT NULL DEFAULT true,
  created_by    uuid NOT NULL REFERENCES core.app_user (id),
  updated_at    timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version   integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, code)
);

CREATE TABLE eng.standard (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id     uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  number        text NOT NULL,
  name          text NOT NULL CHECK (length(btrim(name)) >= 3),
  measures      text NOT NULL CHECK (length(btrim(measures)) >= 3),
  serial_no     text,
  range_text    text,
  status        text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'withdrawn')),
  status_reason text,
  created_by    uuid NOT NULL REFERENCES core.app_user (id),
  updated_at    timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version   integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, number)
);
CREATE TABLE eng.standard_certificate (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id      uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  standard_id    uuid NOT NULL REFERENCES eng.standard (id),
  certificate_no text NOT NULL CHECK (length(btrim(certificate_no)) >= 2),
  issued_by      text NOT NULL CHECK (length(btrim(issued_by)) >= 2),
  traceable_to   text NOT NULL CHECK (length(btrim(traceable_to)) >= 2),
  uncertainty    text,
  calibrated_on  date NOT NULL,
  valid_until    date NOT NULL CHECK (valid_until > calibrated_on),
  recorded_by    uuid NOT NULL REFERENCES core.app_user (id),
  recorded_at    timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX standard_certificate_of ON eng.standard_certificate (standard_id, valid_until);

CREATE TABLE eng.requirement (
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id   uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  asset_id    uuid NOT NULL REFERENCES eng.asset (id),
  ref         text NOT NULL CHECK (ref ~ '^[A-Z0-9][A-Z0-9.-]{0,29}$'),
  text        text NOT NULL CHECK (length(btrim(text)) >= 5),
  critical    boolean NOT NULL DEFAULT false,
  active      boolean NOT NULL DEFAULT true,
  created_by  uuid NOT NULL REFERENCES core.app_user (id),
  created_at  timestamptz NOT NULL DEFAULT clock_timestamp(),
  UNIQUE (tenant_id, asset_id, ref)
);
CREATE TABLE eng.qualification_test (
  id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id        uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  qualification_id uuid NOT NULL REFERENCES eng.qualification (id),
  requirement_id   uuid REFERENCES eng.requirement (id),
  title            text NOT NULL CHECK (length(btrim(title)) >= 3),
  criterion        text NOT NULL CHECK (length(btrim(criterion)) >= 3),
  result           text NOT NULL CHECK (length(btrim(result)) >= 1),
  outcome          text NOT NULL CHECK (outcome IN ('pass', 'fail')),
  evidence_ref     text,
  deviation_ref    text,
  executed_by      uuid NOT NULL REFERENCES core.app_user (id),
  executed_at      timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version      integer NOT NULL DEFAULT 1,
  updated_at       timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX qualification_test_of ON eng.qualification_test (qualification_id);
CREATE INDEX qualification_test_requirement ON eng.qualification_test (requirement_id);

CREATE TABLE eng.impact (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id     uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  number        text NOT NULL,
  asset_id      uuid NOT NULL REFERENCES eng.asset (id),
  source        text NOT NULL CHECK (source IN ('work', 'modification', 'calibration', 'move', 'other')),
  source_id     uuid,
  source_ref    text,
  description   text NOT NULL CHECK (length(btrim(description)) >= 5),
  event_on      date NOT NULL,
  affected_from date,        -- after a failed calibration: the last day the instrument was known to be right
  blocks_use    boolean NOT NULL,
  status        text NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'assessed', 'closed')),
  raised_by     uuid NOT NULL REFERENCES core.app_user (id),
  raised_at     timestamptz NOT NULL DEFAULT clock_timestamp(),
  assessment    text,
  conclusion    text CHECK (conclusion IN ('no_effect', 'recalibrate', 'requalify', 'both')),
  batches       text[] NOT NULL DEFAULT '{}',
  deviation_ref text,
  assessed_by   uuid REFERENCES core.app_user (id),
  assessed_at   timestamptz,
  return_reason text,
  closed_by     uuid REFERENCES core.app_user (id),
  closed_at     timestamptz,
  signature_id  uuid REFERENCES core.e_signature (id),
  updated_at    timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version   integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, number)
);
CREATE INDEX impact_asset ON eng.impact (asset_id, status);

CREATE TABLE eng.labour (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id     uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  work_order_id uuid NOT NULL REFERENCES eng.work_order (id),
  person_id     uuid REFERENCES core.app_user (id),
  outside       text,        -- someone who has no account, for example a contractor's fitter
  worked_on     date NOT NULL,
  hours         numeric(5, 2) NOT NULL CHECK (hours > 0 AND hours <= 24),
  note          text,
  recorded_by   uuid NOT NULL REFERENCES core.app_user (id),
  recorded_at   timestamptz NOT NULL DEFAULT clock_timestamp(),
  CHECK ((person_id IS NULL) = (length(btrim(coalesce(outside, ''))) >= 2))
);
CREATE INDEX labour_of ON eng.labour (work_order_id);
CREATE TABLE eng.work_check (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id     uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  work_order_id uuid NOT NULL REFERENCES eng.work_order (id),
  seq           integer NOT NULL,
  item          text NOT NULL,
  result        text CHECK (result IN ('ok', 'not_ok', 'not_applicable')),
  remark        text,
  done_by       uuid REFERENCES core.app_user (id),
  done_at       timestamptz,
  UNIQUE (tenant_id, work_order_id, seq)
);

CREATE TABLE eng.permit (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id     uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  number        text NOT NULL,
  work_order_id uuid NOT NULL REFERENCES eng.work_order (id),
  kind          text NOT NULL CHECK (kind IN ('isolation', 'electrical', 'hot_work', 'confined_space', 'height', 'chemical', 'other')),
  hazards       text NOT NULL CHECK (length(btrim(hazards)) >= 5),
  precautions   text NOT NULL CHECK (length(btrim(precautions)) >= 5),
  isolations    jsonb NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(isolations) = 'array' AND jsonb_array_length(isolations) <= 50),
  valid_from    timestamptz NOT NULL,
  valid_to      timestamptz NOT NULL,
  status        text NOT NULL DEFAULT 'requested' CHECK (status IN ('requested', 'issued', 'closed', 'refused')),
  requested_by  uuid NOT NULL REFERENCES core.app_user (id),
  requested_at  timestamptz NOT NULL DEFAULT clock_timestamp(),
  issued_by     uuid REFERENCES core.app_user (id),
  issued_at     timestamptz,
  signature_id  uuid REFERENCES core.e_signature (id),
  refuse_reason text,
  closed_by     uuid REFERENCES core.app_user (id),
  closed_at     timestamptz,
  close_note    text,
  updated_at    timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version   integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, number),
  CHECK (valid_to > valid_from AND valid_to <= valid_from + interval '7 days'),
  CHECK (kind <> 'isolation' OR jsonb_array_length(isolations) >= 1)
);
CREATE INDEX permit_work ON eng.permit (work_order_id, status);

CREATE TABLE eng.asset_part (
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id   uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  asset_id    uuid NOT NULL REFERENCES eng.asset (id),
  material_id uuid NOT NULL REFERENCES stock.material (id),
  quantity    numeric(14, 3) NOT NULL CHECK (quantity > 0),
  note        text,
  active      boolean NOT NULL DEFAULT true,
  created_by  uuid NOT NULL REFERENCES core.app_user (id),
  created_at  timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE UNIQUE INDEX asset_part_one ON eng.asset_part (tenant_id, asset_id, material_id) WHERE active;

CREATE TABLE eng.cleaning_plan (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id     uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  asset_id      uuid NOT NULL REFERENCES eng.asset (id),
  cleaning_type text NOT NULL CHECK (cleaning_type IN ('routine', 'major')),
  every_hours   integer NOT NULL CHECK (every_hours BETWEEN 1 AND 8784),
  starts_at     timestamptz NOT NULL,
  sop_ref       text NOT NULL CHECK (length(btrim(sop_ref)) >= 3),
  agent         text,
  hold_hours    integer NOT NULL CHECK (hold_hours BETWEEN 1 AND 2160),
  active        boolean NOT NULL DEFAULT true,
  created_by    uuid NOT NULL REFERENCES core.app_user (id),
  updated_at    timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version   integer NOT NULL DEFAULT 1
);
CREATE UNIQUE INDEX cleaning_plan_one ON eng.cleaning_plan (tenant_id, asset_id, cleaning_type) WHERE active;

CREATE TABLE eng.document_link (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id    uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  subject      text NOT NULL CHECK (subject IN ('asset', 'area', 'maintenance', 'calibration', 'qualification', 'monitoring', 'cleaning', 'pest', 'waste', 'permits')),
  subject_id   uuid,
  role         text NOT NULL DEFAULT 'procedure' CHECK (role IN ('procedure', 'manual', 'drawing', 'specification', 'protocol', 'report', 'other')),
  document_id  uuid NOT NULL REFERENCES docs.document (id),
  active       boolean NOT NULL DEFAULT true,
  linked_by    uuid NOT NULL REFERENCES core.app_user (id),
  linked_at    timestamptz NOT NULL DEFAULT clock_timestamp(),
  CHECK ((subject IN ('asset', 'area')) = (subject_id IS NOT NULL))
);
CREATE UNIQUE INDEX eng_document_link_one ON eng.document_link
  (tenant_id, subject, coalesce(subject_id, '00000000-0000-0000-0000-000000000000'), document_id) WHERE active;

-- ---- more on the existing tables (all may be empty, so existing rows and imports stay valid) -------------
ALTER TABLE eng.asset DROP CONSTRAINT asset_kind_check;
ALTER TABLE eng.asset ADD CONSTRAINT asset_kind_check CHECK (kind IN ('equipment', 'instrument', 'utility', 'room', 'computer_system', 'tooling'));
ALTER TABLE eng.asset
  ADD COLUMN area_id           uuid REFERENCES eng.area (id),
  ADD COLUMN parent_id         uuid REFERENCES eng.asset (id),
  ADD COLUMN owner_id          uuid REFERENCES core.app_user (id),
  ADD COLUMN supplier_id       uuid REFERENCES quality.supplier (id),
  ADD COLUMN criticality       text CHECK (criticality IN ('high', 'medium', 'low')),
  ADD COLUMN criticality_basis text,
  ADD COLUMN intended_use      text,
  ADD COLUMN specification     text,
  ADD COLUMN installed_on      date,
  ADD COLUMN commissioned_on   date,
  ADD COLUMN warranty_until    date,
  ADD COLUMN replace_on        date,
  ADD COLUMN status_by         uuid REFERENCES core.app_user (id),
  ADD COLUMN status_at         timestamptz,
  ADD COLUMN release_signature uuid REFERENCES core.e_signature (id),
  ADD CONSTRAINT asset_criticality_basis CHECK (criticality IS NULL OR length(btrim(coalesce(criticality_basis, ''))) >= 5);
CREATE INDEX asset_area ON eng.asset (area_id);
CREATE INDEX asset_parent ON eng.asset (parent_id);
ALTER TABLE eng.calibration
  ADD COLUMN standard_id     uuid REFERENCES eng.standard (id),
  ADD COLUMN provider_id     uuid REFERENCES quality.supplier (id),
  ADD COLUMN certificate_ref text,
  ADD COLUMN method_ref      text;
CREATE INDEX qualification_asset ON eng.qualification (asset_id, stage);
ALTER TABLE eng.pm_plan
  ADD COLUMN kind          text NOT NULL DEFAULT 'maintenance' CHECK (kind IN ('maintenance', 'inspection')),
  ADD COLUMN checklist     text[] NOT NULL DEFAULT '{}' CHECK (cardinality(checklist) <= 100),
  ADD COLUMN document_id   uuid REFERENCES docs.document (id),
  ADD COLUMN planned_hours numeric(6, 2) CHECK (planned_hours > 0),
  ADD COLUMN permit_needed boolean NOT NULL DEFAULT false;
ALTER TABLE eng.work_order
  ADD COLUMN planned_on    date,
  ADD COLUMN due_on        date,
  ADD COLUMN planned_hours numeric(6, 2) CHECK (planned_hours > 0),
  ADD COLUMN planned_by    uuid REFERENCES core.app_user (id),
  ADD COLUMN planned_at    timestamptz,
  ADD COLUMN plan_note     text,
  ADD COLUMN permit_needed boolean NOT NULL DEFAULT false,
  ADD COLUMN on_hold       boolean NOT NULL DEFAULT false,
  ADD COLUMN hold_reason   text,
  ADD COLUMN held_since    timestamptz,
  ADD COLUMN contractor_id uuid REFERENCES quality.supplier (id),
  ADD COLUMN service_ref   text;
CREATE INDEX work_order_status ON eng.work_order (status, planned_on);
ALTER TABLE eng.monitoring_point ADD COLUMN area_id uuid REFERENCES eng.area (id);
ALTER TABLE eng.monitoring_result ADD COLUMN source text NOT NULL DEFAULT 'manual' CHECK (source IN ('manual', 'import'));
ALTER TABLE eng.cleaning ADD COLUMN plan_id uuid REFERENCES eng.cleaning_plan (id);
CREATE INDEX cleaning_asset ON eng.cleaning (asset_id, done_at);
ALTER TABLE eng.pest_station
  ADD COLUMN check_days integer CHECK (check_days BETWEEN 1 AND 366),
  ADD COLUMN area_id    uuid REFERENCES eng.area (id);
ALTER TABLE eng.pest_check
  ADD COLUMN contractor_id uuid REFERENCES quality.supplier (id),
  ADD COLUMN report_ref    text;
CREATE INDEX pest_check_station ON eng.pest_check (station_id, checked_at);
ALTER TABLE eng.waste ADD COLUMN contractor_id uuid REFERENCES quality.supplier (id);

-- ---- what follows from the records ----------------------------------------------------------------------
CREATE FUNCTION eng.area_path(a uuid) RETURNS text
LANGUAGE sql STABLE AS $$
  WITH RECURSIVE up AS (SELECT id, parent_id, name, 1 AS n FROM eng.area WHERE id = a
                        UNION ALL SELECT p.id, p.parent_id, p.name, up.n + 1 FROM eng.area p JOIN up ON p.id = up.parent_id WHERE up.n < 9)
  SELECT string_agg(name, ' / ' ORDER BY n DESC) FROM up
$$;

-- With Quality management on, a deviation or change number names a record there. A company without it may use its own.
CREATE FUNCTION eng.quality_on() RETURNS boolean
LANGUAGE sql STABLE AS $$ SELECT coalesce((SELECT enabled FROM core.tenant_module WHERE module_code = 'quality'), false) $$;
CREATE FUNCTION eng.deviation_ok(ref text) RETURNS boolean
LANGUAGE sql STABLE AS $$
  SELECT ref IS NULL OR NOT eng.quality_on() OR EXISTS (SELECT 1 FROM quality.deviation d WHERE d.number = upper(btrim(ref)) AND d.status <> 'cancelled')
$$;
CREATE FUNCTION eng.change_ok(ref text, approved boolean) RETURNS boolean
LANGUAGE sql STABLE AS $$
  SELECT ref IS NULL OR NOT eng.quality_on() OR EXISTS (SELECT 1 FROM quality.change_request c WHERE c.number = upper(btrim(ref))
     AND CASE WHEN approved THEN c.status IN ('implementation', 'review', 'closed') ELSE c.status <> 'rejected' END)
$$;

CREATE FUNCTION eng.standard_valid_until(s uuid) RETURNS date
LANGUAGE sql STABLE AS $$ SELECT max(valid_until) FROM eng.standard_certificate WHERE standard_id = s $$;

CREATE FUNCTION eng.cleaning_due(p eng.cleaning_plan) RETURNS timestamptz
LANGUAGE sql STABLE AS $$
  SELECT greatest(p.starts_at, (SELECT max(c.done_at) FROM eng.cleaning c WHERE c.asset_id = p.asset_id AND c.status <> 'failed'
           AND (c.cleaning_type = p.cleaning_type OR c.cleaning_type = 'major')) + make_interval(hours => p.every_hours))
$$;

-- Why an asset may not be used now. Empty: it is fit for use.
CREATE FUNCTION eng.blocks(a uuid) RETURNS text[]
LANGUAGE sql STABLE AS $$
  WITH x AS (SELECT * FROM eng.asset WHERE id = a),
       q AS (SELECT eng.qualification_state(a) AS state),
       d AS (SELECT eng.calibration_due(a) AS due),
       c AS (SELECT status, as_left_ok, result FROM eng.calibration WHERE asset_id = a ORDER BY performed_on DESC, number DESC LIMIT 1),
       w AS (SELECT kind, status FROM eng.work_order WHERE asset_id = a AND status IN ('open', 'in_progress', 'done')),
       i AS (SELECT * FROM eng.impact WHERE asset_id = a AND blocks_use)
  SELECT array_remove(ARRAY[
    CASE WHEN x.status <> 'active' THEN x.status END,
    CASE WHEN x.calibration_days IS NOT NULL AND d.due IS NULL THEN 'never_calibrated' END,
    CASE WHEN x.calibration_days IS NOT NULL AND d.due < current_date THEN 'calibration_overdue' END,
    CASE WHEN x.calibration_days IS NOT NULL AND EXISTS (SELECT 1 FROM c WHERE c.status = 'rejected' OR (c.status = 'recorded' AND NOT c.as_left_ok)) THEN 'calibration_failed' END,
    CASE WHEN x.calibration_days IS NOT NULL AND EXISTS (SELECT 1 FROM c WHERE c.status = 'recorded' AND c.as_left_ok AND c.result <> 'pass') THEN 'calibration_to_review' END,
    CASE WHEN q.state = 'not_qualified' THEN 'not_qualified' WHEN q.state = 'expired' THEN 'qualification_expired' END,
    CASE WHEN EXISTS (SELECT 1 FROM w WHERE w.kind = 'breakdown' AND w.status IN ('open', 'in_progress')) THEN 'breakdown' END,
    CASE WHEN EXISTS (SELECT 1 FROM w WHERE w.kind <> 'breakdown' AND w.status = 'in_progress') THEN 'under_maintenance' END,
    CASE WHEN EXISTS (SELECT 1 FROM w WHERE w.status = 'done') THEN 'work_to_verify' END,
    CASE WHEN EXISTS (SELECT 1 FROM i WHERE i.status <> 'closed') THEN 'impact_to_assess' END,
    CASE WHEN EXISTS (SELECT 1 FROM i WHERE i.status = 'closed' AND i.conclusion IN ('recalibrate', 'both') AND NOT EXISTS (
           SELECT 1 FROM eng.calibration k WHERE k.asset_id = a AND k.status = 'approved' AND k.performed_on >= i.event_on AND k.reviewed_at > i.raised_at)) THEN 'recalibration_needed' END,
    CASE WHEN EXISTS (SELECT 1 FROM i WHERE i.status = 'closed' AND i.conclusion IN ('requalify', 'both') AND NOT EXISTS (
           SELECT 1 FROM eng.qualification k WHERE k.asset_id = a AND k.status = 'approved' AND k.outcome <> 'fail' AND k.stage IN ('pq', 'requalification')
              AND k.executed_on >= i.event_on AND k.approved_at > i.raised_at)) THEN 'requalification_needed' END
  ], NULL) FROM x, q, d
$$;

-- What needs attention but does not stop use.
CREATE FUNCTION eng.warnings(a uuid) RETURNS text[]
LANGUAGE sql STABLE AS $$
  SELECT array_remove(ARRAY[
    CASE WHEN x.calibration_days IS NOT NULL AND eng.calibration_due(a) BETWEEN current_date AND current_date + 14 THEN 'calibration_soon' END,
    CASE WHEN eng.qualification_state(a) = 'due_soon' THEN 'requalification_soon' END,
    CASE WHEN EXISTS (SELECT 1 FROM eng.pm_plan p WHERE p.asset_id = a AND p.active AND p.next_due < current_date) THEN 'maintenance_overdue' END,
    CASE WHEN EXISTS (SELECT 1 FROM eng.cleaning_plan p WHERE p.asset_id = a AND p.active AND eng.cleaning_due(p) < now()) THEN 'cleaning_overdue' END,
    CASE WHEN EXISTS (SELECT 1 FROM eng.monitoring_result r JOIN eng.monitoring_point p ON p.id = r.point_id
                       WHERE p.asset_id = a AND r.excursion IN ('open', 'assessed')) THEN 'excursion_open' END,
    CASE WHEN EXISTS (SELECT 1 FROM eng.impact i WHERE i.asset_id = a AND NOT i.blocks_use AND i.status <> 'closed') THEN 'failure_to_assess' END,
    CASE WHEN x.replace_on < current_date THEN 'replacement_due' END
  ], NULL) FROM eng.asset x WHERE x.id = a AND x.status <> 'retired'
$$;

CREATE OR REPLACE FUNCTION eng.fit_for_use(a uuid) RETURNS boolean
LANGUAGE sql STABLE AS $$ SELECT cardinality(eng.blocks(a)) = 0 $$;

-- One word for the state of an asset, for lists and labels.
CREATE FUNCTION eng.condition(blocks text[], warnings text[]) RETURNS text
LANGUAGE sql IMMUTABLE AS $$
  SELECT CASE WHEN 'retired' = ANY (blocks) THEN 'retired' WHEN 'breakdown' = ANY (blocks) THEN 'breakdown'
              WHEN 'under_maintenance' = ANY (blocks) THEN 'under_maintenance' WHEN 'out_of_service' = ANY (blocks) THEN 'out_of_service'
              WHEN blocks && ARRAY['work_to_verify', 'impact_to_assess'] THEN 'awaiting_release'
              WHEN cardinality(blocks) > 0 THEN 'not_fit' WHEN cardinality(warnings) > 0 THEN 'attention' ELSE 'fit' END
$$;

-- ---- guards ----------------------------------------------------------------------------------------------
CREATE FUNCTION eng.raise_impact(p_asset uuid, p_source text, p_id uuid, p_ref text, p_text text, p_on date, p_from date, p_blocks boolean) RETURNS void
LANGUAGE plpgsql AS $$
BEGIN
  INSERT INTO core.number_sequence (key, pattern, reset_yearly) VALUES ('eng.impact', 'IMP-{YYYY}-{SEQ:4}', false) ON CONFLICT (tenant_id, key) DO NOTHING;
  INSERT INTO eng.impact (number, asset_id, source, source_id, source_ref, description, event_on, affected_from, blocks_use, raised_by)
  VALUES (core.next_number('eng.impact'), p_asset, p_source, p_id, p_ref, p_text, p_on, p_from, p_blocks, core.current_user_id());
END $$;

CREATE OR REPLACE FUNCTION eng.asset_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id();
DECLARE up uuid := NEW.parent_id;
DECLARE n integer := 0;
BEGIN
  WHILE up IS NOT NULL LOOP
    n := n + 1;
    PERFORM quality.need(up <> NEW.id AND n < 10, 'an asset is not a part of itself', 'part_of_itself');
    SELECT parent_id INTO up FROM eng.asset WHERE id = up;
  END LOOP;
  PERFORM quality.need(NEW.area_id IS NULL OR (TG_OP = 'UPDATE' AND NEW.area_id IS NOT DISTINCT FROM OLD.area_id)
    OR (SELECT active FROM eng.area WHERE id = NEW.area_id), 'the area is in use');
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.created_by = me, 'an asset is registered in the signed-in person''s name');
    NEW.status := 'active';
    RETURN NEW;
  END IF;
  PERFORM quality.need(OLD.status <> 'retired', 'a retired asset stays as it is', 'record_locked');
  PERFORM quality.need(NEW.number = OLD.number AND NEW.created_by = OLD.created_by, 'the asset number stays the same', 'record_locked');
  PERFORM quality.need(NEW.gmp_critical = OLD.gmp_critical OR NOT EXISTS (SELECT 1 FROM eng.qualification q WHERE q.asset_id = NEW.id),
    'whether an asset is GMP-critical is changed only through change control before qualification', 'record_locked');
  IF NEW.status <> OLD.status THEN
    PERFORM quality.need(quality.filled(NEW.status_reason, 5), 'record why the asset''s status changes');
    IF NEW.status = 'active' THEN  -- back into use (F1)
      PERFORM quality.need(NOT EXISTS (SELECT 1 FROM eng.work_order w WHERE w.asset_id = NEW.id
          AND (w.status IN ('in_progress', 'done') OR (w.status = 'open' AND w.kind = 'breakdown'))),
        'work on the asset is finished and verified before it returns to service', 'work_open');
      IF NEW.gmp_critical THEN
        PERFORM quality.need(me IS DISTINCT FROM OLD.status_by, 'a GMP-critical asset is returned to service by someone other than who took it out', 'segregation_of_duties');
        PERFORM quality.need(quality.signed(NEW.release_signature, 'released', 'eng.asset', NEW.id),
          'returning a GMP-critical asset to service needs a signature', 'signature_needed');
      END IF;
    ELSIF NEW.status = 'retired' THEN  -- (F8)
      PERFORM quality.need(NOT EXISTS (SELECT 1 FROM eng.work_order w WHERE w.asset_id = NEW.id AND w.status IN ('open', 'in_progress', 'done')),
        'finish or cancel the open work before the asset is retired', 'work_open');
      PERFORM quality.need(NOT EXISTS (SELECT 1 FROM eng.asset p WHERE p.parent_id = NEW.id AND p.status <> 'retired'),
        'its parts are retired or moved to another asset first', 'parts_open');
    END IF;
    NEW.status_by := me; NEW.status_at := clock_timestamp();
  ELSE
    PERFORM quality.need(NEW.status_by IS NOT DISTINCT FROM OLD.status_by AND NEW.release_signature IS NOT DISTINCT FROM OLD.release_signature,
      'who changed the status stays as recorded', 'record_locked');
  END IF;
  RETURN NEW;
END $$;
CREATE FUNCTION eng.asset_after() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.status = 'retired' AND OLD.status <> 'retired' THEN
    UPDATE eng.pm_plan SET active = false WHERE asset_id = NEW.id AND active;
    UPDATE eng.cleaning_plan SET active = false WHERE asset_id = NEW.id AND active;
  END IF;
  IF OLD.area_id IS NOT NULL AND NEW.area_id IS DISTINCT FROM OLD.area_id AND NEW.gmp_critical
     AND EXISTS (SELECT 1 FROM eng.qualification q WHERE q.asset_id = NEW.id AND q.status = 'approved') THEN
    PERFORM eng.raise_impact(NEW.id, 'move', NULL, NULL, 'Moved from ' || eng.area_path(OLD.area_id) || ' to '
      || coalesce(eng.area_path(NEW.area_id), 'no area'), current_date, NULL, true);
  END IF;
  RETURN NULL;
END $$;

CREATE FUNCTION eng.area_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE ranks text[] := ARRAY['site', 'building', 'floor', 'room'];
BEGIN
  PERFORM quality.need((NEW.kind = 'site') = (NEW.parent_id IS NULL), 'a site stands alone; a building, floor or room is in something', 'area_order');
  PERFORM quality.need(NEW.parent_id IS NULL OR (SELECT array_position(ranks, p.kind) < array_position(ranks, NEW.kind) FROM eng.area p WHERE p.id = NEW.parent_id),
    'a room is in a floor, building or site, a floor in a building or site, a building in a site', 'area_order');
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.created_by = core.current_user_id(), 'an area is registered in the signed-in person''s name');
    RETURN NEW;
  END IF;
  PERFORM quality.need(NEW.code = OLD.code AND NEW.kind = OLD.kind, 'the code and kind of an area stay the same', 'record_locked');
  PERFORM quality.need(NEW.active OR NOT OLD.active OR NOT (EXISTS (SELECT 1 FROM eng.area c WHERE c.parent_id = NEW.id AND c.active)
      OR EXISTS (SELECT 1 FROM eng.asset x WHERE x.area_id = NEW.id AND x.status <> 'retired')),
    'an area with assets or other areas in it stays in use', 'area_in_use');
  RETURN NEW;
END $$;

CREATE FUNCTION eng.standard_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.created_by = core.current_user_id(), 'a standard is registered in the signed-in person''s name');
    NEW.status := 'active';
    RETURN NEW;
  END IF;
  PERFORM quality.need(NEW.number = OLD.number, 'the number stays the same', 'record_locked');
  PERFORM quality.need(NEW.status = OLD.status OR quality.filled(NEW.status_reason, 5), 'record why the standard''s status changes');
  RETURN NEW;
END $$;

-- Rows that are only added: certificates, labour, checks.
CREATE FUNCTION eng.recorded_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  PERFORM quality.need(TG_OP = 'INSERT', 'what was recorded stays as recorded', 'record_locked');
  PERFORM quality.need(NEW.recorded_by = core.current_user_id(), 'recorded in the signed-in person''s name');
  IF TG_TABLE_NAME = 'standard_certificate' THEN
    PERFORM quality.need((SELECT status = 'active' FROM eng.standard WHERE id = NEW.standard_id) AND NEW.calibrated_on <= current_date,
      'the standard is in use and its calibration is done', 'record_locked');
  ELSE
    PERFORM quality.need((SELECT status IN ('in_progress', 'done') FROM eng.work_order WHERE id = NEW.work_order_id), 'hours are recorded once the work has started and before it is verified', 'record_locked');
    PERFORM quality.need(NEW.worked_on <= current_date, 'hours are recorded after the work');
  END IF;
  RETURN NEW;
END $$;

-- 0019's rules on readings and review, with the standard, the provider and the deviation checked as well (F6, F7).
CREATE FUNCTION eng.calibration_source_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'UPDATE' THEN
    PERFORM quality.need((NEW.standard_id, NEW.provider_id, NEW.certificate_ref, NEW.method_ref) IS NOT DISTINCT FROM
      (OLD.standard_id, OLD.provider_id, OLD.certificate_ref, OLD.method_ref), 'the source of a calibration stays as recorded', 'record_locked');
    RETURN NEW;
  END IF;
  PERFORM quality.need(NEW.standard_id IS NOT NULL OR NEW.provider_id IS NOT NULL OR NOT EXISTS (SELECT 1 FROM eng.standard WHERE status = 'active'),
    'name the reference standard, or the outside provider who used their own', 'standard_needed');
  PERFORM quality.need(NEW.standard_id IS NULL OR ((SELECT status = 'active' FROM eng.standard WHERE id = NEW.standard_id)
      AND EXISTS (SELECT 1 FROM eng.standard_certificate c WHERE c.standard_id = NEW.standard_id AND NEW.performed_on BETWEEN c.calibrated_on AND c.valid_until)),
    'the reference standard had no valid certificate on the day of the calibration', 'standard_expired');
  PERFORM quality.need(NEW.provider_id IS NULL OR (stock.supplier_ok(NEW.provider_id) AND quality.filled(NEW.certificate_ref, 2)),
    'an outside provider is an approved supplier and leaves a certificate number', 'provider_not_approved');
  PERFORM quality.need(eng.deviation_ok(NEW.deviation_ref), 'no open or closed deviation has this number', 'deviation_unknown');
  RETURN NEW;
END $$;
CREATE FUNCTION eng.calibration_after() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.result = 'out_of_tolerance' AND (SELECT gmp_critical FROM eng.asset WHERE id = NEW.asset_id) THEN
    PERFORM eng.raise_impact(NEW.asset_id, 'calibration', NEW.id, NEW.number, 'Out of tolerance as found: which results and batches since the last good calibration are affected?',
      NEW.performed_on, (SELECT max(c.performed_on) FROM eng.calibration c WHERE c.asset_id = NEW.asset_id AND c.id <> NEW.id AND c.status = 'approved'
                          AND c.performed_on <= NEW.performed_on), false);
  END IF;
  RETURN NULL;
END $$;

CREATE FUNCTION eng.requirement_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.created_by = core.current_user_id(), 'a requirement is written in the signed-in person''s name');
  ELSE
    PERFORM quality.need(OLD.active AND NOT NEW.active AND (NEW.asset_id, NEW.ref, NEW.text, NEW.critical) = (OLD.asset_id, OLD.ref, OLD.text, OLD.critical),
      'a requirement is ended, not changed; write a new one', 'record_locked');
  END IF;
  RETURN NEW;
END $$;
CREATE FUNCTION eng.test_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE q eng.qualification;
BEGIN
  SELECT * INTO q FROM eng.qualification WHERE id = NEW.qualification_id;
  PERFORM quality.need(q.status = 'draft', 'tests are recorded before QA decides', 'record_locked');
  PERFORM quality.need(NEW.executed_by = core.current_user_id(), 'a test is recorded by the person who did it');
  PERFORM quality.need(NEW.requirement_id IS NULL OR (SELECT asset_id = q.asset_id FROM eng.requirement WHERE id = NEW.requirement_id), 'the requirement is one of this asset');
  PERFORM quality.need(eng.deviation_ok(NEW.deviation_ref), 'no open or closed deviation has this number', 'deviation_unknown');
  PERFORM quality.need(TG_OP = 'INSERT' OR (NEW.qualification_id = OLD.qualification_id AND NEW.title = OLD.title AND NEW.criterion = OLD.criterion
    AND NEW.requirement_id IS NOT DISTINCT FROM OLD.requirement_id), 'the test and its criterion stay as written', 'record_locked');
  RETURN NEW;
END $$;
CREATE FUNCTION eng.qualification_tests_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NOT EXISTS (SELECT 1 FROM unnest(NEW.deviations) d WHERE NOT eng.deviation_ok(d)), 'one of these deviation numbers is not in the register', 'deviation_unknown');
  ELSIF NEW.status = 'approved' AND OLD.status = 'draft' THEN
    PERFORM quality.need(NOT EXISTS (SELECT 1 FROM eng.qualification_test t WHERE t.qualification_id = NEW.id AND t.outcome = 'fail' AND NOT quality.filled(t.deviation_ref)),
      'a failed test names its deviation before the record is approved', 'test_without_deviation');
    PERFORM quality.need(NEW.outcome <> 'pass' OR NOT EXISTS (SELECT 1 FROM eng.qualification_test t WHERE t.qualification_id = NEW.id AND t.outcome = 'fail'),
      'a record with a failed test is not approved as a clean pass', 'test_failed');
  END IF;
  RETURN NEW;
END $$;

CREATE FUNCTION eng.impact_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id();
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.raised_by = me, 'an assessment is asked for in the signed-in person''s name');
    PERFORM quality.need((SELECT status <> 'retired' FROM eng.asset WHERE id = NEW.asset_id), 'the asset is in the register and not retired');
    NEW.status := 'open';
    RETURN NEW;
  END IF;
  PERFORM quality.need(OLD.status <> 'closed', 'a closed assessment stays as it is', 'record_locked');
  PERFORM quality.need((NEW.number, NEW.asset_id, NEW.source, NEW.description, NEW.event_on, NEW.blocks_use, NEW.raised_by) = (OLD.number, OLD.asset_id, OLD.source, OLD.description, OLD.event_on, OLD.blocks_use, OLD.raised_by)
    AND (NEW.source_id, NEW.source_ref, NEW.affected_from) IS NOT DISTINCT FROM (OLD.source_id, OLD.source_ref, OLD.affected_from), 'what happened stays as recorded', 'record_locked');
  IF OLD.status = 'open' AND NEW.status = 'assessed' THEN
    PERFORM quality.need(NEW.assessed_by = me AND quality.filled(NEW.assessment, 10) AND NEW.conclusion IS NOT NULL, 'record the assessment and what follows from it');
    PERFORM quality.need(NEW.conclusion NOT IN ('recalibrate', 'both') OR (SELECT calibration_days IS NOT NULL FROM eng.asset WHERE id = NEW.asset_id), 'the asset has no calibration interval, so it cannot be recalibrated', 'not_calibrated');
    PERFORM quality.need(eng.deviation_ok(NEW.deviation_ref), 'no open or closed deviation has this number', 'deviation_unknown');
    NEW.assessed_at := clock_timestamp(); NEW.return_reason := NULL;
  ELSIF OLD.status = 'assessed' AND NEW.status = 'open' THEN
    PERFORM quality.need(me <> OLD.assessed_by AND quality.filled(NEW.return_reason, 5), 'QA returns the assessment with a reason', 'segregation_of_duties');
    NEW.assessed_by := NULL; NEW.assessed_at := NULL;
  ELSIF OLD.status = 'assessed' AND NEW.status = 'closed' THEN
    PERFORM quality.need(NEW.closed_by = me AND me <> OLD.assessed_by, 'QA closes the assessment, not the assessor', 'segregation_of_duties');
    PERFORM quality.need((NEW.assessment, NEW.conclusion, NEW.batches) = (OLD.assessment, OLD.conclusion, OLD.batches), 'QA closes what was assessed', 'record_locked');
    PERFORM quality.need(quality.signed(NEW.signature_id, 'approved', 'eng.impact', NEW.id), 'closing needs a signature');
    NEW.closed_at := clock_timestamp();
  ELSE
    RAISE EXCEPTION 'an assessment cannot go from % to %', OLD.status, NEW.status USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END $$;

CREATE OR REPLACE FUNCTION eng.work_order_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id();
DECLARE critical boolean;
BEGIN
  SELECT gmp_critical INTO critical FROM eng.asset WHERE id = NEW.asset_id;
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.requested_by = me, 'work is requested in the signed-in person''s name');
    PERFORM quality.need(NEW.failed_at IS NULL OR NEW.failed_at <= clock_timestamp(), 'the failure has happened');
    PERFORM quality.need((SELECT status <> 'retired' FROM eng.asset WHERE id = NEW.asset_id), 'a retired asset gets no work', 'record_locked');
    PERFORM quality.need(NEW.pm_plan_id IS NULL OR (SELECT asset_id = NEW.asset_id AND active FROM eng.pm_plan WHERE id = NEW.pm_plan_id),
      'the maintenance plan is the asset''s and in use');
    PERFORM quality.need(eng.change_ok(NEW.change_ref, false), 'no change request has this number', 'change_unknown');
    NEW.status := 'open';
    IF NEW.pm_plan_id IS NOT NULL THEN
      SELECT next_due, p.planned_hours, p.permit_needed INTO NEW.due_on, NEW.planned_hours, NEW.permit_needed FROM eng.pm_plan p WHERE p.id = NEW.pm_plan_id;
    END IF;
    RETURN NEW;
  END IF;
  PERFORM quality.need(OLD.status NOT IN ('verified', 'cancelled'), 'finished work stays as it is', 'record_locked');
  PERFORM quality.need(NEW.asset_id = OLD.asset_id AND NEW.kind = OLD.kind AND NEW.description = OLD.description
    AND NEW.failed_at IS NOT DISTINCT FROM OLD.failed_at AND NEW.requested_by = OLD.requested_by
    AND NEW.change_ref IS NOT DISTINCT FROM OLD.change_ref, 'the request stays as made', 'record_locked');
  PERFORM quality.need(NEW.contractor_id IS NOT DISTINCT FROM OLD.contractor_id OR NEW.contractor_id IS NULL OR stock.supplier_ok(NEW.contractor_id),
    'the contractor is an approved supplier', 'provider_not_approved');
  IF NEW.status = OLD.status THEN
    PERFORM quality.need(NOT NEW.on_hold OR (NEW.status IN ('open', 'in_progress') AND quality.filled(NEW.hold_reason, 5)), 'open work is put on hold with a reason');
    NEW.held_since := CASE WHEN NOT NEW.on_hold THEN NULL WHEN OLD.on_hold THEN OLD.held_since ELSE clock_timestamp() END;
    IF (NEW.planned_on, NEW.due_on, NEW.assigned_to, NEW.planned_hours, NEW.permit_needed, NEW.contractor_id) IS DISTINCT FROM
       (OLD.planned_on, OLD.due_on, OLD.assigned_to, OLD.planned_hours, OLD.permit_needed, OLD.contractor_id) THEN
      PERFORM quality.need(NEW.status IN ('open', 'in_progress') AND NEW.planned_by = me, 'open work is planned in the planner''s name');
      PERFORM quality.need(OLD.status = 'open' OR NEW.permit_needed OR NOT OLD.permit_needed, 'a permit needed for work that has started stays needed', 'permit_needed');
      NEW.planned_at := clock_timestamp();
    END IF;
    RETURN NEW;
  END IF;
  PERFORM quality.need(NOT OLD.on_hold OR NEW.status = 'cancelled', 'take the work off hold first', 'on_hold');
  IF OLD.status = 'open' AND NEW.status = 'in_progress' THEN
    PERFORM quality.need(OLD.assigned_to IS NULL OR NEW.assigned_to = OLD.assigned_to, 'the work is assigned to someone else; the planner can change that', 'assigned_to_other');
    PERFORM quality.need(OLD.kind <> 'modification' OR eng.change_ok(OLD.change_ref, true), 'the change is not approved yet', 'change_not_approved');
    PERFORM quality.need(NOT OLD.permit_needed OR EXISTS (SELECT 1 FROM eng.permit p WHERE p.work_order_id = OLD.id AND p.status = 'issued'
      AND clock_timestamp() BETWEEN p.valid_from AND p.valid_to), 'this work needs a permit that is issued and valid now', 'permit_needed');
    NEW.started_at := clock_timestamp();
  ELSIF OLD.status = 'in_progress' AND NEW.status = 'done' THEN
    PERFORM quality.need(NEW.performed_by = me AND quality.filled(NEW.work_done, 10) AND NEW.gmp_impact IS NOT NULL,
      'record the work done and whether it affects GMP');
    PERFORM quality.need(OLD.kind <> 'breakdown' OR quality.filled(NEW.failure_cause, 3), 'record the cause of the breakdown');
    PERFORM quality.need(NOT EXISTS (SELECT 1 FROM eng.work_check c WHERE c.work_order_id = OLD.id AND c.result IS NULL), 'answer every item of the checklist', 'checklist_open');
    PERFORM quality.need(NOT EXISTS (SELECT 1 FROM eng.permit p WHERE p.work_order_id = OLD.id AND p.status = 'issued'), 'the permit is closed and every lock removed before the work is done', 'permit_open');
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
    -- (F5) what was opened or taken apart is finished and verified, and a reported breakdown is judged by someone else
    PERFORM quality.need(NOT critical OR OLD.status = 'open', 'work that has started on a GMP-critical asset is finished and verified, not cancelled', 'work_started');
    PERFORM quality.need(NOT critical OR OLD.kind <> 'breakdown' OR me <> OLD.requested_by,
      'a breakdown of a GMP-critical asset is cancelled by someone other than who reported it', 'segregation_of_duties');
    PERFORM quality.need(NOT EXISTS (SELECT 1 FROM eng.permit p WHERE p.work_order_id = OLD.id AND p.status = 'issued'), 'the permit is closed first', 'permit_open');
    NEW.on_hold := false;
  ELSE
    RAISE EXCEPTION 'a work order cannot go from % to %', OLD.status, NEW.status USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END $$;

-- The checklist of the plan is copied, so that a later change of the plan leaves the order as it was.
CREATE FUNCTION eng.work_order_created() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  INSERT INTO eng.work_check (work_order_id, seq, item)
  SELECT NEW.id, c.seq, c.item FROM eng.pm_plan p, unnest(p.checklist) WITH ORDINALITY c (item, seq) WHERE p.id = NEW.pm_plan_id;
  RETURN NULL;
END $$;
-- (F3) Verified work that affects GMP, and every modification, is assessed before the asset is used again.
CREATE FUNCTION eng.work_order_impact() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.status = 'verified' AND OLD.status <> 'verified' AND (NEW.gmp_impact OR NEW.kind = 'modification')
     AND (SELECT gmp_critical FROM eng.asset WHERE id = NEW.asset_id) THEN
    PERFORM eng.raise_impact(NEW.asset_id, CASE NEW.kind WHEN 'modification' THEN 'modification' ELSE 'work' END, NEW.id, NEW.number,
      left(NEW.work_done, 1000), (NEW.completed_at AT TIME ZONE 'UTC')::date, NULL, true);
  END IF;
  RETURN NULL;
END $$;
CREATE FUNCTION eng.work_check_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.result IS NULL AND (SELECT status = 'open' FROM eng.work_order WHERE id = NEW.work_order_id), 'a checklist comes from the plan', 'record_locked');
    RETURN NEW;
  END IF;
  PERFORM quality.need((NEW.work_order_id, NEW.seq, NEW.item) = (OLD.work_order_id, OLD.seq, OLD.item), 'the item stays as planned', 'record_locked');
  PERFORM quality.need((SELECT status = 'in_progress' FROM eng.work_order WHERE id = NEW.work_order_id), 'the checklist is answered while the work is in progress', 'record_locked');
  PERFORM quality.need(NEW.done_by = core.current_user_id() AND NEW.result IS NOT NULL, 'an item is answered by the person who checked it');
  PERFORM quality.need(NEW.result = 'ok' OR quality.filled(NEW.remark, 3), 'say what was not in order, or why it does not apply', 'remark_needed');
  NEW.done_at := clock_timestamp();
  RETURN NEW;
END $$;

CREATE FUNCTION eng.permit_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id();
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.requested_by = me, 'a permit is asked for in the signed-in person''s name');
    PERFORM quality.need((SELECT status IN ('open', 'in_progress') FROM eng.work_order WHERE id = NEW.work_order_id), 'a permit is for open work', 'record_locked');
    NEW.status := 'requested';
    RETURN NEW;
  END IF;
  PERFORM quality.need((NEW.number, NEW.work_order_id, NEW.kind, NEW.hazards, NEW.precautions, NEW.isolations, NEW.valid_from, NEW.valid_to, NEW.requested_by)
    = (OLD.number, OLD.work_order_id, OLD.kind, OLD.hazards, OLD.precautions, OLD.isolations, OLD.valid_from, OLD.valid_to, OLD.requested_by), 'a permit stays as written; ask for a new one', 'record_locked');
  IF OLD.status = 'requested' AND NEW.status IN ('issued', 'refused') THEN
    PERFORM quality.need(NEW.issued_by = me AND me <> OLD.requested_by, 'a permit is issued by someone other than who asked for it', 'segregation_of_duties');
    PERFORM quality.need(NEW.status = 'refused' OR (OLD.valid_to > clock_timestamp() AND quality.signed(NEW.signature_id, 'approved', 'eng.permit', NEW.id)), 'a permit is issued with a signature, before its time is over');
    PERFORM quality.need(NEW.status = 'issued' OR quality.filled(NEW.refuse_reason, 5), 'record why the permit is refused');
    NEW.issued_at := clock_timestamp();
  ELSIF OLD.status = 'issued' AND NEW.status = 'closed' THEN
    PERFORM quality.need(NEW.closed_by = me AND me <> OLD.requested_by AND quality.filled(NEW.close_note, 5), 'the permit is closed by someone other than who asked for it, who records that the place is safe', 'segregation_of_duties');
    NEW.closed_at := clock_timestamp();
  ELSE
    RAISE EXCEPTION 'a permit cannot go from % to %', OLD.status, NEW.status USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END $$;

CREATE FUNCTION eng.part_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.created_by = core.current_user_id(), 'a spare part is named in the signed-in person''s name');
  ELSE
    PERFORM quality.need(OLD.active AND NOT NEW.active AND (NEW.asset_id, NEW.material_id, NEW.quantity) = (OLD.asset_id, OLD.material_id, OLD.quantity), 'a spare part is taken off the list, not changed', 'record_locked');
  END IF;
  RETURN NEW;
END $$;
CREATE FUNCTION eng.cleaning_plan_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.created_by = core.current_user_id() AND (SELECT status <> 'retired' FROM eng.asset WHERE id = NEW.asset_id), 'cleaning is planned in the signed-in person''s name, for an asset in use');
  ELSE
    PERFORM quality.need(OLD.active AND NOT NEW.active AND (NEW.asset_id, NEW.cleaning_type, NEW.every_hours, NEW.starts_at, NEW.sop_ref, NEW.hold_hours)
      = (OLD.asset_id, OLD.cleaning_type, OLD.every_hours, OLD.starts_at, OLD.sop_ref, OLD.hold_hours), 'a cleaning plan is ended, not changed; make a new one', 'record_locked');
  END IF;
  RETURN NEW;
END $$;
CREATE FUNCTION eng.document_link_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.linked_by = core.current_user_id(), 'a document is linked in the signed-in person''s name');
  ELSE
    PERFORM quality.need(OLD.active AND NOT NEW.active AND NEW.document_id = OLD.document_id AND NEW.subject = OLD.subject AND NEW.role = OLD.role
      AND NEW.subject_id IS NOT DISTINCT FROM OLD.subject_id, 'a link is ended, not changed', 'record_locked');
  END IF;
  RETURN NEW;
END $$;

-- Rules added beside those of 0020: the origin of a reading, deviation numbers, waste and pest contractors (F6, F9).
CREATE FUNCTION eng.result_source_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  PERFORM quality.need(TG_OP = 'INSERT' OR NEW.source = OLD.source, 'where a reading came from stays as recorded', 'record_locked');
  PERFORM quality.need(TG_OP = 'INSERT' OR NEW.deviation_ref IS NOT DISTINCT FROM OLD.deviation_ref OR eng.deviation_ok(NEW.deviation_ref), 'no open or closed deviation has this number', 'deviation_unknown');
  RETURN NEW;
END $$;
CREATE FUNCTION eng.contractor_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF TG_TABLE_NAME = 'waste' THEN
    IF TG_OP = 'UPDATE' AND NEW.status = 'handed_over' AND OLD.status = 'stored' THEN
      IF NEW.contractor_id IS NOT NULL THEN
        SELECT name INTO NEW.contractor FROM quality.supplier WHERE id = NEW.contractor_id;
      END IF;
      PERFORM quality.need(NEW.contractor_id IS NULL OR stock.supplier_ok(NEW.contractor_id), 'the supplier register does not show this contractor as approved', 'provider_not_approved');
      PERFORM quality.need(NEW.contractor_id IS NOT NULL OR NOT EXISTS (SELECT 1 FROM quality.supplier s WHERE lower(btrim(s.name)) = lower(btrim(NEW.contractor)) AND s.status NOT IN ('approved', 'conditional')),
        'the supplier register does not show this contractor as approved', 'provider_not_approved');
    ELSIF TG_OP = 'UPDATE' THEN
      PERFORM quality.need(NEW.contractor_id IS NOT DISTINCT FROM OLD.contractor_id, 'the contractor stays as recorded', 'record_locked');
    END IF;
  ELSE
    PERFORM quality.need(NEW.contractor_id IS NULL OR stock.supplier_ok(NEW.contractor_id), 'the supplier register does not show this contractor as approved', 'provider_not_approved');
  END IF;
  RETURN NEW;
END $$;

CREATE TRIGGER asset_after AFTER UPDATE ON eng.asset FOR EACH ROW EXECUTE FUNCTION eng.asset_after();
CREATE TRIGGER area_guard BEFORE INSERT OR UPDATE ON eng.area FOR EACH ROW EXECUTE FUNCTION eng.area_guard();
CREATE TRIGGER standard_guard BEFORE INSERT OR UPDATE ON eng.standard FOR EACH ROW EXECUTE FUNCTION eng.standard_guard();
CREATE TRIGGER certificate_guard BEFORE INSERT OR UPDATE ON eng.standard_certificate FOR EACH ROW EXECUTE FUNCTION eng.recorded_guard();
CREATE TRIGGER labour_guard BEFORE INSERT OR UPDATE ON eng.labour FOR EACH ROW EXECUTE FUNCTION eng.recorded_guard();
CREATE TRIGGER calibration_source_guard BEFORE INSERT OR UPDATE ON eng.calibration FOR EACH ROW EXECUTE FUNCTION eng.calibration_source_guard();
CREATE TRIGGER calibration_after AFTER INSERT ON eng.calibration FOR EACH ROW EXECUTE FUNCTION eng.calibration_after();
CREATE TRIGGER requirement_guard BEFORE INSERT OR UPDATE ON eng.requirement FOR EACH ROW EXECUTE FUNCTION eng.requirement_guard();
CREATE TRIGGER test_guard BEFORE INSERT OR UPDATE ON eng.qualification_test FOR EACH ROW EXECUTE FUNCTION eng.test_guard();
CREATE TRIGGER qualification_tests_guard BEFORE INSERT OR UPDATE ON eng.qualification FOR EACH ROW EXECUTE FUNCTION eng.qualification_tests_guard();
CREATE TRIGGER impact_guard BEFORE INSERT OR UPDATE ON eng.impact FOR EACH ROW EXECUTE FUNCTION eng.impact_guard();
CREATE TRIGGER work_order_created AFTER INSERT ON eng.work_order FOR EACH ROW WHEN (NEW.pm_plan_id IS NOT NULL) EXECUTE FUNCTION eng.work_order_created();
CREATE TRIGGER work_order_impact AFTER UPDATE ON eng.work_order FOR EACH ROW EXECUTE FUNCTION eng.work_order_impact();
CREATE TRIGGER work_check_guard BEFORE INSERT OR UPDATE ON eng.work_check FOR EACH ROW EXECUTE FUNCTION eng.work_check_guard();
CREATE TRIGGER permit_guard BEFORE INSERT OR UPDATE ON eng.permit FOR EACH ROW EXECUTE FUNCTION eng.permit_guard();
CREATE TRIGGER part_guard BEFORE INSERT OR UPDATE ON eng.asset_part FOR EACH ROW EXECUTE FUNCTION eng.part_guard();
CREATE TRIGGER cleaning_plan_guard BEFORE INSERT OR UPDATE ON eng.cleaning_plan FOR EACH ROW EXECUTE FUNCTION eng.cleaning_plan_guard();
CREATE TRIGGER document_link_guard BEFORE INSERT OR UPDATE ON eng.document_link FOR EACH ROW EXECUTE FUNCTION eng.document_link_guard();
CREATE TRIGGER result_source_guard BEFORE INSERT OR UPDATE ON eng.monitoring_result FOR EACH ROW EXECUTE FUNCTION eng.result_source_guard();
CREATE TRIGGER waste_contractor_guard BEFORE INSERT OR UPDATE ON eng.waste FOR EACH ROW EXECUTE FUNCTION eng.contractor_guard();
CREATE TRIGGER pest_contractor_guard BEFORE INSERT ON eng.pest_check FOR EACH ROW EXECUTE FUNCTION eng.contractor_guard();

-- ---- notifications: two more events that people and other systems can be told about ----------------------------
DO $$
DECLARE c record;
BEGIN
  FOR c IN SELECT conrelid::regclass AS tbl, conname, pg_get_constraintdef(oid) AS def FROM pg_constraint
            WHERE conrelid IN ('integration.webhook'::regclass, 'integration.notify_rule'::regclass) AND contype = 'c' AND pg_get_constraintdef(oid) LIKE '%excursion.action%' LOOP
    EXECUTE format('ALTER TABLE %s DROP CONSTRAINT %I', c.tbl, c.conname);
    EXECUTE format('ALTER TABLE %s ADD CONSTRAINT %I %s', c.tbl, c.conname,
                   replace(c.def, '''excursion.action''::text', '''excursion.action''::text, ''asset.breakdown''::text, ''calibration.failed''::text'));
  END LOOP;
END
$$;
CREATE FUNCTION integration.on_engineering() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, integration, core, eng AS $$
DECLARE a record;
BEGIN
  SELECT x.number, x.gmp_critical INTO a FROM eng.asset x WHERE x.id = NEW.asset_id;
  IF a.gmp_critical AND TG_TABLE_NAME = 'work_order' THEN
    PERFORM integration.emit('asset.breakdown', jsonb_build_object('record', 'work_order', 'id', NEW.id, 'number', NEW.number, 'asset', a.number, 'at', clock_timestamp()));
  ELSIF a.gmp_critical THEN
    PERFORM integration.emit('calibration.failed', jsonb_build_object('record', 'calibration', 'id', NEW.id, 'number', NEW.number, 'asset', a.number, 'at', clock_timestamp()));
  END IF;
  RETURN NULL;
END $$;
CREATE TRIGGER emit_events AFTER INSERT ON eng.work_order FOR EACH ROW WHEN (NEW.kind = 'breakdown') EXECUTE FUNCTION integration.on_engineering();
CREATE TRIGGER emit_events AFTER INSERT ON eng.calibration FOR EACH ROW WHEN (NEW.result = 'out_of_tolerance') EXECUTE FUNCTION integration.on_engineering();
REVOKE ALL ON FUNCTION integration.on_engineering() FROM PUBLIC;

-- ---- row security, audit trail, no deletion, rights ------------------------------------------------------------
DO $$
DECLARE t text; f text;
BEGIN
  FOREACH t IN ARRAY ARRAY['area', 'standard', 'standard_certificate', 'requirement', 'qualification_test', 'impact', 'labour', 'work_check', 'permit',
                           'asset_part', 'cleaning_plan', 'document_link'] LOOP
    PERFORM core.enable_tenant_rls(('eng.' || t)::regclass);
    EXECUTE format('CREATE TRIGGER audit_capture AFTER INSERT OR UPDATE ON eng.%I FOR EACH ROW EXECUTE FUNCTION audit.capture(%L, %L)', t, 'reason', 'id');
    EXECUTE format('CREATE TRIGGER no_delete BEFORE DELETE ON eng.%I FOR EACH ROW EXECUTE FUNCTION core.forbid_delete()', t);
    EXECUTE format('GRANT SELECT, INSERT, UPDATE ON eng.%I TO ardva_app', t);
    EXECUTE format('GRANT SELECT ON eng.%I TO ardva_reporting', t);
  END LOOP;
  FOREACH t IN ARRAY ARRAY['area', 'standard', 'qualification_test', 'impact', 'permit', 'cleaning_plan'] LOOP
    EXECUTE format('CREATE TRIGGER touch BEFORE UPDATE ON eng.%I FOR EACH ROW EXECUTE FUNCTION core.touch_row()', t);
  END LOOP;
  FOR f IN SELECT p.oid::regprocedure::text FROM pg_proc p WHERE p.pronamespace = 'eng'::regnamespace AND p.prorettype = 'trigger'::regtype LOOP
    EXECUTE format('REVOKE ALL ON FUNCTION %s FROM PUBLIC', f);
  END LOOP;
END
$$;
GRANT EXECUTE ON FUNCTION eng.area_path(uuid), eng.quality_on(), eng.deviation_ok(text), eng.change_ok(text, boolean), eng.standard_valid_until(uuid),
  eng.cleaning_due(eng.cleaning_plan), eng.blocks(uuid), eng.warnings(uuid), eng.condition(text[], text[]) TO ardva_app, ardva_reporting;
GRANT EXECUTE ON FUNCTION eng.raise_impact(uuid, text, uuid, text, text, date, date, boolean) TO ardva_app;
GRANT EXECUTE ON FUNCTION stock.supplier_ok(uuid) TO ardva_app, ardva_reporting;
