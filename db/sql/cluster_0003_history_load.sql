-- cluster_0003_history_load.sql
-- The history loader (db/sql/0026_migration.sql, function migration.load) inserts migrated records with
-- their original dates. Record guards set dates to "now" and walk records through their steps, so for the
-- load alone it switches row triggers off (session_replication_role = replica) inside one function owned by
-- ardva_owner; the function writes the audit trail itself and checks the foreign keys. Only that function
-- uses this right. Run once per cluster by the database administrator, like 0001.
GRANT SET ON PARAMETER session_replication_role TO ardva_owner;
