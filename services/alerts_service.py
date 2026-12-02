"""Price alerts. Creation/cancel happen here; *firing* happens inside the
database (trg_stocks_after_update_alerts) whenever a price crosses the target."""
from services.db import execute_query, execute_update, now_str


def create_alert(user_id, stock_id, condition, target):
    condition = (condition or '').upper()
    if condition not in ('ABOVE', 'BELOW'):
        return {'success': False, 'message': 'Choose ABOVE or BELOW.'}
    try:
        target = round(float(target), 2)
    except (TypeError, ValueError):
        return {'success': False, 'message': 'Enter a valid target price.'}
    stock = execute_query("SELECT symbol, current_price FROM Stocks WHERE stock_id = %s AND is_active = 1",
                          (stock_id,), fetch='one')
    if not stock:
        return {'success': False, 'message': 'Stock not found.'}
    if target <= 0:
        return {'success': False, 'message': 'Target must be positive.'}
    if condition == 'ABOVE' and target <= stock['current_price']:
        return {'success': False, 'message': f"For an ABOVE alert the target must be higher than ₹{stock['current_price']:,.2f}."}
    if condition == 'BELOW' and target >= stock['current_price']:
        return {'success': False, 'message': f"For a BELOW alert the target must be lower than ₹{stock['current_price']:,.2f}."}
    active = execute_query("SELECT COUNT(*) AS n FROM Price_Alerts WHERE user_id = %s AND status = 'ACTIVE'",
                           (user_id,), fetch='one')['n']
    if active >= 25:
        return {'success': False, 'message': 'You can have at most 25 active alerts.'}
    execute_update("""INSERT INTO Price_Alerts (user_id, stock_id, alert_condition, target_price, status, created_at)
                      VALUES (%s, %s, %s, %s, 'ACTIVE', %s)""", (user_id, stock_id, condition, target, now_str()))
    return {'success': True, 'message': f"Alert set: {stock['symbol']} {condition.lower()} ₹{target:,.2f}."}


def cancel_alert(user_id, alert_id):
    execute_update("UPDATE Price_Alerts SET status = 'CANCELLED' WHERE alert_id = %s AND user_id = %s AND status = 'ACTIVE'",
                   (alert_id, user_id))
    return {'success': True, 'message': 'Alert cancelled.'}


def get_alerts(user_id):
    return execute_query("""SELECT a.*, s.symbol, s.company_name, s.current_price
                            FROM Price_Alerts a JOIN Stocks s ON s.stock_id = a.stock_id
                            WHERE a.user_id = %s
                            ORDER BY CASE a.status WHEN 'TRIGGERED' THEN 0 WHEN 'ACTIVE' THEN 1 ELSE 2 END,
                                     a.alert_id DESC""", (user_id,))


def get_stock_alerts(user_id, stock_id):
    return execute_query("""SELECT * FROM Price_Alerts WHERE user_id = %s AND stock_id = %s AND status = 'ACTIVE'
                            ORDER BY target_price""", (user_id, stock_id))


def unread_count(user_id):
    return execute_query("SELECT COUNT(*) AS n FROM Price_Alerts WHERE user_id = %s AND status = 'TRIGGERED' AND is_read = 0",
                         (user_id,), fetch='one')['n']


def mark_all_read(user_id):
    execute_update("UPDATE Price_Alerts SET is_read = 1 WHERE user_id = %s AND status = 'TRIGGERED' AND is_read = 0",
                   (user_id,))


def get_notifications(user_id, since):
    """Alerts fired and limit orders executed/rejected since `since` (for toasts)."""
    alerts = execute_query("""SELECT a.alert_id, s.symbol, a.alert_condition, a.target_price, a.triggered_price, a.triggered_at
                              FROM Price_Alerts a JOIN Stocks s ON s.stock_id = a.stock_id
                              WHERE a.user_id = %s AND a.status = 'TRIGGERED' AND a.triggered_at > %s
                              ORDER BY a.triggered_at""", (user_id, since))
    orders = execute_query("""SELECT o.order_id, s.symbol, o.order_side, o.quantity, o.status, o.executed_price,
                                     o.status_reason, o.updated_at
                              FROM Orders o JOIN Stocks s ON s.stock_id = o.stock_id
                              WHERE o.user_id = %s AND o.order_type = 'LIMIT' AND o.status IN ('EXECUTED','REJECTED')
                                AND o.updated_at > %s AND o.updated_at > o.placed_at
                              ORDER BY o.updated_at""", (user_id, since))
    return {'alerts': alerts, 'orders': orders}
