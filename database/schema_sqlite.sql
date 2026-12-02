-- =============================================================================
-- StockPulse — Schema v3, SQLite edition (portable/offline engine)
-- Same 9 relations, keys and CHECK constraints as schema.sql (MySQL).
-- =============================================================================

PRAGMA foreign_keys = OFF;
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
PRAGMA foreign_keys = ON;

CREATE TABLE Users (
    user_id                INTEGER PRIMARY KEY AUTOINCREMENT,
    name                   TEXT    NOT NULL,
    email                  TEXT    NOT NULL UNIQUE,
    phone                  TEXT    NOT NULL,
    password_hash          TEXT    NOT NULL,
    role                   TEXT    NOT NULL DEFAULT 'USER',
    role_assigned_by       INTEGER REFERENCES Users(user_id) ON DELETE SET NULL ON UPDATE CASCADE,
    role_assigned_at       TEXT    NOT NULL DEFAULT (datetime('now','localtime')),
    cash_balance           REAL    NOT NULL DEFAULT 100000.00,
    account_status         TEXT    NOT NULL DEFAULT 'ACTIVE',
    failed_login_attempts  INTEGER NOT NULL DEFAULT 0,
    locked_until           TEXT,
    last_login_at          TEXT,
    reset_token_hash       TEXT    UNIQUE,
    reset_expiry           TEXT,
    reset_used             INTEGER NOT NULL DEFAULT 0,
    created_at             TEXT    NOT NULL DEFAULT (datetime('now','localtime')),
    updated_at             TEXT    NOT NULL DEFAULT (datetime('now','localtime')),
    CONSTRAINT chk_users_role   CHECK (role IN ('SUPER_ADMIN','ADMIN','USER')),
    CONSTRAINT chk_users_cash   CHECK (cash_balance >= 0.00),
    CONSTRAINT chk_users_status CHECK (account_status IN ('ACTIVE','SUSPENDED','CLOSED')),
    CONSTRAINT chk_users_email  CHECK (email LIKE '%_@_%._%'),
    CONSTRAINT chk_users_phone  CHECK (length(phone) BETWEEN 10 AND 15),
    CONSTRAINT chk_users_failed CHECK (failed_login_attempts >= 0),
    CONSTRAINT chk_users_reset  CHECK (reset_token_hash IS NULL OR reset_expiry IS NOT NULL)
);

CREATE TABLE Stocks (
    stock_id            INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol              TEXT    NOT NULL UNIQUE,
    company_name        TEXT    NOT NULL,
    sector_name         TEXT    NOT NULL,
    exchange            TEXT    NOT NULL DEFAULT 'NSE',
    current_price       REAL    NOT NULL,
    previous_close      REAL    NOT NULL,
    day_open            REAL,
    day_high            REAL,
    day_low             REAL,
    high_52w            REAL,
    low_52w             REAL,
    volume              INTEGER NOT NULL DEFAULT 0,
    shares_outstanding  INTEGER NOT NULL DEFAULT 0,
    is_active           INTEGER NOT NULL DEFAULT 1,
    listed_at           TEXT    NOT NULL DEFAULT (datetime('now','localtime')),
    updated_at          TEXT    NOT NULL DEFAULT (datetime('now','localtime')),
    CONSTRAINT chk_stocks_sector   CHECK (sector_name IN (
        'Automobile','Banking & Finance','Conglomerate','Consumer Goods',
        'Energy & Petrochem','Financial Services','FMCG','Healthcare & Pharma',
        'Information Tech','Infrastructure','Power & Utilities','Telecommunications')),
    CONSTRAINT chk_stocks_exchange CHECK (exchange IN ('NSE','BSE')),
    CONSTRAINT chk_stocks_price    CHECK (current_price > 0),
    CONSTRAINT chk_stocks_prev     CHECK (previous_close > 0),
    CONSTRAINT chk_stocks_52w      CHECK (high_52w IS NULL OR low_52w IS NULL OR low_52w <= high_52w),
    CONSTRAINT chk_stocks_vol      CHECK (volume >= 0 AND shares_outstanding >= 0),
    CONSTRAINT chk_stocks_active   CHECK (is_active IN (0, 1))
);

CREATE TABLE Stock_Price_History (
    history_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    stock_id     INTEGER NOT NULL REFERENCES Stocks(stock_id) ON DELETE CASCADE ON UPDATE CASCADE,
    trade_date   TEXT    NOT NULL,
    open_price   REAL    NOT NULL,
    high_price   REAL    NOT NULL,
    low_price    REAL    NOT NULL,
    close_price  REAL    NOT NULL,
    volume       INTEGER NOT NULL DEFAULT 0,
    CONSTRAINT uq_price_history_day UNIQUE (stock_id, trade_date),
    CONSTRAINT chk_history_positive CHECK (low_price > 0 AND open_price > 0 AND close_price > 0),
    CONSTRAINT chk_history_range CHECK (high_price >= low_price
        AND open_price BETWEEN low_price AND high_price
        AND close_price BETWEEN low_price AND high_price)
);

CREATE TABLE Orders (
    order_id        INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id         INTEGER NOT NULL REFERENCES Users(user_id)   ON DELETE RESTRICT ON UPDATE CASCADE,
    stock_id        INTEGER NOT NULL REFERENCES Stocks(stock_id) ON DELETE RESTRICT ON UPDATE CASCADE,
    order_side      TEXT    NOT NULL,
    order_type      TEXT    NOT NULL DEFAULT 'MARKET',
    quantity        INTEGER NOT NULL,
    limit_price     REAL,
    status          TEXT    NOT NULL DEFAULT 'PENDING',
    executed_price  REAL,
    status_reason   TEXT,
    placed_at       TEXT    NOT NULL,
    updated_at      TEXT,
    CONSTRAINT chk_orders_side   CHECK (order_side IN ('BUY','SELL')),
    CONSTRAINT chk_orders_type   CHECK (order_type IN ('MARKET','LIMIT')),
    CONSTRAINT chk_orders_status CHECK (status IN ('PENDING','EXECUTED','CANCELLED','REJECTED')),
    CONSTRAINT chk_orders_qty    CHECK (quantity > 0),
    CONSTRAINT chk_orders_limit  CHECK ((order_type = 'MARKET' AND limit_price IS NULL) OR
                                        (order_type = 'LIMIT'  AND limit_price > 0)),
    CONSTRAINT chk_orders_exec   CHECK (status <> 'EXECUTED' OR executed_price > 0)
);

CREATE TABLE Transactions (
    transaction_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id            INTEGER UNIQUE REFERENCES Orders(order_id) ON DELETE RESTRICT ON UPDATE CASCADE,
    user_id             INTEGER NOT NULL REFERENCES Users(user_id)   ON DELETE RESTRICT ON UPDATE CASCADE,
    stock_id            INTEGER NOT NULL REFERENCES Stocks(stock_id) ON DELETE RESTRICT ON UPDATE CASCADE,
    transaction_type    TEXT    NOT NULL,
    quantity            INTEGER NOT NULL,
    price               REAL    NOT NULL,
    total_amount        REAL    NOT NULL,
    charges             REAL    NOT NULL DEFAULT 0.00,
    net_amount          REAL    NOT NULL,
    realized_pnl        REAL,
    transaction_date    TEXT    NOT NULL,
    transaction_time    TEXT    NOT NULL,
    transaction_status  TEXT    NOT NULL DEFAULT 'COMPLETED',
    created_at          TEXT    NOT NULL DEFAULT (datetime('now','localtime')),
    CONSTRAINT chk_tx_type   CHECK (transaction_type IN ('BUY','SELL')),
    CONSTRAINT chk_tx_status CHECK (transaction_status IN ('COMPLETED','FAILED','PENDING')),
    CONSTRAINT chk_tx_qty    CHECK (quantity > 0),
    CONSTRAINT chk_tx_price  CHECK (price > 0),
    CONSTRAINT chk_tx_amount CHECK (total_amount >= 0 AND charges >= 0 AND net_amount >= 0),
    CONSTRAINT chk_tx_pnl    CHECK (transaction_type = 'SELL' OR realized_pnl IS NULL)
);

CREATE TABLE Portfolio (
    portfolio_id       INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id            INTEGER NOT NULL REFERENCES Users(user_id)   ON DELETE CASCADE  ON UPDATE CASCADE,
    stock_id           INTEGER NOT NULL REFERENCES Stocks(stock_id) ON DELETE RESTRICT ON UPDATE CASCADE,
    total_quantity     INTEGER NOT NULL DEFAULT 0,
    average_buy_price  REAL    NOT NULL DEFAULT 0.00,
    is_watchlisted     INTEGER NOT NULL DEFAULT 0,
    watchlisted_at     TEXT,
    updated_at         TEXT    NOT NULL DEFAULT (datetime('now','localtime')),
    CONSTRAINT uq_portfolio_user_stock UNIQUE (user_id, stock_id),
    CONSTRAINT chk_portfolio_qty    CHECK (total_quantity >= 0),
    CONSTRAINT chk_portfolio_avg    CHECK (average_buy_price >= 0),
    CONSTRAINT chk_portfolio_watch  CHECK (is_watchlisted IN (0, 1)),
    CONSTRAINT chk_portfolio_active CHECK (total_quantity > 0 OR is_watchlisted = 1)
);

CREATE TABLE Fund_Transactions (
    fund_txn_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id       INTEGER NOT NULL REFERENCES Users(user_id) ON DELETE RESTRICT ON UPDATE CASCADE,
    txn_type      TEXT    NOT NULL,
    direction     TEXT    NOT NULL,
    amount        REAL    NOT NULL,
    reference_id  INTEGER REFERENCES Transactions(transaction_id) ON DELETE RESTRICT ON UPDATE CASCADE,
    description   TEXT,
    created_at    TEXT    NOT NULL,
    CONSTRAINT chk_fund_type CHECK (txn_type IN ('OPENING_BALANCE','DEPOSIT','WITHDRAWAL','TRADE_BUY','TRADE_SELL','ADJUSTMENT')),
    CONSTRAINT chk_fund_dir  CHECK (direction IN ('CREDIT','DEBIT')),
    CONSTRAINT chk_fund_amount CHECK (amount > 0),
    CONSTRAINT chk_fund_direction CHECK (
        (txn_type IN ('OPENING_BALANCE','DEPOSIT','TRADE_SELL') AND direction = 'CREDIT') OR
        (txn_type IN ('WITHDRAWAL','TRADE_BUY') AND direction = 'DEBIT') OR
        (txn_type = 'ADJUSTMENT'))
);

CREATE TABLE Price_Alerts (
    alert_id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id          INTEGER NOT NULL REFERENCES Users(user_id)   ON DELETE CASCADE ON UPDATE CASCADE,
    stock_id         INTEGER NOT NULL REFERENCES Stocks(stock_id) ON DELETE CASCADE ON UPDATE CASCADE,
    alert_condition  TEXT    NOT NULL,
    target_price     REAL    NOT NULL,
    status           TEXT    NOT NULL DEFAULT 'ACTIVE',
    triggered_price  REAL,
    is_read          INTEGER NOT NULL DEFAULT 0,
    created_at       TEXT    NOT NULL,
    triggered_at     TEXT,
    CONSTRAINT chk_alerts_cond   CHECK (alert_condition IN ('ABOVE','BELOW')),
    CONSTRAINT chk_alerts_status CHECK (status IN ('ACTIVE','TRIGGERED','CANCELLED')),
    CONSTRAINT chk_alerts_target CHECK (target_price > 0)
);

CREATE TABLE Audit_Log (
    log_id            INTEGER PRIMARY KEY AUTOINCREMENT,
    log_category      TEXT    NOT NULL DEFAULT 'AUDIT',
    acting_user_id    INTEGER REFERENCES Users(user_id) ON DELETE SET NULL ON UPDATE CASCADE,
    affected_user_id  INTEGER REFERENCES Users(user_id) ON DELETE SET NULL ON UPDATE CASCADE,
    action            TEXT    NOT NULL,
    table_name        TEXT,
    record_id         INTEGER,
    previous_value    TEXT,
    new_value         TEXT,
    description       TEXT,
    email_attempted   TEXT,
    portal            TEXT,
    login_status      TEXT,
    ip_address        TEXT,
    user_agent        TEXT,
    action_timestamp  TEXT    NOT NULL DEFAULT (datetime('now','localtime')),
    CONSTRAINT chk_audit_category CHECK (log_category IN ('AUDIT','LOGIN')),
    CONSTRAINT chk_audit_portal   CHECK (portal IS NULL OR portal IN ('INVESTOR','ADMIN')),
    CONSTRAINT chk_audit_lstatus  CHECK (login_status IS NULL OR login_status IN ('SUCCESS','FAILED','LOCKED','BLOCKED')),
    CONSTRAINT chk_audit_shape    CHECK (
        (log_category = 'AUDIT' AND table_name IS NOT NULL) OR
        (log_category = 'LOGIN' AND email_attempted IS NOT NULL AND portal IS NOT NULL AND login_status IS NOT NULL)
    )
);
