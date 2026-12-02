"""
StockPulse database builder.

    python database/setup_database.py            # build only if missing / outdated
    python database/setup_database.py --reset    # drop everything and rebuild
    python database/setup_database.py --engine sqlite --reset

The web app calls ensure_database() at start-up. Unlike the previous version,
it never drops existing data unless the schema is missing or outdated, or
--reset is passed explicitly.
"""
import argparse
import math
import os
import random
import re
import sqlite3
import sys
from datetime import date, datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import Config  # noqa: E402
from services import db as dbmod  # noqa: E402

SCHEMA_VERSION = '3'
DB_DIR = os.path.dirname(os.path.abspath(__file__))
HISTORY_TRADING_DAYS = 260


def _read(name):
    with open(os.path.join(DB_DIR, name), 'r', encoding='utf-8') as f:
        return f.read()


def _strip_inline_comment(line):
    """Remove a trailing '-- comment' that is outside single quotes."""
    in_quote = False
    for i, ch in enumerate(line):
        if ch == "'":
            in_quote = not in_quote
        elif not in_quote and line.startswith('-- ', i):
            return line[:i].rstrip()
    return line


def split_mysql_script(content):
    """Split a MySQL script into statements, honouring DELIMITER blocks."""
    statements, buf, delimiter = [], [], ';'
    for raw in content.splitlines():
        stripped = raw.strip()
        if not stripped or stripped.startswith('--'):
            continue
        if stripped.upper().startswith('DELIMITER'):
            delimiter = stripped.split()[1]
            continue
        line = _strip_inline_comment(raw)
        if not line.strip():
            continue
        buf.append(line)
        if line.rstrip().endswith(delimiter):
            stmt = '\n'.join(buf).rstrip()
            stmt = stmt[: len(stmt) - len(delimiter)].strip()
            if stmt:
                statements.append(stmt)
            buf = []
    tail = '\n'.join(buf).strip()
    if tail:
        statements.append(tail)
    return statements


def _sqlite_script(content):
    """Drop MySQL-only USE lines so shared files run on SQLite."""
    return '\n'.join(l for l in content.splitlines() if not l.strip().upper().startswith('USE '))


# ---------------------------------------------------------------------------
# Inspection
# ---------------------------------------------------------------------------
def current_schema_version():
    """Return the installed schema version string, or None if not installed."""
    try:
        row = dbmod.execute_query(
            "SELECT new_value FROM Audit_Log WHERE log_category = 'AUDIT' "
            "AND action = 'SETTING_CHANGE' AND table_name = 'System:schema_version' ORDER BY log_id DESC LIMIT 1",
            fetch='one')
        return row['new_value'] if row else None
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Builders
# ---------------------------------------------------------------------------
def _build_mysql():
    import pymysql
    print(f"[setup] Building MySQL database '{Config.MYSQL_DB}' on {Config.MYSQL_HOST}:{Config.MYSQL_PORT}")
    conn = pymysql.connect(host=Config.MYSQL_HOST, port=Config.MYSQL_PORT, user=Config.MYSQL_USER,
                           password=Config.MYSQL_PASSWORD, autocommit=True, charset='utf8mb4')
    cur = conn.cursor()
    cur.execute(f"CREATE DATABASE IF NOT EXISTS `{Config.MYSQL_DB}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci")
    cur.execute(f"USE `{Config.MYSQL_DB}`")

    def run_file(name):
        print(f"[setup]   {name}")
        for stmt in split_mysql_script(_read(name)):
            head = stmt.lstrip().upper()
            if head.startswith('USE ') or head.startswith('CREATE DATABASE'):
                continue
            try:
                cur.execute(stmt)
            except Exception as exc:
                raise RuntimeError(f"{name}: {exc}\n--- statement ---\n{stmt[:400]}") from exc

    run_file('schema.sql')
    run_file('sample_data.sql')
    _post_seed(conn, 'mysql')
    run_file('indexes.sql')
    run_file('views.sql')
    run_file('procedures.sql')
    run_file('triggers.sql')
    cur.close()
    conn.close()


def _build_sqlite():
    path = Config.SQLITE_PATH
    os.makedirs(os.path.dirname(path), exist_ok=True)
    print(f"[setup] Building SQLite database at {path}")
    for suffix in ('', '-wal', '-shm'):
        if os.path.exists(path + suffix):
            os.remove(path + suffix)
    conn = sqlite3.connect(path, isolation_level=None)
    conn.execute('PRAGMA journal_mode = WAL')
    conn.execute('PRAGMA foreign_keys = ON')
    for name in ('schema_sqlite.sql', 'sample_data.sql'):
        print(f"[setup]   {name}")
        conn.executescript(_sqlite_script(_read(name)))
    _post_seed(conn, 'sqlite')
    for name in ('indexes.sql', 'views.sql', 'triggers_sqlite.sql'):
        print(f"[setup]   {name}")
        conn.executescript(_sqlite_script(_read(name)))
    conn.close()


# ---------------------------------------------------------------------------
# Post-seed: generated OHLC history + opening cash ledger
# ---------------------------------------------------------------------------
def _tick(x):
    return round(round(x / 0.05) * 0.05, 2)


def _post_seed(conn, mode):
    ph = '%s' if mode == 'mysql' else '?'
    cur = conn.cursor()

    def rows(sql, params=()):
        cur.execute(sql.replace('%s', ph), params)
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()]

    if mode == 'mysql':
        cur.execute("START TRANSACTION")
    else:
        cur.execute("BEGIN")

    today = date.today()
    # 1. ~1 year of weekday candles per stock, walking backwards from yesterday's close
    print("[setup]   generating OHLC price history ...")
    stocks = rows("SELECT stock_id, symbol, current_price, previous_close, day_open, day_high, day_low, volume FROM Stocks")
    days, d = [], today - timedelta(days=1)
    while len(days) < HISTORY_TRADING_DAYS:
        if d.weekday() < 5:
            days.append(d)
        d -= timedelta(days=1)
    days.reverse()

    candles = []
    n = len(days) - 1
    for s in stocks:
        rng = random.Random(f"stockpulse-{s['symbol']}")
        vol = rng.uniform(0.009, 0.014)
        # Brownian bridge in log-space: starts at a plausible price a year ago
        # and ends exactly at yesterday's close, with realistic noise between.
        end = math.log(float(s['previous_close']))
        start = end + math.log(rng.uniform(0.80, 1.06))
        walk = [0.0]
        for _ in range(n):
            walk.append(walk[-1] + rng.gauss(0, vol))
        closes = [math.exp(start + (i / n) * (end - start) + walk[i] - (i / n) * walk[n]) for i in range(n + 1)]
        base_vol = int(s['volume'])
        prev_close = closes[0] * (1 - rng.gauss(0, vol))
        for day, close in zip(days, closes):
            open_ = prev_close * (1 + rng.gauss(0, vol / 3))
            hi = max(open_, close) * (1 + abs(rng.gauss(0, vol / 2)))
            lo = min(open_, close) * (1 - abs(rng.gauss(0, vol / 2)))
            o, c, h, l = _tick(open_), round(close, 2), _tick(hi), _tick(lo)
            h, l = max(h, o, c), min(l, o, c)
            candles.append((s['stock_id'], day.isoformat(), o, h, l, c,
                            int(base_vol * rng.uniform(0.55, 1.45))))
            prev_close = close
        # today's candle from the seeded intraday range
        o, h, l, c = (float(s['day_open']), float(s['day_high']), float(s['day_low']), float(s['current_price']))
        candles.append((s['stock_id'], today.isoformat(), o, max(h, o, c), min(l, o, c), c, int(s['volume'])))

    insert = ("INSERT INTO Stock_Price_History (stock_id, trade_date, open_price, high_price, low_price, close_price, volume) "
              "VALUES (%s, %s, %s, %s, %s, %s, %s)").replace('%s', ph)
    cur.executemany(insert, candles)

    cutoff = (today - timedelta(days=365)).isoformat()
    cur.execute(("UPDATE Stocks SET "
                 "high_52w = (SELECT MAX(h.high_price) FROM Stock_Price_History h WHERE h.stock_id = Stocks.stock_id AND h.trade_date >= %s), "
                 "low_52w  = (SELECT MIN(h.low_price)  FROM Stock_Price_History h WHERE h.stock_id = Stocks.stock_id AND h.trade_date >= %s)"
                 ).replace('%s', ph), (cutoff, cutoff))

    # 2. Cash ledger: opening balance + one entry per seeded trade, so that
    #    Users.cash_balance == SUM(ledger) holds from day one.
    print("[setup]   building opening cash ledger ...")
    users = rows("SELECT user_id, cash_balance, created_at FROM Users")
    trades = rows("SELECT t.transaction_id, t.user_id, t.transaction_type, t.quantity, t.price, t.net_amount, "
                  "t.transaction_date, t.transaction_time, s.symbol FROM Transactions t JOIN Stocks s ON s.stock_id = t.stock_id "
                  "ORDER BY t.transaction_date, t.transaction_time, t.transaction_id")
    ledger = []
    for u in users:
        mine = [t for t in trades if t['user_id'] == u['user_id']]
        opening = float(u['cash_balance']) + sum(float(t['net_amount']) * (1 if t['transaction_type'] == 'BUY' else -1)
                                                 for t in mine)
        opening = round(opening, 2)
        if opening > 0:
            ledger.append((u['user_id'], 'OPENING_BALANCE', 'CREDIT', opening, None,
                           'Account opening funds', str(u['created_at'])[:19]))
        for t in mine:
            buy = t['transaction_type'] == 'BUY'
            ts = f"{t['transaction_date']} {str(t['transaction_time'])[:8].rjust(8, '0')}"
            ledger.append((t['user_id'], 'TRADE_BUY' if buy else 'TRADE_SELL', 'DEBIT' if buy else 'CREDIT',
                           float(t['net_amount']), t['transaction_id'],
                           f"{'Bought' if buy else 'Sold'} {t['quantity']} {t['symbol']} @ {float(t['price']):.2f}", ts))
    cur.executemany(("INSERT INTO Fund_Transactions (user_id, txn_type, direction, amount, reference_id, description, created_at) "
                     "VALUES (%s, %s, %s, %s, %s, %s, %s)").replace('%s', ph), ledger)

    cur.execute(("INSERT INTO Audit_Log (log_category, action, table_name, new_value, description) "
                 "VALUES ('AUDIT', 'SETTING_CHANGE', 'System:trading_date', %s, 'Initial trading session date')").replace('%s', ph),
                (today.isoformat(),))
    conn.commit() if mode == 'mysql' else cur.execute("COMMIT")
    print(f"[setup]   {len(candles)} candles, {len(ledger)} ledger entries")


# ---------------------------------------------------------------------------
# Public entry points
# ---------------------------------------------------------------------------
def init_db(reset=False):
    mode = dbmod.get_db_mode()
    if mode == 'mysql':
        _build_mysql()
    else:
        _build_sqlite()
    print(f"[setup] Done. Engine: {mode}")


def ensure_database():
    """Build the database only if it is missing or on an old schema version."""
    version = current_schema_version()
    if version == SCHEMA_VERSION:
        return False
    if version is None:
        print("[setup] No StockPulse schema found — creating database with sample data.")
    else:
        print(f"[setup] Schema version {version} found, upgrading to v{SCHEMA_VERSION} (rebuild).")
    init_db()
    return True


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Build the StockPulse database')
    parser.add_argument('--reset', action='store_true', help='drop and rebuild even if it exists')
    parser.add_argument('--engine', choices=['auto', 'mysql', 'sqlite'], help='override DB_ENGINE')
    args = parser.parse_args()
    if args.engine:
        Config.DB_ENGINE = args.engine
        dbmod.reset_engine_cache()
    if args.reset:
        init_db(reset=True)
    elif not ensure_database():
        print(f"[setup] Database already at schema v{SCHEMA_VERSION}. Use --reset to rebuild from scratch.")
