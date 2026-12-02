from flask import Blueprint, flash, jsonify, redirect, render_template, request, session, url_for

from services.alerts_service import cancel_alert, create_alert, get_alerts, mark_all_read
from services.auth_service import login_required
from services.portfolio_service import add_to_watchlist, get_user_watchlist, remove_from_watchlist
from services.security import safe_next_url

watchlist_bp = Blueprint('watchlist', __name__)


def _back(default):
    return redirect(safe_next_url(request.form.get('next')) or default)


@watchlist_bp.route('/watchlist')
@login_required
def index():
    return render_template('watchlist/index.html', watchlist=get_user_watchlist(session['user_id']))


@watchlist_bp.route('/watchlist/add/<int:stock_id>', methods=['POST'])
@login_required
def add(stock_id):
    res = add_to_watchlist(session['user_id'], stock_id)
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return jsonify(res)
    flash(res['message'], 'success' if res['success'] else 'info')
    return _back(url_for('watchlist.index'))


@watchlist_bp.route('/watchlist/remove/<int:stock_id>', methods=['POST'])
@login_required
def remove(stock_id):
    res = remove_from_watchlist(session['user_id'], stock_id)
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return jsonify(res)
    flash(res['message'], 'info')
    return _back(url_for('watchlist.index'))


@watchlist_bp.route('/alerts')
@login_required
def alerts():
    uid = session['user_id']
    rows = get_alerts(uid)
    mark_all_read(uid)
    return render_template('watchlist/alerts.html', alerts=rows)


@watchlist_bp.route('/alerts/create', methods=['POST'])
@login_required
def alert_create():
    res = create_alert(session['user_id'], request.form.get('stock_id', type=int), request.form.get('condition'),
                       request.form.get('target_price'))
    flash(res['message'], 'success' if res['success'] else 'danger')
    return _back(url_for('watchlist.alerts'))


@watchlist_bp.route('/alerts/<int:alert_id>/cancel', methods=['POST'])
@login_required
def alert_cancel(alert_id):
    res = cancel_alert(session['user_id'], alert_id)
    flash(res['message'], 'info')
    return _back(url_for('watchlist.alerts'))
