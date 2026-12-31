-- Header fields (equipment, location and the like) are set once when a logbook is opened.
ALTER TABLE logbook.template ADD COLUMN header jsonb NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(header) = 'array');
ALTER TABLE logbook.template ADD COLUMN library_id text REFERENCES platform.logbook_library (id);
ALTER TABLE logbook.logbook ADD COLUMN header_values jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(header_values) = 'object');

CREATE OR REPLACE FUNCTION logbook.template_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF OLD.status <> 'draft' AND (NEW.columns IS DISTINCT FROM OLD.columns OR NEW.name IS DISTINCT FROM OLD.name
      OR NEW.verify_all IS DISTINCT FROM OLD.verify_all OR NEW.purpose IS DISTINCT FROM OLD.purpose
      OR NEW.header IS DISTINCT FROM OLD.header) THEN
    RAISE EXCEPTION 'an approved template cannot be changed; make a new version'
      USING ERRCODE = 'check_violation', HINT = 'template_locked';
  END IF;
  IF OLD.status = 'retired' AND NEW.status <> 'retired' THEN
    RAISE EXCEPTION 'a retired template cannot come back' USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END
$$;

CREATE OR REPLACE FUNCTION logbook.logbook_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'INSERT' AND NOT EXISTS (SELECT 1 FROM logbook.template t WHERE t.id = NEW.template_id AND t.status = 'effective') THEN
    RAISE EXCEPTION 'a logbook needs an approved template' USING ERRCODE = 'check_violation';
  END IF;
  IF TG_OP = 'UPDATE' AND (NEW.template_id <> OLD.template_id OR NEW.header_values IS DISTINCT FROM OLD.header_values) THEN
    RAISE EXCEPTION 'a logbook keeps its template version and header' USING ERRCODE = 'check_violation';
  END IF;
  IF TG_OP = 'UPDATE' AND OLD.status = 'closed' AND NEW.status <> 'closed' THEN
    RAISE EXCEPTION 'a closed logbook cannot be reopened' USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END
$$;

GRANT SELECT ON platform.logbook_category, platform.logbook_library TO ardva_app, ardva_platform;
