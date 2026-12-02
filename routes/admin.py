from flask import Blueprint, abort, flash, redirect, render_template, request, session, url_for

from services import admin_service as svc
from services.audit_service import get_audit_actions, get_audit_logs
from services.auth_service import (ADMIN_ROLES, admin_required, authenticate, current_user, start_session,
                                   super_admin_required)
from services.market_service import (add_stock, delete_stock, get_quotes, get_sectors, set_stock_active, update_stock,
                                     update_stock_price)
from services.market_sim import market_state, maybe_tick, set_market_status, set_simulation
from services.security import safe_next_url

admin_bp = Blueprint('admin', __name__, url_prefix='/admin')


def _flash(res):
    flash(res['message'], 'success' if res['success'] else 'danger')


# ---------------------------------------------------------------------------
# Admin portal sign-in (separate from investor login)
# ---------------------------------------------------------------------------
@admin_bp.route('/login', methods=['GET', 'POST'])
def login():
    user = current_user() if session.get('user_id') else None
    if user and user['role'] in ADMIN_ROLES:
        return redirect(url_for('admin.dashboard'))
    if request.method == 'POST':
        user, error = authenticate(request.form.get('email', ''), request.form.get('password', ''), portal='ADMIN')
        if user:
            start_session(user)
            flash(f"Signed in to the Admin Console as {user['role'].replace('_', ' ').title()}.", 'success')
            return redirect(safe_next_url(request.form.get('next')) or url_for('admin.dashboard'))
        flash(error, 'danger')
    return render_template('admin/login.html', next_url=safe_next_url(request.args.get('next')))


@admin_bp.route('/')
@admin_bp.route('/dashboard')
@admin_required
def dashboard():
    return render_template('admin/index.html', metrics=svc.get_admin_metrics(), charts=svc.get_admin_charts(),
                           activity=svc.get_recent_activity(), market=market_state())


# ---------------------------------------------------------------------------
# Users
# ---------------------------------------------------------------------------
@admin_bp.route('/users')
@admin_required
def users():
    f = {'q': request.args.get('q', '').strip()[:60], 'status': request.args.get('status', ''),
         'role': request.args.get('role', '')}
    return render_template('admin/users.html', users=svc.list_users(f['q'], f['status'], f['role']), filters=f)


@admin_bp.route('/users/<int:user_id>')
@admin_required
def user_detail(user_id):
    detail = svc.get_user_detail(user_id)
    if not detail:
        abort(404)
    return render_template('admin/user_detail.html', d=detail)


@admin_bp.route('/users/<int:user_id>/status', methods=['POST'])
@admin_required
def user_status(user_id):
    _flash(svc.set_user_status(current_user(), user_id, request.form.get('status'), request.form.get('reason', '')))
    return redirect(safe_next_url(request.form.get('next')) or url_for('admin.users'))


@admin_bp.route('/users/<int:user_id>/unlock', methods=['POST'])
@admin_required
def user_unlock(user_id):
    _flash(svc.unlock_user(current_user(), user_id))
    return redirect(url_for('admin.user_detail', user_id=user_id))


@admin_bp.route('/users/<int:user_id>/adjust', methods=['POST'])
@admin_required
def user_adjust(user_id):
    _flash(svc.adjust_funds(current_user(), user_id, request.form.get('amount'), request.form.get('direction'),
                            request.form.get('note')))
    return redirect(url_for('admin.user_detail', user_id=user_id))


# ---------------------------------------------------------------------------
# Administrators (super admin)
# ---------------------------------------------------------------------------
@admin_bp.route('/admins')
@super_admin_required
def admin_management():
    search = request.args.get('q', '').strip()[:60]
    return render_template('admin/admin_management.html', admins=svc.get_all_administrators(),
                           candidates=svc.get_promotable_users(search), search=search)


@admin_bp.route('/admins/add', methods=['POST'])
@super_admin_required
def add_admin():
    _flash(svc.promote_user_to_admin(session['user_id'], request.form.get('target_user_id', type=int)))
    return redirect(url_for('admin.admin_management'))


@admin_bp.route('/admins/remove/<int:target_user_id>', methods=['POST'])
@super_admin_required
def remove_admin(target_user_id):
    _flash(svc.demote_admin_to_user(session['user_id'], target_user_id))
    return redirect(url_for('admin.admin_management'))


# ---------------------------------------------------------------------------
# Listings & prices
# ---------------------------------------------------------------------------
@admin_bp.route('/stocks')
@admin_required
def stocks():
    q = request.args.get('q', '').strip()[:40]
    return render_template('admin/stocks.html', stocks=get_quotes(search=q, include_inactive=True), sectors=get_sectors(), q=q)


@admin_bp.route('/stocks/add', methods=['POST'])
@admin_required
def stock_add():
    f = request.form
    _flash(add_stock(f.get('symbol'), f.get('company_name'), f.get('sector_name'), f.get('current_price'),
                     f.get('shares_outstanding'), f.get('exchange'), session['user_id']))
    return redirect(url_for('admin.stocks'))


@admin_bp.route('/stocks/<int:stock_id>/edit', methods=['POST'])
@admin_required
def stock_edit(stock_id):
    f = request.form
    _flash(update_stock(stock_id, f.get('company_name'), f.get('sector_name'), f.get('shares_outstanding'), session['user_id']))
    return redirect(url_for('admin.stocks'))


@admin_bp.route('/stocks/<int:stock_id>/price', methods=['POST'])
@admin_required
def stock_price_update(stock_id):
    _flash(update_stock_price(stock_id, request.form.get('new_price'), session['user_id']))
    return redirect(url_for('admin.stocks'))


@admin_bp.route('/stocks/<int:stock_id>/toggle', methods=['POST'])
@admin_required
def stock_toggle(stock_id):
    _flash(set_stock_active(stock_id, request.form.get('active') == '1', session['user_id']))
    return redirect(url_for('admin.stocks'))


@admin_bp.route('/stocks/<int:stock_id>/delete', methods=['POST'])
@super_admin_required
def stock_delete(stock_id):
    _flash(delete_stock(stock_id, session['user_id']))
    return redirect(url_for('admin.stocks'))


# ---------------------------------------------------------------------------
# Market control
# ---------------------------------------------------------------------------
@admin_bp.route('/market', methods=['GET', 'POST'])
@admin_required
def market():
    if request.method == 'POST':
        action = request.form.get('action')
        if action in ('open', 'close'):
            filled = set_market_status('OPEN' if action == 'open' else 'CLOSED', session['user_id'])
            flash(f"Market {'opened' if action == 'open' else 'closed'}."
                  + (f" {filled} queued order(s) executed." if filled else ''), 'success')
        elif action in ('sim_on', 'sim_off'):
            set_simulation(action == 'sim_on', session['user_id'])
            flash(f"Price simulator {'enabled' if action == 'sim_on' else 'paused'}.", 'success')
        elif action == 'tick':
            n = maybe_tick(force=True)
            flash(f'Manual tick: {n} prices moved; triggers updated candles and alerts.', 'success')
        return redirect(url_for('admin.market'))
    from services.db import execute_query
    book = execute_query("SELECT * FROM vw_order_book ORDER BY ABS(distance_percent)")
    return render_template('admin/market.html', state=market_state(), book=book)


# ---------------------------------------------------------------------------
# Ledgers & compliance
# ---------------------------------------------------------------------------
@admin_bp.route('/orders')
@admin_required
def orders():
    status = request.args.get('status', '')
    q = request.args.get('q', '').strip()[:60]
    return render_template('admin/orders.html', orders=svc.list_orders(status, q), status=status, q=q)


@admin_bp.route('/transactions')
@admin_required
def transactions():
    t = request.args.get('type', '')
    q = request.args.get('q', '').strip()[:60]
    return render_template('admin/transactions.html', transactions=svc.list_transactions(t, q), tx_type=t, q=q)


@admin_bp.route('/audit-logs')
@admin_required
def audit_logs():
    page = max(request.args.get('page', 1, type=int), 1)
    action = request.args.get('action', 'ALL')
    q = request.args.get('q', '').strip()[:60]
    per_page = 40
    rows, total = get_audit_logs(action, q, per_page, (page - 1) * per_page)
    return render_template('admin/audit_logs.html', logs=rows, total=total, page=page, per_page=per_page,
                           pages=max(1, -(-total // per_page)), action=action, q=q, actions=get_audit_actions())


@admin_bp.route('/security')
@admin_required
def security():
    status = request.args.get('status', '')
    return render_template('admin/security.html', logins=svc.get_login_history(status), summary=svc.get_security_summary(),
                           status=status)
