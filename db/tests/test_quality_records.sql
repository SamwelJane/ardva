-- Change control, complaints, returns, recalls, suppliers, audits, management review: database rules.
\set ON_ERROR_STOP 1
\pset tuples_only on
\pset format unaligned
\ir helpers.sql

SET ROLE ardva_platform;
INSERT INTO tst.var VALUES ('t', core.provision_tenant('ALPHA', 'Demo Company Alpha (test)', 'cloud', 'pharma',
  'Africa/Nairobi', true, 'admin.alpha', 'Alpha Admin', 'a@alpha.test', 'scrypt$x', 'Test Staff'));
RESET ROLE;
SET ROLE ardva_app;
SELECT set_config('app.tenant_id', tst.v('t'), false);
INSERT INTO tst.var SELECT 'a', id::text FROM core.app_user WHERE username = 'admin.alpha';
SELECT set_config('app.user_id', tst.v('a'), false);
SELECT set_config('app.reason', 'Test', false);
SELECT tst.ok(core.add_module_roles('quality') = 10, 'quality now brings ten standard roles');
INSERT INTO core.department (code, name) VALUES ('PRD', 'Production');
INSERT INTO core.app_user (username, full_name, password_hash, department_id)
SELECT u, n, 'scrypt$a', CASE WHEN u = 'bea.one' THEN (SELECT id FROM core.department) END
  FROM (VALUES ('bea.one', 'Bea'), ('cal.one', 'Cal')) v(u, n);
INSERT INTO tst.var SELECT 'b', id::text FROM core.app_user WHERE username = 'bea.one';
INSERT INTO tst.var SELECT 'c', id::text FROM core.app_user WHERE username = 'cal.one';
CREATE FUNCTION pg_temp.as_user(k text) RETURNS void LANGUAGE sql AS $$ SELECT set_config('app.user_id', tst.v(k), false) $$;
CREATE FUNCTION pg_temp.sig(tbl text, rec text, meaning text) RETURNS uuid LANGUAGE sql AS $$
  INSERT INTO core.e_signature (record_table, record_id, record_version, meaning, signer_user_id, signer_username, signer_name,
    content_sha256, auth_method) VALUES (tbl, rec, (SELECT count(*) + 1 FROM core.e_signature), meaning, core.current_user_id(), '', '',
    repeat('a', 64), 'password') RETURNING id $$;

-- ---- change control
INSERT INTO quality.change_request (number, title, description, justification, change_type, proposed_by)
VALUES ('CC-1', 'New tablet press', 'Replace press TP-1 with TP-2 on line 1', 'TP-1 is at end of life', 'equipment', core.current_user_id());
INSERT INTO tst.var SELECT 'cc', id::text FROM quality.change_request;
SELECT tst.raises($$UPDATE quality.change_request SET status = 'approval', assessed_by = core.current_user_id(), risk = 'high',
  impact_assessment = 'Requalification', regulatory_impact = true, validation_needed = true, training_needed = true$$,
  'someone other than the proposer', 'the proposer does not assess their own change');
SELECT pg_temp.as_user('b');
SELECT tst.raises($$UPDATE quality.change_request SET status = 'approval', assessed_by = core.current_user_id(), risk = 'high'$$,
  'questions are answered', 'the assessment is complete before approval');
UPDATE quality.change_request SET status = 'approval', assessed_by = core.current_user_id(), risk = 'high',
  impact_assessment = 'New press needs IQ/OQ/PQ and process validation', regulatory_impact = true, validation_needed = true,
  training_needed = true;
SELECT tst.raises($$UPDATE quality.change_request SET description = 'Something else entirely'$$, 'proposal is fixed', 'the proposal is fixed');
SELECT pg_temp.as_user('c');
SELECT tst.raises(format($$UPDATE quality.change_request SET status = 'implementation', approved_by = %L, approval_signature = %L$$,
  tst.v('c'), pg_temp.sig('quality.change_request', tst.v('cc'), 'approved')), 'at least one implementation action',
  'approval needs a plan of actions');
INSERT INTO quality.change_action (change_id, seq, description, owner_id, due_date)
VALUES (tst.v('cc')::uuid, 1, 'Qualify TP-2 (IQ/OQ/PQ)', tst.v('b')::uuid, current_date + 30);
SELECT pg_temp.as_user('b');
SELECT tst.raises($$UPDATE quality.change_action SET status = 'done', note = 'Done early'$$, 'before the change is approved',
  'nothing is implemented before approval');
SELECT pg_temp.as_user('c');
UPDATE quality.change_request SET status = 'implementation', approved_by = core.current_user_id(),
  approval_signature = pg_temp.sig('quality.change_request', tst.v('cc'), 'approved');
SELECT tst.raises($$UPDATE quality.change_request SET status = 'review', implemented_note = 'Press installed and qualified'$$,
  'every action is done', 'review waits for every action');
SELECT pg_temp.as_user('b');
UPDATE quality.change_action SET status = 'done', note = 'Report QR-22 approved';
UPDATE quality.change_request SET status = 'review', implemented_note = 'Press installed and qualified, report QR-22';
SELECT pg_temp.as_user('a');
SELECT tst.raises(format($$UPDATE quality.change_request SET status = 'closed', closed_by = %L, review_text = 'Works well, no side effects',
  close_signature = %L$$, tst.v('a'), pg_temp.sig('quality.change_request', tst.v('cc'), 'verified')), 'other than the proposer',
  'the proposer does not close their own change');
SELECT pg_temp.as_user('c');
UPDATE quality.change_request SET status = 'closed', closed_by = core.current_user_id(), review_text = 'Three batches within limits, no side effects',
  close_signature = pg_temp.sig('quality.change_request', tst.v('cc'), 'verified');
SELECT tst.ok((SELECT status FROM quality.change_request) = 'closed', 'a change goes through to closed');

-- ---- complaints
SELECT pg_temp.as_user('a');
INSERT INTO quality.complaint (number, received_at, channel, complainant, product, batch, description, category, adverse_event, recorded_by)
VALUES ('CMP-1', now() - interval '1 day', 'phone', 'Pharmacy One', 'Product A 500 mg', 'B1001', 'Patient reports rash after first dose',
        'adverse_event', true, core.current_user_id());
INSERT INTO tst.var SELECT 'cmp', id::text FROM quality.complaint;
SELECT tst.raises($$UPDATE quality.complaint SET adverse_event = false, category = 'quality'$$, 'cannot be withdrawn',
  'an adverse event report cannot be withdrawn');
UPDATE quality.complaint SET status = 'investigation', classification = 'major', investigator_id = tst.v('b')::uuid,
  due_date = current_date + 30, triaged_by = core.current_user_id();
SELECT pg_temp.as_user('b');
UPDATE quality.complaint SET batch_record_reviewed = true, retained_sample_tested = true, finding = 'not_confirmed',
  root_cause = 'No defect found in retained samples', conclusion = 'Likely patient sensitivity';
SELECT tst.raises($$UPDATE quality.complaint SET status = 'approval'$$, 'pharmacovigilance', 'an adverse event goes to pharmacovigilance first');
UPDATE quality.complaint SET pv_reference = 'PV-2026-014', status = 'approval';
SELECT tst.raises(format($$UPDATE quality.complaint SET status = 'closed', closed_by = %L, response = 'Thank you, no defect found',
  responded_on = current_date, signature_id = %L$$, tst.v('b'), pg_temp.sig('quality.complaint', tst.v('cmp'), 'approved')),
  'other than its investigator', 'the investigator does not close the complaint');
SELECT pg_temp.as_user('c');
UPDATE quality.complaint SET status = 'closed', closed_by = core.current_user_id(), response = 'Letter sent: no defect found in the batch',
  responded_on = current_date, signature_id = pg_temp.sig('quality.complaint', tst.v('cmp'), 'approved');
SELECT tst.ok((SELECT status FROM quality.complaint) = 'closed', 'a complaint goes through to closed');

-- ---- returns
INSERT INTO quality.product_return (number, customer, product, batch, quantity, unit, reason, packaging_intact, storage_assured,
                                    received_at, recorded_by)
VALUES ('RET-1', 'Wholesaler One', 'Product A', 'B1001', 20, 'packs', 'Over-supplied', true, false, now(), core.current_user_id());
INSERT INTO tst.var SELECT 'ret', id::text FROM quality.product_return;
SELECT tst.raises(format($$UPDATE quality.product_return SET status = 'decided', disposition = 'return_to_stock', decided_by = %L,
  justification = 'Packs look fine to me', signature_id = %L$$, tst.v('c'), pg_temp.sig('quality.product_return', tst.v('ret'), 'approved')),
  'storage conditions assured', 'stock comes back only with storage assured');
UPDATE quality.product_return SET status = 'decided', disposition = 'destroy', decided_by = core.current_user_id(),
  justification = 'Storage at the wholesaler not documented', signature_id = pg_temp.sig('quality.product_return', tst.v('ret'), 'approved');
UPDATE quality.product_return SET status = 'completed', completed_by = core.current_user_id(), completed_note = 'Destroyed, certificate D-7';
SELECT tst.raises($$UPDATE quality.product_return SET completed_note = 'x'$$, 'stays as it is', 'a completed return stays as it is');

-- ---- recalls
SELECT pg_temp.as_user('b');
INSERT INTO quality.recall (number, product, batches, reason, recall_class, recall_level, proposed_by)
VALUES ('RCL-1', 'Product A', ARRAY['B1001'], 'Label shows the wrong strength on some packs', 'II', 'pharmacy', core.current_user_id());
INSERT INTO tst.var SELECT 'rcl', id::text FROM quality.recall;
SELECT tst.raises(format($$UPDATE quality.recall SET status = 'in_progress', decided_by = %L, decision_note = 'Recall', decision_signature = %L$$,
  tst.v('b'), pg_temp.sig('quality.recall', tst.v('rcl'), 'approved')), 'other than its proposer', 'the proposer does not decide the recall');
SELECT pg_temp.as_user('c');
SELECT tst.raises(format($$UPDATE quality.recall SET status = 'in_progress', decided_by = %L, decision_note = 'Recall all pharmacies',
  decision_signature = %L$$, tst.v('c'), pg_temp.sig('quality.recall', tst.v('rcl'), 'approved')), 'competent authority',
  'a real recall records when the authority was told');
UPDATE quality.recall SET status = 'in_progress', decided_by = core.current_user_id(), decision_note = 'Recall all pharmacies',
  authority_notified_at = now(), authority_reference = 'Authority ref 12',
  decision_signature = pg_temp.sig('quality.recall', tst.v('rcl'), 'approved');
INSERT INTO quality.recall_contact (recall_id, customer, batch, quantity_supplied) VALUES (tst.v('rcl')::uuid, 'Pharmacy One', 'B1001', 100);
SELECT tst.raises(format($$UPDATE quality.recall SET status = 'closed', closed_by = %L, quantity_distributed = 100, quantity_recovered = 90,
  effectiveness = 'Ninety percent recovered within ten days', close_signature = %L$$, tst.v('c'), pg_temp.sig('quality.recall', tst.v('rcl'), 'verified')),
  'every customer is told', 'a recall closes only when every customer was told');
UPDATE quality.recall_contact SET notified_at = now(), quantity_returned = 90;
SELECT tst.raises($$UPDATE quality.recall_contact SET quantity_supplied = 50$$, 'stay as recorded', 'what was supplied stays as recorded');
UPDATE quality.recall SET status = 'closed', closed_by = core.current_user_id(), quantity_distributed = 100, quantity_recovered = 90,
  effectiveness = 'Ninety percent recovered within ten days; rest used before the recall',
  close_signature = pg_temp.sig('quality.recall', tst.v('rcl'), 'verified');
SELECT tst.ok((SELECT status FROM quality.recall) = 'closed', 'a recall goes through to closed');

-- ---- suppliers and audits
SELECT pg_temp.as_user('a');
INSERT INTO quality.supplier (code, name, kind, materials, risk, proposed_by)
VALUES ('SUP-0001', 'API Maker Ltd', 'active_substance', 'Paracetamol API', 'high', core.current_user_id());
INSERT INTO tst.var SELECT 'sup', id::text FROM quality.supplier;
SELECT pg_temp.as_user('c');
SELECT tst.raises(format($$UPDATE quality.supplier SET status = 'approved', approved_by = %L, qualification_basis = 'Questionnaire and CoA review',
  quality_agreement_on = current_date, next_review = current_date + 730, signature_id = %L$$, tst.v('c'),
  pg_temp.sig('quality.supplier', tst.v('sup'), 'approved')), 'audited first', 'a high-risk supplier is audited before approval');
SELECT tst.raises(format($$INSERT INTO quality.audit (number, kind, title, scope, department_id, auditor, lead_auditor_id, planned_on, created_by)
  VALUES ('AUD-0', 'internal', 'Production audit', 'Chapter 5', %L, 'Bea', %L, current_date, %L)$$,
  (SELECT id FROM core.department), tst.v('b'), tst.v('c')), 'own department', 'an internal auditor does not audit their own department');
INSERT INTO quality.audit (number, kind, title, scope, supplier_id, auditor, planned_on, created_by)
VALUES ('AUD-1', 'supplier', 'API Maker audit', 'GMP for API manufacture', tst.v('sup')::uuid, 'Cal and Bea', current_date, core.current_user_id());
INSERT INTO tst.var SELECT 'aud', id::text FROM quality.audit;
SELECT tst.raises(format($$INSERT INTO quality.audit_finding (audit_id, seq, classification, requirement, description, owner_id, due_date)
  VALUES (%L, 1, 'major', 'ICH Q7 6.5', 'Cleaning records incomplete', %L, current_date + 30)$$, tst.v('aud'), tst.v('b')),
  'with the audit report', 'findings come with the report');
UPDATE quality.audit SET status = 'reported', reported_by = core.current_user_id(), conducted_from = current_date, conducted_to = current_date,
  summary = 'Acceptable with one major finding';
INSERT INTO quality.audit_finding (audit_id, seq, classification, requirement, description, owner_id, due_date)
VALUES (tst.v('aud')::uuid, 1, 'major', 'ICH Q7 section 6.5', 'Cleaning records incomplete for two campaigns', tst.v('b')::uuid, current_date + 30);
SELECT pg_temp.as_user('b');
UPDATE quality.audit_finding SET status = 'responded', response = 'Supplier retrained staff and revised the cleaning log form';
SELECT pg_temp.as_user('c');
SELECT tst.raises($$UPDATE quality.audit_finding SET status = 'closed', close_note = 'Accepted'$$, 'closed with a CAPA',
  'a major finding closes only with a CAPA');
INSERT INTO quality.capa (number, source, source_id, source_ref, kind, action, owner_id, due_date, effectiveness_criteria,
                          effectiveness_due, created_by)
SELECT 'CAPA-1', 'audit', id, 'AUD-1 finding 1', 'corrective', 'Review the supplier cleaning logs at next delivery', tst.v('b')::uuid,
       current_date + 30, 'Complete logs for the next three campaigns', current_date + 120, core.current_user_id() FROM quality.audit_finding;
UPDATE quality.audit_finding SET status = 'closed', close_note = 'Accepted with CAPA-1';
UPDATE quality.audit SET status = 'closed', closed_by = core.current_user_id(), signature_id = pg_temp.sig('quality.audit', tst.v('aud'), 'approved');
UPDATE quality.supplier SET status = 'approved', approved_by = core.current_user_id(), qualification_basis = 'On-site audit AUD-1 and quality agreement',
  quality_agreement_on = current_date, next_review = current_date + 730, signature_id = pg_temp.sig('quality.supplier', tst.v('sup'), 'approved');
SELECT tst.ok((SELECT status FROM quality.supplier) = 'approved', 'an audited high-risk supplier is approved');
SELECT tst.raises($$UPDATE quality.supplier SET materials = 'Paracetamol and ibuprofen API'$$, 'new approval',
  'what a supplier is approved for changes only with a new approval');
UPDATE quality.supplier SET status = 'disqualified', disqualified_reason = 'Failed follow-up audit',
  signature_id = pg_temp.sig('quality.supplier', tst.v('sup'), 'rejected');
SELECT tst.raises($$UPDATE quality.supplier SET status = 'approved'$$, 'proposed again', 'a disqualified supplier stays disqualified');

-- ---- management review
SELECT pg_temp.as_user('b');
INSERT INTO quality.management_review (number, period_from, period_to, inputs, prepared_by)
VALUES ('MR-1', current_date - 180, current_date, '{"deviations": 1}', core.current_user_id());
INSERT INTO tst.var SELECT 'mr', id::text FROM quality.management_review;
SELECT tst.raises($$UPDATE quality.management_review SET status = 'held'$$, 'who attended', 'a held review records the meeting');
UPDATE quality.management_review SET status = 'held', held_on = current_date, attendees = 'Site head, QA, production, QC',
  conclusions = 'Quality system effective; supplier oversight to improve', decisions = 'Add supplier KPIs';
SELECT tst.raises(format($$UPDATE quality.management_review SET status = 'approved', approved_by = %L, signature_id = %L$$, tst.v('b'),
  pg_temp.sig('quality.management_review', tst.v('mr'), 'approved')), 'not its preparer', 'the preparer does not approve the review');
SELECT pg_temp.as_user('c');
UPDATE quality.management_review SET status = 'approved', approved_by = core.current_user_id(),
  signature_id = pg_temp.sig('quality.management_review', tst.v('mr'), 'approved');
SELECT tst.raises($$UPDATE quality.management_review SET decisions = 'Changed'$$, 'stays as it is', 'an approved review stays as it is');
SELECT set_config('app.reason', '', false);
SELECT tst.ok((SELECT ok FROM audit.verify_chain(core.current_tenant())), 'audit chain verifies after the quality records');
RESET ROLE;

\ir report.sql
