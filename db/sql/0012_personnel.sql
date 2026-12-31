-- 0012_personnel.sql
-- Training and personnel, second part: qualifications (gowning, hygiene,
-- aseptic and similar) granted by an assessor and requalified before expiry;
-- the visitor log with health declaration; checks that training was effective,
-- with retraining when it was not. Run as ardva_owner.

ALTER TABLE core.e_signature DROP CONSTRAINT e_signature_meaning_check;
ALTER TABLE core.e_signature ADD CONSTRAINT e_signature_meaning_check CHECK (meaning IN
  ('authored', 'reviewed', 'approved', 'verified', 'released', 'rejected', 'witnessed', 'trained', 'qualified'));

INSERT INTO platform.permission (code, module_code, description) VALUES
  ('training.qualify',  'training', 'Assess people and grant or revoke qualifications'),
  ('training.effect',   'training', 'Check whether training was effective'),
  ('visitors.manage',   'training', 'Sign visitors in and out');

INSERT INTO platform.role_template (code, name, description, permissions, module_code) VALUES
  ('qualification_assessor', 'Qualification assessor', 'Assesses gowning, hygiene and similar practical skills',
     ARRAY['training.read', 'training.qualify'], 'training'),
  ('training_supervisor', 'Training supervisor', 'Checks that training was effective in practice',
     ARRAY['training.read', 'training.effect'], 'training'),
  ('reception', 'Reception', 'Signs visitors in and out',
     ARRAY['visitors.manage'], 'training');

-- ---- qualifications -----------------------------------------------------------------
CREATE TABLE training.qualification_type (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id      uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  code           text NOT NULL CHECK (code ~ '^[A-Z0-9][A-Z0-9-]{1,29}$'),
  name           text NOT NULL CHECK (length(btrim(name)) > 2),
  description    text NOT NULL DEFAULT '',
  valid_months   smallint NOT NULL CHECK (valid_months BETWEEN 1 AND 60),
  document_id    uuid REFERENCES docs.document (id),
  active         boolean NOT NULL DEFAULT true,
  updated_at     timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version    integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, code)
);

CREATE TABLE training.qualification (
  id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id       uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  user_id         uuid NOT NULL REFERENCES core.app_user (id),
  type_id         uuid NOT NULL REFERENCES training.qualification_type (id),
  status          text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'superseded', 'revoked')),
  granted_at      timestamptz NOT NULL DEFAULT clock_timestamp(),
  valid_until     date NOT NULL,
  assessor_id     uuid NOT NULL REFERENCES core.app_user (id),
  signature_id    uuid NOT NULL REFERENCES core.e_signature (id),
  evidence        text NOT NULL CHECK (length(btrim(evidence)) > 2),
  revoked_reason  text,
  updated_at      timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version     integer NOT NULL DEFAULT 1,
  CHECK (assessor_id <> user_id)
);
CREATE UNIQUE INDEX qualification_one_active ON training.qualification (user_id, type_id) WHERE status = 'active';

CREATE FUNCTION training.qualification_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'INSERT' THEN
    IF NEW.assessor_id IS DISTINCT FROM core.current_user_id() THEN
      RAISE EXCEPTION 'a qualification is granted by the signed-in assessor' USING ERRCODE = 'insufficient_privilege';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM core.e_signature s WHERE s.id = NEW.signature_id AND s.meaning = 'qualified'
                     AND s.signer_user_id = NEW.assessor_id) THEN
      RAISE EXCEPTION 'a qualification needs the assessor''s signature' USING ERRCODE = 'check_violation';
    END IF;
    NEW.granted_at := clock_timestamp();
    RETURN NEW;
  END IF;
  IF OLD.status <> 'active' THEN
    RAISE EXCEPTION 'a superseded or revoked qualification stays as it is' USING ERRCODE = 'check_violation';
  END IF;
  IF NEW.user_id <> OLD.user_id OR NEW.type_id <> OLD.type_id OR NEW.valid_until <> OLD.valid_until
     OR NEW.assessor_id <> OLD.assessor_id OR NEW.signature_id <> OLD.signature_id OR NEW.evidence <> OLD.evidence
     OR NEW.granted_at <> OLD.granted_at THEN
    RAISE EXCEPTION 'a qualification record cannot be changed; requalify instead' USING ERRCODE = 'check_violation';
  END IF;
  IF NEW.status = 'revoked' AND length(btrim(coalesce(NEW.revoked_reason, ''))) < 3 THEN
    RAISE EXCEPTION 'give a reason for revoking a qualification' USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END
$$;
CREATE TRIGGER qualification_guard BEFORE INSERT OR UPDATE ON training.qualification
  FOR EACH ROW EXECUTE FUNCTION training.qualification_guard();

-- ---- visitors --------------------------------------------------------------------------
CREATE TABLE training.visit (
  id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id           uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  visitor_name        text NOT NULL CHECK (length(btrim(visitor_name)) > 2),
  organisation        text NOT NULL DEFAULT '',
  purpose             text NOT NULL CHECK (length(btrim(purpose)) > 2),
  host_id             uuid NOT NULL REFERENCES core.app_user (id),
  areas               text NOT NULL CHECK (areas IN ('office', 'non_gmp', 'gmp', 'clean')),
  badge_no            text,
  health_answers      jsonb NOT NULL CHECK (jsonb_typeof(health_answers) = 'object'),
  health_ok           boolean NOT NULL,
  briefing_given      boolean NOT NULL,
  arrived_at          timestamptz NOT NULL DEFAULT clock_timestamp(),
  signed_in_by        uuid NOT NULL REFERENCES core.app_user (id),
  departed_at         timestamptz,
  signed_out_by       uuid REFERENCES core.app_user (id),
  updated_at          timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version         integer NOT NULL DEFAULT 1,
  -- Nobody who declared a health problem enters GMP or clean areas; everyone entering them is briefed first.
  CHECK (areas IN ('office', 'non_gmp') OR (health_ok AND briefing_given))
);
CREATE INDEX visit_on_site ON training.visit (tenant_id) WHERE departed_at IS NULL;

CREATE FUNCTION training.visit_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'INSERT' THEN
    IF NEW.signed_in_by IS DISTINCT FROM core.current_user_id() THEN
      RAISE EXCEPTION 'a visitor is signed in by the signed-in person' USING ERRCODE = 'insufficient_privilege';
    END IF;
    NEW.arrived_at := clock_timestamp();
    NEW.departed_at := NULL;
    RETURN NEW;
  END IF;
  IF OLD.departed_at IS NOT NULL THEN
    RAISE EXCEPTION 'a finished visit stays as it is' USING ERRCODE = 'check_violation';
  END IF;
  IF (to_jsonb(NEW) - 'departed_at' - 'signed_out_by' - 'updated_at' - 'row_version')
     IS DISTINCT FROM (to_jsonb(OLD) - 'departed_at' - 'signed_out_by' - 'updated_at' - 'row_version') THEN
    RAISE EXCEPTION 'a visit record cannot be changed; only the departure is added' USING ERRCODE = 'check_violation';
  END IF;
  IF NEW.departed_at IS NOT NULL THEN
    IF NEW.signed_out_by IS DISTINCT FROM core.current_user_id() THEN
      RAISE EXCEPTION 'a visitor is signed out by the signed-in person' USING ERRCODE = 'insufficient_privilege';
    END IF;
    NEW.departed_at := clock_timestamp();
  END IF;
  RETURN NEW;
END
$$;
CREATE TRIGGER visit_guard BEFORE INSERT OR UPDATE ON training.visit FOR EACH ROW EXECUTE FUNCTION training.visit_guard();

-- ---- effectiveness of training ----------------------------------------------------------
ALTER TABLE training.curriculum ADD COLUMN effectiveness_days smallint CHECK (effectiveness_days BETWEEN 7 AND 365);

ALTER TABLE training.assignment DROP CONSTRAINT assignment_source_check;
ALTER TABLE training.assignment ADD CONSTRAINT assignment_source_check CHECK (source IN ('curriculum', 'manual', 'retraining'));
DROP INDEX training.assignment_once;
CREATE UNIQUE INDEX assignment_once ON training.assignment (user_id, version_id)
  WHERE status <> 'cancelled' AND source <> 'retraining';
CREATE UNIQUE INDEX assignment_one_open_retraining ON training.assignment (user_id, version_id)
  WHERE status = 'assigned' AND source = 'retraining';

CREATE TABLE training.effectiveness_check (
  id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id       uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  assignment_id   uuid NOT NULL UNIQUE REFERENCES training.assignment (id),
  user_id         uuid NOT NULL REFERENCES core.app_user (id),
  due_date        date NOT NULL,
  status          text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'effective', 'not_effective')),
  checked_by      uuid REFERENCES core.app_user (id),
  checked_at      timestamptz,
  observation     text,
  signature_id    uuid REFERENCES core.e_signature (id),
  retraining_id   uuid REFERENCES training.assignment (id),
  updated_at      timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version     integer NOT NULL DEFAULT 1
);

CREATE FUNCTION training.effectiveness_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF OLD.status <> 'pending' THEN
    RAISE EXCEPTION 'a finished effectiveness check stays as it is' USING ERRCODE = 'check_violation';
  END IF;
  IF NEW.status <> 'pending' THEN
    IF NEW.checked_by IS DISTINCT FROM core.current_user_id() OR NEW.checked_by = OLD.user_id THEN
      RAISE EXCEPTION 'effectiveness is checked by the signed-in person, never the trainee'
        USING ERRCODE = 'check_violation', HINT = 'segregation_of_duties';
    END IF;
    IF length(btrim(coalesce(NEW.observation, ''))) < 3 OR NEW.signature_id IS NULL THEN
      RAISE EXCEPTION 'an effectiveness check needs the observation and the checker''s signature'
        USING ERRCODE = 'check_violation';
    END IF;
    NEW.checked_at := clock_timestamp();
  END IF;
  RETURN NEW;
END
$$;
CREATE TRIGGER effectiveness_guard BEFORE UPDATE ON training.effectiveness_check
  FOR EACH ROW EXECUTE FUNCTION training.effectiveness_guard();

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['training.qualification_type', 'training.qualification', 'training.visit',
                           'training.effectiveness_check'] LOOP
    PERFORM core.enable_tenant_rls(t::regclass);
    EXECUTE format('CREATE TRIGGER touch BEFORE UPDATE ON %s FOR EACH ROW EXECUTE FUNCTION core.touch_row()', t);
    EXECUTE format('CREATE TRIGGER audit_capture AFTER INSERT OR UPDATE ON %s '
                   'FOR EACH ROW EXECUTE FUNCTION audit.capture(%L, %L)', t, 'reason', 'id');
    EXECUTE format('CREATE TRIGGER no_delete BEFORE DELETE ON %s FOR EACH ROW EXECUTE FUNCTION core.forbid_delete()', t);
  END LOOP;
END
$$;

REVOKE ALL ON FUNCTION training.qualification_guard(), training.visit_guard(), training.effectiveness_guard() FROM PUBLIC;
GRANT SELECT, INSERT, UPDATE ON training.qualification_type, training.qualification, training.visit,
  training.effectiveness_check TO ardva_app;
