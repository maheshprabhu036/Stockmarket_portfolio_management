"""Cash wallet: deposits, withdrawals and the ledger statement (vw_fund_statement)."""
from config import Config
from services.audit_service import log_action
from services.db import TransactionScope, execute_query, now_str
from services.trade_service import dec


def _amount(raw):
    try:
        amt = dec(raw)
    except Exception:
        return None
    return amt if amt > 0 else None


def deposit(user_id, raw_amount):
    amount = _amount(raw_amount)
    if amount is None or amount > dec(Config.MAX_DEPOSIT):
        return {'success': False, 'message': f'Enter an amount between ₹1 and ₹{Config.MAX_DEPOSIT:,.0f}.'}
    with TransactionScope() as tx:
        n = tx.execute("UPDATE Users SET cash_balance = ROUND(cash_balance + %s, 2), updated_at = %s "
                       "WHERE user_id = %s AND account_status = 'ACTIVE'", (amount, now_str(), user_id)).rowcount
        if n != 1:
            return {'success': False, 'message': 'Account is not active.'}
        tx.execute("""INSERT INTO Fund_Transactions (user_id, txn_type, direction, amount, description, created_at)
                      VALUES (%s, 'DEPOSIT', 'CREDIT', %s, 'Funds added via UPI (simulated)', %s)""",
                   (user_id, amount, now_str()))
        log_action(user_id, user_id, 'FUNDS_DEPOSIT', 'Fund_Transactions', tx.lastrowid(), f'Deposited ₹{amount:,.2f}', tx=tx)
    return {'success': True, 'message': f'₹{amount:,.2f} added to your trading balance.', 'trace': tx.trace}


def withdraw(user_id, raw_amount):
    amount = _amount(raw_amount)
    if amount is None:
        return {'success': False, 'message': 'Enter a valid amount.'}
    with TransactionScope() as tx:
        user = tx.execute("SELECT cash_balance, account_status FROM Users WHERE user_id = %s FOR UPDATE", (user_id,)).fetchone()
        committed = tx.execute("""SELECT COALESCE(SUM(quantity * limit_price), 0) AS v FROM Orders
                                  WHERE user_id = %s AND status = 'PENDING' AND order_side = 'BUY'""", (user_id,)).fetchone()['v']
        free = dec(user['cash_balance']) - dec(committed)
        if user['account_status'] != 'ACTIVE':
            return {'success': False, 'message': 'Account is not active.'}
        if amount > free:
            return {'success': False, 'message': f'You can withdraw up to ₹{max(free, 0):,.2f} '
                                                 f'(cash minus funds reserved for open buy orders).'}
        tx.execute("UPDATE Users SET cash_balance = ROUND(cash_balance - %s, 2), updated_at = %s WHERE user_id = %s",
                   (amount, now_str(), user_id))
        tx.execute("""INSERT INTO Fund_Transactions (user_id, txn_type, direction, amount, description, created_at)
                      VALUES (%s, 'WITHDRAWAL', 'DEBIT', %s, 'Withdrawn to linked bank account (simulated)', %s)""",
                   (user_id, amount, now_str()))
        log_action(user_id, user_id, 'FUNDS_WITHDRAW', 'Fund_Transactions', tx.lastrowid(), f'Withdrew ₹{amount:,.2f}', tx=tx)
    return {'success': True, 'message': f'₹{amount:,.2f} withdrawal processed.'}


def get_statement(user_id, limit=100):
    return execute_query("""SELECT * FROM vw_fund_statement WHERE user_id = %s
                            ORDER BY created_at DESC, fund_txn_id DESC LIMIT %s""", (user_id, int(limit)))


def get_funds_summary(user_id):
    row = execute_query("""
        SELECT
            COALESCE(SUM(CASE WHEN txn_type IN ('OPENING_BALANCE','DEPOSIT') THEN amount END), 0) AS added,
            COALESCE(SUM(CASE WHEN txn_type = 'WITHDRAWAL' THEN amount END), 0) AS withdrawn,
            COALESCE(SUM(CASE WHEN txn_type = 'TRADE_BUY' THEN amount END), 0) AS spent,
            COALESCE(SUM(CASE WHEN txn_type = 'TRADE_SELL' THEN amount END), 0) AS received,
            COUNT(*) AS entries
        FROM Fund_Transactions WHERE user_id = %s""", (user_id,), fetch='one')
    user = execute_query("SELECT cash_balance FROM Users WHERE user_id = %s", (user_id,), fetch='one')
    reserved = execute_query("""SELECT COALESCE(SUM(quantity * limit_price), 0) AS v FROM Orders
                                WHERE user_id = %s AND status = 'PENDING' AND order_side = 'BUY'""",
                             (user_id,), fetch='one')['v']
    recon = execute_query("SELECT ledger_balance, status FROM vw_cash_reconciliation WHERE user_id = %s",
                          (user_id,), fetch='one')
    row.update({'cash_balance': user['cash_balance'], 'reserved': round(reserved, 2),
                'available': round(user['cash_balance'] - reserved, 2),
                'ledger_balance': recon['ledger_balance'], 'reconciled': recon['status'] == 'BALANCED'})
    return row
