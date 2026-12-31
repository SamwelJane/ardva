-- 0014_quality.sql
-- Quality management, first part: deviations and CAPA.
--
-- A deviation is reported by anyone who sees it, triaged and classified by QA,
-- investigated (root cause, impact on product and other batches), and closed
-- by QA with a signature. CAPAs come from deviations (and later from audits and
-- complaints); each is implemented by its owner with evidence, and QA verifies
-- its effectiveness with a signature. Run as ardva_owner.

INSERT INTO platform.permission (code, module_code, description) VALUES
  ('quality.read',          'quality', 'See deviations, CAPAs and other quality records'),
  ('deviation.report',      'quality', 'Report a deviation'),
  ('deviation.triage',      'quality', 'Classify reported deviations and assign the investigation'),
  ('deviation.investigate', 'quality', 'Investigate a deviation assigned to you'),
  ('deviation.approve',     'quality', 'Approve the investigation and close a deviation'),
  ('capa.manage',           'quality', 'Plan CAPAs and assign their owners'),
  ('capa.verify',           'quality', 'Verify that a CAPA was effective');

INSERT INTO platform.role_template (code, name, description, permissions, module_code) VALUES
  ('deviation_reporter', 'Deviation reporter', 'Anyone who may report a deviation (give it to every GMP role)',
     ARRAY['deviation.report'], 'quality'),
  ('investigator', 'Investigator', 'Investigates deviations and owns CAPAs',
     ARRAY['quality.read', 'deviation.report', 'deviation.investigate'], 'quality'),
  ('qa_officer', 'QA officer', 'Triages deviations, plans CAPAs and verifies their effectiveness',
     ARRAY['quality.read', 'deviation.report', 'deviation.triage', 'capa.manage', 'capa.verify'], 'quality'),
  ('qa_approver', 'QA approver', 'Approves investigations and closes deviations',
     ARRAY['quality.read', 'deviation.approve'], 'quality');

CREATE SCHEMA quality AUTHORIZATION ardva_owner;

-- ---- deviations --------------------------------------------------------------------------
CREATE TABLE quality.deviation (
  id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id           uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  number              text NOT NULL,
  title               text NOT NULL CHECK (length(btrim(title)) BETWEEN 5 AND 200),
  description         text NOT NULL CHECK (length(btrim(description)) >= 10),
  category            text NOT NULL CHECK (category IN ('equipment', 'process', 'material', 'documentation',
                        'environment', 'personnel', 'laboratory', 'utilities', 'other')),
  department_id       uuid REFERENCES core.department (id),
  location            text,
  batches             text[] NOT NULL DEFAULT '{}',
  occurred_at         timestamptz NOT NULL,
  discovered_at       timestamptz NOT NULL,
  immediate_action    text NOT NULL CHECK (length(btrim(immediate_action)) >= 3),
  reported_by         uuid NOT NULL REFERENCES core.app_user (id),
  reported_at         timestamptz NOT NULL DEFAULT clock_timestamp(),
  status              text NOT NULL DEFAULT 'reported'
                        CHECK (status IN ('reported', 'investigation', 'approval', 'closed', 'cancelled')),
  classification      text CHECK (classification IN ('minor', 'major', 'critical')),
  classification_reason text,
  triaged_by          uuid REFERENCES core.app_user (id),
  triaged_at          timestamptz,
  investigator_id     uuid REFERENCES core.app_user (id),
  due_date            date,
  root_cause_method   text CHECK (root_cause_method IN ('five_whys', 'fishbone', 'fault_tree', 'other')),
  root_cause_category text CHECK (root_cause_category IN ('human_error', 'equipment', 'method', 'material',
                        'environment', 'measurement', 'management', 'unknown')),
  root_cause          text,
  product_impact      text,
  other_batches       text,
  conclusion          text,
  no_capa_reason      text,
  submitted_at        timestamptz,
  returned_reason     text,
  closed_by           uuid REFERENCES core.app_user (id),
  closed_at           timestamptz,
  signature_id        uuid REFERENCES core.e_signature (id),
  cancel_reason       text,
  updated_at          timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version         integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, number),
  CHECK (discovered_at >= occurred_at),
  CHECK (status = 'reported' OR status = 'cancelled' OR (classification IS NOT NULL AND investigator_id IS NOT NULL
         AND due_date IS NOT NULL))
);
CREATE INDEX deviation_by_status ON quality.deviation (tenant_id, status, due_date);

-- Who did what, and when, is set by the database; investigation results are
-- complete before approval; a closed or cancelled deviation never changes.
CREATE FUNCTION quality.deviation_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id();
BEGIN
  IF TG_OP = 'INSERT' THEN
    IF NEW.reported_by IS DISTINCT FROM me THEN
      RAISE EXCEPTION 'a deviation is reported in the reporter''s own name' USING ERRCODE = 'insufficient_privilege';
    END IF;
    IF NEW.discovered_at > clock_timestamp() + interval '5 minutes' THEN
      RAISE EXCEPTION 'a deviation cannot be discovered in the future' USING ERRCODE = 'check_violation';
    END IF;
    NEW.status := 'reported';
    NEW.reported_at := clock_timestamp();
    NEW.classification := NULL; NEW.investigator_id := NULL; NEW.closed_by := NULL; NEW.signature_id := NULL;
    RETURN NEW;
  END IF;
  IF OLD.status IN ('closed', 'cancelled') THEN
    RAISE EXCEPTION 'a % deviation stays as it is', OLD.status USING ERRCODE = 'check_violation', HINT = 'record_locked';
  END IF;
  IF NEW.number <> OLD.number OR NEW.reported_by <> OLD.reported_by OR NEW.reported_at <> OLD.reported_at
     OR NEW.occurred_at <> OLD.occurred_at OR NEW.discovered_at <> OLD.discovered_at
     OR NEW.description <> OLD.description OR NEW.immediate_action <> OLD.immediate_action THEN
    RAISE EXCEPTION 'what was reported stays as it was reported; add to the investigation instead'
      USING ERRCODE = 'check_violation', HINT = 'record_locked';
  END IF;
  IF OLD.status = 'investigation' AND (NEW.root_cause_method IS DISTINCT FROM OLD.root_cause_method
       OR NEW.root_cause_category IS DISTINCT FROM OLD.root_cause_category OR NEW.root_cause IS DISTINCT FROM OLD.root_cause
       OR NEW.product_impact IS DISTINCT FROM OLD.product_impact OR NEW.other_batches IS DISTINCT FROM OLD.other_batches
       OR NEW.conclusion IS DISTINCT FROM OLD.conclusion OR NEW.no_capa_reason IS DISTINCT FROM OLD.no_capa_reason)
     AND me IS DISTINCT FROM OLD.investigator_id THEN
    RAISE EXCEPTION 'the investigation is written by its investigator' USING ERRCODE = 'insufficient_privilege';
  END IF;
  IF NEW.status = OLD.status THEN
    IF NEW.status = 'investigation' AND (NEW.investigator_id IS DISTINCT FROM OLD.investigator_id
         OR NEW.due_date IS DISTINCT FROM OLD.due_date OR NEW.classification IS DISTINCT FROM OLD.classification) THEN
      -- re-assignment, a new due date or a re-classification, by QA, with the reason in the audit trail
      IF length(btrim(coalesce(current_setting('app.reason', true), ''))) < 3 THEN
        RAISE EXCEPTION 'give the reason for changing the investigation' USING ERRCODE = 'check_violation';
      END IF;
    ELSIF NEW.status NOT IN ('reported', 'investigation') THEN
      RAISE EXCEPTION 'a deviation waiting for approval changes only by approval or return'
        USING ERRCODE = 'check_violation', HINT = 'record_locked';
    END IF;
    RETURN NEW;
  END IF;
  IF OLD.status = 'reported' AND NEW.status = 'investigation' THEN
    IF NEW.triaged_by IS DISTINCT FROM me THEN
      RAISE EXCEPTION 'a deviation is classified by the signed-in QA person' USING ERRCODE = 'insufficient_privilege';
    END IF;
    IF length(btrim(coalesce(NEW.classification_reason, ''))) < 3 THEN
      RAISE EXCEPTION 'say why the deviation has this classification' USING ERRCODE = 'check_violation';
    END IF;
    NEW.triaged_at := clock_timestamp();
  ELSIF OLD.status = 'reported' AND NEW.status = 'cancelled'
     OR OLD.status = 'investigation' AND NEW.status = 'cancelled' THEN
    IF length(btrim(coalesce(NEW.cancel_reason, ''))) < 3 OR NEW.signature_id IS NULL THEN
      RAISE EXCEPTION 'cancelling a deviation needs a reason and a signature' USING ERRCODE = 'check_violation';
    END IF;
  ELSIF OLD.status = 'investigation' AND NEW.status = 'approval' THEN
    IF NEW.investigator_id IS DISTINCT FROM me THEN
      RAISE EXCEPTION 'the investigation is submitted by its investigator' USING ERRCODE = 'insufficient_privilege';
    END IF;
    IF NEW.root_cause_method IS NULL OR NEW.root_cause_category IS NULL
       OR length(btrim(coalesce(NEW.root_cause, ''))) < 10 OR length(btrim(coalesce(NEW.product_impact, ''))) < 3
       OR length(btrim(coalesce(NEW.other_batches, ''))) < 3 OR length(btrim(coalesce(NEW.conclusion, ''))) < 3 THEN
      RAISE EXCEPTION 'the root cause, the impact on product and other batches, and the conclusion are needed'
        USING ERRCODE = 'check_violation', HINT = 'investigation_incomplete';
    END IF;
    IF NEW.classification IN ('major', 'critical')
       AND NOT EXISTS (SELECT 1 FROM quality.capa c WHERE c.deviation_id = NEW.id AND c.status <> 'cancelled')
       AND length(btrim(coalesce(NEW.no_capa_reason, ''))) < 3 THEN
      RAISE EXCEPTION 'a major or critical deviation needs a CAPA, or the reason why none is needed'
        USING ERRCODE = 'check_violation', HINT = 'capa_needed';
    END IF;
    NEW.submitted_at := clock_timestamp();
    NEW.returned_reason := NULL;
  ELSIF OLD.status = 'approval' AND NEW.status = 'investigation' THEN
    IF length(btrim(coalesce(NEW.returned_reason, ''))) < 3 THEN
      RAISE EXCEPTION 'say what the investigation still needs' USING ERRCODE = 'check_violation';
    END IF;
    IF me IS NULL OR me = OLD.investigator_id THEN
      RAISE EXCEPTION 'an investigation is returned by its approver' USING ERRCODE = 'check_violation',
        HINT = 'segregation_of_duties';
    END IF;
  ELSIF OLD.status = 'approval' AND NEW.status = 'closed' THEN
    IF NEW.closed_by IS DISTINCT FROM me OR me = OLD.investigator_id OR me = OLD.reported_by THEN
      RAISE EXCEPTION 'a deviation is closed by someone who neither reported nor investigated it'
        USING ERRCODE = 'check_violation', HINT = 'segregation_of_duties';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM core.e_signature s WHERE s.id = NEW.signature_id AND s.meaning = 'approved'
                     AND s.signer_user_id = me AND s.record_table = 'quality.deviation' AND s.record_id = NEW.id::text) THEN
      RAISE EXCEPTION 'closing a deviation needs the approver''s signature' USING ERRCODE = 'check_violation';
    END IF;
    NEW.closed_at := clock_timestamp();
  ELSE
    RAISE EXCEPTION 'a deviation cannot go from % to %', OLD.status, NEW.status USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END
$$;

-- ---- CAPA ---------------------------------------------------------------------------------
CREATE TABLE quality.capa (
  id                     uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id              uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  number                 text NOT NULL,
  source                 text NOT NULL CHECK (source IN ('deviation', 'audit', 'complaint', 'management_review', 'other')),
  deviation_id           uuid REFERENCES quality.deviation (id),
  kind                   text NOT NULL CHECK (kind IN ('corrective', 'preventive')),
  action                 text NOT NULL CHECK (length(btrim(action)) >= 10),
  owner_id               uuid NOT NULL REFERENCES core.app_user (id),
  due_date               date NOT NULL,
  effectiveness_criteria text NOT NULL CHECK (length(btrim(effectiveness_criteria)) >= 10),
  effectiveness_due      date NOT NULL,
  status                 text NOT NULL DEFAULT 'open'
                           CHECK (status IN ('open', 'implemented', 'effective', 'not_effective', 'cancelled')),
  created_by             uuid NOT NULL REFERENCES core.app_user (id),
  created_at             timestamptz NOT NULL DEFAULT clock_timestamp(),
  implementation         text,
  implemented_at         timestamptz,
  evidence_file_id       uuid REFERENCES core.file_object (id),
  effectiveness_result   text,
  verified_by            uuid REFERENCES core.app_user (id),
  verified_at            timestamptz,
  signature_id           uuid REFERENCES core.e_signature (id),
  follow_up_id           uuid REFERENCES quality.capa (id),
  cancel_reason          text,
  updated_at             timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version            integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, number),
  CHECK ((source = 'deviation') = (deviation_id IS NOT NULL)),
  CHECK (effectiveness_due >= due_date)
);
CREATE INDEX capa_by_status ON quality.capa (tenant_id, status, due_date);
CREATE INDEX capa_by_deviation ON quality.capa (deviation_id);

CREATE FUNCTION quality.capa_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id();
BEGIN
  IF TG_OP = 'INSERT' THEN
    IF NEW.created_by IS DISTINCT FROM me THEN
      RAISE EXCEPTION 'a CAPA is created in the signed-in person''s name' USING ERRCODE = 'insufficient_privilege';
    END IF;
    IF NEW.deviation_id IS NOT NULL AND EXISTS (SELECT 1 FROM quality.deviation d WHERE d.id = NEW.deviation_id
         AND d.status IN ('approval', 'closed', 'cancelled')) THEN
      RAISE EXCEPTION 'CAPAs are planned while the deviation is under investigation' USING ERRCODE = 'check_violation';
    END IF;
    NEW.status := 'open';
    NEW.created_at := clock_timestamp();
    RETURN NEW;
  END IF;
  IF OLD.status IN ('effective', 'not_effective', 'cancelled') THEN
    RAISE EXCEPTION 'a % CAPA stays as it is', OLD.status USING ERRCODE = 'check_violation', HINT = 'record_locked';
  END IF;
  IF NEW.number <> OLD.number OR NEW.source <> OLD.source OR NEW.deviation_id IS DISTINCT FROM OLD.deviation_id
     OR NEW.kind <> OLD.kind OR NEW.action <> OLD.action OR NEW.created_by <> OLD.created_by
     OR NEW.effectiveness_criteria <> OLD.effectiveness_criteria THEN
    RAISE EXCEPTION 'the action and how its effect is judged cannot be changed; cancel and plan a new CAPA'
      USING ERRCODE = 'check_violation', HINT = 'record_locked';
  END IF;
  IF NEW.status = OLD.status THEN
    IF NEW.status = 'open' AND length(btrim(coalesce(current_setting('app.reason', true), ''))) < 3 THEN
      RAISE EXCEPTION 'give the reason for changing the owner or the dates' USING ERRCODE = 'check_violation';
    END IF;
    IF NEW.status = 'implemented' THEN
      RAISE EXCEPTION 'an implemented CAPA waits for its effectiveness check' USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
  END IF;
  IF OLD.status = 'open' AND NEW.status = 'implemented' THEN
    IF me IS DISTINCT FROM OLD.owner_id THEN
      RAISE EXCEPTION 'a CAPA is recorded as done by its owner' USING ERRCODE = 'insufficient_privilege';
    END IF;
    IF length(btrim(coalesce(NEW.implementation, ''))) < 10 THEN
      RAISE EXCEPTION 'describe what was done' USING ERRCODE = 'check_violation';
    END IF;
    NEW.implemented_at := clock_timestamp();
  ELSIF OLD.status = 'open' AND NEW.status = 'cancelled' THEN
    IF length(btrim(coalesce(NEW.cancel_reason, ''))) < 3 THEN
      RAISE EXCEPTION 'cancelling a CAPA needs a reason' USING ERRCODE = 'check_violation';
    END IF;
  ELSIF OLD.status = 'implemented' AND NEW.status IN ('effective', 'not_effective') THEN
    IF NEW.verified_by IS DISTINCT FROM me OR me = OLD.owner_id THEN
      RAISE EXCEPTION 'effectiveness is verified by someone other than the CAPA owner'
        USING ERRCODE = 'check_violation', HINT = 'segregation_of_duties';
    END IF;
    IF length(btrim(coalesce(NEW.effectiveness_result, ''))) < 10 THEN
      RAISE EXCEPTION 'record what showed the CAPA worked or did not' USING ERRCODE = 'check_violation';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM core.e_signature s WHERE s.id = NEW.signature_id AND s.meaning = 'verified'
                     AND s.signer_user_id = me AND s.record_table = 'quality.capa' AND s.record_id = NEW.id::text) THEN
      RAISE EXCEPTION 'the effectiveness check needs the verifier''s signature' USING ERRCODE = 'check_violation';
    END IF;
    NEW.verified_at := clock_timestamp();
  ELSE
    RAISE EXCEPTION 'a CAPA cannot go from % to %', OLD.status, NEW.status USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END
$$;

CREATE TRIGGER deviation_guard BEFORE INSERT OR UPDATE ON quality.deviation
  FOR EACH ROW EXECUTE FUNCTION quality.deviation_guard();
CREATE TRIGGER capa_guard BEFORE INSERT OR UPDATE ON quality.capa
  FOR EACH ROW EXECUTE FUNCTION quality.capa_guard();

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['quality.deviation', 'quality.capa'] LOOP
    PERFORM core.enable_tenant_rls(t::regclass);
    EXECUTE format('CREATE TRIGGER touch BEFORE UPDATE ON %s FOR EACH ROW EXECUTE FUNCTION core.touch_row()', t);
    EXECUTE format('CREATE TRIGGER audit_capture AFTER INSERT OR UPDATE ON %s '
                   'FOR EACH ROW EXECUTE FUNCTION audit.capture(%L, %L)', t, 'reason', 'id');
    EXECUTE format('CREATE TRIGGER no_delete BEFORE DELETE ON %s FOR EACH ROW EXECUTE FUNCTION core.forbid_delete()', t);
  END LOOP;
END
$$;

REVOKE ALL ON FUNCTION quality.deviation_guard(), quality.capa_guard() FROM PUBLIC;
GRANT USAGE ON SCHEMA quality TO ardva_app, ardva_reporting;
GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA quality TO ardva_app;
GRANT SELECT ON ALL TABLES IN SCHEMA quality TO ardva_reporting;
