-- =============================================================================
-- StockPulse — Stored functions & procedures (MySQL 8.0+)
--
-- The web app runs the same business logic through explicit transactions in
-- services/trade_service.py so that it also works on the SQLite engine. These
-- routines are the database-side equivalents; on MySQL you can call them
-- directly, e.g.
--     CALL sp_buy_stock(3, 1, 2, @status, @msg);  SELECT @status, @msg;
-- =============================================================================

USE stock_portfolio_db;

DROP FUNCTION  IF EXISTS fn_brokerage;
DROP FUNCTION  IF EXISTS fn_user_net_worth;
DROP PROCEDURE IF EXISTS sp_buy_stock;
DROP PROCEDURE IF EXISTS sp_sell_stock;
DROP PROCEDURE IF EXISTS sp_update_stock_price;
DROP PROCEDURE IF EXISTS sp_assign_role;
DROP PROCEDURE IF EXISTS sp_deposit_funds;
DROP PROCEDURE IF EXISTS sp_withdraw_funds;
DROP PROCEDURE IF EXISTS sp_cancel_order;
DROP PROCEDURE IF EXISTS sp_generate_price_history;

DELIMITER $$

-- -----------------------------------------------------------------------------
-- fn_brokerage: MIN(₹20, 0.03 % of turnover)
-- -----------------------------------------------------------------------------
CREATE FUNCTION fn_brokerage(p_turnover DECIMAL(15,2))
RETURNS DECIMAL(10,2)
DETERMINISTIC NO SQL
BEGIN
    RETURN ROUND(LEAST(20.00, p_turnover * 0.0003), 2);
END$$

-- -----------------------------------------------------------------------------
-- fn_user_net_worth: cash + market value of holdings
-- -----------------------------------------------------------------------------
CREATE FUNCTION fn_user_net_worth(p_user_id INT)
RETURNS DECIMAL(15,2)
READS SQL DATA
BEGIN
    DECLARE v_cash DECIMAL(15,2) DEFAULT 0;
    DECLARE v_holdings DECIMAL(15,2) DEFAULT 0;
    SELECT cash_balance INTO v_cash FROM Users WHERE user_id = p_user_id;
    SELECT COALESCE(SUM(p.total_quantity * s.current_price), 0) INTO v_holdings
      FROM Portfolio p JOIN Stocks s ON s.stock_id = p.stock_id
     WHERE p.user_id = p_user_id;
    RETURN ROUND(COALESCE(v_cash, 0) + v_holdings, 2);
END$$

-- -----------------------------------------------------------------------------
-- sp_buy_stock: market BUY inside one ACID transaction
--   lock user row -> check funds -> debit cash -> order + trade rows
--   -> weighted-average cost update -> ledger -> audit -> COMMIT
-- -----------------------------------------------------------------------------
CREATE PROCEDURE sp_buy_stock(
    IN  p_user_id  INT,
    IN  p_stock_id INT,
    IN  p_quantity INT,
    OUT p_status   VARCHAR(20),
    OUT p_message  VARCHAR(255)
)
proc: BEGIN
    DECLARE v_cash, v_gross, v_charges, v_net DECIMAL(15,2);
    DECLARE v_price, v_old_avg, v_new_avg DECIMAL(12,2);
    DECLARE v_status VARCHAR(20);
    DECLARE v_symbol VARCHAR(15);
    DECLARE v_old_qty INT DEFAULT 0;
    DECLARE v_order_id, v_tx_id INT;
    DECLARE v_err TEXT;

    DECLARE EXIT HANDLER FOR SQLEXCEPTION
    BEGIN
        GET DIAGNOSTICS CONDITION 1 v_err = MESSAGE_TEXT;
        ROLLBACK;
        SET p_status = 'ERROR';
        SET p_message = LEFT(CONCAT('Rolled back: ', v_err), 255);
    END;

    IF p_quantity IS NULL OR p_quantity <= 0 THEN
        SET p_status = 'ERROR', p_message = 'Quantity must be greater than zero.';
        LEAVE proc;
    END IF;

    START TRANSACTION;

    SELECT cash_balance, account_status INTO v_cash, v_status
      FROM Users WHERE user_id = p_user_id FOR UPDATE;
    IF v_status IS NULL OR v_status <> 'ACTIVE' THEN
        ROLLBACK;
        SET p_status = 'ERROR', p_message = 'Account not found or not active.';
        LEAVE proc;
    END IF;

    SELECT current_price, symbol INTO v_price, v_symbol
      FROM Stocks WHERE stock_id = p_stock_id AND is_active = 1;
    IF v_price IS NULL THEN
        ROLLBACK;
        SET p_status = 'ERROR', p_message = 'Stock not found or delisted.';
        LEAVE proc;
    END IF;

    SET v_gross   = ROUND(v_price * p_quantity, 2);
    SET v_charges = fn_brokerage(v_gross);
    SET v_net     = v_gross + v_charges;

    IF v_cash < v_net THEN
        ROLLBACK;
        SET p_status = 'ERROR',
            p_message = CONCAT('Insufficient funds. Required ', v_net, ', available ', v_cash);
        LEAVE proc;
    END IF;

    UPDATE Users SET cash_balance = cash_balance - v_net WHERE user_id = p_user_id;

    INSERT INTO Orders (user_id, stock_id, order_side, order_type, quantity, status, executed_price, status_reason, placed_at, updated_at)
    VALUES (p_user_id, p_stock_id, 'BUY', 'MARKET', p_quantity, 'EXECUTED', v_price, 'Filled at market (stored procedure)', NOW(), NOW());
    SET v_order_id = LAST_INSERT_ID();

    INSERT INTO Transactions (order_id, user_id, stock_id, transaction_type, quantity, price, total_amount, charges, net_amount, transaction_date, transaction_time)
    VALUES (v_order_id, p_user_id, p_stock_id, 'BUY', p_quantity, v_price, v_gross, v_charges, v_net, CURDATE(), CURTIME());
    SET v_tx_id = LAST_INSERT_ID();

    SELECT total_quantity, average_buy_price INTO v_old_qty, v_old_avg
      FROM Portfolio WHERE user_id = p_user_id AND stock_id = p_stock_id FOR UPDATE;

    IF v_old_qty IS NOT NULL AND v_old_qty > 0 THEN
        SET v_new_avg = ROUND((v_old_qty * v_old_avg + p_quantity * v_price) / (v_old_qty + p_quantity), 2);
        UPDATE Portfolio SET total_quantity = v_old_qty + p_quantity, average_buy_price = v_new_avg
         WHERE user_id = p_user_id AND stock_id = p_stock_id;
    ELSE
        INSERT INTO Portfolio (user_id, stock_id, total_quantity, average_buy_price)
        VALUES (p_user_id, p_stock_id, p_quantity, v_price)
        ON DUPLICATE KEY UPDATE total_quantity = p_quantity, average_buy_price = v_price;
    END IF;

    INSERT INTO Fund_Transactions (user_id, txn_type, direction, amount, reference_id, description, created_at)
    VALUES (p_user_id, 'TRADE_BUY', 'DEBIT', v_net, v_tx_id, CONCAT('Bought ', p_quantity, ' ', v_symbol, ' @ ', v_price), NOW());

    INSERT INTO Audit_Log (acting_user_id, affected_user_id, action, table_name, record_id, previous_value, new_value, description)
    VALUES (p_user_id, p_user_id, 'BUY_ORDER', 'Transactions', v_tx_id,
            CONCAT('Cash: ', v_cash), CONCAT('Cash: ', v_cash - v_net),
            CONCAT('Bought ', p_quantity, ' ', v_symbol, ' @ ', v_price, ' via sp_buy_stock'));

    COMMIT;
    SET p_status = 'SUCCESS', p_message = CONCAT('Bought ', p_quantity, ' ', v_symbol, ' @ ', v_price);
END$$

-- -----------------------------------------------------------------------------
-- sp_sell_stock: market SELL; oversell check under a row lock, realised P&L
-- -----------------------------------------------------------------------------
CREATE PROCEDURE sp_sell_stock(
    IN  p_user_id      INT,
    IN  p_stock_id     INT,
    IN  p_quantity     INT,
    OUT p_status       VARCHAR(20),
    OUT p_message      VARCHAR(255),
    OUT p_realized_pnl DECIMAL(15,2)
)
proc: BEGIN
    DECLARE v_cash, v_gross, v_charges, v_net DECIMAL(15,2);
    DECLARE v_price, v_avg DECIMAL(12,2);
    DECLARE v_status VARCHAR(20);
    DECLARE v_symbol VARCHAR(15);
    DECLARE v_qty, v_watched INT;
    DECLARE v_order_id, v_tx_id INT;
    DECLARE v_err TEXT;

    DECLARE EXIT HANDLER FOR SQLEXCEPTION
    BEGIN
        GET DIAGNOSTICS CONDITION 1 v_err = MESSAGE_TEXT;
        ROLLBACK;
        SET p_status = 'ERROR';
        SET p_message = LEFT(CONCAT('Rolled back: ', v_err), 255);
    END;

    SET p_realized_pnl = 0;
    IF p_quantity IS NULL OR p_quantity <= 0 THEN
        SET p_status = 'ERROR', p_message = 'Quantity must be greater than zero.';
        LEAVE proc;
    END IF;

    START TRANSACTION;

    SELECT cash_balance, account_status INTO v_cash, v_status
      FROM Users WHERE user_id = p_user_id FOR UPDATE;
    IF v_status IS NULL OR v_status <> 'ACTIVE' THEN
        ROLLBACK;
        SET p_status = 'ERROR', p_message = 'Account not found or not active.';
        LEAVE proc;
    END IF;

    SELECT total_quantity, average_buy_price, is_watchlisted INTO v_qty, v_avg, v_watched
      FROM Portfolio WHERE user_id = p_user_id AND stock_id = p_stock_id FOR UPDATE;
    IF v_qty IS NULL OR v_qty < p_quantity THEN
        ROLLBACK;
        SET p_status = 'ERROR',
            p_message = CONCAT('Oversell prevented: you hold ', COALESCE(v_qty, 0), ' shares.');
        LEAVE proc;
    END IF;

    SELECT current_price, symbol INTO v_price, v_symbol FROM Stocks WHERE stock_id = p_stock_id;

    SET v_gross        = ROUND(v_price * p_quantity, 2);
    SET v_charges      = fn_brokerage(v_gross);
    SET v_net          = v_gross - v_charges;
    SET p_realized_pnl = ROUND((v_price - v_avg) * p_quantity, 2);

    UPDATE Users SET cash_balance = cash_balance + v_net WHERE user_id = p_user_id;

    INSERT INTO Orders (user_id, stock_id, order_side, order_type, quantity, status, executed_price, status_reason, placed_at, updated_at)
    VALUES (p_user_id, p_stock_id, 'SELL', 'MARKET', p_quantity, 'EXECUTED', v_price, 'Filled at market (stored procedure)', NOW(), NOW());
    SET v_order_id = LAST_INSERT_ID();

    INSERT INTO Transactions (order_id, user_id, stock_id, transaction_type, quantity, price, total_amount, charges, net_amount, realized_pnl, transaction_date, transaction_time)
    VALUES (v_order_id, p_user_id, p_stock_id, 'SELL', p_quantity, v_price, v_gross, v_charges, v_net, p_realized_pnl, CURDATE(), CURTIME());
    SET v_tx_id = LAST_INSERT_ID();

    IF v_qty = p_quantity AND COALESCE(v_watched, 0) = 0 THEN
        DELETE FROM Portfolio WHERE user_id = p_user_id AND stock_id = p_stock_id;
    ELSEIF v_qty = p_quantity THEN
        UPDATE Portfolio SET total_quantity = 0, average_buy_price = 0.00
         WHERE user_id = p_user_id AND stock_id = p_stock_id;
    ELSE
        UPDATE Portfolio SET total_quantity = total_quantity - p_quantity
         WHERE user_id = p_user_id AND stock_id = p_stock_id;
    END IF;

    INSERT INTO Fund_Transactions (user_id, txn_type, direction, amount, reference_id, description, created_at)
    VALUES (p_user_id, 'TRADE_SELL', 'CREDIT', v_net, v_tx_id, CONCAT('Sold ', p_quantity, ' ', v_symbol, ' @ ', v_price), NOW());

    INSERT INTO Audit_Log (acting_user_id, affected_user_id, action, table_name, record_id, previous_value, new_value, description)
    VALUES (p_user_id, p_user_id, 'SELL_ORDER', 'Transactions', v_tx_id,
            CONCAT('Shares: ', v_qty), CONCAT('Shares: ', v_qty - p_quantity),
            CONCAT('Sold ', p_quantity, ' ', v_symbol, ' @ ', v_price, ', realised P&L ', p_realized_pnl, ' via sp_sell_stock'));

    COMMIT;
    SET p_status = 'SUCCESS',
        p_message = CONCAT('Sold ', p_quantity, ' ', v_symbol, ' @ ', v_price, '. Realised P&L ', p_realized_pnl);
END$$

-- -----------------------------------------------------------------------------
-- sp_update_stock_price: candle, 52-week range and alerts are handled by triggers
-- -----------------------------------------------------------------------------
CREATE PROCEDURE sp_update_stock_price(
    IN  p_acting_user_id INT,
    IN  p_stock_id       INT,
    IN  p_new_price      DECIMAL(12,2),
    OUT p_status         VARCHAR(20),
    OUT p_message        VARCHAR(255)
)
proc: BEGIN
    DECLARE v_old DECIMAL(12,2);
    IF p_new_price IS NULL OR p_new_price <= 0 THEN
        SET p_status = 'ERROR', p_message = 'Price must be greater than zero.';
        LEAVE proc;
    END IF;
    SELECT current_price INTO v_old FROM Stocks WHERE stock_id = p_stock_id;
    IF v_old IS NULL THEN
        SET p_status = 'ERROR', p_message = 'Stock not found.';
        LEAVE proc;
    END IF;
    UPDATE Stocks SET current_price = p_new_price WHERE stock_id = p_stock_id;
    INSERT INTO Audit_Log (acting_user_id, action, table_name, record_id, previous_value, new_value, description)
    VALUES (p_acting_user_id, 'PRICE_UPDATE', 'Stocks', p_stock_id, v_old, p_new_price,
            CONCAT('Price changed from ', v_old, ' to ', p_new_price));
    SET p_status = 'SUCCESS', p_message = CONCAT('Price updated to ', p_new_price);
END$$

-- -----------------------------------------------------------------------------
-- sp_assign_role: SUPER_ADMIN only; never removes the last SUPER_ADMIN
-- -----------------------------------------------------------------------------
CREATE PROCEDURE sp_assign_role(
    IN  p_acting_user_id INT,
    IN  p_target_user_id INT,
    IN  p_new_role       VARCHAR(30),
    OUT p_status         VARCHAR(20),
    OUT p_message        VARCHAR(255)
)
proc: BEGIN
    DECLARE v_actor_role, v_old_role VARCHAR(30);
    DECLARE v_super_count INT;

    SELECT role INTO v_actor_role FROM Users WHERE user_id = p_acting_user_id;
    IF v_actor_role IS NULL OR v_actor_role <> 'SUPER_ADMIN' THEN
        SET p_status = 'ERROR', p_message = 'Only a SUPER_ADMIN can change roles.';
        LEAVE proc;
    END IF;

    IF p_new_role NOT IN ('SUPER_ADMIN','ADMIN','USER') THEN
        SET p_status = 'ERROR', p_message = 'Unknown role.';
        LEAVE proc;
    END IF;

    SELECT role INTO v_old_role FROM Users WHERE user_id = p_target_user_id;
    IF v_old_role IS NULL THEN
        SET p_status = 'ERROR', p_message = 'User not found.';
        LEAVE proc;
    END IF;

    IF v_old_role = 'SUPER_ADMIN' AND p_new_role <> 'SUPER_ADMIN' THEN
        SELECT COUNT(*) INTO v_super_count FROM Users WHERE role = 'SUPER_ADMIN';
        IF v_super_count <= 1 THEN
            SET p_status = 'ERROR', p_message = 'Cannot demote the last SUPER_ADMIN.';
            LEAVE proc;
        END IF;
    END IF;

    START TRANSACTION;
    UPDATE Users
       SET role = p_new_role, role_assigned_by = p_acting_user_id, role_assigned_at = NOW()
     WHERE user_id = p_target_user_id;
    INSERT INTO Audit_Log (log_category, acting_user_id, affected_user_id, action, table_name, record_id, previous_value, new_value, description)
    VALUES ('AUDIT', p_acting_user_id, p_target_user_id, 'ROLE_CHANGE', 'Users', p_target_user_id, v_old_role, p_new_role,
            CONCAT('Role changed from ', COALESCE(v_old_role, 'NONE'), ' to ', p_new_role));
    COMMIT;
    SET p_status = 'SUCCESS', p_message = CONCAT('Role set to ', p_new_role);
END$$

-- -----------------------------------------------------------------------------
-- sp_deposit_funds / sp_withdraw_funds: wallet change + ledger row, atomically
-- -----------------------------------------------------------------------------
CREATE PROCEDURE sp_deposit_funds(
    IN  p_user_id INT,
    IN  p_amount  DECIMAL(15,2),
    OUT p_status  VARCHAR(20),
    OUT p_message VARCHAR(255)
)
proc: BEGIN
    DECLARE EXIT HANDLER FOR SQLEXCEPTION
    BEGIN
        ROLLBACK;
        SET p_status = 'ERROR', p_message = 'Deposit failed and was rolled back.';
    END;
    IF p_amount IS NULL OR p_amount <= 0 OR p_amount > 1000000 THEN
        SET p_status = 'ERROR', p_message = 'Deposit must be between 0.01 and 10,00,000.';
        LEAVE proc;
    END IF;
    START TRANSACTION;
    UPDATE Users SET cash_balance = cash_balance + p_amount WHERE user_id = p_user_id AND account_status = 'ACTIVE';
    IF ROW_COUNT() = 0 THEN
        ROLLBACK;
        SET p_status = 'ERROR', p_message = 'Account not found or not active.';
        LEAVE proc;
    END IF;
    INSERT INTO Fund_Transactions (user_id, txn_type, direction, amount, description, created_at)
    VALUES (p_user_id, 'DEPOSIT', 'CREDIT', p_amount, 'Funds added (stored procedure)', NOW());
    COMMIT;
    SET p_status = 'SUCCESS', p_message = CONCAT('Deposited ', p_amount);
END$$

CREATE PROCEDURE sp_withdraw_funds(
    IN  p_user_id INT,
    IN  p_amount  DECIMAL(15,2),
    OUT p_status  VARCHAR(20),
    OUT p_message VARCHAR(255)
)
proc: BEGIN
    DECLARE v_cash DECIMAL(15,2);
    DECLARE EXIT HANDLER FOR SQLEXCEPTION
    BEGIN
        ROLLBACK;
        SET p_status = 'ERROR', p_message = 'Withdrawal failed and was rolled back.';
    END;
    IF p_amount IS NULL OR p_amount <= 0 THEN
        SET p_status = 'ERROR', p_message = 'Amount must be positive.';
        LEAVE proc;
    END IF;
    START TRANSACTION;
    SELECT cash_balance INTO v_cash FROM Users WHERE user_id = p_user_id AND account_status = 'ACTIVE' FOR UPDATE;
    IF v_cash IS NULL OR v_cash < p_amount THEN
        ROLLBACK;
        SET p_status = 'ERROR', p_message = 'Insufficient withdrawable balance.';
        LEAVE proc;
    END IF;
    UPDATE Users SET cash_balance = cash_balance - p_amount WHERE user_id = p_user_id;
    INSERT INTO Fund_Transactions (user_id, txn_type, direction, amount, description, created_at)
    VALUES (p_user_id, 'WITHDRAWAL', 'DEBIT', p_amount, 'Funds withdrawn (stored procedure)', NOW());
    COMMIT;
    SET p_status = 'SUCCESS', p_message = CONCAT('Withdrew ', p_amount);
END$$

-- -----------------------------------------------------------------------------
-- sp_cancel_order: only the owner can cancel, only while PENDING
-- -----------------------------------------------------------------------------
CREATE PROCEDURE sp_cancel_order(
    IN  p_user_id  INT,
    IN  p_order_id INT,
    OUT p_status   VARCHAR(20),
    OUT p_message  VARCHAR(255)
)
BEGIN
    UPDATE Orders SET status = 'CANCELLED', status_reason = 'Cancelled by investor', updated_at = NOW()
     WHERE order_id = p_order_id AND user_id = p_user_id AND status = 'PENDING';
    IF ROW_COUNT() = 1 THEN
        SET p_status = 'SUCCESS', p_message = 'Order cancelled.';
    ELSE
        SET p_status = 'ERROR', p_message = 'Order not found or no longer pending.';
    END IF;
END$$

-- -----------------------------------------------------------------------------
-- sp_generate_price_history: CURSOR + LOOP demo. Fills missing weekday candles
-- for the last p_days days with a random walk (INSERT IGNORE skips existing).
-- -----------------------------------------------------------------------------
CREATE PROCEDURE sp_generate_price_history(IN p_days INT)
BEGIN
    DECLARE v_done INT DEFAULT 0;
    DECLARE v_stock_id INT;
    DECLARE v_price, v_open, v_close, v_high, v_low DECIMAL(12,2);
    DECLARE v_day INT;
    DECLARE v_date DATE;
    DECLARE cur_stocks CURSOR FOR SELECT stock_id, current_price FROM Stocks WHERE is_active = 1;
    DECLARE CONTINUE HANDLER FOR NOT FOUND SET v_done = 1;

    OPEN cur_stocks;
    stock_loop: LOOP
        FETCH cur_stocks INTO v_stock_id, v_price;
        IF v_done = 1 THEN LEAVE stock_loop; END IF;

        SET v_close = ROUND(v_price * (0.85 + RAND() * 0.10), 2);
        SET v_day = p_days;
        WHILE v_day >= 1 DO
            SET v_date = DATE_SUB(CURDATE(), INTERVAL v_day DAY);
            IF DAYOFWEEK(v_date) NOT IN (1, 7) THEN
                SET v_open  = v_close;
                SET v_close = ROUND(GREATEST(1, v_open * (1 + (RAND() - 0.48) * 0.03)), 2);
                SET v_high  = ROUND(GREATEST(v_open, v_close) * (1 + RAND() * 0.01), 2);
                SET v_low   = ROUND(LEAST(v_open, v_close) * (1 - RAND() * 0.01), 2);
                INSERT IGNORE INTO Stock_Price_History (stock_id, trade_date, open_price, high_price, low_price, close_price, volume)
                VALUES (v_stock_id, v_date, v_open, v_high, v_low, v_close, FLOOR(100000 + RAND() * 5000000));
            END IF;
            SET v_day = v_day - 1;
        END WHILE;
    END LOOP;
    CLOSE cur_stocks;
END$$

DELIMITER ;
