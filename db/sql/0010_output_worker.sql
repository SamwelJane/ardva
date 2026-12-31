-- 0010_output_worker.sql
-- Company document layout for PDF and Word output, and the list of companies
-- the scheduled worker serves. Run as ardva_owner.

CREATE TABLE docs.layout (
  tenant_id     uuid PRIMARY KEY DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  display_name  text NOT NULL CHECK (length(btrim(display_name)) > 1),
  address       text NOT NULL DEFAULT '',
  footer_text   text NOT NULL DEFAULT '',
  updated_at    timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version   integer NOT NULL DEFAULT 1
);
DO $$
BEGIN
  PERFORM core.enable_tenant_rls('docs.layout'::regclass);
END
$$;
CREATE TRIGGER touch BEFORE UPDATE ON docs.layout FOR EACH ROW EXECUTE FUNCTION core.touch_row();
CREATE TRIGGER audit_capture AFTER INSERT OR UPDATE ON docs.layout
  FOR EACH ROW EXECUTE FUNCTION audit.capture('reason', 'tenant_id');
CREATE TRIGGER no_delete BEFORE DELETE ON docs.layout FOR EACH ROW EXECUTE FUNCTION core.forbid_delete();
GRANT SELECT, INSERT, UPDATE ON docs.layout TO ardva_app;

-- Active companies, for the scheduled worker only.
CREATE FUNCTION core.worker_tenants() RETURNS SETOF uuid
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, platform AS $$
  SELECT id FROM platform.tenant WHERE status = 'active' ORDER BY created_at
$$;
REVOKE ALL ON FUNCTION core.worker_tenants() FROM PUBLIC;
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ardva_worker') THEN
    GRANT EXECUTE ON FUNCTION core.worker_tenants() TO ardva_worker;
  END IF;
END
$$;
