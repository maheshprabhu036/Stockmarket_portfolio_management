"""
Authentication, RBAC and account security.

* Separate investor and admin portals (an admin cannot sign in on the investor
  page and vice versa); roles are re-read from the database on every request.
* Brute-force protection: 5 wrong passwords lock the account for 15 minutes.
* Every attempt is recorded in Audit_Log (log_category = 'LOGIN' / vw_login_history).
* Password-reset tokens are random, single-use, short-lived and stored on Users only as
  SHA-256 digests (indexed lookup).
"""
import hashlib
import secrets
from datetime import datetime, timedelta
from functools import wraps

from flask import abort, flash, g, jsonify, redirect, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from config import Config
from services.audit_service import log_action, log_login
from services.db import TransactionScope, execute_query, execute_update, now_str
from services.security import (client_agent, client_ip, validate_email, validate_password,
                               validate_phone)

ADMIN_ROLES = ('ADMIN', 'SUPER_ADMIN')
_DUMMY_HASH = generate_password_hash('timing-equaliser-not-a-real-password')


# ---------------------------------------------------------------------------
# Roles & current user
# ---------------------------------------------------------------------------
def get_user_role(user_id):
    row = execute_query("SELECT role FROM Users WHERE user_id = %s", (user_id,), fetch='one')
    return row['role'] if row else 'USER'


def current_user():
    """The signed-in user (cached per request) or None."""
    if 'cached_user' in g:
        return g.cached_user
    user = None
    if session.get('user_id'):
        user = execute_query("""
            SELECT user_id, name, email, phone, cash_balance, account_status, last_login_at,
                   created_at, role
            FROM Users
            WHERE user_id = %s""", (session['user_id'],), fetch='one')
    g.cached_user = user
    return user


def _wants_json():
    return request.path.startswith('/api/') or request.headers.get('X-Requested-With') == 'XMLHttpRequest'


def _reject_inactive():
    session.clear()
    if _wants_json():
        return jsonify({'success': False, 'message': 'Session expired or account inactive.'}), 401
    flash('Your account is suspended or closed. Please contact support.', 'danger')
    return redirect(url_for('auth.login'))


def login_required(f):
    """Investor-only pages (trading, portfolio, funds ...)."""
    @wraps(f)
    def wrapper(*args, **kwargs):
        if 'user_id' not in session:
            if _wants_json():
                return jsonify({'success': False, 'message': 'Please sign in.'}), 401
            flash('Please sign in to continue.', 'warning')
            return redirect(url_for('auth.login', next=request.full_path.rstrip('?')))
        user = current_user()
        if not user or user['account_status'] != 'ACTIVE':
            return _reject_inactive()
        if user['role'] in ADMIN_ROLES:
            if _wants_json():
                return jsonify({'success': False, 'message': 'Administrator accounts cannot trade.'}), 403
            flash('Administrator accounts use the Admin Console and cannot place trades.', 'info')
            return redirect(url_for('admin.dashboard'))
        return f(*args, **kwargs)
    return wrapper


def admin_required(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        if 'user_id' not in session:
            if _wants_json():
                return jsonify({'success': False, 'message': 'Admin sign-in required.'}), 401
            flash('Administrator sign-in required.', 'warning')
            return redirect(url_for('admin.login', next=request.full_path.rstrip('?')))
        user = current_user()
        if not user or user['account_status'] != 'ACTIVE':
            return _reject_inactive()
        if user['role'] not in ADMIN_ROLES:
            abort(403)
        return f(*args, **kwargs)
    return wrapper


def super_admin_required(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        if 'user_id' not in session:
            flash('Super administrator sign-in required.', 'warning')
            return redirect(url_for('admin.login'))
        user = current_user()
        if not user or user['account_status'] != 'ACTIVE':
            return _reject_inactive()
        if user['role'] != 'SUPER_ADMIN':
            abort(403)
        return f(*args, **kwargs)
    return wrapper


# ---------------------------------------------------------------------------
# Sign-in with lockout + login history
# ---------------------------------------------------------------------------
def _record_login(user_id, email, portal, status):
    log_login(user_id, email, portal, status, client_ip(), client_agent(), now_str())


def authenticate(email, password, portal='INVESTOR'):
    """Return (user_dict, None) on success or (None, error_message)."""
    email = (email or '').strip().lower()
    generic = 'Invalid email or password.'
    user = execute_query("SELECT * FROM Users WHERE email = %s", (email,), fetch='one')

    if not user:
        check_password_hash(_DUMMY_HASH, password or '')   # equalise response time
        _record_login(None, email or '(blank)', portal, 'FAILED')
        return None, generic

    now = datetime.now()
    if user['locked_until']:
        locked_until = datetime.strptime(str(user['locked_until'])[:19], '%Y-%m-%d %H:%M:%S')
        if locked_until > now:
            mins = max(1, int((locked_until - now).total_seconds() // 60) + 1)
            _record_login(user['user_id'], email, portal, 'LOCKED')
            return None, f'Account temporarily locked after repeated failed attempts. Try again in {mins} minute(s).'

    if not check_password_hash(user['password_hash'], password or ''):
        attempts = int(user['failed_login_attempts'] or 0) + 1
        if attempts >= Config.MAX_FAILED_LOGINS:
            lock_until = (now + timedelta(minutes=Config.LOCKOUT_MINUTES)).strftime('%Y-%m-%d %H:%M:%S')
            execute_update("UPDATE Users SET failed_login_attempts = 0, locked_until = %s WHERE user_id = %s",
                           (lock_until, user['user_id']))
            _record_login(user['user_id'], email, portal, 'LOCKED')
            log_action(None, user['user_id'], 'ACCOUNT_LOCKED', 'Users', user['user_id'],
                       f'Account locked for {Config.LOCKOUT_MINUTES} min after {Config.MAX_FAILED_LOGINS} failed sign-ins')
            return None, f'Too many failed attempts. Account locked for {Config.LOCKOUT_MINUTES} minutes.'
        execute_update("UPDATE Users SET failed_login_attempts = %s WHERE user_id = %s", (attempts, user['user_id']))
        _record_login(user['user_id'], email, portal, 'FAILED')
        left = Config.MAX_FAILED_LOGINS - attempts
        return None, generic + (f' {left} attempt(s) left before the account is locked.' if left <= 2 else '')

    if user['account_status'] != 'ACTIVE':
        _record_login(user['user_id'], email, portal, 'BLOCKED')
        return None, f"This account is {user['account_status'].lower()}. Please contact support."

    role = user['role']
    if portal == 'ADMIN' and role not in ADMIN_ROLES:
        _record_login(user['user_id'], email, portal, 'BLOCKED')
        return None, 'This portal is restricted to administrators. Investors sign in on the main login page.'
    if portal == 'INVESTOR' and role in ADMIN_ROLES:
        _record_login(user['user_id'], email, portal, 'BLOCKED')
        return None, 'Administrator accounts must sign in through the Admin Console.'

    execute_update("UPDATE Users SET failed_login_attempts = 0, locked_until = NULL, last_login_at = %s WHERE user_id = %s",
                   (now_str(), user['user_id']))
    _record_login(user['user_id'], email, portal, 'SUCCESS')
    log_action(user['user_id'], user['user_id'], 'USER_LOGIN', 'Users', user['user_id'],
               f"{email} signed in to the {portal.lower()} portal as {role}")
    user['role'] = role
    return user, None


def start_session(user):
    """Regenerate the session on login (prevents session fixation)."""
    session.clear()
    session.permanent = True
    session['user_id'] = user['user_id']
    session['user_name'] = user['name']
    session['role'] = user['role']


# ---------------------------------------------------------------------------
# Registration & profile
# ---------------------------------------------------------------------------
def register_user(name, email, phone, password, initial_cash=None):
    name = (name or '').strip()
    email = (email or '').strip().lower()
    phone = (phone or '').strip().replace(' ', '')
    initial_cash = Config.INITIAL_CASH_BALANCE if initial_cash is None else initial_cash

    if not name or len(name) > 100:
        return {'success': False, 'message': 'Please enter your full name (max 100 characters).'}
    if not validate_email(email):
        return {'success': False, 'message': 'Please enter a valid email address.'}
    if not validate_phone(phone):
        return {'success': False, 'message': 'Phone number must be 10-14 digits.'}
    err = validate_password(password)
    if err:
        return {'success': False, 'message': err}
    if execute_query("SELECT user_id FROM Users WHERE email = %s", (email,), fetch='one'):
        return {'success': False, 'message': 'An account with this email already exists. Please sign in.'}

    try:
        with TransactionScope() as tx:
            tx.execute("""INSERT INTO Users (name, email, phone, password_hash, role, cash_balance, account_status, created_at)
                          VALUES (%s, %s, %s, %s, 'USER', %s, 'ACTIVE', %s)""",
                       (name, email, phone, generate_password_hash(password), initial_cash, now_str()))
            user_id = tx.lastrowid()
            if initial_cash and initial_cash > 0:
                tx.execute("""INSERT INTO Fund_Transactions (user_id, txn_type, direction, amount, description, created_at)
                              VALUES (%s, 'OPENING_BALANCE', 'CREDIT', %s, 'Welcome paper-trading funds', %s)""",
                           (user_id, initial_cash, now_str()))
        return {'success': True, 'user_id': user_id, 'message': 'Registration successful.'}
    except Exception as exc:
        if 'UNIQUE' in str(exc).upper() or 'Duplicate' in str(exc):
            return {'success': False, 'message': 'An account with this email already exists.'}
        return {'success': False, 'message': 'Registration failed due to a database error. Please try again.'}


def update_user_profile(user_id, name, phone):
    name, phone = (name or '').strip(), (phone or '').strip().replace(' ', '')
    if not name or len(name) > 100:
        return {'success': False, 'message': 'Name cannot be blank.'}
    if not validate_phone(phone):
        return {'success': False, 'message': 'Phone number must be 10-14 digits.'}
    old = execute_query("SELECT name, phone FROM Users WHERE user_id = %s", (user_id,), fetch='one')
    execute_update("UPDATE Users SET name = %s, phone = %s, updated_at = %s WHERE user_id = %s",
                   (name, phone, now_str(), user_id))
    log_action(user_id, user_id, 'PROFILE_UPDATE', 'Users', user_id, 'Updated contact details',
               previous_value=f"{old['name']} / {old['phone']}", new_value=f"{name} / {phone}")
    return {'success': True, 'message': 'Profile updated.'}


def change_password(user_id, current_password, new_password, confirm_password):
    user = execute_query("SELECT password_hash FROM Users WHERE user_id = %s", (user_id,), fetch='one')
    if not user or not check_password_hash(user['password_hash'], current_password or ''):
        return {'success': False, 'message': 'Current password is incorrect.'}
    if new_password != confirm_password:
        return {'success': False, 'message': 'New passwords do not match.'}
    if new_password == current_password:
        return {'success': False, 'message': 'New password must be different from the current one.'}
    err = validate_password(new_password)
    if err:
        return {'success': False, 'message': err}
    execute_update("UPDATE Users SET password_hash = %s, updated_at = %s WHERE user_id = %s",
                   (generate_password_hash(new_password), now_str(), user_id))
    log_action(user_id, user_id, 'PASSWORD_CHANGE', 'Users', user_id, 'Password changed')
    return {'success': True, 'message': 'Password updated successfully.'}


# ---------------------------------------------------------------------------
# Password recovery
# ---------------------------------------------------------------------------
def _digest(token):
    return hashlib.sha256(token.encode('utf-8')).hexdigest()


def create_reset_token(email, phone):
    """
    Issue a token only when BOTH the email and the registered phone number match
    (the old version handed out a reset link for any email, so anyone could take
    over any account). Returns the raw token, or None.
    """
    email = (email or '').strip().lower()
    phone = (phone or '').strip().replace(' ', '')
    user = execute_query("SELECT user_id, phone, account_status FROM Users WHERE email = %s", (email,), fetch='one')
    if not user or user['phone'] != phone or user['account_status'] != 'ACTIVE':
        return None
    token = secrets.token_urlsafe(32)
    expiry = (datetime.now() + timedelta(minutes=Config.RESET_TOKEN_MINUTES)).strftime('%Y-%m-%d %H:%M:%S')
    with TransactionScope() as tx:
        tx.execute("""UPDATE Users
                      SET reset_token_hash = %s, reset_expiry = %s, reset_used = 0, updated_at = %s
                      WHERE user_id = %s""",
                   (_digest(token), expiry, now_str(), user['user_id']))
        log_action(None, user['user_id'], 'PASSWORD_RESET_REQUEST', 'Users', user['user_id'],
                   'Password reset token issued after email + phone verification', tx=tx)
    return token


def verify_reset_token(token):
    if not token or len(token) > 128:
        return None
    return execute_query("""SELECT user_id FROM Users
                            WHERE reset_token_hash = %s AND reset_used = 0 AND reset_expiry > %s""",
                         (_digest(token), now_str()), fetch='one')


def reset_password_with_token(token, new_password, confirm_password=None):
    if confirm_password is not None and new_password != confirm_password:
        return {'success': False, 'message': 'Passwords do not match.'}
    err = validate_password(new_password)
    if err:
        return {'success': False, 'message': err}
    reset = verify_reset_token(token)
    if not reset:
        return {'success': False, 'message': 'This reset link is invalid or has expired.'}
    now = now_str()
    with TransactionScope() as tx:
        # Conditional update makes the token single-use even under concurrent requests
        used = tx.execute("""UPDATE Users
                             SET password_hash = %s, reset_used = 1, failed_login_attempts = 0,
                                 locked_until = NULL, updated_at = %s
                             WHERE user_id = %s AND reset_token_hash = %s AND reset_used = 0 AND reset_expiry > %s""",
                          (generate_password_hash(new_password), now, reset['user_id'], _digest(token), now)).rowcount
        if used != 1:
            return {'success': False, 'message': 'This reset link has already been used.'}
        log_action(reset['user_id'], reset['user_id'], 'PASSWORD_RESET', 'Users', reset['user_id'],
                   'Password reset via single-use token', tx=tx)
    return {'success': True, 'message': 'Password updated. You can now sign in.'}
