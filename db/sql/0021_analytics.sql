-- 0021_analytics.sql
-- Data analytics, first part (schema analytics).
--   kpi_target    the target of each KPI in the catalogue, changed only by the head of QA with a reason and a
--                 signature; every change is a new row, so the history stays (the current target is the latest)
--   kpi_snapshot  the month-end value of point-in-time KPIs (stock near expiry, backlog, compliance positions),
--                 saved once by the scheduled worker and never changed, so past months stay as they were
-- Also adds the creation time to batches and orders, which batch cycle time and on-time delivery need.
-- The 63 KPI calculations themselves are tested Python functions over named SQL queries (backend/app/kpi).
-- Run as ardva_owner.

INSERT INTO platform.permission (code, module_code, description) VALUES
  ('analytics.read', 'analytics', 'See dashboards, KPIs and the records behind them'),
  ('kpi.target',     'analytics', 'Change KPI targets, with a reason and a signature (head of QA)');

INSERT INTO platform.role_template (code, name, description, permissions, module_code) VALUES
  ('dashboard_viewer', 'Dashboard viewer', 'Sees dashboards and KPIs (directors, managers)', ARRAY['analytics.read'], 'analytics'),
  ('kpi_owner', 'KPI target owner', 'Sets KPI targets (head of QA)', ARRAY['analytics.read', 'kpi.target'], 'analytics');

CREATE SCHEMA analytics AUTHORIZATION ardva_owner;

CREATE TABLE analytics.kpi_target (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id    uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  kpi_id       text NOT NULL CHECK (kpi_id ~ '^KPI-[0-9]{2}$'),
  kind         text NOT NULL CHECK (kind IN ('min', 'max', 'falling', 'rising')),
  value        numeric,
  reason       text NOT NULL CHECK (length(btrim(reason)) >= 10),
  set_by       uuid NOT NULL REFERENCES core.app_user (id),
  set_at       timestamptz NOT NULL DEFAULT clock_timestamp(),
  signature_id uuid NOT NULL REFERENCES core.e_signature (id),
  CHECK ((kind IN ('min', 'max')) = (value IS NOT NULL))
);
CREATE INDEX kpi_target_latest ON analytics.kpi_target (tenant_id, kpi_id, set_at DESC);

CREATE TABLE analytics.kpi_snapshot (
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id   uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  kpi_id      text NOT NULL CHECK (kpi_id ~ '^KPI-[0-9]{2}$'),
  month       date NOT NULL CHECK (extract(day FROM month) = 1),
  value       numeric,
  numerator   numeric,
  denominator numeric,
  state_note  text,
  records     jsonb NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(records) = 'array'),
  saved_at    timestamptz NOT NULL DEFAULT clock_timestamp(),
  saved_by    text NOT NULL,
  UNIQUE (tenant_id, kpi_id, month)
);

CREATE FUNCTION analytics.target_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  PERFORM quality.need(TG_OP = 'INSERT', 'a target change is never edited; set a new target instead', 'record_locked');
  PERFORM quality.need(NEW.set_by = core.current_user_id(), 'a target is set in the signed-in person''s name');
  PERFORM quality.need(quality.signed(NEW.signature_id, 'approved', 'analytics.kpi_target', NEW.id), 'a target change needs a signature');
  NEW.set_at := clock_timestamp();
  RETURN NEW;
END $$;

CREATE FUNCTION analytics.snapshot_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  PERFORM quality.need(TG_OP = 'INSERT', 'a saved month-end value never changes', 'record_locked');
  PERFORM quality.need(NEW.month <= date_trunc('month', now() AT TIME ZONE 'UTC')::date, 'only a month that has ended is saved');
  NEW.saved_at := clock_timestamp();
  RETURN NEW;
END $$;

CREATE TRIGGER target_guard BEFORE INSERT OR UPDATE ON analytics.kpi_target FOR EACH ROW EXECUTE FUNCTION analytics.target_guard();
CREATE TRIGGER snapshot_guard BEFORE INSERT OR UPDATE ON analytics.kpi_snapshot FOR EACH ROW EXECUTE FUNCTION analytics.snapshot_guard();

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['analytics.kpi_target', 'analytics.kpi_snapshot'] LOOP
    PERFORM core.enable_tenant_rls(t::regclass);
    EXECUTE format('CREATE TRIGGER audit_capture AFTER INSERT OR UPDATE ON %s '
                   'FOR EACH ROW EXECUTE FUNCTION audit.capture(%L, %L)', t, 'reason', 'id');
    EXECUTE format('CREATE TRIGGER no_delete BEFORE DELETE ON %s FOR EACH ROW EXECUTE FUNCTION core.forbid_delete()', t);
  END LOOP;
END
$$;

-- creation times that two KPIs need (rows made before this release take the time of the upgrade)
ALTER TABLE prod.batch ADD COLUMN created_at timestamptz NOT NULL DEFAULT clock_timestamp();
ALTER TABLE stock.dispatch ADD COLUMN created_at timestamptz NOT NULL DEFAULT clock_timestamp();

REVOKE ALL ON FUNCTION analytics.target_guard(), analytics.snapshot_guard() FROM PUBLIC;
GRANT USAGE ON SCHEMA analytics TO ardva_app, ardva_reporting;
GRANT SELECT, INSERT ON analytics.kpi_target, analytics.kpi_snapshot TO ardva_app;
GRANT SELECT ON analytics.kpi_target, analytics.kpi_snapshot TO ardva_reporting;
