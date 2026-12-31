-- 0024_role_sync.sql
-- Role sync for companies that switched a module on before a release added permissions or roles to it.
-- A company's module roles are copies of the role templates made when the module was switched on
-- (core.add_module_roles). A later release can add a permission to a template (e.g. stream C gave the QC
-- reviewer method.author) or a new template (e.g. the report roles); those companies' copies stay as they
-- were until synced. Sync only adds: the template's permissions missing from the company's role of the same
-- code, and template roles the company does not have. It never removes a permission a company added or
-- changes a role the company made itself. The change is audited like any role change, with a reason.
-- Run as ardva_owner.

-- What a sync would add, for the company in context: one row per role.
CREATE FUNCTION core.module_role_gaps(p_module text)
RETURNS TABLE (role_code text, role_name text, missing text[], new_role boolean)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, core, platform AS $$
  SELECT rt.code, rt.name,
         ARRAY(SELECT x FROM unnest(rt.permissions) x WHERE r.id IS NULL OR NOT x = ANY (r.permissions) ORDER BY x),
         r.id IS NULL
    FROM platform.role_template rt
    LEFT JOIN core.role r ON r.tenant_id = core.current_tenant() AND r.code = rt.code
   WHERE rt.module_code = p_module
     AND (r.id IS NULL OR (r.is_system AND EXISTS (SELECT 1 FROM unnest(rt.permissions) x WHERE NOT x = ANY (r.permissions))))
   ORDER BY rt.code
$$;

-- Applies the sync for the company in context; returns how many roles were added or extended.
CREATE FUNCTION core.sync_module_roles(p_module text) RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, core, platform AS $$
DECLARE n integer := 0; k integer;
BEGIN
  IF NOT EXISTS (SELECT 1 FROM core.tenant_module m WHERE m.tenant_id = core.current_tenant() AND m.module_code = p_module AND m.enabled) THEN
    RAISE EXCEPTION 'the module is switched off for this company' USING ERRCODE = 'P0001', HINT = 'module_off';
  END IF;
  IF coalesce(current_setting('app.reason', true), '') = '' THEN
    RAISE EXCEPTION 'a role sync needs a reason' USING ERRCODE = 'P0001', HINT = 'reason_required';
  END IF;
  UPDATE core.role r
     SET permissions = ARRAY(SELECT DISTINCT x FROM unnest(r.permissions || rt.permissions) x ORDER BY x)
    FROM platform.role_template rt
   WHERE r.tenant_id = core.current_tenant() AND r.code = rt.code AND rt.module_code = p_module AND r.is_system
     AND EXISTS (SELECT 1 FROM unnest(rt.permissions) x WHERE NOT x = ANY (r.permissions));
  GET DIAGNOSTICS k = ROW_COUNT;
  n := n + k;
  n := n + core.add_module_roles(p_module);
  RETURN n;
END $$;

REVOKE ALL ON FUNCTION core.module_role_gaps(text), core.sync_module_roles(text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION core.module_role_gaps(text), core.sync_module_roles(text) TO ardva_app;
