# Design standard, dashboards and branding of a company

The standard for every screen. The values are in one place, the head of `frontend/src/styles/app.css`. A page takes them by name and
never writes a colour, radius or size of its own. Paper on the screen (logbook pages, document previews) is the exception: it looks
like the print and does not follow any of this.

## 1. Colour

| Role | Variable | Value | Contrast |
| --- | --- | --- | --- |
| What can be acted on: main button, link, chosen item, focus | `--brand`, `--link`, `--focus` | `#0057ff` | 5.5 on white, 5.1 on the tinted surface |
| Menu and structure | `--nav` | `#0b0d12` | 19.4 with white |
| Words | `--text`, `--muted` | `#0b0d12`, `#525b6b` | 19.4 and 6.9 |
| Surfaces | `--surface`, `--surface-2` | `#ffffff`, `#f4f6fa` | |
| Edges of fields | `--edge` | `#767f8f` | 4.0 |

**Colours of a state** never change and never stand alone; each has an icon and a word.

| Colour | Means | Examples |
| --- | --- | --- |
| Green `--good` | Done, in force, within limits | Effective, closed, met |
| Amber `--warn` | Somebody has to do something, or a date is near | To classify, in approval, major, due soon |
| Red `--bad` | Failed, overdue, critical, refused | Overdue, critical, rejected |
| Blue `--info` | Under way, nothing wrong | Under investigation, draft |
| Grey | No state, or not yet known | Minor, not classified |

**Charts** use `--chart-1` blue, `--chart-2` orange `#e8590c`, `--chart-3` teal `#00a383`, always in that order. The set was checked with
a program for colour-blind readers and for contrast on white. Chart states have their own fixed fills and a legend in words.

**The platform's logo** is in `frontend/src/brand`: the full logo as supplied, without its empty margin, and the round mark alone for a
phone and the browser tab. Use `PlatformLogo`. Its blue is `#0066ff`; a company's colours never change it.

## 2. Words, shape and space

Headings 1.55, 1.15 and 1 rem; body 0.9375 rem; notes 0.875; labels of the menu 0.8125; figures 1.9. Controls have a radius of 6 pixels and a
height of 40, cards 10. A card holds one subject. Cards in a row share the width, so a group of five or six does not leave one behind.

One light theme. Dark is not offered: the decision of an earlier round ("every page is white") stands.

## 3. Parts every page shares

| Part | Rule |
| --- | --- |
| Page head | Where it is, one heading, one line that says what the page is for, actions at the right, one main button at most |
| Register | Search, filters, counts by status that can be pressed, sortable columns, 25 a page, cards on a phone. Filters are in the address |
| Long list without filters | Over 15 rows it gets a search box: pass `find` to `DataTable` |
| Long cell | First words, then "and 5 more" (`Some`). Exports always have everything |
| Record | State and next step first, then facts, signatures, history |
| Nothing to show | Says why, and offers the next step or "Clear filters" |
| Not allowed | Says so and who can help. The menu does not offer it, and the page does not ask the server |
| Change under audit | Reason dialog; a signature where the record needs one |

## 4. Dashboards

1. A figure has name, value, unit, period, target, state in words, and the change on the month before: "Up 11.5 points on Nov 26,
   better". Better or worse follows from the kind of target. A month that is not over shows the earlier value without a verdict.
2. Percentages change by points.
3. The month, the department and "only not met" are in the address. Back keeps them, a link shares them, one button takes them off.
4. **A bar opens its records only when the list is exactly what was counted.** `PanelChart` takes `to`, one address per bar. Without
   it the bar has no pointer and no hint. Leaving out cancelled records, or counting by the company's clock, must be the same on both sides.
5. Every chart has the same figures as a table. Bars start at zero. One axis.

| Dashboard | Decision it serves | Today | Next |
| --- | --- | --- | --- |
| Home | What do I do now | Tasks, needs attention, figures by area, two charts that open records | CAPAs by month, recurring causes |
| Quality, and nine others | Are we meeting our targets, and why not | 13 figures, trends that open a month, records behind each figure | Panels that open their records |
| Overviews of production, engineering, warehouse, training | What is stuck | Figures that open lists | The same for their charts |
| Intelligence home | What changed | Statements worked out from records | Faster answer (P14) |

## 5. Branding of a company

**What a company may choose:** main, menu and accent colour; one of four fonts that are on every device; a logo; an icon for the browser tab.
Everything else is worked out from these or fixed. Seven ready-made sets have been checked; own colours are possible.

**What it may not:** colours of a state, of chart states, of surfaces and words, sizes, shapes, or anything on a controlled document.

### How it works

1. `core.tenant_branding` (migration 0040) has one row per company. Row-level security is forced, so a company can neither read
   nor change the row of another. Nobody can delete it, each change needs a reason, and each is in the audit trail with old and new values.
   The database takes only `#rrggbb`, the four fonts, and PNG or JPEG files of the same company.
2. `GET` and `PUT /api/v1/branding` need `settings.manage`. Everybody gets the look of the own company with the session, in `branding` of `/auth/me`.
   The company comes from the session, never from the request.
3. `backend/app/domain/branding.py` decides which colours are accepted. `frontend/src/lib/theme.ts` does the same sums to show the
   result while somebody chooses, works out the lighter and darker shades, and sets CSS variables on the page. No style text is made, so the content
   security policy stays as strict as before.
4. At sign-out the variables are removed. The sign-in page always has the platform's look, because nobody is known there yet.

### What is refused

| Colour | Rule | Reason |
| --- | --- | --- |
| Main | 4.5 : 1 with white and with the tinted surface | White words on buttons, links on the page |
| Main | Not close to `#b42318` (distance under 0.11 in OKLab) | A button would look like a failure |
| Menu | 7 : 1 with white | Long reading in the menu |
| Accent | 3 : 1 with white | It marks the open tab |

A chart takes the main colour only for the four sets where it was checked beside the other chart colours (Electric blue, Ocean, Indigo, Plum).

Changing this: a new shade is worked out in `tokens()` in `theme.ts`. A new choice for companies needs a column, a rule in
`branding.py` and in `theme.ts`, a field on the page and a test in each.
