# StockPulse — Project Refactor, 9-Table Architecture & Viva Guide

> **Consolidated documentation of the architecture changes, 9-table schema normalization, Chen/EER diagram implementation, 3-member team division, and verification results.**

---

## 1. Environment & Quick Access

- **Live Application URL:** `http://localhost:5050` *(port 5050 used because macOS AirPlay uses port 5000)*
- **Database Engines:** MySQL 8 (`stock_portfolio_db`, InnoDB, `utf8mb4`) with automatic SQLite (`instance/stockpulse.db`) fallback
- **Current Schema Version:** `v3` (`9 tables`, `15 views`, `13 triggers`, `10 routines`, `15 foreign keys`, `27 CHECK constraints`, `37 indexes`)

### Key URLs
| Area | URL |
|---|---|
| Landing / Home | `http://localhost:5050/` |
| Market Screener | `http://localhost:5050/market` |
| Investor Login | `http://localhost:5050/login` |
| Admin Login | `http://localhost:5050/admin/login` |
| Data Platform & Chen ER Diagram | `http://localhost:5050/admin/dbms/` |
| Interactive REST API Docs | `http://localhost:5050/api/` |

### Demo Credentials
| Portal | Email | Password | Role |
|---|---|---|---|
| Admin Console | `superadmin@stockpulse.com` | `Admin@123` | `SUPER_ADMIN` |
| Admin Console | `admin@stockpulse.com` | `Admin@123` | `ADMIN` |
| Investor Portal | `aravind@gmail.com` | `Password@123` | `USER` |

---

## 2. Schema Consolidation: 16 Tables → 9 Tables (3 per Team Member)

To cleanly segregate ownership among **3 team members (3 tables each)** without altering UI functionality or hurting query performance, the schema was consolidated from **16 tables** to **9 normalized tables (3NF/BCNF)**:

| Eliminated Table(s) | Consolidated Into | Technical Rationale | Safeguards & Fixes Applied |
|---|---|---|---|
| `Password_Reset` | **`Users`** | Each user only ever holds at most 1 active reset token (`auth_service.py` invalidates prior tokens). | Added `reset_token_hash CHAR(64) UNIQUE`, `reset_expiry DATETIME`, `reset_used TINYINT(1)` + `CHECK (reset_token_hash IS NULL OR reset_expiry IS NOT NULL)`. Console query runner masks `reset_token_hash`. |
| `Roles` + `User_Roles` | **`Users`** | Business rules enforce strictly 1 role per user. Removing the 3-table join speeds up `current_user()` on every request. | Added `role ENUM('SUPER_ADMIN','ADMIN','USER')`, self-FK `role_assigned_by INT NULL` (`ON DELETE SET NULL`), and `role_assigned_at`. Preserves `SELF JOIN` via `vw_user_role_overview`. |
| `Login_History` | **`Audit_Log`** | Both are append-only security/compliance logs queried by user/status/time. | Added `log_category ENUM('AUDIT','LOGIN')`, `portal`, `login_status`, `email_attempted`, `user_agent`, conditional `CHECK` (`chk_audit_shape`), composite indexes `(log_category, action_timestamp)` / `(log_category, email_attempted)`, and `vw_login_history` projection. Login attempts now inherit `Audit_Log` immutability triggers. |
| `System_Settings` | **`Audit_Log`** + runtime lock | Persistent flags (`market_status`, `simulation_enabled`, `trading_date`, `schema_version`) belong in SQL; 5-second simulator cooldown is transient runtime state. | Stored persisted config as `action = 'SETTING_CHANGE'` rows (`table_name = 'System:<key>'`) in `Audit_Log` indexed by `(action, table_name, log_id)`, while `last_tick_at` cooldown uses an in-process `threading.Lock()` in `services/market_sim.py` (no DB write spam every 5 seconds, zero external JSON files). |
| `Sectors` | **`Stocks`** | Avoids extra join while keeping `Stocks` in 3NF (because no `sector_description` attribute exists, `stock_id → sector_name` has no transitive dependency). | Enforced valid sectors using `Stocks.sector_name ENUM(...)` (and `CHECK` in SQLite) to prevent spelling inconsistencies; preserved sector heat map via `vw_sector_performance`. |
| `Watchlist` | **`Portfolio`** | Both tables shared the exact same `UNIQUE(user_id, stock_id)` composite key between `Users` and `Stocks`. | Added `is_watchlisted TINYINT(1)` and `watchlisted_at` plus `CHECK (total_quantity > 0 OR is_watchlisted = 1)` to forbid ghost 0-share rows. Full-sell logic resets `total_quantity = 0` when `is_watchlisted = 1`; watchlist removal deletes only if `total_quantity = 0`. Added `vw_watchlist` projection. |

---

## 3. Proper Chen / EER Diagram (`docs/er_diagram_chen.png`)

Previously, `/admin/dbms/` rendered a **Mermaid `erDiagram`**, which displays a physical relational schema (tables/columns/data types) rather than an academic Chen ER diagram.

### What Was Implemented
- **`services/dbms_lab.py` (`chen_er_diagram()`):** Introspects the live schema for entities, primary keys, unique keys, `NOT NULL` vs nullable participation, `1:1` vs `1:N` vs `M:N` cardinalities, self-referencing FKs, `ON DELETE` referential rules, and derived view attributes (`day_change`, `market_cap`, `running_balance`, `current_value`, `profit_loss`).
- **`static/js/dbms.js` (`buildChenSVG()`):** Renders an interactive SVG in **Chen / EER Notation** as the default **ER Diagram** tab on `/admin/dbms/`, while keeping **Schema (Keys)** and **Schema (All)** Mermaid views as secondary tabs:
  - **8 Entity Rectangles:** `USERS`, `AUDIT_LOG`, `FUND_TRANSACTIONS`, `ORDERS`, `TRANSACTIONS`, `STOCKS`, `PRICE_ALERTS`, `STOCK_PRICE_HISTORY`.
  - **1 Associative Entity (Diamond inside Rectangle):** `PORTFOLIO` (*Holds / Watches*, resolving `USERS` M:N `STOCKS` with `UNIQUE(user_id, stock_id)`).
  - **Branched / Orthogonal Relationship Layout:**
    - Left recursive loop branch: `Users.role_assigned_by` (`Assigns_Role`, `1:N`, `SET NULL`).
    - Top perimeter bus: `Users` → `Sets_Alert` → `Price_Alerts`.
    - Clean 3-column domain zones showing **Member 1**, **Member 3**, and **Member 2** ownership.
  - **Visual Notation:** Red underlined ovals = Primary Keys; purple ovals = regular attributes; dashed green ovals = derived view attributes; double parallel lines = total participation (`NOT NULL` FK); single lines = partial participation; circles = cardinality (`1`, `0..1`, `N`, `M`).
- **PNG Exports Updated:** `docs/er_diagram_chen.png` and `docs/er_diagram_proper.png` (and `docs/ER_DIAGRAM.md` updated to 9 tables).

---

## 4. Team Role Division (3 Tables Each)

### Member 1 — Identity, Security, Wallet & Admin Governance
- **Tables (3):** `Users`, `Audit_Log`, `Fund_Transactions`
- **SQL Objects:**
  - Views: `vw_fund_statement`, `vw_cash_reconciliation`, `vw_user_role_overview`, `vw_login_history`
  - Triggers: `trg_users_before_update_cash`, `trg_users_after_insert`, `trg_fund_no_update`, `trg_fund_no_delete`, `trg_audit_no_update`, `trg_audit_no_delete`
  - Procedures: `sp_assign_role`, `sp_deposit_funds`, `sp_withdraw_funds`
- **Code Files:** `services/auth_service.py`, `routes/auth.py`, `services/audit_service.py`, `services/funds_service.py`, `routes/funds.py`, `services/admin_service.py`, `routes/admin.py` (users, admins, audit, security), `services/security.py`
- **UI Pages:** `/register`, `/login`, `/forgot-password`, `/reset-password/<token>`, `/profile`, `/change-password`, `/funds`, `/admin/login`, `/admin/dashboard`, `/admin/users`, `/admin/users/<id>`, `/admin/admins`, `/admin/audit-logs`, `/admin/security`
- **Viva Focus:** Self-referencing FK & `SELF JOIN` (`Users.role_assigned_by`), append-only immutability triggers (`Audit_Log`, `Fund_Transactions`), `SUM() OVER` running cash balance (`vw_fund_statement`), cash reconciliation invariant, and security controls (scrypt hashing, brute-force lockout, SHA-256 reset tokens, CSRF).

### Member 2 — Market Universe, Price History & Trigger Alerts
- **Tables (3):** `Stocks`, `Stock_Price_History`, `Price_Alerts`
- **SQL Objects:**
  - Views: `vw_market_quotes`, `vw_sector_performance`, `vw_stock_technicals`
  - Triggers: `trg_stocks_before_update_range`, `trg_stocks_after_update_candle`, `trg_stocks_after_update_alerts`
  - Procedures: `sp_update_stock_price`, `sp_generate_price_history` (`CURSOR` + `LOOP`)
- **Code Files:** `services/market_service.py`, `routes/market.py`, `services/market_sim.py`, `services/alerts_service.py`, `routes/watchlist.py` (`/alerts*`), `routes/admin.py` (`/admin/stocks*`, `/admin/market`), `routes/api.py`, `static/js/charts.js`
- **UI Pages:** `/`, `/market`, `/market/stock/<stock_id>`, `/alerts`, `/api/`, `/admin/stocks`, `/admin/market`
- **Viva Focus:** 3NF & non-stored derived values (`vw_market_quotes`), `sector_name ENUM` preserving 3NF without transitive dependencies, chained `FOLLOWS` triggers updating 52-week ranges, upserting daily OHLC candles (`ON DUPLICATE KEY UPDATE`), firing price alerts inside the DB, and sliding window frames (`SMA-20`, `SMA-50`, `LAG()`) in `vw_stock_technicals`.

### Member 3 — Trading Engine, Portfolio Valuation, Watchlist & Data Platform
- **Tables (3):** `Orders`, `Transactions`, `Portfolio`
- **SQL Objects:**
  - Views: `vw_portfolio_summary`, `vw_user_performance`, `vw_leaderboard`, `vw_daily_transaction_summary`, `vw_stock_wise_investment`, `vw_order_book`, `vw_holdings_reconciliation`, `vw_watchlist`
  - Triggers: `trg_orders_state_machine`, `trg_portfolio_before_update_qty`, `trg_transactions_no_update`, `trg_transactions_no_delete`
  - Procedures/Functions: `fn_brokerage`, `fn_user_net_worth`, `sp_buy_stock`, `sp_sell_stock`, `sp_cancel_order`
- **Code Files:** `services/trade_service.py`, `routes/trade.py`, `services/portfolio_service.py`, `routes/portfolio.py`, `routes/watchlist.py` (`/watchlist*`), `routes/transactions.py`, `routes/dashboard.py`, `services/report_service.py`, `routes/reports.py`, `services/dbms_lab.py`, `routes/dbms.py`, `static/js/dbms.js`, `services/db.py`
- **UI Pages:** `/dashboard`, `/portfolio`, `/orders`, `/transactions`, `/watchlist`, `/leaderboard`, `/reports`, `/reports/printable`, `/admin/orders`, `/admin/transactions`, `/admin/dbms/*`
- **Viva Focus:** ACID transactions (`START TRANSACTION`, `SELECT ... FOR UPDATE`, `SAVEPOINT before_fill` so invalid fills roll back financials while committing a `REJECTED` order), `1:0..1` (`Orders → Transactions` via `UNIQUE(order_id)`), `M:N` junction (`Portfolio` holding + watchlist flags + `CHECK`), `RANK()` / `DENSE_RANK()` leaderboard, read-only SQL console defenses, and live Chen ER introspection.

---

## 5. Preserved DBMS Highlights

- **All 13 Triggers Intact:** Range/candle/alert triggers on `Stocks`, negative cash/quantity guards on `Users` & `Portfolio`, `trg_users_after_insert` audit logging, `trg_orders_state_machine`, and 6 immutability triggers blocking `UPDATE`/`DELETE` on `Transactions`, `Fund_Transactions`, and `Audit_Log`.
- **All 15 Views Intact:** 13 core analytical/reconciliation/quote views + 2 logical projection views (`vw_watchlist`, `vw_login_history`).
- **All JOIN Types Intact (`services/dbms_lab.py` & `database/dbms_queries.sql`):**
  - `INNER JOIN` (`pk_fk_join`, `mn_junction`)
  - `LEFT OUTER JOIN` (`left_join`)
  - `RIGHT OUTER JOIN` (`right_join`: `Orders RIGHT JOIN Stocks`)
  - `FULL OUTER JOIN` via `UNION` (`full_outer`: held vs watchlisted in `Portfolio`)
  - `SELF JOIN` (`self_join`: `Users.role_assigned_by → Users.user_id`)
  - `CROSS JOIN` (`cross_join`: sector × BUY/SELL grid)

---

## 6. Code Cleanup & Final Verification Results

- **Dead Code Removed:**
  - Removed unused `execute_buy` / `execute_sell` wrapper functions from `services/trade_service.py`.
  - Removed empty unused `models/__init__.py` directory and duplicate root `er_diagram_proper.png`.
  - Added `DROP VIEW IF EXISTS vw_stock_market_overview;` to `database/views.sql` to remove a stale leftover MySQL view.
- **Verification Ran After Final Edits:**
  - **MySQL (`stock_portfolio_db`):** Rebuilt cleanly (`9 tables`, `15 views`, `13 triggers`, `10 routines`); all **26** SQL concept queries and all integrity checks passed.
  - **SQLite (`instance/stockpulse.db`):** Rebuilt cleanly (`9 tables`, `15 views`, `12 triggers`).
  - **Automated Test Suite (`tests/comprehensive_test.py`):** **34/34 tests passed**.
  - **Live HTTP Server (`http://127.0.0.1:5050`):** Running on MySQL (`{"engine":"mysql","status":"ok"}`); investor and admin portals, `/api/`, and `/admin/dbms/` all verified returning HTTP `200`.
