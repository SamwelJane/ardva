-- 0004_permissions_provisioning_grants.sql
-- Permission catalogue, standard roles, company provisioning and privileges.
-- Run as ardva_owner.

-- Foundation permissions have module_code NULL: they exist in every company.
CREATE TABLE platform.permission (
  code         text PRIMARY KEY CHECK (code ~ '^[a-z_]+\.[a-z_]+$'),
  module_code  text REFERENCES platform.module (code),
  description  text NOT NULL
);
INSERT INTO platform.permission (code, module_code, description) VALUES
  ('users.read',          NULL, 'See the people in the company and their roles'),
  ('users.manage',        NULL, 'Add people, change their details, roles and status, reset passwords'),
  ('roles.manage',        NULL, 'Create and change roles and their permissions'),
  ('departments.manage',  NULL, 'Create and change sites and departments'),
  ('settings.manage',     NULL, 'Change company security settings'),
  ('modules.manage',      NULL, 'Switch modules on or off for the company'),
  ('numbering.manage',    NULL, 'Set up record numbering patterns'),
  ('audit.read',          NULL, 'Read the audit trail'),
  ('audit.verify',        NULL, 'Run the audit trail integrity check'),
  ('signatures.read',     NULL, 'See the signatures on any record'),
  ('files.upload',        NULL, 'Upload files and attachments'),
  ('support.grant',       NULL, 'Grant Ardva support time-limited access under the contract clause');

-- Standard roles every new company starts with. Companies add their own.
CREATE TABLE platform.role_template (
  code         text PRIMARY KEY,
  name         text NOT NULL,
  description  text NOT NULL,
  permissions  text[] NOT NULL
);
INSERT INTO platform.role_template (code, name, description, permissions) VALUES
  ('company_admin', 'Company administrator', 'Runs users, roles, departments, settings and module switches',
     ARRAY['users.read', 'users.manage', 'roles.manage', 'departments.manage', 'settings.manage',
           'modules.manage', 'numbering.manage', 'audit.read', 'signatures.read', 'support.grant']),
  ('qa_head', 'Head of quality assurance', 'Reads and verifies the audit trail, sees all signatures',
     ARRAY['users.read', 'audit.read', 'audit.verify', 'signatures.read', 'files.upload']),
  ('auditor', 'Auditor (read only)', 'Reads the audit trail and signatures during an audit or inspection',
     ARRAY['users.read', 'audit.read', 'signatures.read']),
  ('staff', 'Staff member', 'Every person; module roles add what they may do',
     ARRAY['files.upload']);

CREATE FUNCTION platform.check_role_template() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF EXISTS (SELECT 1 FROM unnest(NEW.permissions) p WHERE p NOT IN (SELECT code FROM platform.permission)) THEN
    RAISE EXCEPTION 'unknown permission in role template %', NEW.code;
  END IF;
  RETURN NEW;
END
$$;
CREATE TRIGGER role_template_check BEFORE INSERT OR UPDATE ON platform.role_template
  FOR EACH ROW EXECUTE FUNCTION platform.check_role_template();

-- A company role may only hold known permissions.
CREATE FUNCTION core.check_role_permissions() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, core, platform AS $$
BEGIN
  IF EXISTS (SELECT 1 FROM unnest(NEW.permissions) p WHERE p NOT IN (SELECT code FROM platform.permission)) THEN
    RAISE EXCEPTION 'unknown permission in role %', NEW.code USING ERRCODE = 'check_violation';
  END IF;
  IF TG_OP = 'UPDATE' AND OLD.is_system AND (NEW.code <> OLD.code OR NOT NEW.is_system) THEN
    RAISE EXCEPTION 'a standard role keeps its code' USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END
$$;
CREATE TRIGGER role_permissions_check BEFORE INSERT OR UPDATE ON core.role
  FOR EACH ROW EXECUTE FUNCTION core.check_role_permissions();

-- Creates a company with its settings, module switches (all off), standard roles
-- and first administrator. Called by the platform console, which never reads
-- company records itself.
CREATE FUNCTION core.provision_tenant(
  p_code text, p_name text, p_hosting text, p_industry text, p_time_zone text, p_is_demo boolean,
  p_admin_username text, p_admin_full_name text, p_admin_email text, p_admin_password_hash text,
  p_staff_name text)
RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, core, platform, audit AS $$
DECLARE
  t uuid;
  admin_id uuid;
BEGIN
  IF coalesce(btrim(p_staff_name), '') = '' THEN
    RAISE EXCEPTION 'the Ardva staff member provisioning the company must be named';
  END IF;
  INSERT INTO platform.tenant (code, name, hosting, industry, time_zone, is_demo)
  VALUES (p_code, p_name, p_hosting, p_industry, p_time_zone, p_is_demo)
  RETURNING id INTO t;

  PERFORM set_config('app.tenant_id', t::text, true);
  PERFORM set_config('app.user_id', '', true);
  PERFORM set_config('app.actor', 'Ardva platform: ' || p_staff_name, true);
  PERFORM set_config('app.reason', 'Company provisioned', true);

  INSERT INTO core.tenant_setting (tenant_id) VALUES (t);
  INSERT INTO core.tenant_module (tenant_id, module_code, enabled)
    SELECT t, m.code, false FROM platform.module m;
  INSERT INTO core.role (tenant_id, code, name, description, permissions, is_system)
    SELECT t, rt.code, rt.name, rt.description, rt.permissions, true FROM platform.role_template rt;

  INSERT INTO core.app_user (tenant_id, username, full_name, email, password_hash, must_change_password)
  VALUES (t, p_admin_username, p_admin_full_name, p_admin_email, p_admin_password_hash, true)
  RETURNING id INTO admin_id;
  INSERT INTO core.password_history (tenant_id, user_id, password_hash) VALUES (t, admin_id, p_admin_password_hash);

  INSERT INTO core.role_assignment (tenant_id, user_id, role_id)
    SELECT t, admin_id, r.id FROM core.role r WHERE r.tenant_id = t AND r.code IN ('company_admin', 'staff');

  PERFORM set_config('app.reason', '', true);
  RETURN t;
END
$$;

-- ---------------------------------------------------------------------------
-- Privileges
-- ---------------------------------------------------------------------------
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA core, audit, platform FROM PUBLIC;
ALTER DEFAULT PRIVILEGES IN SCHEMA core, audit, platform REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;

-- Application
GRANT USAGE ON SCHEMA platform, core, audit TO ardva_app;
GRANT SELECT ON platform.tenant, platform.module, platform.permission, platform.role_template TO ardva_app;
GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA core TO ardva_app;
REVOKE UPDATE ON core.e_signature, core.password_history FROM ardva_app;
GRANT SELECT ON audit.audit_event TO ardva_app;
GRANT EXECUTE ON FUNCTION
  core.current_tenant(), core.current_user_id(), core.current_actor(), core.current_reason(),
  core.next_number(text), core.format_number(text, bigint, date), core.user_permissions(uuid),
  audit.log_event(text, text, text, jsonb, text), audit.verify_chain(uuid),
  audit.hash_of(text, uuid, timestamptz, uuid, text, text, text, text, jsonb, text, uuid)
TO ardva_app;

-- Platform console: configuration only.
GRANT USAGE ON SCHEMA platform TO ardva_platform;
GRANT USAGE ON SCHEMA core TO ardva_platform;
GRANT SELECT, INSERT, UPDATE ON platform.tenant TO ardva_platform;
GRANT SELECT ON platform.module, platform.permission, platform.role_template TO ardva_platform;
GRANT EXECUTE ON FUNCTION core.current_tenant() TO ardva_platform;
GRANT EXECUTE ON FUNCTION core.provision_tenant(text, text, text, text, text, boolean, text, text, text, text, text)
  TO ardva_platform;
