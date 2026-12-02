from flask import Blueprint, render_template, request, session

from services.auth_service import login_required
from services.market_service import get_quotes
from services.portfolio_service import get_trade_stats, get_user_transactions

transactions_bp = Blueprint('transactions', __name__)


@transactions_bp.route('/transactions')
@login_required
def index():
    uid = session['user_id']
    f = {
        'transaction_id': request.args.get('transaction_id', type=int),
        'stock_id': request.args.get('stock_id', type=int),
        'type': request.args.get('type', 'ALL').upper(),
        'start_date': request.args.get('start_date') or None,
        'end_date': request.args.get('end_date') or None,
    }
    rows = get_user_transactions(uid, stock_id=f['stock_id'], tx_type=f['type'], start_date=f['start_date'],
                                 end_date=f['end_date'], transaction_id=f['transaction_id'])
    return render_template('transactions/index.html', transactions=rows, filters=f,
                           stocks=get_quotes(include_inactive=True), stats=get_trade_stats(uid))
