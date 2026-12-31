-- 0001_roles.sql
-- Cluster roles used by the Ad Solutions platform.
-- Run once per PostgreSQL cluster by the database administrator.
-- Passwords are set by the deployment (never stored in this repository).
--
--   ardva_owner      owns every schema object; used only by migrations.
--   ardva_app        the API and workers; subject to row-level security,
--                    cannot update or delete the audit trail or signatures.
--   ardva_platform   the Ardva platform console; sees platform configuration
--                    only, never company records.
--   ardva_reporting  read-only access for the reporting store (later phase).

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ardva_owner') THEN
    CREATE ROLE ardva_owner NOLOGIN NOBYPASSRLS;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ardva_app') THEN
    CREATE ROLE ardva_app LOGIN NOBYPASSRLS;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ardva_platform') THEN
    CREATE ROLE ardva_platform LOGIN NOBYPASSRLS;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ardva_reporting') THEN
    CREATE ROLE ardva_reporting LOGIN NOBYPASSRLS;
  END IF;
END
$$;
