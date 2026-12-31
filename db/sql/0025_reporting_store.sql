-- 0025_reporting_store.sql
-- The reporting store: dashboards, KPI pages and reports can read through a separate connection as the
-- read-only role ardva_reporting (ARDVA_REPORTING_DATABASE_URL), pointed at the primary or at a streaming
-- replica, so month-end recalculation and large dashboards do not load the transaction connections.
-- The role reads what the KPI engine needs and nothing else; row-level security keeps it to the company
-- in context exactly as for the application. It never reads secrets (password, authenticator and badge
-- hashes) and cannot write.
-- Run as ardva_owner.

GRANT EXECUTE ON FUNCTION core.current_tenant(), core.current_user_id() TO ardva_reporting;
GRANT USAGE ON SCHEMA core, platform, training, logbook TO ardva_reporting;
GRANT SELECT ON core.department, core.site, core.tenant_module, platform.module, core.e_signature TO ardva_reporting;
GRANT SELECT (id, tenant_id, username, full_name, job_title, department_id, status) ON core.app_user TO ardva_reporting;
GRANT SELECT ON training.assignment, logbook.logbook, logbook.entry, logbook.paper_line TO ardva_reporting;
GRANT SELECT (id, code, name, time_zone, is_demo) ON platform.tenant TO ardva_reporting;
CREATE POLICY reporting_own_tenant ON platform.tenant FOR SELECT TO ardva_reporting USING (id = core.current_tenant());
