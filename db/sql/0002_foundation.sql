-- 0002_foundation.sql
-- Platform foundation: schemas, request context, tenants, the module catalogue,
-- organisation, users, roles, sessions, settings, numbering, files.
-- The foundation is part of every installation and is NOT a module:
-- platform.module lists only the seven switchable modules.
--
-- Run as ardva_owner (migrations do SET ROLE ardva_owner).

CREATE SCHEMA platform;
CREATE SCHEMA core;
CREATE SCHEMA audit;
REVOKE ALL ON SCHEMA public FROM PUBLIC;

-- ---------------------------------------------------------------------------
-- Request context. The API sets these with set_config(..., true) at the start
-- of every transaction, so they end with the transaction.
--   app.tenant_id  the company the request works in
--   app.user_id    the signed-in person (null for platform provisioning)
--   app.actor      text shown in the audit trail when there is no user
--   app.reason     the reason for a change, where GMP needs one
-- ---------------------------------------------------------------------------
CREATE FUNCTION core.current_tenant() RETURNS uuid
LANGUAGE sql STABLE AS $$ SELECT nullif(current_setting('app.tenant_id', true), '')::uuid $$;

CREATE FUNCTION core.current_user_id() RETURNS uuid
LANGUAGE sql STABLE AS $$ SELECT nullif(current_setting('app.user_id', true), '')::uuid $$;

CREATE FUNCTION core.current_actor() RETURNS text
LANGUAGE sql STABLE AS $$ SELECT nullif(current_setting('app.actor', true), '') $$;

CREATE FUNCTION core.current_reason() RETURNS text
LANGUAGE sql STABLE AS $$ SELECT nullif(btrim(current_setting('app.reason', true)), '') $$;

-- Applies the tenant isolation policy to a company table.
CREATE FUNCTION core.enable_tenant_rls(tbl regclass) RETURNS void
LANGUAGE plpgsql AS $$
BEGIN
  EXECUTE format('ALTER TABLE %s ENABLE ROW LEVEL SECURITY', tbl);
  EXECUTE format('ALTER TABLE %s FORCE ROW LEVEL SECURITY', tbl);
  EXECUTE format(
    'CREATE POLICY tenant_isolation ON %s USING (tenant_id = core.current_tenant()) '
    'WITH CHECK (tenant_id = core.current_tenant())', tbl);
END
$$;

-- Keeps row_version and updated_at current on every update.
CREATE FUNCTION core.touch_row() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  NEW.row_version := OLD.row_version + 1;
  NEW.updated_at := clock_timestamp();
  RETURN NEW;
END
$$;

-- ---------------------------------------------------------------------------
-- Platform schema: Ardva configuration, no company records.
-- ---------------------------------------------------------------------------
CREATE TABLE platform.tenant (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  code         text NOT NULL UNIQUE CHECK (code ~ '^[A-Z0-9][A-Z0-9-]{1,19}$'),
  name         text NOT NULL CHECK (length(btrim(name)) > 1),
  status       text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'suspended', 'closed')),
  hosting      text NOT NULL DEFAULT 'cloud' CHECK (hosting IN ('cloud', 'on_premise')),
  industry     text NOT NULL DEFAULT 'pharma' CHECK (industry IN ('pharma', 'food')),
  time_zone    text NOT NULL DEFAULT 'Africa/Nairobi',
  is_demo      boolean NOT NULL DEFAULT false,
  created_at   timestamptz NOT NULL DEFAULT clock_timestamp(),
  updated_at   timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version  integer NOT NULL DEFAULT 1
);
CREATE TRIGGER tenant_touch BEFORE UPDATE ON platform.tenant
  FOR EACH ROW EXECUTE FUNCTION core.touch_row();

ALTER TABLE platform.tenant ENABLE ROW LEVEL SECURITY;
ALTER TABLE platform.tenant FORCE ROW LEVEL SECURITY;
CREATE POLICY app_own_tenant ON platform.tenant FOR SELECT TO ardva_app
  USING (id = core.current_tenant());
CREATE POLICY platform_all ON platform.tenant TO ardva_platform
  USING (true) WITH CHECK (true);
CREATE POLICY owner_all ON platform.tenant TO ardva_owner
  USING (true) WITH CHECK (true);

-- The seven switchable modules. The foundation is not listed: it is the system.
CREATE TABLE platform.module (
  code         text PRIMARY KEY CHECK (code ~ '^[a-z_]+$'),
  name         text NOT NULL UNIQUE,
  sort         smallint NOT NULL UNIQUE,
  description  text NOT NULL
);
INSERT INTO platform.module (code, name, sort, description) VALUES
  ('documents',   'Document management',            1, 'Site documents, SOPs and batch records, specifications and protocols, records and e-logbooks'),
  ('quality',     'Quality management',             2, 'Deviations, CAPA, change control, complaints, audits, suppliers, management review'),
  ('warehouse',   'Warehouse, materials and sales', 3, 'Materials, receipt, lots and status, stock, orders and dispatch, serialisation'),
  ('production',  'Production and QC laboratory',   4, 'Batch records, line clearance, release, QC samples and results, stability'),
  ('engineering', 'Facility and engineering',       5, 'Assets, calibration, qualification, maintenance, utilities and environmental monitoring'),
  ('analytics',   'Data analytics',                 6, 'Dashboards, the KPI catalogue, reports, AI register, data integrity programme'),
  ('training',    'Training and personnel',         7, 'Training from SOPs, curricula, assessments, records, hygiene and gowning, visitors');

-- ---------------------------------------------------------------------------
-- Company tables (row-level security on tenant_id).
-- ---------------------------------------------------------------------------
CREATE TABLE core.tenant_setting (
  tenant_id                  uuid PRIMARY KEY DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  password_min_length        smallint NOT NULL DEFAULT 12 CHECK (password_min_length BETWEEN 8 AND 64),
  password_max_age_days      smallint NOT NULL DEFAULT 90 CHECK (password_max_age_days BETWEEN 0 AND 730),
  password_history           smallint NOT NULL DEFAULT 5 CHECK (password_history BETWEEN 0 AND 24),
  lockout_threshold          smallint NOT NULL DEFAULT 5 CHECK (lockout_threshold BETWEEN 3 AND 10),
  lockout_minutes            smallint NOT NULL DEFAULT 30 CHECK (lockout_minutes BETWEEN 5 AND 1440),
  session_idle_minutes       smallint NOT NULL DEFAULT 15 CHECK (session_idle_minutes BETWEEN 5 AND 240),
  mfa_required               boolean NOT NULL DEFAULT true,
  signature_second_factor    boolean NOT NULL DEFAULT false,
  updated_at                 timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version                integer NOT NULL DEFAULT 1
);

CREATE TABLE core.tenant_module (
  tenant_id    uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  module_code  text NOT NULL REFERENCES platform.module (code),
  enabled      boolean NOT NULL DEFAULT false,
  updated_at   timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version  integer NOT NULL DEFAULT 1,
  PRIMARY KEY (tenant_id, module_code)
);

CREATE TABLE core.site (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id    uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  code         text NOT NULL CHECK (code ~ '^[A-Z0-9][A-Z0-9-]{0,19}$'),
  name         text NOT NULL,
  address      text,
  active       boolean NOT NULL DEFAULT true,
  updated_at   timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version  integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, code)
);

CREATE TABLE core.department (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id    uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  site_id      uuid REFERENCES core.site (id),
  code         text NOT NULL CHECK (code ~ '^[A-Z0-9][A-Z0-9-]{0,19}$'),
  name         text NOT NULL,
  active       boolean NOT NULL DEFAULT true,
  updated_at   timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version  integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, code)
);

CREATE TABLE core.app_user (
  id                    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id             uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  username              text NOT NULL CHECK (username ~ '^[a-z0-9][a-z0-9._-]{2,39}$'),
  full_name             text NOT NULL CHECK (length(btrim(full_name)) > 1),
  email                 text CHECK (email IS NULL OR email ~ '^[^@\s]+@[^@\s]+\.[^@\s]+$'),
  job_title             text,
  department_id         uuid REFERENCES core.department (id),
  status                text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'locked', 'disabled')),
  password_hash         text NOT NULL,
  password_changed_at   timestamptz NOT NULL DEFAULT clock_timestamp(),
  must_change_password  boolean NOT NULL DEFAULT true,
  failed_attempts       smallint NOT NULL DEFAULT 0,
  locked_until          timestamptz,
  mfa_secret_enc        text,
  mfa_enabled           boolean NOT NULL DEFAULT false,
  mfa_last_step         bigint,
  badge_hash            text,
  pin_hash              text,
  last_sign_in_at       timestamptz,
  created_at            timestamptz NOT NULL DEFAULT clock_timestamp(),
  updated_at            timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version           integer NOT NULL DEFAULT 1
);
CREATE UNIQUE INDEX app_user_username ON core.app_user (tenant_id, username);
CREATE UNIQUE INDEX app_user_badge ON core.app_user (tenant_id, badge_hash) WHERE badge_hash IS NOT NULL;

CREATE TABLE core.password_history (
  id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  tenant_id      uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  user_id        uuid NOT NULL REFERENCES core.app_user (id),
  password_hash  text NOT NULL,
  created_at     timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX password_history_user ON core.password_history (user_id, created_at DESC);

-- Permissions are dotted codes such as 'users.manage' or 'audit.read'.
CREATE TABLE core.role (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id    uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  code         text NOT NULL CHECK (code ~ '^[a-z][a-z0-9_]{1,39}$'),
  name         text NOT NULL,
  description  text NOT NULL DEFAULT '',
  permissions  text[] NOT NULL DEFAULT '{}',
  is_system    boolean NOT NULL DEFAULT false,
  active       boolean NOT NULL DEFAULT true,
  updated_at   timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version  integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, code)
);

-- A role held by a person, optionally limited to one department and a period.
CREATE TABLE core.role_assignment (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id      uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  user_id        uuid NOT NULL REFERENCES core.app_user (id),
  role_id        uuid NOT NULL REFERENCES core.role (id),
  department_id  uuid REFERENCES core.department (id),
  valid_from     date NOT NULL DEFAULT current_date,
  valid_to       date,
  active         boolean NOT NULL DEFAULT true,
  updated_at     timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version    integer NOT NULL DEFAULT 1,
  CHECK (valid_to IS NULL OR valid_to >= valid_from)
);
CREATE INDEX role_assignment_user ON core.role_assignment (user_id) WHERE active;

-- Sessions: the token itself is never stored, only its SHA-256.
CREATE TABLE core.session (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id      uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  user_id        uuid NOT NULL REFERENCES core.app_user (id),
  token_hash     text NOT NULL UNIQUE CHECK (token_hash ~ '^[0-9a-f]{64}$'),
  mfa_verified   boolean NOT NULL DEFAULT false,
  created_at     timestamptz NOT NULL DEFAULT clock_timestamp(),
  last_seen_at   timestamptz NOT NULL DEFAULT clock_timestamp(),
  expires_at     timestamptz NOT NULL,
  revoked_at     timestamptz,
  ip             inet,
  user_agent     text
);
CREATE INDEX session_by_user ON core.session (user_id) WHERE revoked_at IS NULL;

-- Company numbering, e.g. pattern 'DEV-{YYYY}-{SEQ:4}' gives DEV-2027-0001.
CREATE TABLE core.number_sequence (
  tenant_id        uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  key              text NOT NULL CHECK (key ~ '^[a-z][a-z0-9_.]{1,39}$'),
  pattern          text NOT NULL CHECK (pattern LIKE '%{SEQ%'),
  next_value       bigint NOT NULL DEFAULT 1 CHECK (next_value > 0),
  reset_yearly     boolean NOT NULL DEFAULT true,
  last_reset_year  integer,
  updated_at       timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version      integer NOT NULL DEFAULT 1,
  PRIMARY KEY (tenant_id, key)
);

-- Files live in object storage; the database keeps the checksum and class.
CREATE TABLE core.file_object (
  id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id        uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  sha256           text NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
  size_bytes       bigint NOT NULL CHECK (size_bytes >= 0),
  content_type     text NOT NULL,
  original_name    text NOT NULL,
  storage_key      text NOT NULL UNIQUE,
  retention_class  text NOT NULL DEFAULT 'gmp_record',
  legal_hold       boolean NOT NULL DEFAULT false,
  created_by       uuid REFERENCES core.app_user (id),
  created_at       timestamptz NOT NULL DEFAULT clock_timestamp(),
  updated_at       timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version      integer NOT NULL DEFAULT 1
);

-- Ardva support may view company records only under a grant the company
-- makes in its own system, naming the contract clause; every view is logged.
CREATE TABLE core.support_access_grant (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id     uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  granted_by    uuid NOT NULL REFERENCES core.app_user (id),
  clause_ref    text NOT NULL CHECK (length(btrim(clause_ref)) > 0),
  purpose       text NOT NULL CHECK (length(btrim(purpose)) > 0),
  valid_from    timestamptz NOT NULL DEFAULT clock_timestamp(),
  valid_to      timestamptz NOT NULL,
  revoked_at    timestamptz,
  updated_at    timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version   integer NOT NULL DEFAULT 1,
  CHECK (valid_to > valid_from),
  CHECK (valid_to <= valid_from + interval '30 days')
);

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY[
    'core.tenant_setting', 'core.tenant_module', 'core.site', 'core.department',
    'core.app_user', 'core.password_history', 'core.role', 'core.role_assignment',
    'core.session', 'core.number_sequence', 'core.file_object', 'core.support_access_grant']
  LOOP
    PERFORM core.enable_tenant_rls(t::regclass);
  END LOOP;
  FOREACH t IN ARRAY ARRAY[
    'core.tenant_setting', 'core.tenant_module', 'core.site', 'core.department',
    'core.app_user', 'core.role', 'core.role_assignment', 'core.number_sequence',
    'core.file_object', 'core.support_access_grant']
  LOOP
    EXECUTE format('CREATE TRIGGER touch BEFORE UPDATE ON %s FOR EACH ROW EXECUTE FUNCTION core.touch_row()', t);
  END LOOP;
END
$$;

-- File facts never change once stored; only retention and legal hold may.
CREATE FUNCTION core.file_object_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.sha256 <> OLD.sha256 OR NEW.size_bytes <> OLD.size_bytes
     OR NEW.storage_key <> OLD.storage_key OR NEW.content_type <> OLD.content_type
     OR NEW.original_name <> OLD.original_name OR NEW.created_by IS DISTINCT FROM OLD.created_by THEN
    RAISE EXCEPTION 'file facts cannot be changed' USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END
$$;
CREATE TRIGGER file_object_guard BEFORE UPDATE ON core.file_object
  FOR EACH ROW EXECUTE FUNCTION core.file_object_guard();

-- Next number for a key, formatted with its pattern. Locks the sequence row,
-- so numbers are never duplicated; a rolled-back transaction gives its number back.
CREATE FUNCTION core.format_number(pattern text, seq bigint, at_date date) RETURNS text
LANGUAGE plpgsql IMMUTABLE AS $$
DECLARE
  out text := pattern;
  m text[];
  width int;
BEGIN
  out := replace(out, '{YYYY}', to_char(at_date, 'YYYY'));
  out := replace(out, '{YY}', to_char(at_date, 'YY'));
  out := replace(out, '{MM}', to_char(at_date, 'MM'));
  m := regexp_match(out, '\{SEQ(?::(\d+))?\}');
  IF m IS NULL THEN
    RAISE EXCEPTION 'pattern has no {SEQ} part: %', pattern;
  END IF;
  width := coalesce(m[1]::int, 1);
  RETURN regexp_replace(out, '\{SEQ(?::\d+)?\}', lpad(seq::text, greatest(width, length(seq::text)), '0'));
END
$$;

CREATE FUNCTION core.next_number(seq_key text) RETURNS text
LANGUAGE plpgsql AS $$
DECLARE
  r core.number_sequence;
  today date := (clock_timestamp() AT TIME ZONE 'UTC')::date;
  yr int := extract(year FROM today)::int;
  value bigint;
BEGIN
  SELECT * INTO r FROM core.number_sequence
   WHERE tenant_id = core.current_tenant() AND key = seq_key
   FOR UPDATE;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'no numbering set up for %', seq_key USING ERRCODE = 'no_data_found';
  END IF;
  IF r.reset_yearly AND r.last_reset_year IS DISTINCT FROM yr THEN
    value := 1;
  ELSE
    value := r.next_value;
  END IF;
  -- Issuing a number is not a configuration change: audit.capture skips it.
  PERFORM set_config('app.numbering', '1', true);
  UPDATE core.number_sequence
     SET next_value = value + 1, last_reset_year = yr
   WHERE tenant_id = r.tenant_id AND key = r.key;
  PERFORM set_config('app.numbering', '', true);
  RETURN core.format_number(r.pattern, value, today);
END
$$;

-- Effective permissions of the current user, with the department each applies to
-- (null department = all departments).
CREATE FUNCTION core.user_permissions(uid uuid)
RETURNS TABLE (permission text, department_id uuid)
LANGUAGE sql STABLE AS $$
  SELECT DISTINCT unnest(r.permissions), ra.department_id
    FROM core.role_assignment ra
    JOIN core.role r ON r.id = ra.role_id AND r.active
   WHERE ra.user_id = uid AND ra.active
     AND ra.valid_from <= current_date
     AND (ra.valid_to IS NULL OR ra.valid_to >= current_date)
$$;
