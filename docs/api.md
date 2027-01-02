# API

Generated from the routes by `python -m app.api.listing ../docs/api.md` (from `backend/`). Do not edit it by hand.

- `/api/v1` is for the people of a company, `/platform/v1` for Ardva staff and `/api/ext/v1` for systems with a key. The three have
  separate sign-ins, and a session of one does not open another.
- A request that changes something carries the header `X-Ardva-Client: web`. Errors have one shape:
  `{"error": {"code", "message", "details"}}`.
- An `input` with `signature` is an electronic signature: the password, and the authenticator code where the company asks for it.
- An `input` with `row_version` is refused with 409 when somebody else changed the record in the meantime.
- On a development installation the full schema is at `/api/openapi.json`. In production it is switched off (SEC-005).

465 operations.

## SOP management

| Operation | Input (`?` may be left out) |
| --- | --- |
| `GET /api/v1/sop/copies` | query document_id?, query open_only? |
| `POST /api/v1/sop/copies/{copy_id}/{step}` | row_version, reason? |
| `GET /api/v1/sop/copy-requests` | query document_id?, query open_only? |
| `POST /api/v1/sop/copy-requests/{request_id}/decide` | decision, note?, holder?, row_version |
| `GET /api/v1/sop/documents/{document_id}/access` |  |
| `PATCH /api/v1/sop/documents/{document_id}/access` | restricted, site_wide, site_id?, row_version, reason |
| `POST /api/v1/sop/documents/{document_id}/access` | kind, target, reason |
| `POST /api/v1/sop/documents/{document_id}/access/{access_id}/end` | reason |
| `GET /api/v1/sop/documents/{document_id}/compare` | query older, query newer |
| `POST /api/v1/sop/documents/{document_id}/copy-requests` | copies, location, reason, department_id?, lost_copy_id?, deviation_number? |
| `POST /api/v1/sop/documents/{document_id}/extension` | new_due, reason |
| `POST /api/v1/sop/documents/{document_id}/review` | row_version, signature, outcome, findings |
| `GET /api/v1/sop/documents/{document_id}/reviews` |  |
| `POST /api/v1/sop/extensions/{extension_id}/decide` | row_version, signature, accept, note? |
| `GET /api/v1/sop/forms` |  |
| `GET /api/v1/sop/forms/{code}/print` | query record_id?, query period?, query word?, query empty? |
| `GET /api/v1/sop/forms/{code}/records` | query search? |
| `GET /api/v1/sop/index` | query doc_type? |
| `GET /api/v1/sop/index-reviews` |  |
| `POST /api/v1/sop/index-reviews` |  |
| `GET /api/v1/sop/index-reviews/{review_id}` |  |
| `POST /api/v1/sop/index-reviews/{review_id}/check` | item_id?, finding?, note?, row_version?, rest? |
| `POST /api/v1/sop/index-reviews/{review_id}/complete` | row_version, signature, conclusion |
| `GET /api/v1/sop/options` |  |
| `GET /api/v1/sop/reviews` |  |
| `GET /api/v1/sop/specimens` | query history? |
| `POST /api/v1/sop/specimens` | initials, file_id? |
| `POST /api/v1/sop/specimens/{specimen_id}/verify` | row_version |
| `POST /api/v1/sop/template-preview` | content, word? |
| `POST /api/v1/sop/versions/{version_id}/annexures` | title, kind, body?, file_id?, form_code?, template_code? |
| `POST /api/v1/sop/versions/{version_id}/annexures/order` | ids, remove? |
| `PATCH /api/v1/sop/versions/{version_id}/annexures/{annexure_id}` | title, kind, body?, file_id?, form_code?, template_code?, row_version |
| `POST /api/v1/sop/versions/{version_id}/preview` | title?, content |

## SOP register

| Operation | Input (`?` may be left out) |
| --- | --- |
| `GET /api/v1/sop/catalogue` |  |
| `GET /api/v1/sop/coverage` |  |
| `POST /api/v1/sop/coverage` | code, title, area?, basis?, site_id?, department_id?, site_wide?, owner_id?, target_date?, reference_codes? |
| `POST /api/v1/sop/coverage/adopt` | codes?, operations?, site_id?, signature? |
| `GET /api/v1/sop/coverage/export` |  |
| `GET /api/v1/sop/coverage/{requirement_id}` |  |
| `PATCH /api/v1/sop/coverage/{requirement_id}` | title, department_id?, site_wide?, owner_id?, target_date?, reference_codes?, row_version, reason |
| `POST /api/v1/sop/coverage/{requirement_id}/decisions` | kind, document_id?, reason, signature |
| `POST /api/v1/sop/decisions/{decision_id}/end` | reason, row_version, signature |
| `GET /api/v1/sop/department-sops` |  |
| `GET /api/v1/sop/documents/{document_id}/context` |  |
| `POST /api/v1/sop/documents/{document_id}/events` | number, note |
| `POST /api/v1/sop/documents/{document_id}/events/{link_id}/end` | reason |
| `GET /api/v1/sop/impacts/{impact_id}` |  |
| `POST /api/v1/sop/impacts/{impact_id}/change` | item_ids, number?, proposal? |
| `POST /api/v1/sop/impacts/{impact_id}/close` | conclusion, row_version, signature |
| `POST /api/v1/sop/impacts/{impact_id}/decide` | items, decision, rationale |
| `GET /api/v1/sop/references` |  |
| `GET /api/v1/sop/references/{code}` |  |
| `POST /api/v1/sop/references/{code}/checks` | status, version_label?, published_on?, effective_on?, source_url, note |

## Administration

| Operation | Input (`?` may be left out) |
| --- | --- |
| `GET /api/v1/audit` | query table_name?, query record_id?, query user_id?, query action?, query date_from?, query date_to?, query before_id?, query limit? |
| `GET /api/v1/audit/export` | query format?, query date_from?, query date_to? |
| `POST /api/v1/audit/verify` |  |
| `GET /api/v1/branding` |  |
| `PUT /api/v1/branding` | primary_colour?, secondary_colour?, accent_colour?, font?, logo_file_id?, icon_file_id?, row_version, reason |
| `GET /api/v1/departments` |  |
| `POST /api/v1/departments` | code, name, site_id? |
| `PATCH /api/v1/departments/{department_id}` | name, site_id?, active?, row_version, reason |
| `POST /api/v1/files` | file, retention_class? |
| `GET /api/v1/files/{file_id}` |  |
| `GET /api/v1/modules` |  |
| `PUT /api/v1/modules/{code}` | enabled, row_version, reason, signature |
| `GET /api/v1/numbering` |  |
| `POST /api/v1/numbering` | key, pattern, reset_yearly?, counter_scope? |
| `GET /api/v1/numbering/preview` | query pattern |
| `PATCH /api/v1/numbering/{key}` | pattern, reset_yearly?, counter_scope?, row_version, reason |
| `GET /api/v1/permissions` |  |
| `POST /api/v1/role-assignments/{assignment_id}/end` | reason |
| `GET /api/v1/roles` |  |
| `POST /api/v1/roles` | code, name, description?, permissions? |
| `GET /api/v1/roles/sync` |  |
| `POST /api/v1/roles/sync` | module, reason |
| `PATCH /api/v1/roles/{role_id}` | name, description?, permissions, active?, row_version, reason |
| `GET /api/v1/settings` |  |
| `PATCH /api/v1/settings` | password_min_length?, password_max_age_days?, password_history?, lockout_threshold?, lockout_minutes?, session_idle_minutes?, mfa_required?, signature_second_factor?, row_version, reason |
| `GET /api/v1/signatures` | query record_table, query record_id |
| `GET /api/v1/sites` |  |
| `POST /api/v1/sites` | code, name, address? |
| `GET /api/v1/support-grants` |  |
| `POST /api/v1/support-grants` | clause_ref, purpose, days |
| `POST /api/v1/support-grants/{grant_id}/revoke` | reason |
| `GET /api/v1/users` | query search?, query status?, query limit?, query offset? |
| `POST /api/v1/users` | username, full_name, email?, job_title?, department_id?, role_ids? |
| `PATCH /api/v1/users/{user_id}` | full_name, email?, job_title?, department_id?, row_version, reason |
| `POST /api/v1/users/{user_id}/badge` | badge, pin, reason |
| `POST /api/v1/users/{user_id}/mobile` | mobile?, reason |
| `POST /api/v1/users/{user_id}/reset-mfa` | reason |
| `POST /api/v1/users/{user_id}/reset-password` | reason |
| `POST /api/v1/users/{user_id}/roles` | role_id, department_id?, valid_from?, valid_to? |
| `POST /api/v1/users/{user_id}/status` | status, row_version, reason |

## Analytics

| Operation | Input (`?` may be left out) |
| --- | --- |
| `GET /api/v1/analytics/analysis` | query series, query month?, query months?, query split?, query other? |
| `GET /api/v1/analytics/analysis/options` |  |
| `GET /api/v1/analytics/analysis/pareto` | query by, query month?, query months?, query department? |
| `POST /api/v1/analytics/ask` | question |
| `GET /api/v1/analytics/dashboards/{code}` | query month?, query department?, query spec?, query test? |
| `GET /api/v1/analytics/data/imports/{import_id}/rejected` |  |
| `GET /api/v1/analytics/data/operations` |  |
| `GET /api/v1/analytics/data/quality` |  |
| `GET /api/v1/analytics/data/sources` |  |
| `POST /api/v1/analytics/data/sources/{source}` | owner_id, max_age_days?, note?, reason |
| `GET /api/v1/analytics/forecasts` | query kpi? |
| `GET /api/v1/analytics/home` | query month?, query department? |
| `GET /api/v1/analytics/insights` | query month?, query department? |
| `GET /api/v1/analytics/kpis` | query month? |
| `GET /api/v1/analytics/kpis/{kpi_id}` | query month?, query department? |
| `GET /api/v1/analytics/kpis/{kpi_id}/governance` | query month? |
| `POST /api/v1/analytics/kpis/{kpi_id}/governance` | purpose, owner_id, department_id?, warning_value?, critical_value?, reason, signature |
| `POST /api/v1/analytics/kpis/{kpi_id}/target` |  |
| `GET /api/v1/analytics/report-calendar` |  |
| `GET /api/v1/analytics/scorecard` | query month?, query department?, query format? |
| `POST /api/v1/analytics/views` | kind, target, label? |
| `POST /api/v1/analytics/views/{view_id}/remove` |  |

## Auth

| Operation | Input (`?` may be left out) |
| --- | --- |
| `POST /api/v1/auth/badge-sign-in` | company_code, badge, pin |
| `GET /api/v1/auth/me` |  |
| `POST /api/v1/auth/mfa/enrol/confirm` | code |
| `POST /api/v1/auth/mfa/enrol/start` |  |
| `POST /api/v1/auth/mfa/verify` | code |
| `POST /api/v1/auth/password` | current_password, new_password |
| `POST /api/v1/auth/sign-in` | company_code, username, password |
| `POST /api/v1/auth/sign-out` |  |

## Codes

| Operation | Input (`?` may be left out) |
| --- | --- |
| `GET /api/v1/codes` | query kind?, query status?, query q?, query record_id? |
| `GET /api/v1/codes/candidates` | query kind, query q?, query without? |
| `GET /api/v1/codes/catalogue` |  |
| `POST /api/v1/codes/generate` | kind, symbology, record_ids, public? |
| `POST /api/v1/codes/labels` | code_ids, template_id?, layout?, format?, copies?, sheet?, reason?, serial_count?, serials? |
| `GET /api/v1/codes/overview` |  |
| `POST /api/v1/codes/preview` | kind, record_id, symbology, template_id?, layout? |
| `GET /api/v1/codes/prints` |  |
| `POST /api/v1/codes/scan` | code, method? |
| `GET /api/v1/codes/scans` | query mine?, query outcome? |
| `GET /api/v1/codes/settings` |  |
| `PUT /api/v1/codes/settings` | public_enabled, public_note?, public_contact?, row_version?, reason |
| `GET /api/v1/codes/templates` |  |
| `POST /api/v1/codes/templates` | name, kind, width_mm, height_mm, dpi?, symbology, fields?, show_company?, show_logo?, active?, row_version?, reason |
| `PUT /api/v1/codes/templates/{template_id}` | name, kind, width_mm, height_mm, dpi?, symbology, fields?, show_company?, show_logo?, active?, row_version?, reason |
| `GET /api/v1/codes/{code_id}` |  |
| `GET /api/v1/codes/{code_id}/image.{form}` |  |
| `POST /api/v1/codes/{code_id}/public` | public, row_version, reason |
| `POST /api/v1/codes/{code_id}/replace` | row_version, reason |
| `POST /api/v1/codes/{code_id}/status` | status, row_version, reason |

## Company configuration

| Operation | Input (`?` may be left out) |
| --- | --- |
| `GET /api/v1/company` |  |
| `GET /api/v1/company/access-denials` |  |
| `PATCH /api/v1/company/areas/{area_id}` | site_id?, reason |
| `GET /api/v1/company/changes` | query kind?, query open_only? |
| `GET /api/v1/company/changes/{change_id}` |  |
| `PATCH /api/v1/company/changes/{change_id}` | content, title?, reason, impact?, effective_on?, quality_change_id?, row_version |
| `POST /api/v1/company/changes/{change_id}/activate` | reason |
| `POST /api/v1/company/changes/{change_id}/decide` | accept, note?, signature |
| `POST /api/v1/company/changes/{change_id}/submit` | row_version, signature |
| `POST /api/v1/company/changes/{change_id}/withdraw` | reason |
| `GET /api/v1/company/configuration/{kind}` |  |
| `GET /api/v1/company/configuration/{kind}/{subject}` |  |
| `POST /api/v1/company/configuration/{kind}/{subject}/changes` | content, title?, reason, impact?, effective_on?, quality_change_id? |
| `GET /api/v1/company/configuration/{kind}/{subject}/compare` | query older, query newer |
| `PATCH /api/v1/company/departments/{department_id}` | parent_id?, head_id?, site_id?, active?, row_version, reason |
| `GET /api/v1/company/deputies` |  |
| `POST /api/v1/company/deputies` | principal_id?, deputy_id, permissions, starts_on, ends_on, reason |
| `GET /api/v1/company/deputies/permissions/{user_id}` |  |
| `POST /api/v1/company/deputies/{delegation_id}` | status, row_version, reason? |
| `POST /api/v1/company/number-preview` | pattern, reset_yearly?, scope? |
| `GET /api/v1/company/organisation` |  |
| `GET /api/v1/company/people/{user_id}` |  |
| `PATCH /api/v1/company/people/{user_id}` | department_ids?, cadre?, reason |
| `GET /api/v1/company/starting-point/{kind}` |  |

## Documents

| Operation | Input (`?` may be left out) |
| --- | --- |
| `POST /api/v1/controlled-copies/{copy_id}/retrieve` | lost?, row_version, reason |
| `GET /api/v1/document-groups` |  |
| `GET /api/v1/document-versions/{version_id}` |  |
| `PATCH /api/v1/document-versions/{version_id}` | title, body?, file_id?, change_summary, row_version, reason, content?, template_code?, quality_change_id? |
| `POST /api/v1/document-versions/{version_id}/copies` | holder, location? |
| `POST /api/v1/document-versions/{version_id}/transition` | action, row_version, comment?, effective_from?, signature? |
| `GET /api/v1/documents` | query group?, query search?, query due_only?, query state?, query doc_type?, query department_id?, query in_content?, query sort?, query descending?, query limit?, query offset? |
| `POST /api/v1/documents` | title, doc_type, department_id?, review_period_months?, body?, change_summary?, file_id?, template_code?, content?, site_id?, site_wide?, restricted?, requirement_id? |
| `GET /api/v1/documents/summary` |  |
| `GET /api/v1/documents/{document_id}` |  |
| `POST /api/v1/documents/{document_id}/versions` | change_summary, template_code?, quality_change_id? |
| `GET /api/v1/logbook-entries/awaiting-verification` |  |
| `POST /api/v1/logbook-entries/{entry_id}/verify` | row_version, comment?, signature |
| `GET /api/v1/logbook-templates` | query status? |
| `POST /api/v1/logbook-templates` | code, name, purpose?, columns, header?, verify_all?, layout?, instructions?, department_id?, governing_document_id?, form_no?, change_reason?, quality_change_id? |
| `PATCH /api/v1/logbook-templates/{template_id}` | name, purpose?, columns, header?, verify_all?, layout?, instructions?, department_id?, governing_document_id?, form_no?, change_reason?, quality_change_id?, row_version, reason |
| `POST /api/v1/logbook-templates/{template_id}/approve` | row_version, comment?, signature |
| `POST /api/v1/logbook-templates/{template_id}/new-version` |  |
| `GET /api/v1/logbooks` | query status? |
| `POST /api/v1/logbooks` | template_code, title, department_id?, location?, header_values?, site_id?, asset_id?, keeping?, continues_id? |
| `GET /api/v1/logbooks/{logbook_id}` |  |
| `POST /api/v1/logbooks/{logbook_id}/close` | row_version, reason |
| `POST /api/v1/logbooks/{logbook_id}/entries` | values, comment?, corrects_id?, correction_reason? |

## Engineering

| Operation | Input (`?` may be left out) |
| --- | --- |
| `GET /api/v1/engineering/assets/{record_id}/label` |  |
| `GET /api/v1/engineering/calendar` | query date_from, query date_to |
| `GET /api/v1/engineering/lookups/{name}` |  |
| `GET /api/v1/engineering/overview` |  |
| `GET /api/v1/engineering/procedures` |  |
| `POST /api/v1/engineering/procedures` | document_id, role?, subject |
| `POST /api/v1/engineering/procedures/{link_id}/end` | reason |
| `GET /api/v1/engineering/reliability` | query months? |
| `GET /api/v1/engineering/reports` |  |
| `GET /api/v1/engineering/reports/{code}` | query date_from?, query date_to?, query format? |
| `GET /api/v1/engineering/scan` | query code |
| `GET /api/v1/engineering/utilities` |  |
| `GET /api/v1/engineering/{kind}` | query open_only?, query search? |
| `POST /api/v1/engineering/{kind}` |  |
| `GET /api/v1/engineering/{kind}/{record_id}` |  |
| `POST /api/v1/engineering/{kind}/{record_id}/{action}` |  |

## External

| Operation | Input (`?` may be left out) |
| --- | --- |
| `GET /api/ext/v1/batches` | query status?, query since? |
| `GET /api/ext/v1/deviations` | query since? |
| `GET /api/ext/v1/kpis` | query month? |
| `GET /api/ext/v1/kpis/{kpi_id}` | query month? |
| `GET /api/ext/v1/lots` | query status? |

## Governance

| Operation | Input (`?` may be left out) |
| --- | --- |
| `GET /api/v1/governance/{kind}` | query open_only?, query search? |
| `POST /api/v1/governance/{kind}` |  |
| `GET /api/v1/governance/{kind}/{record_id}` |  |
| `POST /api/v1/governance/{kind}/{record_id}/{action}` |  |

## Integrations

| Operation | Input (`?` may be left out) |
| --- | --- |
| `GET /api/v1/integrations/keys` |  |
| `POST /api/v1/integrations/keys` | name, scopes, expires_on, reason |
| `POST /api/v1/integrations/keys/{key_id}/revoke` | row_version, reason |
| `GET /api/v1/integrations/outbox` |  |
| `GET /api/v1/integrations/rules` |  |
| `POST /api/v1/integrations/rules` | event, channel, role_code, reason |
| `POST /api/v1/integrations/rules/{rule_id}/active` | active, row_version, reason |
| `GET /api/v1/integrations/webhooks` |  |
| `POST /api/v1/integrations/webhooks` | name, url, events, reason |
| `POST /api/v1/integrations/webhooks/{webhook_id}/active` | active, row_version, reason |
| `POST /api/v1/integrations/webhooks/{webhook_id}/test` |  |

## Logbook formats

| Operation | Input (`?` may be left out) |
| --- | --- |
| `GET /api/v1/format-reviews` | query open_only? |
| `POST /api/v1/format-reviews/{review_id}` | status, note, row_version |
| `POST /api/v1/logbook-conversions/{conversion_id}/decide` | accept, note?, signature |
| `POST /api/v1/logbook-templates/preview` | name?, columns, header?, layout?, instructions?, department_id?, format_no?, version_no? |
| `GET /api/v1/logbook-templates/{template_id}` |  |
| `GET /api/v1/logbook-templates/{template_id}/pdf` |  |
| `POST /api/v1/logbooks/{logbook_id}/blank-pages` | first_page, last_page, replaces? |
| `POST /api/v1/logbooks/{logbook_id}/conversion` | paper_book_ref?, last_paper_page, last_paper_on, reason, evidence |
| `GET /api/v1/logbooks/{logbook_id}/keeping` |  |
| `GET /api/v1/logbooks/{logbook_id}/pdf` |  |
| `GET /api/v1/pages-set-aside` |  |
| `POST /api/v1/pages-set-aside/{page_id}` | action, note, row_version, logbook_id?, page_no? |

## Logbook requests

| Operation | Input (`?` may be left out) |
| --- | --- |
| `GET /api/v1/ardva-arrangements` |  |
| `GET /api/v1/logbook-adaptations/{adaptation_id}` |  |
| `GET /api/v1/logbook-adaptations/{adaptation_id}/pdf` |  |
| `POST /api/v1/logbook-adaptations/{adaptation_id}/refuse` | reason, again?, row_version |
| `POST /api/v1/logbook-adaptations/{adaptation_id}/take-over` | code?, department_id?, governing_document_id?, form_no?, verify_all?, change_reason, quality_change_id?, row_version |
| `GET /api/v1/logbook-requests` |  |
| `POST /api/v1/logbook-requests` | kind, title, description, reason, proposed?, justification?, site_id?, department_id?, procedure?, keeping?, priority?, needed_by?, library_id?, template_code?, attachments?, row_version? |
| `GET /api/v1/logbook-requests/{request_id}` |  |
| `PATCH /api/v1/logbook-requests/{request_id}` | kind, title, description, reason, proposed?, justification?, site_id?, department_id?, procedure?, keeping?, priority?, needed_by?, library_id?, template_code?, attachments?, row_version? |
| `POST /api/v1/logbook-requests/{request_id}/action` | action, message?, row_version |
| `POST /api/v1/logbook-requests/{request_id}/messages` | message |

## Migration

| Operation | Input (`?` may be left out) |
| --- | --- |
| `GET /api/v1/migration/targets` |  |
| `GET /api/v1/migration/{kind}` | query open_only?, query search? |
| `POST /api/v1/migration/{kind}` |  |
| `GET /api/v1/migration/{kind}/{record_id}` |  |
| `POST /api/v1/migration/{kind}/{record_id}/{action}` |  |

## Output

| Operation | Input (`?` may be left out) |
| --- | --- |
| `GET /api/v1/document-layout` |  |
| `PATCH /api/v1/document-layout` | display_name, address?, footer_text?, row_version, reason |
| `GET /api/v1/document-versions/{version_id}/docx` |  |
| `GET /api/v1/document-versions/{version_id}/pdf` | query copy_id? |
| `GET /api/v1/tasks` |  |
| `GET /api/v1/training/assignments/{assignment_id}/certificate` |  |
| `GET /api/v1/training/enrolments/{enrolment_id}/certificate` |  |

## Overview

| Operation | Input (`?` may be left out) |
| --- | --- |
| `GET /api/v1/find` | query words |
| `GET /api/v1/overview` |  |

## Paper logbooks

| Operation | Input (`?` may be left out) |
| --- | --- |
| `GET /api/v1/logbooks/{logbook_id}/paper-pages` |  |
| `POST /api/v1/logbooks/{logbook_id}/paper-pages` | file, page_no, book_ref? |
| `GET /api/v1/paper-pages/{page_id}` |  |
| `POST /api/v1/paper-pages/{page_id}/check` | row_version, signature |
| `POST /api/v1/paper-pages/{page_id}/hand-over` | row_version, blank? |
| `GET /api/v1/paper-pages/{page_id}/image` |  |
| `POST /api/v1/paper-pages/{page_id}/lines` | line_no, values, written_by, written_on?, comment?, corrects_id?, correction_reason? |
| `POST /api/v1/paper-pages/{page_id}/return` | row_version, reason |

## Personnel

| Operation | Input (`?` may be left out) |
| --- | --- |
| `GET /api/v1/effectiveness-checks` | query pending_only? |
| `POST /api/v1/effectiveness-checks/{check_id}` | row_version, effective, observation, signature |
| `GET /api/v1/people-directory` |  |
| `GET /api/v1/qualification-types` |  |
| `POST /api/v1/qualification-types` | code, name, description?, valid_months?, document_id? |
| `GET /api/v1/qualifications` | query user_id?, query current_only? |
| `POST /api/v1/qualifications` | user_id, type_id, evidence, signature |
| `GET /api/v1/qualifications/mine` |  |
| `POST /api/v1/qualifications/{qualification_id}/revoke` | row_version, reason |
| `GET /api/v1/visits` | query on_site?, query date_from?, query date_to? |
| `POST /api/v1/visits` | visitor_name, organisation?, purpose, host_id, areas, badge_no?, health_answers, briefing_given? |
| `GET /api/v1/visits/form` |  |
| `POST /api/v1/visits/{visit_id}/sign-out` |  |

## Platform

| Operation | Input (`?` may be left out) |
| --- | --- |
| `GET /platform/v1/me` |  |
| `POST /platform/v1/mfa` | code |
| `GET /platform/v1/modules` |  |
| `POST /platform/v1/sign-in` | email, password |
| `POST /platform/v1/sign-out` |  |
| `GET /platform/v1/tenants` |  |
| `POST /platform/v1/tenants` | code, name, hosting?, industry?, time_zone?, is_demo?, admin_username, admin_full_name, admin_email |
| `POST /platform/v1/tenants/{tenant_id}/status` | status, row_version, reason |

## Platform console

| Operation | Input (`?` may be left out) |
| --- | --- |
| `GET /platform/v1/adaptations` |  |
| `POST /platform/v1/adaptations` | tenant_id, request_id?, library_id?, template_code?, site_id?, department_id? |
| `GET /platform/v1/adaptations/{adaptation_id}` |  |
| `PATCH /platform/v1/adaptations/{adaptation_id}` | name, purpose?, columns, header?, layout?, instructions?, note?, row_version |
| `POST /platform/v1/adaptations/{adaptation_id}/send` | row_version, message? |
| `POST /platform/v1/adaptations/{adaptation_id}/take-back` | row_version, reason |
| `POST /platform/v1/assignments/{assignment_id}/end` |  |
| `GET /platform/v1/companies` |  |
| `GET /platform/v1/companies/{tenant_id}` |  |
| `GET /platform/v1/companies/{tenant_id}/activity` |  |
| `POST /platform/v1/companies/{tenant_id}/agreements` | number, title, kind, starts_on, ends_on?, signed_by_company?, kept_at?, notes?, status?, row_version? |
| `PATCH /platform/v1/companies/{tenant_id}/agreements/{agreement_id}` | number, title, kind, starts_on, ends_on?, signed_by_company?, kept_at?, notes?, status?, row_version? |
| `POST /platform/v1/companies/{tenant_id}/consultants` | staff_id, purpose, starts_on, ends_on |
| `POST /platform/v1/companies/{tenant_id}/modules/{code}` | allowed, until?, agreement_id?, reason |
| `GET /platform/v1/events` | query before_id? |
| `GET /platform/v1/library` |  |
| `POST /platform/v1/library` | name, purpose?, columns, header?, layout?, instructions?, category, department?, governing_sop?, change_note, row_version? |
| `PATCH /platform/v1/library-versions/{version_id}` | name, purpose?, columns, header?, layout?, instructions?, category, department?, governing_sop?, change_note, row_version? |
| `POST /platform/v1/library-versions/{version_id}/status` | status, note?, row_version |
| `GET /platform/v1/library/{library_id}` |  |
| `POST /platform/v1/library/{library_id}/versions` | name, purpose?, columns, header?, layout?, instructions?, category, department?, governing_sop?, change_note, row_version? |
| `GET /platform/v1/module-use` |  |
| `GET /platform/v1/overview` |  |
| `POST /platform/v1/password` | current, new |
| `POST /platform/v1/preview` | name?, purpose?, columns, header?, layout?, instructions?, adaptation_id? |
| `GET /platform/v1/reports` |  |
| `GET /platform/v1/requests` | query open_only? |
| `GET /platform/v1/requests/{request_id}` |  |
| `GET /platform/v1/requests/{request_id}/files/{file_id}` |  |
| `POST /platform/v1/requests/{request_id}/messages` | message, internal? |
| `POST /platform/v1/requests/{request_id}/plan` | assigned_to?, due_on?, row_version |
| `POST /platform/v1/requests/{request_id}/status` | status, message?, row_version |
| `GET /platform/v1/staff` |  |
| `POST /platform/v1/staff` | email, full_name, role |
| `GET /platform/v1/staff-names` |  |
| `PATCH /platform/v1/staff/{staff_id}` | full_name, role, status, reason, row_version |
| `POST /platform/v1/staff/{staff_id}/reset` | reason |

## Production

| Operation | Input (`?` may be left out) |
| --- | --- |
| `GET /api/v1/production/batches/{record_id}/print` |  |
| `GET /api/v1/production/instruments` |  |
| `GET /api/v1/production/lookups/{name}` |  |
| `GET /api/v1/production/overview` |  |
| `GET /api/v1/production/procedures` |  |
| `POST /api/v1/production/procedures` | subject, document_id |
| `POST /api/v1/production/procedures/{link_id}/end` | reason |
| `GET /api/v1/production/reports` |  |
| `GET /api/v1/production/reports/{code}` | query date_from?, query date_to?, query format? |
| `GET /api/v1/production/samples/{record_id}/certificate` |  |
| `GET /api/v1/production/schedule` | query date_from?, query date_to? |
| `GET /api/v1/production/settings` |  |
| `POST /api/v1/production/settings` | row_version, reason, require_production_review, require_sample_receipt, require_result_instrument |
| `GET /api/v1/production/stability-schedule` | query date_from?, query date_to? |
| `GET /api/v1/production/trends` |  |
| `GET /api/v1/production/trends/{code}/{seq}` |  |
| `GET /api/v1/production/{kind}` | query open_only?, query search? |
| `POST /api/v1/production/{kind}` |  |
| `GET /api/v1/production/{kind}/{record_id}` |  |
| `POST /api/v1/production/{kind}/{record_id}/attachments` | file_id, title |
| `GET /api/v1/production/{kind}/{record_id}/label` |  |
| `POST /api/v1/production/{kind}/{record_id}/{action}` |  |

## Public codes

| Operation | Input (`?` may be left out) |
| --- | --- |
| `GET /api/v1/public/code` | query text |

## Quality

| Operation | Input (`?` may be left out) |
| --- | --- |
| `GET /api/v1/capas` | query mine?, query open_only? |
| `POST /api/v1/capas` | deviation_id?, source_id?, source_ref?, source?, kind, action, owner_id, due_date, effectiveness_criteria, effectiveness_due |
| `GET /api/v1/capas/{capa_id}` |  |
| `POST /api/v1/capas/{capa_id}/cancel` | row_version, reason |
| `POST /api/v1/capas/{capa_id}/implement` | row_version, implementation, evidence_file_id? |
| `POST /api/v1/capas/{capa_id}/replan` | row_version, owner_id, due_date, effectiveness_due, reason |
| `POST /api/v1/capas/{capa_id}/verify` | row_version, effective, result, signature |
| `GET /api/v1/deviations` | query status?, query open_only?, query search? |
| `POST /api/v1/deviations` | title, description, category, department_id?, location?, batches?, occurred_at, discovered_at, immediate_action |
| `GET /api/v1/deviations/form` |  |
| `GET /api/v1/deviations/{deviation_id}` |  |
| `POST /api/v1/deviations/{deviation_id}/cancel` | row_version, reason, signature |
| `POST /api/v1/deviations/{deviation_id}/close` | row_version, comment?, signature |
| `PUT /api/v1/deviations/{deviation_id}/investigation` | row_version, root_cause_method?, root_cause_category?, root_cause?, product_impact?, other_batches?, conclusion?, no_capa_reason? |
| `POST /api/v1/deviations/{deviation_id}/reassign` | row_version, classification, investigator_id, due_date, reason |
| `POST /api/v1/deviations/{deviation_id}/return` | row_version, reason |
| `POST /api/v1/deviations/{deviation_id}/submit` | row_version |
| `POST /api/v1/deviations/{deviation_id}/triage` | row_version, classification, reason, investigator_id, due_date? |

## Quality records

| Operation | Input (`?` may be left out) |
| --- | --- |
| `GET /api/v1/quality/{kind}` | query open_only?, query search? |
| `POST /api/v1/quality/{kind}` |  |
| `GET /api/v1/quality/{kind}/{record_id}` |  |
| `POST /api/v1/quality/{kind}/{record_id}/{action}` |  |

## Quality risk

| Operation | Input (`?` may be left out) |
| --- | --- |
| `GET /api/v1/quality-risk/scales` |  |
| `GET /api/v1/quality-risk/{kind}` | query open_only?, query search? |
| `POST /api/v1/quality-risk/{kind}` |  |
| `GET /api/v1/quality-risk/{kind}/{record_id}` |  |
| `POST /api/v1/quality-risk/{kind}/{record_id}/{action}` |  |

## Reports

| Operation | Input (`?` may be left out) |
| --- | --- |
| `GET /api/v1/reports/reports/{record_id}/pdf` |  |
| `GET /api/v1/reports/{kind}` | query open_only?, query search? |
| `POST /api/v1/reports/{kind}` |  |
| `GET /api/v1/reports/{kind}/{record_id}` |  |
| `POST /api/v1/reports/{kind}/{record_id}/{action}` |  |

## Single sign-on

| Operation | Input (`?` may be left out) |
| --- | --- |
| `POST /api/v1/auth/sso/complete` | code, state |
| `GET /api/v1/auth/sso/link` |  |
| `POST /api/v1/auth/sso/link` | password |
| `POST /api/v1/auth/sso/start` | company_code |
| `GET /api/v1/settings/sso` |  |
| `PUT /api/v1/settings/sso` | issuer, client_id, client_secret?, trust_mfa, enabled, row_version, reason |
| `POST /api/v1/users/{user_id}/sso/unlink` | reason |

## Training

| Operation | Input (`?` may be left out) |
| --- | --- |
| `GET /api/v1/document-versions/{version_id}/questions` |  |
| `POST /api/v1/document-versions/{version_id}/questions` | text, options, correct |
| `GET /api/v1/logbook-library` | query category? |
| `POST /api/v1/logbook-library/{library_id}/import` |  |
| `POST /api/v1/training-records/assign` | user_ids?, department_id?, role_id?, document_id?, course_code?, due_date |
| `GET /api/v1/training-records/attempts/{attempt_id}` |  |
| `POST /api/v1/training-records/attempts/{attempt_id}/mark` | row_version, marks, note? |
| `POST /api/v1/training-records/attempts/{attempt_id}/submit` | answers |
| `POST /api/v1/training-records/attempts/{attempt_id}/void` | row_version, reason |
| `GET /api/v1/training-records/calendar` | query date_from, query date_to |
| `GET /api/v1/training-records/certificate` | query number |
| `GET /api/v1/training-records/competence` |  |
| `GET /api/v1/training-records/documents` |  |
| `POST /api/v1/training-records/documents/{version_id}/impact` | decision, reason, signature |
| `GET /api/v1/training-records/enrolments/{enrolment_id}` |  |
| `POST /api/v1/training-records/enrolments/{enrolment_id}/cancel` | row_version, reason |
| `POST /api/v1/training-records/enrolments/{enrolment_id}/complete` | row_version, signature |
| `POST /api/v1/training-records/enrolments/{enrolment_id}/extra-attempt` | row_version, reason |
| `POST /api/v1/training-records/enrolments/{enrolment_id}/start` |  |
| `GET /api/v1/training-records/history` |  |
| `GET /api/v1/training-records/lookups/{name}` |  |
| `GET /api/v1/training-records/marking` |  |
| `GET /api/v1/training-records/matrix` |  |
| `GET /api/v1/training-records/overview` |  |
| `GET /api/v1/training-records/people` |  |
| `GET /api/v1/training-records/people/{user_id}` |  |
| `POST /api/v1/training-records/people/{user_id}` | row_version, reason, employee_no?, supervisor_id?, job_document_id?, responsibilities?, started_on? |
| `POST /api/v1/training-records/programme-links/{link_id}/end` | kind, reason |
| `GET /api/v1/training-records/programmes/{curriculum_id}` |  |
| `POST /api/v1/training-records/programmes/{curriculum_id}` | row_version, reason, name, description?, kind, objectives?, due_days, refresher_months?, effectiveness_days?, active? |
| `POST /api/v1/training-records/programmes/{curriculum_id}/links` | department_id?, job_title?, course_code?, activity_code? |
| `GET /api/v1/training-records/reports` |  |
| `GET /api/v1/training-records/reports/{code}` | query date_from?, query date_to?, query format? |
| `GET /api/v1/training-records/team` |  |
| `GET /api/v1/training-records/workspace` |  |
| `GET /api/v1/training-records/{kind}` | query open_only?, query search? |
| `POST /api/v1/training-records/{kind}` |  |
| `GET /api/v1/training-records/{kind}/{record_id}` |  |
| `POST /api/v1/training-records/{kind}/{record_id}/{action}` |  |
| `POST /api/v1/training/assignments` | user_id, document_id, due_date |
| `GET /api/v1/training/assignments/{assignment_id}` |  |
| `POST /api/v1/training/assignments/{assignment_id}/cancel` | row_version, reason |
| `POST /api/v1/training/assignments/{assignment_id}/complete` | row_version, answers?, signature |
| `GET /api/v1/training/curricula` |  |
| `POST /api/v1/training/curricula` | code, name, description?, due_days?, effectiveness_days? |
| `POST /api/v1/training/curricula/{curriculum_id}/links` | role_id?, document_id? |
| `POST /api/v1/training/curriculum-links/{link_id}/end` | kind, reason |
| `GET /api/v1/training/matrix` |  |
| `GET /api/v1/training/mine` | query include_done? |
| `POST /api/v1/training/questions/{question_id}/retire` | reason |

## Validation

| Operation | Input (`?` may be left out) |
| --- | --- |
| `GET /api/v1/validation/protocols/{record_id}/report` |  |
| `GET /api/v1/validation/templates` |  |
| `GET /api/v1/validation/{kind}` | query open_only?, query search? |
| `POST /api/v1/validation/{kind}` |  |
| `GET /api/v1/validation/{kind}/{record_id}` |  |
| `POST /api/v1/validation/{kind}/{record_id}/{action}` |  |

## Warehouse

| Operation | Input (`?` may be left out) |
| --- | --- |
| `GET /api/v1/warehouse/lookups/{name}` |  |
| `GET /api/v1/warehouse/lots/{record_id}/label` |  |
| `GET /api/v1/warehouse/overview` |  |
| `GET /api/v1/warehouse/procedures` |  |
| `POST /api/v1/warehouse/procedures` | document_id, subject |
| `POST /api/v1/warehouse/procedures/{link_id}/end` | reason |
| `GET /api/v1/warehouse/reports` |  |
| `GET /api/v1/warehouse/reports/{code}` | query date_from?, query date_to?, query format? |
| `GET /api/v1/warehouse/scan` | query code |
| `GET /api/v1/warehouse/settings` |  |
| `POST /api/v1/warehouse/settings` | row_version, reason, currency?, require_purchase_order, require_requisition, require_sales_order, over_receipt_pct |
| `GET /api/v1/warehouse/stock` |  |
| `GET /api/v1/warehouse/trace` | query ref |
| `GET /api/v1/warehouse/verify` | query gtin, query serial |
| `GET /api/v1/warehouse/{kind}` | query open_only?, query search? |
| `POST /api/v1/warehouse/{kind}` |  |
| `GET /api/v1/warehouse/{kind}/{record_id}` |  |
| `POST /api/v1/warehouse/{kind}/{record_id}/{action}` |  |
