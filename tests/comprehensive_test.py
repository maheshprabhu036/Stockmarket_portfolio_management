"""
StockPulse — comprehensive test suite.

    python tests/comprehensive_test.py        (or: python -m pytest tests/ -q)

Runs against a throw-away SQLite database in a temp folder, so your real
data is never touched. Covers authentication & web security, the trading
engine, concurrency, triggers, views, the read-only SQL console and ACID demos.
"""
import io
import os
import re
import sys
import tempfile
import threading

TMP = tempfile.mkdtemp(prefix='stockpulse_test_')
os.environ['DB_ENGINE'] = 'sqlite'
os.environ['SQLITE_PATH'] = os.path.join(TMP, 'test.db')
os.environ['MARKET_TICK_SECONDS'] = '3600'          # no random ticks during tests
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if hasattr(sys.stdout, 'buffer'):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

from database.setup_database import ensure_database, init_db  # noqa: E402

init_db()

from app import app  # noqa: E402
from services import dbms_lab  # noqa: E402
from services.admin_service import set_user_status  # noqa: E402
from services.auth_service import create_reset_token, register_user, reset_password_with_token  # noqa: E402
from services.db import QueryRejected, TransactionScope, execute_query, execute_update, run_readonly_query  # noqa: E402
from services.funds_service import deposit, withdraw  # noqa: E402
from services.market_service import update_stock_price  # noqa: E402
from services.market_sim import set_market_status  # noqa: E402
from services.report_service import _safe  # noqa: E402
from services.trade_service import brokerage, cancel_order, dec, place_order  # noqa: E402

app.config['TESTING'] = True
RESULTS = []


def record(tid, area, desc, ok, err=''):
    RESULTS.append((tid, area, desc, bool(ok), err))
    print(f"[{'PASS' if ok else 'FAIL'}] {tid:<6} {area:<14} {desc}" + (f"\n         -> {err}" if not ok and err else ''))


def test(tid, area, desc):
    def deco(fn):
        try:
            res = fn()
            record(tid, area, desc, res is not False)
        except AssertionError as exc:
            record(tid, area, desc, False, str(exc) or 'assertion failed')
        except Exception as exc:
            record(tid, area, desc, False, f'{exc.__class__.__name__}: {exc}')
        return fn
    return deco


def cash(uid):
    return execute_query("SELECT cash_balance FROM Users WHERE user_id = %s", (uid,), fetch='one')['cash_balance']


def held(uid, sid):
    row = execute_query("SELECT total_quantity FROM Portfolio WHERE user_id = %s AND stock_id = %s", (uid, sid), fetch='one')
    return row['total_quantity'] if row else 0


def web(email=None, password=None, portal='/login'):
    c = app.test_client()
    r = c.get(portal)
    token = re.search(r'name="csrf-token" content="([^"]+)"', r.text).group(1)
    resp = None
    if email:
        resp = c.post(portal, data={'email': email, 'password': password, 'csrf_token': token})
        # login regenerates the session (anti-fixation) -> pick up the fresh CSRF token
        page = c.get('/market')
        m = re.search(r'name="csrf-token" content="([^"]+)"', page.text)
        token = m.group(1) if m else token
    return c, token, resp


INVESTOR = 3   # Aravind Sharma
print('=' * 78)
print(' STOCKPULSE COMPREHENSIVE TEST SUITE  ·  temp DB:', os.environ['SQLITE_PATH'])
print('=' * 78)


# ---------------------------------------------------------------------------
# 1. Authentication & web security
# ---------------------------------------------------------------------------
@test('AUTH01', 'Auth', 'Registration hashes password, trigger assigns USER role, ledger gets welcome funds')
def _():
    res = register_user('Test Investor', 'tester@stockpulse.dev', '9876500000', 'Secure123')
    assert res['success'], res['message']
    uid = res['user_id']
    u = execute_query("SELECT password_hash, cash_balance FROM Users WHERE user_id = %s", (uid,), fetch='one')
    assert u['password_hash'].startswith('scrypt:'), 'password not hashed with scrypt'
    role = execute_query("SELECT role FROM Users WHERE user_id = %s", (uid,), fetch='one')
    assert role['role'] == 'USER'
    recon = execute_query("SELECT status FROM vw_cash_reconciliation WHERE user_id = %s", (uid,), fetch='one')
    assert recon['status'] == 'BALANCED'


@test('AUTH02', 'Auth', 'Duplicate email and weak passwords are rejected')
def _():
    assert not register_user('Dup', 'tester@stockpulse.dev', '9876500001', 'Secure123')['success']
    assert not register_user('Weak', 'weak@stockpulse.dev', '9876500002', 'short')['success']
    assert not register_user('NoDigit', 'nodigit@stockpulse.dev', '9876500003', 'onlyletters')['success']


@test('AUTH03', 'Auth', 'Valid login succeeds; wrong password gives a generic error')
def _():
    _, _, r = web('aravind@gmail.com', 'Password@123')
    assert r.status_code == 302 and r.headers['Location'].endswith('/dashboard')
    _, _, r = web('aravind@gmail.com', 'nope')
    assert r.status_code == 200 and 'Invalid email or password' in r.text


@test('AUTH04', 'Security', 'Account locks after 5 failed attempts (even the right password is refused)')
def _():
    for _ in range(5):
        web('rahul.verma@gmail.com', 'wrong-password')
    _, _, r = web('rahul.verma@gmail.com', 'Password@123')
    assert 'locked' in r.text.lower(), 'account was not locked'
    n = execute_query("SELECT COUNT(*) AS n FROM vw_login_history WHERE email_attempted = 'rahul.verma@gmail.com' AND status = 'LOCKED'", fetch='one')['n']
    assert n >= 1
    execute_update("UPDATE Users SET locked_until = NULL, failed_login_attempts = 0 WHERE email = 'rahul.verma@gmail.com'")


@test('AUTH05', 'Security', 'Suspended accounts cannot sign in')
def _():
    _, _, r = web('neha.gupta@gmail.com', 'Password@123')
    assert r.status_code == 200 and 'suspended' in r.text.lower()


@test('AUTH06', 'RBAC', 'Admins are refused on the investor portal and investors on the admin portal')
def _():
    _, _, r = web('admin@stockpulse.com', 'Admin@123', '/login')
    assert r.status_code == 200 and 'Admin Console' in r.text
    _, _, r = web('aravind@gmail.com', 'Password@123', '/admin/login')
    assert r.status_code == 200 and 'restricted to administrators' in r.text
    _, _, r = web('admin@stockpulse.com', 'Admin@123', '/admin/login')
    assert r.status_code == 302 and r.headers['Location'].endswith('/admin/dashboard')


@test('AUTH07', 'Security', 'CSRF: state-changing POST without a token is rejected (400)')
def _():
    c, token, _ = web('aravind@gmail.com', 'Password@123')
    r = c.post('/funds/deposit', data={'amount': '100'})
    assert r.status_code == 400, r.status_code
    r = c.post('/funds/deposit', data={'amount': '100', 'csrf_token': 'forged'})
    assert r.status_code == 400
    r = c.post('/funds/deposit', data={'amount': '100', 'csrf_token': token})
    assert r.status_code == 302, f'valid token refused: {r.status_code}'


@test('AUTH08', 'Security', 'Open redirect blocked: ?next=https://evil.example is ignored')
def _():
    c = app.test_client()
    r = c.get('/login')
    token = re.search(r'name="csrf-token" content="([^"]+)"', r.text).group(1)
    r = c.post('/login', data={'email': 'aravind@gmail.com', 'password': 'Password@123', 'csrf_token': token,
                               'next': 'https://evil.example/phish'})
    assert r.status_code == 302 and 'evil' not in r.headers['Location'], r.headers['Location']


@test('AUTH09', 'Security', 'Password reset needs email + phone, token is single-use and stored only as SHA-256')
def _():
    assert create_reset_token('aravind@gmail.com', '0000000000') is None, 'reset issued with wrong phone'
    token = create_reset_token('aravind@gmail.com', '9876543210')
    assert token
    stored = execute_query("SELECT reset_token_hash FROM Users WHERE email = 'aravind@gmail.com'", fetch='one')['reset_token_hash']
    assert token not in stored and len(stored) == 64
    assert reset_password_with_token(token, 'NewPass123', 'NewPass123')['success']
    assert not reset_password_with_token(token, 'Again12345', 'Again12345')['success'], 'token reusable'
    _, _, r = web('aravind@gmail.com', 'NewPass123')
    assert r.status_code == 302
    token = create_reset_token('aravind@gmail.com', '9876543210')
    reset_password_with_token(token, 'Password@123', 'Password@123')


@test('AUTH10', 'RBAC', 'Investor gets 403 on admin pages; logout requires POST')
def _():
    c, token, _ = web('aravind@gmail.com', 'Password@123')
    assert c.get('/admin/dashboard').status_code == 403
    assert c.get('/admin/dbms/sql').status_code == 403
    assert c.get('/logout').status_code == 405


@test('AUTH11', 'RBAC', 'Admin cannot suspend a super admin, another admin, or themselves')
def _():
    admin = {'user_id': 2, 'role': 'ADMIN'}
    assert not set_user_status(admin, 1, 'SUSPENDED')['success']
    assert not set_user_status(admin, 2, 'SUSPENDED')['success']
    supera = {'user_id': 1, 'role': 'SUPER_ADMIN'}
    assert not set_user_status(supera, 1, 'SUSPENDED')['success']
    assert set_user_status(admin, 11, 'SUSPENDED')['success']
    assert set_user_status(admin, 11, 'ACTIVE')['success']


@test('AUTH12', 'Security', 'Security headers (CSP, X-Frame-Options, nosniff) are sent')
def _():
    r = app.test_client().get('/')
    for h in ('Content-Security-Policy', 'X-Frame-Options', 'X-Content-Type-Options', 'Referrer-Policy'):
        assert h in r.headers, h


# ---------------------------------------------------------------------------
# 2. Trading engine
# ---------------------------------------------------------------------------
@test('TRADE01', 'Trading', 'Market BUY: cash -= gross + brokerage, weighted average cost, ledger + trade rows')
def _():
    before_cash, before_qty = cash(INVESTOR), held(INVESTOR, 1)
    avg_before = execute_query("SELECT average_buy_price FROM Portfolio WHERE user_id = 3 AND stock_id = 1", fetch='one')['average_buy_price']
    res = place_order(INVESTOR, 1, 'BUY', 4)
    assert res['success'] and res['status'] == 'EXECUTED', res['message']
    price = res['fill']['price']
    gross = dec(price) * 4
    assert abs(before_cash - cash(INVESTOR) - float(gross + brokerage(gross))) < 0.01
    assert held(INVESTOR, 1) == before_qty + 4
    avg_after = execute_query("SELECT average_buy_price FROM Portfolio WHERE user_id = 3 AND stock_id = 1", fetch='one')['average_buy_price']
    expected = round((before_qty * avg_before + 4 * price) / (before_qty + 4), 2)
    assert abs(avg_after - expected) < 0.011, (avg_after, expected)
    tx = execute_query("SELECT * FROM Transactions WHERE order_id = %s", (res['order_id'],), fetch='one')
    assert tx and tx['charges'] > 0
    assert [t['kind'] for t in res['trace']][0] == 'begin' and res['outcome'] == 'COMMIT'


@test('TRADE02', 'Trading', 'Oversell is rejected via SAVEPOINT rollback; REJECTED order is still recorded')
def _():
    before = cash(INVESTOR)
    res = place_order(INVESTOR, 1, 'SELL', 10_000)
    assert not res['success'] and res['status'] == 'REJECTED'
    assert cash(INVESTOR) == before
    o = execute_query("SELECT status FROM Orders WHERE order_id = %s", (res['order_id'],), fetch='one')
    assert o['status'] == 'REJECTED'
    assert any(t['kind'] == 'rollback' and 'SAVEPOINT' in t['sql'] for t in res['trace'])


@test('TRADE03', 'Trading', 'Insufficient funds rejected; invalid quantities refused before touching the DB')
def _():
    assert place_order(INVESTOR, 12, 'BUY', 5000)['status'] == 'REJECTED'
    assert not place_order(INVESTOR, 1, 'BUY', 0)['success']
    assert not place_order(INVESTOR, 1, 'BUY', -3)['success']
    assert not place_order(INVESTOR, 1, 'BUY', 'abc')['success']


@test('TRADE04', 'Trading', 'Limit BUY rests as PENDING, then the matching engine fills it when price drops')
def _():
    ltp = execute_query("SELECT current_price, previous_close FROM Stocks WHERE stock_id = 8", fetch='one')
    limit = round(ltp['previous_close'] * 0.97, 1)
    res = place_order(INVESTOR, 8, 'BUY', 10, 'LIMIT', limit)
    assert res['status'] == 'PENDING', res['message']
    msg = update_stock_price(8, round(limit - 1, 2), acting_user_id=2)
    assert msg['success'], msg['message']
    o = execute_query("SELECT status, executed_price FROM Orders WHERE order_id = %s", (res['order_id'],), fetch='one')
    assert o['status'] == 'EXECUTED' and o['executed_price'] <= limit


@test('TRADE05', 'Trading', 'Limit SELL cannot commit more shares than held minus open sell orders')
def _():
    qty = held(INVESTOR, 4)
    hi = round(execute_query("SELECT previous_close FROM Stocks WHERE stock_id = 4", fetch='one')['previous_close'] * 1.15, 1)
    first = place_order(INVESTOR, 4, 'SELL', qty, 'LIMIT', hi)
    assert first['status'] == 'PENDING', first['message']
    second = place_order(INVESTOR, 4, 'SELL', 1, 'LIMIT', hi)
    assert second['status'] == 'REJECTED', second['message']
    assert cancel_order(INVESTOR, first['order_id'])['success']


@test('TRADE06', 'Trading', 'Cancel works once, only for the owner; terminal states are final')
def _():
    lo = round(execute_query("SELECT previous_close FROM Stocks WHERE stock_id = 2", fetch='one')['previous_close'] * 0.85, 1)
    o = place_order(INVESTOR, 2, 'BUY', 1, 'LIMIT', lo)
    assert not cancel_order(4, o['order_id'])['success'], 'another user cancelled the order'
    assert cancel_order(INVESTOR, o['order_id'])['success']
    assert not cancel_order(INVESTOR, o['order_id'])['success']


@test('TRADE07', 'Trading', 'Market closed: market orders refused, limit orders queue as after-market orders')
def _():
    set_market_status('CLOSED', 2)
    try:
        assert not place_order(INVESTOR, 5, 'BUY', 1)['success']
        ltp = execute_query("SELECT current_price FROM Stocks WHERE stock_id = 5", fetch='one')['current_price']
        amo = place_order(INVESTOR, 5, 'BUY', 1, 'LIMIT', ltp)
        assert amo['status'] == 'PENDING' and 'after-market' in execute_query(
            "SELECT status_reason FROM Orders WHERE order_id = %s", (amo['order_id'],), fetch='one')['status_reason'].lower()
    finally:
        set_market_status('OPEN', 2)
    assert execute_query("SELECT status FROM Orders WHERE order_id = %s", (amo['order_id'],), fetch='one')['status'] == 'EXECUTED'


@test('TRADE08', 'Funds', 'Deposit credits wallet + ledger; withdrawal above free cash is refused')
def _():
    before = cash(INVESTOR)
    assert deposit(INVESTOR, 2500)['success']
    assert abs(cash(INVESTOR) - before - 2500) < 0.001
    assert not withdraw(INVESTOR, 10 ** 9)['success']
    assert not deposit(INVESTOR, -50)['success']
    assert withdraw(INVESTOR, 500)['success']


@test('TRADE09', 'Trading', 'Selling the whole position deletes the holding and stores realised P&L')
def _():
    q = held(4, 8)
    res = place_order(4, 8, 'SELL', q)
    assert res['status'] == 'EXECUTED', res['message']
    assert held(4, 8) == 0
    assert res['fill']['realized_pnl'] is not None


@test('CONC01', 'Concurrency', 'Two simultaneous buys that each need most of the cash: exactly one succeeds')
def _():
    uid = register_user('Race Tester', 'race@stockpulse.dev', '9876511111', 'Secure123', initial_cash=20000)['user_id']
    price = execute_query("SELECT current_price FROM Stocks WHERE stock_id = 3", fetch='one')['current_price']
    qty = int(15000 // price)
    results = []
    threads = [threading.Thread(target=lambda: results.append(place_order(uid, 3, 'BUY', qty))) for _ in range(2)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    statuses = sorted(r['status'] for r in results)
    assert statuses == ['EXECUTED', 'REJECTED'], statuses
    assert cash(uid) >= 0


# ---------------------------------------------------------------------------
# 3. DBMS features
# ---------------------------------------------------------------------------
@test('DB01', 'Integrity', 'All integrity checks pass after the trading above (ledger & holdings reconcile)')
def _():
    failed = [c['name'] for c in dbms_lab.run_integrity_checks() if not c['passed']]
    assert not failed, failed


@test('DB02', 'Triggers', 'Trade book, cash ledger and audit trail are immutable')
def _():
    for sql in ("DELETE FROM Transactions WHERE transaction_id = 1", "UPDATE Transactions SET price = 1 WHERE transaction_id = 1",
                "DELETE FROM Fund_Transactions WHERE fund_txn_id = 1", "UPDATE Audit_Log SET description = 'x' WHERE log_id = 1",
                "DELETE FROM Audit_Log WHERE log_id = 1"):
        try:
            execute_update(sql)
            raise AssertionError(f'not blocked: {sql}')
        except AssertionError:
            raise
        except Exception:
            pass


@test('DB03', 'Triggers', 'Order state machine, negative cash and negative holdings are blocked')
def _():
    for sql in ("UPDATE Orders SET status = 'PENDING' WHERE order_id = 1",
                "UPDATE Users SET cash_balance = -1 WHERE user_id = 3",
                "UPDATE Portfolio SET total_quantity = -5 WHERE portfolio_id = 1"):
        try:
            execute_update(sql)
            raise AssertionError(f'not blocked: {sql}')
        except AssertionError:
            raise
        except Exception:
            pass


@test('DB04', 'Triggers', 'Price update fires alert trigger and upserts today\'s OHLC candle')
def _():
    execute_update("INSERT INTO Price_Alerts (user_id, stock_id, alert_condition, target_price, status, created_at) "
                   "VALUES (3, 6, 'ABOVE', 700, 'ACTIVE', '2026-01-01 00:00:00')")
    prev = execute_query("SELECT previous_close FROM Stocks WHERE stock_id = 6", fetch='one')['previous_close']
    assert update_stock_price(6, round(prev * 1.1, 2), 2)['success']
    a = execute_query("SELECT status, triggered_price FROM Price_Alerts WHERE stock_id = 6 AND target_price = 700", fetch='one')
    assert a['status'] == 'TRIGGERED'
    candle = execute_query("SELECT close_price, high_price FROM Stock_Price_History WHERE stock_id = 6 ORDER BY trade_date DESC LIMIT 1", fetch='one')
    assert abs(candle['close_price'] - round(prev * 1.1, 2)) < 0.01 and candle['high_price'] >= candle['close_price']


@test('DB05', 'Views', 'All 15 views exist and the leaderboard ranks with RANK()/DENSE_RANK()')
def _():
    views = {r['name'] for r in execute_query("SELECT name FROM sqlite_master WHERE type = 'view'")}
    assert len(views) == 15, views
    lb = execute_query("SELECT return_rank, net_worth_rank FROM vw_leaderboard ORDER BY return_rank")
    assert lb and lb[0]['return_rank'] == 1


@test('DB06', 'SQL console', 'Read-only console blocks writes, multi-statements and credential columns')
def _():
    for bad in ("DELETE FROM Users", "UPDATE Users SET cash_balance = 0", "SELECT 1; DROP TABLE Users",
                "WITH x AS (SELECT 1) DELETE FROM Users", "SELECT password_hash FROM Users", "PRAGMA writable_schema = 1"):
        try:
            run_readonly_query(bad)
            raise AssertionError(f'allowed: {bad}')
        except QueryRejected:
            pass
    res = run_readonly_query("SELECT * FROM Users LIMIT 2")
    idx = res['columns'].index('password_hash')
    assert all(r[idx] in (None, '•••• protected ••••') for r in res['rows'])


@test('DB07', 'SQL console', 'Every concept query in the gallery runs, and EXPLAIN shows index use')
def _():
    for q in dbms_lab.QUERIES:
        dbms_lab.run_gallery_query(q['id'])
    plan = str(dbms_lab.run_gallery_query('index_usage', with_explain=True)['rows'])
    assert 'idx_tx_user_date' in plan, plan


@test('DB08', 'ACID', 'All ACID demos demonstrate their property and leave balances unchanged')
def _():
    before = cash(INVESTOR)
    for key, fn in dbms_lab.DEMOS.items():
        out = fn()
        assert out['passed'], key
    assert cash(INVESTOR) == before


@test('DB09', 'Setup', 'Restarting the app does NOT wipe data (old bug: every start dropped all tables)')
def _():
    n = execute_query("SELECT COUNT(*) AS n FROM Transactions", fetch='one')['n']
    rebuilt = ensure_database()
    assert rebuilt is False and execute_query("SELECT COUNT(*) AS n FROM Transactions", fetch='one')['n'] == n


@test('DB10', 'Security', 'CSV export neutralises spreadsheet formula injection')
def _():
    assert _safe('=HYPERLINK("http://x")').startswith("'")
    assert _safe('+cmd') == "'+cmd" and _safe('RELIANCE') == 'RELIANCE' and _safe(42) == 42


@test('WEB01', 'Web', 'Order placed over HTTP (AJAX) returns JSON with an SQL trace')
def _():
    c, token, _ = web('priya.nair@outlook.com', 'Password@123')
    r = c.post('/trade/order', data={'stock_id': '8', 'side': 'BUY', 'quantity': '1', 'order_type': 'MARKET', 'csrf_token': token},
               headers={'X-Requested-With': 'XMLHttpRequest'})
    d = r.get_json()
    assert r.status_code == 200 and d['status'] == 'EXECUTED' and len(d['trace']) >= 8, d


@test('WEB02', 'Web', 'Every investor and admin page renders (no 500s)')
def _():
    c, _, _ = web('aravind@gmail.com', 'Password@123')
    for p in ('/dashboard', '/market', '/market/stock/1', '/diagram', '/orders', '/orders?tab=HISTORY', '/portfolio', '/funds', '/watchlist',
              '/alerts', '/transactions', '/reports', '/reports?type=profit_loss', '/reports/printable', '/leaderboard', '/profile'):
        assert c.get(p).status_code == 200, p
    a, _, _ = web('superadmin@stockpulse.com', 'Admin@123', '/admin/login')
    for p in ('/admin/dashboard', '/admin/users', '/admin/users/3', '/admin/stocks', '/admin/market', '/admin/orders',
              '/admin/transactions', '/admin/audit-logs', '/admin/security', '/admin/admins', '/admin/dbms/', '/admin/dbms/diagram',
              '/admin/dbms/schema', '/admin/dbms/objects', '/admin/dbms/sql', '/admin/dbms/integrity', '/admin/dbms/acid'):
        assert a.get(p).status_code == 200, p


# ---------------------------------------------------------------------------
passed = sum(1 for r in RESULTS if r[3])
print('=' * 78)
print(f' RESULT: {passed}/{len(RESULTS)} tests passed')
print('=' * 78)


def test_suite_passes():   # pytest entry point
    assert passed == len(RESULTS), [r[0] for r in RESULTS if not r[3]]


if __name__ == '__main__':
    sys.exit(0 if passed == len(RESULTS) else 1)
