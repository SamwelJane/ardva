-- 0041_sop_experience.sql
-- SOP coverage as signed decisions, the regulations behind the SOP library as a list of their own, and the assessment of
-- what a change of a regulation means for the company's SOPs.
--   * platform.regulation, platform.sop_citation: made from the free text "basis" of the library, kept by Ardva. The edition
--     in force is not claimed here: each company checks a reference against its source and records what it found.
--   * docs.sop_decision replaces the editable fields "applies" and "document that answers it" of docs.sop_requirement. A
--     decision is signed, and never edited or deleted: it is ended with a signed reason, and a new one is made.
--   * docs.regulation_check, docs.regulation_impact, docs.regulation_impact_item: company records.
--   * docs.document_event: quality events (deviation, CAPA, change) that concern a document. The event stays in the eQMS.
-- Run as ardva_owner, after 0038.

-- ---------------------------------------------------------------------------------------------
-- The regulations of the library
-- ---------------------------------------------------------------------------------------------
CREATE TABLE platform.regulation (
  code         text PRIMARY KEY CHECK (code ~ '^[A-Z0-9][A-Z0-9.-]{1,39}$'),
  title        text NOT NULL,
  authority    text NOT NULL,
  reference_no text NOT NULL,
  -- body: the library names only the authority, not a document; company: the company's own rule
  kind         text NOT NULL CHECK (kind IN ('guideline', 'law', 'standard', 'body', 'company')),
  issuer_url   text CHECK (issuer_url ~ '^https://'),
  sort         smallint NOT NULL UNIQUE
);
INSERT INTO platform.regulation (sort, code, title, authority, reference_no, kind, issuer_url)
SELECT row_number() OVER (), v.code, v.title, v.authority, v.reference_no, v.kind, u.url FROM (VALUES
  ('EU-GMP-1', 'Pharmaceutical quality system', 'European Commission', 'EudraLex Volume 4, Part I, Chapter 1', 'guideline', 'eu'),
  ('EU-GMP-2', 'Personnel', 'European Commission', 'EudraLex Volume 4, Part I, Chapter 2', 'guideline', 'eu'),
  ('EU-GMP-3', 'Premises and equipment', 'European Commission', 'EudraLex Volume 4, Part I, Chapter 3', 'guideline', 'eu'),
  ('EU-GMP-4', 'Documentation', 'European Commission', 'EudraLex Volume 4, Part I, Chapter 4', 'guideline', 'eu'),
  ('EU-GMP-5', 'Production', 'European Commission', 'EudraLex Volume 4, Part I, Chapter 5', 'guideline', 'eu'),
  ('EU-GMP-6', 'Quality control', 'European Commission', 'EudraLex Volume 4, Part I, Chapter 6', 'guideline', 'eu'),
  ('EU-GMP-7', 'Outsourced activities', 'European Commission', 'EudraLex Volume 4, Part I, Chapter 7', 'guideline', 'eu'),
  ('EU-GMP-8', 'Complaints, quality defects and product recalls', 'European Commission', 'EudraLex Volume 4, Part I, Chapter 8', 'guideline', 'eu'),
  ('EU-GMP-9', 'Self inspection', 'European Commission', 'EudraLex Volume 4, Part I, Chapter 9', 'guideline', 'eu'),
  ('EU-GMP-A1', 'Manufacture of sterile medicinal products', 'European Commission', 'EudraLex Volume 4, Annex 1', 'guideline', 'eu'),
  ('EU-GMP-A8', 'Sampling of starting and packaging materials', 'European Commission', 'EudraLex Volume 4, Annex 8', 'guideline', 'eu'),
  ('EU-GMP-A11', 'Computerised systems', 'European Commission', 'EudraLex Volume 4, Annex 11', 'guideline', 'eu'),
  ('EU-GMP-A15', 'Qualification and validation', 'European Commission', 'EudraLex Volume 4, Annex 15', 'guideline', 'eu'),
  ('EU-GMP-A16', 'Certification by a qualified person and batch release', 'European Commission', 'EudraLex Volume 4, Annex 16', 'guideline', 'eu'),
  ('EU-GMP-A19', 'Reference and retention samples', 'European Commission', 'EudraLex Volume 4, Annex 19', 'guideline', 'eu'),
  ('ICH-Q1A', 'Stability testing of new drug substances and products', 'ICH', 'ICH Q1A(R2)', 'guideline', 'ich'),
  ('ICH-Q1E', 'Evaluation of stability data', 'ICH', 'ICH Q1E', 'guideline', 'ich'),
  ('ICH-Q2', 'Validation of analytical procedures', 'ICH', 'ICH Q2(R2)', 'guideline', 'ich'),
  ('ICH-Q3D', 'Elemental impurities', 'ICH', 'ICH Q3D', 'guideline', 'ich'),
  ('ICH-Q7', 'Good manufacturing practice for active pharmaceutical ingredients', 'ICH', 'ICH Q7', 'guideline', 'ich'),
  ('ICH-Q9', 'Quality risk management', 'ICH', 'ICH Q9(R1)', 'guideline', 'ich'),
  ('ICH-Q10', 'Pharmaceutical quality system', 'ICH', 'ICH Q10', 'guideline', 'ich'),
  ('ICH-Q14', 'Analytical procedure development', 'ICH', 'ICH Q14', 'guideline', 'ich'),
  ('ICH-M4', 'The common technical document', 'ICH', 'ICH M4', 'guideline', 'ich'),
  ('WHO-GDP', 'Good distribution practice (WHO)', 'World Health Organization', 'WHO GDP', 'guideline', 'who'),
  ('WHO-TRS961-A7', 'WHO Technical Report Series 961, Annex 7', 'World Health Organization', 'WHO TRS 961, Annex 7', 'guideline', 'who'),
  ('WHO-TRS961-A9', 'WHO Technical Report Series 961, Annex 9', 'World Health Organization', 'WHO TRS 961, Annex 9', 'guideline', 'who'),
  ('WHO-TRS992', 'WHO Technical Report Series 992', 'World Health Organization', 'WHO TRS 992', 'guideline', 'who'),
  ('WHO-TRS992-A4', 'WHO Technical Report Series 992, Annex 4', 'World Health Organization', 'WHO TRS 992, Annex 4', 'guideline', 'who'),
  ('PICS-PI041', 'Good practices for data management and integrity', 'PIC/S', 'PIC/S PI 041', 'guideline', 'pics'),
  ('FDA-PART11', 'Electronic records; electronic signatures', 'US Food and Drug Administration', '21 CFR Part 11', 'law', 'fda'),
  ('FDA-OOS', 'Investigating out-of-specification test results', 'US Food and Drug Administration', 'FDA OOS guidance', 'guideline', 'fda'),
  ('MHRA-DI', 'GxP data integrity guidance', 'MHRA', 'MHRA GxP data integrity guidance', 'guideline', 'mhra'),
  ('GAMP5', 'Risk-based approach to compliant GxP computerised systems', 'ISPE', 'GAMP 5', 'guideline', 'ispe'),
  ('USP-1058', 'Analytical instrument qualification', 'United States Pharmacopeia', 'USP general chapter 1058', 'standard', 'usp'),
  ('ISO-14644-3', 'Cleanrooms: test methods', 'ISO', 'ISO 14644-3', 'standard', 'iso'),
  ('ISO-8573-1', 'Compressed air: contaminants and purity classes', 'ISO', 'ISO 8573-1', 'standard', 'iso'),
  ('ISO-2859-1', 'Sampling procedures for inspection by attributes', 'ISO', 'ISO 2859-1', 'standard', 'iso'),
  ('KE-DPA-2019', 'Data Protection Act', 'Republic of Kenya', 'Data Protection Act, 2019', 'law', 'ke'),
  ('KE-OSHA-2007', 'Occupational Safety and Health Act', 'Republic of Kenya', 'OSHA 2007 (Kenya)', 'law', 'ke'),
  ('KE-FIRE-2007', 'Fire Risk Reduction Rules', 'Republic of Kenya', 'Fire Risk Reduction Rules, 2007', 'law', 'ke'),
  ('KE-EMCA-1999', 'Environmental Management and Co-ordination Act', 'Republic of Kenya', 'EMCA 1999', 'law', 'ke'),
  ('KE-NARCOTICS', 'Narcotic Drugs and Psychotropic Substances (Control) Act', 'Republic of Kenya', 'Narcotic Drugs and Psychotropic Substances (Control) Act', 'law', 'ke'),
  ('PPB-GUIDE', 'Guidelines of the Pharmacy and Poisons Board', 'Pharmacy and Poisons Board, Kenya', 'PPB guidelines', 'body', 'ppb'),
  ('PPB', 'Pharmacy and Poisons Board', 'Pharmacy and Poisons Board, Kenya', 'PPB', 'body', 'ppb'),
  ('WHO', 'World Health Organization', 'World Health Organization', 'WHO', 'body', 'who'),
  ('PICS', 'Pharmaceutical Inspection Co-operation Scheme', 'PIC/S', 'PIC/S', 'body', 'pics'),
  ('EMA', 'European Medicines Agency', 'European Medicines Agency', 'EMA', 'body', 'ema'),
  ('FDA', 'US Food and Drug Administration', 'US Food and Drug Administration', 'FDA', 'body', 'fda'),
  ('MHRA', 'Medicines and Healthcare products Regulatory Agency', 'MHRA', 'MHRA', 'body', 'mhra'),
  ('ISPE', 'International Society for Pharmaceutical Engineering', 'ISPE', 'ISPE', 'body', 'ispe'),
  ('NEMA', 'National Environment Management Authority', 'Republic of Kenya', 'NEMA', 'body', NULL),
  ('PHARMACOPOEIA', 'The pharmacopoeia the product is registered to', 'Pharmacopoeia', 'Pharmacopoeia', 'body', NULL),
  ('COMPANY-POLICY', 'Company policy', 'Your company', 'Company policy', 'company', NULL),
  ('COMPANY-SAFETY', 'Company safety policy', 'Your company', 'Company safety policy', 'company', NULL)
) AS v (code, title, authority, reference_no, kind, issuer)
-- The issuer's own website: where a person starts looking, not proof of an edition.
LEFT JOIN (VALUES ('eu', 'https://health.ec.europa.eu/medicinal-products/eudralex/eudralex-volume-4_en'), ('ich', 'https://www.ich.org'), ('who', 'https://www.who.int'),
  ('pics', 'https://picscheme.org'), ('fda', 'https://www.fda.gov'), ('mhra', 'https://www.gov.uk/mhra'), ('ema', 'https://www.ema.europa.eu'), ('ispe', 'https://ispe.org'),
  ('usp', 'https://www.usp.org'), ('iso', 'https://www.iso.org'), ('ke', 'https://new.kenyalaw.org'), ('ppb', 'https://web.pharmacyboardkenya.org')) AS u (issuer, url) ON u.issuer = v.issuer;

-- The wording of the library, one line per word group, and what it cites: the reference and the part of it.
CREATE TEMP TABLE cite (words text, reference_code text, clause text);
INSERT INTO cite
SELECT 'EU GMP Ch ' || n, 'EU-GMP-' || n, '' FROM generate_series(1, 9) n
UNION ALL SELECT 'Annex ' || n, 'EU-GMP-A' || n, '' FROM unnest(ARRAY[1, 8, 11, 15, 16, 19]) n
UNION ALL SELECT 'Annex 1 §' || n, 'EU-GMP-A1', '§' || n FROM unnest(ARRAY[2, 4, 6, 7, 8, 9]) n
UNION ALL SELECT 'Annex 11 §' || n, 'EU-GMP-A11', '§' || n FROM unnest(ARRAY[9, 10, 11, 12, 14, 16]) n
UNION ALL SELECT 'Annex 15 §' || n, 'EU-GMP-A15', '§' || n FROM unnest(ARRAY[3, 10]) n
UNION ALL SELECT * FROM (VALUES
  ('Annex 1 §7, §8', 'EU-GMP-A1', '§7, §8'), ('Annex 11 §7, §17', 'EU-GMP-A11', '§7, §17'),
  ('EU GMP Ch 3, 5', 'EU-GMP-3', ''), ('EU GMP Ch 3, 5', 'EU-GMP-5', ''), ('EU GMP Ch 3, Ch 4', 'EU-GMP-3', ''), ('EU GMP Ch 3, Ch 4', 'EU-GMP-4', ''),
  ('EU GMP Ch 4, Ch 5', 'EU-GMP-4', ''), ('EU GMP Ch 4, Ch 5', 'EU-GMP-5', ''), ('EU GMP Ch 2, Ch 4', 'EU-GMP-2', ''), ('EU GMP Ch 2, Ch 4', 'EU-GMP-4', ''),
  ('ICH Q1A(R2), Q1E', 'ICH-Q1A', ''), ('ICH Q1A(R2), Q1E', 'ICH-Q1E', ''), ('ICH Q2(R2), Q14', 'ICH-Q2', ''), ('ICH Q2(R2), Q14', 'ICH-Q14', ''),
  ('ICH Q3D', 'ICH-Q3D', ''), ('ICH Q7', 'ICH-Q7', ''), ('ICH Q9(R1)', 'ICH-Q9', ''), ('ICH Q10', 'ICH-Q10', ''), ('ICH M4', 'ICH-M4', ''),
  ('WHO GDP', 'WHO-GDP', ''), ('WHO TRS 961 Annex 7', 'WHO-TRS961-A7', ''), ('WHO TRS 961 Annex 9', 'WHO-TRS961-A9', ''), ('WHO TRS 992', 'WHO-TRS992', ''),
  ('WHO TRS 992 Annex 4', 'WHO-TRS992-A4', ''), ('PIC/S PI 041', 'PICS-PI041', ''), ('21 CFR Part 11', 'FDA-PART11', ''), ('FDA OOS guidance', 'FDA-OOS', ''),
  ('MHRA GxP data integrity guidance', 'MHRA-DI', ''), ('GAMP 5', 'GAMP5', ''), ('USP <1058>', 'USP-1058', ''), ('USP general chapter 1058', 'USP-1058', ''),
  ('ISO 14644-3', 'ISO-14644-3', ''), ('ISO 8573-1', 'ISO-8573-1', ''), ('ISO 2859-1', 'ISO-2859-1', ''), ('Kenya DPA 2019', 'KE-DPA-2019', ''),
  ('OSHA 2007 (Kenya)', 'KE-OSHA-2007', ''), ('OSHA 2007', 'KE-OSHA-2007', ''), ('Fire Risk Reduction Rules 2007 (Kenya)', 'KE-FIRE-2007', ''), ('EMCA 1999', 'KE-EMCA-1999', ''),
  ('Narcotic Drugs and Psychotropic Substances (Control) Act', 'KE-NARCOTICS', ''), ('PPB guidelines', 'PPB-GUIDE', ''), ('PPB', 'PPB', ''), ('PPB (to confirm)', 'PPB', 'to confirm'),
  ('WHO', 'WHO', ''), ('PIC/S', 'PICS', ''), ('EMA', 'EMA', ''), ('FDA', 'FDA', ''), ('MHRA', 'MHRA', ''), ('ISPE', 'ISPE', ''), ('NEMA', 'NEMA', ''),
  ('Pharmacopoeia', 'PHARMACOPOEIA', ''), ('Company policy', 'COMPANY-POLICY', ''), ('Company safety policy', 'COMPANY-SAFETY', '')) v;

CREATE TABLE platform.sop_citation (
  source         text NOT NULL CHECK (source IN ('topic', 'sop')),  -- a required topic (sop_requirement) or a department SOP (sop_title)
  source_code    text NOT NULL,
  reference_code text NOT NULL REFERENCES platform.regulation (code),
  clause         text NOT NULL DEFAULT '',
  PRIMARY KEY (source, source_code, reference_code, clause)
);
CREATE INDEX sop_citation_by_reference ON platform.sop_citation (reference_code);
DO $$
DECLARE missing text;
BEGIN
  CREATE TEMP TABLE said ON COMMIT DROP AS
    SELECT 'topic' AS source, r.code, btrim(w) AS words FROM platform.sop_requirement r, unnest(string_to_array(r.basis, ';')) w
    UNION ALL SELECT 'sop', t.code, btrim(w) FROM platform.sop_title t, unnest(string_to_array(t.basis, ';')) w;
  SELECT string_agg(DISTINCT s.words, ' | ') INTO missing FROM said s WHERE s.words <> '' AND NOT EXISTS (SELECT 1 FROM cite c WHERE c.words = s.words);
  IF missing IS NOT NULL THEN
    RAISE EXCEPTION 'the library cites something the list of regulations does not know: %', missing;
  END IF;
  INSERT INTO platform.sop_citation (source, source_code, reference_code, clause)
    SELECT DISTINCT s.source, s.code, c.reference_code, c.clause FROM said s JOIN cite c ON c.words = s.words;
END $$;
DROP TABLE cite;

-- ---------------------------------------------------------------------------------------------
-- Coverage decisions
-- ---------------------------------------------------------------------------------------------
CREATE TABLE docs.sop_decision (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id      uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  requirement_id uuid NOT NULL REFERENCES docs.sop_requirement (id),
  kind           text NOT NULL CHECK (kind IN ('document', 'not_applicable')),
  document_id    uuid REFERENCES docs.document (id),
  reason         text NOT NULL CHECK (length(btrim(reason)) BETWEEN 5 AND 500),
  basis          text NOT NULL DEFAULT 'signed' CHECK (basis IN ('signed', 'carried_over')),  -- carried over: marked before decisions were signed
  decided_by     uuid REFERENCES core.app_user (id),
  decided_at     timestamptz NOT NULL DEFAULT clock_timestamp(),
  signature_id   uuid REFERENCES core.e_signature (id),
  status         text NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'ended')),
  end_reason     text,
  ended_by       uuid REFERENCES core.app_user (id),
  ended_at       timestamptz,
  end_signature  uuid REFERENCES core.e_signature (id),
  updated_at     timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version    integer NOT NULL DEFAULT 1,
  CHECK ((kind = 'document') = (document_id IS NOT NULL)),
  CHECK (basis = 'carried_over' OR (decided_by IS NOT NULL AND signature_id IS NOT NULL)),
  CHECK (status = 'open' OR (length(btrim(end_reason)) >= 5 AND ended_by IS NOT NULL AND ended_at IS NOT NULL AND end_signature IS NOT NULL))
);
CREATE UNIQUE INDEX sop_decision_one_open ON docs.sop_decision (requirement_id) WHERE status = 'open';
CREATE INDEX sop_decision_by_document ON docs.sop_decision (document_id) WHERE status = 'open';

-- ---------------------------------------------------------------------------------------------
-- What the company found when it checked a reference, and what a change means for its SOPs
-- ---------------------------------------------------------------------------------------------
CREATE TABLE docs.regulation_check (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id      uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  reference_code text NOT NULL REFERENCES platform.regulation (code),
  status         text NOT NULL CHECK (status IN ('in_force', 'revision_in_progress', 'newer_version', 'superseded')),
  version_label  text CHECK (length(btrim(version_label)) BETWEEN 1 AND 100),
  published_on   date,
  effective_on   date,
  source_url     text NOT NULL CHECK (source_url ~ '^https?://[^\s]+$' AND length(source_url) <= 500),
  note           text NOT NULL CHECK (length(btrim(note)) BETWEEN 5 AND 1000),
  checked_by     uuid NOT NULL REFERENCES core.app_user (id),
  checked_at     timestamptz NOT NULL DEFAULT clock_timestamp(),
  CHECK (status = 'revision_in_progress' OR version_label IS NOT NULL),
  CHECK (effective_on IS NULL OR published_on IS NULL OR effective_on >= published_on)
);
CREATE INDEX regulation_check_latest ON docs.regulation_check (tenant_id, reference_code, checked_at DESC);

CREATE TABLE docs.regulation_impact (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id      uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  number         text NOT NULL,
  reference_code text NOT NULL REFERENCES platform.regulation (code),
  check_id       uuid NOT NULL UNIQUE REFERENCES docs.regulation_check (id),
  old_version    text,
  new_version    text NOT NULL,
  status         text NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'closed')),
  opened_by      uuid NOT NULL REFERENCES core.app_user (id),
  opened_at      timestamptz NOT NULL DEFAULT clock_timestamp(),
  conclusion     text,
  closed_by      uuid REFERENCES core.app_user (id),
  closed_at      timestamptz,
  signature_id   uuid REFERENCES core.e_signature (id),
  updated_at     timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version    integer NOT NULL DEFAULT 1,
  UNIQUE (tenant_id, number)
);
CREATE TABLE docs.regulation_impact_item (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id      uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  impact_id      uuid NOT NULL REFERENCES docs.regulation_impact (id),
  requirement_id uuid NOT NULL REFERENCES docs.sop_requirement (id),
  document_id    uuid REFERENCES docs.document (id),       -- as it stood when the assessment was opened
  version_no     integer,
  department_id  uuid REFERENCES core.department (id),
  decision       text CHECK (decision IN ('no_change', 'revise')),
  rationale      text,
  decided_by     uuid REFERENCES core.app_user (id),
  decided_at     timestamptz,
  change_id      uuid REFERENCES quality.change_request (id),
  updated_at     timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version    integer NOT NULL DEFAULT 1,
  UNIQUE (impact_id, requirement_id),
  CHECK (decision IS NULL OR (length(btrim(rationale)) >= 5 AND decided_by IS NOT NULL AND decided_at IS NOT NULL)),
  CHECK (change_id IS NULL OR decision = 'revise')
);

-- A quality event that concerns a document. What happened, and where it stands, is read from the eQMS record.
CREATE TABLE docs.document_event (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id     uuid NOT NULL DEFAULT core.current_tenant() REFERENCES platform.tenant (id),
  document_id   uuid NOT NULL REFERENCES docs.document (id),
  deviation_id  uuid REFERENCES quality.deviation (id),
  capa_id       uuid REFERENCES quality.capa (id),
  change_id     uuid REFERENCES quality.change_request (id),
  note          text NOT NULL CHECK (length(btrim(note)) BETWEEN 5 AND 500),
  linked_by     uuid NOT NULL REFERENCES core.app_user (id),
  linked_at     timestamptz NOT NULL DEFAULT clock_timestamp(),
  active        boolean NOT NULL DEFAULT true,
  updated_at    timestamptz NOT NULL DEFAULT clock_timestamp(),
  row_version   integer NOT NULL DEFAULT 1,
  CHECK (num_nonnulls(deviation_id, capa_id, change_id) = 1)
);
CREATE UNIQUE INDEX document_event_once ON docs.document_event (document_id, coalesce(deviation_id, capa_id, change_id)) WHERE active;

-- ---------------------------------------------------------------------------------------------
-- Tenancy, audit trail, no deletion
-- ---------------------------------------------------------------------------------------------
DO $$
DECLARE x text;
BEGIN
  FOREACH x IN ARRAY ARRAY['docs.sop_decision', 'docs.regulation_check', 'docs.regulation_impact', 'docs.regulation_impact_item', 'docs.document_event'] LOOP
    PERFORM core.enable_tenant_rls(x::regclass);
    EXECUTE format('CREATE TRIGGER audit_capture AFTER INSERT OR UPDATE ON %s FOR EACH ROW EXECUTE FUNCTION audit.capture(''reason'', ''id'')', x);
    EXECUTE format('CREATE TRIGGER no_delete BEFORE DELETE ON %s FOR EACH ROW EXECUTE FUNCTION core.forbid_delete()', x);
    IF x <> 'docs.regulation_check' THEN
      EXECUTE format('CREATE TRIGGER touch BEFORE UPDATE ON %s FOR EACH ROW EXECUTE FUNCTION core.touch_row()', x);
      EXECUTE format('GRANT SELECT, INSERT, UPDATE ON %s TO ardva_app', x);
    ELSE
      EXECUTE format('GRANT SELECT, INSERT ON %s TO ardva_app', x);  -- a check is a record of one day: a later one is a new line
    END IF;
  END LOOP;
  FOREACH x IN ARRAY ARRAY['platform.regulation', 'platform.sop_citation'] LOOP
    EXECUTE format('GRANT SELECT ON %s TO ardva_app, ardva_platform, ardva_reporting', x);
  END LOOP;
END $$;

-- Lines marked as not applying before this file become decisions, shown as not signed. A document named on a line stays
-- there as the document written for it: whether it covers the procedure is a decision somebody signs.
DO $$
DECLARE t uuid;
BEGIN
  FOR t IN SELECT id FROM platform.tenant LOOP
    PERFORM set_config('app.tenant_id', t::text, true), set_config('app.actor', 'System (migration 0041)', true), set_config('app.reason', 'Carried over from the coverage register', true);
    INSERT INTO docs.sop_decision (tenant_id, requirement_id, kind, reason, basis, decided_at)
      SELECT r.tenant_id, r.id, 'not_applicable', r.not_applicable_reason, 'carried_over', r.updated_at FROM docs.sop_requirement r WHERE r.tenant_id = t AND NOT r.applicable;
  END LOOP;
  PERFORM set_config('app.tenant_id', '', true), set_config('app.actor', '', true), set_config('app.reason', '', true);
END $$;
DROP VIEW docs.sop_coverage;
ALTER TABLE docs.sop_requirement DROP COLUMN applicable, DROP COLUMN not_applicable_reason,
  ADD COLUMN reference_codes text[] NOT NULL DEFAULT '{}';  -- the regulations behind a procedure the company added itself

-- ---------------------------------------------------------------------------------------------
-- Rules
-- ---------------------------------------------------------------------------------------------
CREATE FUNCTION docs.may_decide_coverage() RETURNS boolean LANGUAGE sql STABLE AS $$
  SELECT EXISTS (SELECT 1 FROM core.user_permissions(core.current_user_id()) x WHERE x.permission = 'docs.manage' AND x.department_id IS NULL)
$$;

CREATE FUNCTION docs.sop_decision_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  PERFORM quality.need(docs.may_decide_coverage(), 'decisions on SOP coverage are made by those who keep the register');
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.basis = 'signed' AND NEW.status = 'open' AND NEW.decided_by = core.current_user_id()
      AND quality.signed(NEW.signature_id, 'approved', 'docs.sop_decision', NEW.id), 'a coverage decision is signed by the person who makes it');
    PERFORM quality.need(EXISTS (SELECT 1 FROM docs.sop_requirement r WHERE r.id = NEW.requirement_id), 'the line of the register was not found');
    IF NEW.document_id IS NOT NULL THEN
      PERFORM quality.need((SELECT d.status <> 'retired' FROM docs.document d WHERE d.id = NEW.document_id), 'a retired document cannot cover a required SOP');
    END IF;
    RETURN NEW;
  END IF;
  PERFORM quality.need(OLD.status = 'open', 'an ended decision does not change', 'record_locked');
  PERFORM quality.need((to_jsonb(NEW) - '{status,end_reason,ended_by,ended_at,end_signature,updated_at,row_version}'::text[])
    = (to_jsonb(OLD) - '{status,end_reason,ended_by,ended_at,end_signature,updated_at,row_version}'::text[]) AND NEW.status = 'ended',
    'a decision is not edited: end it with a reason and make a new one', 'record_locked');
  PERFORM quality.need(quality.filled(NEW.end_reason, 5), 'say why the decision ends', 'reason_required');
  PERFORM quality.need(quality.signed(NEW.end_signature, 'approved', 'docs.sop_decision', NEW.id) AND NEW.end_signature IS DISTINCT FROM OLD.signature_id, 'ending a decision is signed');
  NEW.ended_by := core.current_user_id();
  NEW.ended_at := clock_timestamp();
  RETURN NEW;
END $$;
CREATE TRIGGER sop_decision_guard BEFORE INSERT OR UPDATE ON docs.sop_decision FOR EACH ROW EXECUTE FUNCTION docs.sop_decision_guard();

CREATE FUNCTION docs.sop_requirement_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  PERFORM quality.need(NOT EXISTS (SELECT 1 FROM unnest(NEW.reference_codes) c WHERE NOT EXISTS (SELECT 1 FROM platform.regulation g WHERE g.code = c)), 'choose references from the list');
  PERFORM quality.need(NEW.catalogue_code IS NULL OR NEW.reference_codes = '{}', 'the references of a library SOP come from the library');
  IF TG_OP = 'UPDATE' THEN
    PERFORM quality.need((NEW.code, NEW.catalogue_code, NEW.basis, NEW.area) IS NOT DISTINCT FROM (OLD.code, OLD.catalogue_code, OLD.basis, OLD.area), 'the line keeps its code and its basis', 'record_locked');
    -- The document written for a line is named once, when its draft is made. Coverage is a decision, not this field.
    PERFORM quality.need(NEW.document_id IS NOT DISTINCT FROM OLD.document_id OR OLD.document_id IS NULL
      OR (SELECT d.status = 'retired' FROM docs.document d WHERE d.id = OLD.document_id), 'this line already has a document being written', 'record_locked');
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER sop_requirement_guard BEFORE INSERT OR UPDATE ON docs.sop_requirement FOR EACH ROW EXECUTE FUNCTION docs.sop_requirement_guard();

CREATE FUNCTION docs.regulation_check_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  PERFORM quality.need(docs.may_decide_coverage(), 'references are checked by those who keep the register');
  PERFORM quality.need(NEW.checked_by = core.current_user_id(), 'a check is recorded in your own name');
  PERFORM quality.need((SELECT kind NOT IN ('body', 'company') FROM platform.regulation WHERE code = NEW.reference_code), 'this line names an authority or a company rule, not a document with versions');
  RETURN NEW;
END $$;
CREATE TRIGGER regulation_check_guard BEFORE INSERT ON docs.regulation_check FOR EACH ROW EXECUTE FUNCTION docs.regulation_check_guard();

CREATE FUNCTION docs.regulation_impact_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  PERFORM quality.need(docs.may_decide_coverage(), 'impact assessments are made by those who keep the register');
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.status = 'open' AND NEW.opened_by = core.current_user_id(), 'an assessment is opened in your own name');
    RETURN NEW;
  END IF;
  PERFORM quality.need(OLD.status = 'open', 'a closed assessment does not change', 'record_locked');
  PERFORM quality.need((NEW.number, NEW.reference_code, NEW.check_id, NEW.old_version, NEW.new_version, NEW.opened_by, NEW.opened_at)
    IS NOT DISTINCT FROM (OLD.number, OLD.reference_code, OLD.check_id, OLD.old_version, OLD.new_version, OLD.opened_by, OLD.opened_at), 'what the assessment is about does not change', 'record_locked');
  IF NEW.status = 'closed' THEN
    PERFORM quality.need(NOT EXISTS (SELECT 1 FROM docs.regulation_impact_item i WHERE i.impact_id = NEW.id AND i.decision IS NULL), 'every SOP of the assessment needs a decision first');
    PERFORM quality.need(quality.filled(NEW.conclusion, 10), 'write the conclusion of the assessment', 'reason_required');
    PERFORM quality.need(quality.signed(NEW.signature_id, 'approved', 'docs.regulation_impact', NEW.id), 'closing the assessment is signed');
    NEW.closed_by := core.current_user_id();
    NEW.closed_at := clock_timestamp();
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER regulation_impact_guard BEFORE INSERT OR UPDATE ON docs.regulation_impact FOR EACH ROW EXECUTE FUNCTION docs.regulation_impact_guard();

CREATE FUNCTION docs.regulation_item_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  PERFORM quality.need(docs.may_decide_coverage(), 'impact assessments are made by those who keep the register');
  PERFORM quality.need((SELECT status FROM docs.regulation_impact WHERE id = NEW.impact_id) = 'open', 'a closed assessment does not change', 'record_locked');
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.decision IS NULL AND NEW.change_id IS NULL, 'an SOP enters the assessment undecided');
    RETURN NEW;
  END IF;
  PERFORM quality.need((NEW.impact_id, NEW.requirement_id, NEW.document_id, NEW.version_no, NEW.department_id)
    IS NOT DISTINCT FROM (OLD.impact_id, OLD.requirement_id, OLD.document_id, OLD.version_no, OLD.department_id), 'the line is kept as it stood when the assessment was opened', 'record_locked');
  IF (NEW.decision, NEW.rationale) IS DISTINCT FROM (OLD.decision, OLD.rationale) THEN
    PERFORM quality.need(NEW.decision IS NOT NULL AND quality.filled(NEW.rationale, 5), 'say why', 'reason_required');
    PERFORM quality.need(OLD.change_id IS NULL OR NEW.decision = 'revise', 'a change request was already raised for this SOP');
    NEW.decided_by := core.current_user_id();
    NEW.decided_at := clock_timestamp();
  ELSE
    NEW.decided_by := OLD.decided_by;
    NEW.decided_at := OLD.decided_at;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER regulation_item_guard BEFORE INSERT OR UPDATE ON docs.regulation_impact_item FOR EACH ROW EXECUTE FUNCTION docs.regulation_item_guard();

CREATE FUNCTION docs.document_event_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM quality.need(NEW.linked_by = core.current_user_id() AND NEW.active, 'a link is made in your own name');
    RETURN NEW;
  END IF;
  PERFORM quality.need(OLD.active AND NOT NEW.active AND (NEW.document_id, NEW.deviation_id, NEW.capa_id, NEW.change_id, NEW.note, NEW.linked_by, NEW.linked_at)
    IS NOT DISTINCT FROM (OLD.document_id, OLD.deviation_id, OLD.capa_id, OLD.change_id, OLD.note, OLD.linked_by, OLD.linked_at), 'a link is not edited, only taken off', 'record_locked');
  RETURN NEW;
END $$;
CREATE TRIGGER document_event_guard BEFORE INSERT OR UPDATE ON docs.document_event FOR EACH ROW EXECUTE FUNCTION docs.document_event_guard();

-- ---------------------------------------------------------------------------------------------
-- Where each line stands. Nobody types it: it follows from the open decision and from the document.
--   state  the four states of the register: none, being_written, covered, not_applicable
--   stage  the detail: where the document is in its own life
-- Covered needs both: a signed decision that the document covers the SOP, and a version of it in use today. A released
-- version waiting for its effective date does not count.
-- ---------------------------------------------------------------------------------------------
CREATE VIEW docs.sop_coverage WITH (security_invoker = true) AS
SELECT x.*, CASE WHEN x.stage = 'not_applicable' THEN 'not_applicable' WHEN x.stage IN ('effective', 'under_revision') THEN 'covered'
                 WHEN x.stage IN ('required', 'not_created', 'obsolete') THEN 'none' ELSE 'being_written' END AS state
  FROM (
    SELECT r.id, r.tenant_id, r.code, r.title, r.area, r.basis, r.catalogue_code, r.site_id, r.department_id, r.shared_with, r.site_wide, r.owner_id, r.target_date,
           r.reference_codes, r.created_by, r.created_at, r.updated_at, r.row_version, t.requirement_code AS topic_code,
           w.id AS decision_id, w.kind AS decision_kind, w.basis AS decision_basis, w.reason AS decision_reason, w.decided_at, w.decided_by, w.row_version AS decision_row_version,
           d.id AS document_id, d.number AS document_number, d.title AS document_title, d.doc_type, d.status AS document_status, d.review_due,
           ev.edition AS effective_edition, ev.version_no AS effective_version, ev.effective_at, ov.id AS open_version_id, ov.status AS open_status, ov.version_no AS open_version, ov.effective_from AS planned_from,
           CASE WHEN w.kind = 'not_applicable' THEN 'not_applicable'
                WHEN d.id IS NULL THEN CASE WHEN r.owner_id IS NULL AND r.target_date IS NULL THEN 'required' ELSE 'not_created' END
                WHEN d.status = 'retired' THEN 'obsolete'
                WHEN ev.id IS NOT NULL THEN CASE WHEN w.id IS NULL THEN 'to_confirm' WHEN ov.id IS NULL THEN 'effective' ELSE 'under_revision' END
                WHEN ov.status = 'draft' THEN 'draft' WHEN ov.status = 'in_review' THEN 'under_review' WHEN ov.status = 'in_approval' THEN 'awaiting_approval'
                WHEN ov.status = 'approved' THEN 'approved' WHEN ov.status = 'released' THEN 'released' ELSE 'not_created' END AS stage
      FROM docs.sop_requirement r
      LEFT JOIN platform.sop_title t ON t.code = r.catalogue_code
      LEFT JOIN docs.sop_decision w ON w.requirement_id = r.id AND w.status = 'open'
      LEFT JOIN docs.document d ON d.id = CASE WHEN w.id IS NULL THEN r.document_id ELSE w.document_id END
      LEFT JOIN docs.document_version ev ON ev.document_id = d.id AND ev.status = 'effective'
      LEFT JOIN docs.document_version ov ON ov.document_id = d.id AND ov.status IN ('draft', 'in_review', 'in_approval', 'approved', 'released')) x;

-- Which regulation stands behind which line: from the library, or named by the company for a line of its own. A library
-- SOP stands for its required topic, so what the topic cites counts for it too.
CREATE VIEW docs.sop_reference WITH (security_invoker = true) AS
SELECT r.id AS requirement_id, r.tenant_id, c.reference_code, c.clause FROM docs.sop_requirement r JOIN platform.sop_citation c ON c.source = 'sop' AND c.source_code = r.catalogue_code
UNION SELECT r.id, r.tenant_id, c.reference_code, c.clause FROM docs.sop_requirement r JOIN platform.sop_title t ON t.code = r.catalogue_code
        JOIN platform.sop_citation c ON c.source = 'topic' AND c.source_code = t.requirement_code
UNION SELECT r.id, r.tenant_id, x, '' FROM docs.sop_requirement r, unnest(r.reference_codes) x;

GRANT SELECT ON docs.sop_coverage, docs.sop_reference TO ardva_app;
REVOKE ALL ON FUNCTION docs.may_decide_coverage(), docs.sop_decision_guard(), docs.sop_requirement_guard(), docs.regulation_check_guard(), docs.regulation_impact_guard(),
  docs.regulation_item_guard(), docs.document_event_guard() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION docs.may_decide_coverage() TO ardva_app;
