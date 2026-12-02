-- =============================================================================
-- StockPulse — Triggers, SQLite edition (mirrors triggers.sql for MySQL)
-- SQLite triggers use WHEN clauses and RAISE(ABORT, ...) instead of SIGNAL.
-- =============================================================================

DROP TRIGGER IF EXISTS trg_stocks_after_update_price;
DROP TRIGGER IF EXISTS trg_stocks_after_update_alerts;
DROP TRIGGER IF EXISTS trg_users_before_update_cash;
DROP TRIGGER IF EXISTS trg_portfolio_before_update_qty;
DROP TRIGGER IF EXISTS trg_users_after_insert;
DROP TRIGGER IF EXISTS trg_transactions_no_update;
DROP TRIGGER IF EXISTS trg_transactions_no_delete;
DROP TRIGGER IF EXISTS trg_fund_no_update;
DROP TRIGGER IF EXISTS trg_fund_no_delete;
DROP TRIGGER IF EXISTS trg_audit_no_update;
DROP TRIGGER IF EXISTS trg_audit_no_delete;
DROP TRIGGER IF EXISTS trg_orders_state_machine;

-- 1. Price change -> extend day/52-week range and upsert today's OHLC candle
CREATE TRIGGER trg_stocks_after_update_price
AFTER UPDATE OF current_price ON Stocks
FOR EACH ROW WHEN NEW.current_price <> OLD.current_price
BEGIN
    UPDATE Stocks
       SET day_high = MAX(COALESCE(day_high, NEW.current_price), NEW.current_price),
           day_low  = MIN(COALESCE(day_low,  NEW.current_price), NEW.current_price),
           high_52w = MAX(COALESCE(high_52w, NEW.current_price), NEW.current_price),
           low_52w  = MIN(COALESCE(low_52w,  NEW.current_price), NEW.current_price),
           updated_at = datetime('now','localtime')
     WHERE stock_id = NEW.stock_id;

    INSERT INTO Stock_Price_History (stock_id, trade_date, open_price, high_price, low_price, close_price, volume)
    VALUES (NEW.stock_id, date('now','localtime'),
            COALESCE(NEW.day_open, OLD.current_price),
            MAX(COALESCE(NEW.day_open, OLD.current_price), NEW.current_price),
            MIN(COALESCE(NEW.day_open, OLD.current_price), NEW.current_price),
            NEW.current_price, NEW.volume)
    ON CONFLICT (stock_id, trade_date) DO UPDATE
       SET high_price  = MAX(high_price, excluded.close_price),
           low_price   = MIN(low_price,  excluded.close_price),
           close_price = excluded.close_price,
           volume      = excluded.volume;
END;

-- 2. Price change -> fire matching price alerts (business rule lives in the DB)
CREATE TRIGGER trg_stocks_after_update_alerts
AFTER UPDATE OF current_price ON Stocks
FOR EACH ROW WHEN NEW.current_price <> OLD.current_price
BEGIN
    UPDATE Price_Alerts
       SET status = 'TRIGGERED', triggered_price = NEW.current_price,
           triggered_at = datetime('now','localtime'), is_read = 0
     WHERE stock_id = NEW.stock_id AND status = 'ACTIVE'
       AND ((alert_condition = 'ABOVE' AND NEW.current_price >= target_price)
         OR (alert_condition = 'BELOW' AND NEW.current_price <= target_price));
END;

-- 3. Domain rule: wallet can never go negative
CREATE TRIGGER trg_users_before_update_cash
BEFORE UPDATE OF cash_balance ON Users
FOR EACH ROW WHEN NEW.cash_balance < 0
BEGIN
    SELECT RAISE(ABORT, 'Integrity violation: cash balance cannot drop below zero.');
END;

-- 4. Domain rule: no short selling
CREATE TRIGGER trg_portfolio_before_update_qty
BEFORE UPDATE OF total_quantity ON Portfolio
FOR EACH ROW WHEN NEW.total_quantity < 0
BEGIN
    SELECT RAISE(ABORT, 'Integrity violation: portfolio quantity cannot be negative.');
END;

-- 5. New account -> audit entry (Users.role defaults to 'USER')
CREATE TRIGGER trg_users_after_insert
AFTER INSERT ON Users
FOR EACH ROW
BEGIN
    INSERT INTO Audit_Log (log_category, acting_user_id, affected_user_id, action, table_name, record_id, new_value, description)
    VALUES ('AUDIT', NEW.user_id, NEW.user_id, 'USER_REGISTRATION', 'Users', NEW.user_id,
            'Cash: ' || printf('%.2f', NEW.cash_balance),
            'New investor account registered: ' || NEW.email);
END;

-- 6-11. Immutable ledgers: trade book, cash ledger and audit trail are append-only
CREATE TRIGGER trg_transactions_no_update BEFORE UPDATE ON Transactions
BEGIN SELECT RAISE(ABORT, 'Transactions ledger is immutable: rows cannot be modified.'); END;

CREATE TRIGGER trg_transactions_no_delete BEFORE DELETE ON Transactions
BEGIN SELECT RAISE(ABORT, 'Transactions ledger is immutable: rows cannot be deleted.'); END;

CREATE TRIGGER trg_fund_no_update BEFORE UPDATE ON Fund_Transactions
BEGIN SELECT RAISE(ABORT, 'Cash ledger is immutable: rows cannot be modified.'); END;

CREATE TRIGGER trg_fund_no_delete BEFORE DELETE ON Fund_Transactions
BEGIN SELECT RAISE(ABORT, 'Cash ledger is immutable: rows cannot be deleted.'); END;

CREATE TRIGGER trg_audit_no_update BEFORE UPDATE ON Audit_Log
BEGIN SELECT RAISE(ABORT, 'Audit trail is tamper-proof: rows cannot be modified.'); END;

CREATE TRIGGER trg_audit_no_delete BEFORE DELETE ON Audit_Log
BEGIN SELECT RAISE(ABORT, 'Audit trail is tamper-proof: rows cannot be deleted.'); END;

-- 12. Order state machine: only PENDING orders may change status
CREATE TRIGGER trg_orders_state_machine
BEFORE UPDATE OF status ON Orders
FOR EACH ROW WHEN OLD.status <> 'PENDING' AND NEW.status <> OLD.status
BEGIN
    SELECT RAISE(ABORT, 'Order state violation: only PENDING orders can change status.');
END;
