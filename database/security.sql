-- =============================================================================
-- StockPulse — Data Control Language (MySQL 8.0+): roles, users, privileges
-- Optional. Run manually as root AFTER setup_database.py, e.g.
--     mysql -u root -p < database/security.sql
-- Demonstrates least privilege: the web app does not need DROP/ALTER/GRANT.
-- Change the passwords before using this anywhere real.
-- =============================================================================

USE stock_portfolio_db;

DROP ROLE IF EXISTS 'sp_app_role', 'sp_analyst_role', 'sp_auditor_role';
CREATE ROLE 'sp_app_role', 'sp_analyst_role', 'sp_auditor_role';

-- 1. Application role: DML on business tables, nothing structural
GRANT SELECT, INSERT, UPDATE, DELETE ON stock_portfolio_db.* TO 'sp_app_role';
GRANT EXECUTE ON stock_portfolio_db.* TO 'sp_app_role';
-- The ledgers are append-only for the app (triggers also block UPDATE/DELETE)
REVOKE UPDATE, DELETE ON stock_portfolio_db.Transactions      FROM 'sp_app_role';
REVOKE UPDATE, DELETE ON stock_portfolio_db.Fund_Transactions FROM 'sp_app_role';
REVOKE UPDATE, DELETE ON stock_portfolio_db.Audit_Log         FROM 'sp_app_role';

-- 2. Analyst role: read-only access to the reporting views only
GRANT SELECT ON stock_portfolio_db.vw_market_quotes             TO 'sp_analyst_role';
GRANT SELECT ON stock_portfolio_db.vw_sector_performance        TO 'sp_analyst_role';
GRANT SELECT ON stock_portfolio_db.vw_daily_transaction_summary TO 'sp_analyst_role';
GRANT SELECT ON stock_portfolio_db.vw_stock_wise_investment     TO 'sp_analyst_role';
GRANT SELECT ON stock_portfolio_db.vw_leaderboard               TO 'sp_analyst_role';
GRANT SELECT ON stock_portfolio_db.vw_stock_technicals          TO 'sp_analyst_role';

-- 3. Auditor role: read compliance & login projections; hide credentials
GRANT SELECT ON stock_portfolio_db.Audit_Log        TO 'sp_auditor_role';
GRANT SELECT ON stock_portfolio_db.vw_login_history TO 'sp_auditor_role';
GRANT SELECT (user_id, name, email, role, account_status, failed_login_attempts, locked_until, last_login_at, created_at)
      ON stock_portfolio_db.Users TO 'sp_auditor_role';            -- no password_hash, no reset_token_hash, no cash_balance

-- Users bound to roles (localhost only)
DROP USER IF EXISTS 'sp_app'@'localhost', 'sp_analyst'@'localhost', 'sp_auditor'@'localhost';
CREATE USER 'sp_app'@'localhost'     IDENTIFIED BY 'ChangeMe_App#2026'     DEFAULT ROLE 'sp_app_role';
CREATE USER 'sp_analyst'@'localhost' IDENTIFIED BY 'ChangeMe_Analyst#2026' DEFAULT ROLE 'sp_analyst_role';
CREATE USER 'sp_auditor'@'localhost' IDENTIFIED BY 'ChangeMe_Auditor#2026' DEFAULT ROLE 'sp_auditor_role';
GRANT 'sp_app_role'     TO 'sp_app'@'localhost';
GRANT 'sp_analyst_role' TO 'sp_analyst'@'localhost';
GRANT 'sp_auditor_role' TO 'sp_auditor'@'localhost';

-- Inspect the result
SHOW GRANTS FOR 'sp_auditor'@'localhost' USING 'sp_auditor_role';
-- To run the app with least privilege: set MYSQL_USER=sp_app and MYSQL_PASSWORD in .env
