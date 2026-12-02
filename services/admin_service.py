"""Admin console: KPIs, user oversight, RBAC management, security monitoring."""
from datetime import date, datetime, timedelta

from services.audit_service import log_action
from services.db import TransactionScope, execute_query, now_str
from services.trade_service import dec


def get_admin_metrics():
    today = date.today().isoformat()
    m = execute_query(f"""
        SELECT
          (SELECT COUNT(*) FROM Users WHERE role = 'USER') AS investors,
          (SELECT COUNT(*) FROM Users WHERE account_status = 'ACTIVE') AS active_accounts,
          (SELECT COUNT(*) FROM Users WHERE account_status <> 'ACTIVE') AS inactive_accounts,
          (SELECT COUNT(*) FROM Users WHERE role IN ('ADMIN','SUPER_ADMIN')) AS admins,
          (SELECT COUNT(*) FROM Stocks WHERE is_active = 1) AS listed_stocks,
          (SELECT COUNT(*) FROM Transactions) AS total_trades,
          (SELECT COALESCE(SUM(total_amount), 0) FROM Transactions) AS total_turnover,
          (SELECT COALESCE(SUM(charges), 0) FROM Transactions) AS total_brokerage,
          (SELECT COUNT(*) FROM Transactions WHERE transaction_date = %s) AS trades_today,
          (SELECT COALESCE(SUM(total_amount), 0) FROM Transactions WHERE transaction_date = %s) AS turnover_today,
          (SELECT COUNT(*) FROM Orders WHERE status = 'PENDING') AS pending_orders,
          (SELECT COALESCE(SUM(cash_balance), 0) FROM Users) AS total_cash,
          (SELECT COALESCE(SUM(p.total_quantity * s.current_price), 0) FROM Portfolio p
             JOIN Stocks s ON s.stock_id = p.stock_id WHERE p.total_quantity > 0) AS holdings_value,
          (SELECT COUNT(*) FROM Audit_Log WHERE log_category = 'LOGIN' AND login_status <> 'SUCCESS' AND action_timestamp >= %s) AS failed_logins_24h,
          (SELECT COUNT(*) FROM Users WHERE locked_until IS NOT NULL AND locked_until > %s) AS locked_accounts,
          (SELECT COUNT(*) FROM Audit_Log WHERE log_category = 'AUDIT') AS audit_entries
        """, (today, today, (datetime.now() - timedelta(hours=24)).strftime('%Y-%m-%d %H:%M:%S'), now_str()), fetch='one')
    m['aum'] = round(m['total_cash'] + m['holdings_value'], 2)
    return m


def get_admin_charts():
    cutoff = (date.today() - timedelta(days=45)).isoformat()
    turnover = execute_query("""
        SELECT transaction_date, SUM(CASE WHEN transaction_type = 'BUY' THEN total_turnover ELSE 0 END) AS buy,
               SUM(CASE WHEN transaction_type = 'SELL' THEN total_turnover ELSE 0 END) AS sell
        FROM vw_daily_transaction_summary WHERE transaction_date >= %s
        GROUP BY transaction_date ORDER BY transaction_date""", (cutoff,))
    if not turnover:   # fall back to all-time if there was no recent activity
        turnover = execute_query("""
            SELECT transaction_date, SUM(CASE WHEN transaction_type = 'BUY' THEN total_turnover ELSE 0 END) AS buy,
                   SUM(CASE WHEN transaction_type = 'SELL' THEN total_turnover ELSE 0 END) AS sell
            FROM vw_daily_transaction_summary GROUP BY transaction_date ORDER BY transaction_date""")
    sector_aum = execute_query("""SELECT sector, ROUND(SUM(current_value), 2) AS value FROM vw_portfolio_summary
                                  GROUP BY sector ORDER BY value DESC""")
    top_stocks = execute_query("""SELECT s.symbol, COUNT(*) AS trades, ROUND(SUM(t.total_amount), 2) AS turnover
                                  FROM Transactions t JOIN Stocks s ON s.stock_id = t.stock_id
                                  GROUP BY s.symbol ORDER BY turnover DESC LIMIT 7""")
    logins = execute_query("""SELECT status, COUNT(*) AS n FROM vw_login_history GROUP BY status""")
    return {'turnover': turnover, 'sector_aum': sector_aum, 'top_stocks': top_stocks, 'logins': logins}


def get_recent_activity(limit=8):
    trades = execute_query("""SELECT t.transaction_id, t.transaction_type, t.quantity, t.price, t.total_amount,
                                     t.transaction_date, t.transaction_time, u.name AS user_name, s.symbol
                              FROM Transactions t JOIN Users u ON u.user_id = t.user_id
                              JOIN Stocks s ON s.stock_id = t.stock_id
                              ORDER BY t.transaction_id DESC LIMIT %s""", (limit,))
    signups = execute_query("""SELECT u.user_id, u.name, u.email, u.created_at, u.account_status
                               FROM Users u ORDER BY u.user_id DESC LIMIT %s""", (limit,))
    return {'trades': trades, 'signups': signups}


# ---------------------------------------------------------------------------
# Users
# ---------------------------------------------------------------------------
def list_users(search=None, status=None, role=None):
    sql = """SELECT p.*, u.phone, u.created_at, u.last_login_at, u.locked_until, u.failed_login_attempts,
                    u.role AS role_name
             FROM vw_user_performance p
             JOIN Users u ON u.user_id = p.user_id
             WHERE 1=1"""
    params = []
    if search:
        sql += " AND (u.name LIKE %s OR u.email LIKE %s OR u.phone LIKE %s)"
        params += [f"%{search}%"] * 3
    if status in ('ACTIVE', 'SUSPENDED', 'CLOSED'):
        sql += " AND u.account_status = %s"
        params.append(status)
    if role in ('USER', 'ADMIN', 'SUPER_ADMIN'):
        sql += " AND u.role = %s"
        params.append(role)
    sql += " ORDER BY u.user_id"
    return execute_query(sql, params)


def get_user_detail(user_id):
    user = execute_query("""SELECT p.*, u.phone, u.created_at, u.last_login_at, u.locked_until, u.failed_login_attempts,
                                   u.role AS role_name
                            FROM vw_user_performance p JOIN Users u ON u.user_id = p.user_id
                            WHERE u.user_id = %s""", (user_id,), fetch='one')
    if not user:
        return None
    return {
        'user': user,
        'holdings': execute_query("SELECT * FROM vw_portfolio_summary WHERE user_id = %s ORDER BY current_value DESC", (user_id,)),
        'orders': execute_query("""SELECT o.*, s.symbol FROM Orders o JOIN Stocks s ON s.stock_id = o.stock_id
                                   WHERE o.user_id = %s ORDER BY o.order_id DESC LIMIT 25""", (user_id,)),
        'ledger': execute_query("""SELECT * FROM vw_fund_statement WHERE user_id = %s
                                   ORDER BY created_at DESC, fund_txn_id DESC LIMIT 25""", (user_id,)),
        'logins': execute_query("""SELECT * FROM vw_login_history WHERE user_id = %s ORDER BY login_id DESC LIMIT 15""", (user_id,)),
        'recon': execute_query("SELECT * FROM vw_cash_reconciliation WHERE user_id = %s", (user_id,), fetch='one'),
    }


def _role_of(user_id):
    row = execute_query("SELECT role FROM Users WHERE user_id = %s", (user_id,), fetch='one')
    return row['role'] if row else 'USER'


def set_user_status(actor, target_user_id, new_status, reason=''):
    """RBAC rules: nobody changes their own status; ADMINs manage investors only;
    SUPER_ADMIN can also manage ADMINs; SUPER_ADMIN accounts are untouchable."""
    if new_status not in ('ACTIVE', 'SUSPENDED', 'CLOSED'):
        return {'success': False, 'message': 'Invalid status.'}
    if actor['user_id'] == target_user_id:
        return {'success': False, 'message': 'You cannot change the status of your own account.'}
    target = execute_query("SELECT user_id, name, account_status FROM Users WHERE user_id = %s", (target_user_id,), fetch='one')
    if not target:
        return {'success': False, 'message': 'User not found.'}
    target_role = _role_of(target_user_id)
    if target_role == 'SUPER_ADMIN':
        return {'success': False, 'message': 'Super administrator accounts cannot be suspended or closed.'}
    if target_role == 'ADMIN' and actor['role'] != 'SUPER_ADMIN':
        return {'success': False, 'message': 'Only a super administrator can change another administrator\'s status.'}
    if target['account_status'] == new_status:
        return {'success': False, 'message': f"Account is already {new_status.lower()}."}
    with TransactionScope() as tx:
        tx.execute("UPDATE Users SET account_status = %s, updated_at = %s WHERE user_id = %s",
                   (new_status, now_str(), target_user_id))
        if new_status != 'ACTIVE':
            tx.execute("""UPDATE Orders SET status = 'CANCELLED', status_reason = 'Account suspended by compliance', updated_at = %s
                          WHERE user_id = %s AND status = 'PENDING'""", (now_str(), target_user_id))
        log_action(actor['user_id'], target_user_id, 'STATUS_CHANGE', 'Users', target_user_id,
                   f"{target['name']}: {target['account_status']} → {new_status}" + (f" ({reason[:120]})" if reason else ''),
                   previous_value=target['account_status'], new_value=new_status, tx=tx)
    return {'success': True, 'message': f"{target['name']} is now {new_status.lower()}."}


def unlock_user(actor, target_user_id):
    with TransactionScope() as tx:
        n = tx.execute("UPDATE Users SET locked_until = NULL, failed_login_attempts = 0 WHERE user_id = %s",
                       (target_user_id,)).rowcount
        if n:
            log_action(actor['user_id'], target_user_id, 'ACCOUNT_UNLOCK', 'Users', target_user_id,
                       'Login lock cleared by administrator', tx=tx)
    return {'success': bool(n), 'message': 'Account unlocked.' if n else 'User not found.'}


def adjust_funds(actor, target_user_id, raw_amount, direction, note):
    """Compliance adjustment (e.g. bonus credit / correction). Always goes through
    the ledger so vw_cash_reconciliation stays BALANCED."""
    try:
        amount = dec(raw_amount)
    except Exception:
        return {'success': False, 'message': 'Enter a valid amount.'}
    if amount <= 0 or amount > dec(1000000):
        return {'success': False, 'message': 'Amount must be between ₹0.01 and ₹10,00,000.'}
    if direction not in ('CREDIT', 'DEBIT'):
        return {'success': False, 'message': 'Choose credit or debit.'}
    if _role_of(target_user_id) != 'USER':
        return {'success': False, 'message': 'Funds can only be adjusted for investor accounts.'}
    note = (note or '').strip()[:200] or 'Compliance adjustment'
    try:
        with TransactionScope() as tx:
            sign = '+' if direction == 'CREDIT' else '-'
            tx.execute(f"UPDATE Users SET cash_balance = ROUND(cash_balance {sign} %s, 2), updated_at = %s WHERE user_id = %s",
                       (amount, now_str(), target_user_id))
            tx.execute("""INSERT INTO Fund_Transactions (user_id, txn_type, direction, amount, description, created_at)
                          VALUES (%s, 'ADJUSTMENT', %s, %s, %s, %s)""", (target_user_id, direction, amount, note, now_str()))
            log_action(actor['user_id'], target_user_id, 'FUNDS_ADJUSTMENT', 'Fund_Transactions', tx.lastrowid(),
                       f"{direction} ₹{amount:,.2f}: {note}", tx=tx)
    except Exception as exc:
        if 'below zero' in str(exc) or 'CHECK' in str(exc).upper():
            return {'success': False, 'message': 'Rejected by the database: the debit would make the balance negative.'}
        raise
    return {'success': True, 'message': f"{direction.title()} of ₹{amount:,.2f} recorded in the ledger."}


# ---------------------------------------------------------------------------
# Administrators (SUPER_ADMIN only)
# ---------------------------------------------------------------------------
def get_all_administrators():
    return execute_query("""SELECT * FROM vw_user_role_overview WHERE role_name IN ('SUPER_ADMIN','ADMIN')
                            ORDER BY CASE role_name WHEN 'SUPER_ADMIN' THEN 1 ELSE 2 END, user_id""")


def get_promotable_users(search=None):
    sql = """SELECT user_id, name, email, phone, created_at
             FROM Users
             WHERE role = 'USER' AND account_status = 'ACTIVE'"""
    params = []
    if search:
        sql += " AND (name LIKE %s OR email LIKE %s)"
        params += [f"%{search}%", f"%{search}%"]
    return execute_query(sql + " ORDER BY name LIMIT 50", params)


def _change_role(actor_id, target_user_id, new_role):
    with TransactionScope() as tx:
        actor = tx.execute("SELECT role FROM Users WHERE user_id = %s", (actor_id,)).fetchone()
        if not actor or actor['role'] != 'SUPER_ADMIN':
            return {'success': False, 'message': 'Only a super administrator can change roles.'}
        if actor_id == target_user_id:
            return {'success': False, 'message': 'You cannot change your own role.'}
        target = tx.execute("""SELECT user_id, name, email, account_status, role AS role_name
                               FROM Users WHERE user_id = %s""", (target_user_id,)).fetchone()
        if not target:
            return {'success': False, 'message': 'User not found.'}
        if target['role_name'] == new_role:
            return {'success': False, 'message': f"{target['name']} already has the {new_role} role."}
        if target['role_name'] == 'SUPER_ADMIN':
            supers = tx.execute("SELECT COUNT(*) AS n FROM Users WHERE role = 'SUPER_ADMIN'").fetchone()['n']
            if supers <= 1:
                return {'success': False, 'message': 'Cannot demote the last super administrator.'}
        if new_role == 'ADMIN' and target['account_status'] != 'ACTIVE':
            return {'success': False, 'message': 'Only active accounts can be promoted.'}
        if new_role == 'ADMIN':
            open_positions = tx.execute("""SELECT (SELECT COUNT(*) FROM Portfolio WHERE user_id = %s AND total_quantity > 0) +
                                                  (SELECT COUNT(*) FROM Orders WHERE user_id = %s AND status = 'PENDING') AS n""",
                                        (target_user_id, target_user_id)).fetchone()['n']
            if open_positions:
                return {'success': False, 'message': f"{target['name']} still has holdings or open orders. "
                                                     f"Staff accounts cannot hold trading positions."}
        tx.execute("UPDATE Users SET role = %s, role_assigned_by = %s, role_assigned_at = %s WHERE user_id = %s",
                   (new_role, actor_id, now_str(), target_user_id))
        log_action(actor_id, target_user_id, 'ROLE_CHANGE', 'Users', target_user_id,
                   f"{target['name']} ({target['email']}): {target['role_name']} → {new_role}",
                   previous_value=target['role_name'], new_value=new_role, tx=tx)
    return {'success': True, 'message': f"{target['name']} is now {new_role.replace('_', ' ').title()}."}


def promote_user_to_admin(actor_id, target_user_id):
    return _change_role(actor_id, target_user_id, 'ADMIN')


def demote_admin_to_user(actor_id, target_user_id):
    return _change_role(actor_id, target_user_id, 'USER')


# ---------------------------------------------------------------------------
# Ledgers & security
# ---------------------------------------------------------------------------
def list_orders(status=None, search=None, limit=300):
    sql = """SELECT o.*, u.name AS user_name, u.email AS user_email, s.symbol, s.current_price
             FROM Orders o JOIN Users u ON u.user_id = o.user_id JOIN Stocks s ON s.stock_id = o.stock_id WHERE 1=1"""
    params = []
    if status in ('PENDING', 'EXECUTED', 'CANCELLED', 'REJECTED'):
        sql += " AND o.status = %s"
        params.append(status)
    if search:
        sql += " AND (u.name LIKE %s OR u.email LIKE %s OR s.symbol LIKE %s)"
        params += [f"%{search}%"] * 3
    return execute_query(sql + " ORDER BY o.order_id DESC LIMIT %s", params + [int(limit)])


def list_transactions(tx_type=None, search=None, limit=300):
    sql = """SELECT t.*, u.name AS user_name, u.email AS user_email, s.symbol, s.company_name
             FROM Transactions t JOIN Users u ON u.user_id = t.user_id JOIN Stocks s ON s.stock_id = t.stock_id WHERE 1=1"""
    params = []
    if tx_type in ('BUY', 'SELL'):
        sql += " AND t.transaction_type = %s"
        params.append(tx_type)
    if search:
        sql += " AND (u.name LIKE %s OR u.email LIKE %s OR s.symbol LIKE %s)"
        params += [f"%{search}%"] * 3
    return execute_query(sql + " ORDER BY t.transaction_id DESC LIMIT %s", params + [int(limit)])


def get_login_history(status=None, limit=200):
    sql = """SELECT l.*, u.name AS user_name FROM vw_login_history l LEFT JOIN Users u ON u.user_id = l.user_id WHERE 1=1"""
    params = []
    if status in ('SUCCESS', 'FAILED', 'LOCKED', 'BLOCKED'):
        sql += " AND l.status = %s"
        params.append(status)
    return execute_query(sql + " ORDER BY l.login_id DESC LIMIT %s", params + [int(limit)])


def get_security_summary():
    since = (datetime.now() - timedelta(hours=24)).strftime('%Y-%m-%d %H:%M:%S')
    return {
        'by_status': execute_query("SELECT status, COUNT(*) AS n FROM vw_login_history GROUP BY status ORDER BY n DESC"),
        'suspicious_ips': execute_query("""SELECT ip_address, COUNT(*) AS failures, MAX(attempted_at) AS last_seen
                                          FROM vw_login_history WHERE status IN ('FAILED','LOCKED')
                                          GROUP BY ip_address HAVING COUNT(*) >= 1 ORDER BY failures DESC LIMIT 8"""),
        'locked': execute_query("SELECT user_id, name, email, locked_until FROM Users WHERE locked_until > %s", (now_str(),)),
        'failed_24h': execute_query("SELECT COUNT(*) AS n FROM vw_login_history WHERE status <> 'SUCCESS' AND attempted_at >= %s",
                                    (since,), fetch='one')['n'],
    }
