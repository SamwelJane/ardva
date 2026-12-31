-- 0006_documents.sql
-- Module: Document management. Controlled documents in four groups, versions
-- that lock once submitted, one effective version per document, periodic review,
-- controlled copies. Signatures use core.e_signature (record 'docs.document_version').
-- Run as ardva_owner.

CREATE SCHEMA docs;

-- Module permissions and the roles a company gets when it switches the module on.
ALTER TABLE platform.role_template ADD COLUMN module_code text REFERENCES platform.module (code);

INSERT INTO platform.permission (code, module_code, description) VALUES
  ('docs.read',     'documents', 'Read effective documents and their history'),
  ('docs.author',   'documents', 'Create documents and new versions, and submit them for review'),
  ('docs.review',   'documents', 'Review a submitted version'),
  ('docs.approve',  'documents', 'Approve a reviewed version, retire documents'),
  ('docs.release',  'documents', 'Release an approved version for use (quality assurance)'),
  ('docs.copies',   'documents', 'Issue and retrieve controlled copies');

INSERT INTO platform.role_template (code, name, description, permissions, module_code) VALUES
  ('doc_author', 'Document author', 'Writes documents and new versions',
     ARRAY['docs.read', 'docs.author'], 'documents'),
  ('doc_reviewer', 'Document reviewer', 'Reviews submitted versions',
     ARRAY['docs.read', 'docs.review'], 'documents'),
  ('doc_approver', 'Document approver', 'Approves reviewed versions, usually the department head',
     ARRAY['docs.read', 'docs.approve'], 'documents'),
  ('doc_qa_release', 'QA document release', 'Releases approved versions for use',
     ARRAY['docs.read', 'docs.release'], 'documents'),
  ('doc_controller', 'Document controller', 'Issues and retrieves controlled copies',
     ARRAY['docs.read', 'docs.copies'], 'documents'),
  ('doc_reader', 'Document reader', 'Reads effective documents',
     ARRAY['docs.read'], 'documents');

-- The four document groups (the prototype's groups, without level numbers).
CREATE TABLE platform.document_group (
  code  text PRIMARY KEY CHECK (code ~ '^[a-z_]+$'),
  name  text NOT NULL UNIQUE,
  sort  smallint NOT NULL UNIQUE
);
INSERT INTO platform.document_group (code, name, sort) VALUES
  ('site',       'Site documents', 1),
  ('sop_bmr',    'SOPs and batch manufacturing records', 2),
  ('protocols',  'Protocols, specifications, work instructions and testing procedures', 3),
  ('records',    'Records and logbooks', 4);

CREATE TABLE docs.document (
  id                     uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id              uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  number                 text NOT NULL,
  title                  text NOT NULL CHECK (length(btrim(title)) > 2),
  group_code             text NOT NULL REFERENCES platform.document_group (code),
  doc_type               text NOT NULL CHECK (doc_type IN ('site_master_file', 'policy', 'quality_manual', 'sop', 'bmr',
                           'protocol', 'specification', 'work_instruction', 'test_procedure', 'form', 'logbook_form')),
  department_id          uuid REFERENCES core.department (id),
  review_period_months   smallint NOT NULL DEFAULT 24 CHECK (review_period_months BETWEEN 6 AND 60),
  review_due             date,
  status                 text NOT NULL DEFAULT 'new' CHECK (status IN ('new', 'effective', 'retired')),
  created_by             uuid NOT NULL REFERENCES core.app_user (id),
  created_at             timestamptz NOT NULL DEFAULT clock_timestamp(),
  updated_at             timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version            integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, number)
);

CREATE TABLE docs.document_version (
  id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id        uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  document_id      uuid NOT NULL REFERENCES docs.document (id),
  version_no       integer NOT NULL CHECK (version_no > 0),
  status           text NOT NULL DEFAULT 'draft' CHECK (status IN
                     ('draft', 'in_review', 'in_approval', 'approved', 'released', 'effective', 'superseded', 'retired')),
  title            text NOT NULL,
  body             text NOT NULL DEFAULT '',
  file_id          uuid REFERENCES core.file_object (id),
  change_summary   text NOT NULL CHECK (length(btrim(change_summary)) > 2),
  author_id        uuid NOT NULL REFERENCES core.app_user (id),
  effective_from   date,
  effective_at     timestamptz,
  ended_at         timestamptz,
  created_at       timestamptz NOT NULL DEFAULT clock_timestamp(),
  updated_at       timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version      integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, document_id, version_no)
);
-- At most one effective version, and at most one version being worked on.
CREATE UNIQUE INDEX document_one_effective ON docs.document_version (document_id) WHERE status = 'effective';
CREATE UNIQUE INDEX document_one_open ON docs.document_version (document_id)
  WHERE status IN ('draft', 'in_review', 'in_approval', 'approved', 'released');

-- Content is editable only while the version is a draft.
CREATE FUNCTION docs.version_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF OLD.status <> 'draft' AND (NEW.title IS DISTINCT FROM OLD.title OR NEW.body IS DISTINCT FROM OLD.body
      OR NEW.file_id IS DISTINCT FROM OLD.file_id OR NEW.change_summary IS DISTINCT FROM OLD.change_summary) THEN
    RAISE EXCEPTION 'the content of a submitted version cannot be changed; return it to draft first'
      USING ERRCODE = 'check_violation', HINT = 'version_locked';
  END IF;
  IF NEW.version_no <> OLD.version_no OR NEW.document_id <> OLD.document_id OR NEW.author_id <> OLD.author_id THEN
    RAISE EXCEPTION 'a version keeps its document, number and author' USING ERRCODE = 'check_violation';
  END IF;
  IF OLD.status IN ('superseded', 'retired') AND NEW.status <> OLD.status THEN
    RAISE EXCEPTION 'a superseded or retired version cannot come back' USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END
$$;
CREATE TRIGGER version_guard BEFORE UPDATE ON docs.document_version
  FOR EACH ROW EXECUTE FUNCTION docs.version_guard();

CREATE TABLE docs.controlled_copy (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id      uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  version_id     uuid NOT NULL REFERENCES docs.document_version (id),
  copy_no        integer NOT NULL CHECK (copy_no > 0),
  holder         text NOT NULL CHECK (length(btrim(holder)) > 1),
  location       text,
  issued_by      uuid NOT NULL REFERENCES core.app_user (id),
  issued_at      timestamptz NOT NULL DEFAULT clock_timestamp(),
  retrieved_by   uuid REFERENCES core.app_user (id),
  retrieved_at   timestamptz,
  status         text NOT NULL DEFAULT 'issued' CHECK (status IN ('issued', 'retrieved', 'lost')),
  updated_at     timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version    integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, version_id, copy_no)
);

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['docs.document', 'docs.document_version', 'docs.controlled_copy'] LOOP
    PERFORM core.enable_tenant_rls(t::regclass);
    EXECUTE format('CREATE TRIGGER touch BEFORE UPDATE ON %s FOR EACH ROW EXECUTE FUNCTION core.touch_row()', t);
    EXECUTE format('CREATE TRIGGER audit_capture AFTER INSERT OR UPDATE ON %s '
                   'FOR EACH ROW EXECUTE FUNCTION audit.capture(%L, %L)', t, 'reason', 'id');
    EXECUTE format('CREATE TRIGGER no_delete BEFORE DELETE ON %s FOR EACH ROW EXECUTE FUNCTION core.forbid_delete()', t);
  END LOOP;
END
$$;

-- Adds the module's standard roles to a company that does not have them yet.
-- Called by the API when a module is switched on.
CREATE FUNCTION core.add_module_roles(p_module text) RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, core, platform AS $$
DECLARE n integer;
BEGIN
  INSERT INTO core.role (tenant_id, code, name, description, permissions, is_system)
  SELECT core.current_tenant(), rt.code, rt.name, rt.description, rt.permissions, true
    FROM platform.role_template rt
   WHERE rt.module_code = p_module
     AND NOT EXISTS (SELECT 1 FROM core.role r WHERE r.tenant_id = core.current_tenant() AND r.code = rt.code);
  GET DIAGNOSTICS n = ROW_COUNT;
  RETURN n;
END
$$;

-- Provisioning gives only the foundation roles; module roles come with the module
-- (core.add_module_roles). Same function as in 0004 apart from that filter.
CREATE OR REPLACE FUNCTION core.provision_tenant(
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
    SELECT t, rt.code, rt.name, rt.description, rt.permissions, true FROM platform.role_template rt
     WHERE rt.module_code IS NULL;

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

REVOKE ALL ON FUNCTION docs.version_guard(), core.add_module_roles(text) FROM PUBLIC;
GRANT USAGE ON SCHEMA docs TO ardva_app;
GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA docs TO ardva_app;
GRANT SELECT ON platform.document_group TO ardva_app, ardva_platform;
GRANT EXECUTE ON FUNCTION core.add_module_roles(text) TO ardva_app;
