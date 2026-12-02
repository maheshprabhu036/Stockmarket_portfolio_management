from flask import Blueprint, abort, render_template, request, session

from services.alerts_service import get_stock_alerts
from services.auth_service import current_user
from services.market_service import (get_quotes, get_sector_performance, get_sectors, get_stock, get_stock_stats,
                                     get_market_overview)
from services.portfolio_service import get_holding, watchlist_ids

market_bp = Blueprint('market', __name__)


@market_bp.route('/market')
def index():
    search = request.args.get('q', '').strip()[:40]
    sector = request.args.get('sector', '').strip()[:60] or None
    sort = request.args.get('sort', 'mcap_desc')
    user = current_user() if session.get('user_id') else None
    return render_template('market/index.html',
                           stocks=get_quotes(search=search, sector=sector, sort=sort),
                           sectors=get_sectors(), sector_perf=get_sector_performance(),
                           overview=get_market_overview(),
                           selected_sector=sector, sort=sort, search=search,
                           watch_ids=watchlist_ids(user['user_id']) if user and user['role'] == 'USER' else set())


@market_bp.route('/market/stock/<int:stock_id>')
def detail(stock_id):
    stock = get_stock(stock_id)
    if not stock:
        abort(404)
    user = current_user() if session.get('user_id') else None
    investor = bool(user and user['role'] == 'USER')
    peers = [q for q in get_quotes(sector=stock['sector_name']) if q['stock_id'] != stock_id][:5]
    return render_template('market/detail.html', stock=stock, stats=get_stock_stats(stock_id), peers=peers,
                           holding=get_holding(user['user_id'], stock_id) if investor else None,
                           alerts=get_stock_alerts(user['user_id'], stock_id) if investor else [],
                           in_watchlist=investor and stock_id in watchlist_ids(user['user_id']),
                           side=request.args.get('side', 'BUY').upper())
