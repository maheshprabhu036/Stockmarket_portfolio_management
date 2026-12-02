# Bug & security audit (original version → fixes)

Findings from reviewing the code as it was before this rework, ordered by severity. Each one has a fix and, where possible, an automated test (`tests/comprehensive_test.py`, 34 tests).

## Critical

| # | Problem in the original | Impact | Fix | Test |
|---|---|---|---|---|
| C1 | `app.py` ran `init_db()` on every start, which executed `schema.sql` (`DROP TABLE ...`) and re-seeded | **All data wiped on every restart** | `ensure_database()` builds only when the schema is missing/outdated; `--reset` is explicit | DB09 |
| C2 | Hard-coded default `SECRET_KEY` in `config.py` | Anyone could forge a session cookie and log in as the super admin | Random key generated once into `instance/.secret_key`, or `SECRET_KEY` env | — |
| C3 | Forgot-password showed a reset link for **any** email on screen | Account takeover of any user, including super admin | Requires email **and** registered phone; single-use 15-min token stored as SHA-256; link shown only in DEMO_MODE | AUTH09 |
| C4 | No CSRF protection on any form or AJAX call | A malicious page could trade, change passwords or suspend users | Per-session CSRF token on every POST (form field or `X-CSRF-Token` header) | AUTH07 |
| C5 | Admin login form posted to a GET-only route | **Admin login was broken** (405) | Separate admin portal with its own POST handler | AUTH06 |
| C6 | MySQL registration: trigger inserted the USER role and the route inserted it again | **Registration failed on MySQL** (duplicate PK) | Trigger is the single source; app inserts only if missing | AUTH01 |

## High

| # | Problem | Fix |
|---|---|---|
| H1 | Open redirect via `/login?next=https://evil...` | `safe_next_url()` allows only same-site relative paths (AUTH08) |
| H2 | No brute-force protection | 5 failures → 15-minute lock, every attempt in `Login_History` (AUTH04) |
| H3 | Admin login page pre-filled the admin email and password | Removed; demo credentials appear only in DEMO_MODE as an explicit panel |
| H4 | `admin_required` ignored suspended status; any ADMIN could suspend another ADMIN | Status re-checked each request; RBAC rules: admins manage investors, only super admin manages admins, nobody changes their own status (AUTH11) |
| H5 | Logout was a GET link (CSRF-able) | POST with CSRF token (AUTH10) |
| H6 | Reset-token check scrypt-hashed *every* unexpired token per request | O(1) SHA-256 index lookup (also removes a DoS vector) |
| H7 | Password policy: 6 characters, no complexity | 8+ characters with a letter and a digit (AUTH02) |
| H8 | `sp_update_stock_price` and the trigger both inserted history rows | Duplicate ticks removed; history is one OHLC candle per day maintained by trigger |
| H9 | Server listened on `0.0.0.0` by default | `127.0.0.1` by default; `HOST=0.0.0.0` is opt-in |

## Medium

| # | Problem | Fix |
|---|---|---|
| M1 | 404/500 handlers passed `content=` to `base.html`, which never rendered it (blank error pages) | Dedicated `errors.html` |
| M2 | Money arithmetic in floats | `Decimal` with half-up rounding in the trade engine |
| M3 | Concurrent orders on SQLite could interleave | `BEGIN IMMEDIATE` serialises writers; MySQL uses `SELECT ... FOR UPDATE` (CONC01) |
| M4 | Setup script ran `USE stock_portfolio_db` even when `MYSQL_DB` was different (and `.env.example` used `portfolio_db`) | `CREATE DATABASE`/`USE` lines skipped; builds into the configured DB |
| M5 | Deleting a stock with trade history failed with a raw database error | Clear message; "suspend trading" (soft delete) added |
| M6 | Raw exception text shown to users in flash messages | Friendly messages; details stay server-side |
| M7 | CSV export vulnerable to spreadsheet formula injection | Cells starting with `= + - @` are neutralised (DB10) |
| M8 | No security headers | CSP, X-Frame-Options, nosniff, Referrer-Policy, Permissions-Policy (AUTH12) |
| M9 | Quantity had no upper bound | 1–100,000; limit prices inside a ±20% circuit band |
| M10 | PyMySQL formats the query whenever args is a tuple, even an empty one | Pass `None` when there are no parameters |
| M11 | Order ticket form was overwritten by the live cash updater (UI bug found during testing) | Separate data attribute |

## Not verified

* The MySQL path was validated by unit-level checks (statement splitting of all six MySQL scripts, dialect differences) but could not be executed against a live MySQL server in this environment (Docker was not running). The SQLite path is fully tested. Run `python database/setup_database.py --engine mysql --reset` once MySQL is available and then `DB_ENGINE=mysql python app.py`.
