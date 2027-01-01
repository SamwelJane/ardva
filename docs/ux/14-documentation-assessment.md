# Documentation, SOPs, logbooks and the Ardva console: assessment (before the change)

Made on 1 January 2027 from commit 8c1fb64 and the uncommitted work beside it, by reading the schema (`db/sql/0002` to
`0035`), services, API, screens and tests, and by running them. The result is in `15-documentation-result.md`.

Regulations are named as the source of an idea. Whether one applies is for the company's quality unit to decide. Nothing
here is a claim of compliance.

## 1. The seventeen requirements

The specification speaks of "17 original requirements" and groups them in phases (1 to 6, 7 to 9, 10 to 13, 14 to 17), but
does not list them. The list below follows that grouping. **The numbering is ours, and should be confirmed** against the
original if it turns up.

| # | Requirement | Before the change | What was missing |
| --- | --- | --- | --- |
| 1 | Company identity: legal and trading name, registration, licences, addresses, contacts, logo, sites | Partial | Only a name, and sites with a code and address. No licences, logo or contact details |
| 2 | Identity is changed under control; old records keep the old identity | Missing | One administrator could rename a site or department at once, also on records made before |
| 3 | The logbook page carries the identity of company, site and department, equipment, location, page and format number | Missing | The screen showed the number, title and location |
| 4 | Logbook and document numbers by pattern, per company, site or department | Partial | One counter for each kind; no site or department in the number |
| 5 | The format number comes from the governing SOP; a new SOP version has the format reviewed | Missing | No link between a template and its SOP |
| 6 | Printable pages and PDF of a logbook, in the approved layout | Missing | No print of any kind |
| 7 | Ardva platform console with staff roles | Partial | An API for five actions, without screens; one kind of staff |
| 8 | Logbook library with versions, and adaptation for one company, which the company approves | Partial | 120 logbooks, one version each, imported as they were |
| 9 | Companies ask Ardva for logbooks, and follow the request | Missing | |
| 10 | Template designer for documents; the same layout for PDF and Word | Missing | One fixed layout, changed by one person |
| 11 | QMS settings in one place, with versions and approval | Missing | Numbering and a few deadlines, on separate screens |
| 12 | SOP rules: editions, annexures, approval chains, issue and retrieval, copy requests, index review, periodic review, deputies, specimen signatures | Partial | The life cycle with signatures and controlled copies worked. The rest was missing |
| 13 | Access to documents and logbooks by department and site; refusals are recorded | Partial | A role could be limited to one department. No sharing, and no record of refusals |
| 14 | The 23 standard forms as controlled resources | Missing | Sixteen of them had their data in the system, without the form |
| 15 | SOP coverage register | Missing | Named in the module plan as 1.11, without a screen |
| 16 | Controlled change from paper to electronic | Missing | Paper pages could be typed in, but a book never formally moved |
| 17 | Scanned pages are compared with the approved format | Missing | Any picture was accepted and read |

## 2. What works and stays

The document life cycle (draft, review, approval, release, retirement) with four signatures by four people, controlled copies,
read-and-understood training started by a new version, electronic entries with a second person's check, corrections that keep
the first value, paper pages typed in and checked against the picture, change control, deviations and CAPA, the audit trail
with its chain of checksums, separation of companies by row-level security, and every address, API path, number, state
and existing test.

## 3. Faults found in existing controls

| # | Finding | Effect | Priority |
| --- | --- | --- | --- |
| F1 | The name and code of a site or department are changed by one person and at once | Records made before show a name that did not exist then | Critical |
| F2 | A logbook template becomes effective with one signature, and nothing ties it to an SOP | Formats drift away from the procedure | High |
| F3 | The document layout is changed by one person without a version | Nobody can show which layout was approved when | High |
| F4 | The review date of a document is shown, and nothing follows when it passes | Overdue reviews are not noticed | High |
| F5 | A refused attempt leaves no trace | Attempts at what is not allowed cannot be seen | Medium |
| F6 | Any picture uploaded as a page is read and offered for typing | A page from another book or an old revision can enter the record | Critical |
| F7 | A version that was returned and sent again could not be reviewed by the person who reviewed it before | The document is stuck, and people ask a colleague to sign | High |
| F8 | All Ardva staff have the same rights | More access than the job needs | High |

## 4. Screens, tables and workflows that exist

| Part | Tables | Screens |
| --- | --- | --- |
| Organisation | `platform.tenant`, `core.site`, `core.department`, `core.app_user`, `core.role` | People, Roles, Sites and departments, Record numbering, Security settings |
| Documents | `docs.document`, `document_version`, `controlled_copy`, `layout` | Documents, document page, Document layout |
| Logbooks | `logbook.template`, `logbook`, `entry`, `paper_page`, `platform.logbook_library` | Logbooks, logbook page, templates, paper page |
| Quality | `quality.*` | Deviations, CAPA, changes, complaints, returns, recalls, audits, suppliers, management reviews |
| Ardva staff | `platform.staff`, `staff_session`, `platform_event` | None |

## 5. What the new parts depend on

| New part | Uses | Why not something new |
| --- | --- | --- |
| Controlled configuration | `quality.change_request`, `core.e_signature`, the audit trail | There is one change control, and one signature |
| Approval chains, annexures, templates | `docs.document_version` and its states | A chain adds steps inside review and approval; the states stay |
| Formats and prints | `logbook.template` and its versions | The layout becomes part of the template |
| Coverage register | `docs.document` | It points at documents, and keeps no second status |
| Forms | The records of the seven modules | A form is a print of the record, or a blank; never a second register |
| Conversion, scans | `logbook.logbook`, `logbook.paper_page` | Same book, same pages |

## 6. Technical risks

| Risk | Measure |
| --- | --- |
| The DMS is in use, and a change of schema could break it | New columns may be empty; no column is renamed or removed; old documents without a template keep the fixed layout |
| Somebody takes an edited name for history | Each controlled record keeps the identity it was made under, in the database |
| PDF and Word drift apart | Both are made from the same template definition and the same parts |
| A scan is accepted that should not be | Below the threshold a page is set aside, and a person decides. What the reader proposes never becomes a record by itself |
| Ardva staff reach into a company | The console's database role has no right on any company table. An adaptation arrives as a draft, and the company's approval is checked by the database |
| Many screens at once | The same tables, forms, signature dialog and record pages as the rest of the system |

## 7. Order of work

Foundation (identity, versions of the configuration, organisation); logbook pages; SOP management with forms and coverage;
Ardva console, library and requests; integration; tests; documents. Each step has its own migration, `0036` to `0039`.
