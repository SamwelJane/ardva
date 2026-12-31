# Validation summary report VSR-20261231

Ad Solutions 1.4.0-p4, a configurable product (GAMP 5 category 4) with custom parts (category 5), validated with risk-based computer software assurance. Requirements: validation/requirements.csv; risk and depth: requirements-and-risk.md; results: OQ-20261231; traceability: traceability-matrix.md; Part 11 and Annex 11: part11-annex11-matrix.md.

## Results
114 requirements: 108 passed, 4 passed, part in CI, 2 not executed.

## Test deviations
None.

## Open items
| Id | Item | Kind | Status | Owner |
| --- | --- | --- | --- | --- |
| OI-001 | FastAPI route tests (test_api; test_owasp_http; external API test in test_integrations) | test not executed | Not done | Ardva QA |
| OI-002 | Production database driver (SQLAlchemy + psycopg) tests | test not executed | Not done | Ardva QA |
| OI-003 | Alembic upgrade on an empty database and IQ check against it | test not executed | Not done | Ardva QA |
| OI-004 | TypeScript check with the React types (tsc) | test not executed | Not done | Ardva QA |
| OI-005 | veraPDF validation of sample prints | test not executed | Not done | Ardva QA |
| OI-006 | Static analysis (bandit; semgrep); dependency audit (pip-audit; npm audit); container scan (trivy) | test not executed | Not done | Ardva security |
| OI-007 | DAST baseline (OWASP ZAP) | test not executed | Not done | Ardva security |
| OI-008 | k6 load scenarios (shift change; month end) on the validation environment | test not executed | Not done | Ardva operations |
| OI-009 | Container image builds; nightly performance and disaster recovery jobs in CI | test not executed | Not done | Ardva operations |
| OI-010 | Independent penetration test (OWASP ASVS L2; tenancy separation) | gate item | Not done | Ardva security |
| OI-011 | Performance targets agreed with the pilot client | gate item | Not done | Delivery manager |
| OI-012 | Migration rehearsal with the pilot client's real data | gate item | Not done | Validation lead |
| OI-013 | Single sign-on (OIDC/SAML) | not built | Not done | Platform team |
| OI-014 | S3-compatible object storage behind the storage interface | not built | Not done | Platform team |
| OI-015 | Screen for a person's mobile number (API exists) | not built | Not done | Frontend |
| OI-016 | Helm chart and Terraform for the cloud | not built | Not done | Operations |

## Decision
Not ready for release: 0 failed check(s) and 16 open item(s) remain. The release decision is Ardva QA's, recorded with the signatures below.
