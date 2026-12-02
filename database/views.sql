-- =============================================================================
-- StockPulse — Views (portable: identical on MySQL 8 and SQLite 3.25+)
-- 15 views covering derived quotes, portfolio/watchlist separation, RBAC,
-- login security projection, reconciliation, and window-function analytics.
-- =============================================================================

USE stock_portfolio_db;

DROP VIEW IF EXISTS vw_stock_market_overview;
DROP VIEW IF EXISTS vw_watchlist;
DROP VIEW IF EXISTS vw_login_history;
DROP VIEW IF EXISTS vw_stock_technicals;
DROP VIEW IF EXISTS vw_holdings_reconciliation;
DROP VIEW IF EXISTS vw_cash_reconciliation;
DROP VIEW IF EXISTS vw_fund_statement;
DROP VIEW IF EXISTS vw_order_book;
DROP VIEW IF EXISTS vw_stock_wise_investment;
DROP VIEW IF EXISTS vw_user_role_overview;
DROP VIEW IF EXISTS vw_daily_transaction_summary;
DROP VIEW IF EXISTS vw_sector_performance;
DROP VIEW IF EXISTS vw_leaderboard;
DROP VIEW IF EXISTS vw_user_performance;
DROP VIEW IF EXISTS vw_portfolio_summary;
DROP VIEW IF EXISTS vw_market_quotes;

-- 1. Live quote board: derived change %, market cap (never stored -> 3NF)
CREATE VIEW vw_market_quotes AS
SELECT
    s.stock_id, s.symbol, s.company_name, s.sector_name AS sector, s.sector_name, s.exchange,
    s.current_price, s.previous_close, s.day_open, s.day_high, s.day_low,
    s.high_52w, s.low_52w, s.volume, s.shares_outstanding, s.is_active, s.updated_at,
    ROUND(s.current_price - s.previous_close, 2) AS day_change,
    ROUND(CASE WHEN s.previous_close > 0
               THEN (s.current_price - s.previous_close) * 100.0 / s.previous_close
               ELSE 0 END, 2) AS day_change_percent,
    ROUND(s.current_price * s.shares_outstanding / 10000000.0, 2) AS market_cap_cr
FROM Stocks s;

-- 2. Holdings valued at the live price with unrealised P&L
CREATE VIEW vw_portfolio_summary AS
SELECT
    p.portfolio_id, p.user_id, u.name AS user_name, p.stock_id, q.symbol, q.company_name, q.sector,
    p.total_quantity, p.average_buy_price, q.current_price, q.previous_close,
    q.day_change, q.day_change_percent,
    ROUND(p.total_quantity * p.average_buy_price, 2) AS total_investment,
    ROUND(p.total_quantity * q.current_price, 2) AS current_value,
    ROUND(p.total_quantity * (q.current_price - p.average_buy_price), 2) AS profit_loss,
    ROUND(CASE WHEN p.average_buy_price > 0
               THEN (q.current_price - p.average_buy_price) * 100.0 / p.average_buy_price
               ELSE 0 END, 2) AS profit_loss_percent,
    ROUND(p.total_quantity * (q.current_price - q.previous_close), 2) AS day_pnl,
    p.updated_at AS last_updated
FROM Portfolio p
JOIN Users u ON u.user_id = p.user_id
JOIN vw_market_quotes q ON q.stock_id = p.stock_id
WHERE p.total_quantity > 0;

-- 3. Per-user performance (derived tables avoid JOIN fan-out double counting)
CREATE VIEW vw_user_performance AS
SELECT
    u.user_id, u.name, u.email, u.role, u.account_status, u.cash_balance,
    COALESCE(h.holdings_count, 0) AS holdings_count,
    COALESCE(h.invested, 0) AS total_invested,
    COALESCE(h.current_value, 0) AS current_value,
    ROUND(COALESCE(h.current_value, 0) - COALESCE(h.invested, 0), 2) AS unrealized_pnl,
    COALESCE(r.realized_pnl, 0) AS realized_pnl,
    ROUND(u.cash_balance + COALESCE(h.current_value, 0), 2) AS net_worth
FROM Users u
LEFT JOIN (
    SELECT p.user_id, COUNT(*) AS holdings_count,
           ROUND(SUM(p.total_quantity * p.average_buy_price), 2) AS invested,
           ROUND(SUM(p.total_quantity * s.current_price), 2) AS current_value
    FROM Portfolio p JOIN Stocks s ON s.stock_id = p.stock_id
    WHERE p.total_quantity > 0
    GROUP BY p.user_id
) h ON h.user_id = u.user_id
LEFT JOIN (
    SELECT user_id, ROUND(SUM(realized_pnl), 2) AS realized_pnl
    FROM Transactions WHERE transaction_type = 'SELL'
    GROUP BY user_id
) r ON r.user_id = u.user_id;

-- 4. Investor leaderboard ranked with window functions
CREATE VIEW vw_leaderboard AS
SELECT
    perf.user_id, perf.name, perf.net_worth, perf.holdings_count, perf.realized_pnl,
    COALESCE(f.net_deposits, 0) AS net_deposits,
    ROUND(perf.net_worth - COALESCE(f.net_deposits, 0), 2) AS total_return,
    ROUND(CASE WHEN COALESCE(f.net_deposits, 0) > 0
               THEN (perf.net_worth - f.net_deposits) * 100.0 / f.net_deposits ELSE 0 END, 2) AS return_percent,
    RANK() OVER (ORDER BY CASE WHEN COALESCE(f.net_deposits, 0) > 0
                               THEN (perf.net_worth - f.net_deposits) / f.net_deposits ELSE 0 END DESC) AS return_rank,
    DENSE_RANK() OVER (ORDER BY perf.net_worth DESC) AS net_worth_rank
FROM vw_user_performance perf
LEFT JOIN (
    SELECT user_id,
           SUM(CASE WHEN txn_type IN ('OPENING_BALANCE', 'DEPOSIT') THEN amount
                    WHEN txn_type = 'WITHDRAWAL' THEN -amount
                    WHEN txn_type = 'ADJUSTMENT' AND direction = 'CREDIT' THEN amount
                    WHEN txn_type = 'ADJUSTMENT' AND direction = 'DEBIT' THEN -amount
                    ELSE 0 END) AS net_deposits
    FROM Fund_Transactions
    GROUP BY user_id
) f ON f.user_id = perf.user_id
WHERE perf.account_status = 'ACTIVE' AND perf.role = 'USER';

-- 5. Sector heat map: GROUP BY with aggregates directly over Stocks
CREATE VIEW vw_sector_performance AS
SELECT
    s.sector_name,
    COUNT(s.stock_id) AS stock_count,
    ROUND(AVG(CASE WHEN s.previous_close > 0
                   THEN (s.current_price - s.previous_close) * 100.0 / s.previous_close END), 2) AS avg_change_percent,
    ROUND(COALESCE(SUM(s.current_price * s.shares_outstanding), 0) / 10000000.0, 2) AS sector_market_cap_cr,
    COALESCE(SUM(s.volume), 0) AS total_volume
FROM Stocks s
WHERE s.is_active = 1
GROUP BY s.sector_name;

-- 6. Daily turnover by side
CREATE VIEW vw_daily_transaction_summary AS
SELECT
    t.transaction_date, t.transaction_type,
    COUNT(*) AS total_transactions,
    SUM(t.quantity) AS total_volume_traded,
    ROUND(SUM(t.total_amount), 2) AS total_turnover,
    ROUND(SUM(t.charges), 2) AS total_charges,
    ROUND(AVG(t.price), 2) AS average_execution_price
FROM Transactions t
WHERE t.transaction_status = 'COMPLETED'
GROUP BY t.transaction_date, t.transaction_type;

-- 7. RBAC overview (self-join on Users for the role assigner)
CREATE VIEW vw_user_role_overview AS
SELECT u.user_id, u.name, u.email, u.account_status, u.role AS role_name,
       u.role_assigned_at AS assigned_at, assigner.name AS assigned_by_name
FROM Users u
LEFT JOIN Users assigner ON assigner.user_id = u.role_assigned_by;

-- 8. Platform-wide capital allocation per stock
CREATE VIEW vw_stock_wise_investment AS
SELECT
    s.stock_id, s.symbol, s.company_name, s.sector_name AS sector, s.current_price,
    COUNT(DISTINCT p.user_id) AS total_investors,
    COALESCE(SUM(p.total_quantity), 0) AS total_shares_held,
    ROUND(COALESCE(SUM(p.total_quantity * p.average_buy_price), 0), 2) AS total_capital_invested,
    ROUND(COALESCE(SUM(p.total_quantity * s.current_price), 0), 2) AS total_current_valuation,
    ROUND(COALESCE(SUM(p.total_quantity * (s.current_price - p.average_buy_price)), 0), 2) AS net_unrealized_pnl
FROM Stocks s
LEFT JOIN Portfolio p ON p.stock_id = s.stock_id AND p.total_quantity > 0
GROUP BY s.stock_id, s.symbol, s.company_name, s.sector_name, s.current_price;

-- 9. Open order book with distance from the last traded price
CREATE VIEW vw_order_book AS
SELECT
    o.order_id, o.user_id, u.name AS user_name, o.stock_id, s.symbol, o.order_side, o.order_type,
    o.quantity, o.limit_price, s.current_price,
    ROUND((o.limit_price - s.current_price) * 100.0 / s.current_price, 2) AS distance_percent,
    ROUND(o.quantity * o.limit_price, 2) AS order_value, o.placed_at
FROM Orders o
JOIN Users u ON u.user_id = o.user_id
JOIN Stocks s ON s.stock_id = o.stock_id
WHERE o.status = 'PENDING';

-- 10. Bank-style statement: running balance via SUM() OVER (window function)
CREATE VIEW vw_fund_statement AS
SELECT
    f.fund_txn_id, f.user_id, f.txn_type, f.direction, f.amount, f.reference_id, f.description, f.created_at,
    CASE WHEN f.direction = 'CREDIT' THEN f.amount ELSE -f.amount END AS signed_amount,
    ROUND(SUM(CASE WHEN f.direction = 'CREDIT' THEN f.amount ELSE -f.amount END)
          OVER (PARTITION BY f.user_id ORDER BY f.created_at, f.fund_txn_id
                ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW), 2) AS running_balance
FROM Fund_Transactions f;

-- 11. Integrity check: wallet balance must equal the ledger sum
CREATE VIEW vw_cash_reconciliation AS
SELECT
    u.user_id, u.name, u.cash_balance,
    COALESCE(l.ledger_balance, 0) AS ledger_balance,
    ROUND(u.cash_balance - COALESCE(l.ledger_balance, 0), 2) AS difference,
    CASE WHEN ABS(u.cash_balance - COALESCE(l.ledger_balance, 0)) < 0.01 THEN 'BALANCED' ELSE 'MISMATCH' END AS status
FROM Users u
LEFT JOIN (
    SELECT user_id, ROUND(SUM(CASE WHEN direction = 'CREDIT' THEN amount ELSE -amount END), 2) AS ledger_balance
    FROM Fund_Transactions GROUP BY user_id
) l ON l.user_id = u.user_id;

-- 12. Integrity check: holdings must equal net traded quantity
CREATE VIEW vw_holdings_reconciliation AS
SELECT
    t.user_id, t.stock_id, s.symbol,
    SUM(CASE WHEN t.transaction_type = 'BUY' THEN t.quantity ELSE -t.quantity END) AS traded_quantity,
    COALESCE(p.total_quantity, 0) AS portfolio_quantity,
    CASE WHEN SUM(CASE WHEN t.transaction_type = 'BUY' THEN t.quantity ELSE -t.quantity END) = COALESCE(p.total_quantity, 0)
         THEN 'CONSISTENT' ELSE 'MISMATCH' END AS status
FROM Transactions t
JOIN Stocks s ON s.stock_id = t.stock_id
LEFT JOIN Portfolio p ON p.user_id = t.user_id AND p.stock_id = t.stock_id
WHERE t.transaction_status = 'COMPLETED'
GROUP BY t.user_id, t.stock_id, s.symbol, p.total_quantity;

-- 13. Technical indicators: moving averages and daily returns via window functions
CREATE VIEW vw_stock_technicals AS
SELECT
    h.stock_id, h.trade_date, h.open_price, h.high_price, h.low_price, h.close_price, h.volume,
    ROUND(AVG(h.close_price) OVER (PARTITION BY h.stock_id ORDER BY h.trade_date
                                   ROWS BETWEEN 19 PRECEDING AND CURRENT ROW), 2) AS sma_20,
    ROUND(AVG(h.close_price) OVER (PARTITION BY h.stock_id ORDER BY h.trade_date
                                   ROWS BETWEEN 49 PRECEDING AND CURRENT ROW), 2) AS sma_50,
    LAG(h.close_price) OVER (PARTITION BY h.stock_id ORDER BY h.trade_date) AS prev_close,
    ROUND((h.close_price - LAG(h.close_price) OVER (PARTITION BY h.stock_id ORDER BY h.trade_date)) * 100.0
          / LAG(h.close_price) OVER (PARTITION BY h.stock_id ORDER BY h.trade_date), 2) AS daily_return_pct
FROM Stock_Price_History h;

-- 14. Watchlist projection: isolates watchlisted rows inside Portfolio
CREATE VIEW vw_watchlist AS
SELECT
    p.portfolio_id, p.user_id, p.watchlisted_at AS added_at, q.*
FROM Portfolio p
JOIN vw_market_quotes q ON q.stock_id = p.stock_id
WHERE p.is_watchlisted = 1;

-- 15. Login security projection: isolates login attempts inside Audit_Log
CREATE VIEW vw_login_history AS
SELECT
    a.log_id AS login_id, a.acting_user_id AS user_id, a.email_attempted,
    a.portal, a.login_status AS status, a.ip_address, a.user_agent,
    a.action_timestamp AS attempted_at
FROM Audit_Log a
WHERE a.log_category = 'LOGIN';
