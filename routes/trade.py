from flask import Blueprint, flash, jsonify, redirect, render_template, request, session, url_for

from services.auth_service import login_required
from services.portfolio_service import get_order_counts, get_orders
from services.security import safe_next_url
from services.trade_service import cancel_order, place_order

trade_bp = Blueprint('trade', __name__)


def _ajax():
    return request.headers.get('X-Requested-With') == 'XMLHttpRequest'


@trade_bp.route('/orders')
@login_required
def orders():
    tab = request.args.get('tab', 'OPEN').upper()
    if tab not in ('OPEN', 'HISTORY', 'EXECUTED', 'CANCELLED', 'REJECTED'):
        tab = 'OPEN'
    uid = session['user_id']
    return render_template('trade/orders.html', orders=get_orders(uid, status=tab), tab=tab, counts=get_order_counts(uid))


@trade_bp.route('/trade')
@login_required
def index():
    """Legacy entry point: /trade?stock_id=1&action=sell opens the stock's order panel."""
    stock_id = request.args.get('stock_id', type=int)
    side = 'SELL' if request.args.get('action', '').lower() == 'sell' else 'BUY'
    if stock_id:
        return redirect(url_for('market.detail', stock_id=stock_id, side=side) + '#order-panel')
    return redirect(url_for('market.index'))


@trade_bp.route('/trade/order', methods=['POST'])
@login_required
def place():
    res = place_order(session['user_id'], request.form.get('stock_id', type=int), request.form.get('side'),
                      request.form.get('quantity'), request.form.get('order_type', 'MARKET'),
                      request.form.get('limit_price'))
    if _ajax():
        return jsonify(res), (200 if res['success'] else 400)
    flash(res['message'], 'success' if res['success'] else 'danger')
    return redirect(safe_next_url(request.form.get('next')) or url_for('trade.orders'))


@trade_bp.route('/trade/order/<int:order_id>/cancel', methods=['POST'])
@login_required
def cancel(order_id):
    res = cancel_order(session['user_id'], order_id)
    if _ajax():
        return jsonify(res), (200 if res['success'] else 400)
    flash(res['message'], 'success' if res['success'] else 'danger')
    return redirect(safe_next_url(request.form.get('next')) or url_for('trade.orders'))


# Backwards-compatible endpoints used by older forms
@trade_bp.route('/trade/buy', methods=['POST'])
@login_required
def buy():
    res = place_order(session['user_id'], request.form.get('stock_id', type=int), 'BUY', request.form.get('quantity'))
    if _ajax():
        return jsonify(res), (200 if res['success'] else 400)
    flash(res['message'], 'success' if res['success'] else 'danger')
    return redirect(url_for('trade.orders'))


@trade_bp.route('/trade/sell', methods=['POST'])
@login_required
def sell():
    res = place_order(session['user_id'], request.form.get('stock_id', type=int), 'SELL', request.form.get('quantity'))
    if _ajax():
        return jsonify(res), (200 if res['success'] else 400)
    flash(res['message'], 'success' if res['success'] else 'danger')
    return redirect(url_for('trade.orders'))
