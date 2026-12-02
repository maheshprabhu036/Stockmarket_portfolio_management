-- =============================================================================
-- StockPulse — Triggers (MySQL 8.0+)
-- Mirrors triggers_sqlite.sql. MySQL cannot UPDATE the table that fired the
-- trigger, so range maintenance happens in a BEFORE trigger by editing NEW.
-- =============================================================================

USE stock_portfolio_db;

DROP TRIGGER IF EXISTS trg_stocks_before_update_range;
DROP TRIGGER IF EXISTS trg_stocks_after_update_candle;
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

DELIMITER $$

-- 1. BEFORE UPDATE: keep day and 52-week high/low in step with the new price
CREATE TRIGGER trg_stocks_before_update_range
BEFORE UPDATE ON Stocks
FOR EACH ROW
BEGIN
    IF NEW.current_price <> OLD.current_price THEN
        SET NEW.day_high = GREATEST(COALESCE(NEW.day_high, NEW.current_price), NEW.current_price);
        SET NEW.day_low  = LEAST(COALESCE(NEW.day_low,  NEW.current_price), NEW.current_price);
        SET NEW.high_52w = GREATEST(COALESCE(NEW.high_52w, NEW.current_price), NEW.current_price);
        SET NEW.low_52w  = LEAST(COALESCE(NEW.low_52w,  NEW.current_price), NEW.current_price);
    END IF;
END$$

-- 2. AFTER UPDATE: upsert today's OHLC candle (INSERT ... ON DUPLICATE KEY UPDATE)
CREATE TRIGGER trg_stocks_after_update_candle
AFTER UPDATE ON Stocks
FOR EACH ROW
BEGIN
    IF NEW.current_price <> OLD.current_price THEN
        INSERT INTO Stock_Price_History (stock_id, trade_date, open_price, high_price, low_price, close_price, volume)
        VALUES (NEW.stock_id, CURDATE(),
                COALESCE(NEW.day_open, OLD.current_price),
                GREATEST(COALESCE(NEW.day_open, OLD.current_price), NEW.current_price),
                LEAST(COALESCE(NEW.day_open, OLD.current_price), NEW.current_price),
                NEW.current_price, NEW.volume)
        ON DUPLICATE KEY UPDATE
            high_price  = GREATEST(high_price, NEW.current_price),
            low_price   = LEAST(low_price, NEW.current_price),
            close_price = NEW.current_price,
            volume      = NEW.volume;
    END IF;
END$$

-- 3. AFTER UPDATE: fire price alerts whose target was crossed
CREATE TRIGGER trg_stocks_after_update_alerts
AFTER UPDATE ON Stocks
FOR EACH ROW FOLLOWS trg_stocks_after_update_candle
BEGIN
    IF NEW.current_price <> OLD.current_price THEN
        UPDATE Price_Alerts
           SET status = 'TRIGGERED', triggered_price = NEW.current_price,
               triggered_at = NOW(), is_read = 0
         WHERE stock_id = NEW.stock_id AND status = 'ACTIVE'
           AND ((alert_condition = 'ABOVE' AND NEW.current_price >= target_price)
             OR (alert_condition = 'BELOW' AND NEW.current_price <= target_price));
    END IF;
END$$

-- 4. Domain rule: wallet can never go negative
CREATE TRIGGER trg_users_before_update_cash
BEFORE UPDATE ON Users
FOR EACH ROW
BEGIN
    IF NEW.cash_balance < 0.00 THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'Integrity violation: cash balance cannot drop below zero.';
    END IF;
END$$

-- 5. Domain rule: no short selling
CREATE TRIGGER trg_portfolio_before_update_qty
BEFORE UPDATE ON Portfolio
FOR EACH ROW
BEGIN
    IF NEW.total_quantity < 0 THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'Integrity violation: portfolio quantity cannot be negative.';
    END IF;
END$$

-- 6. New account -> audit entry (Users.role defaults to 'USER')
CREATE TRIGGER trg_users_after_insert
AFTER INSERT ON Users
FOR EACH ROW
BEGIN
    INSERT INTO Audit_Log (log_category, acting_user_id, affected_user_id, action, table_name, record_id, new_value, description)
    VALUES ('AUDIT', NEW.user_id, NEW.user_id, 'USER_REGISTRATION', 'Users', NEW.user_id,
            CONCAT('Cash: ', FORMAT(NEW.cash_balance, 2)),
            CONCAT('New investor account registered: ', NEW.email));
END$$

-- 7-12. Immutable ledgers: trade book, cash ledger and audit trail are append-only
CREATE TRIGGER trg_transactions_no_update BEFORE UPDATE ON Transactions FOR EACH ROW
BEGIN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Transactions ledger is immutable: rows cannot be modified.';
END$$

CREATE TRIGGER trg_transactions_no_delete BEFORE DELETE ON Transactions FOR EACH ROW
BEGIN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Transactions ledger is immutable: rows cannot be deleted.';
END$$

CREATE TRIGGER trg_fund_no_update BEFORE UPDATE ON Fund_Transactions FOR EACH ROW
BEGIN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Cash ledger is immutable: rows cannot be modified.';
END$$

CREATE TRIGGER trg_fund_no_delete BEFORE DELETE ON Fund_Transactions FOR EACH ROW
BEGIN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Cash ledger is immutable: rows cannot be deleted.';
END$$

CREATE TRIGGER trg_audit_no_update BEFORE UPDATE ON Audit_Log FOR EACH ROW
BEGIN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Audit trail is tamper-proof: rows cannot be modified.';
END$$

CREATE TRIGGER trg_audit_no_delete BEFORE DELETE ON Audit_Log FOR EACH ROW
BEGIN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Audit trail is tamper-proof: rows cannot be deleted.';
END$$

-- 13. Order state machine: only PENDING orders may change status
CREATE TRIGGER trg_orders_state_machine
BEFORE UPDATE ON Orders
FOR EACH ROW
BEGIN
    IF OLD.status <> 'PENDING' AND NEW.status <> OLD.status THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'Order state violation: only PENDING orders can change status.';
    END IF;
END$$

DELIMITER ;
