-- 0007_logbooks.sql
-- E-logbooks (part of the Document management module): versioned templates,
-- logbooks opened against one approved template version, entries whose values
-- never change, second-person verification, corrections that keep the original.
-- Run as ardva_owner.

CREATE SCHEMA logbook;

INSERT INTO platform.permission (code, module_code, description) VALUES
  ('logbook.design',  'documents', 'Create and change logbook templates'),
  ('logbook.approve', 'documents', 'Approve a logbook template for use'),
  ('logbook.manage',  'documents', 'Open and close logbooks'),
  ('logbook.enter',   'documents', 'Make entries in open logbooks'),
  ('logbook.verify',  'documents', 'Verify entries made by someone else');

INSERT INTO platform.role_template (code, name, description, permissions, module_code) VALUES
  ('logbook_designer', 'Logbook designer', 'Designs logbook templates',
     ARRAY['docs.read', 'logbook.design'], 'documents'),
  ('logbook_approver', 'Logbook template approver', 'Approves logbook templates for use',
     ARRAY['docs.read', 'logbook.approve'], 'documents'),
  ('logbook_user', 'Logbook user', 'Opens logbooks and makes entries',
     ARRAY['docs.read', 'logbook.manage', 'logbook.enter'], 'documents'),
  ('logbook_verifier', 'Logbook verifier', 'Verifies entries made by others',
     ARRAY['docs.read', 'logbook.enter', 'logbook.verify'], 'documents');

-- Columns are described in JSON, checked by the API (backend/app/domain/logbook_schema.py):
--   [{"key": "temp", "label": "Temperature", "type": "number", "unit": "°C",
--     "min": 2, "max": 8, "required": true, "critical": true}, ...]
CREATE TABLE logbook.template (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id      uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  code           text NOT NULL CHECK (code ~ '^[A-Z0-9][A-Z0-9-]{1,29}$'),
  version_no     integer NOT NULL CHECK (version_no > 0),
  name           text NOT NULL CHECK (length(btrim(name)) > 2),
  purpose        text NOT NULL DEFAULT '',
  columns        jsonb NOT NULL CHECK (jsonb_typeof(columns) = 'array' AND jsonb_array_length(columns) BETWEEN 1 AND 40),
  verify_all     boolean NOT NULL DEFAULT false,
  status         text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'effective', 'retired')),
  created_by     uuid NOT NULL REFERENCES core.app_user (id),
  created_at     timestamptz NOT NULL DEFAULT clock_timestamp(),
  updated_at     timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version    integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, code, version_no)
);
CREATE UNIQUE INDEX template_one_effective ON logbook.template (tenant_id, code) WHERE status = 'effective';
CREATE UNIQUE INDEX template_one_draft ON logbook.template (tenant_id, code) WHERE status = 'draft';

CREATE FUNCTION logbook.template_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF OLD.status <> 'draft' AND (NEW.columns IS DISTINCT FROM OLD.columns OR NEW.name IS DISTINCT FROM OLD.name
      OR NEW.verify_all IS DISTINCT FROM OLD.verify_all OR NEW.purpose IS DISTINCT FROM OLD.purpose) THEN
    RAISE EXCEPTION 'an approved template cannot be changed; make a new version'
      USING ERRCODE = 'check_violation', HINT = 'template_locked';
  END IF;
  IF OLD.status = 'retired' AND NEW.status <> 'retired' THEN
    RAISE EXCEPTION 'a retired template cannot come back' USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END
$$;
CREATE TRIGGER template_guard BEFORE UPDATE ON logbook.template
  FOR EACH ROW EXECUTE FUNCTION logbook.template_guard();

CREATE TABLE logbook.logbook (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id      uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  number         text NOT NULL,
  title          text NOT NULL,
  template_id    uuid NOT NULL REFERENCES logbook.template (id),
  department_id  uuid REFERENCES core.department (id),
  location       text,
  status         text NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'closed')),
  opened_by      uuid NOT NULL REFERENCES core.app_user (id),
  opened_at      timestamptz NOT NULL DEFAULT clock_timestamp(),
  closed_by      uuid REFERENCES core.app_user (id),
  closed_at      timestamptz,
  updated_at     timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version    integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, number)
);

-- A logbook can only use an approved template.
CREATE FUNCTION logbook.logbook_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'INSERT' AND NOT EXISTS (SELECT 1 FROM logbook.template t WHERE t.id = NEW.template_id AND t.status = 'effective') THEN
    RAISE EXCEPTION 'a logbook needs an approved template' USING ERRCODE = 'check_violation';
  END IF;
  IF TG_OP = 'UPDATE' AND NEW.template_id <> OLD.template_id THEN
    RAISE EXCEPTION 'a logbook keeps its template version' USING ERRCODE = 'check_violation';
  END IF;
  IF TG_OP = 'UPDATE' AND OLD.status = 'closed' AND NEW.status <> 'closed' THEN
    RAISE EXCEPTION 'a closed logbook cannot be reopened' USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END
$$;
CREATE TRIGGER logbook_guard BEFORE INSERT OR UPDATE ON logbook.logbook
  FOR EACH ROW EXECUTE FUNCTION logbook.logbook_guard();

CREATE TABLE logbook.entry (
  id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id          uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  logbook_id         uuid NOT NULL REFERENCES logbook.logbook (id),
  seq_no             integer NOT NULL CHECK (seq_no > 0),
  values             jsonb NOT NULL CHECK (jsonb_typeof(values) = 'object'),
  comment            text,
  entered_by         uuid NOT NULL REFERENCES core.app_user (id),
  entered_at         timestamptz NOT NULL DEFAULT clock_timestamp(),
  needs_verification boolean NOT NULL,
  status             text NOT NULL CHECK (status IN ('recorded', 'awaiting_verification', 'verified', 'corrected')),
  verified_by        uuid REFERENCES core.app_user (id),
  verified_at        timestamptz,
  corrects_id        uuid REFERENCES logbook.entry (id),
  correction_reason  text,
  updated_at         timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version        integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, logbook_id, seq_no),
  CHECK (corrects_id IS NULL OR length(btrim(coalesce(correction_reason, ''))) > 2)
);
CREATE INDEX entry_by_logbook ON logbook.entry (logbook_id, seq_no);
CREATE UNIQUE INDEX entry_corrected_once ON logbook.entry (corrects_id) WHERE corrects_id IS NOT NULL;

-- What was entered, by whom and when never changes. Only the status moves on,
-- and a verifier is never the person who made the entry.
CREATE FUNCTION logbook.entry_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'INSERT' THEN
    IF NOT EXISTS (SELECT 1 FROM logbook.logbook l WHERE l.id = NEW.logbook_id AND l.status = 'open') THEN
      RAISE EXCEPTION 'entries can only be made in an open logbook' USING ERRCODE = 'check_violation';
    END IF;
    IF NEW.entered_by IS DISTINCT FROM core.current_user_id() THEN
      RAISE EXCEPTION 'an entry is made by the signed-in person' USING ERRCODE = 'insufficient_privilege';
    END IF;
    NEW.entered_at := clock_timestamp();
    RETURN NEW;
  END IF;
  IF OLD.status = 'corrected' THEN
    RAISE EXCEPTION 'a corrected entry stays as it is' USING ERRCODE = 'check_violation';
  END IF;
  IF NEW.values IS DISTINCT FROM OLD.values OR NEW.entered_by <> OLD.entered_by OR NEW.entered_at <> OLD.entered_at
     OR NEW.seq_no <> OLD.seq_no OR NEW.logbook_id <> OLD.logbook_id OR NEW.comment IS DISTINCT FROM OLD.comment
     OR NEW.corrects_id IS DISTINCT FROM OLD.corrects_id THEN
    RAISE EXCEPTION 'a logbook entry cannot be changed; record a correction instead'
      USING ERRCODE = 'check_violation', HINT = 'entry_locked';
  END IF;
  IF NEW.status = 'verified' AND OLD.status <> 'verified' THEN
    IF NEW.verified_by IS NULL OR NEW.verified_by = NEW.entered_by THEN
      RAISE EXCEPTION 'an entry is verified by a second person' USING ERRCODE = 'check_violation',
        HINT = 'segregation_of_duties';
    END IF;
    IF NEW.verified_by IS DISTINCT FROM core.current_user_id() THEN
      RAISE EXCEPTION 'verification is made by the signed-in person' USING ERRCODE = 'insufficient_privilege';
    END IF;
    NEW.verified_at := clock_timestamp();
  END IF;
  RETURN NEW;
END
$$;
CREATE TRIGGER entry_guard BEFORE INSERT OR UPDATE ON logbook.entry
  FOR EACH ROW EXECUTE FUNCTION logbook.entry_guard();

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['logbook.template', 'logbook.logbook', 'logbook.entry'] LOOP
    PERFORM core.enable_tenant_rls(t::regclass);
    EXECUTE format('CREATE TRIGGER touch BEFORE UPDATE ON %s FOR EACH ROW EXECUTE FUNCTION core.touch_row()', t);
    EXECUTE format('CREATE TRIGGER audit_capture AFTER INSERT OR UPDATE ON %s '
                   'FOR EACH ROW EXECUTE FUNCTION audit.capture(%L, %L)', t, 'reason', 'id');
    EXECUTE format('CREATE TRIGGER no_delete BEFORE DELETE ON %s FOR EACH ROW EXECUTE FUNCTION core.forbid_delete()', t);
  END LOOP;
END
$$;

-- The next entry number in a logbook. Locking the logbook row puts concurrent
-- entries in order; the unique (logbook, seq_no) key is the final guard.
CREATE FUNCTION logbook.next_entry_no(p_logbook uuid) RETURNS integer
LANGUAGE plpgsql AS $$
DECLARE n integer;
BEGIN
  PERFORM 1 FROM logbook.logbook WHERE id = p_logbook AND status = 'open' FOR UPDATE;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'entries can only be made in an open logbook' USING ERRCODE = 'check_violation';
  END IF;
  SELECT coalesce(max(seq_no), 0) + 1 INTO n FROM logbook.entry WHERE logbook_id = p_logbook;
  RETURN n;
END
$$;

REVOKE ALL ON FUNCTION logbook.template_guard(), logbook.logbook_guard(), logbook.entry_guard(),
  logbook.next_entry_no(uuid) FROM PUBLIC;
GRANT USAGE ON SCHEMA logbook TO ardva_app;
GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA logbook TO ardva_app;
GRANT EXECUTE ON FUNCTION logbook.next_entry_no(uuid) TO ardva_app;
