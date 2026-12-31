# Quality modules and command centre: assessment, result and test report

31 December 2026, branch `ux/enterprise-interface`. It continues `01-assessment.md` and `02-result-and-test-report.md`,
which cover the frame, documents, tasks, training and the audit trail. This part covers Home, the search and the
record screens of all other modules.

This is a development test report, not a validation. The changed screens need change control, an impact assessment and
an OQ run by the validation lead before a client uses them. `docs/validation/generated` was not made again.

## 1. What was found and what changed

| # | Before | After |
| --- | --- | --- |
| Q1 | Home showed tasks and document figures only; nobody saw the state of quality without opening each list | Home shows what needs attention, then figures and four charts for quality, production, laboratory, engineering and stock. Each person sees only the areas they may read |
| Q2 | A figure could not be traced to its records | Each figure and alert opens a list of exactly the records it counted |
| Q3 | The search knew documents and screens only | It also finds records by number, name, product or batch, within the person's rights. Enter lists every result |
| Q4 | Record lists had a search box only | Counts by status, filters suited to each kind, sorting and pages. The filter stands in the address, so it can be bookmarked and the Back button keeps it |
| Q5 | A record showed a status word | A timeline: who did each step and when, for whom it waits, and where a record was stopped. A step without a stored name says so |
| Q6 | A CAPA was only a row; its evidence and plan could not be seen in one place | Each CAPA has a page: origin, owner, plan, evidence, effectiveness check, signature. Tasks open it directly |
| Q7 | Long forms in one column (deviation, complaint, return, asset, monitoring point) | Steps with a check page before anything is stored. Short forms stay as they were |
| Q8 | Long lists of people or materials had to be scrolled | Type to narrow the list |
| Q9 | Numbers in a text, such as a CAPA number, could not be followed | They are links. The stored text is unchanged |
| Q10 | A record's history meant searching the audit trail by hand | The record page shows its own history to people with the right to read the audit trail |
| Q11 | Investigators could be changed by the server but not on screen | "Reassign" on the deviation, with the reason the server already asked for |
| Q12 | Tasks did not name their module | Module and screen on each task, and a filter by module |
| Q13 | Red also marked things that are not a problem, such as "GMP critical" | Red now means late, failed or refused |

## 2. What did not change

- No database change. No change to workflow, signature, permission, numbering or audit rules, and no mandatory field
  removed.
- Three reading addresses were added: `GET /overview`, `GET /find` and `GET /capas/{id}`. They run under the same row
  security, permissions and department limits as the lists. No existing address changed.
- No library was added. Every figure is counted from stored records when the page opens; none is estimated.

## 3. Tests

| Check | Result |
| --- | --- |
| Type check and build | Passed |
| Backend suite, all 37 files | 1,123 passed, 0 failed, 2 skipped (they need `numpy` and an S3 server) |
| All 20 browser suites | 900 passed, 0 failed |
| The same with every reply delayed by 200 ms | 900 passed, 0 failed |
| Deviation and CAPA from report to effectiveness check, on the real server and database with the Pharm Dawa demo data | 22 passed, 0 failed, four times in a row. One earlier run, straight after the full browser run, stopped because the server took 10 seconds to answer one change; the change was saved. It was not seen again and its cause is not proven |
| Figures on Home against the number of rows in the list they open, same server, three roles | 21 passed, 0 failed |
| Main screens of each module at 1366, 820 and 390 wide, three roles, same server | No sideways scrolling, script error or failed request on the pages viewed |
| Contrast, names of controls and size of targets on five screens, desktop, tablet and phone (phone in dark colours) | Nothing found |

New suite: `test_command_centre_ui.py` (138 checks), also added to CI. New backend tests: `test_quality.py` 08 to 10.

Speed on a development computer with the demo company, median of 15 requests: figures for Home 50 ms, search 29 ms, tasks 44 ms. The main script
grew from 191 to 208 KB compressed.

### Changes to existing tests

| Suite | Change | Why |
| --- | --- | --- |
| `test_quality_ui`, `test_quality_records_ui`, `test_engineering_ui` | "Continue" through the guided forms; checks added | Long forms have steps |
| `test_experience_ui` | The label of the search box | It now finds records too |
| `test_stream_c2_ui`, `test_personnel_ui` | Task texts without the date | The date stands beside the task, in the company's format |

## 4. Asked for, and not built

| Asked for | Why, and what exists |
| --- | --- |
| Quality risk management | The approved design names it (2.5), but there are no tables or rules for it. It needs its own design. Risk is recorded only inside changes and validation |
| Saving an unfinished report | A half-written GMP record needs rules on ownership and audit first. Closing a filled-in form asks before it discards |
| Attachments on every record | The server stores files for some kinds only, such as CAPA evidence and documents |
| Task priority | Not stored. Tasks are ordered by what is overdue and by date |
| Notification inbox | Not stored. Reminders are worked out from open tasks |
| Named saved filters | A filtered list can be bookmarked; names are not stored |
| Export from every list | Only where the server already offered it |
| Inter typeface | The security policy allows no outside fonts and the font is not bundled; the system font is used |

## 5. Limits and open points

1. Lists of records load at most 500 rows, as before. Counts by status and filters cover the rows loaded, so a company
   with more than 500 records of a kind will see figures on Home that are higher than the list. The list says so when it was cut. Paging on the server is
   the next step.
2. Only Chromium was used. Safari, Firefox, real phones and screen readers were not tried.
3. Signing on the real server was tried for deviations and CAPAs only. Other record kinds were signed against stand-in
   replies and, for the rules themselves, in the backend suite.
4. Figures were tested with one demo company, not with large volumes.
5. Requirements URS-122 to URS-125 were added with proposed risk ratings, for the validation lead to review.
