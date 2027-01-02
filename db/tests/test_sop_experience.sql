-- SOP coverage decisions, regulations and their impact: database rules (0041).
\set ON_ERROR_STOP 1
\pset tuples_only on
\pset format unaligned
\ir helpers.sql

SET ROLE ardva_platform;
INSERT INTO tst.var VALUES ('t2', core.provision_tenant('BETA', 'Demo Company Beta (test)', 'cloud', 'pharma', 'Africa/Nairobi', true, 'admin.beta', 'Beta Admin', 'b@beta.test', 'scrypt$x', 'Test Staff'));
INSERT INTO tst.var VALUES ('t', core.provision_tenant('ALPHA', 'Demo Company Alpha (test)', 'cloud', 'pharma', 'Africa/Nairobi', true, 'admin.alpha', 'Alpha Admin', 'a@alpha.test', 'scrypt$x', 'Test Staff'));
SELECT tst.raises('SELECT * FROM docs.sop_decision', 'permission denied', 'the platform console reads no coverage decision');
RESET ROLE;
SET ROLE ardva_app;
SELECT set_config('app.tenant_id', tst.v('t'), false);
INSERT INTO tst.var SELECT 'a', id::text FROM core.app_user WHERE username = 'admin.alpha';
SELECT set_config('app.user_id', tst.v('a'), false), set_config('app.reason', 'Test', false);
UPDATE core.tenant_module SET enabled = true WHERE module_code = 'documents';
SELECT core.add_module_roles('documents') WHERE to_regprocedure('core.add_module_roles(text)') IS NOT NULL;
INSERT INTO core.app_user (username, full_name, password_hash) VALUES ('qa.one', 'Qa One', 'scrypt$a'), ('ray.one', 'Ray One', 'scrypt$a');
INSERT INTO tst.var SELECT left(username, 1), id::text FROM core.app_user WHERE username IN ('qa.one', 'ray.one');
INSERT INTO core.role_assignment (user_id, role_id) SELECT tst.v('q')::uuid, id FROM core.role WHERE code = 'doc_qa_release';
INSERT INTO core.role_assignment (user_id, role_id) SELECT tst.v('r')::uuid, id FROM core.role WHERE code = 'doc_reader';
CREATE FUNCTION pg_temp.as_user(k text) RETURNS void LANGUAGE sql AS $$ SELECT set_config('app.user_id', tst.v(k), false) $$;
CREATE FUNCTION pg_temp.sig(tbl text, rec text, meaning text) RETURNS uuid LANGUAGE sql AS $$
  INSERT INTO core.e_signature (record_table, record_id, record_version, meaning, signer_user_id, signer_username, signer_name, content_sha256, auth_method)
  VALUES (tbl, rec, (SELECT count(*) + 1 FROM core.e_signature), meaning, core.current_user_id(), '', '', repeat('a', 64), 'password') RETURNING id $$;
SELECT pg_temp.as_user('q');

-- ---- the library
SELECT tst.ok((SELECT count(*) FROM platform.sop_requirement) = 163 AND (SELECT count(*) FROM platform.sop_title) = 269, 'the library has 163 topics and 269 SOPs');
SELECT tst.ok(NOT EXISTS (SELECT 1 FROM platform.sop_title t WHERE NOT EXISTS (SELECT 1 FROM platform.sop_citation c WHERE c.source = 'sop' AND c.source_code = t.code)), 'every SOP of the library cites something');
SELECT tst.raises($$UPDATE platform.regulation SET title = 'Mine'$$, 'permission denied', 'a company does not change the regulations of the library');
SELECT tst.raises($$INSERT INTO platform.sop_citation VALUES ('sop', 'PR-001', 'WHO', '')$$, 'permission denied', 'nor what an SOP cites');
SELECT tst.raises($$UPDATE platform.sop_title SET title = 'Mine'$$, 'permission denied', 'nor the library SOPs');

-- ---- decisions
INSERT INTO docs.document (number, title, group_code, doc_type, created_by) VALUES ('SOP-1', 'In use', 'sop_bmr', 'sop', core.current_user_id()), ('SOP-2', 'Retired', 'sop_bmr', 'sop', core.current_user_id());
UPDATE docs.document SET status = 'retired' WHERE number = 'SOP-2';
INSERT INTO tst.var SELECT number, id::text FROM docs.document;
INSERT INTO docs.sop_requirement (code, title, area, catalogue_code, created_by) VALUES ('PR-001', 'A production SOP', 'Production', 'PR-001', core.current_user_id()), ('CO-1', 'Our own SOP', 'Company additions', NULL, core.current_user_id());
INSERT INTO tst.var SELECT code, id::text FROM docs.sop_requirement;
INSERT INTO tst.var VALUES ('d1', gen_random_uuid()::text), ('d2', gen_random_uuid()::text), ('d3', gen_random_uuid()::text);
CREATE FUNCTION pg_temp.decide(k text, line text, doc text, s uuid) RETURNS void LANGUAGE sql AS $$
  INSERT INTO docs.sop_decision (id, requirement_id, kind, document_id, reason, decided_by, signature_id)
  VALUES (tst.v(k)::uuid, tst.v(line)::uuid, CASE WHEN doc IS NULL THEN 'not_applicable' ELSE 'document' END, tst.v(doc)::uuid, 'A good reason', core.current_user_id(), s) $$;
SELECT tst.raises($$SELECT pg_temp.decide('d1', 'PR-001', 'SOP-1', NULL)$$, 'signed by the person', 'no signature, no decision');
SELECT tst.raises($$SELECT pg_temp.decide('d1', 'PR-001', 'SOP-1', pg_temp.sig('docs.sop_decision', tst.v('d2'), 'approved'))$$, 'signed by the person', 'the signature of another record does not count');
SELECT tst.raises($$SELECT pg_temp.decide('d1', 'PR-001', 'SOP-2', pg_temp.sig('docs.sop_decision', tst.v('d1'), 'approved'))$$, 'retired document', 'a retired document covers nothing');
SELECT pg_temp.as_user('r');
SELECT tst.raises($$SELECT pg_temp.decide('d1', 'PR-001', 'SOP-1', pg_temp.sig('docs.sop_decision', tst.v('d1'), 'approved'))$$, 'keep the register', 'a reader decides nothing, even past the service');
SELECT pg_temp.as_user('q');
SELECT pg_temp.decide('d1', 'PR-001', 'SOP-1', pg_temp.sig('docs.sop_decision', tst.v('d1'), 'approved'));
SELECT tst.ok((SELECT state <> 'covered' FROM docs.sop_coverage WHERE code = 'PR-001'), 'a decision on a document without a version in use covers nothing yet');
SELECT tst.raises($$SELECT pg_temp.decide('d2', 'PR-001', NULL, pg_temp.sig('docs.sop_decision', tst.v('d2'), 'approved'))$$, 'sop_decision_one_open', 'one open decision for each line');
SELECT tst.raises($$UPDATE docs.sop_decision SET reason = 'Another reason'$$, 'not edited', 'a decision is not edited');
SELECT tst.raises($$UPDATE docs.sop_decision SET status = 'ended', end_reason = 'x', ended_by = core.current_user_id(), ended_at = now()$$, 'why the decision ends', 'ending needs a reason');
SELECT tst.raises($$UPDATE docs.sop_decision SET status = 'ended', end_reason = 'No longer right', end_signature = signature_id$$, 'is signed', 'ending needs a signature of its own');
SELECT tst.raises($$DELETE FROM docs.sop_decision$$, 'denied', 'a decision is not deleted');
UPDATE docs.sop_decision SET status = 'ended', end_reason = 'No longer right', end_signature = pg_temp.sig('docs.sop_decision', tst.v('d1'), 'approved') WHERE id = tst.v('d1')::uuid;
SELECT tst.raises($$UPDATE docs.sop_decision SET end_reason = 'Changed my mind'$$, 'does not change', 'an ended decision stays as it is');
SELECT pg_temp.decide('d3', 'PR-001', NULL, pg_temp.sig('docs.sop_decision', tst.v('d3'), 'approved'));
SELECT tst.ok((SELECT state = 'not_applicable' FROM docs.sop_coverage WHERE code = 'PR-001'), 'after it ended, a new one can be made');
SELECT tst.raises($$UPDATE docs.sop_requirement SET reference_codes = '{WHO}' WHERE code = 'PR-001'$$, 'come from the library', 'the references of a library SOP are not the company''s to change');
SELECT tst.raises($$UPDATE docs.sop_requirement SET reference_codes = '{NOPE}' WHERE code = 'CO-1'$$, 'from the list', 'a reference has to exist');
UPDATE docs.sop_requirement SET document_id = tst.v('SOP-1')::uuid WHERE code = 'CO-1';
SELECT tst.raises($$UPDATE docs.sop_requirement SET document_id = NULL WHERE code = 'CO-1'$$, 'being written', 'the document written for a line is not swapped');

-- ---- what one company decides is not seen by another
SELECT set_config('app.tenant_id', tst.v('t2'), false);
SELECT tst.ok((SELECT count(*) FROM docs.sop_decision) = 0 AND (SELECT count(*) FROM docs.sop_coverage) = 0 AND (SELECT count(*) FROM docs.sop_reference) = 0, 'another company sees no line and no decision');
SELECT set_config('app.tenant_id', tst.v('t'), false);

-- ---- checks and assessments
SELECT tst.raises($$INSERT INTO docs.regulation_check (reference_code, status, version_label, source_url, note, checked_by) VALUES ('WHO', 'in_force', '1', 'https://who.int', 'Looked', core.current_user_id())$$, 'not a document', 'an authority has no versions');
SELECT tst.raises($$INSERT INTO docs.regulation_check (reference_code, status, source_url, note, checked_by) VALUES ('EU-GMP-4', 'in_force', 'https://x.eu', 'Looked at it', core.current_user_id())$$, 'violates check', 'the edition is named');
INSERT INTO docs.regulation_check (reference_code, status, version_label, source_url, note, checked_by) VALUES ('EU-GMP-4', 'newer_version', '2027', 'https://x.eu', 'Looked at it', core.current_user_id());
SELECT tst.raises($$UPDATE docs.regulation_check SET note = 'Otherwise'$$, 'permission denied', 'a check is not edited');
INSERT INTO docs.regulation_impact (number, reference_code, check_id, new_version, opened_by) SELECT 'RIA-1', reference_code, id, version_label, core.current_user_id() FROM docs.regulation_check;
INSERT INTO tst.var SELECT 'm', id::text FROM docs.regulation_impact;
INSERT INTO docs.regulation_impact_item (impact_id, requirement_id) VALUES (tst.v('m')::uuid, tst.v('CO-1')::uuid);
SELECT tst.raises($$UPDATE docs.regulation_impact SET status = 'closed', conclusion = 'Nothing to do here', signature_id = pg_temp.sig('docs.regulation_impact', tst.v('m'), 'approved')$$, 'needs a decision first', 'not closed while an SOP waits');
SELECT tst.raises($$UPDATE docs.regulation_impact_item SET decision = 'no_change', rationale = 'x'$$, 'say why', 'a decision on an SOP has its reason');
UPDATE docs.regulation_impact_item SET decision = 'no_change', rationale = 'The text is the same';
SELECT tst.raises($$UPDATE docs.regulation_impact SET status = 'closed', conclusion = 'Nothing to do here'$$, 'is signed', 'closing is signed');
UPDATE docs.regulation_impact SET status = 'closed', conclusion = 'Nothing to do here', signature_id = pg_temp.sig('docs.regulation_impact', tst.v('m'), 'approved');
SELECT tst.raises($$UPDATE docs.regulation_impact_item SET decision = 'revise', rationale = 'Too late for that'$$, 'closed assessment', 'a closed assessment stays as it is');
SELECT tst.raises($$UPDATE docs.regulation_impact SET conclusion = 'Another conclusion'$$, 'closed assessment', 'and so does its conclusion');
SELECT tst.ok(ok, 'the audit trail is whole') FROM audit.verify_chain(tst.v('t')::uuid);
\ir report.sql
