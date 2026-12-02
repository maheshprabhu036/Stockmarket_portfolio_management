"""
Database access layer.

* Dual engine: MySQL 8 (InnoDB) when reachable, otherwise an SQLite database
  that carries the same tables, views and triggers.
* Every statement is parameterised (no string formatting of user input).
* TransactionScope gives explicit START TRANSACTION / COMMIT / ROLLBACK
  boundaries and records an SQL trace that the UI can show after a trade.
"""
import os
import re
import sqlite3
import time
from datetime import date, datetime, timedelta
from decimal import Decimal

from config import Config

try:
    import pymysql
    import pymysql.cursors
except ImportError:  # SQLite-only installs still work
    pymysql = None

_engine_mode = None


def _sqlite_path():
    os.makedirs(os.path.dirname(Config.SQLITE_PATH), exist_ok=True)
    return Config.SQLITE_PATH


# ---------------------------------------------------------------------------
# Engine detection
# ---------------------------------------------------------------------------
def get_db_mode():
    """Return 'mysql' or 'sqlite' (decided once per process)."""
    global _engine_mode
    if _engine_mode is not None:
        return _engine_mode

    forced = Config.DB_ENGINE
    if forced == 'sqlite' or pymysql is None:
        _engine_mode = 'sqlite'
        return _engine_mode

    try:
        conn = pymysql.connect(host=Config.MYSQL_HOST, port=Config.MYSQL_PORT,
                               user=Config.MYSQL_USER, password=Config.MYSQL_PASSWORD,
                               connect_timeout=2)
        conn.close()
        _engine_mode = 'mysql'
        print(f"[DB] Connected to MySQL at {Config.MYSQL_HOST}:{Config.MYSQL_PORT}")
    except Exception as exc:
        if forced == 'mysql':
            raise RuntimeError(f"DB_ENGINE=mysql but MySQL is not reachable: {exc}")
        _engine_mode = 'sqlite'
        print(f"[DB] MySQL not reachable ({exc.__class__.__name__}). Using SQLite engine at {Config.SQLITE_PATH}")
    return _engine_mode


def reset_engine_cache():
    global _engine_mode
    _engine_mode = None


def engine_label():
    return 'MySQL 8 · InnoDB' if get_db_mode() == 'mysql' else f"SQLite {sqlite3.sqlite_version}"


# ---------------------------------------------------------------------------
# Connections
# ---------------------------------------------------------------------------
def _mysql_connect(database=True, autocommit=False):
    kwargs = dict(host=Config.MYSQL_HOST, port=Config.MYSQL_PORT, user=Config.MYSQL_USER,
                  password=Config.MYSQL_PASSWORD, cursorclass=pymysql.cursors.DictCursor,
                  autocommit=autocommit, charset='utf8mb4')
    if database:
        kwargs['database'] = Config.MYSQL_DB
    return pymysql.connect(**kwargs)


def _sqlite_connect(readonly=False):
    if readonly:
        uri = 'file:' + _sqlite_path().replace('\\', '/') + '?mode=ro'
        conn = sqlite3.connect(uri, uri=True, timeout=15)
    else:
        # isolation_level=None -> we issue BEGIN/COMMIT ourselves
        conn = sqlite3.connect(_sqlite_path(), timeout=15, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA foreign_keys = ON')
    return conn


def get_connection():
    if get_db_mode() == 'mysql':
        return _mysql_connect()
    return _sqlite_connect()


sqlite3.register_adapter(Decimal, lambda d: float(d))

_FOR_UPDATE = re.compile(r'\s+FOR\s+UPDATE\b', re.IGNORECASE)


def _args(params):
    """PyMySQL %-formats the query whenever args is not None (even an empty
    tuple), which breaks literal '%' in SQL. Pass None when there are no params."""
    if get_db_mode() == 'mysql':
        return tuple(params) if params else None
    return tuple(params or ())


def adapt_sql(query):
    """Translate the small dialect differences used by the service layer."""
    if get_db_mode() == 'sqlite':
        query = _FOR_UPDATE.sub('', query)       # SQLite locks the whole DB instead
        query = query.replace('%s', '?')
    return query


def _normalize_value(v):
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, datetime):
        return v.strftime('%Y-%m-%d %H:%M:%S')
    if isinstance(v, date):
        return v.strftime('%Y-%m-%d')
    if isinstance(v, timedelta):  # MySQL TIME columns arrive as timedelta
        secs = int(v.total_seconds())
        return f"{secs // 3600:02d}:{(secs % 3600) // 60:02d}:{secs % 60:02d}"
    if isinstance(v, bytes):
        try:
            return v.decode('utf-8')
        except UnicodeDecodeError:
            return v.hex()
    return v


def _normalize_row(row):
    if row is None:
        return None
    return {k: _normalize_value(v) for k, v in dict(row).items()}


def now_str():
    return datetime.now().strftime('%Y-%m-%d %H:%M:%S')


def _count_query(elapsed):
    """Per-request query counter shown in the page footer."""
    try:
        from flask import g, has_app_context
        if has_app_context():
            g.sql_count = getattr(g, 'sql_count', 0) + 1
            g.sql_ms = getattr(g, 'sql_ms', 0.0) + elapsed
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Simple helpers
# ---------------------------------------------------------------------------
def execute_query(query, params=None, fetch='all'):
    """Run a SELECT and return list[dict] (fetch='all') or dict/None (fetch='one')."""
    conn = get_connection()
    start = time.perf_counter()
    try:
        cur = conn.cursor()
        cur.execute(adapt_sql(query), _args(params))
        if fetch == 'one':
            res = _normalize_row(cur.fetchone())
        elif fetch == 'all':
            res = [_normalize_row(r) for r in cur.fetchall()]
        else:
            res = None
        cur.close()
        if get_db_mode() == 'mysql':
            conn.commit()  # end the implicit read transaction
        return res
    finally:
        _count_query((time.perf_counter() - start) * 1000)
        conn.close()


def execute_scalar(query, params=None, default=None):
    row = execute_query(query, params, fetch='one')
    if not row:
        return default
    val = list(row.values())[0]
    return default if val is None else val


def execute_update(query, params=None):
    """Run a single INSERT/UPDATE/DELETE in its own transaction. Returns lastrowid."""
    conn = get_connection()
    start = time.perf_counter()
    try:
        cur = conn.cursor()
        cur.execute(adapt_sql(query), _args(params))
        last_id = cur.lastrowid
        cur.close()
        conn.commit()
        return last_id
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        raise
    finally:
        _count_query((time.perf_counter() - start) * 1000)
        conn.close()


def render_sql(query, params):
    """Inline parameters into SQL for display only (never executed)."""
    params = list(params or ())

    def fmt(v):
        if v is None:
            return 'NULL'
        if isinstance(v, (int, float, Decimal)):
            return str(v)
        return "'" + str(v).replace("'", "''") + "'"

    out, i = [], 0
    for part in re.split(r'(%s)', query):
        if part == '%s' and i < len(params):
            out.append(fmt(params[i]))
            i += 1
        else:
            out.append(part)
    return re.sub(r'\s+', ' ', ''.join(out)).strip()


class _Result:
    """Cursor-like object returned by TransactionScope.execute()."""

    def __init__(self, cursor):
        self._cursor = cursor

    def fetchone(self):
        return _normalize_row(self._cursor.fetchone())

    def fetchall(self):
        return [_normalize_row(r) for r in self._cursor.fetchall()]

    @property
    def rowcount(self):
        return self._cursor.rowcount


class TransactionScope:
    """
    ACID transaction boundary.

        with TransactionScope() as tx:
            tx.execute("SELECT ... FOR UPDATE", (...)).fetchone()
            tx.execute("UPDATE ...", (...))
        # COMMIT on success, ROLLBACK on any exception

    MySQL: START TRANSACTION + row locks via SELECT ... FOR UPDATE (REPEATABLE READ).
    SQLite: BEGIN IMMEDIATE takes the write lock up front, which serialises
    concurrent trades the same way.
    Set rollback_only=True to always roll back (used by the ACID demo).
    """

    def __init__(self, rollback_only=False, label=None):
        self.mode = get_db_mode()
        self.conn = None
        self.cursor = None
        self.trace = []
        self.rollback_only = rollback_only
        self.label = label
        self.outcome = None
        self._t0 = None

    def _log(self, sql, params=None, ms=0.0, rows=None, kind='stmt'):
        self.trace.append({'sql': render_sql(sql, params) if params else re.sub(r'\s+', ' ', sql).strip(),
                           'ms': round(ms, 3), 'rows': rows, 'kind': kind})

    def __enter__(self):
        self._t0 = time.perf_counter()
        self.conn = get_connection()
        self.cursor = self.conn.cursor()
        if self.mode == 'mysql':
            self.cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
            self.cursor.execute("START TRANSACTION")
            self._log('START TRANSACTION  -- isolation: REPEATABLE READ', kind='begin')
        else:
            self.cursor.execute("BEGIN IMMEDIATE")
            self._log('BEGIN IMMEDIATE TRANSACTION  -- acquires write lock', kind='begin')
        return self

    def execute(self, query, params=None):
        start = time.perf_counter()
        try:
            self.cursor.execute(adapt_sql(query), _args(params))
        except Exception as exc:
            self._log(query, params, (time.perf_counter() - start) * 1000, kind='error')
            self.trace[-1]['sql'] += f'   -- error: {exc}'
            raise
        elapsed = (time.perf_counter() - start) * 1000
        rows = self.cursor.rowcount if self.cursor.rowcount is not None and self.cursor.rowcount >= 0 else None
        self._log(query, params, elapsed, rows)
        _count_query(elapsed)
        return _Result(self.cursor)

    def lastrowid(self):
        return self.cursor.lastrowid

    def savepoint(self, name):
        self.cursor.execute(f"SAVEPOINT {name}")
        self._log(f"SAVEPOINT {name}", kind='savepoint')

    def rollback_to(self, name):
        self.cursor.execute(f"ROLLBACK TO SAVEPOINT {name}")
        self._log(f"ROLLBACK TO SAVEPOINT {name}", kind='rollback')

    def __exit__(self, exc_type, exc_val, exc_tb):
        try:
            if exc_type is not None or self.rollback_only:
                self.conn.rollback()
                reason = f"  -- {exc_type.__name__}: {exc_val}" if exc_type else '  -- diagnostic transaction, changes discarded'
                self._log('ROLLBACK' + reason, kind='rollback')
                self.outcome = 'ROLLBACK'
            else:
                self.conn.commit()
                self._log('COMMIT', kind='commit')
                self.outcome = 'COMMIT'
        finally:
            self.total_ms = round((time.perf_counter() - self._t0) * 1000, 2)
            try:
                self.cursor.close()
            finally:
                self.conn.close()
        return False


# ---------------------------------------------------------------------------
# Read-only query runner (DBMS Lab SQL console)
# ---------------------------------------------------------------------------
SENSITIVE_COLUMNS = ('password_hash', 'reset_token_hash')
_ALLOWED_START = re.compile(r'^\s*(SELECT|WITH|EXPLAIN)\b', re.IGNORECASE)
_FORBIDDEN = re.compile(
    r'\b(INSERT|UPDATE|DELETE|REPLACE\s+INTO|DROP|ALTER|CREATE|TRUNCATE|GRANT|REVOKE|ATTACH|DETACH|PRAGMA|'
    r'VACUUM|REINDEX|CALL|LOAD|HANDLER|LOCK|UNLOCK|INTO\s+OUTFILE|INTO\s+DUMPFILE|SLEEP|BENCHMARK|FOR\s+UPDATE)\b',
    re.IGNORECASE)


class QueryRejected(Exception):
    pass


def _strip_sql_comments(sql):
    sql = re.sub(r'/\*.*?\*/', ' ', sql, flags=re.DOTALL)
    sql = re.sub(r'--[^\n]*', ' ', sql)
    sql = re.sub(r'#[^\n]*', ' ', sql) if get_db_mode() == 'mysql' else sql
    return sql.strip()


def validate_readonly_sql(sql):
    clean = _strip_sql_comments(sql or '')
    if not clean:
        raise QueryRejected('Enter a SELECT query to run.')
    body = clean.rstrip(';').strip()
    if ';' in body:
        raise QueryRejected('Only one statement can be run at a time.')
    if not _ALLOWED_START.match(body):
        raise QueryRejected('Read-only console: only SELECT, WITH (CTE) and EXPLAIN queries are allowed.')
    if _FORBIDDEN.search(body):
        raise QueryRejected('Statement contains a keyword that is not allowed in the read-only console.')
    if re.search(r'password_hash|token_hash', body, re.IGNORECASE):
        raise QueryRejected('Credential columns (password_hash, reset_token_hash) are protected and cannot be queried.')
    return body


def run_readonly_query(sql, row_limit=None, timeout_ms=4000):
    """
    Execute a validated SELECT on a read-only connection.
    Returns dict(columns, rows, row_count, truncated, ms).
    Defence in depth: keyword validation + read-only connection/transaction +
    SQLite authorizer that blanks credential columns + time limit + row cap.
    """
    body = validate_readonly_sql(sql)
    row_limit = row_limit or Config.SQL_CONSOLE_ROW_LIMIT
    start = time.perf_counter()

    if get_db_mode() == 'mysql':
        conn = _mysql_connect()
        try:
            cur = conn.cursor()
            cur.execute(f"SET SESSION MAX_EXECUTION_TIME = {int(timeout_ms)}")
            cur.execute("START TRANSACTION READ ONLY")
            cur.execute(body)
            columns = [d[0] for d in (cur.description or [])]
            raw = cur.fetchmany(row_limit + 1)
            conn.rollback()
        finally:
            conn.close()
        rows = [[_normalize_value(r[c]) for c in columns] for r in raw]
    else:
        conn = _sqlite_connect(readonly=True)
        deadline = time.perf_counter() + timeout_ms / 1000.0

        def authorizer(action, arg1, arg2, dbname, source):
            if action == sqlite3.SQLITE_READ and arg2 in SENSITIVE_COLUMNS:
                return sqlite3.SQLITE_IGNORE          # column reads as NULL
            if action in (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION,
                          getattr(sqlite3, 'SQLITE_RECURSIVE', 33)):
                return sqlite3.SQLITE_OK
            return sqlite3.SQLITE_DENY

        try:
            conn.set_authorizer(authorizer)
            conn.set_progress_handler(lambda: 1 if time.perf_counter() > deadline else 0, 5000)
            cur = conn.cursor()
            try:
                cur.execute(body)
            except sqlite3.OperationalError as exc:
                if 'interrupted' in str(exc):
                    raise QueryRejected(f'Query exceeded the {timeout_ms} ms time limit.')
                raise
            columns = [d[0] for d in (cur.description or [])]
            raw = cur.fetchmany(row_limit + 1)
        finally:
            conn.close()
        rows = [[_normalize_value(v) for v in tuple(r)] for r in raw]

    # Blank any credential column that slipped through (e.g. SELECT *)
    for idx, col in enumerate(columns):
        if col.lower() in SENSITIVE_COLUMNS:
            for r in rows:
                r[idx] = '•••• protected ••••'

    truncated = len(rows) > row_limit
    rows = rows[:row_limit]
    return {'columns': columns, 'rows': rows, 'row_count': len(rows), 'truncated': truncated,
            'ms': round((time.perf_counter() - start) * 1000, 2)}
