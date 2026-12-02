# StockPulse

A paper-trading platform for the Indian equity market, built as a DBMS laboratory project. It runs on **MySQL 8** (InnoDB) or, with no setup at all, on an **SQLite** database with the same tables, views and triggers.

Every order is one ACID transaction, and the UI shows the exact SQL statements it ran. An admin-only **DBMS Lab** lets you present the database live: ER diagram, schema explorer, 26 concept queries, a read-only SQL console, integrity checks and ACID demos.

## Quick start (Windows PowerShell)

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python app.py
```

Open http://localhost:5000. The database (schema, sample data, one year of price history) is created automatically on the first run and **kept** across restarts.

To start over with fresh sample data, run `python database/setup_database.py --reset`.

### Demo accounts

| Role | Email | Password |
|---|---|---|
| Investor | `aravind@gmail.com` (also `priya.nair@outlook.com`, `rahul.verma@gmail.com`, …) | `Password@123` |
| Admin | `admin@stockpulse.com` | `Admin@123` |
| Super admin | `superadmin@stockpulse.com` | `Admin@123` |

Investors sign in at `/login`; staff sign in at `/admin/login`. Each portal refuses the other's accounts. `neha.gupta@gmail.com` is suspended on purpose.

### Using MySQL

1. Copy `.env.example` to `.env` and set `MYSQL_USER`, `MYSQL_PASSWORD`, `MYSQL_DB`, and `DB_ENGINE=mysql` (or leave `auto`).
2. Build the database: `python database/setup_database.py --engine mysql --reset`. This loads schema, data, indexes, views, procedures and triggers.
3. Start the app: `python app.py`.
4. Optional: run `mysql -u root -p < database/security.sql` to create least-privilege roles and users.

## What's inside

**Trading terminal**
- Live prices (simulated, 4-second ticks) with a ticker tape and a watchlist rail.
- Market and limit orders. A matching engine fills limit orders when the price reaches them.
- Holdings with live P&L, funds ledger with running balance, price alerts.
- Candlestick charts with SQL-computed moving averages.
- Reports (CSV / print), leaderboard.
- Command palette (`Ctrl K`).
- Appearance follows the OS (light/dark).

**Admin console**
- KPIs, investor oversight (suspend, unlock, fund adjustments through the ledger), listings and prices.
- Market open/close and the simulator, order and trade books.
- Tamper-proof audit trail, login security, administrator management (super admin).

**Database**
- 16 tables in 3NF/BCNF, 22 foreign keys, 36 CHECK constraints, 24 secondary indexes.
- 13 views (window functions, CTEs).
- 12–13 triggers: immutable ledgers, candle upkeep, price alerts, order state machine.
- 10 stored routines (MySQL).
- DCL script.

## Project layout

```
app.py                     Flask app, filters, security headers, error pages
config.py                  settings (env / .env)
database/
  schema.sql               MySQL DDL (16 tables)          schema_sqlite.sql  SQLite DDL
  sample_data.sql          portable seed data             indexes.sql        portable indexes
  views.sql                13 portable views              triggers.sql / triggers_sqlite.sql
  procedures.sql           MySQL functions & procedures   security.sql       roles, users, GRANTs
  dbms_queries.sql         all concept queries + integrity checks (generated)
  setup_database.py        builder: --reset, --engine
services/                  db layer (TransactionScope, read-only runner), auth, trading engine,
                           market simulator, portfolio, funds, alerts, admin, reports, dbms_lab
routes/                    Flask blueprints (auth, dashboard, market, trade, portfolio, funds,
                           watchlist, transactions, reports, admin, dbms, api)
templates/ static/         UI (design system in static/css/style.css)
tests/comprehensive_test.py  34 automated tests (temp database)
docs/                      ER diagram, relational schema, normalisation, concepts map, audit report
```

## Tests

```powershell
python tests/comprehensive_test.py
```

The suite runs against a throw-away database. It covers authentication and web security (CSRF, lockout, open redirect, RBAC, reset tokens), the trading engine (savepoint rejections, limit matching, concurrency), triggers, views, the read-only console, ACID demos and every page rendering.

## Documentation

- [docs/ER_DIAGRAM.md](docs/ER_DIAGRAM.md): Mermaid ER diagram generated from the live schema.
- [docs/RELATIONAL_SCHEMA.md](docs/RELATIONAL_SCHEMA.md): all relations, keys, constraints.
- [docs/NORMALIZATION.md](docs/NORMALIZATION.md): 1NF → BCNF with functional dependencies.
- [docs/DBMS_CONCEPTS.md](docs/DBMS_CONCEPTS.md): 23 concepts, each mapped to code and a live screen.
- [docs/AUDIT_REPORT.md](docs/AUDIT_REPORT.md): bugs and vulnerabilities found in the original version, and their fixes.

## Notes

- `DEMO_MODE=1` (the default) shows demo credentials on the sign-in pages and password-reset links on screen. Set `DEMO_MODE=0` for anything public.
- Prices are simulated for education and are not market data or investment advice.
