# SOP management: result and test report

Made on 1 January 2027. The state before, the gaps and the design are in `20-sop-management-assessment.md`.
Built on commit 3d0bbf5. In the working tree, not committed.
Applied to the development database on this computer; not installed anywhere else. The pictures come from a test company on the real application, with the real
library; its people, documents and the "test edition" of a guideline are made up for the test.

Nothing here is a claim of compliance. Whether a regulation applies, and whether the evidence is enough, is for the
company's quality unit to decide.

## 1. Where it stands

| Question | Answer |
| --- | --- |
| Does it work? | Yes: every screen was walked on the real server and database, with real signatures |
| Was the DMS rebuilt? | No. Documents, their life cycle, templates, copies and reviews are the same records and the same code |
| Were existing records kept? | Yes. A register filled before the change was upgraded: every line stayed, and its audit trail still verifies |
| Do rules change? | **Yes, four. They are in section 2 and need your agreement** |
| Is it ready for production? | **No.** Section 10 lists what is left |

## 2. Rules that change

| # | Before | Now | What a company notices |
| --- | --- | --- | --- |
| 1 | A document counted as covering a required SOP as soon as it was named and in use | A signed decision must also say that it covers | **The percentage falls on the day of the upgrade.** Lines with an SOP in use show "In use, to be confirmed" until somebody signs |
| 2 | "Does not apply" was a tick box with a reason | A signed decision with a reason | Marks made before stay in force, and are shown as "Carried over, not signed". The overview counts them |
| 3 | Both could be overwritten | A decision is never edited or deleted. It is ended, with a reason and a signature, and a new one is made | The history of a line stays readable |
| 4 | Lines taken from the library for work the company does not do came in as not applicable, without a signature | Taking them is signed once, and that signature stands on each of them | One password when the library is taken over |

Who may decide has not changed: the permission `docs.manage`, held by the roles QA release and document controller.

## 3. The screens

| Screen | Picture |
| --- | --- |
| Coverage overview, by topic and by SOP | [by topic](sop-screens/01-coverage-overview.png), [by SOP](sop-screens/02-coverage-overview-by-sop.png), [telephone](sop-screens/18-phone-overview.png) |
| Coverage register | [topics](sop-screens/03-register-topics.png), [SOPs, searched by reference](sop-screens/04-register-sops.png), [telephone](sop-screens/19-phone-register.png) |
| A required SOP | [to be confirmed](sop-screens/05-line-panel.png), [the signature](sop-screens/10-signing.png), [covered](sop-screens/11-line-covered.png) |
| Regulatory references | [list](sop-screens/06-references.png), [one reference](sop-screens/07-reference-detail.png), [recording a check](sop-screens/12-record-check.png), [telephone](sop-screens/20-phone-references.png) |
| Impact of a changed regulation | [decisions](sop-screens/14-impact.png), [change request](sop-screens/13-change-request.png), [closed and signed](sop-screens/15-impact-closed.png) |
| SOPs by department | [desktop](sop-screens/08-departments.png), [telephone](sop-screens/21-phone-departments.png) |
| Writing an SOP | [new document](sop-screens/16-new-document.png), [the writer](sop-screens/17-writer.png) |
| The page of an SOP | [document](sop-screens/09-document.png) |

![Coverage overview](sop-screens/01-coverage-overview.png)

## 4. Preserved

Document life cycle and its signatures, separation of duties, approval chains, sending back, templates and their approval,
numbering, annexures, PDF and Word, controlled copies, periodic reviews and extensions, index, specimen signatures, sharing
and restricted documents, retirement, notifications, audit trail, separation of companies, training, quality events, and the
library of 163 topics, 269 SOPs and 10 departments.

## 5. Improved

| Part | How |
| --- | --- |
| Coverage register | Overview apart from the register; every figure opens the records it counts; search by reference; a panel for each line; count by topic or by SOP |
| New document | The required SOP is chosen in the form; a title already in use is pointed out |
| Writer | Numbered sections, required ones marked, a list of what is still empty, the regulations to answer, put into References with one button |
| Page of an SOP | Approval date beside effective date; coverage and regulations; training and quality events |
| My tasks | Coverage to confirm; assessments to close |
| A fault found on the way | On a slow line, "Create draft" could be pressed before the templates had arrived, and the draft was made without the company's template. It now waits. This was there before |

## 6. New

Regulatory references with recorded checks; impact assessment with change request and signed closing; signed coverage
decisions with history; SOPs by department; deviations, CAPAs and changes linked to an SOP; on the page of an SOP, training
assigned, completed, competence and authorisation, each on its own.

## 7. Code, database and API

| Layer | Change |
| --- | --- |
| Database | `db/sql/0041_sop_experience.sql` (Alembic `0035_sop_experience`). New: `platform.regulation`, `platform.sop_citation`, `docs.sop_decision`, `docs.regulation_check`, `docs.regulation_impact`, `docs.regulation_impact_item`, `docs.document_event`, each of the company's tables with row-level security, audit and guards. `docs.sop_requirement` loses `applicable` and `not_applicable_reason`; their content moves to `docs.sop_decision` first. There is no downgrade: restore from backup |
| Service | `services/sop_register.py`, `db/queries/sop_register.sql`. The former code for coverage is taken out of `services/sop.py`, so there is one way to do each thing |
| API | `/api/v1/sop/…`: coverage, one line, its decisions, end of a decision, export, references, checks, impacts (decide, change, close), department-sops, the context and events of a document. **`PATCH /coverage/{id}` no longer takes `applicable`, `not_applicable_reason` and `document_id`**: an outside client that sent them must use the decisions. Listed in `docs/api.md` |
| Screens | `Coverage.tsx` replaced; new `SopReferences.tsx`, `SopDepartments.tsx`, `SopLinePanel.tsx`, `SopContext.tsx`, `SopParts.tsx`; changed `DocumentWriter.tsx`, `NewDocument.tsx`, `DocumentPage.tsx` |
| Requirements | URS-240 to URS-246 in `validation/requirements.csv`, each with its tests |

**The nine rules of the brief.** Each is held by the database as well as the service, and tested.

| Rule | Where |
| --- | --- |
| One open decision for a required SOP | unique index on `docs.sop_decision` |
| Signed by the person signed in, with a reason | `sop_decision_guard`; a wrong password signs nothing |
| Not edited or deleted; ended with a reason | `sop_decision_guard`; no right to delete |
| A retired document does not cover | refused when signing; a document retired later turns the line to "No SOP yet" |
| Every change is audited | audit triggers |
| Companies do not change the library; companies are apart; department access holds | rights, row-level security, `docs.may_read` |

## 8. Tests

Run on 1 January 2027 on a developer's computer, on PostgreSQL 16.

| What | Result |
| --- | --- |
| Backend, 48 test files, with the real password hash | 2,080 passed, 2 skipped (they need an S3 server and numpy), none failed. `test_supply_chain` could not make its database in time while other tests ran beside it, and passed when run by itself |
| of these, new: `test_sop_register` | 16 passed |
| Database, 30 suites | 873 passed, none failed |
| of these, new: `test_sop_experience` | 31 passed |
| Browser with a stand-in API, 28 suites | 1,664 passed, none failed |
| of these, new: `test_sop_management_ui`, desktop and telephone | 86 passed |
| Journeys on the real server and database | All 9 passed, with the SOP from first draft to its second edition |
| The new screens on the real server, with the whole library | Walked by script: signature refused and accepted, a check, an assessment of 13 SOPs, its change request, its signed closing, a draft from a template. No script errors |
| Upgrade of a restored backup of the development database | All 229 tables compared row by row: nothing changed but the version mark |
| The running development application after the upgrade | Home, tasks and every new screen opened as QA release of Pharm Dawa; no errors |
| Upgrade of a register filled before | Every line kept, decision carried over, audit chain verifies |
| Alembic 0034 to 0035; configuration record | Applied; the record matches the database |
| `ruff`, `mypy`, TypeScript | Clean |

**Speed.** The register of 269 SOPs took 2 to 7 seconds to load while two test runs kept the computer at its limit. Its
database queries took 0.4 seconds of that. It has not been measured on a quiet or production-like server.

Not run: CI, a load test, a screen reader, and a validated environment.

## 9. To start using it

1. Apply migration 0041 (`alembic upgrade 0035_sop_experience`). Take a backup first: there is no way back without one.
2. **A company made before migration 0038 has nobody who may keep the register.** Its administrator opens Administration, Roles,
   "Updates to standard roles", and takes the changes for Document management. That adds `docs.manage` to QA release and
   Document controller. On the development database this is still to be done for Pharm Dawa; the Demo Company has neither role yet.
3. That person opens the SOP coverage register, presses "Take from the library", says which kinds of work the company does, and signs.

## 10. Left to do

| # | What | Why it matters |
| --- | --- | --- |
| 1 | Agreement to the four rules of section 2, and a word to companies before the upgrade | Their percentage will fall until the decisions are signed |
| 2 | Somebody in regulatory affairs looks up all 43 references that have an edition | They all stand at "Pending verification". We did not look up editions, so the system does not claim one. Ten citations name only a body and no text, and two name a company document |
| 3 | The library says 55 references and 542 citations; the brief says 51 and 354 | We counted what is in the library. If there is another list, it has to be compared |
| 4 | Who is to hold both `docs.manage` and `change.propose` | One person needs both to raise the change request from an assessment. Others see a note saying so |
| 5 | Operational qualification of URS-240 to URS-246 on a committed release | The tests are not the company's validation |
| 6 | Ideas for later: reminders to check a reference again; signing several confirmations at once; showing the regulations to the reviewer beside the text | Not built, and no screen pretends they are |
