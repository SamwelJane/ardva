-- cluster_0002_worker_role.sql
-- The scheduled worker runs company jobs (such as effective-date activation)
-- with the application's privileges, under row-level security, one company at
-- a time. Run once per cluster by the database administrator, like 0001.
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ardva_worker') THEN
    CREATE ROLE ardva_worker LOGIN NOBYPASSRLS;
  END IF;
END
$$;
GRANT ardva_app TO ardva_worker;
