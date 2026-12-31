-- 0029_validation.sql
-- Validation testing in the system (schema val): the client's performance qualification (and any OQ or user
-- acceptance protocol) prepared from the client pack templates, approved by QA, executed step by step with the
-- actual result of each step, failures recorded as test deviations, and closed by QA with a signed report.
--   protocol        the protocol: purpose, scope, acceptance; approved by QA (not the author) before execution
--   script          the test scripts of a protocol, each with its steps and expected results; fixed once approved
--   run             one execution of a script by a tester, in an environment; signed "executed" when complete
--   run_step        the actual result of each step, insert-only: pass, fail or not applicable with the reason
--   test_deviation  a failed step's deviation: impact, cause, resolution, retest; closed by QA with a signature
-- A protocol is closed by QA with its conclusion (accepted or not accepted) only when no test deviation is open and
-- every script's last valid run passed, or failed with every deviation closed without a retest.
-- Run as ardva_owner.

ALTER TABLE core.e_signature DROP CONSTRAINT e_signature_meaning_check;
ALTER TABLE core.e_signature ADD CONSTRAINT e_signature_meaning_check CHECK (meaning IN
  ('authored', 'reviewed', 'approved', 'verified', 'released', 'rejected', 'witnessed', 'trained', 'qualified', 'executed'));

INSERT INTO platform.permission (code, module_code, description) VALUES
  ('val.author',  'analytics', 'Prepare validation protocols (PQ, OQ, user acceptance) and their scripts'),
  ('val.execute', 'analytics', 'Execute validation test scripts and record test deviations'),
  ('val.approve', 'analytics', 'Approve validation protocols, close test deviations and approve the report (QA)');

INSERT INTO platform.role_template (code, name, description, permissions, module_code) VALUES
  ('validation_tester', 'Validation tester', 'Executes test scripts and records the results and test deviations',
     ARRAY['analytics.read', 'val.execute'], 'analytics');
UPDATE platform.role_template SET permissions = permissions || ARRAY['val.author'] WHERE code = 'validation_lead';
UPDATE platform.role_template SET permissions = permissions || ARRAY['val.approve'] WHERE code = 'qa_governance';

CREATE SCHEMA val AUTHORIZATION ardva_owner;

CREATE TABLE val.protocol (
  id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id          uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  number             text NOT NULL,
  kind               text NOT NULL CHECK (kind IN ('IQ', 'OQ', 'PQ', 'UAT')),
  title              text NOT NULL CHECK (length(btrim(title)) >= 5),
  purpose            text NOT NULL CHECK (length(btrim(purpose)) >= 5),
  scope              text NOT NULL CHECK (length(btrim(scope)) >= 5),
  acceptance         text NOT NULL CHECK (length(btrim(acceptance)) >= 5),
  template_code      text,
  template_version   text,
  status             text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'approved', 'closed', 'cancelled')),
  author_id          uuid NOT NULL REFERENCES core.app_user (id),
  created_at         timestamptz NOT NULL DEFAULT clock_timestamp(),
  approved_by        uuid REFERENCES core.app_user (id),
  approved_at        timestamptz,
  approve_signature  uuid REFERENCES core.e_signature (id),
  result             text CHECK (result IN ('accepted', 'not_accepted')),
  conclusion         text,
  closed_by          uuid REFERENCES core.app_user (id),
  closed_at          timestamptz,
  close_signature    uuid REFERENCES core.e_signature (id),
  cancel_reason      text,
  updated_at         timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version        integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, number)
);

CREATE TABLE val.script (
  id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id         uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  protocol_id       uuid NOT NULL REFERENCES val.protocol (id),
  seq               integer NOT NULL CHECK (seq > 0),
  title             text NOT NULL CHECK (length(btrim(title)) >= 3),
  objective         text NOT NULL,
  requirement_refs  text[] NOT NULL DEFAULT '{}',
  risk              text NOT NULL CHECK (risk IN ('H', 'M', 'L')),
  prerequisites     text,
  steps             jsonb NOT NULL CHECK (jsonb_typeof(steps) = 'array' AND jsonb_array_length(steps) BETWEEN 1 AND 60),
  updated_at        timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version       integer NOT NULL DEFAULT 1,
  UNIQUE (protocol_id, seq)
);

CREATE TABLE val.run (
  id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id           uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  script_id           uuid NOT NULL REFERENCES val.script (id),
  run_no              integer NOT NULL,
  tester_id           uuid NOT NULL REFERENCES core.app_user (id),
  environment         text NOT NULL CHECK (length(btrim(environment)) >= 2),
  started_at          timestamptz NOT NULL DEFAULT clock_timestamp(),
  status              text NOT NULL DEFAULT 'in_progress' CHECK (status IN ('in_progress', 'passed', 'failed', 'invalidated')),
  completed_at        timestamptz,
  execute_signature   uuid REFERENCES core.e_signature (id),
  invalidate_reason   text,
  updated_at          timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version         integer NOT NULL DEFAULT 1,
  UNIQUE (script_id, run_no)
);
CREATE UNIQUE INDEX run_one_open ON val.run (script_id) WHERE status = 'in_progress';

CREATE TABLE val.run_step (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id     uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  run_id        uuid NOT NULL REFERENCES val.run (id),
  step_seq      integer NOT NULL,
  actual        text NOT NULL CHECK (length(btrim(actual)) >= 2),
  result        text NOT NULL CHECK (result IN ('pass', 'fail', 'na')),
  evidence_file uuid REFERENCES core.file_object (id),
  recorded_by   uuid NOT NULL REFERENCES core.app_user (id),
  recorded_at   timestamptz NOT NULL DEFAULT clock_timestamp(),
  UNIQUE (run_id, step_seq)
);

CREATE TABLE val.test_deviation (
  id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id           uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  number              text NOT NULL,
  protocol_id         uuid NOT NULL REFERENCES val.protocol (id),
  run_id              uuid NOT NULL REFERENCES val.run (id),
  step_seq            integer NOT NULL,
  description         text NOT NULL CHECK (length(btrim(description)) >= 5),
  classification      text NOT NULL CHECK (classification IN ('minor', 'major', 'critical')),
  impact              text,
  root_cause          text,
  resolution          text,
  retest_required     boolean,
  quality_deviation   text,
  status              text NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'closed')),
  raised_by           uuid NOT NULL REFERENCES core.app_user (id),
  raised_at           timestamptz NOT NULL DEFAULT clock_timestamp(),
  closed_by           uuid REFERENCES core.app_user (id),
  closed_at           timestamptz,
  close_signature     uuid REFERENCES core.e_signature (id),
  updated_at          timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version         integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, number)
);

-- ---- guards ------------------------------------------------------------------------------------------------
CREATE FUNCTION val.protocol_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id(); open_devs integer; unfinished integer;
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.author_id = me, 'a protocol is prepared in the signed-in person''s name');
    NEW.number := NEW.kind || '-' || to_char(clock_timestamp(), 'YYYY') || '-' ||
                  lpad((1 + (SELECT count(*) FROM val.protocol p WHERE p.tenant_id = core.current_tenant() AND p.kind = NEW.kind))::text, 3, '0');
    NEW.status := 'draft'; NEW.approved_by := NULL; NEW.closed_by := NULL; NEW.result := NULL;
    RETURN NEW;
  END IF;
  PERFORM quality.need(NEW.number = OLD.number AND NEW.kind = OLD.kind AND NEW.author_id = OLD.author_id, 'the number and author stay', 'record_locked');
  PERFORM quality.need(OLD.status NOT IN ('closed', 'cancelled'), 'a closed or cancelled protocol stays as it is', 'record_locked');
  PERFORM quality.need(OLD.status = 'draft' OR (NEW.approved_by IS NOT DISTINCT FROM OLD.approved_by
    AND NEW.approve_signature IS NOT DISTINCT FROM OLD.approve_signature AND NEW.approved_at IS NOT DISTINCT FROM OLD.approved_at),
    'the approval stays as signed', 'record_locked');
  IF OLD.status <> 'draft' THEN
    PERFORM quality.need(NEW.title = OLD.title AND NEW.purpose = OLD.purpose AND NEW.scope = OLD.scope AND NEW.acceptance = OLD.acceptance,
      'an approved protocol is not changed: prepare a new one', 'record_locked');
  END IF;
  IF NEW.status = OLD.status THEN
    RETURN NEW;
  ELSIF OLD.status = 'draft' AND NEW.status = 'approved' THEN
    PERFORM quality.need(EXISTS (SELECT 1 FROM val.script WHERE protocol_id = NEW.id), 'a protocol has at least one script');
    PERFORM quality.need(NEW.approved_by = me AND me <> OLD.author_id, 'QA approves the protocol, not its author', 'segregation_of_duties');
    PERFORM quality.need(quality.signed(NEW.approve_signature, 'approved', 'val.protocol', NEW.id), 'approval needs a signature');
    NEW.approved_at := clock_timestamp();
  ELSIF OLD.status = 'approved' AND NEW.status = 'closed' THEN
    SELECT count(*) INTO open_devs FROM val.test_deviation WHERE protocol_id = NEW.id AND status = 'open';
    PERFORM quality.need(open_devs = 0, 'close every test deviation first');
    PERFORM quality.need(NOT EXISTS (SELECT 1 FROM val.run r JOIN val.script s ON s.id = r.script_id WHERE s.protocol_id = NEW.id AND r.status = 'in_progress'),
      'finish or invalidate the runs in progress first');
    -- every script: its last valid run passed, or failed with all its deviations closed and no retest asked for
    SELECT count(*) INTO unfinished FROM val.script s
     WHERE s.protocol_id = NEW.id AND NOT EXISTS (
       SELECT 1 FROM (SELECT r.* FROM val.run r WHERE r.script_id = s.id AND r.status IN ('passed', 'failed') ORDER BY r.run_no DESC LIMIT 1) last
        WHERE last.status = 'passed'
           OR NOT EXISTS (SELECT 1 FROM val.test_deviation d WHERE d.run_id = last.id AND coalesce(d.retest_required, true)));
    PERFORM quality.need(NEW.result = 'not_accepted' OR unfinished = 0, 'every script needs a passed run, or a failed run whose deviations are closed without a retest');
    PERFORM quality.need(NEW.result IS NOT NULL AND quality.filled(NEW.conclusion, 10), 'give the result and the conclusion');
    PERFORM quality.need(NEW.closed_by = me AND me <> OLD.author_id, 'QA closes the protocol, not its author', 'segregation_of_duties');
    PERFORM quality.need(quality.signed(NEW.close_signature, 'approved', 'val.protocol', NEW.id), 'the report needs a signature');
    NEW.closed_at := clock_timestamp();
  ELSIF OLD.status IN ('draft', 'approved') AND NEW.status = 'cancelled' THEN
    PERFORM quality.need(quality.filled(NEW.cancel_reason, 5), 'give the reason for cancelling');
    PERFORM quality.need(OLD.status = 'draft' OR NOT EXISTS (SELECT 1 FROM val.run r JOIN val.script s ON s.id = r.script_id WHERE s.protocol_id = NEW.id),
      'a protocol with runs is closed with its result, not cancelled');
  ELSE
    RAISE EXCEPTION 'the protocol cannot go from % to %', OLD.status, NEW.status USING ERRCODE = 'P0001', HINT = 'record_locked';
  END IF;
  RETURN NEW;
END $$;

CREATE FUNCTION val.script_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  PERFORM quality.need((SELECT status FROM val.protocol WHERE id = NEW.protocol_id) = 'draft',
    'scripts change only while the protocol is a draft', 'record_locked');
  PERFORM quality.need(NOT EXISTS (SELECT 1 FROM jsonb_array_elements(NEW.steps) e
                                   WHERE NOT (e ? 'seq' AND e ? 'action' AND e ? 'expected') OR length(btrim(e ->> 'expected')) < 2),
    'each step has a number, an action and an expected result');
  IF TG_OP = 'UPDATE' THEN
    PERFORM quality.need(NEW.protocol_id = OLD.protocol_id, 'a script stays in its protocol', 'record_locked');
  END IF;
  RETURN NEW;
END $$;

CREATE FUNCTION val.run_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id(); n_steps integer; done integer; failed integer;
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need((SELECT p.status FROM val.protocol p JOIN val.script s ON s.protocol_id = p.id WHERE s.id = NEW.script_id) = 'approved',
      'scripts are executed after the protocol is approved');
    PERFORM quality.need(NEW.tester_id = me, 'a run is made by the signed-in tester');
    NEW.run_no := 1 + (SELECT count(*) FROM val.run WHERE script_id = NEW.script_id);
    NEW.status := 'in_progress'; NEW.started_at := clock_timestamp(); NEW.completed_at := NULL; NEW.execute_signature := NULL;
    RETURN NEW;
  END IF;
  PERFORM quality.need(NEW.script_id = OLD.script_id AND NEW.run_no = OLD.run_no AND NEW.tester_id = OLD.tester_id
    AND NEW.environment = OLD.environment AND NEW.started_at = OLD.started_at, 'a run''s facts stay', 'record_locked');
  IF NEW.status = OLD.status THEN
    RETURN NEW;
  END IF;
  PERFORM quality.need(OLD.status = 'in_progress', 'a finished run stays as it is', 'record_locked');
  IF NEW.status = 'invalidated' THEN
    PERFORM quality.need(quality.filled(NEW.invalidate_reason, 5), 'give the reason the run is invalid');
    RETURN NEW;
  END IF;
  SELECT jsonb_array_length(sc.steps) INTO n_steps FROM val.script sc WHERE sc.id = NEW.script_id;
  SELECT count(*), count(*) FILTER (WHERE rs.result = 'fail') INTO done, failed FROM val.run_step rs WHERE rs.run_id = NEW.id;
  PERFORM quality.need(done = n_steps, format('record every step first (%s of %s)', done, n_steps));
  PERFORM quality.need(NEW.status = CASE WHEN failed > 0 THEN 'failed' ELSE 'passed' END, 'the run''s result follows its steps');
  PERFORM quality.need(NOT EXISTS (SELECT 1 FROM val.run_step rs WHERE rs.run_id = NEW.id AND rs.result = 'fail'
                                    AND NOT EXISTS (SELECT 1 FROM val.test_deviation d WHERE d.run_id = NEW.id AND d.step_seq = rs.step_seq)),
    'every failed step needs a test deviation');
  PERFORM quality.need(me = OLD.tester_id, 'the tester signs the run');
  PERFORM quality.need(quality.signed(NEW.execute_signature, 'executed', 'val.run', NEW.id), 'the run needs the tester''s signature');
  NEW.completed_at := clock_timestamp();
  RETURN NEW;
END $$;

CREATE FUNCTION val.run_step_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE r val.run; n_steps integer;
BEGIN
  SELECT * INTO r FROM val.run WHERE id = NEW.run_id;
  PERFORM quality.need(r.status = 'in_progress', 'steps are recorded while the run is in progress', 'record_locked');
  PERFORM quality.need(NEW.recorded_by = core.current_user_id() AND NEW.recorded_by = r.tester_id, 'the tester records the steps of the run');
  SELECT jsonb_array_length(sc.steps) INTO n_steps FROM val.script sc WHERE sc.id = r.script_id;
  PERFORM quality.need(NEW.step_seq BETWEEN 1 AND n_steps, 'the step is one of the script''s');
  PERFORM quality.need(NEW.step_seq = 1 OR EXISTS (SELECT 1 FROM val.run_step WHERE run_id = NEW.run_id AND step_seq = NEW.step_seq - 1),
    'steps are recorded in order');
  NEW.recorded_at := clock_timestamp();
  RETURN NEW;
END $$;

CREATE FUNCTION val.test_deviation_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id();
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.raised_by = me, 'a test deviation is raised in the signed-in person''s name');
    PERFORM quality.need(EXISTS (SELECT 1 FROM val.run_step rs JOIN val.run r ON r.id = rs.run_id JOIN val.script s ON s.id = r.script_id
                                  WHERE rs.run_id = NEW.run_id AND rs.step_seq = NEW.step_seq AND rs.result = 'fail' AND s.protocol_id = NEW.protocol_id),
      'a test deviation belongs to a failed step of this protocol');
    NEW.number := 'TD-' || (SELECT number FROM val.protocol WHERE id = NEW.protocol_id) || '-' ||
                  lpad((1 + (SELECT count(*) FROM val.test_deviation WHERE protocol_id = NEW.protocol_id))::text, 2, '0');
    NEW.status := 'open'; NEW.closed_by := NULL;
    RETURN NEW;
  END IF;
  PERFORM quality.need(NEW.number = OLD.number AND NEW.run_id = OLD.run_id AND NEW.step_seq = OLD.step_seq AND NEW.description = OLD.description
    AND NEW.raised_by = OLD.raised_by, 'what was raised stays as raised', 'record_locked');
  PERFORM quality.need(OLD.status = 'open', 'a closed test deviation stays closed', 'record_locked');
  IF NEW.status = 'closed' THEN
    PERFORM quality.need(quality.filled(NEW.impact, 5) AND quality.filled(NEW.root_cause, 5) AND quality.filled(NEW.resolution, 5)
      AND NEW.retest_required IS NOT NULL, 'give the impact, the cause, the resolution and whether a retest is needed');
    PERFORM quality.need(NEW.closed_by = me AND me <> OLD.raised_by, 'QA closes the test deviation, not the person who raised it', 'segregation_of_duties');
    PERFORM quality.need(quality.signed(NEW.close_signature, 'approved', 'val.test_deviation', NEW.id), 'closing needs a signature');
    NEW.closed_at := clock_timestamp();
  END IF;
  RETURN NEW;
END $$;

CREATE TRIGGER guard BEFORE INSERT OR UPDATE ON val.protocol FOR EACH ROW EXECUTE FUNCTION val.protocol_guard();
CREATE TRIGGER guard BEFORE INSERT OR UPDATE ON val.script FOR EACH ROW EXECUTE FUNCTION val.script_guard();
CREATE TRIGGER guard BEFORE INSERT OR UPDATE ON val.run FOR EACH ROW EXECUTE FUNCTION val.run_guard();
CREATE TRIGGER guard BEFORE INSERT ON val.run_step FOR EACH ROW EXECUTE FUNCTION val.run_step_guard();
CREATE TRIGGER guard BEFORE INSERT OR UPDATE ON val.test_deviation FOR EACH ROW EXECUTE FUNCTION val.test_deviation_guard();
CREATE TRIGGER no_change BEFORE UPDATE ON val.run_step FOR EACH ROW EXECUTE FUNCTION integration.insert_only();

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['val.protocol', 'val.script', 'val.run', 'val.run_step', 'val.test_deviation'] LOOP
    PERFORM core.enable_tenant_rls(t::regclass);
    EXECUTE format('CREATE TRIGGER audit_capture AFTER INSERT OR UPDATE ON %s FOR EACH ROW EXECUTE FUNCTION audit.capture(%L, %L)', t, 'reason', 'id');
    EXECUTE format('CREATE TRIGGER no_delete BEFORE DELETE ON %s FOR EACH ROW EXECUTE FUNCTION core.forbid_delete()', t);
  END LOOP;
  FOREACH t IN ARRAY ARRAY['val.protocol', 'val.script', 'val.run', 'val.test_deviation'] LOOP
    EXECUTE format('CREATE TRIGGER touch BEFORE UPDATE ON %s FOR EACH ROW EXECUTE FUNCTION core.touch_row()', t);
  END LOOP;
END
$$;

REVOKE ALL ON FUNCTION val.protocol_guard(), val.script_guard(), val.run_guard(), val.run_step_guard(), val.test_deviation_guard() FROM PUBLIC;
GRANT USAGE ON SCHEMA val TO ardva_app, ardva_reporting;
GRANT SELECT, INSERT, UPDATE ON val.protocol, val.script, val.run, val.test_deviation TO ardva_app;
GRANT SELECT, INSERT ON val.run_step TO ardva_app;
GRANT SELECT ON val.protocol, val.script, val.run, val.run_step, val.test_deviation TO ardva_reporting;
