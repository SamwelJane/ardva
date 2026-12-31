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

## Not measured yet

The k6 scenarios need a running stack with test accounts and were not run here (no network or k6 in this
environment); they run against the validation copy before go-live. The figures above are single-user timings.
