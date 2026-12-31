-- 0013_paper_pages.sql
-- Pages of paper logbooks brought into the electronic logbook. A scanned page
-- is the true copy (kept with its SHA-256). The reader proposes what it can see
-- on the page; a person transcribes every line as a paper entry; a second
-- person compares the entries with the image and signs. Paper entries sit in
-- the same logbook as electronic ones, in one sequence, each showing the page
-- and line it came from. Run as ardva_owner.

INSERT INTO platform.permission (code, module_code, description) VALUES
  ('logbook.transcribe', 'documents', 'Upload pages of paper logbooks and transcribe them');

INSERT INTO platform.role_template (code, name, description, permissions, module_code) VALUES
  ('logbook_transcriber', 'Logbook transcriber', 'Brings pages of paper logbooks into the electronic logbook',
     ARRAY['docs.read', 'files.upload', 'logbook.transcribe'], 'documents');

-- ---- pages -----------------------------------------------------------------------------
CREATE TABLE logbook.paper_page (
  id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id        uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  logbook_id       uuid NOT NULL REFERENCES logbook.logbook (id),
  book_ref         text NOT NULL DEFAULT '' CHECK (length(book_ref) <= 60),
  page_no          integer NOT NULL CHECK (page_no BETWEEN 1 AND 100000),
  file_id          uuid NOT NULL REFERENCES core.file_object (id),
  status           text NOT NULL DEFAULT 'queued' CHECK (status IN ('queued', 'read', 'transcribed', 'checked')),
  uploaded_by      uuid NOT NULL REFERENCES core.app_user (id),
  uploaded_at      timestamptz NOT NULL DEFAULT clock_timestamp(),
  read_engine      text,
  read_at          timestamptz,
  read_error       text,
  read_text        text,
  read_confidence  numeric(5, 2) CHECK (read_confidence BETWEEN 0 AND 100),
  transcribed_by   uuid REFERENCES core.app_user (id),
  transcribed_at   timestamptz,
  returned_reason  text,
  checked_by       uuid REFERENCES core.app_user (id),
  checked_at       timestamptz,
  signature_id     uuid REFERENCES core.e_signature (id),
  updated_at       timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version      integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, logbook_id, book_ref, page_no),
  CHECK (checked_by IS NULL OR checked_by <> transcribed_by)
);
CREATE INDEX paper_page_by_logbook ON logbook.paper_page (logbook_id, book_ref, page_no);
CREATE INDEX paper_page_queued ON logbook.paper_page (uploaded_at) WHERE status = 'queued';

-- What the reader proposed for each line. Kept as it was read, never changed:
-- it shows what the machine suggested next to what the person transcribed.
CREATE TABLE logbook.paper_line (
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id   uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  page_id     uuid NOT NULL REFERENCES logbook.paper_page (id),
  line_no     smallint NOT NULL CHECK (line_no > 0),
  raw_text    text NOT NULL,
  proposed    jsonb NOT NULL CHECK (jsonb_typeof(proposed) = 'object'),
  confidence  jsonb NOT NULL CHECK (jsonb_typeof(confidence) = 'object'),
  UNIQUE (tenant_id, page_id, line_no)
);

-- ---- paper entries -------------------------------------------------------------------------
ALTER TABLE logbook.entry
  ADD COLUMN source        text NOT NULL DEFAULT 'electronic' CHECK (source IN ('electronic', 'paper')),
  ADD COLUMN paper_page_id uuid REFERENCES logbook.paper_page (id),
  ADD COLUMN paper_line    smallint CHECK (paper_line > 0),
  ADD COLUMN written_on    date,
  ADD COLUMN written_by    text CHECK (written_by IS NULL OR length(btrim(written_by)) BETWEEN 1 AND 120),
  ADD CONSTRAINT entry_paper_provenance CHECK (
    (source = 'electronic' AND paper_page_id IS NULL AND paper_line IS NULL AND written_on IS NULL AND written_by IS NULL)
    OR (source = 'paper' AND paper_page_id IS NOT NULL AND paper_line IS NOT NULL AND written_by IS NOT NULL));
CREATE UNIQUE INDEX entry_one_per_paper_line ON logbook.entry (paper_page_id, paper_line)
  WHERE paper_page_id IS NOT NULL AND corrects_id IS NULL;

-- A paper entry belongs to a page of the same logbook. New lines are added
-- while the page is being transcribed; a correction of a paper line is allowed
-- at any time and keeps the original. Every paper entry is checked by a second
-- person. The provenance of an entry never changes.
CREATE FUNCTION logbook.paper_entry_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE pg record;
BEGIN
  IF TG_OP = 'UPDATE' THEN
    IF NEW.source <> OLD.source OR NEW.paper_page_id IS DISTINCT FROM OLD.paper_page_id
       OR NEW.paper_line IS DISTINCT FROM OLD.paper_line OR NEW.written_on IS DISTINCT FROM OLD.written_on
       OR NEW.written_by IS DISTINCT FROM OLD.written_by THEN
      RAISE EXCEPTION 'where an entry came from cannot be changed' USING ERRCODE = 'check_violation', HINT = 'entry_locked';
    END IF;
    RETURN NEW;
  END IF;
  IF NEW.source <> 'paper' THEN
    RETURN NEW;
  END IF;
  SELECT p.logbook_id, p.status INTO pg FROM logbook.paper_page p WHERE p.id = NEW.paper_page_id;
  IF NOT FOUND OR pg.logbook_id <> NEW.logbook_id THEN
    RAISE EXCEPTION 'a paper entry comes from a page of the same logbook' USING ERRCODE = 'check_violation';
  END IF;
  IF NEW.corrects_id IS NULL AND pg.status <> 'read' THEN
    RAISE EXCEPTION 'lines are added to a page only while it is being transcribed'
      USING ERRCODE = 'check_violation', HINT = 'page_not_open';
  END IF;
  IF NEW.corrects_id IS NOT NULL AND NOT EXISTS (
       SELECT 1 FROM logbook.entry o WHERE o.id = NEW.corrects_id AND o.paper_page_id = NEW.paper_page_id
                                       AND o.paper_line = NEW.paper_line) THEN
    RAISE EXCEPTION 'a correction of a paper line keeps its page and line' USING ERRCODE = 'check_violation';
  END IF;
  NEW.needs_verification := true;
  NEW.status := 'awaiting_verification';
  RETURN NEW;
END
$$;
CREATE TRIGGER paper_entry_guard BEFORE INSERT OR UPDATE ON logbook.entry
  FOR EACH ROW EXECUTE FUNCTION logbook.paper_entry_guard();

-- ---- page life cycle -----------------------------------------------------------------------
-- queued -> read (by the reader, once) -> transcribed (by the transcriber)
--   -> checked (by someone else, signed, every paper entry verified)
--   or back to read with a reason.
CREATE FUNCTION logbook.paper_page_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'INSERT' THEN
    IF NEW.uploaded_by IS DISTINCT FROM core.current_user_id() THEN
      RAISE EXCEPTION 'a page is uploaded by the signed-in person' USING ERRCODE = 'insufficient_privilege';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM logbook.logbook l WHERE l.id = NEW.logbook_id AND l.status = 'open') THEN
      RAISE EXCEPTION 'pages are added to an open logbook' USING ERRCODE = 'check_violation';
    END IF;
    NEW.status := 'queued';
    NEW.uploaded_at := clock_timestamp();
    RETURN NEW;
  END IF;
  IF NEW.logbook_id <> OLD.logbook_id OR NEW.book_ref <> OLD.book_ref OR NEW.page_no <> OLD.page_no
     OR NEW.file_id <> OLD.file_id OR NEW.uploaded_by <> OLD.uploaded_by OR NEW.uploaded_at <> OLD.uploaded_at THEN
    RAISE EXCEPTION 'the page and its image cannot be changed' USING ERRCODE = 'check_violation', HINT = 'page_locked';
  END IF;
  IF OLD.status = 'checked' THEN
    RAISE EXCEPTION 'a checked page stays as it is' USING ERRCODE = 'check_violation', HINT = 'page_locked';
  END IF;
  IF OLD.read_at IS NOT NULL AND (NEW.read_at IS DISTINCT FROM OLD.read_at OR NEW.read_text IS DISTINCT FROM OLD.read_text
       OR NEW.read_engine IS DISTINCT FROM OLD.read_engine OR NEW.read_confidence IS DISTINCT FROM OLD.read_confidence
       OR NEW.read_error IS DISTINCT FROM OLD.read_error) THEN
    RAISE EXCEPTION 'what the reader found is kept as it was' USING ERRCODE = 'check_violation';
  END IF;
  IF NEW.status = OLD.status THEN
    RAISE EXCEPTION 'nothing on the page changes without a step' USING ERRCODE = 'check_violation';
  END IF;
  IF OLD.status = 'queued' AND NEW.status = 'read' THEN
    IF NEW.read_engine IS NULL THEN
      RAISE EXCEPTION 'record which reader read the page' USING ERRCODE = 'check_violation';
    END IF;
    NEW.read_at := clock_timestamp();
  ELSIF OLD.status = 'read' AND NEW.status = 'transcribed' THEN
    IF NEW.transcribed_by IS DISTINCT FROM core.current_user_id() THEN
      RAISE EXCEPTION 'the page is handed over by the signed-in transcriber' USING ERRCODE = 'insufficient_privilege';
    END IF;
    NEW.transcribed_at := clock_timestamp();
    NEW.returned_reason := NULL;
  ELSIF OLD.status = 'transcribed' AND NEW.status = 'read' THEN
    IF length(btrim(coalesce(NEW.returned_reason, ''))) < 3 THEN
      RAISE EXCEPTION 'say what is missing or wrong when returning a page' USING ERRCODE = 'check_violation';
    END IF;
    IF core.current_user_id() IS NULL OR core.current_user_id() = OLD.transcribed_by THEN
      RAISE EXCEPTION 'a page is returned by the person checking it' USING ERRCODE = 'check_violation',
        HINT = 'segregation_of_duties';
    END IF;
  ELSIF OLD.status = 'transcribed' AND NEW.status = 'checked' THEN
    IF NEW.checked_by IS DISTINCT FROM core.current_user_id() OR NEW.checked_by = OLD.transcribed_by THEN
      RAISE EXCEPTION 'a page is checked by someone other than its transcriber' USING ERRCODE = 'check_violation',
        HINT = 'segregation_of_duties';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM core.e_signature s WHERE s.id = NEW.signature_id AND s.meaning = 'verified'
                     AND s.signer_user_id = NEW.checked_by AND s.record_table = 'logbook.paper_page'
                     AND s.record_id = NEW.id::text) THEN
      RAISE EXCEPTION 'checking a page needs the checker''s signature' USING ERRCODE = 'check_violation';
    END IF;
    IF EXISTS (SELECT 1 FROM logbook.entry e WHERE e.paper_page_id = NEW.id AND e.status = 'awaiting_verification') THEN
      RAISE EXCEPTION 'every entry of the page is verified before the page is checked' USING ERRCODE = 'check_violation';
    END IF;
    NEW.checked_at := clock_timestamp();
  ELSE
    RAISE EXCEPTION 'a page cannot go from % to %', OLD.status, NEW.status USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END
$$;
CREATE TRIGGER paper_page_guard BEFORE INSERT OR UPDATE ON logbook.paper_page
  FOR EACH ROW EXECUTE FUNCTION logbook.paper_page_guard();

-- Lines are written once, by the reader, while the page is queued.
CREATE FUNCTION logbook.paper_line_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'UPDATE' THEN
    RAISE EXCEPTION 'what the reader proposed is kept as it was' USING ERRCODE = 'check_violation';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM logbook.paper_page p WHERE p.id = NEW.page_id AND p.status = 'queued') THEN
    RAISE EXCEPTION 'lines are proposed only while the page is being read' USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END
$$;
CREATE TRIGGER paper_line_guard BEFORE INSERT OR UPDATE ON logbook.paper_line
  FOR EACH ROW EXECUTE FUNCTION logbook.paper_line_guard();

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['logbook.paper_page', 'logbook.paper_line'] LOOP
    PERFORM core.enable_tenant_rls(t::regclass);
    EXECUTE format('CREATE TRIGGER audit_capture AFTER INSERT OR UPDATE ON %s '
                   'FOR EACH ROW EXECUTE FUNCTION audit.capture(%L, %L)', t, 'reason', 'id');
    EXECUTE format('CREATE TRIGGER no_delete BEFORE DELETE ON %s FOR EACH ROW EXECUTE FUNCTION core.forbid_delete()', t);
  END LOOP;
END
$$;
CREATE TRIGGER touch BEFORE UPDATE ON logbook.paper_page FOR EACH ROW EXECUTE FUNCTION core.touch_row();

REVOKE ALL ON FUNCTION logbook.paper_entry_guard(), logbook.paper_page_guard(), logbook.paper_line_guard() FROM PUBLIC;
GRANT SELECT, INSERT, UPDATE ON logbook.paper_page, logbook.paper_line TO ardva_app;
