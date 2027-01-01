# Data analytics: result and test report

The change planned in `06-analytics-assessment.md`, as built. Database step `0032_analytics_intelligence`.

## 1. New menu

Six headings that open and close; the browser remembers them. The heading with the open page always shows that page.

| Heading | Screens |
| --- | --- |
| Intelligence | Intelligence home (new), Findings (new), Ask a question (new) |
| Operational analytics | The ten dashboards |
| Performance management | KPI catalogue (improved), Management reviews, Numbered reports (improved) |
| AI and advanced analytics | Statistical analysis (new), Process trends, Forecasts (new), AI register |
| Validation and data integrity | Computerised systems, Validation master plan, Validation protocols, Test deviations |
| Data and integrations | Data quality and sources (new), Data operations (new), Imports (improved), Migration loads (improved), Integrations |

The address `/modules/analytics` used to open the executive dashboard. It now opens the Intelligence home; the executive
dashboard stays at `/modules/analytics/executive`. No other address changed and no screen was removed.

## 2. What was kept, improved and added

**Kept.** All 63 calculations, names, units and standard targets; target history; month-end values; report numbers,
content and signatures; validation, data integrity and AI records with their rules; roles and permissions; every API path.

**Improved**

| What | Now |
| --- | --- |
| KPI catalogue | Value, state, target, variance, month before, owner and definition version; filters; CSV |
| KPI page | Agreed definition, lineage, and a note naming the months that ran under another target |
| Dashboards | Thirteen new panels, among them root causes, department by month, backlog by age, samples waiting, OOS by test, calibrations coming due, model checks. The executive dashboard asks 234 instead of 513 questions |
| Reports | A calendar of which months and years have their report |
| Imports | A file can be chosen; rejected rows can be downloaded with the reason, corrected and imported; an order already in the system is refused |

**New**

| What | Rules |
| --- | --- |
| States | On target, at risk (met, but past the agreed warning value), below target, critical (past the agreed critical value), no data. Missing data is never zero |
| Findings | Recorded event, calculated finding or projection, always with the rule. Deciding what to do stays with a person |
| KPI definitions | Purpose, owner, department, warning and critical values. Signed by the KPI target owner; numbered by the database; never edited. A changed calculation is flagged until someone signs again |
| Statistics | Control chart, spread and normality, trend, outliers, two periods, relation, capability, Pareto. Each states its assumptions, or how many values are missing |
| Forecasts | Three simple methods, tried on past months; the best is used only if it clearly beats repeating the last value. Always with a range |
| Data quality | Twelve checks that list the records weakening a KPI. They never correct one |
| Sources | Owner and agreed age of each source, versioned with a reason; last change from the audit trail |
| Ask a question | Fixed rules over the same figures. An unknown question gets no answer |
| Pins and saved views | Private to one person. A view keeps the choices, not the figures |

## 3. Interface

The existing design was kept: navy, white, light grey, green, amber, red, light and dark theme. A state always has an icon
and a word. Charts use one scale, name their axes, show values by mouse and keyboard, and have the figures in a table.
Projected months are hollow points with their range. Layouts were checked at 1366 and 390 pixels.

This is tested for keyboard use, labels and reflow in the main journeys. It is not a full WCAG 2.2 AA audit.

## 4. Database and API

| Change | Detail |
| --- | --- |
| Tables | `analytics.kpi_governance`, `analytics.data_source` (insert-only, audited, separated by company), `analytics.saved_view` (own rows only) |
| Function | `analytics.last_changes`: when a table last changed in the audit trail, for the reader's company only |
| New paths under `/api/v1/analytics` | `home`, `scorecard`, `insights`, `ask`, `kpis/{id}/governance`, `views`, `analysis`, `analysis/options`, `analysis/pareto`, `forecasts`, `data/quality`, `data/sources`, `data/operations`, `data/imports/{id}/rejected`, `report-calendar` |
| Changed behaviour | The order import rejects a row with the customer, reference, product and quantity of an order in the system |
| Permissions | None new. Reading `analytics.read`; definitions `kpi.target`; sources `system.manage`; messages and keys `integration.manage`. Checked on the server |

No existing table or column was changed. The step can be applied to a system in use.

## 5. Tests

Run on 31 December 2026 on a copy of the project with this change.

| Test | Result |
| --- | --- |
| Backend, 40 test files (PostgreSQL 16) | All passed; 2 tests skipped because their optional outside service or library is not installed |
| Database rules, 23 suites | All passed |
| Browser, 22 suites on desktop and phone sizes | 1,100 checks passed |
| Every query as the application role, dashboard queries also as the read-only role | 1,049 passed |
| Screens on the real API with a demo year | Definition signed, pin, saved view, source owner, file import and rejected rows done in the browser |
| Type check and build of the screens; lint and type check of the services | No new finding. The older ones in `backend/app/demo` remain (1 and 29) |

New tests: `test_inference`, `test_intelligence` (services and HTTP), `db/tests/test_intelligence.sql`,
`e2e/test_intelligence_ui.py`. Statistics are compared with printed tables and hand-worked results. The requirements are
URS-139 to URS-149 in `validation/requirements.csv`.

Found and fixed while testing:

- The read-only role could not list migration loads.
- The download of rejected rows lost the order of its columns, so the corrected file was refused.
- A chart showed a bin above 100% for a percentage.
- Two tables were wider than a phone.

Speed on the demo year: home 0.4 s, findings 0.7 s, an analysis under 0.1 s. A company with more records was not measured.

**Not done:** an external accessibility audit, a test with real users, a load test of the new screens, and a formal OQ run.

## 6. Known limits

- Past months are still judged against today's target; the KPI page now names the months that had another one. Changing
  the judgement would change approved figures, so it needs a decision by the KPI owner.
- "Right first time" still shows below target at 100%, because its standard target is "rising". A finding explains this.
  The head of QA can agree a fixed target.
- Equipment inspection compliance, Planned maintenance ratio and Equipment utilisation stay unmeasured until their data is recorded.
- Some panels show today's position (for example samples waiting), whatever month is chosen; they say so.
- Projections need 10 months in a row; failure chances assume a constant rate. Neither is validated for GMP use.
- Questions asked are not stored. They are in English only.
- The new screens change the validated state of an installed system: assess the change, then repeat the affected tests.

## 7. Recommended, not built

| What | Why not now |
| --- | --- |
| Strategic objectives, financial and cost figures | No register and no source; showing them would mean inventing them |
| OEE, line status, schedule adherence | Planned and running time per line is not recorded |
| Labour hours and maintenance cost | Not recorded on work orders |
| Reports prepared automatically on a schedule | A report is a signed record; a person should start it. A reminder would be a safe first step |
| Language model for questions, machine learning models | Needs a choice of provider, data protection review and validation; not suitable for GMP decisions |
| Supplier risk score | The weights are a quality decision |
| Judging each month against the target in force then | See section 6; needs the KPI owner's approval |
