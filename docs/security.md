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

No high findings are open from the automated checks that could run here. The CI-only tools (bandit, semgrep,
trivy, ZAP) and the external penetration test have not run yet: the gate "no open high security findings" is met
only when they have.
