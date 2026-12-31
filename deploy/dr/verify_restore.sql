-- After a restore: every company's audit trail chain verifies, and the counts per table are listed so they can
-- be compared with the source at the target time. Run as the DBA on the restored database.
\pset format unaligned
\pset tuples_only on
-- verify_chain checks the company in context, so each company is set in turn
SELECT format('SELECT set_config(%L, %L, false)', 'app.tenant_id', t.id),
       format($q$SELECT 'audit chain ' || %L || ': ' || CASE WHEN v.ok THEN 'verified' ELSE 'BROKEN at ' || v.first_bad_id END
                  || ' (' || v.checked || ' events)' FROM audit.verify_chain(%L) v$q$, t.code, t.id)
  FROM platform.tenant t ORDER BY t.code \gexec
SELECT 'count ' || s.n || ' ' || (xpath('/row/c/text()', query_to_xml(format('SELECT count(*) AS c FROM %s', s.n), false, true, '')))[1]::text
  FROM (SELECT n.nspname || '.' || c.relname AS n FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
         WHERE c.relkind IN ('r', 'p') AND NOT c.relispartition
           AND n.nspname IN ('core', 'docs', 'logbook', 'training', 'quality', 'stock', 'prod', 'lab', 'eng', 'gov', 'analytics',
                             'migration', 'integration', 'audit')) s ORDER BY s.n;
