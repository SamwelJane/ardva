-- 0030_sso.sql
-- Single sign-on with the company's own directory (OpenID Connect: Microsoft Entra ID, Google, Keycloak, others).
--   core.sso_provider   one per company: issuer, client id, sealed client secret, whether a second factor
--                       done at the directory counts, and whether it is switched on
--   core.sso_identity   which directory account (issuer and subject) belongs to which person. A person links
--                       their own account while signed in with their password; nothing is matched by e-mail or
--                       name, which a directory administrator could change. Never deleted: unlinked with a reason
-- Signatures do not change: they still need the person's own password (21 CFR 11.200).
-- Run as ardva_owner.

CREATE TABLE core.sso_provider (
  tenant_id          uuid PRIMARY KEY DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  issuer             text NOT NULL CHECK (issuer ~ '^https://[^\s/?#@]+(/[^\s?#]*)?$'),
  client_id          text NOT NULL CHECK (length(btrim(client_id)) BETWEEN 1 AND 300),
  client_secret_enc  text,
  trust_mfa          boolean NOT NULL DEFAULT false,
  enabled            boolean NOT NULL DEFAULT false,
  updated_at         timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version        integer NOT NULL DEFAULT 1
);

CREATE TABLE core.sso_identity (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id    uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  user_id      uuid NOT NULL REFERENCES core.app_user (id),
  issuer       text NOT NULL,
  subject      text NOT NULL CHECK (length(subject) BETWEEN 1 AND 255),
  linked_at    timestamptz NOT NULL DEFAULT clock_timestamp(),
  unlinked_at  timestamptz,
  updated_at   timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version  integer NOT NULL DEFAULT 1
);
CREATE UNIQUE INDEX sso_identity_subject ON core.sso_identity (tenant_id, issuer, subject) WHERE unlinked_at IS NULL;
CREATE UNIQUE INDEX sso_identity_person ON core.sso_identity (tenant_id, user_id) WHERE unlinked_at IS NULL;

CREATE FUNCTION core.sso_identity_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'INSERT' THEN
    IF NEW.user_id IS DISTINCT FROM core.current_user_id() THEN
      RAISE EXCEPTION 'a directory account is linked by the signed-in person only' USING ERRCODE = 'insufficient_privilege';
    END IF;
    NEW.linked_at := clock_timestamp();
    NEW.unlinked_at := NULL;
    RETURN NEW;
  END IF;
  IF NEW.tenant_id <> OLD.tenant_id OR NEW.user_id <> OLD.user_id OR NEW.issuer <> OLD.issuer OR NEW.subject <> OLD.subject
     OR NEW.linked_at <> OLD.linked_at THEN
    RAISE EXCEPTION 'a linked directory account never changes: unlink it and link again' USING ERRCODE = 'check_violation';
  END IF;
  IF OLD.unlinked_at IS NOT NULL THEN
    RAISE EXCEPTION 'an unlinked directory account stays unlinked' USING ERRCODE = 'check_violation';
  END IF;
  IF NEW.unlinked_at IS NOT NULL THEN NEW.unlinked_at := clock_timestamp(); END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER guard BEFORE INSERT OR UPDATE ON core.sso_identity FOR EACH ROW EXECUTE FUNCTION core.sso_identity_guard();

DO $$
DECLARE spec text[];
BEGIN
  FOREACH spec SLICE 1 IN ARRAY ARRAY[['core.sso_provider', 'tenant_id'], ['core.sso_identity', 'id']] LOOP
    PERFORM core.enable_tenant_rls(spec[1]::regclass);
    EXECUTE format('CREATE TRIGGER touch BEFORE UPDATE ON %s FOR EACH ROW EXECUTE FUNCTION core.touch_row()', spec[1]);
    EXECUTE format('CREATE TRIGGER audit_capture AFTER INSERT OR UPDATE ON %s FOR EACH ROW EXECUTE FUNCTION audit.capture(%L, %L)', spec[1], 'reason', spec[2]);
    EXECUTE format('CREATE TRIGGER no_delete BEFORE DELETE ON %s FOR EACH ROW EXECUTE FUNCTION core.forbid_delete()', spec[1]);
  END LOOP;
END
$$;

REVOKE ALL ON FUNCTION core.sso_identity_guard() FROM PUBLIC;
GRANT SELECT, INSERT, UPDATE ON core.sso_provider, core.sso_identity TO ardva_app;
