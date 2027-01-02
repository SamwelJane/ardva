# The whole platform: what was changed and how it was checked

Made on 1 January 2027. The state before is in `16-platform-ux-audit.md`, the scores in `17-page-inventory-and-scores.md`, the standard in
`18-design-system-and-branding.md`. Nothing is committed.

Nothing here is a claim of compliance. Whether the evidence is enough is for the company's quality unit to decide.

## 1. What changed for the people who use it

| Who | What is different |
| --- | --- |
| Everybody | Electric blue, black and white on every screen. States keep their green, amber and red, with icon and word |
| Everybody | Home names documents past their periodic review. A bar of "Deviations reported" and "Open deviations by department" opens exactly those deviations |
| Management, quality | Dashboards say by how many points a figure changed and whether that is better. One press shows only the figures that missed their target. Back keeps the month and department |
| Administrators | **Administration > Branding**: colours, font, logo and icon of the own company, with a preview, a contrast check, a reason and a way back to the default |
| Administrators | The menu no longer offers document screens they may not read. Company identity says what is missing when a role is older than the permission |
| Administrators, auditors | People, Roles and the audit trail are 43 to 65% shorter; the rest of a long cell is one press away. Exports are unchanged |
| Everybody | Long lists without filters have a search box |

## 2. What changed in the system

- One new table, `core.tenant_branding` (migrations 0040 and Alembic 0034). No existing table changed.
- Two new addresses, `GET` and `PUT /api/v1/branding`, and one new field, `branding`, in the answer of `/auth/me`. No existing field changed.
- No new dependency. No change to permissions, workflows, signatures, calculations or targets.
- Requirements URS-237 to URS-239, with proposed risk ratings for the validation lead to review.

## 3. How it was checked

On a developer's computer. CI has not run.

| Check | Result |
| --- | --- |
| Browser suites, 27, at desktop and phone size | All pass. One is new (branding, drill-downs, dashboards, lists). One check of the dashboards was changed because its words changed: "Up 1%" is now "Up 1 point" |
| Journeys on the real server and a fresh database, 10 | All pass. One is new: an administrator sets the look, a reader gets it and may not change it, the audit trail has it |
| Database rules, 854 checks | All pass, with the isolation of companies for the new table |
| Server tests | All pass. One is skipped: it needs an S3 store |
| Types and style of the code | No finding |
| All screens with real data at 1440, 390 and, for the head of quality, 768 | None wider than the screen; no text below the contrast of WCAG 2.2 AA; no control without a name |

Isolation of branding was checked at three levels: the database refuses another company's row and picture, the service refuses people
without `settings.manage`, and the browser takes the look off at sign-out.

## 4. What is not done

1. **No user has tried it.** Tasks should be tried in each department, and by somebody who uses a screen reader.
2. Charts other than the two on Home and the monthly KPI charts do not open their records. Document 16, section 5 says what the server would have to give.
3. Opening **Document layout** writes a record when there is none yet (P13). Intelligence home is slow under load (P14). Both are on the server.
4. The audit trail stays a long page: 100 events at a time.
5. Dark mode is not offered, as decided in an earlier round. The sign-in page cannot show a company's look, because the company is not known yet.
6. The target of KPI-44 "Right first time" is "rising", so a month at 100% can show as below target. This was found earlier and needs a decision of the quality unit.

## 5. Putting it in place and taking it back

Back up, run `alembic upgrade head`, restart the server, then publish the new web files. A server without the migration does not start
a session with the new code, so the order matters. To take it back, publish the earlier web files and server; the new table can stay, because
nothing else uses it.
