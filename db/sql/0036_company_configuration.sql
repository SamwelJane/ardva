-- 0036_company_configuration.sql
-- Company configuration under control: identity of the company, its sites and departments; QMS settings;
-- document templates; adopted standard forms. Every one of them is a versioned record (core.config_version)
-- that changes only through a configuration change (core.config_change) with a reason, an impact assessment,
-- and signed steps by different people. Versions are never edited, so a document or logbook can always show the
-- identity and rules it was made under. The change record is separate from the eQMS change control on purpose:
-- it carries the exact before and after values, and it refers to the eQMS change request when there is one.
-- Also here: areas tied to sites, people in several departments, named time-limited deputies, numbering by
-- department and site. Run as ardva_owner.

-- ---------------------------------------------------------------------------------------------
-- Organisation
-- ---------------------------------------------------------------------------------------------
ALTER TABLE core.site
  ADD COLUMN postal_address text, ADD COLUMN phone text, ADD COLUMN email text,
  ADD COLUMN licences jsonb NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(licences) = 'array');
ALTER TABLE core.department
  ADD COLUMN parent_id uuid REFERENCES core.department (id),
  ADD COLUMN head_id uuid REFERENCES core.app_user (id),
  ADD CONSTRAINT department_not_own_parent CHECK (parent_id IS DISTINCT FROM id);
ALTER TABLE core.app_user ADD COLUMN cadre text CHECK (cadre IS NULL OR length(btrim(cadre)) >= 2);
-- The areas are the ones of the facility module; the top one (kind 'site') says which company site it is.
ALTER TABLE eng.area ADD COLUMN site_id uuid REFERENCES core.site (id),
  ADD CONSTRAINT area_site_on_top CHECK (site_id IS NULL OR kind = 'site');

CREATE FUNCTION core.department_tree_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.parent_id IS NOT NULL AND EXISTS (
      WITH RECURSIVE up AS (SELECT d.id, d.parent_id FROM core.department d WHERE d.id = NEW.parent_id
                            UNION SELECT d.id, d.parent_id FROM core.department d JOIN up ON d.id = up.parent_id)
      SELECT 1 FROM up WHERE up.id = NEW.id) THEN
    RAISE EXCEPTION 'a department cannot be inside one of its own sub-departments' USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER tree_guard BEFORE INSERT OR UPDATE OF parent_id ON core.department
  FOR EACH ROW EXECUTE FUNCTION core.department_tree_guard();

-- A person's further departments (the first one stays on core.app_user).
CREATE TABLE core.user_department (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id     uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  user_id       uuid NOT NULL REFERENCES core.app_user (id),
  department_id uuid NOT NULL REFERENCES core.department (id),
  active        boolean NOT NULL DEFAULT true,
  updated_at    timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version   integer NOT NULL DEFAULT 1,
  UNIQUE (user_id, department_id)
);
CREATE FUNCTION core.in_department(uid uuid, dept uuid) RETURNS boolean LANGUAGE sql STABLE AS $$
  SELECT EXISTS (SELECT 1 FROM core.app_user u WHERE u.id = uid AND u.department_id = dept)
      OR EXISTS (SELECT 1 FROM core.user_department d WHERE d.user_id = uid AND d.department_id = dept AND d.active)
      OR EXISTS (SELECT 1 FROM core.department d WHERE d.id = dept AND d.head_id = uid)
$$;

-- ---------------------------------------------------------------------------------------------
-- Deputies: a named person acts for another, for named permissions, between two dates.
-- ---------------------------------------------------------------------------------------------
CREATE TABLE core.delegation (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id     uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  principal_id  uuid NOT NULL REFERENCES core.app_user (id),
  deputy_id     uuid NOT NULL REFERENCES core.app_user (id),
  permissions   text[] NOT NULL CHECK (cardinality(permissions) > 0),
  starts_on     date NOT NULL,
  ends_on       date NOT NULL,
  reason        text NOT NULL CHECK (length(btrim(reason)) >= 3),
  status        text NOT NULL DEFAULT 'proposed' CHECK (status IN ('proposed', 'accepted', 'declined', 'revoked')),
  created_by    uuid NOT NULL DEFAULT core.current_user_id() REFERENCES core.app_user (id),
  created_at    timestamptz NOT NULL DEFAULT clock_timestamp(),
  accepted_at   timestamptz,
  revoked_by    uuid REFERENCES core.app_user (id),
  revoked_reason text,
  updated_at    timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version   integer NOT NULL DEFAULT 1,
  CHECK (deputy_id <> principal_id),
  CHECK (ends_on >= starts_on AND ends_on <= starts_on + 184)
);
CREATE INDEX delegation_deputy ON core.delegation (deputy_id) WHERE status = 'accepted';

-- Permissions that never go to a deputy: running the company's people, roles and settings.
CREATE FUNCTION core.may_delegate(p text) RETURNS boolean LANGUAGE sql IMMUTABLE AS $$
  SELECT p NOT IN ('users.manage', 'roles.manage', 'departments.manage', 'settings.manage', 'modules.manage',
                   'numbering.manage', 'support.grant')
$$;

CREATE FUNCTION core.own_permissions(uid uuid) RETURNS TABLE (permission text, department_id uuid)
LANGUAGE sql STABLE AS $$
  SELECT DISTINCT unnest(r.permissions), ra.department_id
    FROM core.role_assignment ra JOIN core.role r ON r.id = ra.role_id AND r.active
   WHERE ra.user_id = uid AND ra.active AND ra.valid_from <= current_date
     AND (ra.valid_to IS NULL OR ra.valid_to >= current_date)
$$;
-- What a person may do now: their own roles, and what someone they deputise for may do today. A deputy never
-- passes it on, and loses it the moment the other person loses it.
CREATE OR REPLACE FUNCTION core.user_permissions(uid uuid) RETURNS TABLE (permission text, department_id uuid)
LANGUAGE sql STABLE AS $$
  SELECT o.permission, o.department_id FROM core.own_permissions(uid) o
  UNION
  SELECT o.permission, o.department_id
    FROM core.delegation d JOIN core.app_user u ON u.id = d.principal_id AND u.status = 'active'
    CROSS JOIN LATERAL core.own_permissions(d.principal_id) o
   WHERE d.deputy_id = uid AND d.status = 'accepted' AND current_date BETWEEN d.starts_on AND d.ends_on
     AND o.permission = ANY (d.permissions) AND core.may_delegate(o.permission)
$$;

CREATE FUNCTION core.delegation_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id(); bad text;
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.created_by = me, 'a deputy is named by the signed-in person');
    PERFORM quality.need(NEW.status = 'proposed', 'a new deputy still has to accept');
    PERFORM quality.need(NEW.ends_on >= current_date, 'the last day is in the past');
    PERFORM quality.need(NEW.principal_id = me OR EXISTS (SELECT 1 FROM core.own_permissions(me) o WHERE o.permission = 'users.manage'),
      'a person names their own deputy, or someone who manages people does');
    SELECT x INTO bad FROM unnest(NEW.permissions) x
     WHERE NOT core.may_delegate(x) OR NOT EXISTS (SELECT 1 FROM core.own_permissions(NEW.principal_id) o WHERE o.permission = x) LIMIT 1;
    PERFORM quality.need(bad IS NULL, format('%s cannot be given to a deputy', bad));
    RETURN NEW;
  END IF;
  PERFORM quality.need((NEW.principal_id, NEW.deputy_id, NEW.permissions, NEW.starts_on, NEW.ends_on, NEW.reason, NEW.created_by, NEW.created_at)
    IS NOT DISTINCT FROM (OLD.principal_id, OLD.deputy_id, OLD.permissions, OLD.starts_on, OLD.ends_on, OLD.reason, OLD.created_by, OLD.created_at),
    'a deputy record is not changed; end it and name a new one', 'record_locked');
  IF NEW.status IS DISTINCT FROM OLD.status THEN
    PERFORM quality.need((OLD.status, NEW.status) IN (('proposed', 'accepted'), ('proposed', 'declined'), ('proposed', 'revoked'), ('accepted', 'revoked')),
      'a deputy record does not go back', 'record_locked');
    IF NEW.status IN ('accepted', 'declined') THEN
      PERFORM quality.need(NEW.deputy_id = me, 'the deputy accepts or declines');
      NEW.accepted_at := CASE WHEN NEW.status = 'accepted' THEN clock_timestamp() END;
    ELSE
      PERFORM quality.need(me IN (NEW.principal_id, NEW.deputy_id) OR EXISTS (SELECT 1 FROM core.own_permissions(me) o WHERE o.permission = 'users.manage'),
        'the person, their deputy or someone who manages people ends it');
      PERFORM quality.need(NEW.revoked_by = me AND quality.filled(NEW.revoked_reason), 'say why the deputy ends', 'reason_required');
    END IF;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER delegation_guard BEFORE INSERT OR UPDATE ON core.delegation FOR EACH ROW EXECUTE FUNCTION core.delegation_guard();

-- ---------------------------------------------------------------------------------------------
-- Numbering by department and site
-- ---------------------------------------------------------------------------------------------
-- Parts of a pattern: {CO} {SITE} {DEPT} {YYYY} {YY} {MM} and one running number, {SEQ}, {SEQ:4} or {NNN}.
ALTER TABLE core.number_sequence DROP CONSTRAINT number_sequence_pattern_check;
ALTER TABLE core.number_sequence
  ADD CONSTRAINT number_sequence_pattern_check CHECK (pattern ~ '\{(SEQ(:[1-9])?|N{1,9})\}'),
  ADD COLUMN counter_scope text NOT NULL DEFAULT 'company'
    CHECK (counter_scope IN ('company', 'site', 'department', 'site_department'));
CREATE TABLE core.number_counter (
  tenant_id  uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  key        text NOT NULL,
  scope      text NOT NULL,
  year       integer NOT NULL DEFAULT 0,
  next_value bigint NOT NULL DEFAULT 1 CHECK (next_value > 0),
  updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version integer NOT NULL DEFAULT 1,
  PRIMARY KEY (tenant_id, key, scope, year),
  FOREIGN KEY (tenant_id, key) REFERENCES core.number_sequence (tenant_id, key)
);

CREATE FUNCTION core.format_number(pattern text, seq bigint, at_date date, co text, site text, dept text) RETURNS text
LANGUAGE plpgsql IMMUTABLE AS $$
DECLARE out text := pattern; m text[];
BEGIN
  m := regexp_match(out, '\{(N{1,9})\}');
  IF m IS NOT NULL THEN out := regexp_replace(out, '\{N{1,9}\}', '{SEQ:' || length(m[1]) || '}'); END IF;
  out := replace(replace(replace(out, '{CO}', coalesce(co, '')), '{SITE}', coalesce(site, '')), '{DEPT}', coalesce(dept, ''));
  RETURN core.format_number(out, seq, at_date);
END $$;

CREATE FUNCTION core.number_pattern_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'UPDATE' AND NEW.pattern = OLD.pattern AND NEW.reset_yearly = OLD.reset_yearly AND NEW.counter_scope = OLD.counter_scope THEN
    RETURN NEW;
  END IF;
  -- Without these parts the same number would be issued twice.
  PERFORM quality.need(NOT NEW.reset_yearly OR NEW.pattern ~ '\{YY(YY)?\}', 'numbers that start again each year need the year in the pattern');
  PERFORM quality.need(NEW.counter_scope NOT IN ('department', 'site_department') OR NEW.pattern LIKE '%{DEPT}%', 'counting by department needs {DEPT} in the pattern');
  PERFORM quality.need(NEW.counter_scope NOT IN ('site', 'site_department') OR NEW.pattern LIKE '%{SITE}%', 'counting by site needs {SITE} in the pattern');
  RETURN NEW;
END $$;
CREATE TRIGGER pattern_guard BEFORE INSERT OR UPDATE ON core.number_sequence FOR EACH ROW EXECUTE FUNCTION core.number_pattern_guard();

-- Issues the next number for a record of a department and site. The row of the sequence is locked, so two people
-- never get the same number, and a rolled-back transaction gives its number back.
CREATE FUNCTION core.issue_number(seq_key text, p_department uuid DEFAULT NULL, p_site uuid DEFAULT NULL) RETURNS text
LANGUAGE plpgsql AS $$
DECLARE
  r core.number_sequence; co text; st text; de text; v_site uuid := p_site;
  today date := (clock_timestamp() AT TIME ZONE 'UTC')::date; yr int := extract(year FROM today)::int;
  sc text; value bigint;
BEGIN
  SELECT * INTO r FROM core.number_sequence WHERE tenant_id = core.current_tenant() AND key = seq_key FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'no numbering set up for %', seq_key USING ERRCODE = 'no_data_found'; END IF;
  SELECT t.code INTO co FROM platform.tenant t WHERE t.id = core.current_tenant();
  SELECT d.code, coalesce(p_site, d.site_id) INTO de, v_site FROM core.department d WHERE d.id = p_department;
  IF NOT FOUND THEN v_site := p_site; END IF;
  SELECT s.code INTO st FROM core.site s WHERE s.id = v_site;
  PERFORM quality.need(de IS NOT NULL OR r.pattern NOT LIKE '%{DEPT}%', 'this number has the department code in it: choose the department');
  PERFORM quality.need(st IS NOT NULL OR r.pattern NOT LIKE '%{SITE}%', 'this number has the site code in it: choose the site, or give the department a site');
  IF r.counter_scope = 'company' THEN
    value := CASE WHEN r.reset_yearly AND r.last_reset_year IS DISTINCT FROM yr THEN 1 ELSE r.next_value END;
    PERFORM set_config('app.numbering', '1', true);
    UPDATE core.number_sequence SET next_value = value + 1, last_reset_year = yr WHERE tenant_id = r.tenant_id AND key = r.key;
    PERFORM set_config('app.numbering', '', true);
  ELSE
    sc := CASE r.counter_scope WHEN 'site' THEN st WHEN 'department' THEN de ELSE st || '/' || de END;
    INSERT INTO core.number_counter AS c (key, scope, year, next_value) VALUES (seq_key, sc, CASE WHEN r.reset_yearly THEN yr ELSE 0 END, 2)
      ON CONFLICT (tenant_id, key, scope, year) DO UPDATE SET next_value = c.next_value + 1
      RETURNING next_value - 1 INTO value;
  END IF;
  RETURN core.format_number(r.pattern, value, today, co, st, de);
END $$;
-- Existing callers get the same treatment without a department.
CREATE OR REPLACE FUNCTION core.next_number(seq_key text) RETURNS text LANGUAGE sql AS $$ SELECT core.issue_number(seq_key, NULL, NULL) $$;

-- ---------------------------------------------------------------------------------------------
-- Versions of the configuration, and the changes that make them
-- ---------------------------------------------------------------------------------------------
CREATE TABLE core.config_version (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id    uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  kind         text NOT NULL CHECK (kind IN ('company', 'site', 'department', 'qms_settings', 'document_template', 'form')),
  subject      text NOT NULL CHECK (length(subject) BETWEEN 1 AND 60),
  version_no   integer NOT NULL CHECK (version_no > 0),
  content      jsonb NOT NULL CHECK (jsonb_typeof(content) = 'object'),
  status       text NOT NULL DEFAULT 'effective' CHECK (status IN ('effective', 'superseded')),
  basis        text NOT NULL CHECK (basis IN ('change', 'provisioned')),
  change_id    uuid,
  effective_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  ended_at     timestamptz,
  updated_at   timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version  integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, kind, subject, version_no)
);
CREATE UNIQUE INDEX config_one_effective ON core.config_version (tenant_id, kind, subject) WHERE status = 'effective';

CREATE TABLE core.config_change (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id     uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  number        text NOT NULL,
  kind          text NOT NULL CHECK (kind IN ('company', 'site', 'department', 'qms_settings', 'document_template', 'form')),
  subject       text NOT NULL CHECK (length(subject) BETWEEN 1 AND 60),
  title         text NOT NULL CHECK (length(btrim(title)) >= 3),
  base_version  integer NOT NULL DEFAULT 0,
  before        jsonb NOT NULL,
  after         jsonb NOT NULL CHECK (jsonb_typeof(after) = 'object'),
  reason        text NOT NULL CHECK (length(btrim(reason)) >= 5),
  impact        text,
  affected      jsonb NOT NULL DEFAULT '{}'::jsonb,
  effective_on  date NOT NULL,
  quality_change_id uuid REFERENCES quality.change_request (id),
  status        text NOT NULL DEFAULT 'draft'
                CHECK (status IN ('draft', 'in_approval', 'approved', 'effective', 'rejected', 'withdrawn')),
  created_by    uuid NOT NULL DEFAULT core.current_user_id() REFERENCES core.app_user (id),
  created_at    timestamptz NOT NULL DEFAULT clock_timestamp(),
  submitted_at  timestamptz,
  submit_signature uuid,
  decided_reason text,
  implemented_by uuid REFERENCES core.app_user (id),
  implemented_at timestamptz,
  implementation_note text,
  updated_at    timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version   integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, number)
);
CREATE UNIQUE INDEX config_change_open ON core.config_change (tenant_id, kind, subject)
  WHERE status IN ('in_approval', 'approved');
ALTER TABLE core.config_version ADD FOREIGN KEY (change_id) REFERENCES core.config_change (id);

CREATE TABLE core.config_step (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id     uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  change_id     uuid NOT NULL REFERENCES core.config_change (id),
  step_no       smallint NOT NULL CHECK (step_no BETWEEN 1 AND 8),
  label         text NOT NULL CHECK (length(btrim(label)) >= 3),
  meaning       text NOT NULL CHECK (meaning IN ('reviewed', 'approved')),
  role_code     text,
  user_id       uuid REFERENCES core.app_user (id),
  due_on        date,
  status        text NOT NULL DEFAULT 'waiting' CHECK (status IN ('waiting', 'signed', 'refused')),
  signed_by     uuid REFERENCES core.app_user (id),
  signed_at     timestamptz,
  signature_id  uuid,
  note          text,
  updated_at    timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version   integer NOT NULL DEFAULT 1,
  UNIQUE (change_id, step_no)
);

CREATE FUNCTION core.config_now(p_kind text, p_subject text) RETURNS core.config_version LANGUAGE sql STABLE AS $$
  SELECT v.* FROM core.config_version v WHERE v.tenant_id = core.current_tenant() AND v.kind = p_kind AND v.subject = p_subject AND v.status = 'effective'
$$;

-- May this person sign this step: the general permission, the role or name the step asks for (or that person's
-- deputy today).
CREATE FUNCTION core.may_sign_step(uid uuid, p_meaning text, p_role text, p_user uuid, p_review text, p_approve text) RETURNS boolean
LANGUAGE sql STABLE AS $$
  SELECT EXISTS (SELECT 1 FROM core.user_permissions(uid) x WHERE x.permission = CASE p_meaning WHEN 'reviewed' THEN p_review ELSE p_approve END)
     AND (p_user IS NULL OR p_user = uid OR EXISTS (SELECT 1 FROM core.delegation d WHERE d.principal_id = p_user AND d.deputy_id = uid
            AND d.status = 'accepted' AND current_date BETWEEN d.starts_on AND d.ends_on
            AND (CASE p_meaning WHEN 'reviewed' THEN p_review ELSE p_approve END) = ANY (d.permissions)))
     AND (p_role IS NULL OR EXISTS (SELECT 1 FROM core.role_assignment a JOIN core.role r ON r.id = a.role_id AND r.active
            WHERE r.code = p_role AND a.active AND a.valid_from <= current_date AND (a.valid_to IS NULL OR a.valid_to >= current_date)
              AND (a.user_id = uid OR EXISTS (SELECT 1 FROM core.delegation d WHERE d.principal_id = a.user_id AND d.deputy_id = uid
                     AND d.status = 'accepted' AND current_date BETWEEN d.starts_on AND d.ends_on
                     AND (CASE p_meaning WHEN 'reviewed' THEN p_review ELSE p_approve END) = ANY (d.permissions)))))
$$;

CREATE FUNCTION core.config_change_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id(); left_open int;
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.created_by = me, 'a change is proposed in the signed-in person''s name');
    PERFORM quality.need(NEW.status = 'draft', 'a new change starts as a draft');
    RETURN NEW;
  END IF;
  PERFORM quality.need((NEW.number, NEW.kind, NEW.subject, NEW.created_by, NEW.created_at) IS NOT DISTINCT FROM
    (OLD.number, OLD.kind, OLD.subject, OLD.created_by, OLD.created_at), 'a change keeps its number, subject and proposer', 'record_locked');
  IF OLD.status <> 'draft' THEN
    PERFORM quality.need((NEW.title, NEW.base_version, NEW.before, NEW.after, NEW.reason, NEW.impact, NEW.affected, NEW.effective_on, NEW.quality_change_id)
      IS NOT DISTINCT FROM (OLD.title, OLD.base_version, OLD.before, OLD.after, OLD.reason, OLD.impact, OLD.affected, OLD.effective_on, OLD.quality_change_id),
      'a submitted change is not edited; withdraw it and propose again', 'record_locked');
  END IF;
  IF NEW.status IS NOT DISTINCT FROM OLD.status THEN RETURN NEW; END IF;
  PERFORM quality.need((OLD.status, NEW.status) IN (('draft', 'in_approval'), ('draft', 'withdrawn'), ('in_approval', 'approved'),
    ('in_approval', 'rejected'), ('in_approval', 'withdrawn'), ('approved', 'effective'), ('approved', 'withdrawn')),
    'the change is not at that step', 'record_locked');
  IF NEW.status = 'in_approval' THEN
    PERFORM quality.need(quality.filled(NEW.impact, 10), 'write the impact assessment before sending the change for approval');
    PERFORM quality.need(NEW.after <> NEW.before, 'nothing changes');
    PERFORM quality.need(quality.signed(NEW.submit_signature, 'authored', 'core.config_change', NEW.id) AND NEW.created_by = me,
      'the proposer signs the change when sending it for approval');
    PERFORM quality.need(EXISTS (SELECT 1 FROM core.config_step s WHERE s.change_id = NEW.id AND s.meaning = 'approved'),
      'a change needs at least one approval step');
    NEW.submitted_at := clock_timestamp();
  ELSIF NEW.status = 'approved' THEN
    SELECT count(*) INTO left_open FROM core.config_step s WHERE s.change_id = NEW.id AND s.status <> 'signed';
    PERFORM quality.need(left_open = 0, 'every step has to be signed first');
  ELSIF NEW.status = 'rejected' THEN
    PERFORM quality.need(EXISTS (SELECT 1 FROM core.config_step s WHERE s.change_id = NEW.id AND s.status = 'refused'), 'a reviewer or approver refuses a change');
  ELSIF NEW.status = 'withdrawn' THEN
    PERFORM quality.need(quality.filled(NEW.decided_reason), 'say why the change is withdrawn', 'reason_required');
  ELSIF NEW.status = 'effective' THEN
    PERFORM quality.need(EXISTS (SELECT 1 FROM core.config_version v WHERE v.change_id = NEW.id), 'a change is put into effect with core.config_activate', 'record_locked');
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER change_guard BEFORE INSERT OR UPDATE ON core.config_change FOR EACH ROW EXECUTE FUNCTION core.config_change_guard();

CREATE FUNCTION core.config_step_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE c core.config_change; me uuid := core.current_user_id();
BEGIN
  SELECT * INTO c FROM core.config_change WHERE id = NEW.change_id;
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(c.status = 'draft' AND NEW.status = 'waiting', 'the steps are set when the change is sent for approval', 'record_locked');
    RETURN NEW;
  END IF;
  PERFORM quality.need((NEW.change_id, NEW.step_no, NEW.label, NEW.meaning, NEW.role_code, NEW.user_id, NEW.due_on) IS NOT DISTINCT FROM
    (OLD.change_id, OLD.step_no, OLD.label, OLD.meaning, OLD.role_code, OLD.user_id, OLD.due_on) AND OLD.status = 'waiting', 'a step is signed once and not changed', 'record_locked');
  IF NEW.status <> 'waiting' THEN
    PERFORM quality.need(c.status = 'in_approval', 'the change is not in approval');
    PERFORM quality.need(NEW.signed_by = me, 'a step is signed by the signed-in person');
    PERFORM quality.need(me <> c.created_by, 'the person who proposed the change does not review or approve it', 'segregation_of_duties');
    PERFORM quality.need(NOT EXISTS (SELECT 1 FROM core.config_step s WHERE s.change_id = c.id AND s.signed_by = me), 'each step is signed by a different person', 'segregation_of_duties');
    PERFORM quality.need(NOT EXISTS (SELECT 1 FROM core.config_step s WHERE s.change_id = c.id AND s.step_no < NEW.step_no AND s.status <> 'signed'), 'an earlier step is still waiting');
    IF NOT core.may_sign_step(me, NEW.meaning, NEW.role_code, NEW.user_id, 'config.review', 'config.approve') THEN
      RAISE EXCEPTION 'this step is for another person or role' USING ERRCODE = 'insufficient_privilege';
    END IF;
    PERFORM quality.need(quality.signed(NEW.signature_id, CASE NEW.status WHEN 'signed' THEN NEW.meaning ELSE 'rejected' END, 'core.config_step', NEW.id), 'the step needs an electronic signature');
    PERFORM quality.need(NEW.status <> 'refused' OR quality.filled(NEW.note, 5), 'say why the change is refused', 'reason_required');
    NEW.signed_at := clock_timestamp();
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER step_guard BEFORE INSERT OR UPDATE ON core.config_step FOR EACH ROW EXECUTE FUNCTION core.config_step_guard();

CREATE FUNCTION core.config_version_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  PERFORM quality.need((to_jsonb(NEW) - ARRAY['status', 'ended_at', 'updated_at', 'row_version']) = (to_jsonb(OLD) - ARRAY['status', 'ended_at', 'updated_at', 'row_version'])
    AND OLD.status = 'effective', 'a configuration version is never changed', 'record_locked');
  RETURN NEW;
END $$;
CREATE TRIGGER version_guard BEFORE UPDATE ON core.config_version FOR EACH ROW EXECUTE FUNCTION core.config_version_guard();

-- ---------------------------------------------------------------------------------------------
-- What the versions control in the live tables
-- ---------------------------------------------------------------------------------------------
CREATE FUNCTION core.site_identity_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE c jsonb;
BEGIN
  IF (NEW.code, NEW.name, NEW.address, NEW.postal_address, NEW.phone, NEW.email, NEW.licences) IS NOT DISTINCT FROM (OLD.code, OLD.name, OLD.address, OLD.postal_address, OLD.phone, OLD.email, OLD.licences)
     OR (core.config_now('company', 'company')).id IS NULL THEN RETURN NEW; END IF;
  c := (core.config_now('site', NEW.id::text)).content;
  PERFORM quality.need(c IS NOT NULL AND (c ->> 'code', c ->> 'name', c ->> 'address', c ->> 'postal_address', c ->> 'phone', c ->> 'email', coalesce(c -> 'licences', '[]')) IS NOT DISTINCT FROM
    (NEW.code, NEW.name, NEW.address, NEW.postal_address, NEW.phone, NEW.email, NEW.licences),
    'the code, name and addresses of a site change through a controlled identity change', 'controlled_change');
  RETURN NEW;
END $$;
CREATE TRIGGER identity_guard BEFORE UPDATE ON core.site FOR EACH ROW EXECUTE FUNCTION core.site_identity_guard();

CREATE FUNCTION core.department_identity_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE c jsonb;
BEGIN
  IF (NEW.code, NEW.name) IS NOT DISTINCT FROM (OLD.code, OLD.name) OR (core.config_now('company', 'company')).id IS NULL THEN RETURN NEW; END IF;
  c := (core.config_now('department', NEW.id::text)).content;
  PERFORM quality.need(c IS NOT NULL AND (c ->> 'code', c ->> 'name') IS NOT DISTINCT FROM (NEW.code, NEW.name),
    'the code and name of a department change through a controlled identity change', 'controlled_change');
  RETURN NEW;
END $$;
CREATE TRIGGER identity_guard BEFORE UPDATE ON core.department FOR EACH ROW EXECUTE FUNCTION core.department_identity_guard();

CREATE FUNCTION core.numbering_controlled_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE r jsonb;
BEGIN
  IF (NEW.pattern, NEW.reset_yearly, NEW.counter_scope) IS NOT DISTINCT FROM (OLD.pattern, OLD.reset_yearly, OLD.counter_scope) THEN RETURN NEW; END IF;
  r := (core.config_now('qms_settings', 'qms')).content -> 'numbering' -> NEW.key;
  PERFORM quality.need(r IS NULL OR (r ->> 'pattern', coalesce((r ->> 'reset_yearly')::boolean, false), coalesce(r ->> 'scope', 'company')) = (NEW.pattern, NEW.reset_yearly, NEW.counter_scope),
    'this numbering is part of the approved QMS settings; change it there', 'controlled_change');
  RETURN NEW;
END $$;
CREATE TRIGGER controlled_guard BEFORE UPDATE ON core.number_sequence FOR EACH ROW EXECUTE FUNCTION core.numbering_controlled_guard();

-- Puts an approved change into effect: ends the version before it, records the new one and updates the live
-- values. The only way a version is made after a company is set up.
CREATE FUNCTION core.config_activate(p_change uuid, p_note text) RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, core, platform, quality AS $$
DECLARE c core.config_change; now_v core.config_version; n integer; me uuid := core.current_user_id(); k text; r jsonb; qs text;
BEGIN
  SELECT * INTO c FROM core.config_change WHERE id = p_change AND tenant_id = core.current_tenant() FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'the change was not found' USING ERRCODE = 'no_data_found'; END IF;
  PERFORM quality.need(c.status = 'approved', 'only an approved change is put into effect');
  PERFORM quality.need(c.effective_on <= (clock_timestamp() AT TIME ZONE (SELECT t.time_zone FROM platform.tenant t WHERE t.id = c.tenant_id))::date, 'the effective date of the change has not come yet');
  IF NOT EXISTS (SELECT 1 FROM core.user_permissions(me) x WHERE x.permission IN ('config.approve', 'config.propose')) THEN
    RAISE EXCEPTION 'you may not put configuration into effect' USING ERRCODE = 'insufficient_privilege';
  END IF;
  PERFORM quality.need(quality.filled(p_note, 5), 'say how the change was put in place', 'reason_required');
  IF c.quality_change_id IS NOT NULL THEN
    SELECT q.status INTO qs FROM quality.change_request q WHERE q.id = c.quality_change_id;
    PERFORM quality.need(qs IN ('implementation', 'review', 'closed'), 'the change control behind this change is not approved yet');
  END IF;
  SELECT * INTO now_v FROM core.config_version v WHERE v.tenant_id = c.tenant_id AND v.kind = c.kind AND v.subject = c.subject AND v.status = 'effective' FOR UPDATE;
  PERFORM quality.need(coalesce(now_v.version_no, 0) = c.base_version, 'another version came into effect after this change was written; withdraw it and propose again');
  UPDATE core.config_version SET status = 'superseded', ended_at = clock_timestamp() WHERE id = now_v.id;
  n := c.base_version + 1;
  INSERT INTO core.config_version (tenant_id, kind, subject, version_no, content, basis, change_id) VALUES (c.tenant_id, c.kind, c.subject, n, c.after, 'change', c.id);
  UPDATE core.config_change SET status = 'effective', implemented_by = me, implemented_at = clock_timestamp(), implementation_note = btrim(p_note) WHERE id = c.id;
  IF c.kind = 'company' THEN
    -- Documents issued before the first approved identity print the name of that time. The row that keeps it was made only by
    -- the first print, so it is made here, before the name changes.
    INSERT INTO docs.layout (tenant_id, display_name) SELECT t.id, t.name FROM platform.tenant t WHERE t.id = c.tenant_id ON CONFLICT (tenant_id) DO NOTHING;
    UPDATE platform.tenant SET name = c.after ->> 'legal_name' WHERE id = c.tenant_id;
  ELSIF c.kind = 'site' THEN
    UPDATE core.site SET code = c.after ->> 'code', name = c.after ->> 'name', address = c.after ->> 'address', postal_address = c.after ->> 'postal_address',
      phone = c.after ->> 'phone', email = c.after ->> 'email', licences = coalesce(c.after -> 'licences', '[]') WHERE id = c.subject::uuid AND tenant_id = c.tenant_id;
  ELSIF c.kind = 'department' THEN
    UPDATE core.department SET code = c.after ->> 'code', name = c.after ->> 'name' WHERE id = c.subject::uuid AND tenant_id = c.tenant_id;
  ELSIF c.kind = 'qms_settings' THEN
    FOR k, r IN SELECT * FROM jsonb_each(coalesce(c.after -> 'numbering', '{}')) LOOP
      INSERT INTO core.number_sequence AS s (tenant_id, key, pattern, reset_yearly, counter_scope)
        VALUES (c.tenant_id, k, r ->> 'pattern', coalesce((r ->> 'reset_yearly')::boolean, false), coalesce(r ->> 'scope', 'company'))
        ON CONFLICT (tenant_id, key) DO UPDATE SET pattern = EXCLUDED.pattern, reset_yearly = EXCLUDED.reset_yearly, counter_scope = EXCLUDED.counter_scope
        WHERE (s.pattern, s.reset_yearly, s.counter_scope) IS DISTINCT FROM (EXCLUDED.pattern, EXCLUDED.reset_yearly, EXCLUDED.counter_scope);
    END LOOP;
  END IF;
  RETURN n;
END $$;

-- The identity to print on a page made now. A record that keeps it keeps the page as it was issued.
CREATE FUNCTION core.identity_now(p_site uuid, p_department uuid) RETURNS jsonb LANGUAGE plpgsql STABLE AS $$
DECLARE v core.config_version; d core.department; s core.site; t platform.tenant; co jsonb;
BEGIN
  SELECT * INTO t FROM platform.tenant WHERE id = core.current_tenant();
  v := core.config_now('company', 'company');
  co := coalesce(v.content, jsonb_build_object('legal_name', t.name)) || jsonb_build_object('company_code', t.code, 'version_no', coalesce(v.version_no, 0));
  SELECT * INTO d FROM core.department WHERE id = p_department;
  SELECT * INTO s FROM core.site WHERE id = coalesce(p_site, d.site_id, nullif(co ->> 'main_site_id', '')::uuid);
  RETURN jsonb_build_object('company', co,
    'site', CASE WHEN s.id IS NOT NULL THEN jsonb_build_object('id', s.id, 'code', s.code, 'name', s.name, 'address', s.address, 'postal_address', s.postal_address,
              'phone', s.phone, 'email', s.email, 'licences', s.licences, 'version_no', coalesce((core.config_now('site', s.id::text)).version_no, 0)) END,
    'department', CASE WHEN d.id IS NOT NULL THEN jsonb_build_object('id', d.id, 'code', d.code, 'name', d.name, 'version_no', coalesce((core.config_now('department', d.id::text)).version_no, 0)) END);
END $$;

-- ---------------------------------------------------------------------------------------------
-- The settings a quality record was made under
-- ---------------------------------------------------------------------------------------------
CREATE TABLE core.record_context (
  tenant_id        uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  record_table     text NOT NULL,
  record_id        uuid NOT NULL,
  company_version  integer NOT NULL,
  settings_version integer NOT NULL,
  recorded_at      timestamptz NOT NULL DEFAULT clock_timestamp(),
  PRIMARY KEY (tenant_id, record_table, record_id)
);
CREATE FUNCTION core.keep_context() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, core AS $$
BEGIN
  INSERT INTO core.record_context (tenant_id, record_table, record_id, company_version, settings_version)
  VALUES (NEW.tenant_id, TG_TABLE_SCHEMA || '.' || TG_TABLE_NAME, NEW.id,
    coalesce((SELECT v.version_no FROM core.config_version v WHERE v.tenant_id = NEW.tenant_id AND v.kind = 'company' AND v.status = 'effective'), 0),
    coalesce((SELECT v.version_no FROM core.config_version v WHERE v.tenant_id = NEW.tenant_id AND v.kind = 'qms_settings' AND v.status = 'effective'), 0))
  ON CONFLICT DO NOTHING;
  RETURN NULL;
END $$;

-- The latest date a record of a kind and class may be due, from the settings; NULL when the company set none.
CREATE FUNCTION core.qms_deadline(p_kind text, p_class text, p_from date) RETURNS date LANGUAGE sql STABLE AS $$
  SELECT CASE x ->> 'unit' WHEN 'months' THEN (p_from + make_interval(months => (x ->> 'n')::int))::date ELSE p_from + (x ->> 'n')::int END
    FROM jsonb_array_elements(coalesce((core.config_now('qms_settings', 'qms')).content -> 'classes' -> p_kind, '[]')) x
   WHERE x ->> 'code' = p_class AND x ->> 'n' IS NOT NULL
$$;
CREATE FUNCTION core.deadline_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE n jsonb := to_jsonb(NEW); o jsonb := CASE WHEN TG_OP = 'UPDATE' THEN to_jsonb(OLD) END; latest date;
BEGIN
  IF n ->> 'due_date' IS NULL OR n ->> 'classification' IS NULL
     OR (o IS NOT NULL AND (o ->> 'due_date', o ->> 'classification') IS NOT DISTINCT FROM (n ->> 'due_date', n ->> 'classification')) THEN RETURN NEW; END IF;
  latest := core.qms_deadline(TG_ARGV[0], n ->> 'classification', coalesce((n ->> TG_ARGV[1])::timestamptz::date, current_date));
  PERFORM quality.need(latest IS NULL OR (n ->> 'due_date')::date <= latest,
    format('the QMS settings give a %s %s until %s', n ->> 'classification', TG_ARGV[2], to_char(latest, 'DD Mon YYYY')), 'deadline');
  RETURN NEW;
END $$;
CREATE TRIGGER deadline_guard BEFORE INSERT OR UPDATE ON quality.deviation FOR EACH ROW EXECUTE FUNCTION core.deadline_guard('deviation', 'reported_at', 'deviation');
CREATE TRIGGER deadline_guard BEFORE INSERT OR UPDATE ON quality.complaint FOR EACH ROW EXECUTE FUNCTION core.deadline_guard('complaint', 'received_at', 'complaint');
CREATE TRIGGER deadline_guard BEFORE INSERT OR UPDATE ON quality.audit_finding FOR EACH ROW EXECUTE FUNCTION core.deadline_guard('finding', 'none', 'finding');

DO $$
DECLARE x text;
BEGIN
  FOREACH x IN ARRAY ARRAY['quality.deviation', 'quality.capa', 'quality.change_request', 'quality.complaint', 'quality.recall', 'quality.product_return', 'quality.audit',
                           'docs.document_version', 'logbook.logbook'] LOOP
    EXECUTE format('CREATE TRIGGER keep_context AFTER INSERT ON %s FOR EACH ROW EXECUTE FUNCTION core.keep_context()', x);
  END LOOP;
  FOREACH x IN ARRAY ARRAY['core.user_department', 'core.delegation', 'core.number_counter', 'core.config_version', 'core.config_change', 'core.config_step', 'core.record_context'] LOOP
    PERFORM core.enable_tenant_rls(x::regclass);
    EXECUTE format('CREATE TRIGGER no_delete BEFORE DELETE ON %s FOR EACH ROW EXECUTE FUNCTION core.forbid_delete()', x);
    IF x <> 'core.record_context' THEN
      EXECUTE format('CREATE TRIGGER touch BEFORE UPDATE ON %s FOR EACH ROW EXECUTE FUNCTION core.touch_row()', x);
    END IF;
    IF x NOT IN ('core.number_counter', 'core.record_context') THEN
      EXECUTE format('CREATE TRIGGER audit_capture AFTER INSERT OR UPDATE ON %s FOR EACH ROW EXECUTE FUNCTION audit.capture(''reason'', ''id'')', x);
    END IF;
    EXECUTE format('GRANT SELECT ON %s TO ardva_app, ardva_reporting', x);
  END LOOP;
END $$;
GRANT INSERT, UPDATE ON core.user_department, core.delegation, core.number_counter, core.config_change, core.config_step TO ardva_app;
REVOKE ALL ON FUNCTION core.config_activate(uuid, text), core.keep_context() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION core.config_activate(uuid, text) TO ardva_app;

-- ---------------------------------------------------------------------------------------------
-- Permissions, and the sync of the company's standard roles after a release
-- ---------------------------------------------------------------------------------------------
INSERT INTO platform.permission (code, module_code, description) VALUES
  ('config.read',    NULL, 'See the company profile, QMS settings, document templates and their changes'),
  ('config.propose', NULL, 'Propose changes to the company profile, QMS settings, templates and forms'),
  ('config.review',  NULL, 'Review a proposed configuration change'),
  ('config.approve', NULL, 'Approve configuration changes and put them into effect');
UPDATE platform.role_template SET permissions = permissions || ARRAY['config.read', 'config.propose'] WHERE code = 'company_admin';
UPDATE platform.role_template SET permissions = permissions || ARRAY['config.read', 'config.review', 'config.approve'] WHERE code = 'qa_head';
UPDATE platform.role_template SET permissions = permissions || ARRAY['config.read'] WHERE code = 'auditor';
INSERT INTO platform.role_template (code, name, description, permissions) VALUES
  ('config_reviewer', 'Configuration reviewer', 'Reviews changes to the company profile, QMS settings and templates', ARRAY['config.read', 'config.review']);

CREATE OR REPLACE FUNCTION core.module_role_gaps(p_module text)
RETURNS TABLE (role_code text, role_name text, missing text[], new_role boolean)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, core, platform AS $$
  SELECT rt.code, rt.name,
         ARRAY(SELECT x FROM unnest(rt.permissions) x WHERE r.id IS NULL OR NOT x = ANY (r.permissions) ORDER BY x),
         r.id IS NULL
    FROM platform.role_template rt
    LEFT JOIN core.role r ON r.tenant_id = core.current_tenant() AND r.code = rt.code
   WHERE rt.module_code IS NOT DISTINCT FROM nullif(p_module, 'foundation')
     AND (r.id IS NULL OR (r.is_system AND EXISTS (SELECT 1 FROM unnest(rt.permissions) x WHERE NOT x = ANY (r.permissions))))
   ORDER BY rt.code
$$;

CREATE OR REPLACE FUNCTION core.sync_module_roles(p_module text) RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, core, platform AS $$
DECLARE n integer := 0; k integer; m text := nullif(p_module, 'foundation');
BEGIN
  IF m IS NOT NULL AND NOT EXISTS (SELECT 1 FROM core.tenant_module t WHERE t.tenant_id = core.current_tenant() AND t.module_code = m AND t.enabled) THEN
    RAISE EXCEPTION 'the module is switched off for this company' USING ERRCODE = 'P0001', HINT = 'module_off';
  END IF;
  IF coalesce(current_setting('app.reason', true), '') = '' THEN
    RAISE EXCEPTION 'a role sync needs a reason' USING ERRCODE = 'P0001', HINT = 'reason_required';
  END IF;
  UPDATE core.role r
     SET permissions = ARRAY(SELECT DISTINCT x FROM unnest(r.permissions || rt.permissions) x ORDER BY x)
    FROM platform.role_template rt
   WHERE r.tenant_id = core.current_tenant() AND r.code = rt.code AND rt.module_code IS NOT DISTINCT FROM m AND r.is_system
     AND EXISTS (SELECT 1 FROM unnest(rt.permissions) x WHERE NOT x = ANY (r.permissions));
  GET DIAGNOSTICS k = ROW_COUNT;
  n := n + k;
  INSERT INTO core.role (tenant_id, code, name, description, permissions, is_system)
  SELECT core.current_tenant(), rt.code, rt.name, rt.description, rt.permissions, true FROM platform.role_template rt
   WHERE rt.module_code IS NOT DISTINCT FROM m
     AND NOT EXISTS (SELECT 1 FROM core.role r WHERE r.tenant_id = core.current_tenant() AND r.code = rt.code);
  GET DIAGNOSTICS k = ROW_COUNT;
  RETURN n + k;
END $$;
REVOKE ALL ON FUNCTION core.module_role_gaps(text), core.sync_module_roles(text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION core.module_role_gaps(text), core.sync_module_roles(text) TO ardva_app;
