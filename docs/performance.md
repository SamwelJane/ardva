# Performance

## What is measured

`backend/tests/perf/test_volumes.py` (run with `ARDVA_PERF=1`; nightly in CI) gives a demo company a large site's
year through the migration loader, then times what reads the most: each of the ten dashboards, every KPI for a
month, RPT-512 and RPT-513, the longest lists and the audit chain check. `perf/k6/shift_change.js` and
`perf/k6/month_end.js` put many users on a validation copy at once (peak shift change: sign-in, tasks, lists,
dashboards; month end: dashboards and KPI pages for the month just ended).

The targets are proposed for the performance test plan and are to be agreed with the client; they apply at P95 on
the reference server (4 vCPU, 16 GB, SSD).

## Last run

Where: the development container (not the reference server), PostgreSQL 16, through the test driver.
Volumes loaded: 60 assets, 8 mbrs, 3,600 deviations, 1,200 capas, 6,000 batches, 12,000 work orders, 3,000 calibrations. Loading took assets 0.06 s, mbrs 0.03 s, deviations 7.79 s, capas 1.1 s, batches 16.08 s, work orders 90.99 s, calibrations 3.38 s (the loader checks every field and foreign key of each row).

| What | Slowest of the runs (s) | Target (s) | |
| --- | --- | --- | --- |
| dashboard:executive | 1.264 | 3.0 | met |
| dashboard:engineering | 0.161 | 3.0 | met |
| dashboard:maintenance | 0.486 | 3.0 | met |
| dashboard:reliability | 0.552 | 3.0 | met |
| dashboard:quality | 0.323 | 3.0 | met |
| dashboard:manufacturing | 0.38 | 3.0 | met |
| dashboard:laboratory | 0.055 | 3.0 | met |
| dashboard:validation | 0.216 | 3.0 | met |
| dashboard:ai | 0.016 | 3.0 | met |
| dashboard:warehouse | 0.029 | 3.0 | met |
| all_kpis | 0.802 | 10.0 | met |
| rpt_512 | 0.774 | 30.0 | met |
| rpt_513 | 1.64 | 120.0 | met |
| list:list_deviations | 0.019 | 1.0 | met |
| list:list_work_orders | 0.028 | 1.0 | met |
| list:list_capas | 0.015 | 1.0 | met |
| audit_chain | 0.435 | 60.0 | met |

The first run found the executive dashboard at 9.4 s and the quality dashboard at 9.9 s: repeat deviations were
looked up without an index, and every KPI computed six baseline months even when its target did not need them.
`db/sql/0028_kpi_indexes.sql` and the engine change brought them to the figures above.

## Second run, 31 December 2026

Where: a busy Windows laptop (Docker, database limited to 420 MB), so slower than the reference server. Same volumes.
Loading took assets 0.13 s, mbrs 0.07 s, deviations 33.23 s, capas 6.57 s, batches 76.95 s, work orders 169.46 s, calibrations 8.95 s: about 5 to 14 ms a row and in proportion to the rows,
so a file of 50,000 rows takes minutes in one request (the web tiers now wait 10 minutes).

| What | Slowest of the runs (s) | Target (s) | |
| --- | --- | --- | --- |
| dashboard:executive | 4.77 | 3.0 | **not met** |
| dashboard:engineering | 0.325 | 3.0 | met |
| dashboard:maintenance | 1.483 | 3.0 | met |
| dashboard:reliability | 1.118 | 3.0 | met |
| dashboard:quality | 0.994 | 3.0 | met |
| dashboard:manufacturing | 1.45 | 3.0 | met |
| dashboard:laboratory | 0.146 | 3.0 | met |
| dashboard:validation | 0.429 | 3.0 | met |
| dashboard:ai | 0.044 | 3.0 | met |
| dashboard:warehouse | 0.088 | 3.0 | met |
| all_kpis | 2.44 | 10.0 | met |
| rpt_512 | 1.837 | 30.0 | met |
| rpt_513 | 7.646 | 120.0 | met |
| list:list_deviations | 0.168 | 1.0 | met |
| list:list_work_orders | 0.086 | 1.0 | met |
| list:list_capas | 0.072 | 1.0 | met |
| audit_chain | 3.561 | 60.0 | met |

The executive dashboard has the least room: measure it first on the reference server.

An earlier run over TCP was 20 times slower because the test driver lost about 40 ms on every query (`TCP_NODELAY`
was not set) and stopped after 30 s; this also failed the nightly job on GitHub. Both are fixed in `tests/pgwire.py`.

## Load, 31 December 2026 (trial)

k6 against the Compose stack on the same laptop, which also ran k6: 150 accounts, twelve months of demo history.

| Scenario | API processes | Requests | Errors | Sign-in P95 | Tasks P95 | Lists P95 | Dashboard P95 | Targets |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Shift change, 10 people a second | 1 | 3,718 | 0 | 29.2 s | 23.7 s | 22.6 s | 42.3 s | not met |
| Shift change, 10 people a second | 4 | 2,961 | 18% | 39.5 s | 22.9 s | 14.8 s | 36.1 s | not met |
| Shift change, 2 people a second | 4 | 1,144 | 0 | 0.60 s | 0.09 s | 0.07 s | 1.45 s | met |
| Month end, 25 people | 1 | 695 | 0 | | | | 12.3 s (KPI pages 10.9 s) | not met |

What limits it is processor time in the API, not the database (29% of one core). A sign-in costs about 0.4 s of
processor time here by design (scrypt), and the executive dashboard 0.7 s. One API process uses about one core, so
`WEB_CONCURRENCY` is now 4 on-premise and 2 for each replica in the cloud; the errors were processes replaced as
dead after 5 s while busy, now 30 s. At 10 sign-ins a second, about 4 cores of this laptop go to password hashing
alone, so the full scenario must be run on the reference server before the targets are agreed.

## Not measured yet

The full k6 scenarios on the validation environment, with the volume data and k6 on another machine.
