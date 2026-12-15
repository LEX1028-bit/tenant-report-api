# Tenant Report API

[![CI](https://github.com/LEX1028-bit/tenant-report-api/actions/workflows/ci.yml/badge.svg)](https://github.com/LEX1028-bit/tenant-report-api/actions/workflows/ci.yml)

This is a small multi-tenant reporting API, built to show **how I test**. The service itself is simple. Most of the work is in the tests:
- they are risk-based and layered;
- they check the data that comes back, not just the status code;
- a mutation check shows that each security rule has a test that catches it when it breaks.

| | |
|---|---|
| Tests | **143**: 54 unit, 84 API, 5 system against a live server |
| Coverage | **99%** line + branch (CI fails below 90%) |
| Mutation check | **10 / 10** deliberately broken rules caught |
| CI | GitHub Actions: lint, Python 3.11 / 3.12 / 3.13, live-server tests, mutation check |

> **Background.** In my graduate software engineering team project I was responsible for
> testing and QA on a multi-company reporting service. That code is under a client NDA, so I
> rebuilt the same *kinds* of rules from scratch with made-up data:
> - tenant isolation;
> - role-based field access;
> - admin-only accounts;
> - password reset.
>
> Nothing here comes from that project.

## What the service does

Several companies share one API. A signed-in user previews a sales report for a date range, then exports it as CSV or JSON. What they see depends on their company and role.

```mermaid
flowchart LR
    U[User] -->|Bearer token| A[Auth: session to tenant + roles]
    A --> T{Tenant check}
    T -->|other tenant| X[403, no data]
    T -->|own tenant| P{Field policy}
    P -->|hidden field asked| Y[403 + list of fields]
    P --> R[Report query, scoped to tenant]
    R --> O[Preview JSON / CSV / JSON export]
```

| Role | Report fields | Manage users |
|------|---------------|:---:|
| admin | all | yes |
| manager | all | no |
| analyst | all except cost, margin, customer email | no |

## The rules, and how they are tested

| Risk | Rule | How it is tested |
|------|------|-----------------|
| Cross-tenant data leak | A request naming another tenant gets 403 | 3 roles × 2 endpoints. The body is also searched for the other tenant's data. A property test with random orders and date ranges checks no foreign row ever appears. |
| Role leak | Analysts never get cost, margin or customer email | Default view, explicit request (403 listing the fields), CSV header row on the live server |
| Open sign-up | No `/register`. Only a tenant admin creates users | 404/405 on sign-up paths, no route in OpenAPI, non-admin gets 403, the DB is checked for no new row |
| Account takeover | Reset code works once, expires in 30 min, cancels older codes, signs out every session | Frozen clock at 29:59 / 30:00. Replay. Old code after a new one. Old session after reset. |
| Failed reset side effects | A weak new password changes nothing | After the 422: code still usable, old password works, session still active |
| Enumeration | Login and "forgot password" reply the same for unknown emails | Responses for known and unknown emails compared field by field |
| Brute force | 5 failures in 15 min lock the account | Boundary tests: 4 vs 5 failures, unlock at 15:01, count resets on success |
| CSV injection | Text cells starting with `= + - @` are neutralised | Example payloads, plus a property test that no exported cell can start a formula |
| Money and dates | Integer cents. Inclusive range of up to 366 days | Boundary values 1 / 365 / 366 / 367, leap year, negative margins, round-trip property |

Full mapping: [docs/traceability.md](docs/traceability.md). Risks, levels and exit criteria: [docs/test-plan.md](docs/test-plan.md).

## Test pyramid

```mermaid
flowchart TB
    S["System — 5<br/>real uvicorn process, HTTP over a socket"]
    A["API — 84<br/>whole app in-process, frozen clock, in-memory mail"]
    U["Unit — 54<br/>policy, hashing, date rules, CSV, property-based"]
    S --- A --- U
```

```bash
pytest -m unit       # fast, pure logic
pytest -m api        # HTTP contract and rules
pytest -m system     # starts a live server
python tools/mutation_check.py   # breaks 10 rules one at a time; every one must be caught
```

Sample mutation check output:

```
killed    tenant check skipped                  test_tenant_isolation.py::test_naming_another_tenant_is_forbidden
killed    reset does not sign out old sessions  test_auth.py::test_full_reset_flow
killed    reset code reusable                   test_auth.py::test_reset_code_works_only_once
killed    delete not scoped to tenant           test_tenant_isolation.py::test_deleting_another_tenants_user_looks_like_not_found
killed    lockout off by one                    test_auth.py::test_fifth_failure_locks_even_the_right_password
killed    hidden field request allowed          test_reports_api.py::test_analyst_asking_for_a_sensitive_field_is_refused
killed    analyst sees cost                     test_auth.py::test_login_returns_a_working_token
killed    date span off by one                  test_reports_api.py::test_full_year_in_a_leap_year_is_allowed
killed    CSV formula guard removed             test_reports_api.py::test_export_neutralises_formula_in_product_names
killed    session never expires                 test_auth.py::test_session_expires_after_eight_hours

10/10 mutants killed
```

## Run it

Requires Python 3.11 or later.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest --cov                     # all 143 tests + coverage report
uvicorn tenant_reports.seed:demo_app --factory --reload
```

Open http://127.0.0.1:8000/docs. The demo data has two made-up businesses, Maple Bakery and Cedar Books.
- Sign in as `admin@maple.test`, `manager@maple.test`, `analyst@maple.test`, `admin@cedar.test` or `analyst@cedar.test`.
- The local-only demo password for all of them is `demo-password-2026`.

## API

| Method | Path | Who |
|--------|------|-----|
| POST | `/auth/login` · `/auth/logout` | anyone · signed in |
| POST | `/auth/password/forgot` · `/auth/password/reset` | anyone |
| GET | `/me` | signed in |
| POST / GET / DELETE | `/users` · `/users/{id}` | tenant admin |
| POST | `/reports/preview` · `/reports/export` | signed in |
| GET | `/health` | anyone |

## Design notes

- **Injected clock and mailer.** Expiry and lockout tests run instantly and give the same result every time. The reset email lands in an in-memory outbox that tests can read.
- **Only digests stored.** Session and reset tokens are stored as SHA-256 digests, and passwords as salted PBKDF2 hashes. A database leak gives no usable tokens.
- **404 instead of 403** when an admin deletes a user id from another tenant. Ids from other tenants leak nothing.
- **Strict request schemas.** Unknown JSON keys are rejected, so a typo cannot silently widen a query.

Limits: SQLite with one connection, no real email delivery, no rate limiting by IP. See the test plan.

## License

MIT
