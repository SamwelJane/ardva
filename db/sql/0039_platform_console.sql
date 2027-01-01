-- 0039_platform_console.sql
-- The Ardva platform console: staff roles, which companies a member of staff may see, agreements and module
-- entitlements, the versioned logbook library, logbook requests between a company and Ardva, and the adaptation of a
-- library logbook for one company. Ardva staff configure and propose; they read no company record and approve
-- nothing for a company: an adaptation becomes a draft format that the company's own quality unit approves.
-- Run as ardva_owner.

-- ---------------------------------------------------------------------------------------------
-- Staff: roles, and the companies a restricted member may see
-- ---------------------------------------------------------------------------------------------
ALTER TABLE platform.staff
  ADD COLUMN role text NOT NULL DEFAULT 'consultant' CHECK (role IN ('super_admin', 'operations', 'templates', 'support', 'consultant')),
  ADD COLUMN must_change_password boolean NOT NULL DEFAULT false,
  ADD COLUMN created_by uuid REFERENCES platform.staff (id);
UPDATE platform.staff SET role = 'super_admin';  -- until now every member of staff could do everything

CREATE FUNCTION platform.current_staff() RETURNS uuid LANGUAGE sql STABLE AS $$ SELECT nullif(current_setting('app.staff_id', true), '')::uuid $$;
CREATE FUNCTION platform.staff_role() RETURNS text LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, platform AS $$
  SELECT s.role FROM platform.staff s WHERE s.id = platform.current_staff() AND s.status = 'active'
$$;

CREATE FUNCTION platform.staff_guard() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, platform AS $$
BEGIN
  IF TG_OP = 'INSERT' THEN
    IF NOT EXISTS (SELECT 1 FROM platform.staff WHERE role = 'super_admin') THEN
      NEW.role := 'super_admin';  -- the first member of staff, made from the command line
    ELSIF platform.current_staff() IS NOT NULL AND platform.staff_role() IS DISTINCT FROM 'super_admin' THEN
      RAISE EXCEPTION 'only a super administrator adds staff' USING ERRCODE = '42501';
    END IF;
    RETURN NEW;
  END IF;
  IF (NEW.role, NEW.email) IS DISTINCT FROM (OLD.role, OLD.email) OR (NEW.status IS DISTINCT FROM OLD.status AND 'disabled' IN (NEW.status, OLD.status)) THEN
    IF platform.current_staff() IS NOT NULL AND platform.staff_role() IS DISTINCT FROM 'super_admin' THEN
      RAISE EXCEPTION 'only a super administrator changes staff accounts' USING ERRCODE = '42501';
    END IF;
    IF NEW.id = platform.current_staff() THEN
      RAISE EXCEPTION 'nobody changes their own role or status' USING ERRCODE = '42501';
    END IF;
    IF OLD.role = 'super_admin' AND (NEW.role <> 'super_admin' OR NEW.status = 'disabled')
       AND NOT EXISTS (SELECT 1 FROM platform.staff s WHERE s.id <> OLD.id AND s.role = 'super_admin' AND s.status <> 'disabled') THEN
      RAISE EXCEPTION 'the platform needs at least one super administrator' USING ERRCODE = 'check_violation';
    END IF;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER staff_guard BEFORE INSERT OR UPDATE ON platform.staff FOR EACH ROW EXECUTE FUNCTION platform.staff_guard();

CREATE TABLE platform.staff_company (
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  staff_id    uuid NOT NULL REFERENCES platform.staff (id),
  tenant_id   uuid NOT NULL REFERENCES platform.tenant (id),
  purpose     text NOT NULL CHECK (length(btrim(purpose)) BETWEEN 5 AND 300),
  starts_on   date NOT NULL DEFAULT current_date,
  ends_on     date NOT NULL,
  active      boolean NOT NULL DEFAULT true,
  created_by  uuid NOT NULL REFERENCES platform.staff (id),
  created_at  timestamptz NOT NULL DEFAULT clock_timestamp(),
  updated_at  timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version integer NOT NULL DEFAULT 1,
  CHECK (ends_on >= starts_on)
);
CREATE UNIQUE INDEX staff_company_once ON platform.staff_company (staff_id, tenant_id) WHERE active;

-- The companies the signed-in member of staff may see: all of them, or for a consultant those assigned today.
CREATE FUNCTION platform.may_see(p_tenant uuid) RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, platform AS $$
  SELECT CASE platform.staff_role() WHEN 'consultant' THEN EXISTS (SELECT 1 FROM platform.staff_company c WHERE c.staff_id = platform.current_staff() AND c.tenant_id = p_tenant
                                                                     AND c.active AND current_date BETWEEN c.starts_on AND c.ends_on)
         ELSE platform.staff_role() IS NOT NULL END
$$;
-- With no member of staff set (sign-in, command line) the console role sees the list of companies as before.
DROP POLICY platform_all ON platform.tenant;
CREATE POLICY platform_read ON platform.tenant FOR SELECT TO ardva_platform USING (platform.current_staff() IS NULL OR platform.may_see(id));
CREATE POLICY platform_add ON platform.tenant FOR INSERT TO ardva_platform WITH CHECK (platform.current_staff() IS NULL OR platform.staff_role() IN ('super_admin', 'operations'));
CREATE POLICY platform_change ON platform.tenant FOR UPDATE TO ardva_platform USING (platform.current_staff() IS NULL OR platform.may_see(id))
  WITH CHECK (platform.current_staff() IS NULL OR platform.staff_role() IN ('super_admin', 'operations'));

ALTER TABLE platform.platform_event ADD COLUMN tenant_id uuid REFERENCES platform.tenant (id);
CREATE INDEX platform_event_tenant ON platform.platform_event (tenant_id, id DESC) WHERE tenant_id IS NOT NULL;
ALTER TABLE platform.platform_event ENABLE ROW LEVEL SECURITY;
ALTER TABLE platform.platform_event FORCE ROW LEVEL SECURITY;
CREATE POLICY owner_all ON platform.platform_event TO ardva_owner USING (true) WITH CHECK (true);
CREATE POLICY platform_write ON platform.platform_event FOR INSERT TO ardva_platform WITH CHECK (true);
CREATE POLICY platform_read ON platform.platform_event FOR SELECT TO ardva_platform
  USING (platform.current_staff() IS NULL OR platform.staff_role() IN ('super_admin', 'operations') OR staff_id = platform.current_staff() OR (tenant_id IS NOT NULL AND platform.may_see(tenant_id)));
-- A company sees what Ardva staff did to it.
CREATE POLICY app_own ON platform.platform_event FOR SELECT TO ardva_app USING (tenant_id = core.current_tenant());

-- ---------------------------------------------------------------------------------------------
-- Agreements and module entitlements
-- ---------------------------------------------------------------------------------------------
CREATE TABLE platform.agreement (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id    uuid NOT NULL REFERENCES platform.tenant (id),
  number       text NOT NULL CHECK (length(btrim(number)) BETWEEN 2 AND 60),
  title        text NOT NULL CHECK (length(btrim(title)) BETWEEN 3 AND 200),
  kind         text NOT NULL CHECK (kind IN ('subscription', 'service', 'quality', 'data_processing', 'confidentiality', 'other')),
  starts_on    date NOT NULL,
  ends_on      date,
  signed_by_company text NOT NULL DEFAULT '',
  kept_at      text NOT NULL DEFAULT '',  -- where the signed paper or file is kept
  notes        text NOT NULL DEFAULT '',
  status       text NOT NULL DEFAULT 'active' CHECK (status IN ('draft', 'active', 'ended')),
  created_by   uuid NOT NULL REFERENCES platform.staff (id),
  updated_at   timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version  integer NOT NULL DEFAULT 1,
  UNIQUE (number),
  CHECK (ends_on IS NULL OR ends_on >= starts_on)
);
CREATE TABLE platform.entitlement (
  tenant_id    uuid NOT NULL REFERENCES platform.tenant (id),
  module_code  text NOT NULL REFERENCES platform.module (code),
  allowed      boolean NOT NULL,
  until        date,
  agreement_id uuid REFERENCES platform.agreement (id),
  reason       text NOT NULL CHECK (length(btrim(reason)) >= 3),
  changed_by   uuid NOT NULL REFERENCES platform.staff (id),
  updated_at   timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version  integer NOT NULL DEFAULT 1,
  PRIMARY KEY (tenant_id, module_code)
);
-- A module outside the agreement cannot be switched on. One that is in use stays on: records are never locked away
-- by a date in a contract. A company without a line here may switch on every module, as before.
CREATE FUNCTION platform.entitlement_guard() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, platform AS $$
BEGIN
  IF NEW.enabled AND NOT OLD.enabled AND EXISTS (SELECT 1 FROM platform.entitlement e WHERE e.tenant_id = NEW.tenant_id AND e.module_code = NEW.module_code
       AND (NOT e.allowed OR e.until < current_date)) THEN
    RAISE EXCEPTION 'this module is not part of your agreement with Ardva Solutions' USING ERRCODE = 'check_violation', HINT = 'not_entitled';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER entitlement_guard BEFORE UPDATE ON core.tenant_module FOR EACH ROW EXECUTE FUNCTION platform.entitlement_guard();

-- ---------------------------------------------------------------------------------------------
-- The logbook library, with versions
-- ---------------------------------------------------------------------------------------------
ALTER TABLE platform.logbook_library
  ADD COLUMN version_no integer NOT NULL DEFAULT 1 CHECK (version_no > 0),
  ADD COLUMN layout jsonb NOT NULL DEFAULT '{}'::jsonb,
  ADD COLUMN instructions text NOT NULL DEFAULT '',
  ADD COLUMN purpose text NOT NULL DEFAULT '',
  ADD COLUMN department text NOT NULL DEFAULT '',
  ADD COLUMN governing_sop text NOT NULL DEFAULT '',
  ADD COLUMN available boolean NOT NULL DEFAULT true;
CREATE TABLE platform.library_version (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  library_id    text NOT NULL CHECK (library_id ~ '^[0-9]+\.[0-9]+$'),
  version_no    integer NOT NULL CHECK (version_no > 0),
  category      text NOT NULL REFERENCES platform.logbook_category (code),
  name          text NOT NULL CHECK (length(btrim(name)) BETWEEN 3 AND 160),
  purpose       text NOT NULL DEFAULT '',
  department    text NOT NULL DEFAULT '',   -- where it is usually kept
  governing_sop text NOT NULL DEFAULT '',   -- the kind of procedure it belongs to
  header        jsonb NOT NULL CHECK (jsonb_typeof(header) = 'array'),
  columns       jsonb NOT NULL CHECK (jsonb_typeof(columns) = 'array' AND jsonb_array_length(columns) > 0),
  layout        jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(layout) = 'object'),
  instructions  text NOT NULL DEFAULT '' CHECK (length(instructions) <= 8000),
  change_note   text NOT NULL CHECK (length(btrim(change_note)) >= 3),
  status        text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'in_review', 'published', 'superseded', 'withdrawn')),
  created_by    uuid REFERENCES platform.staff (id),
  created_at    timestamptz NOT NULL DEFAULT clock_timestamp(),
  reviewed_by   uuid REFERENCES platform.staff (id),
  published_at  timestamptz,
  review_note   text,
  updated_at    timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version   integer NOT NULL DEFAULT 1,
  UNIQUE (library_id, version_no)
);
CREATE UNIQUE INDEX library_one_published ON platform.library_version (library_id) WHERE status = 'published';
CREATE UNIQUE INDEX library_one_open ON platform.library_version (library_id) WHERE status IN ('draft', 'in_review');
INSERT INTO platform.library_version (library_id, version_no, category, name, header, columns, change_note, status, published_at)
SELECT id, 1, category, name, header, columns, 'First issue of the standard library', 'published', clock_timestamp() FROM platform.logbook_library;

CREATE FUNCTION platform.library_guard() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, platform AS $$
DECLARE me uuid := platform.current_staff();
BEGIN
  PERFORM quality.need(platform.staff_role() IN ('super_admin', 'operations', 'templates'), 'your role does not change the library', 'not_allowed');
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.status = 'draft' AND NEW.created_by = me, 'a library version starts as your draft');
    PERFORM quality.need(NEW.version_no = (SELECT coalesce(max(v.version_no), 0) + 1 FROM platform.library_version v WHERE v.library_id = NEW.library_id), 'the next version number is the one after the last');
    RETURN NEW;
  END IF;
  PERFORM quality.need((NEW.library_id, NEW.version_no, NEW.created_by) IS NOT DISTINCT FROM (OLD.library_id, OLD.version_no, OLD.created_by), 'a version keeps its number and author', 'record_locked');
  IF OLD.status <> 'draft' THEN
    PERFORM quality.need((NEW.category, NEW.name, NEW.purpose, NEW.department, NEW.governing_sop, NEW.header, NEW.columns, NEW.layout, NEW.instructions, NEW.change_note)
      IS NOT DISTINCT FROM (OLD.category, OLD.name, OLD.purpose, OLD.department, OLD.governing_sop, OLD.header, OLD.columns, OLD.layout, OLD.instructions, OLD.change_note), 'a version sent for review is not edited', 'record_locked');
  END IF;
  IF NEW.status = OLD.status THEN RETURN NEW; END IF;
  PERFORM quality.need((OLD.status, NEW.status) IN (('draft', 'in_review'), ('draft', 'withdrawn'), ('in_review', 'draft'), ('in_review', 'published'), ('published', 'superseded'), ('published', 'withdrawn')),
    'the version is not at that step', 'record_locked');
  IF OLD.status = 'in_review' THEN
    PERFORM quality.need(OLD.created_by <> me, 'someone else reviews a library version', 'segregation_of_duties');
    NEW.reviewed_by := me;
  END IF;
  IF NEW.status = 'published' THEN NEW.published_at := clock_timestamp(); END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER library_guard BEFORE INSERT OR UPDATE ON platform.library_version FOR EACH ROW EXECUTE FUNCTION platform.library_guard();
-- Companies read the published version; what they already took over stays as it is.
CREATE FUNCTION platform.library_publish() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, platform AS $$
BEGIN
  IF NEW.status = 'published' THEN
    INSERT INTO platform.logbook_library (id, category, name, header, columns, version_no, layout, instructions, purpose, department, governing_sop, available)
    VALUES (NEW.library_id, NEW.category, NEW.name, NEW.header, NEW.columns, NEW.version_no, NEW.layout, NEW.instructions, NEW.purpose, NEW.department, NEW.governing_sop, true)
    ON CONFLICT (id) DO UPDATE SET category = excluded.category, name = excluded.name, header = excluded.header, columns = excluded.columns, version_no = excluded.version_no,
      layout = excluded.layout, instructions = excluded.instructions, purpose = excluded.purpose, department = excluded.department, governing_sop = excluded.governing_sop, available = true;
  ELSIF NEW.status = 'withdrawn' AND OLD.status = 'published' THEN
    UPDATE platform.logbook_library SET available = false WHERE id = NEW.library_id;
  END IF;
  RETURN NULL;
END $$;
CREATE TRIGGER library_publish AFTER UPDATE OF status ON platform.library_version FOR EACH ROW EXECUTE FUNCTION platform.library_publish();

-- ---------------------------------------------------------------------------------------------
-- Logbook requests: a company asks, Ardva works on it, the company decides
-- ---------------------------------------------------------------------------------------------
CREATE SEQUENCE platform.logbook_request_no;
CREATE TABLE platform.logbook_request (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id      uuid NOT NULL REFERENCES platform.tenant (id),
  number         text NOT NULL UNIQUE DEFAULT 'LBR-' || to_char(current_date, 'YYYY') || '-' || lpad(nextval('platform.logbook_request_no')::text, 4, '0'),
  kind           text NOT NULL CHECK (kind IN ('new', 'modify', 'add_columns', 'remove_columns', 'layout', 'header_fields', 'department', 'site', 'other')),
  title          text NOT NULL CHECK (length(btrim(title)) BETWEEN 5 AND 200),
  description    text NOT NULL CHECK (length(btrim(description)) >= 10),
  reason         text NOT NULL CHECK (length(btrim(reason)) >= 5),
  proposed       text NOT NULL DEFAULT '',   -- the columns, fields or layout the company has in mind
  justification  text NOT NULL DEFAULT '',
  site_id        uuid,
  department_id  uuid,
  site           text NOT NULL DEFAULT '',   -- as it was called on the day, for Ardva to read
  department     text NOT NULL DEFAULT '',
  procedure      text NOT NULL DEFAULT '',   -- the governing SOP, by number and title
  keeping        text NOT NULL DEFAULT 'electronic' CHECK (keeping IN ('electronic', 'paper', 'both')),
  priority       text NOT NULL DEFAULT 'normal' CHECK (priority IN ('low', 'normal', 'high', 'urgent')),
  needed_by      date,
  library_id     text,
  template_code  text,                        -- the company's own format this is about
  attachments    uuid[] NOT NULL DEFAULT '{}' CHECK (cardinality(attachments) <= 10),
  status         text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'submitted', 'received', 'under_review', 'info_requested', 'accepted', 'in_development', 'ready_for_company',
                   'awaiting_change_control', 'approved', 'rejected', 'completed')),
  requested_by   uuid NOT NULL,
  requested_by_name text NOT NULL,
  assigned_to    uuid REFERENCES platform.staff (id),
  due_on         date,
  submitted_at   timestamptz,
  decided_reason text,
  template_id    uuid,
  template_version text,
  created_at     timestamptz NOT NULL DEFAULT clock_timestamp(),
  updated_at     timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version    integer NOT NULL DEFAULT 1,
  CHECK (kind IN ('new', 'department', 'site', 'other') OR template_code IS NOT NULL),
  CHECK (priority <> 'urgent' OR length(btrim(justification)) >= 5)
);
CREATE INDEX logbook_request_open ON platform.logbook_request (status, submitted_at);

-- Everything said and done on a request. Lines are added, never changed. An internal note is for Ardva staff only.
CREATE TABLE platform.request_event (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id    uuid NOT NULL REFERENCES platform.tenant (id),
  request_id   uuid NOT NULL REFERENCES platform.logbook_request (id),
  at           timestamptz NOT NULL DEFAULT clock_timestamp(),
  side         text NOT NULL CHECK (side IN ('company', 'ardva')),
  actor        text NOT NULL,
  staff_id     uuid REFERENCES platform.staff (id),
  user_id      uuid,
  action       text NOT NULL,
  from_status  text,
  to_status    text,
  message      text,
  internal     boolean NOT NULL DEFAULT false
);
CREATE INDEX request_event_of ON platform.request_event (request_id, at);
CREATE TRIGGER request_event_no_change BEFORE UPDATE OR DELETE ON platform.request_event FOR EACH ROW EXECUTE FUNCTION audit.forbid_change();

CREATE FUNCTION platform.side() RETURNS text LANGUAGE sql STABLE AS $$ SELECT CASE WHEN current_user = 'ardva_platform' THEN 'ardva' ELSE 'company' END $$;

CREATE FUNCTION platform.request_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE s text := platform.side();
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.status = 'draft' AND NEW.tenant_id = core.current_tenant() AND NEW.requested_by = core.current_user_id(), 'a request is made by the company, in the signed-in person''s name');
    RETURN NEW;
  END IF;
  PERFORM quality.need((NEW.tenant_id, NEW.number, NEW.requested_by, NEW.created_at) IS NOT DISTINCT FROM (OLD.tenant_id, OLD.number, OLD.requested_by, OLD.created_at), 'a request keeps its number and who asked', 'record_locked');
  IF (NEW.kind, NEW.title, NEW.description, NEW.reason, NEW.proposed, NEW.justification, NEW.site_id, NEW.department_id, NEW.site, NEW.department, NEW.procedure, NEW.keeping, NEW.priority, NEW.needed_by, NEW.library_id, NEW.template_code, NEW.attachments) IS DISTINCT FROM
     (OLD.kind, OLD.title, OLD.description, OLD.reason, OLD.proposed, OLD.justification, OLD.site_id, OLD.department_id, OLD.site, OLD.department, OLD.procedure, OLD.keeping, OLD.priority, OLD.needed_by, OLD.library_id, OLD.template_code, OLD.attachments) THEN
    PERFORM quality.need(s = 'company' AND OLD.status IN ('draft', 'info_requested'), 'the company changes its request while it is a draft or when Ardva asked for more', 'record_locked');
  END IF;
  IF NEW.status = OLD.status THEN RETURN NEW; END IF;
  IF s = 'ardva' THEN
    PERFORM quality.need((OLD.status, NEW.status) IN (('submitted', 'received'), ('received', 'under_review'), ('under_review', 'info_requested'), ('under_review', 'accepted'), ('under_review', 'rejected'),
      ('accepted', 'in_development'), ('in_development', 'ready_for_company'), ('in_development', 'info_requested'), ('ready_for_company', 'in_development'), ('approved', 'completed')),
      'the request is not at that step, or the step is the company''s', 'not_allowed');
  ELSE
    PERFORM quality.need((OLD.status, NEW.status) IN (('draft', 'submitted'), ('info_requested', 'under_review'), ('ready_for_company', 'in_development'), ('ready_for_company', 'awaiting_change_control'), ('ready_for_company', 'rejected'),
      ('awaiting_change_control', 'approved'), ('awaiting_change_control', 'rejected'), ('awaiting_change_control', 'in_development'), ('approved', 'completed'))
      OR (NEW.status = 'rejected' AND OLD.status IN ('draft', 'submitted', 'received', 'under_review', 'info_requested', 'accepted')),  -- withdrawn by the company
      'the request is not at that step, or the step is Ardva''s', 'not_allowed');
  END IF;
  IF NEW.status = 'rejected' THEN PERFORM quality.need(quality.filled(NEW.decided_reason, 5), 'say why the request is refused', 'reason_required'); END IF;
  IF NEW.status = 'submitted' THEN NEW.submitted_at := clock_timestamp(); END IF;
  IF NEW.status = 'approved' THEN
    PERFORM quality.need(NEW.template_id IS NOT NULL, 'a request is approved by the approval of its format');
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER request_guard BEFORE INSERT OR UPDATE ON platform.logbook_request FOR EACH ROW EXECUTE FUNCTION platform.request_guard();

-- ---------------------------------------------------------------------------------------------
-- Adaptations: a logbook prepared by Ardva for one company
-- ---------------------------------------------------------------------------------------------
CREATE TABLE platform.adaptation (
  id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id       uuid NOT NULL REFERENCES platform.tenant (id),
  request_id      uuid REFERENCES platform.logbook_request (id),
  library_id      text,
  library_version integer,
  template_code   text,                       -- a format the company already has, when this changes it
  round           integer NOT NULL DEFAULT 1,
  name            text NOT NULL CHECK (length(btrim(name)) BETWEEN 3 AND 160),
  purpose         text NOT NULL DEFAULT '',
  header          jsonb NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(header) = 'array'),
  columns         jsonb NOT NULL CHECK (jsonb_typeof(columns) = 'array' AND jsonb_array_length(columns) > 0),
  layout          jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(layout) = 'object'),
  instructions    text NOT NULL DEFAULT '',
  original        jsonb NOT NULL,             -- what it was started from, for the comparison
  identity        jsonb NOT NULL DEFAULT '{}',-- company name, address and department as shown in the preview
  note            text NOT NULL DEFAULT '',
  status          text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'submitted', 'taken_over', 'approved', 'rejected', 'replaced')),
  created_by      uuid NOT NULL REFERENCES platform.staff (id),
  created_by_name text NOT NULL,
  created_at      timestamptz NOT NULL DEFAULT clock_timestamp(),
  submitted_by_name text,
  submitted_at    timestamptz,
  decided_by      uuid,
  decided_by_name text,
  decided_at      timestamptz,
  decided_reason  text,
  template_id     uuid,
  approved_version text,
  updated_at      timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version     integer NOT NULL DEFAULT 1
);
CREATE INDEX adaptation_of ON platform.adaptation (tenant_id, status);
CREATE UNIQUE INDEX adaptation_one_open ON platform.adaptation (request_id) WHERE request_id IS NOT NULL AND status IN ('draft', 'submitted');

CREATE FUNCTION platform.adaptation_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE s text := platform.side();
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(s = 'ardva' AND NEW.status = 'draft' AND NEW.created_by = platform.current_staff() AND platform.staff_role() IN ('super_admin', 'operations', 'templates', 'consultant'),
      'an adaptation is prepared by Ardva staff, as a draft', 'not_allowed');
    RETURN NEW;
  END IF;
  PERFORM quality.need((NEW.tenant_id, NEW.request_id, NEW.library_id, NEW.library_version, NEW.template_code, NEW.original, NEW.created_by, NEW.round)
    IS NOT DISTINCT FROM (OLD.tenant_id, OLD.request_id, OLD.library_id, OLD.library_version, OLD.template_code, OLD.original, OLD.created_by, OLD.round), 'an adaptation keeps its origin', 'record_locked');
  IF (NEW.name, NEW.purpose, NEW.header, NEW.columns, NEW.layout, NEW.instructions, NEW.identity, NEW.note) IS DISTINCT FROM (OLD.name, OLD.purpose, OLD.header, OLD.columns, OLD.layout, OLD.instructions, OLD.identity, OLD.note) THEN
    PERFORM quality.need(s = 'ardva' AND OLD.status = 'draft', 'an adaptation sent to the company is not edited; prepare the next round', 'record_locked');
  END IF;
  IF NEW.status = OLD.status THEN RETURN NEW; END IF;
  IF s = 'ardva' THEN
    PERFORM quality.need((OLD.status, NEW.status) IN (('draft', 'submitted'), ('draft', 'replaced'), ('submitted', 'replaced')), 'only the company decides on an adaptation', 'not_allowed');
    IF NEW.status = 'submitted' THEN NEW.submitted_at := clock_timestamp(); END IF;
  ELSE
    PERFORM quality.need((OLD.status, NEW.status) IN (('submitted', 'taken_over'), ('submitted', 'rejected'), ('taken_over', 'approved'), ('taken_over', 'rejected')), 'the adaptation is not at that step', 'not_allowed');
    IF NEW.status = 'rejected' THEN PERFORM quality.need(quality.filled(NEW.decided_reason, 5), 'say what has to be different', 'reason_required'); END IF;
    IF NEW.status = 'taken_over' THEN PERFORM quality.need(NEW.template_id IS NOT NULL, 'the draft format in the company''s register is missing'); END IF;
    NEW.decided_by := core.current_user_id();
    NEW.decided_at := clock_timestamp();
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER adaptation_guard BEFORE INSERT OR UPDATE ON platform.adaptation FOR EACH ROW EXECUTE FUNCTION platform.adaptation_guard();

-- When the company's own quality unit approves the format, the adaptation and its request say so; nobody else can.
CREATE FUNCTION logbook.adaptation_approved() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE r record; v text := coalesce(NEW.format_no, NEW.code) || ' v' || NEW.version_no;
BEGIN
  FOR r IN UPDATE platform.adaptation SET status = 'approved', approved_version = v WHERE template_id = NEW.id AND status = 'taken_over' RETURNING request_id LOOP
    UPDATE platform.logbook_request q SET status = 'approved', template_id = NEW.id, template_version = v WHERE q.id = r.request_id AND q.status = 'awaiting_change_control';
    INSERT INTO platform.request_event (tenant_id, request_id, side, actor, user_id, action, from_status, to_status, message)
      SELECT NEW.tenant_id, r.request_id, 'company', coalesce(nullif(current_setting('app.actor', true), ''), 'Company'), core.current_user_id(), 'approved', 'awaiting_change_control', 'approved', 'Approved by the company as ' || v
       WHERE r.request_id IS NOT NULL;
  END LOOP;
  RETURN NULL;
END $$;
CREATE TRIGGER adaptation_approved AFTER UPDATE OF status ON logbook.template FOR EACH ROW WHEN (NEW.status = 'effective' AND OLD.status = 'draft') EXECUTE FUNCTION logbook.adaptation_approved();

DO $$
DECLARE x text;
BEGIN
  FOREACH x IN ARRAY ARRAY['platform.staff_company', 'platform.agreement', 'platform.entitlement', 'platform.library_version', 'platform.logbook_request', 'platform.adaptation'] LOOP
    EXECUTE format('CREATE TRIGGER touch BEFORE UPDATE ON %s FOR EACH ROW EXECUTE FUNCTION core.touch_row()', x);
    EXECUTE format('CREATE TRIGGER no_delete BEFORE DELETE ON %s FOR EACH ROW EXECUTE FUNCTION core.forbid_delete()', x);
  END LOOP;
  FOREACH x IN ARRAY ARRAY['platform.staff_company', 'platform.agreement', 'platform.entitlement', 'platform.logbook_request', 'platform.request_event', 'platform.adaptation'] LOOP
    EXECUTE format('ALTER TABLE %s ENABLE ROW LEVEL SECURITY', x);
    EXECUTE format('ALTER TABLE %s FORCE ROW LEVEL SECURITY', x);
    EXECUTE format('CREATE POLICY owner_all ON %s TO ardva_owner USING (true) WITH CHECK (true)', x);
  END LOOP;
  -- Ardva staff: the companies they may see. A company: its own rows; drafts on either side stay there.
  FOREACH x IN ARRAY ARRAY['platform.staff_company', 'platform.agreement', 'platform.entitlement', 'platform.adaptation', 'platform.request_event'] LOOP
    EXECUTE format('CREATE POLICY platform_rows ON %s TO ardva_platform USING (platform.may_see(tenant_id)) WITH CHECK (platform.may_see(tenant_id))', x);
  END LOOP;
END $$;
DO $$
DECLARE x text;
BEGIN
  FOREACH x IN ARRAY ARRAY['platform.staff_company', 'platform.agreement', 'platform.entitlement'] LOOP
    EXECUTE format('CREATE POLICY role_adds ON %s AS RESTRICTIVE FOR INSERT TO ardva_platform WITH CHECK (platform.staff_role() IN (''super_admin'', ''operations''))', x);
    EXECUTE format('CREATE POLICY role_changes ON %s AS RESTRICTIVE FOR UPDATE TO ardva_platform USING (platform.staff_role() IN (''super_admin'', ''operations''))', x);
  END LOOP;
END $$;
CREATE POLICY role_changes ON platform.logbook_request AS RESTRICTIVE FOR UPDATE TO ardva_platform USING (platform.staff_role() <> 'support');
CREATE POLICY role_changes ON platform.adaptation AS RESTRICTIVE FOR UPDATE TO ardva_platform USING (platform.staff_role() <> 'support');
CREATE POLICY platform_rows ON platform.logbook_request TO ardva_platform USING (platform.may_see(tenant_id) AND submitted_at IS NOT NULL) WITH CHECK (platform.may_see(tenant_id));
CREATE POLICY app_rows ON platform.logbook_request TO ardva_app USING (tenant_id = core.current_tenant()) WITH CHECK (tenant_id = core.current_tenant());
CREATE POLICY app_rows ON platform.adaptation TO ardva_app USING (tenant_id = core.current_tenant() AND status <> 'draft') WITH CHECK (tenant_id = core.current_tenant());
CREATE POLICY app_read ON platform.request_event FOR SELECT TO ardva_app USING (tenant_id = core.current_tenant() AND NOT internal);
CREATE POLICY app_write ON platform.request_event FOR INSERT TO ardva_app WITH CHECK (tenant_id = core.current_tenant() AND side = 'company' AND NOT internal);
CREATE POLICY app_read ON platform.agreement FOR SELECT TO ardva_app USING (tenant_id = core.current_tenant() AND status <> 'draft');
CREATE POLICY app_read ON platform.entitlement FOR SELECT TO ardva_app USING (tenant_id = core.current_tenant());

-- ---------------------------------------------------------------------------------------------
-- What the console shows of a company: how it is set up, never what it records. Each function looks at one
-- company the member of staff may see.
-- ---------------------------------------------------------------------------------------------
CREATE FUNCTION platform.company_setup(p_tenant uuid) RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, core, platform AS $$
DECLARE out jsonb; before text := current_setting('app.tenant_id', true);
BEGIN
  IF NOT platform.may_see(p_tenant) THEN RAISE EXCEPTION 'you are not assigned to this company' USING ERRCODE = '42501'; END IF;
  PERFORM set_config('app.tenant_id', p_tenant::text, true);
  SELECT jsonb_build_object(
    'identity', (SELECT v.content - 'logo_file_id' FROM core.config_version v WHERE v.tenant_id = p_tenant AND v.kind = 'company' AND v.status = 'effective'),
    'sites', (SELECT coalesce(jsonb_agg(jsonb_build_object('id', s.id, 'code', s.code, 'name', s.name, 'address', s.address, 'active', s.active,
                          'departments', (SELECT count(*) FROM core.department d WHERE d.site_id = s.id AND d.active),
                          'books', (SELECT count(*) FROM logbook.logbook b WHERE b.site_id = s.id AND b.status = 'open')) ORDER BY s.code), '[]') FROM core.site s),
    'departments', (SELECT coalesce(jsonb_agg(jsonb_build_object('id', d.id, 'code', d.code, 'name', d.name, 'site', s.code, 'parent', p.name, 'head', h.full_name, 'active', d.active,
                          'people', (SELECT count(*) FROM core.app_user u WHERE u.department_id = d.id AND u.status = 'active'),
                          'books', (SELECT count(*) FROM logbook.logbook b WHERE b.department_id = d.id AND b.status = 'open'),
                          'documents', (SELECT count(*) FROM docs.document x WHERE x.department_id = d.id)) ORDER BY d.code), '[]')
                      FROM core.department d LEFT JOIN core.site s ON s.id = d.site_id LEFT JOIN core.department p ON p.id = d.parent_id LEFT JOIN core.app_user h ON h.id = d.head_id),
    'modules', (SELECT coalesce(jsonb_agg(jsonb_build_object('code', m.code, 'name', m.name, 'enabled', coalesce(t.enabled, false), 'changed_at', t.updated_at) ORDER BY m.sort), '[]')
                  FROM platform.module m LEFT JOIN core.tenant_module t ON t.module_code = m.code),
    'accounts', (SELECT coalesce(jsonb_agg(jsonb_build_object('username', u.username, 'full_name', u.full_name, 'status', u.status, 'mfa', u.mfa_enabled, 'created_at', u.created_at,
                          'last_sign_in', u.last_sign_in_at,
                          'roles', (SELECT coalesce(jsonb_agg(r.name ORDER BY r.name), '[]') FROM core.role_assignment a JOIN core.role r ON r.id = a.role_id WHERE a.user_id = u.id AND a.active)) ORDER BY u.full_name), '[]') FROM core.app_user u),
    'logbooks', (SELECT coalesce(jsonb_agg(jsonb_build_object('code', t.code, 'version_no', t.version_no, 'name', t.name, 'status', t.status, 'format_no', t.format_no, 'library_id', t.library_id, 'department', d.name, 'governed_by', t.governing_number,
                          'books', (SELECT count(*) FROM logbook.logbook b WHERE b.template_id = t.id AND b.status = 'open')) ORDER BY t.code, t.version_no DESC), '[]') FROM logbook.template t LEFT JOIN core.department d ON d.id = t.department_id),
    'numbering', (SELECT coalesce(jsonb_agg(jsonb_build_object('key', n.key, 'pattern', n.pattern, 'scope', n.counter_scope) ORDER BY n.key), '[]') FROM core.number_sequence n WHERE n.key LIKE 'logbook%' OR n.key LIKE 'documents%'),
    'settings_version', (SELECT v.version_no FROM core.config_version v WHERE v.kind = 'qms_settings' AND v.status = 'effective'),
    'support_until', (SELECT max(g.valid_to) FROM core.support_access_grant g WHERE g.revoked_at IS NULL AND g.valid_to > clock_timestamp())) INTO out;
  PERFORM set_config('app.tenant_id', coalesce(before, ''), true);
  RETURN out;
END $$;

CREATE FUNCTION platform.company_figures() RETURNS TABLE (tenant_id uuid, people bigint, modules bigint, formats bigint, books bigint, sites bigint, last_sign_in timestamptz)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, core, platform AS $$
DECLARE t uuid; before text := current_setting('app.tenant_id', true);
BEGIN
  FOR t IN SELECT x.id FROM platform.tenant x WHERE platform.may_see(x.id) LOOP
    PERFORM set_config('app.tenant_id', t::text, true);
    tenant_id := t;
    SELECT count(*) INTO people FROM core.app_user u WHERE u.status = 'active';
    SELECT count(*) INTO modules FROM core.tenant_module m WHERE m.enabled;
    SELECT count(*) INTO formats FROM logbook.template f WHERE f.status = 'effective';
    SELECT count(*) INTO books FROM logbook.logbook b WHERE b.status = 'open';
    SELECT count(*) INTO sites FROM core.site s WHERE s.active;
    SELECT max(u.last_sign_in_at) INTO last_sign_in FROM core.app_user u;
    RETURN NEXT;
  END LOOP;
  PERFORM set_config('app.tenant_id', coalesce(before, ''), true);
END $$;

-- Changes of a company's set-up, for its activity list: what changed and when, not what was recorded.
CREATE FUNCTION platform.company_activity(p_tenant uuid) RETURNS TABLE (at timestamptz, what text, subject text, by_name text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, core, platform AS $$
DECLARE before text := current_setting('app.tenant_id', true);
BEGIN
  IF NOT platform.may_see(p_tenant) THEN RAISE EXCEPTION 'you are not assigned to this company' USING ERRCODE = '42501'; END IF;
  PERFORM set_config('app.tenant_id', p_tenant::text, true);
  RETURN QUERY SELECT * FROM (
      SELECT v.effective_at, 'configuration', v.kind || ' version ' || v.version_no, 'Company' FROM core.config_version v
      UNION ALL SELECT t.effective_at, 'logbook_format', t.code || ' v' || t.version_no || ' ' || t.name, 'Company' FROM logbook.template t WHERE t.effective_at IS NOT NULL
      UNION ALL SELECT g.valid_from, 'support_access', g.purpose, 'Company' FROM core.support_access_grant g
      UNION ALL SELECT e.occurred_at, 'ardva', e.action || coalesce(' ' || e.target, ''), e.actor FROM platform.platform_event e WHERE e.tenant_id = p_tenant) q (a, w, s, b)
    ORDER BY 1 DESC LIMIT 300;
  PERFORM set_config('app.tenant_id', coalesce(before, ''), true);
END $$;

CREATE FUNCTION platform.company_template(p_tenant uuid, p_code text) RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, core, platform AS $$
DECLARE out jsonb; before text := current_setting('app.tenant_id', true);
BEGIN
  IF NOT platform.may_see(p_tenant) THEN RAISE EXCEPTION 'you are not assigned to this company' USING ERRCODE = '42501'; END IF;
  PERFORM set_config('app.tenant_id', p_tenant::text, true);
  SELECT jsonb_build_object('name', t.name, 'purpose', t.purpose, 'header', t.header, 'columns', t.columns, 'layout', t.layout, 'instructions', t.instructions, 'version_no', t.version_no, 'format_no', t.format_no, 'library_id', t.library_id)
    INTO out FROM logbook.template t WHERE t.code = p_code AND t.status = 'effective';
  PERFORM set_config('app.tenant_id', coalesce(before, ''), true);
  RETURN out;
END $$;

-- The company's name, address and departments as they stand on its pages, for the preview of an adaptation.
CREATE FUNCTION platform.company_identity(p_tenant uuid, p_site uuid, p_department uuid) RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, core, platform AS $$
DECLARE out jsonb; before text := current_setting('app.tenant_id', true);
BEGIN
  IF NOT platform.may_see(p_tenant) THEN RAISE EXCEPTION 'you are not assigned to this company' USING ERRCODE = '42501'; END IF;
  PERFORM set_config('app.tenant_id', p_tenant::text, true);
  out := core.identity_now(p_site, p_department);
  PERFORM set_config('app.tenant_id', coalesce(before, ''), true);
  RETURN out;
END $$;

-- A file is opened for Ardva only when the company attached it to a request it sent, or as the logo on its pages.
CREATE FUNCTION platform.shared_file(p_tenant uuid, p_file uuid) RETURNS TABLE (storage_key text, sha256 text, content_type text, original_name text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, core, platform AS $$
DECLARE before text := current_setting('app.tenant_id', true);
BEGIN
  IF NOT platform.may_see(p_tenant) THEN RAISE EXCEPTION 'you are not assigned to this company' USING ERRCODE = '42501'; END IF;
  PERFORM set_config('app.tenant_id', p_tenant::text, true);
  IF NOT EXISTS (SELECT 1 FROM platform.logbook_request r WHERE r.tenant_id = p_tenant AND r.submitted_at IS NOT NULL AND p_file = ANY (r.attachments))
     AND NOT EXISTS (SELECT 1 FROM core.config_version v WHERE v.kind = 'company' AND v.status = 'effective' AND v.content ->> 'logo_file_id' = p_file::text) THEN
    RAISE EXCEPTION 'the file was not shared with Ardva' USING ERRCODE = '42501';
  END IF;
  RETURN QUERY SELECT f.storage_key, f.sha256, f.content_type, f.original_name FROM core.file_object f WHERE f.id = p_file;
  PERFORM set_config('app.tenant_id', coalesce(before, ''), true);
END $$;

-- How many companies took over each library logbook, and which version.
CREATE FUNCTION platform.library_use() RETURNS TABLE (library_id text, companies bigint, formats bigint) LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, core, platform AS $$
DECLARE t uuid; before text := current_setting('app.tenant_id', true); acc jsonb := '{}'; r record;
BEGIN
  FOR t IN SELECT x.id FROM platform.tenant x WHERE platform.may_see(x.id) LOOP
    PERFORM set_config('app.tenant_id', t::text, true);
    FOR r IN SELECT f.library_id AS l, count(*) AS n FROM logbook.template f WHERE f.library_id IS NOT NULL AND f.status = 'effective' GROUP BY 1 LOOP
      acc := acc || jsonb_build_object(r.l, jsonb_build_array(coalesce((acc -> r.l ->> 0)::int, 0) + 1, coalesce((acc -> r.l ->> 1)::int, 0) + r.n));
    END LOOP;
  END LOOP;
  PERFORM set_config('app.tenant_id', coalesce(before, ''), true);
  RETURN QUERY SELECT k.key, (k.value ->> 0)::bigint, (k.value ->> 1)::bigint FROM jsonb_each(acc) k;
END $$;

GRANT SELECT, INSERT, UPDATE ON platform.staff_company, platform.agreement, platform.entitlement, platform.library_version, platform.adaptation, platform.logbook_request TO ardva_platform;
GRANT SELECT, INSERT ON platform.request_event TO ardva_platform, ardva_app;
GRANT SELECT, INSERT, UPDATE ON platform.logbook_request TO ardva_app;
GRANT SELECT, UPDATE ON platform.adaptation TO ardva_app;
GRANT SELECT ON platform.agreement, platform.entitlement, platform.platform_event TO ardva_app;
GRANT USAGE ON SEQUENCE platform.logbook_request_no TO ardva_app;
GRANT SELECT ON platform.logbook_library, platform.logbook_category, platform.module TO ardva_platform;
GRANT USAGE ON SCHEMA quality TO ardva_platform;
GRANT EXECUTE ON FUNCTION quality.need(boolean, text, text), quality.filled(text, integer), core.current_user_id() TO ardva_platform;
REVOKE ALL ON FUNCTION platform.current_staff(), platform.staff_role(), platform.staff_guard(), platform.may_see(uuid), platform.entitlement_guard(), platform.library_guard(), platform.library_publish(), platform.side(),
  platform.request_guard(), platform.adaptation_guard(), logbook.adaptation_approved(), platform.company_setup(uuid), platform.company_activity(uuid), platform.company_figures(), platform.company_template(uuid, text),
  platform.company_identity(uuid, uuid, uuid), platform.shared_file(uuid, uuid), platform.library_use() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION platform.current_staff(), platform.staff_role(), platform.may_see(uuid), platform.side() TO ardva_platform, ardva_app;
GRANT EXECUTE ON FUNCTION platform.company_setup(uuid), platform.company_activity(uuid), platform.company_figures(), platform.company_template(uuid, text), platform.company_identity(uuid, uuid, uuid), platform.shared_file(uuid, uuid), platform.library_use() TO ardva_platform;

INSERT INTO platform.permission (code, module_code, description) VALUES
  ('logbook.request', 'documents', 'Ask Ardva for a new or changed logbook and decide on what it prepares');
UPDATE platform.role_template SET permissions = permissions || ARRAY['logbook.request'] WHERE code IN ('logbook_designer', 'logbook_approver');
