"""Holdings, orders, trade book and watchlist for an investor."""
from datetime import date, timedelta

from services.db import execute_query, execute_update, now_str


def get_holdings(user_id):
    return execute_query("SELECT * FROM vw_portfolio_summary WHERE user_id = %s ORDER BY current_value DESC", (user_id,))


def get_portfolio_summary(user_id):
    perf = execute_query("SELECT * FROM vw_user_performance WHERE user_id = %s", (user_id,), fetch='one')
    if not perf:
        return None
    holdings = get_holdings(user_id)
    invested = sum(h['total_investment'] for h in holdings)
    current = sum(h['current_value'] for h in holdings)
    day_pnl = sum(h['day_pnl'] for h in holdings)
    prev_value = current - day_pnl
    pnl = round(current - invested, 2)

    sectors, assets = {}, {}
    for h in holdings:
        sectors[h['sector']] = round(sectors.get(h['sector'], 0) + h['current_value'], 2)
        assets[h['symbol']] = h['current_value']

    open_orders = execute_query("SELECT COUNT(*) AS n FROM Orders WHERE user_id = %s AND status = 'PENDING'",
                                (user_id,), fetch='one')['n']
    return {
        'holdings': holdings,
        'holdings_count': len(holdings),
        'total_invested': round(invested, 2),
        'total_current_value': round(current, 2),
        'total_pnl': pnl,
        'pnl_percent': round(pnl * 100 / invested, 2) if invested else 0.0,
        'day_pnl': round(day_pnl, 2),
        'day_pnl_percent': round(day_pnl * 100 / prev_value, 2) if prev_value else 0.0,
        'realized_pnl': perf['realized_pnl'],
        'cash_balance': perf['cash_balance'],
        'net_worth': perf['net_worth'],
        'open_orders': open_orders,
        'sector_distribution': dict(sorted(sectors.items(), key=lambda kv: -kv[1])),
        'asset_distribution': dict(sorted(assets.items(), key=lambda kv: -kv[1])),
    }


def get_holdings_value_history(user_id, days=120):
    """Value of the CURRENT holdings at each historical close (SQL GROUP BY over a join)."""
    cutoff = (date.today() - timedelta(days=days)).isoformat()
    return execute_query("""
        SELECT h.trade_date, ROUND(SUM(p.total_quantity * h.close_price), 2) AS value,
               ROUND(SUM(p.total_quantity * p.average_buy_price), 2) AS invested
        FROM Portfolio p
        JOIN Stock_Price_History h ON h.stock_id = p.stock_id
        WHERE p.user_id = %s AND p.total_quantity > 0 AND h.trade_date >= %s
        GROUP BY h.trade_date
        HAVING COUNT(*) = (SELECT COUNT(*) FROM Portfolio WHERE user_id = %s AND total_quantity > 0)
        ORDER BY h.trade_date""", (user_id, cutoff, user_id))


def get_holding(user_id, stock_id):
    return execute_query("SELECT * FROM vw_portfolio_summary WHERE user_id = %s AND stock_id = %s",
                         (user_id, stock_id), fetch='one')


def get_orders(user_id, status=None, limit=200):
    sql = """SELECT o.*, s.symbol, s.company_name, s.current_price, t.transaction_id, t.charges, t.net_amount
             FROM Orders o
             JOIN Stocks s ON s.stock_id = o.stock_id
             LEFT JOIN Transactions t ON t.order_id = o.order_id
             WHERE o.user_id = %s"""
    params = [user_id]
    if status == 'OPEN':
        sql += " AND o.status = 'PENDING'"
    elif status in ('EXECUTED', 'CANCELLED', 'REJECTED'):
        sql += " AND o.status = %s"
        params.append(status)
    elif status == 'HISTORY':
        sql += " AND o.status <> 'PENDING'"
    sql += " ORDER BY o.order_id DESC LIMIT %s"
    params.append(int(limit))
    return execute_query(sql, params)


def get_order_counts(user_id):
    rows = execute_query("SELECT status, COUNT(*) AS n FROM Orders WHERE user_id = %s GROUP BY status", (user_id,))
    return {r['status']: r['n'] for r in rows}


def get_user_transactions(user_id, stock_id=None, tx_type=None, start_date=None, end_date=None,
                          transaction_id=None, limit=None, offset=0):
    sql = """SELECT t.*, s.symbol, s.company_name, s.sector_name AS sector
             FROM Transactions t
             JOIN Stocks s ON s.stock_id = t.stock_id
             WHERE t.user_id = %s"""
    params = [user_id]
    if transaction_id:
        sql += " AND t.transaction_id = %s"
        params.append(int(transaction_id))
    if stock_id:
        sql += " AND t.stock_id = %s"
        params.append(int(stock_id))
    if tx_type in ('BUY', 'SELL'):
        sql += " AND t.transaction_type = %s"
        params.append(tx_type)
    if start_date:
        sql += " AND t.transaction_date >= %s"
        params.append(start_date)
    if end_date:
        sql += " AND t.transaction_date <= %s"
        params.append(end_date)
    sql += " ORDER BY t.transaction_date DESC, t.transaction_time DESC, t.transaction_id DESC"
    if limit:
        sql += " LIMIT %s OFFSET %s"
        params += [int(limit), int(offset)]
    return execute_query(sql, params)


def get_trade_stats(user_id):
    return execute_query("""
        SELECT COUNT(*) AS trades,
               COALESCE(SUM(CASE WHEN transaction_type = 'BUY' THEN total_amount END), 0) AS bought,
               COALESCE(SUM(CASE WHEN transaction_type = 'SELL' THEN total_amount END), 0) AS sold,
               COALESCE(SUM(charges), 0) AS charges,
               COALESCE(SUM(realized_pnl), 0) AS realized,
               COALESCE(SUM(CASE WHEN realized_pnl > 0 THEN 1 ELSE 0 END), 0) AS winning,
               COALESCE(SUM(CASE WHEN realized_pnl < 0 THEN 1 ELSE 0 END), 0) AS losing
        FROM Transactions WHERE user_id = %s""", (user_id,), fetch='one')


# ---------------------------------------------------------------------------
# Watchlist (backed by Portfolio.is_watchlisted = 1 / vw_watchlist)
# ---------------------------------------------------------------------------
def get_user_watchlist(user_id):
    return execute_query("""
        SELECT * FROM vw_watchlist
        WHERE user_id = %s
        ORDER BY portfolio_id""", (user_id,))


def watchlist_ids(user_id):
    return {r['stock_id'] for r in execute_query(
        "SELECT stock_id FROM Portfolio WHERE user_id = %s AND is_watchlisted = 1", (user_id,))}


def is_in_watchlist(user_id, stock_id):
    return bool(execute_query(
        "SELECT 1 AS x FROM Portfolio WHERE user_id = %s AND stock_id = %s AND is_watchlisted = 1",
        (user_id, stock_id), fetch='one'))


def add_to_watchlist(user_id, stock_id):
    if not execute_query("SELECT 1 AS x FROM Stocks WHERE stock_id = %s", (stock_id,), fetch='one'):
        return {'success': False, 'message': 'Stock not found.'}
    existing = execute_query(
        "SELECT portfolio_id, is_watchlisted FROM Portfolio WHERE user_id = %s AND stock_id = %s",
        (user_id, stock_id), fetch='one')
    if existing and existing['is_watchlisted']:
        return {'success': False, 'message': 'Already in your watchlist.'}
    count = execute_query(
        "SELECT COUNT(*) AS n FROM Portfolio WHERE user_id = %s AND is_watchlisted = 1",
        (user_id,), fetch='one')['n']
    if count >= 50:
        return {'success': False, 'message': 'Watchlist limit (50) reached.'}
    now = now_str()
    try:
        if existing:
            execute_update("UPDATE Portfolio SET is_watchlisted = 1, watchlisted_at = %s WHERE portfolio_id = %s",
                           (now, existing['portfolio_id']))
        else:
            execute_update("""INSERT INTO Portfolio (user_id, stock_id, total_quantity, average_buy_price,
                                                     is_watchlisted, watchlisted_at, updated_at)
                              VALUES (%s, %s, 0, 0.00, 1, %s, %s)""",
                           (user_id, stock_id, now, now))
    except Exception:
        return {'success': False, 'message': 'Already in your watchlist.'}
    return {'success': True, 'message': 'Added to watchlist.'}


def remove_from_watchlist(user_id, stock_id):
    row = execute_query(
        "SELECT portfolio_id, total_quantity FROM Portfolio WHERE user_id = %s AND stock_id = %s",
        (user_id, stock_id), fetch='one')
    if row:
        if int(row['total_quantity']) > 0:
            execute_update("UPDATE Portfolio SET is_watchlisted = 0, watchlisted_at = NULL WHERE portfolio_id = %s",
                           (row['portfolio_id'],))
        else:
            execute_update("DELETE FROM Portfolio WHERE portfolio_id = %s", (row['portfolio_id'],))
    return {'success': True, 'message': 'Removed from watchlist.'}


def get_leaderboard(limit=20):
    return execute_query("SELECT * FROM vw_leaderboard ORDER BY return_rank, net_worth DESC LIMIT %s", (int(limit),))
