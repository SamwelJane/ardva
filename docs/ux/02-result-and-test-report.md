# Interface change: result and test report

31 December 2026, branch `ux/enterprise-interface`, compared with commit 1dd7715. It answers the assessment in
`01-assessment.md`; W numbers refer to its list of weaknesses.

This is a development test report. It is not a validation: the changed screens need change control, an impact assessment
and an OQ run by the validation lead before a client uses them. The documents in `docs/validation/generated` come from
an earlier OQ run and were not made again.

## 1. Before and after

| # | Before | After |
| --- | --- | --- |
| W1 | The document's text opened in a dialog behind a link | The content stands beside the facts, with sections, zoom, full screen and page buttons. Attached PDFs and pictures are drawn in the page |
| W2 | A status word and buttons | Five steps: who signed and when, who is next. A step without a recorded signature is marked so and gets no tick |
| W3 | The return reason was only in the audit trail | It is on the draft, in the author's tasks and in the reminders |
| W4 | People were offered signatures the server would refuse | The page says why someone else must sign. The server still decides |
| W5 | 100 rows, no filters beyond group, text and review due | Filters for status, type, department and review; sorting; 25 rows a page with the total |
| W6 | Documents found only within a known group | A search box on every page, an "All documents" tab, and search inside effective documents |
| W7 | Status worked out from two columns | One status with colour, icon and word, and the dates |
| W8 | A flat task list on Home | Overdue first, figures that open their records, quick actions the person may do |
| W9 | No breadcrumbs, task count or help | All three, and a menu that can show icons only |
| W10 | One long form, no file | Three steps with a check before anything is stored; a file can be attached |
| W11 | Changes found by eye | Two versions compared line by line. Attached files are not compared, and the page says so |
| W12 | Internal names; dates filtered in UTC | Plain names, a person filter, days in the company's time zone, a link from each version. Stored codes and exports are unchanged |
| W13 | Lists scrolled sideways on a phone | One card for each record in the shared table; some older tables inside records still scroll |
| W14 | Escape threw away a filled-in form | It asks first |
| W15 | Some buttons could be pressed twice | A busy button is disabled in the shared parts and in document, deviation and quality record forms |
| W16 | A technical message when the server was away | The message says the system could not be reached |
| W17 | One tab title for all pages; focus left behind | Each page has its title, and focus moves to it |
| W18 | The matrix could not be searched | Search, tabs by state, and a total for each person |

Two faults were found and corrected on the way: Enter in a dialog field pressed Cancel, and a person without access to a
screen was told that it "is built in phase P2".

## 2. What did not change

- No database change, and no change to workflow, signature, permission or audit rules.
- No screen or function was removed. Every area in section 2 of the assessment is still in the menu, and its browser
  suite passes.
- The API only gained reading: filters, sorting and a total on `GET /documents`, `GET /documents/summary`, the return
  reason on a draft and in the tasks. All run under the same access rules.
- Reading on screen does not call the print address, so the audit trail still counts only real prints.

One new dependency: `pdfjs-dist` (Apache 2.0), loaded only when a PDF is shown. The security policy allows no frames, so
the browser's own PDF reader cannot be used. The policy was not loosened.

## 3. Tests

| Check | Result |
| --- | --- |
| Type check and build | Passed |
| Backend suite, all 37 files | 1,106 passed, 0 failed, 2 skipped (they need `numpy` and an S3 server) |
| Existing 18 browser suites, desktop and phone | 664 passed, 0 failed (652 before; 12 checks added) |
| New browser suite, desktop and phone | 90 passed, 0 failed |
| All 19 suites again with every reply delayed by 200 ms | 754 passed, 0 failed |
| Accessibility scan (axe-core 4.14, WCAG 2.2 A and AA rules and good practice) | 28 page views, light and dark, desktop and phone: nothing found in the final build. Five small findings of the first scan were corrected |
| Screen sizes 1366, 1024, 768 and 390 wide | No page viewed scrolls sideways |
| Speed on a development computer, demo company, median of 5 loads | Home 0.35 s, register 0.35 s, a document 0.36 s. The main script grew from 168 to 191 KB compressed; the PDF part (134 KB and its worker) loads only when a PDF is shown. Loading times before the change were not measured |

The new suite, `test_experience_ui.py`, covers the menu, search, tasks, reminders, register, viewer, comparison, file
attachment, audit filters, server failures and missing permissions. It runs under the security policy of
`deploy/nginx/ardva.conf`.

### Changes to existing tests

| Suite | Change | Why |
| --- | --- | --- |
| `test_documents_ui` | The four signatures are given by four people; before, one person gave all four | The page no longer offers steps the server refuses |
| `test_documents_ui` | Five tabs instead of four; steps through the new-document form; a reply for the summary address | New parts of the page. Checks were added, none removed |
| `test_quality_records_ui` | One place name | The status now stands beside the title |
| `test_reports_ui` | "Review" and "Approve" are matched exactly | The account button now carries the person's name, such as "Report Reviewer One" |

## 4. Limits of this testing

- The browser suites use stand-in replies. The real server and demo company were only viewed: no document was signed,
  created or uploaded there, so those steps still need a walk through on a test system.
- Only Chromium was used. Safari, Firefox and real phones were not tried.
- The accessibility scan is automatic and covered a sample of pages. Nobody has tried the pages with a screen reader.
- The register was tested with 60 stand-in documents and the demo company's 24, not with thousands.

## 5. Open points

1. `GET /api/v1/files/{id}` checks that the person belongs to the company, not that they may read the record the file
   belongs to. This was so before. With files now easier to attach to documents, it deserves its own change.
2. The person filter of the audit trail appears only for people who may already read the list of names.
3. Not built, because the system holds no data for it: document owner, named reviewers, related documents, a history of
   completed tasks, a stored notification inbox (section 6 of the assessment).
4. Requirements URS-118 to URS-121 were added with proposed risk ratings, for the validation lead to review.
