"""Market data: quotes (vw_market_quotes), candles, sectors, index and admin stock management."""
from datetime import date, timedelta

from services.audit_service import log_action
from services.db import TransactionScope, execute_query, now_str

# Free-float style index: SUM(price * shares) / divisor. The divisor is fixed so
# the index reads ~24,350 at the seed prices and moves with market cap.
INDEX_NAME = 'PULSE 22'
INDEX_DIVISOR = 5873515605.75

SECTORS = (
    'Automobile', 'Banking & Finance', 'Conglomerate', 'Consumer Goods',
    'Energy & Petrochem', 'Financial Services', 'FMCG', 'Healthcare & Pharma',
    'Information Tech', 'Infrastructure', 'Power & Utilities', 'Telecommunications',
)

SORTS = {
    'symbol': 'symbol ASC',
    'price_desc': 'current_price DESC',
    'price_asc': 'current_price ASC',
    'change_desc': 'day_change_percent DESC',
    'change_asc': 'day_change_percent ASC',
    'volume_desc': 'volume DESC',
    'mcap_desc': 'market_cap_cr DESC',
}


def get_quotes(search=None, sector=None, sort='symbol', include_inactive=False, limit=None):
    sql, params = "SELECT * FROM vw_market_quotes WHERE 1=1", []
    if not include_inactive:
        sql += " AND is_active = 1"
    if search:
        sql += " AND (symbol LIKE %s OR company_name LIKE %s)"
        params += [f"%{search}%", f"%{search}%"]
    if sector:
        sql += " AND sector_name = %s"
        params.append(sector)
    sql += " ORDER BY " + SORTS.get(sort, SORTS['symbol'])   # whitelisted, never user text
    if limit:
        sql += " LIMIT %s"
        params.append(int(limit))
    return execute_query(sql, params)


def get_stock(stock_id):
    return execute_query("SELECT * FROM vw_market_quotes WHERE stock_id = %s", (stock_id,), fetch='one')


def get_stock_by_symbol(symbol):
    return execute_query("SELECT * FROM vw_market_quotes WHERE symbol = %s", ((symbol or '').upper(),), fetch='one')


def get_sectors():
    return [{'sector_name': s} for s in SECTORS]


def get_sector_performance():
    return execute_query("SELECT * FROM vw_sector_performance WHERE stock_count > 0 ORDER BY avg_change_percent DESC")


def get_candles(stock_id, days=180):
    """Daily OHLCV with SQL-computed SMA(20)/SMA(50) from vw_stock_technicals."""
    cutoff = (date.today() - timedelta(days=int(days))).isoformat()
    return execute_query("""
        SELECT trade_date, open_price, high_price, low_price, close_price, volume, sma_20, sma_50, daily_return_pct
        FROM vw_stock_technicals
        WHERE stock_id = %s AND trade_date >= %s
        ORDER BY trade_date ASC""", (stock_id, cutoff))


def get_stock_stats(stock_id):
    """Holder statistics and recent performance for the stock page."""
    holders = execute_query("""
        SELECT COUNT(DISTINCT user_id) AS investors, COALESCE(SUM(total_quantity), 0) AS shares_held
        FROM Portfolio WHERE stock_id = %s AND total_quantity > 0""", (stock_id,), fetch='one')
    perf = {}
    for label, days in (('1W', 7), ('1M', 30), ('3M', 91), ('1Y', 365)):
        cutoff = (date.today() - timedelta(days=days)).isoformat()
        row = execute_query("""
            SELECT close_price FROM Stock_Price_History
            WHERE stock_id = %s AND trade_date >= %s ORDER BY trade_date ASC LIMIT 1""",
                            (stock_id, cutoff), fetch='one')
        perf[label] = row['close_price'] if row else None
    watchers = execute_query(
        "SELECT COUNT(*) AS n FROM Portfolio WHERE stock_id = %s AND is_watchlisted = 1",
        (stock_id,), fetch='one')['n']
    return {'investors': holders['investors'], 'shares_held': holders['shares_held'],
            'watchers': watchers, 'perf_base': perf}


def get_market_overview():
    quotes = get_quotes()
    adv = sum(1 for q in quotes if q['day_change'] > 0)
    dec = sum(1 for q in quotes if q['day_change'] < 0)
    ranked = sorted(quotes, key=lambda q: q['day_change_percent'], reverse=True)
    return {
        'index': get_index(),
        'gainers': [q for q in ranked if q['day_change_percent'] > 0][:5],
        'losers': [q for q in reversed(ranked) if q['day_change_percent'] < 0][:5],
        'most_active': sorted(quotes, key=lambda q: q['volume'], reverse=True)[:5],
        'advances': adv, 'declines': dec, 'unchanged': len(quotes) - adv - dec,
        'total_stocks': len(quotes),
        'total_volume': sum(q['volume'] for q in quotes),
    }


def get_index():
    row = execute_query("""
        SELECT SUM(current_price * shares_outstanding) AS cap_now,
               SUM(previous_close * shares_outstanding) AS cap_prev
        FROM Stocks WHERE is_active = 1""", fetch='one')
    now_v = (row['cap_now'] or 0) / INDEX_DIVISOR
    prev_v = (row['cap_prev'] or 0) / INDEX_DIVISOR
    chg = now_v - prev_v
    return {'name': INDEX_NAME, 'value': round(now_v, 2), 'change': round(chg, 2),
            'change_percent': round(chg * 100 / prev_v, 2) if prev_v else 0}


def get_index_history(days=180):
    """Daily PULSE 22 closes: SUM(close * shares) / divisor, grouped by trade date."""
    cutoff = (date.today() - timedelta(days=int(days))).isoformat()
    rows = execute_query("""
        SELECT h.trade_date, SUM(h.close_price * s.shares_outstanding) AS cap
        FROM Stock_Price_History h JOIN Stocks s ON s.stock_id = h.stock_id
        WHERE h.trade_date >= %s AND s.is_active = 1
        GROUP BY h.trade_date
        HAVING COUNT(*) = (SELECT COUNT(*) FROM Stocks WHERE is_active = 1)
        ORDER BY h.trade_date""", (cutoff,))
    return [{'date': r['trade_date'], 'value': round(r['cap'] / INDEX_DIVISOR, 2)} for r in rows]


def svg_series(values, width=1200, height=320, pad=8):
    """Turn a list of numbers into SVG line + area path strings (server-side, no JS)."""
    if len(values) < 2:
        return None
    lo, hi = min(values), max(values)
    span = (hi - lo) or 1
    step = (width - 2 * pad) / (len(values) - 1)
    pts = [(pad + i * step, pad + (height - 2 * pad) * (1 - (v - lo) / span)) for i, v in enumerate(values)]
    line = 'M' + ' L'.join(f'{x:.1f},{y:.1f}' for x, y in pts)
    area = f'{line} L{pts[-1][0]:.1f},{height} L{pts[0][0]:.1f},{height} Z'
    return {'line': line, 'area': area, 'width': width, 'height': height,
            'first': values[0], 'last': values[-1], 'low': lo, 'high': hi,
            'change_percent': round((values[-1] - values[0]) * 100 / values[0], 2) if values[0] else 0}


def svg_candles(stock_id, days=75, width=640, height=300, pad=10):
    """Server-rendered candlestick SVG geometry for static showcases (home page)."""
    rows = get_candles(stock_id, days)
    if len(rows) < 2:
        return None
    lo = min(r['low_price'] for r in rows)
    hi = max(r['high_price'] for r in rows)
    span = (hi - lo) or 1
    slot = (width - 2 * pad) / len(rows)
    y = lambda v: pad + (height - 2 * pad) * (1 - (v - lo) / span)
    candles, sma = [], []
    for i, r in enumerate(rows):
        cx = pad + slot * (i + 0.5)
        o, c = y(r['open_price']), y(r['close_price'])
        candles.append({'x': round(cx - slot * 0.32, 1), 'cx': round(cx, 1), 'w': round(max(slot * 0.64, 1), 1),
                        'top': round(min(o, c), 1), 'h': round(max(abs(o - c), 1), 1),
                        'hi': round(y(r['high_price']), 1), 'lo': round(y(r['low_price']), 1),
                        'up': r['close_price'] >= r['open_price']})
        if r['sma_20'] is not None:
            sma.append(f"{cx:.1f},{y(r['sma_20']):.1f}")
    return {'candles': candles, 'sma': 'M' + ' L'.join(sma) if sma else '', 'width': width, 'height': height,
            'last': rows[-1]['close_price'], 'first': rows[0]['close_price']}


def search_stocks(term, limit=8):
    term = (term or '').strip()
    if not term:
        return get_quotes(sort='mcap_desc', limit=limit)
    return execute_query("""
        SELECT stock_id, symbol, company_name, sector, current_price, day_change_percent
        FROM vw_market_quotes
        WHERE is_active = 1 AND (symbol LIKE %s OR company_name LIKE %s)
        ORDER BY CASE WHEN symbol LIKE %s THEN 0 ELSE 1 END, symbol
        LIMIT %s""", (f"%{term}%", f"%{term}%", f"{term}%", int(limit)))


# ---------------------------------------------------------------------------
# Admin: listings & prices
# ---------------------------------------------------------------------------
def _validate_listing(symbol, company_name, sector_name, price=None, shares=None):
    import re
    if not re.fullmatch(r'[A-Z0-9&\-]{1,15}', symbol or ''):
        return 'Symbol must be 1-15 characters: A-Z, 0-9, & or -.'
    if not company_name or len(company_name) > 120:
        return 'Company name is required (max 120 characters).'
    if sector_name not in SECTORS:
        return 'Please choose a valid sector.'
    if price is not None and not (0 < price < 10000000):
        return 'Price must be between ₹0.01 and ₹1,00,00,000.'
    if shares is not None and shares < 0:
        return 'Shares outstanding cannot be negative.'
    return None


def add_stock(symbol, company_name, sector_name, price, shares, exchange, acting_user_id):
    symbol = (symbol or '').strip().upper()
    company_name = (company_name or '').strip()
    sector_name = (sector_name or '').strip()
    try:
        price = round(float(price), 2)
        shares = int(shares or 0)
    except (TypeError, ValueError):
        return {'success': False, 'message': 'Price and shares must be numbers.'}
    err = _validate_listing(symbol, company_name, sector_name, price, shares)
    if err:
        return {'success': False, 'message': err}
    if exchange not in ('NSE', 'BSE'):
        exchange = 'NSE'
    if execute_query("SELECT 1 AS x FROM Stocks WHERE symbol = %s", (symbol,), fetch='one'):
        return {'success': False, 'message': f'{symbol} is already listed.'}
    now = now_str()
    with TransactionScope() as tx:
        tx.execute("""INSERT INTO Stocks (symbol, company_name, sector_name, exchange, current_price, previous_close,
                                          day_open, day_high, day_low, high_52w, low_52w, volume, shares_outstanding,
                                          is_active, listed_at, updated_at)
                      VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 0, %s, 1, %s, %s)""",
                   (symbol, company_name, sector_name, exchange, price, price, price, price, price, price, price,
                    shares, now, now))
        stock_id = tx.lastrowid()
        tx.execute("""INSERT INTO Stock_Price_History (stock_id, trade_date, open_price, high_price, low_price, close_price, volume)
                      VALUES (%s, %s, %s, %s, %s, %s, 0)""", (stock_id, date.today().isoformat(), price, price, price, price))
        log_action(acting_user_id, None, 'ADD_STOCK', 'Stocks', stock_id,
                   f'Listed {symbol} ({company_name}) at ₹{price:,.2f}', new_value=f'{price:.2f}', tx=tx)
    return {'success': True, 'message': f'{symbol} listed successfully.', 'stock_id': stock_id}


def update_stock(stock_id, company_name, sector_name, shares, acting_user_id):
    stock = execute_query("SELECT * FROM Stocks WHERE stock_id = %s", (stock_id,), fetch='one')
    if not stock:
        return {'success': False, 'message': 'Stock not found.'}
    try:
        shares = int(shares or 0)
    except (TypeError, ValueError):
        return {'success': False, 'message': 'Shares must be a whole number.'}
    company_name = (company_name or '').strip()
    sector_name = (sector_name or '').strip()
    err = _validate_listing(stock['symbol'], company_name, sector_name, shares=shares)
    if err:
        return {'success': False, 'message': err}
    with TransactionScope() as tx:
        tx.execute("UPDATE Stocks SET company_name = %s, sector_name = %s, shares_outstanding = %s, updated_at = %s WHERE stock_id = %s",
                   (company_name, sector_name, shares, now_str(), stock_id))
        log_action(acting_user_id, None, 'UPDATE_STOCK', 'Stocks', stock_id, f"Edited listing details of {stock['symbol']}",
                   previous_value=f"{stock['company_name']} / {stock['sector_name']}",
                   new_value=f"{company_name} / {sector_name}", tx=tx)
    return {'success': True, 'message': f"{stock['symbol']} updated."}


def update_stock_price(stock_id, new_price, acting_user_id):
    """Manual price override. Triggers update the candle, 52w range and alerts;
    then pending limit orders are matched against the new price."""
    try:
        new_price = round(float(new_price), 2)
    except (TypeError, ValueError):
        return {'success': False, 'message': 'Enter a valid price.'}
    stock = execute_query("SELECT stock_id, symbol, current_price, previous_close FROM Stocks WHERE stock_id = %s",
                          (stock_id,), fetch='one')
    if not stock:
        return {'success': False, 'message': 'Stock not found.'}
    if not (0 < new_price <= stock['previous_close'] * 1.2 and new_price >= stock['previous_close'] * 0.8):
        return {'success': False, 'message': f"Price must stay within the ±20% circuit band of the previous close "
                                             f"(₹{stock['previous_close'] * 0.8:,.2f} – ₹{stock['previous_close'] * 1.2:,.2f})."}
    with TransactionScope() as tx:
        tx.execute("UPDATE Stocks SET current_price = %s WHERE stock_id = %s", (new_price, stock_id))
        log_action(acting_user_id, None, 'PRICE_UPDATE', 'Stocks', stock_id,
                   f"Manual price update for {stock['symbol']}",
                   previous_value=f"{stock['current_price']:.2f}", new_value=f"{new_price:.2f}", tx=tx)
    from services.trade_service import match_pending_orders
    filled = match_pending_orders([stock_id])
    msg = f"{stock['symbol']} price set to ₹{new_price:,.2f}."
    if filled:
        msg += f" {filled} pending limit order(s) executed."
    return {'success': True, 'message': msg}


def set_stock_active(stock_id, active, acting_user_id):
    stock = execute_query("SELECT symbol, is_active FROM Stocks WHERE stock_id = %s", (stock_id,), fetch='one')
    if not stock:
        return {'success': False, 'message': 'Stock not found.'}
    with TransactionScope() as tx:
        tx.execute("UPDATE Stocks SET is_active = %s, updated_at = %s WHERE stock_id = %s",
                   (1 if active else 0, now_str(), stock_id))
        if not active:
            tx.execute("""UPDATE Orders SET status = 'CANCELLED', status_reason = 'Stock suspended from trading', updated_at = %s
                          WHERE stock_id = %s AND status = 'PENDING'""", (now_str(), stock_id))
        log_action(acting_user_id, None, 'RELIST_STOCK' if active else 'DELIST_STOCK', 'Stocks', stock_id,
                   f"{'Resumed' if active else 'Suspended'} trading in {stock['symbol']}", tx=tx)
    return {'success': True, 'message': f"Trading in {stock['symbol']} {'resumed' if active else 'suspended'}."}


def delete_stock(stock_id, acting_user_id):
    """Hard delete is only allowed for listings with no trading history
    (FK RESTRICT on Orders/Transactions/Portfolio would block it anyway)."""
    stock = execute_query("SELECT symbol FROM Stocks WHERE stock_id = %s", (stock_id,), fetch='one')
    if not stock:
        return {'success': False, 'message': 'Stock not found.'}
    refs = execute_query("""SELECT (SELECT COUNT(*) FROM Orders WHERE stock_id = %s) +
                                   (SELECT COUNT(*) FROM Portfolio WHERE stock_id = %s AND total_quantity > 0) AS n""",
                         (stock_id, stock_id), fetch='one')['n']
    if refs:
        return {'success': False, 'message': f"{stock['symbol']} has trading history, so it cannot be deleted "
                                             f"(referential integrity). Suspend trading instead."}
    with TransactionScope() as tx:
        tx.execute("DELETE FROM Portfolio WHERE stock_id = %s AND total_quantity = 0", (stock_id,))
        tx.execute("DELETE FROM Stocks WHERE stock_id = %s", (stock_id,))   # history/alerts cascade
        log_action(acting_user_id, None, 'DELETE_STOCK', 'Stocks', stock_id, f"Deleted listing {stock['symbol']}", tx=tx)
    return {'success': True, 'message': f"{stock['symbol']} deleted."}
