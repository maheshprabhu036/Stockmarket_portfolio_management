"""
StockPulse — Stock Market Portfolio Management System (DBMS project)

    python app.py           -> http://localhost:5000
    gunicorn app:app        (production)
"""
import os
import time
from datetime import datetime

from flask import Flask, g, redirect, render_template, request, session, url_for
from markupsafe import Markup, escape

from config import Config
from database.setup_database import ensure_database
from services.auth_service import ADMIN_ROLES, current_user
from services.db import engine_label, get_db_mode
from services.security import apply_security_headers, csrf_protect, get_csrf_token

app = Flask(__name__)
app.config.from_object(Config)
app.add_template_global(get_csrf_token, 'csrf_token')   # globals are visible inside imported macros

from routes.admin import admin_bp          # noqa: E402
from routes.api import api_bp              # noqa: E402
from routes.auth import auth_bp            # noqa: E402
from routes.dashboard import dashboard_bp  # noqa: E402
from routes.dbms import dbms_bp            # noqa: E402
from routes.funds import funds_bp          # noqa: E402
from routes.market import market_bp        # noqa: E402
from routes.portfolio import portfolio_bp  # noqa: E402
from routes.reports import reports_bp      # noqa: E402
from routes.trade import trade_bp          # noqa: E402
from routes.transactions import transactions_bp  # noqa: E402
from routes.watchlist import watchlist_bp  # noqa: E402

for bp in (auth_bp, dashboard_bp, market_bp, trade_bp, portfolio_bp, funds_bp, watchlist_bp,
           transactions_bp, reports_bp, admin_bp, dbms_bp, api_bp):
    app.register_blueprint(bp)

# Build the schema + sample data on first run only (never wipes existing data)
try:
    ensure_database()
except Exception as exc:  # pragma: no cover
    print(f"[startup] Database initialisation failed: {exc}")


# ---------------------------------------------------------------------------
# Request hooks
# ---------------------------------------------------------------------------
@app.before_request
def _before():
    g.t0 = time.perf_counter()
    csrf_protect()


@app.after_request
def _after(response):
    return apply_security_headers(response)


@app.context_processor
def inject_globals():
    user = current_user() if session.get('user_id') else None
    role = user['role'] if user else 'GUEST'
    ctx = {
        'current_user': user,
        'user_role': role,
        'is_admin': role in ADMIN_ROLES,
        'is_super_admin': role == 'SUPER_ADMIN',
        'is_investor': role == 'USER',
        'db_mode': get_db_mode(),
        'db_label': engine_label(),
        'demo_mode': Config.DEMO_MODE,
        'brokerage_rate': Config.BROKERAGE_RATE,
        'brokerage_cap': Config.BROKERAGE_CAP,
        'now': datetime.now(),
        'unread_alerts': 0,
    }
    if user and role == 'USER':
        from services.alerts_service import unread_count
        ctx['unread_alerts'] = unread_count(user['user_id'])
    return ctx


@app.template_global()
def terminal_data():
    """Ticker tape + watchlist rail shared by every investor page."""
    from services.db import execute_query
    from services.market_service import get_index, get_quotes
    user = current_user() if session.get('user_id') else None
    data = {'ticker': get_quotes(sort='mcap_desc'), 'watchlist': [], 'held': {}, 'index': get_index()}
    if user and user['role'] == 'USER':
        from services.portfolio_service import get_user_watchlist
        data['watchlist'] = get_user_watchlist(user['user_id'])
        data['held'] = {r['stock_id']: r['total_quantity'] for r in execute_query(
            "SELECT stock_id, total_quantity FROM Portfolio WHERE user_id = %s AND total_quantity > 0", (user['user_id'],))}
    return data


@app.template_global()
def index_chart(days=180, width=1200, height=320):
    """SVG geometry of the PULSE 22 index, drawn from Stock_Price_History."""
    from services.market_service import get_index_history, svg_series
    hist = get_index_history(days)
    return svg_series([h['value'] for h in hist], width, height)


@app.template_global()
def market_status():
    from services.market_sim import market_state
    return market_state()


@app.template_global()
def sql_stats():
    return {'count': getattr(g, 'sql_count', 0), 'ms': round(getattr(g, 'sql_ms', 0.0), 1),
            'total_ms': round((time.perf_counter() - g.t0) * 1000, 1) if 't0' in g else 0}


# ---------------------------------------------------------------------------
# Jinja filters (Indian number formatting: 12,34,567.89)
# ---------------------------------------------------------------------------
def _indian(n, decimals=2):
    neg = n < 0
    s = f"{abs(n):.{decimals}f}"
    whole, _, frac = s.partition('.')
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        whole = ','.join(groups + [tail])
    return ('-' if neg else '') + whole + (('.' + frac) if decimals else '')


@app.template_filter('inr')
def inr(value, decimals=2, symbol=True):
    try:
        v = float(value or 0)
    except (TypeError, ValueError):
        return value
    return ('₹' if symbol else '') + _indian(v, decimals)


@app.template_filter('num')
def num(value, decimals=2):
    try:
        return _indian(float(value or 0), decimals)
    except (TypeError, ValueError):
        return value


@app.template_filter('signed')
def signed(value, decimals=2, rupee=True):
    try:
        v = float(value or 0)
    except (TypeError, ValueError):
        return value
    sign = '+' if v > 0 else ('−' if v < 0 else '')
    return sign + ('₹' if rupee else '') + _indian(abs(v), decimals)


@app.template_filter('pct')
def pct(value, decimals=2):
    try:
        v = float(value or 0)
    except (TypeError, ValueError):
        return value
    return ('+' if v > 0 else ('−' if v < 0 else '')) + f"{abs(v):.{decimals}f}%"


@app.template_filter('tone')
def tone(value):
    try:
        v = float(value or 0)
    except (TypeError, ValueError):
        return ''
    return 'up' if v > 0 else ('down' if v < 0 else 'flat')


@app.template_filter('compact')
def compact(value):
    """Lakh / crore style compact numbers."""
    try:
        v = float(value or 0)
    except (TypeError, ValueError):
        return value
    for div, suf in ((1e7, ' Cr'), (1e5, ' L'), (1e3, ' K')):
        if abs(v) >= div:
            return f"{v / div:.2f}{suf}"
    return f"{v:.0f}"


@app.template_filter('dt')
def dt(value, fmt='%d %b %Y, %H:%M'):
    if not value:
        return '—'
    s = str(value)
    for pattern in ('%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M', '%Y-%m-%d'):
        try:
            d = datetime.strptime(s[:19] if len(s) >= 19 else s, pattern)
            if pattern == '%Y-%m-%d' and fmt == '%d %b %Y, %H:%M':
                return d.strftime('%d %b %Y')
            return d.strftime(fmt)
        except ValueError:
            continue
    return s


@app.template_filter('initials')
def initials(name):
    parts = [p for p in str(name or '?').split() if p]
    return (''.join(p[0] for p in parts[:2]) or '?').upper()


@app.template_filter('nl2br')
def nl2br(value):
    return Markup('<br>'.join(escape(value or '').split('\n')))


# ---------------------------------------------------------------------------
# Public pages & errors
# ---------------------------------------------------------------------------
@app.route('/')
def landing():
    user = current_user() if session.get('user_id') else None
    if user:
        return redirect(url_for('admin.dashboard') if user['role'] in ADMIN_ROLES else url_for('dashboard.index'))
    from services.dbms_lab import landing_stats
    from services.market_service import get_market_overview, get_quotes, svg_candles
    from services.db import execute_query
    overview = get_market_overview()
    ticker = get_quotes(sort='mcap_desc')
    featured = ticker[0] if ticker else None
    alerts = execute_query("""SELECT s.symbol, a.alert_condition, a.target_price, s.current_price
                              FROM Price_Alerts a JOIN Stocks s ON s.stock_id = a.stock_id
                              WHERE a.status = 'ACTIVE' ORDER BY a.alert_id LIMIT 3""")
    return render_template('landing.html', overview=overview, ticker=ticker, featured=featured,
                           candles=svg_candles(featured['stock_id'], 80) if featured else None,
                           alerts=alerts, stats=landing_stats())


@app.route('/diagram')
def diagram_view():
    from services.dbms_lab import diagram_context
    user = current_user() if session.get('user_id') else None
    layout = '_admin.html' if (user and user['role'] in ADMIN_ROLES) else '_investor.html'
    return render_template('diagram.html', layout_template=layout, **diagram_context())


@app.route('/health')
def health():
    return {'status': 'ok', 'engine': get_db_mode()}


def _error(code, title, message):
    if request.path.startswith('/api/') or request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return {'success': False, 'message': message}, code
    return render_template('errors.html', code=code, title=title, message=message), code


@app.errorhandler(400)
def bad_request(e):
    return _error(400, 'Bad request', getattr(e, 'description', 'The request could not be processed.'))


@app.errorhandler(403)
def forbidden(e):
    return _error(403, 'Access denied', 'You do not have permission to view this page.')


@app.errorhandler(404)
def not_found(e):
    return _error(404, 'Page not found', 'The page you are looking for does not exist or was moved.')


@app.errorhandler(405)
def method_not_allowed(e):
    return _error(405, 'Method not allowed', 'This action is not available here.')


@app.errorhandler(500)
def server_error(e):
    return _error(500, 'Something went wrong', 'An unexpected error occurred. The transaction was rolled back.')


if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    debug = os.environ.get('FLASK_DEBUG', '0') == '1'
    print(f"[StockPulse] Engine: {engine_label()} — http://localhost:{port}")
    app.run(host=os.environ.get('HOST', '127.0.0.1'), port=port, debug=debug, threaded=True)
