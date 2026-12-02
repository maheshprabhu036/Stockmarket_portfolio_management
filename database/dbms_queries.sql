-- =============================================================================
-- StockPulse — DBMS concept queries (9-table schema v3)
-- Every query runs live in Admin Console -> Data platform -> Query console.
-- =============================================================================

USE stock_portfolio_db;


-- #############################################################################
-- TRADING ACTIVITY
-- #############################################################################

-- Recent trades with investor and instrument
-- Concept: PK · FK · INNER JOIN
-- Every trade references a user (FK → Users.user_id) and a stock (FK → Stocks.stock_id). The INNER JOIN follows those keys to rebuild the full picture.
SELECT t.transaction_id, u.name AS investor, s.symbol, t.transaction_type AS side,
       t.quantity, t.price, t.total_amount, t.charges
FROM Transactions t
INNER JOIN Users  u ON u.user_id  = t.user_id
INNER JOIN Stocks s ON s.stock_id = t.stock_id
ORDER BY t.transaction_id DESC
LIMIT 15;

-- Turnover by sector and side
-- Concept: CROSS JOIN · Cartesian product
-- Builds every (sector, BUY/SELL) pair first, then LEFT JOINs real turnover so empty cells show 0.
SELECT g.sector_name, g.side, COALESCE(SUM(t.total_amount), 0) AS turnover
FROM (SELECT sec.sector_name, sd.side
      FROM (SELECT DISTINCT sector_name FROM Stocks) sec
      CROSS JOIN (SELECT 'BUY' AS side UNION SELECT 'SELL') sd) g
LEFT JOIN Stocks s ON s.sector_name = g.sector_name
LEFT JOIN Transactions t ON t.stock_id = s.stock_id AND t.transaction_type = g.side
GROUP BY g.sector_name, g.side
ORDER BY g.sector_name, g.side;

-- Buy vs sell volume by stock
-- Concept: CASE inside SUM · pivot
-- Turns BUY/SELL rows into columns with SUM(CASE ...).
SELECT s.symbol,
       SUM(CASE WHEN t.transaction_type = 'BUY'  THEN t.quantity ELSE 0 END) AS qty_bought,
       SUM(CASE WHEN t.transaction_type = 'SELL' THEN t.quantity ELSE 0 END) AS qty_sold,
       ROUND(SUM(CASE WHEN t.transaction_type = 'BUY' THEN t.total_amount ELSE 0 END), 2) AS buy_value,
       ROUND(SUM(CASE WHEN t.transaction_type = 'SELL' THEN t.total_amount ELSE 0 END), 2) AS sell_value
FROM Transactions t JOIN Stocks s ON s.stock_id = t.stock_id
GROUP BY s.symbol
ORDER BY buy_value DESC;

-- Largest trade per stock
-- Concept: Correlated subquery
-- The inner query re-runs for every outer row (it references t.stock_id from outside).
SELECT s.symbol, t.transaction_id, t.transaction_type, t.quantity, t.total_amount
FROM Transactions t JOIN Stocks s ON s.stock_id = t.stock_id
WHERE t.total_amount = (SELECT MAX(t2.total_amount) FROM Transactions t2
                        WHERE t2.stock_id = t.stock_id)
ORDER BY t.total_amount DESC;

-- Daily turnover, last 14 days
-- Concept: WITH RECURSIVE
-- Generates every calendar date (even days with no trades) and LEFT JOINs today's activity.
WITH RECURSIVE calendar(d) AS (
    SELECT date('now', 'localtime', '-13 days')
    UNION ALL
    SELECT date(d, '+1 day') FROM calendar WHERE d < date('now', 'localtime')
)
SELECT c.d AS trade_date, COUNT(t.transaction_id) AS trades,
       COALESCE(SUM(t.total_amount), 0) AS turnover
FROM calendar c
LEFT JOIN Transactions t ON t.transaction_date = c.d
GROUP BY c.d
ORDER BY c.d;
-- MySQL variant:
-- WITH RECURSIVE calendar(d) AS (
--     SELECT CURDATE() - INTERVAL 13 DAY
--     UNION ALL
--     SELECT d + INTERVAL 1 DAY FROM calendar WHERE d < CURDATE()
-- )
-- SELECT c.d AS trade_date, COUNT(t.transaction_id) AS trades,
--        COALESCE(SUM(t.total_amount), 0) AS turnover
-- FROM calendar c
-- LEFT JOIN Transactions t ON t.transaction_date = c.d
-- GROUP BY c.d
-- ORDER BY c.d;


-- #############################################################################
-- INVESTORS
-- #############################################################################

-- Holdings by investor
-- Concept: M:N · Junction table · GROUP_CONCAT
-- Users and Stocks are many-to-many. Portfolio (UNIQUE user_id, stock_id) resolves it; GROUP_CONCAT folds each investor's held symbols into one row.
SELECT u.name AS investor, COUNT(p.stock_id) AS stocks_held,
       GROUP_CONCAT(s.symbol, ', ') AS symbols
FROM Users u
JOIN Portfolio p ON p.user_id = u.user_id AND p.total_quantity > 0
JOIN Stocks s    ON s.stock_id = p.stock_id
GROUP BY u.user_id, u.name
ORDER BY stocks_held DESC;
-- MySQL variant:
-- SELECT u.name AS investor, COUNT(p.stock_id) AS stocks_held,
--        GROUP_CONCAT(s.symbol ORDER BY s.symbol SEPARATOR ', ') AS symbols
-- FROM Users u
-- JOIN Portfolio p ON p.user_id = u.user_id AND p.total_quantity > 0
-- JOIN Stocks s    ON s.stock_id = p.stock_id
-- GROUP BY u.user_id, u.name
-- ORDER BY stocks_held DESC;

-- Held vs watched symbols (client #3)
-- Concept: FULL OUTER JOIN · UNION
-- MySQL has no FULL OUTER JOIN, so it is emulated as LEFT JOIN ∪ RIGHT JOIN. Shows, for investor #3, stocks that are held, watched, or both.
SELECT h.symbol AS held, w.symbol AS watched
FROM (SELECT s.symbol FROM Portfolio p JOIN Stocks s ON s.stock_id = p.stock_id WHERE p.user_id = 3 AND p.total_quantity > 0) h
LEFT JOIN (SELECT s.symbol FROM Portfolio p JOIN Stocks s ON s.stock_id = p.stock_id WHERE p.user_id = 3 AND p.is_watchlisted = 1) w
       ON w.symbol = h.symbol
UNION
SELECT h.symbol, w.symbol
FROM (SELECT s.symbol FROM Portfolio p JOIN Stocks s ON s.stock_id = p.stock_id WHERE p.user_id = 3 AND p.is_watchlisted = 1) w
LEFT JOIN (SELECT s.symbol FROM Portfolio p JOIN Stocks s ON s.stock_id = p.stock_id WHERE p.user_id = 3 AND p.total_quantity > 0) h
       ON h.symbol = w.symbol;

-- Clients holding IT stocks
-- Concept: IN (subquery)
-- Nested subqueries: sector → stocks → holders.
SELECT user_id, name, email
FROM Users
WHERE user_id IN (SELECT p.user_id FROM Portfolio p
                  WHERE p.total_quantity > 0
                    AND p.stock_id IN (SELECT s.stock_id FROM Stocks s
                                       WHERE s.sector_name = 'Information Tech'));

-- Dormant clients (no trades)
-- Concept: EXISTS / NOT EXISTS
-- Anti-join: keep users for whom no matching Transactions row exists.
SELECT u.user_id, u.name, u.cash_balance, u.account_status
FROM Users u
WHERE u.role = 'USER'
  AND NOT EXISTS (SELECT 1 FROM Transactions t WHERE t.user_id = u.user_id);

-- Account activity feed (client #3)
-- Concept: UNION ALL
-- Trades and cash-ledger entries have different shapes; UNION ALL stacks them into one timeline.
SELECT 'TRADE' AS kind, t.transaction_date AS on_date, s.symbol AS item,
       t.transaction_type AS detail, t.net_amount AS amount
FROM Transactions t JOIN Stocks s ON s.stock_id = t.stock_id WHERE t.user_id = 3
UNION ALL
SELECT 'FUNDS', SUBSTR(f.created_at, 1, 10), f.txn_type, f.direction, f.amount
FROM Fund_Transactions f WHERE f.user_id = 3 AND f.reference_id IS NULL
ORDER BY on_date DESC;

-- Symbols both held and watched
-- Concept: INTERSECT (MySQL 8.0.31+)
-- Rows common to both result sets.
SELECT stock_id FROM Portfolio WHERE total_quantity > 0
INTERSECT
SELECT stock_id FROM Portfolio WHERE is_watchlisted = 1;

-- Top two positions per client
-- Concept: WITH (CTE) · ROW_NUMBER() OVER (PARTITION BY)
-- Classic "top-N per group" solved with a window function inside a common table expression.
WITH ranked AS (
    SELECT user_name, symbol, current_value,
           ROW_NUMBER() OVER (PARTITION BY user_id ORDER BY current_value DESC) AS rn
    FROM vw_portfolio_summary
)
SELECT user_name, rn AS position, symbol, current_value
FROM ranked
WHERE rn <= 2
ORDER BY user_name, rn;

-- Client performance ranking
-- Concept: Window functions · RANK · DENSE_RANK
-- vw_leaderboard ranks investors by return % and by net worth without collapsing rows.
SELECT return_rank, name, net_deposits, net_worth, total_return, return_percent, net_worth_rank
FROM vw_leaderboard
ORDER BY return_rank;

-- Live position valuation
-- Concept: CREATE VIEW · derived attributes
-- vw_portfolio_summary joins holdings with live quotes; value and P&L are computed, never stored.
SELECT user_name, symbol, total_quantity, average_buy_price, current_price,
       current_value, profit_loss, profit_loss_percent
FROM vw_portfolio_summary
ORDER BY profit_loss DESC;


-- #############################################################################
-- MARKET DATA
-- #############################################################################

-- Ownership by stock, incl. unheld
-- Concept: LEFT OUTER JOIN · COALESCE
-- Stocks without holdings still appear (NULLs from Portfolio become 0 via COALESCE).
SELECT s.symbol, s.company_name,
       COUNT(p.user_id) AS investors,
       COALESCE(SUM(p.total_quantity), 0) AS shares_held
FROM Stocks s
LEFT JOIN Portfolio p ON p.stock_id = s.stock_id AND p.total_quantity > 0
GROUP BY s.stock_id, s.symbol, s.company_name
ORDER BY investors DESC, s.symbol;

-- Listings per sector
-- Concept: RIGHT OUTER JOIN
-- Stocks are on the right side, so stocks with zero orders still appear.
SELECT s.symbol, s.sector_name, COUNT(o.order_id) AS orders,
       COALESCE(SUM(o.quantity), 0) AS ordered_qty
FROM Orders o
RIGHT JOIN Stocks s ON s.stock_id = o.stock_id
GROUP BY s.stock_id, s.symbol, s.sector_name
ORDER BY orders DESC, s.symbol;

-- Market summary
-- Concept: COUNT · SUM · AVG · MIN · MAX
-- Single-row summary of the listed universe.
SELECT COUNT(*) AS listed_stocks,
       ROUND(AVG(current_price), 2) AS avg_price,
       MIN(current_price) AS cheapest,
       MAX(current_price) AS most_expensive,
       SUM(volume) AS total_volume,
       ROUND(SUM(current_price * shares_outstanding) / 10000000.0, 0) AS market_cap_cr
FROM Stocks WHERE is_active = 1;

-- High-priced sectors (2+ listings)
-- Concept: GROUP BY · HAVING
-- HAVING filters groups after aggregation (WHERE cannot reference AVG()).
SELECT s.sector_name, COUNT(*) AS stocks,
       ROUND(AVG(s.current_price), 2) AS avg_price,
       MAX(s.current_price) AS max_price
FROM Stocks s
GROUP BY s.sector_name
HAVING COUNT(*) >= 2 AND AVG(s.current_price) > 1500
ORDER BY avg_price DESC;

-- Stocks above market average price
-- Concept: Scalar subquery
-- The inner query returns one value (the market average) used in the WHERE clause.
SELECT symbol, company_name, current_price
FROM Stocks
WHERE current_price > (SELECT AVG(current_price) FROM Stocks)
ORDER BY current_price DESC;

-- Untraded listings
-- Concept: EXCEPT / MINUS (MySQL 8.0.31+)
-- Rows in the first set but not the second.
SELECT symbol FROM Stocks
EXCEPT
SELECT s.symbol FROM Transactions t JOIN Stocks s ON s.stock_id = t.stock_id;

-- RELIANCE daily returns and moving averages
-- Concept: LAG · AVG() OVER (ROWS n PRECEDING)
-- Daily return = (close − previous close) / previous close; SMA-20 from a sliding window frame.
SELECT trade_date, close_price, prev_close, daily_return_pct, sma_20, sma_50
FROM vw_stock_technicals
WHERE stock_id = 1
ORDER BY trade_date DESC
LIMIT 20;


-- #############################################################################
-- RISK & COMPLIANCE
-- #############################################################################

-- Role assignments and approvers
-- Concept: SELF JOIN · table aliases
-- Users.role_assigned_by references Users again, so Users is joined to itself.
SELECT u.name AS user_name, u.role AS role_name, u.role_assigned_at AS assigned_at,
       COALESCE(a.name, 'system / self-registration') AS assigned_by
FROM Users u
LEFT JOIN Users a ON a.user_id = u.role_assigned_by
ORDER BY u.user_id;

-- Cash statement with running balance (client #3)
-- Concept: Window frame · ROWS UNBOUNDED PRECEDING
-- vw_fund_statement computes a bank-style running balance per user; the final value must equal Users.cash_balance.
SELECT fund_txn_id, created_at, txn_type, direction, amount, running_balance
FROM vw_fund_statement
WHERE user_id = 3
ORDER BY created_at, fund_txn_id;

-- Wallet vs ledger reconciliation
-- Concept: Consistency check · LEFT JOIN derived table
-- Every user's cash_balance must equal SUM(credits) − SUM(debits) in Fund_Transactions.
SELECT user_id, name, cash_balance, ledger_balance, difference, status
FROM vw_cash_reconciliation
ORDER BY status DESC, user_id;

-- Duplicate symbol mapping check
-- Concept: 3NF · FD symbol → company_name
-- If symbol → company_name holds, no symbol maps to two names. Zero rows = the FD holds.
SELECT s.symbol, COUNT(DISTINCT s.company_name) AS names
FROM Stocks s
GROUP BY s.symbol
HAVING COUNT(DISTINCT s.company_name) > 1;


-- #############################################################################
-- PERFORMANCE
-- #############################################################################

-- Client trade history (index check)
-- Concept: Composite B-Tree index idx_tx_user_date
-- Equality on user_id + range on transaction_date is served by the composite index. Press EXPLAIN to see the plan.
SELECT transaction_id, transaction_date, transaction_type, quantity, price
FROM Transactions
WHERE user_id = 3 AND transaction_date BETWEEN '2026-01-01' AND '2026-12-31'
ORDER BY transaction_date;
