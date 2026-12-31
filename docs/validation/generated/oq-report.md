# Operational qualification report OQ-20261231

System: Ad Solutions 1.4.0-p4. Run 2026-12-31T05:19:46.531855+00:00 by root on vm (Linux-6.18.44-fc-v5796-x86_64-with-glibc2.39, Python 3.13.18); commit not a git checkout.

## Suites
| Suite | Checks | Exit code |
| --- | --- | --- |
| database | 460 | 0 |
| backend | 1013 | 0 |
| browser | 600 |  |

## Results
2073 checks: 2069 passed, 0 failed, 4 not executed.

114 requirements: 108 passed, 4 passed, part in CI, 2 not executed.

| Module | Passed | Passed, part in CI | Not executed | Failed |
| --- | --- | --- | --- | --- |
| Data analytics | 12 | 0 | 0 | 0 |
| Documents and logbooks | 19 | 0 | 0 | 0 |
| Facility and engineering | 8 | 0 | 0 | 0 |
| Integrations and migration | 2 | 0 | 0 | 0 |
| Platform | 30 | 4 | 2 | 0 |
| Production, laboratory and warehouse | 14 | 0 | 0 | 0 |
| Quality management | 12 | 0 | 0 | 0 |
| Training and personnel | 8 | 0 | 0 | 0 |
| Validation | 3 | 0 | 0 | 0 |

## Failed checks
None.

## Checks not executed
| Test | Reason |
| --- | --- |
| py:test_api::collection | collection skipped |
| py:test_owasp_http::collection | collection skipped |
| py:test_volumes::test_volumes_and_timings | performance run: set ARDVA_PERF=1 |
| py:test_integrations::test_04_api_keys_over_http | could not import 'fastapi': No module named 'fastapi' |

## Evidence
71 files kept with the run; SHA-256 of each in results.json (SHA-256 of results.json: 9273349fade16d06b36ad8aec2498bd756af6bdb96a8560db63d78a3fc8e0ad8).
