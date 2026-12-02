from flask import Blueprint, flash, redirect, render_template, request, session, url_for

from config import Config
from services.audit_service import log_action
from services.auth_service import (ADMIN_ROLES, authenticate, change_password, create_reset_token, current_user,
                                   login_required, register_user, reset_password_with_token, start_session,
                                   update_user_profile, verify_reset_token)
from services.db import execute_query
from services.security import safe_next_url

auth_bp = Blueprint('auth', __name__)


def _home_for(user):
    return url_for('admin.dashboard') if user['role'] in ADMIN_ROLES else url_for('dashboard.index')


@auth_bp.route('/register', methods=['GET', 'POST'])
def register():
    if session.get('user_id'):
        return redirect(url_for('landing'))
    form = {}
    if request.method == 'POST':
        form = {k: request.form.get(k, '').strip() for k in ('name', 'email', 'phone')}
        password = request.form.get('password', '')
        if password != request.form.get('confirm_password', ''):
            flash('Passwords do not match.', 'danger')
        elif not request.form.get('terms'):
            flash('Please accept the paper-trading terms to continue.', 'danger')
        else:
            res = register_user(form['name'], form['email'], form['phone'], password)
            if res['success']:
                flash(f"Account created! ₹{Config.INITIAL_CASH_BALANCE:,.0f} of virtual funds has been credited. "
                      f"Please sign in.", 'success')
                return redirect(url_for('auth.login', email=form['email'].lower()))
            flash(res['message'], 'danger')
    return render_template('auth/register.html', form=form)


@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    user = current_user() if session.get('user_id') else None
    if user:
        return redirect(_home_for(user))
    next_url = safe_next_url(request.args.get('next'))
    email = request.args.get('email', '')
    if request.method == 'POST':
        email = request.form.get('email', '').strip().lower()
        user, error = authenticate(email, request.form.get('password', ''), portal='INVESTOR')
        if user:
            start_session(user)
            flash(f"Welcome back, {user['name'].split()[0]}!", 'success')
            return redirect(safe_next_url(request.form.get('next')) or url_for('dashboard.index'))
        flash(error, 'danger')
    return render_template('auth/login.html', next_url=next_url, email=email)


@auth_bp.route('/logout', methods=['POST'])
def logout():
    uid = session.get('user_id')
    if uid:
        log_action(uid, uid, 'USER_LOGOUT', 'Users', uid, 'Signed out')
    session.clear()
    flash('You have been signed out.', 'info')
    return redirect(url_for('auth.login'))


@auth_bp.route('/profile', methods=['GET', 'POST'])
@login_required
def profile():
    uid = session['user_id']
    if request.method == 'POST':
        res = update_user_profile(uid, request.form.get('name'), request.form.get('phone'))
        flash(res['message'], 'success' if res['success'] else 'danger')
        if res['success']:
            session['user_name'] = request.form.get('name', '').strip()
        return redirect(url_for('auth.profile'))
    logins = execute_query("SELECT * FROM vw_login_history WHERE user_id = %s ORDER BY login_id DESC LIMIT 12", (uid,))
    activity = execute_query("""SELECT action, description, action_timestamp, ip_address FROM Audit_Log
                                WHERE log_category = 'AUDIT' AND affected_user_id = %s ORDER BY log_id DESC LIMIT 12""", (uid,))
    return render_template('auth/profile.html', logins=logins, activity=activity)


@auth_bp.route('/change-password', methods=['GET', 'POST'])
@login_required
def change_password_view():
    if request.method == 'POST':
        res = change_password(session['user_id'], request.form.get('current_password', ''),
                              request.form.get('new_password', ''), request.form.get('confirm_password', ''))
        flash(res['message'], 'success' if res['success'] else 'danger')
        if res['success']:
            return redirect(url_for('auth.profile'))
    return render_template('auth/change_password.html')


@auth_bp.route('/forgot-password', methods=['GET', 'POST'])
def forgot_password():
    reset_link = None
    if request.method == 'POST':
        token = create_reset_token(request.form.get('email'), request.form.get('phone'))
        if token and Config.DEMO_MODE:
            reset_link = url_for('auth.reset_password', token=token)
            flash('Identity verified. In production this link is e-mailed; demo mode shows it below.', 'success')
        else:
            # Same message whether or not the account exists (no user enumeration)
            flash('If the email and phone number match an active account, a reset link has been sent.', 'info')
    return render_template('auth/forgot_password.html', reset_link=reset_link,
                           minutes=Config.RESET_TOKEN_MINUTES)


@auth_bp.route('/reset-password/<token>', methods=['GET', 'POST'])
def reset_password(token):
    if not verify_reset_token(token):
        flash('This reset link is invalid, already used or expired. Please request a new one.', 'danger')
        return redirect(url_for('auth.forgot_password'))
    if request.method == 'POST':
        res = reset_password_with_token(token, request.form.get('new_password', ''), request.form.get('confirm_password', ''))
        flash(res['message'], 'success' if res['success'] else 'danger')
        if res['success']:
            return redirect(url_for('auth.login'))
    return render_template('auth/reset_password.html', token=token)
