from flask import Blueprint, flash, redirect, render_template, request, session, url_for

from config import Config
from services.auth_service import login_required
from services.funds_service import deposit, get_funds_summary, get_statement, withdraw

funds_bp = Blueprint('funds', __name__)


@funds_bp.route('/funds')
@login_required
def index():
    uid = session['user_id']
    return render_template('funds/index.html', summary=get_funds_summary(uid), statement=get_statement(uid, 200),
                           max_deposit=Config.MAX_DEPOSIT)


@funds_bp.route('/funds/deposit', methods=['POST'])
@login_required
def add():
    res = deposit(session['user_id'], request.form.get('amount'))
    flash(res['message'], 'success' if res['success'] else 'danger')
    return redirect(url_for('funds.index'))


@funds_bp.route('/funds/withdraw', methods=['POST'])
@login_required
def take():
    res = withdraw(session['user_id'], request.form.get('amount'))
    flash(res['message'], 'success' if res['success'] else 'danger')
    return redirect(url_for('funds.index'))
