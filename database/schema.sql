-- =============================================================================
-- StockPulse — Stock Market Portfolio Management System
-- Schema v3 (MySQL 8.0.16+, InnoDB, utf8mb4)
--
-- 9 relations in 3NF/BCNF (3 tables per team member):
--   Member 1 (Identity, Security & Cash Ledger): Users, Audit_Log, Fund_Transactions
--   Member 2 (Market, History & Alerts):         Stocks, Stock_Price_History, Price_Alerts
--   Member 3 (Trading & Portfolio):              Orders, Transactions, Portfolio
--
-- Derived values (day change, market cap, running balances, P&L) are NOT
-- stored; they are computed dynamically in views (see views.sql).
-- =============================================================================

CREATE DATABASE IF NOT EXISTS stock_portfolio_db
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

USE stock_portfolio_db;

SET FOREIGN_KEY_CHECKS = 0;
DROP TABLE IF EXISTS System_Settings;
DROP TABLE IF EXISTS Password_Reset;
DROP TABLE IF EXISTS Login_History;
DROP TABLE IF EXISTS Audit_Log;
DROP TABLE IF EXISTS Price_Alerts;
DROP TABLE IF EXISTS Fund_Transactions;
DROP TABLE IF EXISTS Watchlist;
DROP TABLE IF EXISTS Portfolio;
DROP TABLE IF EXISTS Transactions;
DROP TABLE IF EXISTS Orders;
DROP TABLE IF EXISTS Stock_Price_History;
DROP TABLE IF EXISTS Stocks;
DROP TABLE IF EXISTS Sectors;
DROP TABLE IF EXISTS User_Roles;
DROP TABLE IF EXISTS Users;
DROP TABLE IF EXISTS Roles;
SET FOREIGN_KEY_CHECKS = 1;

-- -----------------------------------------------------------------------------
-- 1. Users — investor & staff accounts, RBAC role (self-FK assigner),
--    paper-trading cash wallet, lockout state & single-use reset token
-- -----------------------------------------------------------------------------
CREATE TABLE Users (
    user_id                INT           NOT NULL AUTO_INCREMENT,
    name                   VARCHAR(100)  NOT NULL,
    email                  VARCHAR(120)  NOT NULL,
    phone                  VARCHAR(15)   NOT NULL,
    password_hash          VARCHAR(255)  NOT NULL,
    role                   ENUM('SUPER_ADMIN','ADMIN','USER') NOT NULL DEFAULT 'USER',
    role_assigned_by       INT           NULL,
    role_assigned_at       TIMESTAMP     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    cash_balance           DECIMAL(15,2) NOT NULL DEFAULT 100000.00,
    account_status         ENUM('ACTIVE','SUSPENDED','CLOSED') NOT NULL DEFAULT 'ACTIVE',
    failed_login_attempts  INT           NOT NULL DEFAULT 0,
    locked_until           DATETIME      NULL,
    last_login_at          DATETIME      NULL,
    reset_token_hash       CHAR(64)      NULL,
    reset_expiry           DATETIME      NULL,
    reset_used             TINYINT(1)    NOT NULL DEFAULT 0,
    created_at             TIMESTAMP     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at             TIMESTAMP     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT pk_users PRIMARY KEY (user_id),
    CONSTRAINT uq_users_email UNIQUE (email),
    CONSTRAINT uq_users_reset_token UNIQUE (reset_token_hash),
    CONSTRAINT fk_users_assigner FOREIGN KEY (role_assigned_by) REFERENCES Users(user_id) ON DELETE SET NULL ON UPDATE CASCADE,
    CONSTRAINT chk_users_cash   CHECK (cash_balance >= 0.00),
    CONSTRAINT chk_users_email  CHECK (email LIKE '%_@_%._%'),
    CONSTRAINT chk_users_phone  CHECK (CHAR_LENGTH(phone) BETWEEN 10 AND 15),
    CONSTRAINT chk_users_failed CHECK (failed_login_attempts >= 0),
    CONSTRAINT chk_users_reset  CHECK (reset_token_hash IS NULL OR reset_expiry IS NOT NULL)
) ENGINE=InnoDB;

-- -----------------------------------------------------------------------------
-- 2. Stocks — listed equities with live quote & constrained sector_name (3NF).
--    day_change / day_change_percent / market cap are derived in vw_market_quotes.
-- -----------------------------------------------------------------------------
CREATE TABLE Stocks (
    stock_id            INT           NOT NULL AUTO_INCREMENT,
    symbol              VARCHAR(15)   NOT NULL,
    company_name        VARCHAR(120)  NOT NULL,
    sector_name         ENUM(
                            'Automobile','Banking & Finance','Conglomerate','Consumer Goods',
                            'Energy & Petrochem','Financial Services','FMCG','Healthcare & Pharma',
                            'Information Tech','Infrastructure','Power & Utilities','Telecommunications'
                        )             NOT NULL,
    exchange            ENUM('NSE','BSE') NOT NULL DEFAULT 'NSE',
    current_price       DECIMAL(12,2) NOT NULL,
    previous_close      DECIMAL(12,2) NOT NULL,
    day_open            DECIMAL(12,2) NULL,
    day_high            DECIMAL(12,2) NULL,
    day_low             DECIMAL(12,2) NULL,
    high_52w            DECIMAL(12,2) NULL,
    low_52w             DECIMAL(12,2) NULL,
    volume              BIGINT        NOT NULL DEFAULT 0,
    shares_outstanding  BIGINT        NOT NULL DEFAULT 0,
    is_active           TINYINT(1)    NOT NULL DEFAULT 1,
    listed_at           TIMESTAMP     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at          TIMESTAMP     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT pk_stocks PRIMARY KEY (stock_id),
    CONSTRAINT uq_stocks_symbol UNIQUE (symbol),
    CONSTRAINT chk_stocks_price  CHECK (current_price > 0),
    CONSTRAINT chk_stocks_prev   CHECK (previous_close > 0),
    CONSTRAINT chk_stocks_52w    CHECK (high_52w IS NULL OR low_52w IS NULL OR low_52w <= high_52w),
    CONSTRAINT chk_stocks_vol    CHECK (volume >= 0 AND shares_outstanding >= 0),
    CONSTRAINT chk_stocks_active CHECK (is_active IN (0, 1))
) ENGINE=InnoDB;

-- -----------------------------------------------------------------------------
-- 3. Stock_Price_History — one OHLCV candle per stock per trading day.
--    Today's candle is maintained automatically by trg_stocks_after_update_candle.
-- -----------------------------------------------------------------------------
CREATE TABLE Stock_Price_History (
    history_id   INT           NOT NULL AUTO_INCREMENT,
    stock_id     INT           NOT NULL,
    trade_date   DATE          NOT NULL,
    open_price   DECIMAL(12,2) NOT NULL,
    high_price   DECIMAL(12,2) NOT NULL,
    low_price    DECIMAL(12,2) NOT NULL,
    close_price  DECIMAL(12,2) NOT NULL,
    volume       BIGINT        NOT NULL DEFAULT 0,
    CONSTRAINT pk_price_history PRIMARY KEY (history_id),
    CONSTRAINT uq_price_history_day UNIQUE (stock_id, trade_date),
    CONSTRAINT fk_history_stock FOREIGN KEY (stock_id) REFERENCES Stocks(stock_id) ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT chk_history_positive CHECK (low_price > 0 AND open_price > 0 AND close_price > 0),
    CONSTRAINT chk_history_range CHECK (high_price >= low_price
        AND open_price BETWEEN low_price AND high_price
        AND close_price BETWEEN low_price AND high_price)
) ENGINE=InnoDB;

-- -----------------------------------------------------------------------------
-- 4. Orders — order book (MARKET / LIMIT). Status is a state machine:
--    PENDING -> EXECUTED | CANCELLED | REJECTED (enforced by trigger)
-- -----------------------------------------------------------------------------
CREATE TABLE Orders (
    order_id        INT           NOT NULL AUTO_INCREMENT,
    user_id         INT           NOT NULL,
    stock_id        INT           NOT NULL,
    order_side      ENUM('BUY','SELL')      NOT NULL,
    order_type      ENUM('MARKET','LIMIT')  NOT NULL DEFAULT 'MARKET',
    quantity        INT           NOT NULL,
    limit_price     DECIMAL(12,2) NULL,
    status          ENUM('PENDING','EXECUTED','CANCELLED','REJECTED') NOT NULL DEFAULT 'PENDING',
    executed_price  DECIMAL(12,2) NULL,
    status_reason   VARCHAR(255)  NULL,
    placed_at       DATETIME      NOT NULL,
    updated_at      DATETIME      NULL,
    CONSTRAINT pk_orders PRIMARY KEY (order_id),
    CONSTRAINT fk_orders_user  FOREIGN KEY (user_id)  REFERENCES Users(user_id)   ON DELETE RESTRICT ON UPDATE CASCADE,
    CONSTRAINT fk_orders_stock FOREIGN KEY (stock_id) REFERENCES Stocks(stock_id) ON DELETE RESTRICT ON UPDATE CASCADE,
    CONSTRAINT chk_orders_qty CHECK (quantity > 0),
    CONSTRAINT chk_orders_limit CHECK (
        (order_type = 'MARKET' AND limit_price IS NULL) OR
        (order_type = 'LIMIT'  AND limit_price > 0)),
    CONSTRAINT chk_orders_exec CHECK (status <> 'EXECUTED' OR executed_price > 0)
) ENGINE=InnoDB;

-- -----------------------------------------------------------------------------
-- 5. Transactions — immutable trade book (one row per executed order, 1:1).
--    Rows can never be updated or deleted (see triggers.sql).
-- -----------------------------------------------------------------------------
CREATE TABLE Transactions (
    transaction_id      INT           NOT NULL AUTO_INCREMENT,
    order_id            INT           NULL,
    user_id             INT           NOT NULL,
    stock_id            INT           NOT NULL,
    transaction_type    ENUM('BUY','SELL') NOT NULL,
    quantity            INT           NOT NULL,
    price               DECIMAL(12,2) NOT NULL,
    total_amount        DECIMAL(15,2) NOT NULL,       -- gross = quantity * price
    charges             DECIMAL(10,2) NOT NULL DEFAULT 0.00,
    net_amount          DECIMAL(15,2) NOT NULL,       -- BUY: gross + charges, SELL: gross - charges
    realized_pnl        DECIMAL(15,2) NULL,           -- SELL only, snapshot at execution
    transaction_date    DATE          NOT NULL,
    transaction_time    TIME          NOT NULL,
    transaction_status  ENUM('COMPLETED','FAILED','PENDING') NOT NULL DEFAULT 'COMPLETED',
    created_at          TIMESTAMP     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT pk_transactions PRIMARY KEY (transaction_id),
    CONSTRAINT uq_transactions_order UNIQUE (order_id),
    CONSTRAINT fk_tx_order FOREIGN KEY (order_id) REFERENCES Orders(order_id) ON DELETE RESTRICT ON UPDATE CASCADE,
    CONSTRAINT fk_tx_user  FOREIGN KEY (user_id)  REFERENCES Users(user_id)   ON DELETE RESTRICT ON UPDATE CASCADE,
    CONSTRAINT fk_tx_stock FOREIGN KEY (stock_id) REFERENCES Stocks(stock_id) ON DELETE RESTRICT ON UPDATE CASCADE,
    CONSTRAINT chk_tx_qty    CHECK (quantity > 0),
    CONSTRAINT chk_tx_price  CHECK (price > 0),
    CONSTRAINT chk_tx_amount CHECK (total_amount >= 0 AND charges >= 0 AND net_amount >= 0),
    CONSTRAINT chk_tx_pnl    CHECK (transaction_type = 'SELL' OR realized_pnl IS NULL)
) ENGINE=InnoDB;

-- -----------------------------------------------------------------------------
-- 6. Portfolio — M:N junction Users <-> Stocks (holdings + watchlist)
--    Holdings: total_quantity > 0; Watchlist: is_watchlisted = 1
-- -----------------------------------------------------------------------------
CREATE TABLE Portfolio (
    portfolio_id       INT           NOT NULL AUTO_INCREMENT,
    user_id            INT           NOT NULL,
    stock_id           INT           NOT NULL,
    total_quantity     INT           NOT NULL DEFAULT 0,
    average_buy_price  DECIMAL(12,2) NOT NULL DEFAULT 0.00,
    is_watchlisted     TINYINT(1)    NOT NULL DEFAULT 0,
    watchlisted_at     DATETIME      NULL,
    updated_at         TIMESTAMP     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT pk_portfolio PRIMARY KEY (portfolio_id),
    CONSTRAINT uq_portfolio_user_stock UNIQUE (user_id, stock_id),
    CONSTRAINT fk_portfolio_user  FOREIGN KEY (user_id)  REFERENCES Users(user_id)   ON DELETE CASCADE  ON UPDATE CASCADE,
    CONSTRAINT fk_portfolio_stock FOREIGN KEY (stock_id) REFERENCES Stocks(stock_id) ON DELETE RESTRICT ON UPDATE CASCADE,
    CONSTRAINT chk_portfolio_qty    CHECK (total_quantity >= 0),
    CONSTRAINT chk_portfolio_avg    CHECK (average_buy_price >= 0),
    CONSTRAINT chk_portfolio_watch  CHECK (is_watchlisted IN (0, 1)),
    CONSTRAINT chk_portfolio_active CHECK (total_quantity > 0 OR is_watchlisted = 1)
) ENGINE=InnoDB;

-- -----------------------------------------------------------------------------
-- 7. Fund_Transactions — double-entry style cash ledger.
--    Invariant: Users.cash_balance = SUM(credits) - SUM(debits). Immutable.
-- -----------------------------------------------------------------------------
CREATE TABLE Fund_Transactions (
    fund_txn_id   INT           NOT NULL AUTO_INCREMENT,
    user_id       INT           NOT NULL,
    txn_type      ENUM('OPENING_BALANCE','DEPOSIT','WITHDRAWAL','TRADE_BUY','TRADE_SELL','ADJUSTMENT') NOT NULL,
    direction     ENUM('CREDIT','DEBIT') NOT NULL,
    amount        DECIMAL(15,2) NOT NULL,
    reference_id  INT           NULL,          -- Transactions.transaction_id for trade entries
    description   VARCHAR(255)  NULL,
    created_at    DATETIME      NOT NULL,
    CONSTRAINT pk_fund_txn PRIMARY KEY (fund_txn_id),
    CONSTRAINT fk_fund_user FOREIGN KEY (user_id)      REFERENCES Users(user_id)               ON DELETE RESTRICT ON UPDATE CASCADE,
    CONSTRAINT fk_fund_tx   FOREIGN KEY (reference_id) REFERENCES Transactions(transaction_id) ON DELETE RESTRICT ON UPDATE CASCADE,
    CONSTRAINT chk_fund_amount CHECK (amount > 0),
    CONSTRAINT chk_fund_direction CHECK (
        (txn_type IN ('OPENING_BALANCE','DEPOSIT','TRADE_SELL') AND direction = 'CREDIT') OR
        (txn_type IN ('WITHDRAWAL','TRADE_BUY') AND direction = 'DEBIT') OR
        (txn_type = 'ADJUSTMENT'))
) ENGINE=InnoDB;

-- -----------------------------------------------------------------------------
-- 8. Price_Alerts — fired inside the database by trg_stocks_after_update_alerts
-- -----------------------------------------------------------------------------
CREATE TABLE Price_Alerts (
    alert_id         INT           NOT NULL AUTO_INCREMENT,
    user_id          INT           NOT NULL,
    stock_id         INT           NOT NULL,
    alert_condition  ENUM('ABOVE','BELOW') NOT NULL,
    target_price     DECIMAL(12,2) NOT NULL,
    status           ENUM('ACTIVE','TRIGGERED','CANCELLED') NOT NULL DEFAULT 'ACTIVE',
    triggered_price  DECIMAL(12,2) NULL,
    is_read          TINYINT(1)    NOT NULL DEFAULT 0,
    created_at       DATETIME      NOT NULL,
    triggered_at     DATETIME      NULL,
    CONSTRAINT pk_alerts PRIMARY KEY (alert_id),
    CONSTRAINT fk_alerts_user  FOREIGN KEY (user_id)  REFERENCES Users(user_id)   ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT fk_alerts_stock FOREIGN KEY (stock_id) REFERENCES Stocks(stock_id) ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT chk_alerts_target CHECK (target_price > 0)
) ENGINE=InnoDB;

-- -----------------------------------------------------------------------------
-- 9. Audit_Log — unified tamper-proof log: compliance actions, login security
--    attempts (log_category = 'LOGIN'), and persisted system settings
-- -----------------------------------------------------------------------------
CREATE TABLE Audit_Log (
    log_id            INT          NOT NULL AUTO_INCREMENT,
    log_category      ENUM('AUDIT','LOGIN') NOT NULL DEFAULT 'AUDIT',
    acting_user_id    INT          NULL,
    affected_user_id  INT          NULL,
    action            VARCHAR(50)  NOT NULL,
    table_name        VARCHAR(50)  NULL,
    record_id         INT          NULL,
    previous_value    TEXT         NULL,
    new_value         TEXT         NULL,
    description       TEXT         NULL,
    email_attempted   VARCHAR(120) NULL,
    portal            ENUM('INVESTOR','ADMIN') NULL,
    login_status      ENUM('SUCCESS','FAILED','LOCKED','BLOCKED') NULL,
    ip_address        VARCHAR(45)  NULL,
    user_agent        VARCHAR(255) NULL,
    action_timestamp  TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT pk_audit PRIMARY KEY (log_id),
    CONSTRAINT fk_audit_actor  FOREIGN KEY (acting_user_id)   REFERENCES Users(user_id) ON DELETE SET NULL ON UPDATE CASCADE,
    CONSTRAINT fk_audit_target FOREIGN KEY (affected_user_id) REFERENCES Users(user_id) ON DELETE SET NULL ON UPDATE CASCADE,
    CONSTRAINT chk_audit_shape CHECK (
        (log_category = 'AUDIT' AND table_name IS NOT NULL) OR
        (log_category = 'LOGIN' AND email_attempted IS NOT NULL AND portal IS NOT NULL AND login_status IS NOT NULL)
    )
) ENGINE=InnoDB;
