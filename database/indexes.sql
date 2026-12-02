-- =============================================================================
-- StockPulse — Secondary B-Tree indexes (portable: MySQL 8 and SQLite)
-- Primary keys and UNIQUE constraints already create their own indexes.
-- Composite indexes follow the "equality columns first, range/sort last" rule.
-- =============================================================================

USE stock_portfolio_db;

-- Users: RBAC filtering and role-assigner self-joins
CREATE INDEX idx_users_role           ON Users (role);
CREATE INDEX idx_users_assigner       ON Users (role_assigned_by);

-- Market screens filter by sector and sort by symbol
CREATE INDEX idx_stocks_sector_name   ON Stocks (sector_name);
CREATE INDEX idx_stocks_active_symbol ON Stocks (is_active, symbol);

-- Order book: "my orders, newest first" and the matching engine's PENDING scan
CREATE INDEX idx_orders_user_placed   ON Orders (user_id, placed_at);
CREATE INDEX idx_orders_status_stock  ON Orders (status, stock_id);
CREATE INDEX idx_orders_stock         ON Orders (stock_id);

-- Trade book: statements by user and date range, per-stock history
CREATE INDEX idx_tx_user_date         ON Transactions (user_id, transaction_date);
CREATE INDEX idx_tx_stock             ON Transactions (stock_id);
CREATE INDEX idx_tx_date              ON Transactions (transaction_date);

-- Portfolio (holdings + watchlist): stock-side & watchlist scans
CREATE INDEX idx_portfolio_stock      ON Portfolio (stock_id);
CREATE INDEX idx_portfolio_watch      ON Portfolio (user_id, is_watchlisted);

-- Cash ledger statement (running balance window is ordered by created_at)
CREATE INDEX idx_fund_user_created    ON Fund_Transactions (user_id, created_at);
CREATE INDEX idx_fund_reference       ON Fund_Transactions (reference_id);

-- Alert trigger scans ACTIVE alerts for one stock on every price change
CREATE INDEX idx_alerts_stock_status  ON Price_Alerts (stock_id, status);
CREATE INDEX idx_alerts_user          ON Price_Alerts (user_id);

-- Unified compliance, login security & persisted settings monitoring
CREATE INDEX idx_audit_cat_time       ON Audit_Log (log_category, action_timestamp);
CREATE INDEX idx_audit_action         ON Audit_Log (action);
CREATE INDEX idx_audit_actor          ON Audit_Log (acting_user_id);
CREATE INDEX idx_audit_affected       ON Audit_Log (affected_user_id);
CREATE INDEX idx_audit_email          ON Audit_Log (log_category, email_attempted);
CREATE INDEX idx_audit_setting        ON Audit_Log (action, table_name, log_id);
