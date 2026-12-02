# Relational Schema (16 relations)

Notation: **PK** underlined as `PK`, foreign keys as `FK → Table`. Full DDL: `database/schema.sql` (MySQL) and `database/schema_sqlite.sql`.

| # | Relation | Attributes | Keys & constraints |
|---|---|---|---|
| 1 | **Roles** | role_id, role_name, description | PK role_id · UNIQUE role_name |
| 2 | **Users** | user_id, name, email, phone, password_hash, cash_balance, account_status, failed_login_attempts, locked_until, last_login_at, created_at, updated_at | PK user_id · UNIQUE email · CHECK cash_balance ≥ 0 · CHECK email LIKE '%_@_%._%' · CHECK phone length 10–15 · ENUM status |
| 3 | **User_Roles** | user_id, role_id, assigned_by, assigned_at | PK (user_id, role_id) · FK user_id → Users CASCADE · FK role_id → Roles RESTRICT · FK assigned_by → Users SET NULL |
| 4 | **Sectors** | sector_id, sector_name, description | PK sector_id · UNIQUE sector_name |
| 5 | **Stocks** | stock_id, symbol, company_name, sector_id, exchange, current_price, previous_close, day_open, day_high, day_low, high_52w, low_52w, volume, shares_outstanding, is_active, listed_at, updated_at | PK stock_id · UNIQUE symbol · FK sector_id → Sectors RESTRICT · CHECK price > 0 · CHECK low_52w ≤ high_52w |
| 6 | **Stock_Price_History** | history_id, stock_id, trade_date, open/high/low/close_price, volume | PK history_id · UNIQUE (stock_id, trade_date) · FK → Stocks CASCADE · CHECK low ≤ open, close ≤ high |
| 7 | **Orders** | order_id, user_id, stock_id, order_side, order_type, quantity, limit_price, status, executed_price, status_reason, placed_at, updated_at | PK order_id · FK → Users, Stocks RESTRICT · CHECK qty > 0 · CHECK (MARKET ∧ limit NULL) ∨ (LIMIT ∧ limit > 0) · trigger-enforced state machine |
| 8 | **Transactions** | transaction_id, order_id, user_id, stock_id, transaction_type, quantity, price, total_amount, charges, net_amount, realized_pnl, transaction_date, transaction_time, transaction_status, created_at | PK transaction_id · UNIQUE order_id (1:1) · FK → Orders, Users, Stocks RESTRICT · CHECK realized_pnl only on SELL · immutable (triggers) |
| 9 | **Portfolio** | portfolio_id, user_id, stock_id, total_quantity, average_buy_price, updated_at | PK portfolio_id · UNIQUE (user_id, stock_id) · FK user → Users CASCADE · FK stock → Stocks RESTRICT · CHECK qty ≥ 0 |
| 10 | **Watchlist** | watchlist_id, user_id, stock_id, added_at | PK · UNIQUE (user_id, stock_id) · FKs CASCADE |
| 11 | **Fund_Transactions** | fund_txn_id, user_id, txn_type, direction, amount, reference_id, description, created_at | PK · FK user → Users RESTRICT · FK reference_id → Transactions · CHECK amount > 0 · CHECK type/direction pairing · immutable |
| 12 | **Price_Alerts** | alert_id, user_id, stock_id, alert_condition, target_price, status, triggered_price, is_read, created_at, triggered_at | PK · FKs CASCADE · CHECK target > 0 · fired by trigger |
| 13 | **Audit_Log** | log_id, acting_user_id, affected_user_id, action, table_name, record_id, previous_value, new_value, description, ip_address, action_timestamp | PK · FKs → Users SET NULL · immutable |
| 14 | **Login_History** | login_id, user_id, email_attempted, portal, status, ip_address, user_agent, attempted_at | PK · FK → Users SET NULL |
| 15 | **Password_Reset** | reset_id, user_id, reset_token_hash, expiry_time, is_used, created_at | PK · UNIQUE token hash (SHA-256) · FK → Users CASCADE |
| 16 | **System_Settings** | setting_key, setting_value, updated_at | PK setting_key |

## Views (13, `database/views.sql`, identical on both engines)

`vw_market_quotes`, `vw_portfolio_summary`, `vw_user_performance`, `vw_leaderboard`, `vw_sector_performance`, `vw_daily_transaction_summary`, `vw_user_role_overview`, `vw_stock_wise_investment`, `vw_order_book`, `vw_fund_statement`, `vw_cash_reconciliation`, `vw_holdings_reconciliation`, `vw_stock_technicals`.

## Triggers

MySQL (`triggers.sql`, 13) and SQLite (`triggers_sqlite.sql`, 12; MySQL splits range upkeep into a BEFORE trigger): candle upsert, 52-week/day range, price alerts, negative cash, negative holdings, default role + audit on sign-up, immutable Transactions / Fund_Transactions / Audit_Log (update + delete), order state machine.

## Stored routines (MySQL, `procedures.sql`)

Functions `fn_brokerage`, `fn_user_net_worth`; procedures `sp_buy_stock`, `sp_sell_stock`, `sp_update_stock_price`, `sp_assign_role`, `sp_deposit_funds`, `sp_withdraw_funds`, `sp_cancel_order`, `sp_generate_price_history` (cursor + loop).

## Indexes (`indexes.sql`, 24 secondary)

Composite indexes follow "equality first, range last", e.g. `idx_tx_user_date (user_id, transaction_date)`, `idx_orders_status_stock (status, stock_id)` for the matching engine, `idx_fund_user_created (user_id, created_at)` for the running-balance window.
