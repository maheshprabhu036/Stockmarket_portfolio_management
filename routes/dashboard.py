from flask import Blueprint, render_template, session

from services.auth_service import login_required
from services.market_service import get_market_overview, get_sector_performance
from services.portfolio_service import (get_holdings_value_history, get_leaderboard, get_orders,
                                        get_portfolio_summary, get_trade_stats)

dashboard_bp = Blueprint('dashboard', __name__)


@dashboard_bp.route('/dashboard')
@login_required
def index():
    uid = session['user_id']
    return render_template('dashboard/index.html',
                           summary=get_portfolio_summary(uid),
                           history=get_holdings_value_history(uid, 120),
                           orders=get_orders(uid, limit=6),
                           stats=get_trade_stats(uid),
                           market=get_market_overview(),
                           sectors=get_sector_performance())


@dashboard_bp.route('/leaderboard')
@login_required
def leaderboard():
    return render_template('dashboard/leaderboard.html', rows=get_leaderboard(50), me=session['user_id'])
