-- 0032_analytics_intelligence.sql
-- Data analytics, second part: what the intelligence screens keep. No calculated figure is stored here; figures
-- still come from the records through one calculation per KPI (backend/app/kpi).
--   kpi_governance  who owns a KPI, what it is for, its optional warning and critical values, and the fingerprint
--                   of the calculation it was agreed for. Signed; every change is a new version, none is edited.
--   data_source     who answers for a source of data and how old it may be before it counts as stale, versioned.
--   saved_view      a person's own pinned KPIs and saved analyses: a preference, switched off and never deleted.
-- Nothing is filled in here: until a company agrees an owner or a warning value, the screens say that none is set.
-- Run as ardva_owner.

CREATE TABLE analytics.kpi_governance (
  id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id        uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  kpi_id           text NOT NULL CHECK (kpi_id ~ '^KPI-[0-9]{2}$'),
  version_no       integer NOT NULL,
  purpose          text NOT NULL CHECK (length(btrim(purpose)) BETWEEN 10 AND 1000),
  owner_id         uuid NOT NULL REFERENCES core.app_user (id),
  department_id    uuid REFERENCES core.department (id),
  warning_value    numeric,
  critical_value   numeric,
  definition_hash  text NOT NULL CHECK (definition_hash ~ '^[0-9a-f]{64}$'),
  reason           text NOT NULL CHECK (length(btrim(reason)) BETWEEN 10 AND 1000),
  approved_by      uuid NOT NULL REFERENCES core.app_user (id),
  effective_from   timestamptz NOT NULL DEFAULT clock_timestamp(),
  signature_id     uuid NOT NULL REFERENCES core.e_signature (id),
  UNIQUE (tenant_id, kpi_id, version_no)
);

CREATE TABLE analytics.data_source (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id      uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  source         text NOT NULL CHECK (source ~ '^[a-z]+$'),
  version_no     integer NOT NULL,
  owner_id       uuid NOT NULL REFERENCES core.app_user (id),
  max_age_days   integer CHECK (max_age_days BETWEEN 1 AND 366),
  note           text CHECK (length(note) <= 1000),
  reason         text NOT NULL CHECK (length(btrim(reason)) BETWEEN 10 AND 1000),
  set_by         uuid NOT NULL REFERENCES core.app_user (id),
  effective_from timestamptz NOT NULL DEFAULT clock_timestamp(),
  UNIQUE (tenant_id, source, version_no)
);

CREATE TABLE analytics.saved_view (
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id   uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  user_id     uuid NOT NULL REFERENCES core.app_user (id),
  kind        text NOT NULL CHECK (kind IN ('kpi', 'view')),
  target      text NOT NULL CHECK (length(target) <= 500),
  label       text NOT NULL CHECK (length(btrim(label)) BETWEEN 2 AND 120),
  active      boolean NOT NULL DEFAULT true,
  created_at  timestamptz NOT NULL DEFAULT clock_timestamp(),
  updated_at  timestamptz NOT NULL DEFAULT clock_timestamp(),
  UNIQUE (tenant_id, user_id, kind, target),
  CHECK (CASE kind WHEN 'kpi' THEN target ~ '^KPI-[0-9]{2}$' ELSE target ~ '^/(modules/)?analytics/' END)
);

CREATE FUNCTION analytics.kpi_governance_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  PERFORM quality.need(TG_OP = 'INSERT', 'an agreed KPI definition is never edited; agree a new version instead', 'record_locked');
  PERFORM quality.need(NEW.approved_by = core.current_user_id(), 'a KPI definition is agreed in the signed-in person''s name');
  PERFORM quality.need(quality.signed(NEW.signature_id, 'approved', 'analytics.kpi_governance', NEW.id), 'a KPI definition needs a signature');
  PERFORM pg_advisory_xact_lock(hashtext('kpi_governance' || NEW.tenant_id::text || NEW.kpi_id));
  NEW.version_no := 1 + coalesce((SELECT max(g.version_no) FROM analytics.kpi_governance g WHERE g.kpi_id = NEW.kpi_id), 0);
  NEW.effective_from := clock_timestamp();
  RETURN NEW;
END $$;

CREATE FUNCTION analytics.data_source_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  PERFORM quality.need(TG_OP = 'INSERT', 'a data source entry is never edited; record a new version instead', 'record_locked');
  PERFORM quality.need(NEW.set_by = core.current_user_id(), 'a data source is recorded in the signed-in person''s name');
  PERFORM pg_advisory_xact_lock(hashtext('data_source' || NEW.tenant_id::text || NEW.source));
  NEW.version_no := 1 + coalesce((SELECT max(d.version_no) FROM analytics.data_source d WHERE d.source = NEW.source), 0);
  NEW.effective_from := clock_timestamp();
  RETURN NEW;
END $$;

CREATE FUNCTION analytics.saved_view_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  PERFORM quality.need(NEW.user_id = core.current_user_id(), 'a saved view belongs to the person who saves it');
  IF TG_OP = 'UPDATE' THEN
    PERFORM quality.need((NEW.user_id, NEW.kind, NEW.target) = (OLD.user_id, OLD.kind, OLD.target), 'a saved view keeps its owner and target');
  END IF;
  NEW.updated_at := clock_timestamp();
  RETURN NEW;
END $$;

CREATE TRIGGER kpi_governance_guard BEFORE INSERT OR UPDATE ON analytics.kpi_governance FOR EACH ROW EXECUTE FUNCTION analytics.kpi_governance_guard();
CREATE TRIGGER data_source_guard BEFORE INSERT OR UPDATE ON analytics.data_source FOR EACH ROW EXECUTE FUNCTION analytics.data_source_guard();
CREATE TRIGGER saved_view_guard BEFORE INSERT OR UPDATE ON analytics.saved_view FOR EACH ROW EXECUTE FUNCTION analytics.saved_view_guard();

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['analytics.kpi_governance', 'analytics.data_source', 'analytics.saved_view'] LOOP
    PERFORM core.enable_tenant_rls(t::regclass);
    EXECUTE format('CREATE TRIGGER audit_capture AFTER INSERT OR UPDATE ON %s '
                   'FOR EACH ROW EXECUTE FUNCTION audit.capture(%L, %L)', t, 'reason', 'id');
    EXECUTE format('CREATE TRIGGER no_delete BEFORE DELETE ON %s FOR EACH ROW EXECUTE FUNCTION core.forbid_delete()', t);
  END LOOP;
END
$$;

-- For the forecast and data quality screens: when each source last changed, without letting the reporting role
-- read the audit trail itself.
CREATE FUNCTION analytics.last_changes(tables text[]) RETURNS TABLE (table_name text, changed_at timestamptz)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
  SELECT t, (SELECT max(e.occurred_at) FROM audit.audit_event e WHERE e.tenant_id = core.current_tenant() AND e.table_name = t)
    FROM unnest(tables) t
$$;

REVOKE ALL ON FUNCTION analytics.kpi_governance_guard(), analytics.data_source_guard(), analytics.saved_view_guard(),
  analytics.last_changes(text[]) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION analytics.last_changes(text[]) TO ardva_app, ardva_reporting;
GRANT SELECT, INSERT ON analytics.kpi_governance, analytics.data_source TO ardva_app;
GRANT SELECT, INSERT, UPDATE ON analytics.saved_view TO ardva_app;
GRANT SELECT ON analytics.kpi_governance, analytics.data_source, analytics.saved_view TO ardva_reporting;
