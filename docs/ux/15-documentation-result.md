# Documentation, SOPs, logbooks and the Ardva console: result and test report

Made on 1 January 2027. The state before is in `14-documentation-assessment.md`; its list of faults (F1 to F8) is used here.
Not committed and not installed anywhere: the development database still stands before these migrations.

Nothing here is a claim of compliance. The regulations named in the requirements register are the source of an idea; whether
one applies, and whether the evidence is enough, is for the company's quality unit to decide.

## 1. Where it stands

| Question | Answer |
| --- | --- |
| Are the 17 requirements built? | Yes, each with its service, screen, database guards and a test. Section 2 names what is partial |
| Do the acceptance journeys of the specification work? | All nine pass, in a browser against the real server and database |
| Does the earlier system still work? | Its tests pass (section 7). The few that were changed are listed there |
| Is the history of companies kept? | Yes. Eleven databases filled by the earlier version were upgraded and compared, every column of every row: no company record differs |
| Is it ready for production? | **No.** Section 9 lists what stands in the way: CI, the operational qualification, a penetration test and a trial with real scans |

## 2. Requirements traceability

The specification speaks of "17 original requirements" without listing them. The numbering is ours (document 14) and **has to be
confirmed**. URS numbers refer to `validation/requirements.csv`, which names the tests of each.

| # | Requirement | Status | What there is | URS | Limits |
| --- | --- | --- | --- | --- | --- |
| 1 | Company identity and sites | Newly implemented | Company, site and department identity with licences, contacts and logo; areas, people in several departments | 214 | |
| 2 | Controlled changes of identity; old records keep the old one | Newly implemented | Proposed with reason and impact, signed by different people, in effect from a date. Issued versions and opened books keep the identity they were made under | 214, 215 | |
| 3 | Identity on the logbook page | Newly implemented | The same page on screen, in the preview and in print | 231 | |
| 4 | Numbers by pattern | Existing but improved | Patterns by company, site or department; no number given twice | 216 | Numbers given before do not change |
| 5 | Format number from the governing SOP | Newly implemented | Taken from the SOP in force; a new version of it opens a review of the format | 230 | Formats made before have no SOP until somebody names one |
| 6 | Printable pages and PDF | Newly implemented | Blank or filled, with numbered print runs and a reason for a second print | 231 | |
| 7 | Ardva console | Existing but improved | Screens at `/console`, five staff roles, assigned companies, agreements, modules, activity | 234 | |
| 8 | Logbook library and adaptation | Existing but improved | 120 logbooks in versions, published by a second person; adaptation on a paper preview; arrives at the company as a draft | 235, 236 | |
| 9 | Logbook requests | Newly implemented | Request, questions and answers, adaptation, the company's own approval | 235 | |
| 10 | Document template designer | Newly implemented | One definition for PDF and Word, three approval steps | 219 | **Word is for drafts only**: an effective document leaves the system as PDF. This control existed before and was kept |
| 11 | QMS settings | Newly implemented | Numbering, approval chains, deadlines, risk scale and stamps, in versions | 215, 216 | |
| 12 | SOP rules | Existing but improved | Editions, annexures, chains, copy requests, receipt, retrieval, lost copies, periodic and index review, deputies, specimen signatures | 217, 220, 221, 223 to 226 | |
| 13 | Access by department and site | Existing but improved | Restricted documents, sharing with departments, refusals recorded | 218, 222 | |
| 14 | The 23 standard forms | Newly implemented | Each prints blank or from its record, as PDF or Word, once the company adopts it; before that the print says "not adopted" | 228 | Titles and order are those of the reference file (`Ad Solutions v3 (redesign preview).html`) |
| 15 | SOP coverage register | Newly implemented | 163 requirements of the reference, counted from the company's own documents | 227 | The count says which documents exist, not that they are good enough |
| 16 | Paper to electronic | Newly implemented | Signed decision by somebody else, page numbers follow without a gap, the paper part stays | 233 | |
| 17 | Scanned pages compared with the format | **Partially implemented** | Table lines and printed identification are compared; four answers; all but a match are set aside for a person | 232 | Tried with prints that were turned, blurred and given handwriting by program. **Not tried with a real scanner or telephone** |

### The 24 deliverables

| # | Deliverable | Status | Where |
| --- | --- | --- | --- |
| 1 | Audit of the existing system | Done | `14-documentation-assessment.md` |
| 2 | Traceability matrix | Done; numbering to be confirmed | Above; `validation/requirements.csv`, URS-214 to URS-236 |
| 3 | Current and proposed architecture | Done | Section 3 |
| 4 | Database and migration changes | Done | Section 4 |
| 5 | API documentation | Done | `docs/api.md`, made from the program |
| 6, 7 | Frontend and backend | Done | Sections 3 and 5 |
| 8 to 15 | Identity, console, library, requests, templates, settings, SOPs, access | Done | Requirements 1 to 13 |
| 16 | 23 standard forms | Done | Requirement 14 |
| 17, 18 | Coverage register, paper to electronic | Done | Requirements 15 and 16 |
| 19 | Scanned pages | Partial | Requirement 17 |
| 20 | Automated tests | Done | Section 7 |
| 21 | Integration report | Done | Section 5 |
| 22 | Security and tenant isolation report | Done for the automated part. **Blocked**: the penetration test needs an independent tester | Section 6 |
| 23 | User documentation | Done | `docs/training/user-guides.md` |
| 24 | Production readiness | Done; the answer is "not yet" | Section 9 |

## 3. Architecture, before and after

| Part | Before | Now |
| --- | --- | --- |
| Configuration of a company | Fields changed in place by an administrator | `core.config_version`: versions that are never edited, changed only through a signed `core.config_change`. Records point to the version they were made under |
| Numbers | One counter for each kind | One function in the database, counters by pattern scope |
| Documents | `docs.document_version` with four signatures | The same states. A chain from the settings adds steps inside review and approval. Documents without a template keep the fixed layout |
| Prints | One layout in the program | The approved template gives parts that both the PDF and the Word writer draw |
| Logbook formats | Columns only | Columns, page layout, instructions and the governing SOP in one versioned template |
| Paper pages | Read and offered for typing | First compared with the approved format, then read. The comparing part can be replaced without changing the module |
| Ardva staff | One right over all companies, API only | Roles and assigned companies, checked by the database; an application of its own at `/console` |

One document register, one signature, one audit trail and one change control, as before. The configuration change is a record of
its own because it holds the exact values before and after; it refers to the change request in Quality management when there is one.

## 4. Database and API

| Migration | Alembic | Brings |
| --- | --- | --- |
| `0036_company_configuration.sql` | `0030` | Identity, settings and templates in versions, numbering, deputies, people in several departments |
| `0037_logbook_formats.sql` | `0031` | Page layout, format numbers, print runs, conversion, comparison of scanned pages |
| `0038_sop_management.sql` | `0032` | Chains, annexures, access, copies, reviews, specimens, coverage, forms, risk assessments |
| `0039_platform_console.sql` | `0033` | Staff roles, agreements, library versions, requests, adaptations |

No table or column is renamed or removed. New columns of tables in use are optional or have a default. Every new company table has
forced row security and the audit trigger. Existing API addresses are unchanged, with two differences in behaviour: once a company
has an approved identity or approved numbering, the direct change of name, address or pattern is refused and points to the
controlled way.

## 5. Integration with the seven modules

| Module | What was joined | Checked by |
| --- | --- | --- |
| Document management | It stays the only register. Templates, formats, forms and coverage point to its documents | Journeys `template`, `procedure`, `sharing`; `test_sop` |
| Quality management | A change request can stand behind a document, format or configuration; a lost copy needs a deviation; forms print from deviations, CAPAs, changes, complaints, recalls, returns and audits; risk assessments are new | `test_sop`, `test_quality`, `test_quality_records` |
| Warehouse | Numbers and identity on prints | `test_supply_chain`, `supply` in the browser |
| Production and laboratory | The same; books of a department carry its identity | `test_production_lab`, `production` in the browser |
| Engineering | Its tree of areas is used for sites and the location of a book | `test_engineering_management`, `engineering_management` in the browser |
| Analytics | Its figures are unchanged | `test_kpi`, `test_reports`, `analytics` in the browser |
| Training | A released version still assigns its training; cadre and departments of a person are used | `test_training_management`, `procedure` |
| Tasks and notices | New steps appear in "Waiting for you" | `test_output_tasks_worker` |

## 6. Security and separation of companies

| Question | Evidence |
| --- | --- |
| Can one company see another's rows? | `test_tenancy.sql` goes through every company table, the new ones included; `test_requests_stay_within_the_company` |
| What can Ardva staff see? | Counts, the approved identity, names of formats, and what the company sends with a request. The console's database role has no right on company tables: `test_platform_console.sql`, `test_console_reads_no_company_record` |
| Can Ardva approve for a company? | No. The database takes an adaptation only as a draft; approval needs a signature of the company's own people |
| Can one person do two steps? | Refused for documents, formats, configuration, library versions, conversions and specimens |
| Can an issued version be edited? | Refused by the database: documents, formats, configuration, opened books |
| Is a refusal recorded? | `ACCESS_DENIED` with person, time and subject |

Findings SEC-009 to SEC-012 in `docs/security.md` are the faults that were corrected. Not done: an independent penetration test, and
a new run of semgrep, trivy and ZAP on this version; those run in CI.

## 7. Tests

| What | Result |
| --- | --- |
| Database, 29 files | 842 checks passed, 0 failed |
| Backend | 2,034 tests passed, 0 failed, 2 skipped (the S3 round trip and the volume run), in 47 files. That includes 1,588 tests that run every named query of the system |
| Browser, 25 suites, desktop and phone width, with a stand-in for the API | 1,417 checks passed, 0 failed. Three steps timed out while the test computer was overloaded; the same two suites passed when they ran alone |
| Nine acceptance journeys in a browser against the real server, database and page reader | All nine passed, on the final version |
| 24 screens of the company and the console opened on the real server | No error |
| Upgrade of 11 databases filled by the earlier version (192 tables, 523 to 1,130 rows each), every old column of every row compared | No company record differs. Two catalogues grew: permissions and standard roles |
| ruff, mypy, `tsc` | No findings |

The journeys are the examples of section 20 of the specification:

| Journey | What is shown |
| --- | --- |
| `identity` | Two sites and their departments; the right identity on each document and book; a change of name leaves issued ones alone |
| `numbering` | Numbers by department and site follow the pattern and are never the same |
| `template` | Designed, sent, approved in three steps; PDF and Word show the same layout |
| `procedure` | An SOP with annexures, its chain, controlled copies and a periodic review |
| `logbook` | Opened under an approved format, printed blank and filled |
| `console` | A member of Ardva's staff adapts a logbook; it counts only after the company's own approval |
| `sharing` | A document of Quality shared with Production; another department is refused |
| `scans` | A right page matches; an old revision, another department, a changed layout and an unreadable page are all set aside |
| `conversion` | Asked for, approved by Quality, continued electronically, the paper part kept |

New: `test_configuration.py`, `test_logbook_formats.py`, `test_sop.py`, `test_console.py`; `test_company_configuration.sql`,
`test_documentation.sql`, `test_platform_console.sql`; `live_journeys.py` with `live_server.py`. All are part of CI, the journeys in a
job of their own.

### Changes to existing tests

| Test | Change | Why |
| --- | --- | --- |
| `test_foundation.sql`, `test_documents.sql` | Five standard roles of the platform instead of four | One new role |
| `test_output_tasks_worker` | The daily round also reports late steps it passed on | New |
| `test_documents_ui`, `test_personnel_ui`, `test_training_ui` | Steps follow the new designer and document page | The screens changed |
| `test_queries_run` | Values for the new queries | It runs every query of the system |
| `test_kpi`, `test_production_lab` (changed in a separate task) | No longer tied to the day of the month or to the year 2026 | They failed on 1 January in the earlier version too |

### Found by testing and corrected

| Finding | Correction |
| --- | --- |
| A company that changed its name before its first print would have shown the new name on documents issued earlier | The name of that time is kept when the first identity takes effect |
| The old Document layout screen still let one person change the company's name on all prints | Refused once an identity is approved; only the footer is set there |
| A periodic review offered "No change needed" before its window, which the system then refused | The button appears when the window opens |
| Text typed in a form was lost when the signature dialog asked for a comment again | The dialog no longer asks twice |
| A right page was not recognised when the book had a title of its own | The printed title starts with the name of the format |
| Right after a draft was saved, a window opened or text typed before the fresh copy arrived was lost | The save window stays until the fresh copy is there |
| A version sent again after a return could not be reviewed by the same reviewer (F7) | Steps are counted by round |

## 8. Limits and open points

1. The numbering of the 17 requirements is ours and needs confirmation.
2. Scanned pages: no real scanner, telephone photo or handwriting was tried. The thresholds (80 and 50 of 100) come from our own
   samples. A company should try its own equipment before relying on a "match".
3. Comparing and reading a page took 12 to 40 seconds on a busy test computer. It runs in the worker, not while a person waits.
4. Blank pages printed after a controlled change of name carry the new name; what was issued before keeps the old one.
5. Requirements URS-214 to URS-236 have proposed risk ratings, for the validation lead to review.
6. Names and addresses of a company are not taken over as an approved identity by the migration. Until the company approves its
   first identity, the old layout is used.
7. Only Chromium was used. Other browsers and screen readers were not tried.
8. Nineteen sub-modules still have no screen (`docs/modules.md`). They are outside this specification.

## 9. Production readiness

| Before going live | Who | State |
| --- | --- | --- |
| CI on the committed version, with the security scans | Ardva | Not done: nothing is committed yet |
| Operational qualification with the new requirements, and the validation package built again | Validation lead | Not done; the package is still that of release 1.4.0 |
| Independent penetration test | Independent tester | Not done (OI-010) |
| Trial of scanned pages with the client's scanner and books | Client and Ardva | Not done (OI-017) |
| Rehearsal of the migration on the client's data | Validation lead | Not done (OI-012) |
| Load on the validation environment | Operations | Not done for the new screens (OI-008) |

### Installing it

1. Back up. Apply the migrations `0030` to `0033` and start the new version of the API, the worker and the web page together.
2. **Everybody who is Ardva staff now becomes super administrator.** Sign in to `/console`, People, and give each the role the job needs.
3. Each company opens Administration, Roles, "Updates to standard roles" and takes the changes.
4. Each company approves its identity first, then the QMS settings, then a document template. Until then everything works as before.
5. Name the governing SOP for each logbook format in use.
