# Test plan

## 1. Scope

The API lets several companies (tenants) share one service. Each company's users sign in,
preview a sales report for a date range, and export it as CSV or JSON. Company admins create
user accounts. There is no public sign-up.

In scope: every HTTP endpoint, the rules behind them, the seeded demo data and the running
server. Out of scope: a browser UI, real email delivery, load and performance, deployment.

## 2. Risks, ranked

The order of testing effort follows the cost of each failure.

| # | Risk | Impact | Main tests |
|---|------|--------|-----------|
| R1 | One company reads or changes another company's data | Data breach | `test_tenant_isolation.py`, property test in `test_properties.py` |
| R2 | A role sees fields it should not (cost, margin, customer email) | Privacy leak | `test_reports_api.py`, `test_policy.py` |
| R3 | Anyone can create an account | Unauthorised access | `test_accounts.py`, `test_live_server.py` |
| R4 | Password reset can be replayed, outlives its expiry, or leaves old sessions alive | Account takeover | `test_auth.py` |
| R5 | Login or reset reveals which emails have accounts | Enumeration | `test_auth.py` |
| R6 | Password guessing is unlimited | Brute force | `test_auth.py` (lockout) |
| R7 | Exported CSV runs formulas when opened in a spreadsheet | Code execution on the reader's machine | `test_export.py`, `test_reports_api.py` |
| R8 | Wrong totals or rounding in money values | Wrong business decisions | `test_reports.py`, property tests |
| R9 | Date range edges handled wrongly | Missing or extra rows | `test_reports.py` (boundary values) |

## 3. Levels

| Level | Folder | What it runs | Count |
|-------|--------|--------------|-------|
| Unit | `tests/unit` | Pure functions and the SQL query layer, no HTTP | 54 |
| API | `tests/api` | Full app in-process through FastAPI `TestClient`, frozen clock, in-memory mail | 84 |
| System | `tests/system` | Real `uvicorn` process, real socket, seeded demo data | 5 |

Each folder is also a pytest marker, so `pytest -m unit` runs one level.

## 4. Techniques

- **Equivalence partitions and boundary values.** Date span: 1, 2, 365, 366 (allowed) and
  367 (refused). Password length: 11 refused, 12 allowed. Lockout: 4 failures allowed,
  5 locks, unlocked again after 15 minutes. Session: valid at 7 h 59 min, invalid at 8 h.
- **Negative testing.** Every rule is also tested from the side that should fail: wrong
  tenant, wrong role, missing or malformed sign-in header, reused or expired reset code.
- **Checking the body, not only the status code.** A 200 alone does not show the data is
  correct. Isolation tests also search the body for the other company's data.
- **Property-based testing (Hypothesis).** A report never holds another tenant's rows, for
  any random set of orders and any date range. Money formatting round-trips. No exported text
  cell can start a formula.
- **Time control.** An injected `FrozenClock` replaces sleeping. Expiry and lockout tests
  run instantly and give the same result every time.
- **State checks after failures.** A failed reset (weak new password) must not use up the
  code, change the password or sign anyone out.
- **Mutation check.** `tools/mutation_check.py` breaks one rule at a time, ten rules in all,
  and confirms that at least one test fails for each.

## 5. Entry and exit criteria

- Entry: the code installs with `pip install -e ".[test]"`, and `ruff check` passes.
- Exit, enforced in CI on every push and pull request:
  - all unit, API and system tests pass on Python 3.11, 3.12 and 3.13;
  - line + branch coverage is at least 90%;
  - all mutants are killed.

## 6. Known limits

- SQLite with a single connection suits a demo. A production service would need a real
  database and connection pooling, which this suite does not test.
- Reset mail goes to an in-memory outbox. Delivery itself is not tested.
- The lockout is counted per email address, not per IP. The plan accepts this as a demo
  trade-off.
