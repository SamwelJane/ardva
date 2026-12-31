-- 0009_training.sql
-- Module: Training and personnel (first part). Curricula link roles to the
-- documents their holders must be trained on; when a version becomes effective
-- every holder gets an assignment; the trainee completes it with a
-- read-and-understood signature, after passing the assessment if the version has one.
-- Run as ardva_owner.

CREATE SCHEMA training;

-- A new signature meaning: 'trained' (read and understood).
ALTER TABLE core.e_signature DROP CONSTRAINT e_signature_meaning_check;
ALTER TABLE core.e_signature ADD CONSTRAINT e_signature_meaning_check CHECK (meaning IN
  ('authored', 'reviewed', 'approved', 'verified', 'released', 'rejected', 'witnessed', 'trained'));

INSERT INTO platform.permission (code, module_code, description) VALUES
  ('training.read',   'training', 'See the training status of others (matrix and records)'),
  ('training.manage', 'training', 'Set up curricula, assign and cancel training'),
  ('training.assess', 'training', 'Write the assessment questions of a document version');

INSERT INTO platform.role_template (code, name, description, permissions, module_code) VALUES
  ('training_coordinator', 'Training coordinator', 'Runs curricula, assignments and the training matrix',
     ARRAY['training.read', 'training.manage', 'training.assess'], 'training'),
  ('training_viewer', 'Training viewer', 'Department heads and auditors who follow training status',
     ARRAY['training.read'], 'training'),
  ('assessment_author', 'Assessment author', 'Writes assessment questions for documents',
     ARRAY['training.assess'], 'training');

CREATE TABLE training.curriculum (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id     uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  code          text NOT NULL CHECK (code ~ '^[A-Z0-9][A-Z0-9-]{1,29}$'),
  name          text NOT NULL CHECK (length(btrim(name)) > 2),
  description   text NOT NULL DEFAULT '',
  due_days      smallint NOT NULL DEFAULT 14 CHECK (due_days BETWEEN 1 AND 180),
  active        boolean NOT NULL DEFAULT true,
  updated_at    timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version   integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, code)
);

CREATE TABLE training.curriculum_role (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id      uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  curriculum_id  uuid NOT NULL REFERENCES training.curriculum (id),
  role_id        uuid NOT NULL REFERENCES core.role (id),
  active         boolean NOT NULL DEFAULT true,
  updated_at     timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version    integer NOT NULL DEFAULT 1
);
CREATE UNIQUE INDEX curriculum_role_once ON training.curriculum_role (curriculum_id, role_id) WHERE active;

CREATE TABLE training.curriculum_document (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id      uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  curriculum_id  uuid NOT NULL REFERENCES training.curriculum (id),
  document_id    uuid NOT NULL REFERENCES docs.document (id),
  active         boolean NOT NULL DEFAULT true,
  updated_at     timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version    integer NOT NULL DEFAULT 1
);
CREATE UNIQUE INDEX curriculum_document_once ON training.curriculum_document (curriculum_id, document_id) WHERE active;

CREATE TABLE training.question (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id     uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  version_id    uuid NOT NULL REFERENCES docs.document_version (id),
  sort          smallint NOT NULL CHECK (sort > 0),
  text          text NOT NULL CHECK (length(btrim(text)) > 5),
  options       jsonb NOT NULL CHECK (jsonb_typeof(options) = 'array' AND jsonb_array_length(options) BETWEEN 2 AND 6),
  correct       smallint NOT NULL CHECK (correct >= 0),
  active        boolean NOT NULL DEFAULT true,
  updated_at    timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version   integer NOT NULL DEFAULT 1,
  CHECK (correct < jsonb_array_length(options))
);

-- Questions are written with the draft and locked with it.
CREATE FUNCTION training.question_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM docs.document_version v WHERE v.id = NEW.version_id AND v.status = 'draft') THEN
    RAISE EXCEPTION 'assessment questions can only be changed while the version is a draft'
      USING ERRCODE = 'check_violation', HINT = 'version_locked';
  END IF;
  IF TG_OP = 'UPDATE' AND NEW.version_id <> OLD.version_id THEN
    RAISE EXCEPTION 'a question stays with its version' USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END
$$;
CREATE TRIGGER question_guard BEFORE INSERT OR UPDATE ON training.question
  FOR EACH ROW EXECUTE FUNCTION training.question_guard();

CREATE TABLE training.assignment (
  id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id        uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  user_id          uuid NOT NULL REFERENCES core.app_user (id),
  document_id      uuid NOT NULL REFERENCES docs.document (id),
  version_id       uuid NOT NULL REFERENCES docs.document_version (id),
  curriculum_id    uuid REFERENCES training.curriculum (id),
  source           text NOT NULL CHECK (source IN ('curriculum', 'manual')),
  due_date         date NOT NULL,
  status           text NOT NULL DEFAULT 'assigned' CHECK (status IN ('assigned', 'completed', 'cancelled')),
  assigned_at      timestamptz NOT NULL DEFAULT clock_timestamp(),
  completed_at     timestamptz,
  signature_id     uuid REFERENCES core.e_signature (id),
  score            numeric(5, 2),
  cancelled_reason text,
  updated_at       timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version      integer NOT NULL DEFAULT 1
);
CREATE UNIQUE INDEX assignment_once ON training.assignment (user_id, version_id) WHERE status <> 'cancelled';
CREATE INDEX assignment_by_user ON training.assignment (user_id, status);

CREATE TABLE training.attempt (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id      uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  assignment_id  uuid NOT NULL REFERENCES training.assignment (id),
  user_id        uuid NOT NULL REFERENCES core.app_user (id),
  answers        jsonb NOT NULL CHECK (jsonb_typeof(answers) = 'object'),
  score          numeric(5, 2) NOT NULL CHECK (score BETWEEN 0 AND 100),
  pass_mark      numeric(5, 2) NOT NULL,
  passed         boolean NOT NULL,
  attempted_at   timestamptz NOT NULL DEFAULT clock_timestamp()
);

-- Only the trainee answers and completes their own training; a completed or
-- cancelled assignment stays as it is; an assessment must be passed first.
CREATE FUNCTION training.attempt_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.user_id IS DISTINCT FROM core.current_user_id() OR NOT EXISTS (
       SELECT 1 FROM training.assignment a WHERE a.id = NEW.assignment_id AND a.user_id = NEW.user_id
         AND a.status = 'assigned') THEN
    RAISE EXCEPTION 'an assessment is taken by the trainee, on open training' USING ERRCODE = 'insufficient_privilege';
  END IF;
  NEW.attempted_at := clock_timestamp();
  RETURN NEW;
END
$$;
CREATE TRIGGER attempt_guard BEFORE INSERT ON training.attempt FOR EACH ROW EXECUTE FUNCTION training.attempt_guard();
CREATE TRIGGER attempt_no_change BEFORE UPDATE ON training.attempt FOR EACH ROW EXECUTE FUNCTION audit.forbid_change();

CREATE FUNCTION training.assignment_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF OLD.status <> 'assigned' THEN
    RAISE EXCEPTION 'completed or cancelled training stays as it is' USING ERRCODE = 'check_violation';
  END IF;
  IF NEW.user_id <> OLD.user_id OR NEW.version_id <> OLD.version_id OR NEW.document_id <> OLD.document_id THEN
    RAISE EXCEPTION 'an assignment keeps its trainee and document version' USING ERRCODE = 'check_violation';
  END IF;
  IF NEW.status = 'completed' THEN
    IF OLD.user_id IS DISTINCT FROM core.current_user_id() THEN
      RAISE EXCEPTION 'training is completed by the trainee' USING ERRCODE = 'insufficient_privilege';
    END IF;
    IF NEW.signature_id IS NULL OR NOT EXISTS (SELECT 1 FROM core.e_signature s WHERE s.id = NEW.signature_id
         AND s.meaning = 'trained' AND s.signer_user_id = OLD.user_id AND s.record_id = OLD.id::text) THEN
      RAISE EXCEPTION 'training is completed with the trainee''s read-and-understood signature'
        USING ERRCODE = 'check_violation';
    END IF;
    IF EXISTS (SELECT 1 FROM training.question q WHERE q.version_id = OLD.version_id AND q.active)
       AND NOT EXISTS (SELECT 1 FROM training.attempt t WHERE t.assignment_id = OLD.id AND t.passed) THEN
      RAISE EXCEPTION 'pass the assessment before completing the training' USING ERRCODE = 'check_violation',
        HINT = 'assessment_required';
    END IF;
    NEW.completed_at := clock_timestamp();
  ELSIF NEW.status = 'cancelled' AND length(btrim(coalesce(NEW.cancelled_reason, ''))) < 3 THEN
    RAISE EXCEPTION 'give a reason for cancelling training' USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END
$$;
CREATE TRIGGER assignment_guard BEFORE UPDATE ON training.assignment
  FOR EACH ROW EXECUTE FUNCTION training.assignment_guard();

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['training.curriculum', 'training.curriculum_role', 'training.curriculum_document',
                           'training.question', 'training.assignment', 'training.attempt'] LOOP
    PERFORM core.enable_tenant_rls(t::regclass);
    EXECUTE format('CREATE TRIGGER audit_capture AFTER INSERT OR UPDATE ON %s '
                   'FOR EACH ROW EXECUTE FUNCTION audit.capture(%L, %L)', t, 'reason', 'id');
    EXECUTE format('CREATE TRIGGER no_delete BEFORE DELETE ON %s FOR EACH ROW EXECUTE FUNCTION core.forbid_delete()', t);
  END LOOP;
  FOREACH t IN ARRAY ARRAY['training.curriculum', 'training.curriculum_role', 'training.curriculum_document',
                           'training.question', 'training.assignment'] LOOP
    EXECUTE format('CREATE TRIGGER touch BEFORE UPDATE ON %s FOR EACH ROW EXECUTE FUNCTION core.touch_row()', t);
  END LOOP;
END
$$;

REVOKE ALL ON FUNCTION training.question_guard(), training.attempt_guard(), training.assignment_guard() FROM PUBLIC;
GRANT USAGE ON SCHEMA training TO ardva_app;
GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA training TO ardva_app;
REVOKE UPDATE ON training.attempt FROM ardva_app;
