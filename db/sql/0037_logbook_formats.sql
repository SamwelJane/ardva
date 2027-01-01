-- 0037_logbook_formats.sql
-- Logbook pages as controlled formats: the printed layout and the format number of a template, the identity a book
-- was opened under, volumes, paper books with numbered print runs, the change from paper to electronic keeping, and
-- the check that a scanned page is a page of the approved format. Run as ardva_owner.

-- ---------------------------------------------------------------------------------------------
-- Templates: layout, instructions, governing procedure, format number
-- ---------------------------------------------------------------------------------------------
ALTER TABLE logbook.template
  ADD COLUMN layout jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(layout) = 'object'),
  ADD COLUMN instructions text NOT NULL DEFAULT '' CHECK (length(instructions) <= 8000),
  ADD COLUMN department_id uuid REFERENCES core.department (id),
  ADD COLUMN governing_document_id uuid REFERENCES docs.document (id),
  ADD COLUMN form_no text CHECK (form_no IS NULL OR form_no ~ '^[A-Za-z0-9][A-Za-z0-9.-]{0,19}$'),
  ADD COLUMN format_no text,
  ADD COLUMN governing_number text,
  ADD COLUMN governing_version integer,
  ADD COLUMN effective_at timestamptz,
  ADD COLUMN ended_at timestamptz,
  ADD COLUMN change_reason text,
  ADD COLUMN quality_change_id uuid REFERENCES quality.change_request (id),
  ADD COLUMN origin jsonb NOT NULL DEFAULT '{}'::jsonb;

CREATE OR REPLACE FUNCTION logbook.template_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE d record; pat text;
BEGIN
  IF OLD.status <> 'draft' AND (NEW.columns, NEW.name, NEW.verify_all, NEW.purpose, NEW.header, NEW.layout, NEW.instructions, NEW.department_id,
       NEW.governing_document_id, NEW.form_no, NEW.format_no, NEW.governing_number, NEW.governing_version, NEW.effective_at, NEW.change_reason, NEW.quality_change_id, NEW.origin)
     IS DISTINCT FROM (OLD.columns, OLD.name, OLD.verify_all, OLD.purpose, OLD.header, OLD.layout, OLD.instructions, OLD.department_id,
       OLD.governing_document_id, OLD.form_no, OLD.format_no, OLD.governing_number, OLD.governing_version, OLD.effective_at, OLD.change_reason, OLD.quality_change_id, OLD.origin) THEN
    RAISE EXCEPTION 'an approved template cannot be changed; make a new version' USING ERRCODE = 'check_violation', HINT = 'template_locked';
  END IF;
  IF OLD.status = 'retired' AND NEW.status <> 'retired' THEN
    RAISE EXCEPTION 'a retired template cannot come back' USING ERRCODE = 'check_violation';
  END IF;
  IF OLD.status = 'draft' AND NEW.status = 'effective' THEN
    NEW.effective_at := clock_timestamp();
    NEW.format_no := NULL;
    IF NEW.governing_document_id IS NOT NULL THEN
      SELECT x.number, (SELECT v.version_no FROM docs.document_version v WHERE v.document_id = x.id AND v.status = 'effective') AS version_no
        INTO d FROM docs.document x WHERE x.id = NEW.governing_document_id;
      PERFORM quality.need(d.version_no IS NOT NULL, 'the governing procedure is not effective yet; a format is approved under an effective procedure');
      PERFORM quality.need(NEW.form_no IS NOT NULL, 'give the format its form number under the governing procedure');
      pat := coalesce((core.config_now('qms_settings', 'qms')).content -> 'forms' ->> 'format_no', '{SOP}/F-{F}.{V}');
      NEW.governing_number := d.number;
      NEW.governing_version := d.version_no;
      NEW.format_no := replace(replace(replace(pat, '{SOP}', d.number), '{F}', NEW.form_no), '{V}', NEW.version_no::text);
      PERFORM quality.need(NOT EXISTS (SELECT 1 FROM logbook.template t WHERE t.format_no = NEW.format_no AND t.code <> NEW.code), format('the format number %s belongs to another logbook', NEW.format_no));
    END IF;
  ELSIF NEW.status = 'retired' AND OLD.status = 'effective' THEN
    NEW.ended_at := clock_timestamp();
  END IF;
  RETURN NEW;
END $$;

-- ---------------------------------------------------------------------------------------------
-- When a governing procedure gets a new version, each format under it is looked at; nothing changes by itself.
-- ---------------------------------------------------------------------------------------------
CREATE TABLE docs.format_review (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id    uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  kind         text NOT NULL CHECK (kind IN ('logbook', 'form')),
  subject      text NOT NULL,
  subject_name text NOT NULL,
  document_id  uuid NOT NULL REFERENCES docs.document (id),
  version_id   uuid NOT NULL REFERENCES docs.document_version (id),
  status       text NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'no_change', 'revise')),
  note         text,
  decided_by   uuid REFERENCES core.app_user (id),
  decided_at   timestamptz,
  created_at   timestamptz NOT NULL DEFAULT clock_timestamp(),
  updated_at   timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version  integer NOT NULL DEFAULT 1,
  UNIQUE (version_id, kind, subject)
);
CREATE FUNCTION docs.format_review_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  PERFORM quality.need((NEW.kind, NEW.subject, NEW.document_id, NEW.version_id) = (OLD.kind, OLD.subject, OLD.document_id, OLD.version_id) AND OLD.status = 'open',
    'the decision is recorded once', 'record_locked');
  PERFORM quality.need(NEW.status <> 'open' AND NEW.decided_by = core.current_user_id() AND quality.filled(NEW.note, 5), 'say what was compared and decided', 'reason_required');
  NEW.decided_at := clock_timestamp();
  RETURN NEW;
END $$;
CREATE TRIGGER format_review_guard BEFORE UPDATE ON docs.format_review FOR EACH ROW EXECUTE FUNCTION docs.format_review_guard();
CREATE FUNCTION docs.open_format_reviews() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, core, docs, logbook AS $$
BEGIN
  INSERT INTO docs.format_review (tenant_id, kind, subject, subject_name, document_id, version_id)
  SELECT NEW.tenant_id, 'logbook', t.id::text, t.name || coalesce(' (' || t.format_no || ')', ''), NEW.document_id, NEW.id
    FROM logbook.template t WHERE t.tenant_id = NEW.tenant_id AND t.governing_document_id = NEW.document_id AND t.status = 'effective' AND t.governing_version <> NEW.version_no
  UNION ALL
  SELECT NEW.tenant_id, 'form', v.subject, v.content ->> 'title', NEW.document_id, NEW.id
    FROM core.config_version v WHERE v.tenant_id = NEW.tenant_id AND v.kind = 'form' AND v.status = 'effective' AND v.content ->> 'document_id' = NEW.document_id::text
  ON CONFLICT DO NOTHING;
  RETURN NULL;
END $$;
CREATE TRIGGER open_format_reviews AFTER UPDATE OF status ON docs.document_version FOR EACH ROW
  WHEN (NEW.status = 'effective' AND OLD.status <> 'effective') EXECUTE FUNCTION docs.open_format_reviews();

-- ---------------------------------------------------------------------------------------------
-- Books
-- ---------------------------------------------------------------------------------------------
ALTER TABLE logbook.logbook
  ADD COLUMN site_id uuid REFERENCES core.site (id),
  ADD COLUMN asset_id uuid REFERENCES eng.asset (id),
  ADD COLUMN book_no integer NOT NULL DEFAULT 1 CHECK (book_no > 0),
  ADD COLUMN continues_id uuid REFERENCES logbook.logbook (id),
  -- both: electronic entries and scanned pages, as every book before this release.
  ADD COLUMN keeping text NOT NULL DEFAULT 'both' CHECK (keeping IN ('electronic', 'paper', 'both')),
  ADD COLUMN identity jsonb;
CREATE UNIQUE INDEX logbook_one_next_volume ON logbook.logbook (continues_id) WHERE continues_id IS NOT NULL;

CREATE OR REPLACE FUNCTION logbook.logbook_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE o logbook.logbook;
BEGIN
  IF TG_OP = 'INSERT' THEN
    IF NOT EXISTS (SELECT 1 FROM logbook.template t WHERE t.id = NEW.template_id AND t.status = 'effective') THEN
      RAISE EXCEPTION 'a logbook needs an approved template' USING ERRCODE = 'check_violation';
    END IF;
    NEW.book_no := 1;
    IF NEW.continues_id IS NOT NULL THEN
      SELECT * INTO o FROM logbook.logbook WHERE id = NEW.continues_id;
      PERFORM quality.need(o.status = 'closed', 'a new volume follows a closed one');
      PERFORM quality.need((SELECT a.code FROM logbook.template a WHERE a.id = o.template_id) = (SELECT b.code FROM logbook.template b WHERE b.id = NEW.template_id)
        AND NEW.department_id IS NOT DISTINCT FROM o.department_id, 'a volume keeps the template and department of the one before');
      NEW.book_no := o.book_no + 1;
    END IF;
    NEW.identity := core.identity_now(NEW.site_id, NEW.department_id);
    RETURN NEW;
  END IF;
  IF (NEW.template_id, NEW.header_values, NEW.identity, NEW.number, NEW.book_no, NEW.continues_id, NEW.site_id, NEW.asset_id) IS DISTINCT FROM
     (OLD.template_id, OLD.header_values, OLD.identity, OLD.number, OLD.book_no, OLD.continues_id, OLD.site_id, OLD.asset_id) THEN
    RAISE EXCEPTION 'a logbook keeps its template version and header' USING ERRCODE = 'check_violation';
  END IF;
  IF OLD.status = 'closed' AND NEW.status <> 'closed' THEN
    RAISE EXCEPTION 'a closed logbook cannot be reopened' USING ERRCODE = 'check_violation';
  END IF;
  IF NEW.keeping <> OLD.keeping THEN
    PERFORM quality.need(NEW.keeping = 'electronic' AND EXISTS (SELECT 1 FROM logbook.conversion c WHERE c.logbook_id = NEW.id AND c.status = 'approved'),
      'a book changes to electronic keeping through an approved conversion');
  END IF;
  RETURN NEW;
END $$;

-- An identity change while a book is open: pages from then on carry the new identity, earlier ones the old.
CREATE TABLE logbook.identity_period (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id    uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  logbook_id   uuid NOT NULL REFERENCES logbook.logbook (id),
  starts_at    timestamptz NOT NULL DEFAULT clock_timestamp(),
  config_version_id uuid NOT NULL REFERENCES core.config_version (id),
  identity     jsonb NOT NULL,
  UNIQUE (logbook_id, config_version_id)
);
CREATE FUNCTION logbook.start_identity_periods() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, core, logbook AS $$
BEGIN
  INSERT INTO logbook.identity_period (tenant_id, logbook_id, config_version_id, identity)
  SELECT NEW.tenant_id, l.id, NEW.id, core.identity_now(l.site_id, l.department_id)
    FROM logbook.logbook l LEFT JOIN core.department d ON d.id = l.department_id
   WHERE l.tenant_id = NEW.tenant_id AND l.status = 'open'
     AND (NEW.kind = 'company' OR (NEW.kind = 'department' AND d.id::text = NEW.subject) OR (NEW.kind = 'site' AND coalesce(l.site_id, d.site_id)::text = NEW.subject))
  ON CONFLICT DO NOTHING;
  RETURN NULL;
END $$;
-- Deferred to the end of the transaction, when core.config_activate has written the live values too.
CREATE CONSTRAINT TRIGGER start_identity_periods AFTER INSERT ON core.config_version DEFERRABLE INITIALLY DEFERRED FOR EACH ROW
  WHEN (NEW.kind IN ('company', 'site', 'department')) EXECUTE FUNCTION logbook.start_identity_periods();

-- Blank pages printed for a paper book: each page number is printed once, so a page cannot be swapped unnoticed.
CREATE TABLE logbook.print_run (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id    uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  logbook_id   uuid NOT NULL REFERENCES logbook.logbook (id),
  first_page   integer NOT NULL CHECK (first_page > 0),
  last_page    integer NOT NULL,
  replaces     text,  -- why a page already printed is printed again
  printed_by   uuid NOT NULL DEFAULT core.current_user_id() REFERENCES core.app_user (id),
  printed_at   timestamptz NOT NULL DEFAULT clock_timestamp(),
  CHECK (last_page BETWEEN first_page AND first_page + 199)
);
CREATE FUNCTION logbook.print_run_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE l logbook.logbook;
BEGIN
  SELECT * INTO l FROM logbook.logbook WHERE id = NEW.logbook_id FOR UPDATE;
  PERFORM quality.need(l.status = 'open' AND l.keeping <> 'electronic', 'blank pages are printed for an open book kept on paper');
  PERFORM quality.need(NEW.printed_by = core.current_user_id(), 'pages are printed in the signed-in person''s name');
  IF EXISTS (SELECT 1 FROM logbook.print_run r WHERE r.logbook_id = NEW.logbook_id AND int4range(r.first_page, r.last_page, '[]') && int4range(NEW.first_page, NEW.last_page, '[]')) THEN
    PERFORM quality.need(quality.filled(NEW.replaces, 5), 'some of these pages were printed before: say why they are printed again', 'reason_required');
  ELSE
    PERFORM quality.need(NEW.first_page = 1 + coalesce((SELECT max(r.last_page) FROM logbook.print_run r WHERE r.logbook_id = NEW.logbook_id), 0),
      'page numbers follow the pages already printed');
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER print_run_guard BEFORE INSERT ON logbook.print_run FOR EACH ROW EXECUTE FUNCTION logbook.print_run_guard();

-- ---------------------------------------------------------------------------------------------
-- From paper to electronic keeping
-- ---------------------------------------------------------------------------------------------
CREATE TABLE logbook.conversion (
  id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id        uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  logbook_id       uuid NOT NULL REFERENCES logbook.logbook (id),
  paper_book_ref   text NOT NULL DEFAULT '' CHECK (length(paper_book_ref) <= 60),
  last_paper_page  integer NOT NULL CHECK (last_paper_page >= 0),
  last_paper_on    date NOT NULL,
  first_electronic_page integer NOT NULL,
  reason           text NOT NULL CHECK (length(btrim(reason)) >= 5),
  evidence         text NOT NULL CHECK (length(btrim(evidence)) >= 5),  -- how the electronic page was compared with the paper one
  status           text NOT NULL DEFAULT 'proposed' CHECK (status IN ('proposed', 'approved', 'rejected')),
  proposed_by      uuid NOT NULL DEFAULT core.current_user_id() REFERENCES core.app_user (id),
  proposed_at      timestamptz NOT NULL DEFAULT clock_timestamp(),
  decided_by       uuid REFERENCES core.app_user (id),
  decided_at       timestamptz,
  decision_note    text,
  signature_id     uuid,
  updated_at       timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version      integer NOT NULL DEFAULT 1,
  CHECK (first_electronic_page = last_paper_page + 1)
);
CREATE UNIQUE INDEX conversion_one ON logbook.conversion (logbook_id) WHERE status <> 'rejected';
CREATE FUNCTION logbook.conversion_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE me uuid := core.current_user_id(); n integer; l logbook.logbook;
BEGIN
  SELECT * INTO l FROM logbook.logbook WHERE id = NEW.logbook_id;
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(l.status = 'open' AND l.keeping <> 'electronic', 'an open book kept on paper is converted');
    PERFORM quality.need(NEW.proposed_by = me AND NEW.status = 'proposed', 'a conversion is proposed by the signed-in person');
    PERFORM quality.need(NEW.last_paper_on <= current_date, 'the last paper entry is not in the future');
    RETURN NEW;
  END IF;
  PERFORM quality.need((to_jsonb(NEW) - ARRAY['status', 'decided_by', 'decided_at', 'decision_note', 'signature_id', 'updated_at', 'row_version'])
    = (to_jsonb(OLD) - ARRAY['status', 'decided_by', 'decided_at', 'decision_note', 'signature_id', 'updated_at', 'row_version']) AND OLD.status = 'proposed',
    'a conversion is not edited; reject it and propose again', 'record_locked');
  PERFORM quality.need(NEW.decided_by = me AND me <> OLD.proposed_by, 'quality assurance, not the proposer, decides a conversion', 'segregation_of_duties');
  PERFORM quality.need(quality.signed(NEW.signature_id, CASE NEW.status WHEN 'approved' THEN 'approved' ELSE 'rejected' END, 'logbook.conversion', NEW.id), 'the decision needs an electronic signature');
  IF NEW.status = 'approved' THEN
    SELECT count(*) INTO n FROM logbook.paper_page p WHERE p.logbook_id = NEW.logbook_id AND p.status NOT IN ('checked', 'rejected');
    PERFORM quality.need(n = 0, format('%s scanned pages of this book are not checked yet', n));
    PERFORM quality.need(NOT EXISTS (SELECT 1 FROM logbook.paper_page p WHERE p.logbook_id = NEW.logbook_id AND p.book_ref = NEW.paper_book_ref AND p.page_no > NEW.last_paper_page AND p.status <> 'rejected'),
      'a later paper page is already in the book; correct the last paper page');
  ELSE
    PERFORM quality.need(quality.filled(NEW.decision_note, 5), 'say why the conversion is rejected', 'reason_required');
  END IF;
  NEW.decided_at := clock_timestamp();
  RETURN NEW;
END $$;
CREATE TRIGGER conversion_guard BEFORE INSERT OR UPDATE ON logbook.conversion FOR EACH ROW EXECUTE FUNCTION logbook.conversion_guard();
CREATE FUNCTION logbook.conversion_done() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  UPDATE logbook.logbook SET keeping = 'electronic' WHERE id = NEW.logbook_id;
  RETURN NULL;
END $$;
CREATE TRIGGER conversion_done AFTER UPDATE OF status ON logbook.conversion FOR EACH ROW WHEN (NEW.status = 'approved' AND OLD.status = 'proposed') EXECUTE FUNCTION logbook.conversion_done();

-- One place to write at a time: no electronic entry in a paper book, no new paper page after the last one.
CREATE FUNCTION logbook.keeping_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE k text; c logbook.conversion;
BEGIN
  SELECT l.keeping INTO k FROM logbook.logbook l WHERE l.id = NEW.logbook_id;
  SELECT * INTO c FROM logbook.conversion x WHERE x.logbook_id = NEW.logbook_id AND x.status <> 'rejected';
  IF TG_TABLE_NAME = 'entry' THEN
    IF NEW.source = 'electronic' THEN
      PERFORM quality.need(k <> 'paper', 'this book is kept on paper; entries are typed from its scanned pages until the conversion is approved', 'kept_on_paper');
    ELSIF NEW.corrects_id IS NULL AND c.status = 'approved' THEN
      PERFORM quality.need(coalesce(NEW.written_on, c.last_paper_on) <= c.last_paper_on, 'this line is dated after the last paper entry of the book', 'after_conversion');
    END IF;
  ELSE
    PERFORM quality.need(k <> 'electronic' OR (c.status = 'approved' AND NEW.book_ref = c.paper_book_ref AND NEW.page_no <= c.last_paper_page), 'this book is kept electronically; no paper page follows', 'after_conversion');
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER keeping_guard BEFORE INSERT ON logbook.entry FOR EACH ROW EXECUTE FUNCTION logbook.keeping_guard();
CREATE TRIGGER keeping_guard BEFORE INSERT ON logbook.paper_page FOR EACH ROW EXECUTE FUNCTION logbook.keeping_guard();

-- ---------------------------------------------------------------------------------------------
-- Is the scanned page a page of the approved format?
-- ---------------------------------------------------------------------------------------------
ALTER TABLE logbook.paper_page DROP CONSTRAINT paper_page_status_check;
ALTER TABLE logbook.paper_page DROP CONSTRAINT paper_page_tenant_id_logbook_id_book_ref_page_no_key;
ALTER TABLE logbook.paper_page
  ADD CONSTRAINT paper_page_status_check CHECK (status IN ('queued', 'read', 'set_aside', 'rejected', 'transcribed', 'checked')),
  ADD COLUMN verdict text NOT NULL DEFAULT 'not_checked' CHECK (verdict IN ('not_checked', 'match', 'probable', 'mismatch', 'unreadable')),
  ADD COLUMN match_score numeric(5, 2) CHECK (match_score BETWEEN 0 AND 100),
  ADD COLUMN match_detail jsonb NOT NULL DEFAULT '{}'::jsonb,
  ADD COLUMN match_engine text,
  ADD COLUMN reviewed_by uuid REFERENCES core.app_user (id),
  ADD COLUMN reviewed_at timestamptz,
  ADD COLUMN review_note text,
  ADD COLUMN moved_to_id uuid REFERENCES logbook.paper_page (id);
CREATE UNIQUE INDEX paper_page_once ON logbook.paper_page (tenant_id, logbook_id, book_ref, page_no) WHERE status <> 'rejected';

CREATE FUNCTION logbook.page_verdict_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF (NEW.verdict, NEW.match_score, NEW.match_detail, NEW.match_engine) IS DISTINCT FROM (OLD.verdict, OLD.match_score, OLD.match_detail, OLD.match_engine) THEN
    PERFORM quality.need(OLD.status = 'queued', 'what the page check found is kept as it was', 'page_locked');
  END IF;
  IF OLD.status = 'queued' AND NEW.status = 'read' THEN
    PERFORM quality.need(NEW.verdict IN ('match', 'not_checked'), 'a page that is not clearly the approved format is set aside for a person to look at');
  END IF;
  IF (NEW.reviewed_by, NEW.review_note, NEW.moved_to_id) IS DISTINCT FROM (OLD.reviewed_by, OLD.review_note, OLD.moved_to_id) THEN
    PERFORM quality.need(OLD.status = 'set_aside' AND NEW.status IN ('read', 'rejected'), 'a review decides a page that was set aside', 'page_locked');
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER a_verdict_guard BEFORE UPDATE ON logbook.paper_page FOR EACH ROW EXECUTE FUNCTION logbook.page_verdict_guard();
-- The page's life as in 0013, with the two steps for a page that was set aside.
CREATE OR REPLACE FUNCTION logbook.paper_page_guard() RETURNS trigger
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
  IF OLD.status IN ('checked', 'rejected') THEN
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
  ELSIF OLD.status = 'queued' AND NEW.status = 'set_aside' THEN
    IF NEW.read_engine IS NULL OR NEW.verdict NOT IN ('probable', 'mismatch', 'unreadable') THEN
      RAISE EXCEPTION 'a page is set aside with the reason the check found' USING ERRCODE = 'check_violation';
    END IF;
    NEW.read_at := clock_timestamp();
  ELSIF OLD.status = 'set_aside' AND NEW.status IN ('read', 'rejected') THEN
    IF NEW.reviewed_by IS DISTINCT FROM core.current_user_id() OR NEW.reviewed_by IS NULL OR NEW.reviewed_by = OLD.uploaded_by THEN
      RAISE EXCEPTION 'a page that was set aside is decided by someone other than the person who uploaded it' USING ERRCODE = 'check_violation',
        HINT = 'segregation_of_duties';
    END IF;
    IF length(btrim(coalesce(NEW.review_note, ''))) < 5 THEN
      RAISE EXCEPTION 'say what was compared and why the page is accepted or rejected' USING ERRCODE = 'check_violation', HINT = 'reason_required';
    END IF;
    NEW.reviewed_at := clock_timestamp();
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

DO $$
DECLARE x text;
BEGIN
  FOREACH x IN ARRAY ARRAY['docs.format_review', 'logbook.identity_period', 'logbook.print_run', 'logbook.conversion'] LOOP
    PERFORM core.enable_tenant_rls(x::regclass);
    EXECUTE format('CREATE TRIGGER no_delete BEFORE DELETE ON %s FOR EACH ROW EXECUTE FUNCTION core.forbid_delete()', x);
    EXECUTE format('CREATE TRIGGER audit_capture AFTER INSERT OR UPDATE ON %s FOR EACH ROW EXECUTE FUNCTION audit.capture(''reason'', ''id'')', x);
    EXECUTE format('GRANT SELECT ON %s TO ardva_app', x);
    IF x NOT LIKE 'docs.%' THEN EXECUTE format('GRANT SELECT ON %s TO ardva_reporting', x); END IF;  -- the reporting store reads no document
  END LOOP;
END $$;
CREATE TRIGGER touch BEFORE UPDATE ON docs.format_review FOR EACH ROW EXECUTE FUNCTION core.touch_row();
CREATE TRIGGER touch BEFORE UPDATE ON logbook.conversion FOR EACH ROW EXECUTE FUNCTION core.touch_row();
GRANT UPDATE ON docs.format_review TO ardva_app;
GRANT INSERT ON logbook.print_run TO ardva_app;
GRANT INSERT, UPDATE ON logbook.conversion TO ardva_app;
REVOKE ALL ON FUNCTION docs.open_format_reviews(), logbook.start_identity_periods() FROM PUBLIC;

INSERT INTO platform.permission (code, module_code, description) VALUES
  ('logbook.convert', 'documents', 'Decide pages set aside by the format check, and the change of a book from paper to electronic keeping (quality assurance)');
UPDATE platform.role_template SET permissions = permissions || ARRAY['logbook.convert'] WHERE code IN ('doc_qa_release', 'logbook_approver');
