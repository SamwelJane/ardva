# Interface assessment (before the change)

Made on 31 December 2026 from commit 1dd7715, by reading all frontend code and the documents, tasks, training, audit and
files API, running the 18 browser suites (all passed) and viewing the Pharm Dawa demo company as four people: head of QA,
document controller, granulation operator and administrator.

## 1. How it is built

| Part | Finding |
| --- | --- |
| Frontend | React 19 and TypeScript, bundled by esbuild into one script and one style sheet. No interface library; its own small router |
| Security policy | `default-src 'self'`: no outside fonts, scripts or images, no inline styles, no frames. The API sends `X-Frame-Options: DENY`, so a PDF cannot be shown in a frame |
| Data | Each screen reads the API; nothing GMP-relevant is kept in the browser |
| Access | The server checks every permission, some limited to a department. The screens hide what a person cannot do |
| Signatures | One dialog; password, and authenticator code where required, every time |
| Record screens | About 30 record types share one list page and one record page (`QualityRecords.tsx`), described by specification files |

## 2. Feature inventory

Everything here must still work after the change.

| Area | Screens and features |
| --- | --- |
| Sign-in | Password, authenticator set-up and code, badge and PIN, forced password change, company account (SSO), idle warning, sign out |
| Home | Waiting-for-you list (about 45 kinds of task), module tiles, quick links |
| Documents | Four groups, search by number or title, review-due filter, new document, new version, edit draft with a reason, submit, review, approve, release now or later, return with a reason, retire, PDF, Word (drafts), version viewer, signatures, controlled copies (issue, print, retrieve), assessment questions |
| Logbooks | Templates, designer, standard library, approval, new version; open, enter, verify, correct, close; paper pages: upload, read, transcribe, check, return |
| Training | My training, reading, assessment, read-and-understood signature, training record PDF, curricula, matrix, qualifications, effectiveness checks, visitors |
| Quality | Deviations, CAPAs, change control, complaints, returns, recalls, suppliers, audits, management reviews |
| Warehouse, production, laboratory | Materials, lots, dispatches, pack check, master batch records, batches, specifications, samples, OOS, OOT, stability, methods, process trends |
| Engineering | Assets, calibration, qualification, work orders, reliability, monitoring, cleaning, pest control, waste |
| Analytics | Ten dashboards, KPI catalogue and detail, targets, numbered reports, systems, validation plan, protocols, runs, test deviations, AI register, integrations, imports, migration |
| Administration | People, roles, sites and departments, security settings, single sign-on, module switches, numbering, support access, document layout |
| Audit trail | Filters, old and new values, reasons, integrity check, export (JSON, CSV) |

## 3. Strengths to keep

- Plain wording, and a status always in words, never colour alone.
- One signature dialog that states who signs, what and with which meaning.
- One record page for about 30 record types: improving it improves them all.
- The menu, sub-module numbers and `docs/modules.md` come from one list.
- Labelled fields, visible focus, dark theme, reduced motion.

## 4. Weaknesses

| # | Finding | Kind | Effect |
| --- | --- | --- | --- |
| W1 | The document page does not show the document. Its text is in a dialog behind a link on the version number | Redesign | Reviewers sign without the content in view |
| W2 | The steps of a version are not shown. A person sees a status word and buttons, not who signed, who is next or what remains | Redesign | Unclear workflow |
| W3 | The author never sees why a version was returned. The reason is only in the audit trail | Redesign, small API addition | Rework without the reason |
| W4 | The review and approve buttons are offered to people the server will refuse because they wrote the version or signed an earlier step. They learn this after typing their password | Redesign | Wasted steps, confusion |
| W5 | The register has no status, department or type filter, no sorting and no paging. It asks for 100 rows and gives no sign that more exist | Redesign, small API addition | Documents past the first 100 of a group are only found by search |
| W6 | A document in another group cannot be found without knowing its group. No global search | Redesign | Slow finding |
| W7 | The register does not show effective dates or a single clear status | Redesign | Status is worked out from two columns |
| W8 | Home gives no picture of the documents, and lists every task alike, overdue or not | Redesign | Nothing is prioritised |
| W9 | No breadcrumbs, no count of waiting tasks away from Home, no help | Redesign | People lose their place |
| W10 | A new document is one long form, and an existing Word or PDF file cannot be attached although the API and the signature support it | Redesign | Text must be retyped |
| W11 | No way to compare two versions | Redesign | Changes found by eye |
| W12 | The audit trail shows internal names (`core.app_user`, record ids) and cannot be filtered by person although the API can. Dates are filtered in UTC but shown in the company's time zone | Redesign | Hard to investigate; events near midnight fall on the wrong day |
| W13 | Lists on a phone scroll sideways; the status column is off the screen | Redesign | Status not seen |
| W14 | Escape closes a filled-in form without asking | Minor | Work lost |
| W15 | A busy button can still be pressed when the page also sets `disabled`, and some save buttons never show that they are working | Minor | Double submissions possible |
| W16 | When the server cannot be reached, a technical message appears | Minor | A person cannot tell whether their work was saved |
| W17 | The browser tab always says "Ad Solutions", and the keyboard focus stays on the old link after moving to a page | Minor | Poor for screen readers and several tabs |
| W18 | The training matrix cannot be searched or filtered, and shows no totals per person | Minor | Managers count by hand |

## 5. Improvement matrix

| Area | Change | Answers | Risk |
| --- | --- | --- | --- |
| Design system | Navy, green and grey palette; status colours by the brief; icons beside words; shared data table, stepper, breadcrumbs, skeletons | W7, W13 | Low |
| Shell | Collapsible sidebar with icons, search, reminders, tasks, help, breadcrumbs, page titles | W6, W9, W17 | Low |
| Home and My tasks | Document figures from the records, tasks by urgency, quick actions by permission | W8 | Low |
| Register | Filters, sorting, paging, all groups, search inside effective documents | W5, W6, W7 | Medium: read-only API additions |
| Document page | Content beside the facts, steps with who signed, return reason, comparison | W1 to W4, W11 | High: next to signed steps. No rule changes |
| New document | Three steps, file attachment, check before creating | W10 | Medium |
| Audit trail | Plain names, person filter, company time zone, link from a document | W12 | Medium: display and filters only |
| Forms | Ask before discarding, no double submission, honest connection message | W14 to W16 | Low |
| Training | Reading view, matrix filters and totals | W18 | Low |

## 6. What the brief asks for that the system has no data for

These are not shown, because showing them would mean inventing data.

| Asked for | What exists instead |
| --- | --- |
| Document owner | An owning department, and the author of each version. Both are shown |
| Named reviewers chosen at creation | Steps belong to roles. The screens say which role signs next |
| Related documents | No relation is recorded |
| A history of a person's completed tasks | Only completed training is available to the person |
| A stored notification inbox | Reminders are worked out from open tasks, so they can never disagree with the records |
