# Security testing

## Automated, on every change (CI)

| Check | Tool | What fails the build |
| --- | --- | --- |
| Static analysis, Python | bandit (`-lll -iii`) | any high-severity, high-confidence finding |
| Static analysis, Python and TypeScript | semgrep (OWASP Top 10, Python, TypeScript rule packs) | any finding of severity ERROR |
| Dependencies | pip-audit, npm audit | a known vulnerability |
| Containers | trivy | a fixable HIGH or CRITICAL vulnerability in the API or web image |
| Tenancy separation | `db/tests/test_tenancy.sql` | a company table without forced row-level security that the application or reporting store can reach; any row of one company visible from another; the platform role reading a company table |
| OWASP checks over HTTP | `backend/tests/test_owasp_http.py`, generated from the route table | a company route answering without a session (A01); a state change accepted without the client header (CSRF); the external API answering without a key; sign-in not rate-limited (A07); missing security headers or API documentation served in production (A05) |
| Documents, logbooks and the Ardva console | `db/tests/test_company_configuration.sql`, `test_documentation.sql`, `test_platform_console.sql`; `backend/tests/test_console.py`; `frontend/e2e/live_journeys.py` | an issued version, format or identity that can be edited; a person signing twice; a restricted document read by an outsider; Ardva staff reading a company record, acting beyond their role or approving for a company; a page set aside that can be typed in |
| Signatures, audit trail, segregation of duties | the database tests of each module | any guard that can be passed round |

## Nightly (CI)

| Check | Tool | |
| --- | --- | --- |
| DAST baseline | OWASP ZAP (`deploy/zap-rules.tsv`) | passive scan of the running stack; FAIL rules stop the release, WARN rules are reviewed and entered below |

## Penetration test (before go-live)

An independent tester, against the validation environment with two test companies, covering:
OWASP ASVS 4.0 level 2; the OWASP Top 10; tenancy separation (one company's users, API keys and the platform
console trying to reach another company's records, files, reports and audit trail); session handling, second
factor and electronic signatures (21 CFR 11.200); the external API (key handling, scopes, rate limits); file
uploads (scanned pages, imports, migration files); the webhook signature; the on-premise installation (TLS,
exposed ports, secrets on disk).

## Findings register

| Id | Found by | Severity | Finding | Status |
| --- | --- | --- | --- | --- |
| SEC-001 | Volume run | — (performance) | Executive and quality dashboards took 9-10 s at volume | Closed: indexes (0028) and engine change |
| SEC-002 | Design review | Medium | The in-process rate limits count per application process | Accepted: the edge (nginx `limit_req`) limits sign-in across processes; the external API limit is per process |
| SEC-003 | pip-audit (31 December 2026) | Moderate | Pillow 13.0.0, CVE-2026-137940 (GHSA-rr9w-vmjp-9cg9): a crash through `ImageMath`; no fixed release | **Proposed acceptance, for Ardva security to decide**: the system never calls `ImageMath`. The CI exception names this one CVE; remove it when a fixed Pillow is released |
| SEC-004 | Review of the web configuration | Medium | The app's page was served without its security headers (Content-Security-Policy, X-Frame-Options, nosniff, HSTS) in the local and on-premise configurations: a `Cache-Control` header in the same nginx location cancelled the inherited ones | Fixed; `tests/test_web_config.py`. On-premise sites installed before 1.5.0 need the new `nginx-tls.conf` |
| SEC-005 | OWASP HTTP tests, first run | Low | `/api/openapi.json` was served without a session in production | Fixed: documentation only in development |
| SEC-006 | semgrep (31 December 2026) | Medium | The audit trail's CSV export could carry text that a spreadsheet runs as a formula | Fixed: such text gets a leading apostrophe; the JSON export stays exact |
| SEC-007 | k6 trial | Low | Many sign-ins at once can use all processor time (password hashing is costly by design) | Reduced: several API processes; limits per account and at the edge. Confirm under full load on the validation environment |
| SEC-008 | trivy (31 December 2026) | High | 9 fixable findings in the web image (busybox) and 11 in the API image (openssl, glibc, zstd, shadow), all from the base images | Fixed: the images install the distribution's security updates when they are built; both scan clean |
| SEC-009 | Assessment of the documentation (1 January 2027) | High | One administrator could rename a site or department, and change the company's name on every print, at once and without approval; records made before showed the new name | Fixed: migration 0036, controlled versions; once an identity is approved, the database and the Document layout screen refuse the direct change |
| SEC-010 | Same | High | Every member of Ardva's staff had the same rights over all companies | Fixed: five roles and assigned companies, migration 0039. **Everybody who was staff before is super administrator after the migration; give each the role the job needs** |
| SEC-011 | Same | High | Any picture could be uploaded as a page of a logbook and offered for typing | Fixed: migration 0037, comparison with the approved format; a page that does not clearly agree is set aside for a person |
| SEC-012 | Same | Medium | A refused attempt left no trace | Fixed: `ACCESS_DENIED` in the audit trail |
| SEC-014 | Review of codes and labels (1 January 2027) | Info | A page for people without an account answers for every company (`/api/v1/public/code`) | Limited by design: it answers only for codes a company marked public, and only while the company has the page switched on; product, GTIN, batch and expiry date only; the same answer for an unknown, a private and a switched-off code; 30 questions a minute for one address; the company is found by one database function that returns an id for a public code and nothing else. Codes hold a random number of 80 bits, no name, token or password. `tests/test_identification.py` (11, 13), `db/tests/test_identification.sql` |
| SEC-013 | Review of the screens (1 January 2027) | Info | A company's branding could have carried text into a style sheet or a picture of another company | Prevented by design: migration 0040 takes only `#rrggbb`, four named fonts, and PNG or JPEG files of the same company; the browser sets the values as variables, never as style text |

On 31 December 2026 bandit, semgrep, npm audit, trivy and the ZAP baseline (61 checks passed, no failure; one
informational warning, 10109 "Modern Web Application") ran on this release on a developer's computer, with no high
finding left open. CI has to confirm it on the committed release. The gate "no open high security findings" also needs
the independent penetration test, which has not been done.
