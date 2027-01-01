# Data analytics: assessment and gap analysis (before the change)

Made on 31 December 2026 by reading the module's schema, services, API, screens, tests and the demo year. The result is
in `07-analytics-result.md`.

Regulations are named as the source of an idea. Whether one applies depends on the company's licence, market and use of
the system; that decision belongs to its quality unit. Nothing here is a claim of compliance.

## 1. What exists

| Screen | Purpose and main functions | Data | Who | State |
| --- | --- | --- | --- | --- |
| Ten dashboards (Executive, Quality, Manufacturing, Laboratory, Engineering, Maintenance, Reliability, Validation, Warehouse, AI) | Headline KPIs, four month charts, panels, lists of records needing attention; period and department filters | Records of all modules through one KPI engine | `analytics.read` | Work. The AI dashboard has no panels. The executive dashboard asked the database 513 questions each time |
| KPI catalogue | 63 KPIs with calculation, unit, target, dashboards | KPI definitions | `analytics.read` | Works, but shows no value, state or owner |
| KPI page | Figure, 12 months, records counted, target and its history; signed target change | KPI engine | Read; `kpi.target` to change | Works |
| Numbered reports RPT-512 to RPT-515 | Prepared, reviewed and approved by three people; frozen figures; revisions; print | KPI engine, open records | `report.*` | Work. Nothing shows which months have none |
| Computerised systems, data integrity | Register, periodic reviews, audit trail reviews, ALCOA+ assessments, signed | `gov.*` | `system.*`, `quality.approve` type grants | Works |
| Validation master plan, protocols, test deviations | Plan, client PQ run, evidence, signed report | `gov.vmp_item`, `val.*` | `analytics.read`, validation lead | Work |
| AI register | Intended use, GMP use, human review, validation, approval, monthly drift | `gov.ai_*` | `ai.manage`, QA | Works |
| Integrations | API keys, webhooks, notification rules, sent messages | `integration.*` | `integration.manage` | Works |
| Imports, migration loads | CSV orders and results; rehearsal, approval and load of old data | `gov.import_run`, `migration.run` | `integration.import`, `migration.*` | Work, but the file must be pasted; rejected rows cannot be downloaded |
| Management reviews, Process trends | Kept in Quality and Production; linked from this menu | their own tables | their permissions | Work |

**Journey today.** A reader opens one dashboard after another to find what is wrong. A tile leads to the KPI, the KPI to
its records. That last step is strong. What is missing is everything before it (what changed, where to look first) and
around it (who owns the figure, can it be trusted, what comes next).

**What must stay.** The 63 calculations and their names, the target history, month-end values, the report numbers and
their three signatures, signed validation and AI records, permissions, all addresses and API paths, and the
reconciliation test that proves one figure is the same everywhere.

## 2. Faults found

| # | Finding | Effect | Priority |
| --- | --- | --- | --- |
| F1 | Importing the same orders in a file with one byte changed created the orders again | Double orders, wrong delivery and return figures | Critical |
| F2 | Months in the past are judged against today's target, without saying so | A changed target silently rewrites how the past looks | High |
| F3 | A "rising" target on a percentage can never be met at 100% | Right first time shows "Not met" at 100% | High |
| F4 | Records without a place or department drop out of repeat and department figures, unseen (74 deviations in the demo year) | A figure looks better than it is | High |
| F5 | No KPI had an agreed owner, purpose or warning value | Nobody answers for a figure | High |
| F6 | The executive dashboard repeated the same queries | Slow when several people open it | Medium |

## 3. Gap analysis

| Area | Existing | Missing | Recommended | Priority |
| --- | --- | --- | --- | --- |
| Executive | Dashboard with scorecard | What changed, what to look at first, own selection, actions from management review | Intelligence home with five states, changes, findings, pins | Critical |
| Executive | - | Strategic objectives, financial figures | Needs a register and a source of costs; do not invent | Low |
| Quality | KPIs, ageing, departments | Root cause, department by month, recurrence, complaint kinds, workload ahead | New panels, Pareto, recurrence, projection | High |
| Manufacturing | Yield, cycle time, right first time, rejections | Statistics on yield, deviations by product | Analysis of yield by batch; panel by product | High |
| Manufacturing | - | OEE, line status, schedule adherence | Needs planned and running time per line, which is not recorded | Medium |
| Laboratory | Turnaround, OOS, OOT, one control chart | Samples waiting by age, OOS by test, statistics on any test | Panels; analysis of any test | High |
| Engineering | Availability, MTBF, MTTR, calibration, maintenance | Calibrations coming due, chance of another breakdown, readings outside limits over time | Panels; failure chance with its interval | High |
| Warehouse | Stock and delivery KPIs; own reports | Links from analytics to reorder and expiry forecasts | Link, never a second calculation | Medium |
| AI and models | Register with validation and drift | Panels; a clear line between registered and validated; safe questions in plain words | Panels, "Ask a question" from fixed rules, projections marked and registrable | High |
| Statistics | Capability and Nelson rules for one product and test | Trend, spread, outliers, period comparison, relation, Pareto | One analysis screen, tested against published figures | High |
| Reporting | Four numbered reports | Which periods lack one; export of the scorecard | Report calendar; CSV | Medium |
| Data governance | Audit trail, reconciliation test | Owner, purpose, thresholds, definition versions, lineage, data quality, freshness | Signed definitions, lineage read from the calculation, checks, source register | Critical |
| Integrations | Imports, loads, webhooks, keys | One place for their state; retry of rejected rows; protection against doubles | Data operations; download of rejected rows; file picker; refusal of doubles | High |
| Validation and compliance | Register, reviews, VMP, PQ | Status of protocols at a glance | Panel by status; new requirements and tests for every new function | Medium |

## 4. Why each major recommendation

| Recommendation | Problem it solves, for whom | Needs | Kind | Priority |
| --- | --- | --- | --- | --- |
| Signed KPI definitions with owner, purpose, warning and critical values | A KPI nobody owns and a change nobody approved. KPI owners, QA, inspectors | New table, versions by the database; Administration for people | GMP control | Critical |
| Refusal of an order already in the system | Doubles from a repeated import. Integration operators, warehouse | Check inside the import; Warehouse | GMP control | Critical |
| Target in force in each month | Silent rewriting of the past. Management, inspectors | Existing target history | GMP control | High |
| Data quality checks and sources with owner and agreed age | Trust in a figure. Data owners, QA | New table; reads the audit trail | GMP control | High |
| Lineage read from the calculation | "Where does this number come from?" Inspectors, validation | None stored: it cannot go out of date | GMP control | High |
| Intelligence home and findings | Finding the important thing among 63 KPIs. Management, heads | Existing records | Operational | Critical |
| Statistical analysis and Pareto | Telling a change from chance. QA, production, laboratory | Existing records | Operational | High |
| Data operations, file picker, rejected rows | Finishing a failed import without help. Integration operators | Existing records | Operational | High |
| Projections and failure chance | Planning. Heads of department | At least 10 months in a row, or 3 events | Optional | Medium |
| Ask a question | Reaching a figure without knowing the menu. Everyone | Existing figures and permissions | Optional | Medium |

## 5. Decisions on scope

- One source of truth: every new screen uses the KPI engine or the module's own report. No second calculation.
- No figure, target, owner or threshold is filled in by the system. Until someone agrees them, the screen says so.
- Questions in plain words use fixed rules, not a language model. Nothing leaves the server, and nothing is made up.
- Projections are for planning. Using them for a GMP purpose needs registration and validation in the AI register.
