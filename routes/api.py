"""JSON endpoints for the live terminal UI."""
from datetime import datetime

from flask import Blueprint, jsonify, render_template, request, session

from services.alerts_service import get_notifications, unread_count
from services.auth_service import current_user, login_required
from services.db import engine_label, get_db_mode
from services.market_service import get_candles, get_index, get_quotes, get_stock, search_stocks
from services.market_sim import market_state, maybe_tick
from services.portfolio_service import add_to_watchlist, get_portfolio_summary, is_in_watchlist, remove_from_watchlist

api_bp = Blueprint('api', __name__, url_prefix='/api')


@api_bp.route('/')
def api_index():
    """Interactive REST API Documentation & Live Explorer."""
    return render_template('api_docs.html')


@api_bp.route('/live')
def live():
    """Polled every few seconds by every page: advances the simulator (if due)
    and returns compact quotes + the signed-in investor's live P&L."""
    maybe_tick()
    quotes = get_quotes(include_inactive=False)
    payload = {
        'server_time': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        'market': market_state(),
        'index': get_index(),
        'quotes': {q['stock_id']: [q['current_price'], q['day_change'], q['day_change_percent'],
                                   q['day_high'], q['day_low'], q['volume']] for q in quotes},
    }
    user = current_user() if session.get('user_id') else None
    if user and user['role'] == 'USER' and user['account_status'] == 'ACTIVE':
        s = get_portfolio_summary(user['user_id'])
        payload['portfolio'] = {k: s[k] for k in ('total_invested', 'total_current_value', 'total_pnl', 'pnl_percent',
                                                  'day_pnl', 'day_pnl_percent', 'cash_balance', 'net_worth')}
        since = request.args.get('since')
        if since:
            payload['notifications'] = get_notifications(user['user_id'], since[:19])
        payload['unread_alerts'] = unread_count(user['user_id'])
    return jsonify(payload)


@api_bp.route('/stocks/search')
def stock_search():
    return jsonify([{k: r[k] for k in ('stock_id', 'symbol', 'company_name', 'sector', 'current_price', 'day_change_percent')}
                    for r in search_stocks(request.args.get('q', '')[:40])])


@api_bp.route('/stocks/<int:stock_id>')
def stock(stock_id):
    s = get_stock(stock_id)
    return (jsonify(s), 200) if s else (jsonify({'error': 'Stock not found'}), 404)


@api_bp.route('/stocks/<int:stock_id>/candles')
def candles(stock_id):
    days = min(max(request.args.get('days', 180, type=int), 5), 400)
    rows = get_candles(stock_id, days)
    return jsonify({
        'stock_id': stock_id,
        'candles': [{'time': r['trade_date'], 'open': r['open_price'], 'high': r['high_price'],
                     'low': r['low_price'], 'close': r['close_price']} for r in rows],
        'volume': [{'time': r['trade_date'], 'value': r['volume'],
                    'up': r['close_price'] >= r['open_price']} for r in rows],
        'sma20': [{'time': r['trade_date'], 'value': r['sma_20']} for r in rows if r['sma_20'] is not None],
        'sma50': [{'time': r['trade_date'], 'value': r['sma_50']} for r in rows if r['sma_50'] is not None],
    })


@api_bp.route('/portfolio/charts')
@login_required
def portfolio_charts():
    s = get_portfolio_summary(session['user_id'])
    return jsonify({'sectors': s['sector_distribution'], 'assets': s['asset_distribution'],
                    'total_invested': s['total_invested'], 'total_value': s['total_current_value'],
                    'total_pnl': s['total_pnl']})


@api_bp.route('/watchlist/toggle/<int:stock_id>', methods=['POST'])
@login_required
def toggle_watchlist(stock_id):
    uid = session['user_id']
    if is_in_watchlist(uid, stock_id):
        res = remove_from_watchlist(uid, stock_id)
        res['in_watchlist'] = False
    else:
        res = add_to_watchlist(uid, stock_id)
        res['in_watchlist'] = res['success']
    return jsonify(res)


@api_bp.route('/db-status')
def db_status():
    return jsonify({'engine': get_db_mode(), 'label': engine_label(), 'status': 'connected'})
