# The whole platform: audit, problems found and plan

Made on 1 January 2027, before the change that `19-platform-ux-result.md` describes. Every screen each of six people can open was
opened in the running application (head of quality, administrator, production, engineering, warehouse, training) at 1440 pixels,
and the head of quality's screens also at 390. 161 distinct screens were measured: headings, tables, rows, charts, filters,
actions, length, overflow, time to settle and error messages. The full list with a score for each is in
`17-page-inventory-and-scores.md`.

## 1. What already worked and was kept

Seven earlier rounds (documents 01 to 15) left a sound base: one component set, one table, one chart family, record lists with
counts by status, filters in the address, a stepper and a next step on every record, task lists, reminders, phone layouts that turn
rows into cards, and figures that the server counts. No page was wider than the screen at either size. This work therefore changes
the shared parts and the places where a fault was measured. It does not redraw pages that work.

## 2. Problem register

| No | Problem | Where | Severity | Done? |
| --- | --- | --- | --- | --- |
| P1 | Identity was navy and green; the brand is electric blue, black and white. Many colours were written into the styles instead of taken from one place | Everywhere | High | Yes |
| P2 | A company could not have its own look. There was no place to keep it, no check and no screen | Platform | High | Yes |
| P3 | The menu offered screens the server refuses: an administrator without the right to read documents saw 11 document screens, each an error, and each visit wrote a refusal into the audit trail | Documents, Administration | High | Yes |
| P4 | Home said "Nothing is overdue" while a work instruction was 17 days past its periodic review | Home | High | Yes |
| P5 | Charts on Home showed figures but did not open the records behind them | Home | Medium | Two of four; see section 5 |
| P6 | A change in a percentage was written as "Up 1%" when it was one point, with no word on whether that is better or worse | Dashboards | Medium | Yes |
| P7 | Month and department were lost on Back from a figure; there was no way to see only the figures that missed their target | Dashboards | Medium | Yes |
| P8 | Company identity and QMS settings showed a bare error to an administrator whose role is older than the permission | Administration | Medium | Yes: says what is missing and where to add it |
| P9 | The audit trail was 36,591 pixels long for 100 events; People 4,954 and Roles 6,595 | Administration | Medium | Yes: now 12,805, 2,625 and 3,740 |
| P10 | Cards stood alone on a second row | Home, overviews | Low | Yes, except groups of seven |
| P11 | Long lists could not be searched | Roles, copies, forms, index, refusals, numbering, data sources | Medium | Yes |
| P12 | A page that does not exist had no heading, so a screen reader had nothing to land on | Platform | Medium | Yes |
| P13 | Opening Document layout writes a record when none exists. A page that is only read should not write | Server, `ensure_layout` | Medium | **No.** It is behaviour of the server and is left for a decision |
| P14 | Intelligence home needed about 14 seconds on a busy computer | Data analytics | Medium | **No.** Needs work on the server |

## 3. Assessments

**Navigation.** Modules follow the approved design and one list makes the menu, the overview pages and `docs/modules.md`. Long menus
fold. The fault was permissions (P3), not structure.

**Components.** Buttons, fields, dialogs, chips, tables, steppers, empty and loading states come from one place. People, Roles and
Record numbering had tables of their own and now use the shared one. A few short settings tables remain plain.

**Dashboards.** Figures have value, unit, period, target and state in words, and open their records. Chart types fit their data. What
was missing is P5 to P7.

**Accessibility.** Contrast, names of controls and target size are checked by the browser suites on the main screens and now on all
161. Nobody who uses a screen reader has tried the system.

**Responsive.** No overflow at 390, 768 or 1440.

**Branding.** The controlled identity on documents (document 15) existed and is separate on purpose: it is a signed, versioned part of
the quality system. The look of the workspace did not exist.

## 4. Roadmap

| Phase | Content | State |
| --- | --- | --- |
| 1 Audit | Inventory, measurements, this register | Done |
| 2 Design standard | One set of variables; `18-design-system-and-branding.md` | Done |
| 3 Redesign | P1 to P12 | Done |
| 4 Functional validation | Browser suites, journeys on the real server, database and service tests | Done on a developer's computer; CI has to confirm it |
| 5 Visual check | All screens photographed again, desktop, tablet and phone | Done by the author; nobody else has looked yet |
| Next | The items of section 5, trial with users of each department, P13 and P14 | Open |

## 5. What the server would have to give

None of these was worked around in the browser. Each is a small addition that changes no existing answer.

| Wanted | Missing today | Proposal |
| --- | --- | --- |
| Open "Recurring deviations" and root causes from the chart | The list of deviations does not say the root cause category | Add `root_cause_category` to the rows of `GET /deviations` |
| Open "CAPAs done" by month | The list has no month of completion and verification | Add `implemented_at` and `verified_at` to the rows and a month filter |
| Open any dashboard panel | Panels carry counts, not the records counted | Let each panel name the records of each bar, as the KPIs already do |
| Saved filters for a person | Saved views exist for analytics only | Use `analytics.saved_view` as the pattern. Personal arrangement of cards is not advised yet: two people looking at the same dashboard should see the same figures |
