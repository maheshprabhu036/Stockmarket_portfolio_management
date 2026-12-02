from flask import Blueprint, render_template, session

from services.auth_service import login_required
from services.portfolio_service import get_portfolio_summary, get_trade_stats

portfolio_bp = Blueprint('portfolio', __name__)


@portfolio_bp.route('/portfolio')
@login_required
def index():
    uid = session['user_id']
    return render_template('portfolio/index.html', summary=get_portfolio_summary(uid), stats=get_trade_stats(uid))
