-- 0022_governance.sql
-- Data analytics, second part (schema gov): computerised systems, the data integrity programme, the validation
-- master plan, the AI and model register, and file-import integrations.
--   system            computerised systems with GAMP category, validation date and periodic review interval
--   system_review     periodic reviews of a system, approved by QA with a signature; the next review follows
--   at_review         audit trail reviews planned for a period and recorded with a signature by the reviewer;
--                     issues found name their deviation
--   alcoa_assessment  ALCOA+ assessments of a system (nine principles), approved by QA with a signature
--   vmp_item          the validation master plan: what is validated, when, and when revalidation is due
--   ai_model          the AI register: intended use, version, validation, acceptance threshold; a model used in a
--                     GMP decision must be fixed (non-learning) and validated, and QA approves its use with a
--                     signature (draft EU GMP Annex 22); a new version is a new entry
--   ai_monitoring     monthly performance of a model; the database decides within threshold or a drift alert;
--                     alerts are closed by QA with a note
--   import_run        a file imported from building management, SCADA or ERP, with its SHA-256; the same file is
--                     never imported twice; rows that fail are listed with the reason
-- Run as ardva_owner.

INSERT INTO platform.permission (code, module_code, description) VALUES
  ('system.manage',      'analytics', 'Keep the computerised systems register and the validation master plan'),
  ('di.review',          'analytics', 'Record audit trail reviews, periodic reviews and ALCOA+ assessments'),
  ('gov.approve',        'analytics', 'Approve periodic reviews, ALCOA+ assessments and the use of AI models (QA)'),
  ('ai.manage',          'analytics', 'Register AI models and record their monitoring (model owner)'),
  ('integration.import', 'analytics', 'Import files from building management, SCADA and ERP');

INSERT INTO platform.role_template (code, name, description, permissions, module_code) VALUES
  ('validation_lead', 'Validation lead', 'Keeps the systems register and the validation master plan; records data integrity reviews',
     ARRAY['analytics.read', 'system.manage', 'di.review'], 'analytics'),
  ('qa_governance', 'QA governance approver', 'Approves periodic reviews, ALCOA+ assessments and the use of AI models',
     ARRAY['analytics.read', 'gov.approve'], 'analytics'),
  ('model_owner', 'Model owner', 'Registers AI models and records their monitoring', ARRAY['analytics.read', 'ai.manage'], 'analytics'),
  ('integration_operator', 'Integration operator', 'Imports files from building management, SCADA and ERP',
     ARRAY['analytics.read', 'integration.import'], 'analytics');

CREATE SCHEMA gov AUTHORIZATION ardva_owner;

CREATE TABLE gov.system (
  id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id       uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  code            text NOT NULL CHECK (code ~ '^[A-Z0-9][A-Z0-9-]{1,29}$'),
  name            text NOT NULL CHECK (length(btrim(name)) >= 2),
  gamp_category   smallint NOT NULL CHECK (gamp_category IN (1, 3, 4, 5)),
  gxp             boolean NOT NULL,
  owner_id        uuid NOT NULL REFERENCES core.app_user (id),
  validated_on    date,
  review_months   smallint NOT NULL CHECK (review_months BETWEEN 6 AND 60),
  at_review_months smallint CHECK (at_review_months BETWEEN 1 AND 24),
  status          text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'retired')),
  created_by      uuid NOT NULL REFERENCES core.app_user (id),
  updated_at      timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version     integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, code),
  CHECK (NOT gxp OR at_review_months IS NOT NULL)
);

CREATE TABLE gov.system_review (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id     uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  system_id     uuid NOT NULL REFERENCES gov.system (id),
  reviewed_on   date NOT NULL,
  outcome       text NOT NULL CHECK (outcome IN ('remains_validated', 'actions_needed', 'revalidate')),
  summary       text NOT NULL CHECK (length(btrim(summary)) >= 10),
  change_ref    text,
  reviewed_by   uuid NOT NULL REFERENCES core.app_user (id),
  status        text NOT NULL DEFAULT 'recorded' CHECK (status IN ('recorded', 'approved')),
  approved_by   uuid REFERENCES core.app_user (id),
  approved_at   timestamptz,
  signature_id  uuid REFERENCES core.e_signature (id),
  updated_at    timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version   integer NOT NULL DEFAULT 1,
  CHECK (outcome = 'remains_validated' OR change_ref IS NOT NULL)
);

CREATE TABLE gov.at_review (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id     uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  system_id     uuid NOT NULL REFERENCES gov.system (id),
  period_from   date NOT NULL,
  period_to     date NOT NULL,
  due_date      date NOT NULL,
  status        text NOT NULL DEFAULT 'due' CHECK (status IN ('due', 'done')),
  done_on       date,
  outcome       text CHECK (outcome IN ('no_issues', 'issues_found')),
  findings      text,
  deviation_ref text,
  reviewed_by   uuid REFERENCES core.app_user (id),
  signature_id  uuid REFERENCES core.e_signature (id),
  planned_by    uuid NOT NULL REFERENCES core.app_user (id),
  updated_at    timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version   integer NOT NULL DEFAULT 1,
  CHECK (period_to >= period_from AND due_date >= period_to)
);

CREATE TABLE gov.alcoa_assessment (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id     uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  system_id     uuid NOT NULL REFERENCES gov.system (id),
  assessed_on   date NOT NULL,
  scores        jsonb NOT NULL CHECK (jsonb_typeof(scores) = 'object'),
  actions       text,
  next_due      date NOT NULL,
  assessed_by   uuid NOT NULL REFERENCES core.app_user (id),
  status        text NOT NULL DEFAULT 'recorded' CHECK (status IN ('recorded', 'approved')),
  approved_by   uuid REFERENCES core.app_user (id),
  approved_at   timestamptz,
  signature_id  uuid REFERENCES core.e_signature (id),
  updated_at    timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version   integer NOT NULL DEFAULT 1,
  CHECK (next_due > assessed_on)
);

CREATE TABLE gov.vmp_item (
  id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id          uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  code               text NOT NULL CHECK (code ~ '^[A-Z0-9][A-Z0-9-]{1,29}$'),
  title              text NOT NULL CHECK (length(btrim(title)) >= 3),
  kind               text NOT NULL CHECK (kind IN ('equipment', 'utility', 'facility', 'computer_system', 'process', 'cleaning', 'method')),
  subject_ref        text,
  status             text NOT NULL DEFAULT 'planned' CHECK (status IN ('planned', 'in_progress', 'validated', 'withdrawn')),
  planned_by_date    date,
  validated_on       date,
  report_ref         text,
  revalidation_months smallint CHECK (revalidation_months BETWEEN 6 AND 120),
  created_by         uuid NOT NULL REFERENCES core.app_user (id),
  updated_at         timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version        integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, code),
  CHECK (status <> 'validated' OR (validated_on IS NOT NULL AND report_ref IS NOT NULL))
);

CREATE TABLE gov.ai_model (
  id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id         uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  code              text NOT NULL CHECK (code ~ '^[A-Z0-9][A-Z0-9-]{1,29}$'),
  version           text NOT NULL CHECK (length(btrim(version)) >= 1),
  name              text NOT NULL CHECK (length(btrim(name)) >= 3),
  intended_use      text NOT NULL CHECK (length(btrim(intended_use)) >= 10),
  gmp_use           boolean NOT NULL,
  learning          boolean NOT NULL,
  human_review      boolean NOT NULL,
  generative        boolean NOT NULL DEFAULT false,
  hosting           text NOT NULL,
  metric            text NOT NULL CHECK (length(btrim(metric)) >= 2),
  threshold         numeric NOT NULL,
  higher_is_better  boolean NOT NULL DEFAULT true,
  validation_ref    text,
  validated_on      date,
  status            text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'in_use', 'retired')),
  owner_id          uuid NOT NULL REFERENCES core.app_user (id),
  approved_by       uuid REFERENCES core.app_user (id),
  approved_at       timestamptz,
  signature_id      uuid REFERENCES core.e_signature (id),
  retired_reason    text,
  updated_at        timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version       integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, code, version),
  CHECK (NOT gmp_use OR (NOT learning AND human_review AND NOT generative))
);

CREATE TABLE gov.ai_monitoring (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id    uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  model_id     uuid NOT NULL REFERENCES gov.ai_model (id),
  period       date NOT NULL CHECK (extract(day FROM period) = 1),
  value        numeric NOT NULL,
  sample_size  integer NOT NULL CHECK (sample_size > 0),
  within       boolean NOT NULL,
  recorded_by  uuid NOT NULL REFERENCES core.app_user (id),
  recorded_at  timestamptz NOT NULL DEFAULT clock_timestamp(),
  alert        text NOT NULL DEFAULT 'none' CHECK (alert IN ('none', 'open', 'closed')),
  alert_note   text,
  closed_by    uuid REFERENCES core.app_user (id),
  closed_at    timestamptz,
  updated_at   timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version  integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, model_id, period)
);

CREATE TABLE gov.import_run (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id      uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  number         text NOT NULL,
  source         text NOT NULL CHECK (source IN ('bms_alarms', 'scada_alarms', 'erp_orders')),
  file_name      text NOT NULL,
  sha256         text NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
  rows_total     integer NOT NULL CHECK (rows_total >= 0),
  rows_imported  integer NOT NULL CHECK (rows_imported >= 0),
  rows_rejected  integer NOT NULL CHECK (rows_rejected >= 0),
  rejected       jsonb NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(rejected) = 'array'),
  imported_by    uuid NOT NULL REFERENCES core.app_user (id),
  imported_at    timestamptz NOT NULL DEFAULT clock_timestamp(),
  UNIQUE (tenant_id, number),
  UNIQUE (tenant_id, source, sha256),
  CHECK (rows_imported + rows_rejected = rows_total)
);

-- ---- guards ------------------------------------------------------------------------------------------
CREATE FUNCTION gov.system_review_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id();
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.reviewed_by = me, 'a review is recorded by the reviewer');
    PERFORM quality.need(NEW.reviewed_on <= current_date, 'the review has been done');
    NEW.status := 'recorded';
    RETURN NEW;
  END IF;
  PERFORM quality.need(OLD.status = 'recorded' AND NEW.status = 'approved', 'an approved review stays as it is', 'record_locked');
  PERFORM quality.need(NEW.summary = OLD.summary AND NEW.outcome = OLD.outcome AND NEW.reviewed_on = OLD.reviewed_on,
    'the review stays as recorded', 'record_locked');
  PERFORM quality.need(NEW.approved_by = me AND me <> OLD.reviewed_by, 'QA approves the review, not the reviewer', 'segregation_of_duties');
  PERFORM quality.need(quality.signed(NEW.signature_id, 'approved', 'gov.system_review', NEW.id), 'approval needs a signature');
  NEW.approved_at := clock_timestamp();
  RETURN NEW;
END $$;

CREATE FUNCTION gov.at_review_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id();
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.planned_by = me, 'a review is planned in the signed-in person''s name');
    NEW.status := 'due'; NEW.done_on := NULL; NEW.reviewed_by := NULL;
    RETURN NEW;
  END IF;
  PERFORM quality.need(OLD.status = 'due' AND NEW.status = 'done', 'a recorded audit trail review stays as it is', 'record_locked');
  PERFORM quality.need(NEW.system_id = OLD.system_id AND NEW.period_from = OLD.period_from AND NEW.period_to = OLD.period_to
    AND NEW.due_date = OLD.due_date, 'the plan stays as planned', 'record_locked');
  PERFORM quality.need(NEW.reviewed_by = me AND NEW.outcome IS NOT NULL AND quality.filled(NEW.findings, 5),
    'record what was reviewed and found');
  PERFORM quality.need(NEW.outcome = 'no_issues' OR quality.filled(NEW.deviation_ref), 'issues found name their deviation', 'deviation_needed');
  PERFORM quality.need(quality.signed(NEW.signature_id, 'reviewed', 'gov.at_review', NEW.id), 'the review needs a signature');
  NEW.done_on := current_date;
  RETURN NEW;
END $$;

CREATE FUNCTION gov.alcoa_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id();
DECLARE k text;
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.assessed_by = me, 'an assessment is recorded by the assessor');
    FOREACH k IN ARRAY ARRAY['attributable', 'legible', 'contemporaneous', 'original', 'accurate', 'complete', 'consistent', 'enduring',
                             'available'] LOOP
      PERFORM quality.need(NEW.scores ->> k IN ('met', 'partly', 'not_met'), 'each ALCOA+ principle is scored met, partly or not met');
    END LOOP;
    PERFORM quality.need(NOT EXISTS (SELECT 1 FROM jsonb_each_text(NEW.scores) e WHERE e.value <> 'met') OR quality.filled(NEW.actions, 10),
      'a principle not fully met records the actions');
    NEW.status := 'recorded';
    RETURN NEW;
  END IF;
  PERFORM quality.need(OLD.status = 'recorded' AND NEW.status = 'approved' AND NEW.scores = OLD.scores AND NEW.next_due = OLD.next_due,
    'an assessment stays as recorded', 'record_locked');
  PERFORM quality.need(NEW.approved_by = me AND me <> OLD.assessed_by, 'QA approves the assessment, not the assessor', 'segregation_of_duties');
  PERFORM quality.need(quality.signed(NEW.signature_id, 'approved', 'gov.alcoa_assessment', NEW.id), 'approval needs a signature');
  NEW.approved_at := clock_timestamp();
  RETURN NEW;
END $$;

CREATE FUNCTION gov.model_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id();
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.owner_id = me, 'a model is registered by its owner');
    NEW.status := 'draft';
    RETURN NEW;
  END IF;
  PERFORM quality.need(OLD.status <> 'retired', 'a retired model stays as it is', 'record_locked');
  PERFORM quality.need(OLD.status = 'draft' OR (NEW.version = OLD.version AND NEW.intended_use = OLD.intended_use AND NEW.threshold = OLD.threshold
    AND NEW.learning = OLD.learning AND NEW.gmp_use = OLD.gmp_use AND NEW.validation_ref IS NOT DISTINCT FROM OLD.validation_ref),
    'a model in use changes only as a new version, through change control', 'record_locked');
  IF OLD.status = 'draft' AND NEW.status = 'in_use' THEN
    PERFORM quality.need(NEW.approved_by = me AND me <> OLD.owner_id, 'QA approves the use, not the model owner', 'segregation_of_duties');
    PERFORM quality.need(NOT NEW.gmp_use OR (quality.filled(NEW.validation_ref) AND NEW.validated_on IS NOT NULL),
      'a model in a GMP use is validated first', 'validation_needed');
    PERFORM quality.need(quality.signed(NEW.signature_id, 'approved', 'gov.ai_model', NEW.id), 'approval needs a signature');
    NEW.approved_at := clock_timestamp();
  ELSIF NEW.status = 'retired' THEN
    PERFORM quality.need(quality.filled(NEW.retired_reason, 5), 'record why the model is retired');
  ELSIF NEW.status <> OLD.status THEN
    RAISE EXCEPTION 'a model cannot go from % to %', OLD.status, NEW.status USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END $$;

CREATE FUNCTION gov.monitoring_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id();
DECLARE m gov.ai_model;
BEGIN
  SELECT * INTO m FROM gov.ai_model WHERE id = NEW.model_id;
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.recorded_by = me, 'monitoring is recorded in the signed-in person''s name');
    PERFORM quality.need(m.status = 'in_use', 'monitoring is recorded for a model in use');
    PERFORM quality.need(NEW.period <= current_date, 'the period has started');
    NEW.within := CASE WHEN m.higher_is_better THEN NEW.value >= m.threshold ELSE NEW.value <= m.threshold END;
    NEW.alert := CASE WHEN NEW.within THEN 'none' ELSE 'open' END;
    NEW.recorded_at := clock_timestamp();
    RETURN NEW;
  END IF;
  PERFORM quality.need(NEW.value = OLD.value AND NEW.within = OLD.within AND NEW.period = OLD.period AND NEW.sample_size = OLD.sample_size,
    'monitoring results are never changed', 'record_locked');
  PERFORM quality.need(OLD.alert = 'open' AND NEW.alert = 'closed' AND quality.filled(NEW.alert_note, 10) AND NEW.closed_by = me
    AND me <> m.owner_id, 'QA closes a drift alert with its assessment, not the model owner', 'segregation_of_duties');
  NEW.closed_at := clock_timestamp();
  RETURN NEW;
END $$;

CREATE FUNCTION gov.insert_only() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  PERFORM quality.need(TG_OP = 'INSERT', 'an import record is never changed', 'record_locked');
  PERFORM quality.need(NEW.imported_by = core.current_user_id(), 'a file is imported in the signed-in person''s name');
  NEW.imported_at := clock_timestamp();
  RETURN NEW;
END $$;

CREATE FUNCTION gov.system_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.created_by = core.current_user_id(), 'a system is registered in the signed-in person''s name');
  ELSE
    PERFORM quality.need(NEW.code = OLD.code, 'the system code stays the same', 'record_locked');
  END IF;
  RETURN NEW;
END $$;

CREATE FUNCTION gov.vmp_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.created_by = core.current_user_id(), 'an item is planned in the signed-in person''s name');
  ELSE
    PERFORM quality.need(NEW.code = OLD.code AND NEW.kind = OLD.kind, 'the item stays the same item', 'record_locked');
    PERFORM quality.need(OLD.status <> 'withdrawn', 'a withdrawn item stays as it is', 'record_locked');
  END IF;
  RETURN NEW;
END $$;

-- The next periodic review of a system: from its last approved review, or its validation.
CREATE FUNCTION gov.next_review(s uuid) RETURNS date
LANGUAGE sql STABLE AS $$
  SELECT (coalesce((SELECT max(r.reviewed_on) FROM gov.system_review r WHERE r.system_id = s AND r.status = 'approved'), x.validated_on)
          + make_interval(months => x.review_months))::date
    FROM gov.system x WHERE x.id = s
$$;

CREATE TRIGGER system_guard BEFORE INSERT OR UPDATE ON gov.system FOR EACH ROW EXECUTE FUNCTION gov.system_guard();
CREATE TRIGGER system_review_guard BEFORE INSERT OR UPDATE ON gov.system_review FOR EACH ROW EXECUTE FUNCTION gov.system_review_guard();
CREATE TRIGGER at_review_guard BEFORE INSERT OR UPDATE ON gov.at_review FOR EACH ROW EXECUTE FUNCTION gov.at_review_guard();
CREATE TRIGGER alcoa_guard BEFORE INSERT OR UPDATE ON gov.alcoa_assessment FOR EACH ROW EXECUTE FUNCTION gov.alcoa_guard();
CREATE TRIGGER vmp_guard BEFORE INSERT OR UPDATE ON gov.vmp_item FOR EACH ROW EXECUTE FUNCTION gov.vmp_guard();
CREATE TRIGGER model_guard BEFORE INSERT OR UPDATE ON gov.ai_model FOR EACH ROW EXECUTE FUNCTION gov.model_guard();
CREATE TRIGGER monitoring_guard BEFORE INSERT OR UPDATE ON gov.ai_monitoring FOR EACH ROW EXECUTE FUNCTION gov.monitoring_guard();
CREATE TRIGGER import_guard BEFORE INSERT OR UPDATE ON gov.import_run FOR EACH ROW EXECUTE FUNCTION gov.insert_only();

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['gov.system', 'gov.system_review', 'gov.at_review', 'gov.alcoa_assessment', 'gov.vmp_item', 'gov.ai_model',
                           'gov.ai_monitoring', 'gov.import_run'] LOOP
    PERFORM core.enable_tenant_rls(t::regclass);
    EXECUTE format('CREATE TRIGGER audit_capture AFTER INSERT OR UPDATE ON %s '
                   'FOR EACH ROW EXECUTE FUNCTION audit.capture(%L, %L)', t, 'reason', 'id');
    EXECUTE format('CREATE TRIGGER no_delete BEFORE DELETE ON %s FOR EACH ROW EXECUTE FUNCTION core.forbid_delete()', t);
  END LOOP;
  FOREACH t IN ARRAY ARRAY['gov.system', 'gov.system_review', 'gov.at_review', 'gov.alcoa_assessment', 'gov.vmp_item', 'gov.ai_model',
                           'gov.ai_monitoring'] LOOP
    EXECUTE format('CREATE TRIGGER touch BEFORE UPDATE ON %s FOR EACH ROW EXECUTE FUNCTION core.touch_row()', t);
  END LOOP;
END
$$;

REVOKE ALL ON FUNCTION gov.system_guard(), gov.system_review_guard(), gov.at_review_guard(), gov.alcoa_guard(), gov.vmp_guard(),
  gov.model_guard(), gov.monitoring_guard(), gov.insert_only() FROM PUBLIC;
GRANT USAGE ON SCHEMA gov TO ardva_app, ardva_reporting;
GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA gov TO ardva_app;
GRANT SELECT ON ALL TABLES IN SCHEMA gov TO ardva_reporting;
GRANT EXECUTE ON FUNCTION gov.next_review(uuid) TO ardva_app, ardva_reporting;
