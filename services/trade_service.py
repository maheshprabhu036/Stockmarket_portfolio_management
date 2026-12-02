"""
Order management & execution engine.

Every order runs inside one ACID transaction:

    BEGIN
      INSERT Orders (PENDING)
      SAVEPOINT before_fill
        SELECT ... FROM Users     FOR UPDATE   -- lock the wallet row
        SELECT ... FROM Portfolio FOR UPDATE   -- lock the holding row
        UPDATE Users / INSERT Transactions / UPSERT Portfolio / INSERT Fund_Transactions
        UPDATE Orders -> EXECUTED
      (on a business-rule failure: ROLLBACK TO SAVEPOINT, Orders -> REJECTED)
    COMMIT

Limit orders that are not marketable stay PENDING and are filled later by
match_pending_orders() when the simulator or an admin moves the price.
"""
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal

from config import Config
from services.audit_service import log_action
from services.db import TransactionScope, execute_query, now_str

CENT = Decimal('0.01')


class OrderError(Exception):
    """A business-rule rejection (insufficient funds, oversell, ...)."""


def dec(value):
    return Decimal(str(value)).quantize(CENT, rounding=ROUND_HALF_UP)


def brokerage(gross):
    """MIN(₹20, 0.03 % of turnover) — same rule as fn_brokerage() in MySQL."""
    return min(dec(Config.BROKERAGE_CAP), (dec(gross) * Decimal(str(Config.BROKERAGE_RATE))).quantize(CENT, ROUND_HALF_UP))


def estimate_order(price, quantity, side):
    gross = dec(price) * int(quantity)
    charges = brokerage(gross)
    net = gross + charges if side == 'BUY' else gross - charges
    return {'gross': float(gross), 'charges': float(charges), 'net': float(net)}


def _market_open():
    from services.market_sim import get_setting
    return get_setting('market_status', 'OPEN') == 'OPEN'


# ---------------------------------------------------------------------------
# Core fill (must be called inside an open TransactionScope)
# ---------------------------------------------------------------------------
def _fill(tx, order_id, user_id, stock, side, qty, source):
    price = dec(stock['current_price'])
    user = tx.execute("SELECT user_id, cash_balance, account_status FROM Users WHERE user_id = %s FOR UPDATE",
                      (user_id,)).fetchone()
    if not user or user['account_status'] != 'ACTIVE':
        raise OrderError('Account is not active.')
    cash = dec(user['cash_balance'])
    holding = tx.execute("""SELECT portfolio_id, total_quantity, average_buy_price, is_watchlisted FROM Portfolio
                            WHERE user_id = %s AND stock_id = %s FOR UPDATE""", (user_id, stock['stock_id'])).fetchone()
    held = int(holding['total_quantity']) if holding else 0
    gross = price * qty
    charges = brokerage(gross)
    realized = None

    if side == 'BUY':
        net = gross + charges
        if cash < net:
            raise OrderError(f"Insufficient funds: order needs ₹{net:,.2f} (incl. ₹{charges:,.2f} charges), "
                             f"available ₹{cash:,.2f}.")
        tx.execute("UPDATE Users SET cash_balance = ROUND(cash_balance - %s, 2), updated_at = %s WHERE user_id = %s",
                   (net, now_str(), user_id))
        cash_after = cash - net
    else:
        if held < qty:
            raise OrderError(f"Oversell prevented: you hold {held} share(s) of {stock['symbol']}.")
        net = gross - charges
        realized = dec((price - dec(holding['average_buy_price'])) * qty)
        tx.execute("UPDATE Users SET cash_balance = ROUND(cash_balance + %s, 2), updated_at = %s WHERE user_id = %s",
                   (net, now_str(), user_id))
        cash_after = cash + net

    now = datetime.now()
    tx.execute("""INSERT INTO Transactions (order_id, user_id, stock_id, transaction_type, quantity, price, total_amount,
                                            charges, net_amount, realized_pnl, transaction_date, transaction_time,
                                            transaction_status, created_at)
                  VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'COMPLETED', %s)""",
               (order_id, user_id, stock['stock_id'], side, qty, price, gross, charges, net, realized,
                now.strftime('%Y-%m-%d'), now.strftime('%H:%M:%S'), now.strftime('%Y-%m-%d %H:%M:%S')))
    tx_id = tx.lastrowid()

    if side == 'BUY':
        if holding and held > 0:
            new_qty = held + qty
            new_avg = dec((dec(holding['average_buy_price']) * held + price * qty) / new_qty)
            tx.execute("UPDATE Portfolio SET total_quantity = %s, average_buy_price = %s, updated_at = %s WHERE portfolio_id = %s",
                       (new_qty, new_avg, now_str(), holding['portfolio_id']))
        elif holding:
            tx.execute("UPDATE Portfolio SET total_quantity = %s, average_buy_price = %s, updated_at = %s WHERE portfolio_id = %s",
                       (qty, price, now_str(), holding['portfolio_id']))
        else:
            tx.execute("INSERT INTO Portfolio (user_id, stock_id, total_quantity, average_buy_price, updated_at) "
                       "VALUES (%s, %s, %s, %s, %s)", (user_id, stock['stock_id'], qty, price, now_str()))
    else:
        if held == qty and not holding['is_watchlisted']:
            tx.execute("DELETE FROM Portfolio WHERE portfolio_id = %s", (holding['portfolio_id'],))
        elif held == qty:
            tx.execute("UPDATE Portfolio SET total_quantity = 0, average_buy_price = 0.00, updated_at = %s WHERE portfolio_id = %s",
                       (now_str(), holding['portfolio_id']))
        else:
            tx.execute("UPDATE Portfolio SET total_quantity = total_quantity - %s, updated_at = %s WHERE portfolio_id = %s",
                       (qty, now_str(), holding['portfolio_id']))

    verb = 'Bought' if side == 'BUY' else 'Sold'
    tx.execute("""INSERT INTO Fund_Transactions (user_id, txn_type, direction, amount, reference_id, description, created_at)
                  VALUES (%s, %s, %s, %s, %s, %s, %s)""",
               (user_id, 'TRADE_BUY' if side == 'BUY' else 'TRADE_SELL', 'DEBIT' if side == 'BUY' else 'CREDIT',
                net, tx_id, f"{verb} {qty} {stock['symbol']} @ {price}", now_str()))
    tx.execute("UPDATE Orders SET status = 'EXECUTED', executed_price = %s, status_reason = %s, updated_at = %s "
               "WHERE order_id = %s AND status = 'PENDING'",
               (price, 'Filled at market' if source == 'MARKET' else f'Limit order filled at ₹{price}', now_str(), order_id))
    log_action(user_id, user_id, f'{side}_ORDER', 'Transactions', tx_id,
               f"{verb} {qty} {stock['symbol']} @ ₹{price:,.2f} (charges ₹{charges:,.2f})"
               + (f", realised P&L ₹{realized:,.2f}" if realized is not None else ''),
               previous_value=f"Cash ₹{cash:,.2f}; held {held}",
               new_value=f"Cash ₹{cash_after:,.2f}; held {held + qty if side == 'BUY' else held - qty}", tx=tx)
    return {'transaction_id': tx_id, 'price': float(price), 'gross': float(gross), 'charges': float(charges),
            'net': float(net), 'realized_pnl': float(realized) if realized is not None else None,
            'cash_after': float(cash_after)}


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------
def place_order(user_id, stock_id, side, quantity, order_type='MARKET', limit_price=None):
    side = (side or '').upper()
    order_type = (order_type or 'MARKET').upper()
    if side not in ('BUY', 'SELL'):
        return {'success': False, 'message': 'Choose BUY or SELL.'}
    if order_type not in ('MARKET', 'LIMIT'):
        return {'success': False, 'message': 'Order type must be MARKET or LIMIT.'}
    try:
        qty = int(quantity)
    except (TypeError, ValueError):
        return {'success': False, 'message': 'Quantity must be a whole number.'}
    if qty <= 0 or qty > Config.MAX_ORDER_QUANTITY:
        return {'success': False, 'message': f'Quantity must be between 1 and {Config.MAX_ORDER_QUANTITY:,}.'}

    stock = execute_query("SELECT stock_id, symbol, current_price, previous_close, is_active FROM Stocks WHERE stock_id = %s",
                          (stock_id,), fetch='one')
    if not stock:
        return {'success': False, 'message': 'Stock not found.'}
    if not stock['is_active']:
        return {'success': False, 'message': f"Trading in {stock['symbol']} is suspended."}

    limit = None
    if order_type == 'LIMIT':
        try:
            limit = dec(limit_price)
        except Exception:
            return {'success': False, 'message': 'Enter a valid limit price.'}
        tick = Decimal(str(Config.TICK_SIZE))
        limit = (limit / tick).quantize(Decimal('1'), ROUND_HALF_UP) * tick
        prev = dec(stock['previous_close'])
        if limit <= 0 or limit < prev * Decimal('0.8') or limit > prev * Decimal('1.2'):
            return {'success': False, 'message': f"Limit price must be within the ±20% circuit band "
                                                 f"(₹{prev * Decimal('0.8'):,.2f} – ₹{prev * Decimal('1.2'):,.2f})."}
    elif not _market_open():
        return {'success': False, 'message': 'Market is closed. Place a LIMIT order (after-market order) instead.'}

    with TransactionScope(label='place_order') as tx:
        now = now_str()
        tx.execute("""INSERT INTO Orders (user_id, stock_id, order_side, order_type, quantity, limit_price, status, placed_at, updated_at)
                      VALUES (%s, %s, %s, %s, %s, %s, 'PENDING', %s, %s)""",
                   (user_id, stock['stock_id'], side, order_type, qty, limit, now, now))
        order_id = tx.lastrowid()
        live = tx.execute("SELECT stock_id, symbol, current_price FROM Stocks WHERE stock_id = %s", (stock['stock_id'],)).fetchone()
        price = dec(live['current_price'])
        marketable = (order_type == 'MARKET' or
                      (_market_open() and ((side == 'BUY' and price <= limit) or (side == 'SELL' and price >= limit))))

        status, fill, message = 'PENDING', None, None
        tx.savepoint('before_fill')
        try:
            if marketable:
                fill = _fill(tx, order_id, user_id, live, side, qty, 'MARKET' if order_type == 'MARKET' else 'LIMIT')
                status = 'EXECUTED'
                message = (f"{'Bought' if side == 'BUY' else 'Sold'} {qty} {live['symbol']} @ ₹{fill['price']:,.2f}"
                           + (f" (limit ₹{limit:,.2f})" if limit else ''))
            else:
                _validate_resting_order(tx, user_id, live, side, qty, limit)
                tx.execute("UPDATE Orders SET status_reason = %s WHERE order_id = %s",
                           ('Waiting for price to reach limit' if _market_open() else 'After-market order: queued until market opens',
                            order_id))
                message = (f"Limit {side.lower()} order placed: {qty} {live['symbol']} @ ₹{limit:,.2f}. "
                           f"It will execute automatically when the price {'falls to' if side == 'BUY' else 'rises to'} your limit.")
        except OrderError as exc:
            tx.rollback_to('before_fill')
            tx.execute("UPDATE Orders SET status = 'REJECTED', status_reason = %s, updated_at = %s WHERE order_id = %s",
                       (str(exc)[:255], now_str(), order_id))
            log_action(user_id, user_id, 'ORDER_REJECTED', 'Orders', order_id, str(exc)[:255], tx=tx)
            status, message = 'REJECTED', str(exc)

    return {'success': status != 'REJECTED', 'status': status, 'order_id': order_id, 'message': message,
            'fill': fill, 'symbol': live['symbol'], 'side': side, 'quantity': qty, 'order_type': order_type,
            'trace': tx.trace, 'trace_ms': tx.total_ms, 'outcome': tx.outcome}


def _validate_resting_order(tx, user_id, stock, side, qty, limit):
    """Pre-trade risk check for a PENDING limit order."""
    if side == 'BUY':
        need = dec(limit) * qty
        need += brokerage(need)
        user = tx.execute("SELECT cash_balance FROM Users WHERE user_id = %s", (user_id,)).fetchone()
        committed = tx.execute("""SELECT COALESCE(SUM(quantity * limit_price), 0) AS v FROM Orders
                                  WHERE user_id = %s AND status = 'PENDING' AND order_side = 'BUY'""", (user_id,)).fetchone()['v']
        # the new order itself is already PENDING in this transaction
        free = dec(user['cash_balance']) - dec(committed) + dec(limit) * qty
        if free < need:
            raise OrderError(f"Insufficient funds for this limit order: needs ₹{need:,.2f}, "
                             f"free cash after other open orders ₹{max(free, Decimal('0')):,.2f}.")
    else:
        row = tx.execute("""
            SELECT COALESCE((SELECT total_quantity FROM Portfolio WHERE user_id = %s AND stock_id = %s), 0) AS held,
                   COALESCE((SELECT SUM(quantity) FROM Orders WHERE user_id = %s AND stock_id = %s
                             AND status = 'PENDING' AND order_side = 'SELL'), 0) AS pending""",
                         (user_id, stock['stock_id'], user_id, stock['stock_id'])).fetchone()
        available = int(row['held']) - (int(row['pending']) - qty)
        if available < qty:
            raise OrderError(f"Oversell prevented: {available} share(s) of {stock['symbol']} available "
                             f"(held {row['held']}, already in open sell orders {int(row['pending']) - qty}).")


def cancel_order(user_id, order_id):
    with TransactionScope() as tx:
        n = tx.execute("""UPDATE Orders SET status = 'CANCELLED', status_reason = 'Cancelled by investor', updated_at = %s
                          WHERE order_id = %s AND user_id = %s AND status = 'PENDING'""",
                       (now_str(), order_id, user_id)).rowcount
        if n == 1:
            log_action(user_id, user_id, 'ORDER_CANCELLED', 'Orders', order_id, f'Cancelled order #{order_id}', tx=tx)
    if n == 1:
        return {'success': True, 'message': f'Order #{order_id} cancelled.'}
    return {'success': False, 'message': 'Order not found or no longer pending.'}


def match_pending_orders(stock_ids=None):
    """Matching engine: fill PENDING limit orders whose limit has been reached
    (time priority = oldest first). Returns the number of orders executed."""
    if not _market_open():
        return 0
    sql = """SELECT o.order_id FROM Orders o JOIN Stocks s ON s.stock_id = o.stock_id
             WHERE o.status = 'PENDING' AND o.order_type = 'LIMIT' AND s.is_active = 1
               AND ((o.order_side = 'BUY'  AND s.current_price <= o.limit_price)
                 OR (o.order_side = 'SELL' AND s.current_price >= o.limit_price))"""
    params = []
    if stock_ids:
        sql += " AND o.stock_id IN (" + ",".join(["%s"] * len(stock_ids)) + ")"
        params = [int(s) for s in stock_ids]
    sql += " ORDER BY o.placed_at, o.order_id"
    filled = 0
    for row in execute_query(sql, params):
        try:
            with TransactionScope(label='match') as tx:
                order = tx.execute("SELECT * FROM Orders WHERE order_id = %s FOR UPDATE", (row['order_id'],)).fetchone()
                if not order or order['status'] != 'PENDING':
                    continue
                stock = tx.execute("SELECT stock_id, symbol, current_price FROM Stocks WHERE stock_id = %s",
                                   (order['stock_id'],)).fetchone()
                price, limit = dec(stock['current_price']), dec(order['limit_price'])
                if (order['order_side'] == 'BUY' and price > limit) or (order['order_side'] == 'SELL' and price < limit):
                    continue
                tx.savepoint('before_fill')
                try:
                    _fill(tx, order['order_id'], order['user_id'], stock, order['order_side'], int(order['quantity']), 'LIMIT')
                    filled += 1
                except OrderError as exc:
                    tx.rollback_to('before_fill')
                    tx.execute("UPDATE Orders SET status = 'REJECTED', status_reason = %s, updated_at = %s WHERE order_id = %s",
                               (f'At execution: {exc}'[:255], now_str(), order['order_id']))
        except Exception as exc:  # never let one bad order stop the engine
            print(f"[matching] order {row['order_id']} skipped: {exc}")
    return filled
