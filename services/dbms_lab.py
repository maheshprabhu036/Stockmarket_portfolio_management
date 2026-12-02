"""
DBMS Lab: live introspection and demonstrations for presentations/viva.

* Schema explorer (columns, keys, FKs, indexes, CHECKs, DDL, row counts)
* ER diagram generated from the live foreign-key metadata (Mermaid)
* Database objects: views, triggers, stored routines
* Gallery of concept queries that run live (read-only) with EXPLAIN plans
* Integrity checks (reconciliation, orphans, FK check)
* ACID demonstrations that always roll back
"""
import os
import re
import sqlite3
import time

from config import Config
from services.db import (TransactionScope, _mysql_connect, _sqlite_connect, execute_query, get_db_mode,
                         run_readonly_query)

DB_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'database')


def _q(name):
    return '"' + name.replace('"', '') + '"'


# ---------------------------------------------------------------------------
# Schema introspection
# ---------------------------------------------------------------------------
def get_schema():
    return _schema_mysql() if get_db_mode() == 'mysql' else _schema_sqlite()


def _schema_sqlite():
    tables = []
    for t in execute_query("SELECT name, sql FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY rowid"):
        name = t['name']
        cols = execute_query(f"PRAGMA table_info({_q(name)})")
        fks = execute_query(f"PRAGMA foreign_key_list({_q(name)})")
        idx = []
        for i in execute_query(f"PRAGMA index_list({_q(name)})"):
            icols = [c['name'] for c in execute_query(f"PRAGMA index_info({_q(i['name'])})")]
            idx.append({'name': i['name'], 'unique': bool(i['unique']), 'columns': icols,
                        'origin': {'pk': 'PRIMARY KEY', 'u': 'UNIQUE constraint', 'c': 'CREATE INDEX'}.get(i['origin'], i['origin'])})
        fk_cols = {f['from'] for f in fks}
        unique_cols = {i['columns'][0] for i in idx if i['unique'] and len(i['columns']) == 1}
        checks = re.findall(r'CONSTRAINT\s+(\w+)\s+CHECK\s*\((.*?)\)\s*(?:,|\n\))', t['sql'] or '', re.DOTALL)
        tables.append({
            'name': name,
            'rows': execute_query(f"SELECT COUNT(*) AS n FROM {_q(name)}", fetch='one')['n'],
            'columns': [{'name': c['name'], 'type': c['type'] or 'ANY', 'nullable': not c['notnull'] and not c['pk'],
                         'default': c['dflt_value'], 'pk': bool(c['pk']), 'fk': c['name'] in fk_cols,
                         'unique': c['name'] in unique_cols} for c in cols],
            'foreign_keys': [{'column': f['from'], 'ref_table': f['table'], 'ref_column': f['to'],
                              'on_delete': f['on_delete'], 'on_update': f['on_update']} for f in fks],
            'indexes': idx,
            'checks': [{'name': n, 'clause': re.sub(r'\s+', ' ', c).strip()} for n, c in checks],
            'ddl': t['sql'],
        })
    return tables


def _schema_mysql():
    db = Config.MYSQL_DB
    tables = []
    for t in execute_query("""SELECT TABLE_NAME AS name FROM information_schema.TABLES
                              WHERE TABLE_SCHEMA = %s AND TABLE_TYPE = 'BASE TABLE' ORDER BY CREATE_TIME, TABLE_NAME""", (db,)):
        name = t['name']
        cols = execute_query("""SELECT COLUMN_NAME AS name, COLUMN_TYPE AS type, IS_NULLABLE AS nullable,
                                       COLUMN_DEFAULT AS dflt, COLUMN_KEY AS ckey, EXTRA AS extra
                                FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s
                                ORDER BY ORDINAL_POSITION""", (db, name))
        fks = execute_query("""SELECT k.COLUMN_NAME AS col, k.REFERENCED_TABLE_NAME AS ref_table,
                                      k.REFERENCED_COLUMN_NAME AS ref_col, r.DELETE_RULE AS on_delete, r.UPDATE_RULE AS on_update
                               FROM information_schema.KEY_COLUMN_USAGE k
                               JOIN information_schema.REFERENTIAL_CONSTRAINTS r
                                 ON r.CONSTRAINT_SCHEMA = k.CONSTRAINT_SCHEMA AND r.CONSTRAINT_NAME = k.CONSTRAINT_NAME
                               WHERE k.TABLE_SCHEMA = %s AND k.TABLE_NAME = %s AND k.REFERENCED_TABLE_NAME IS NOT NULL""",
                            (db, name))
        stats = execute_query("""SELECT INDEX_NAME AS name, NON_UNIQUE AS non_unique, COLUMN_NAME AS col
                                 FROM information_schema.STATISTICS WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s
                                 ORDER BY INDEX_NAME, SEQ_IN_INDEX""", (db, name))
        idx = {}
        for s in stats:
            entry = idx.setdefault(s['name'], {'name': s['name'], 'unique': not int(s['non_unique']), 'columns': [],
                                               'origin': 'PRIMARY KEY' if s['name'] == 'PRIMARY' else 'INDEX'})
            entry['columns'].append(s['col'])
        checks = execute_query("""SELECT cc.CONSTRAINT_NAME AS name, cc.CHECK_CLAUSE AS clause
                                  FROM information_schema.CHECK_CONSTRAINTS cc
                                  JOIN information_schema.TABLE_CONSTRAINTS tc
                                    ON tc.CONSTRAINT_SCHEMA = cc.CONSTRAINT_SCHEMA AND tc.CONSTRAINT_NAME = cc.CONSTRAINT_NAME
                                  WHERE tc.TABLE_SCHEMA = %s AND tc.TABLE_NAME = %s""", (db, name))
        conn = _mysql_connect()
        try:
            cur = conn.cursor()
            cur.execute(f"SHOW CREATE TABLE `{name}`")
            ddl = list(cur.fetchone().values())[1]
        finally:
            conn.close()
        fk_cols = {f['col'] for f in fks}
        tables.append({
            'name': name,
            'rows': execute_query(f"SELECT COUNT(*) AS n FROM `{name}`", fetch='one')['n'],
            'columns': [{'name': c['name'], 'type': c['type'], 'nullable': c['nullable'] == 'YES', 'default': c['dflt'],
                         'pk': c['ckey'] == 'PRI', 'fk': c['name'] in fk_cols, 'unique': c['ckey'] == 'UNI',
                         'extra': c['extra']} for c in cols],
            'foreign_keys': [{'column': f['col'], 'ref_table': f['ref_table'], 'ref_column': f['ref_col'],
                              'on_delete': f['on_delete'], 'on_update': f['on_update']} for f in fks],
            'indexes': list(idx.values()),
            'checks': [{'name': c['name'], 'clause': c['clause']} for c in checks],
            'ddl': ddl,
        })
    return tables


def er_diagram(schema, keys_only=False):
    """Mermaid erDiagram built from the live FK metadata."""
    lines = ['erDiagram']
    names = {t['name'] for t in schema}
    for t in schema:
        unique_fk = {i['columns'][0] for i in t['indexes'] if i['unique'] and len(i['columns']) == 1}
        for fk in t['foreign_keys']:
            if fk['ref_table'] not in names:
                continue
            card = '||--o|' if fk['column'] in unique_fk else '||--o{'
            lines.append(f"    {fk['ref_table']} {card} {t['name']} : \"{fk['column']}\"")
    for t in schema:
        lines.append(f"    {t['name']} {{")
        for c in t['columns']:
            if keys_only and not (c['pk'] or c['fk'] or c['unique']):
                continue
            ctype = re.sub(r'[^a-z0-9]', '', (c['type'] or 'any').split('(')[0].lower()) or 'any'
            keys = ','.join(k for k, flag in (('PK', c['pk']), ('FK', c['fk']), ('UK', c['unique'] and not c['pk'])) if flag)
            lines.append(f"        {ctype} {c['name']}{(' ' + keys) if keys else ''}")
        lines.append('    }')
    return '\n'.join(lines)


# ---------------------------------------------------------------------------
# Views, triggers, routines
# ---------------------------------------------------------------------------
def get_db_objects():
    if get_db_mode() == 'mysql':
        db = Config.MYSQL_DB
        views = execute_query("SELECT TABLE_NAME AS name, VIEW_DEFINITION AS definition FROM information_schema.VIEWS "
                              "WHERE TABLE_SCHEMA = %s ORDER BY TABLE_NAME", (db,))
        triggers = execute_query("""SELECT TRIGGER_NAME AS name, EVENT_OBJECT_TABLE AS table_name, ACTION_TIMING AS timing,
                                           EVENT_MANIPULATION AS event, ACTION_STATEMENT AS definition
                                    FROM information_schema.TRIGGERS WHERE TRIGGER_SCHEMA = %s
                                    ORDER BY EVENT_OBJECT_TABLE, TRIGGER_NAME""", (db,))
        routines = execute_query("""SELECT ROUTINE_NAME AS name, ROUTINE_TYPE AS type, DTD_IDENTIFIER AS returns_type,
                                           ROUTINE_DEFINITION AS definition
                                    FROM information_schema.ROUTINES WHERE ROUTINE_SCHEMA = %s
                                    ORDER BY ROUTINE_TYPE, ROUTINE_NAME""", (db,))
        installed = True
    else:
        views = execute_query("SELECT name, sql AS definition FROM sqlite_master WHERE type = 'view' ORDER BY name")
        triggers = []
        for t in execute_query("SELECT name, tbl_name AS table_name, sql AS definition FROM sqlite_master "
                               "WHERE type = 'trigger' ORDER BY tbl_name, name"):
            m = re.search(r'\b(BEFORE|AFTER|INSTEAD\s+OF)\s+(INSERT|UPDATE|DELETE)', t['definition'] or '', re.IGNORECASE)
            t['timing'], t['event'] = (m.group(1).upper(), m.group(2).upper()) if m else ('', '')
            triggers.append(t)
        routines = _routines_from_file()
        installed = False
    return {'views': views, 'triggers': triggers, 'routines': routines, 'routines_installed': installed}


def _routines_from_file():
    """SQLite has no stored procedures: show the MySQL source from procedures.sql."""
    try:
        with open(os.path.join(DB_DIR, 'procedures.sql'), encoding='utf-8') as f:
            src = f.read()
    except OSError:
        return []
    out = []
    for m in re.finditer(r'CREATE\s+(PROCEDURE|FUNCTION)\s+(\w+)(.*?)END\$\$', src, re.DOTALL | re.IGNORECASE):
        out.append({'name': m.group(2), 'type': m.group(1).upper(), 'returns_type': None,
                    'definition': f"CREATE {m.group(1).upper()} {m.group(2)}{m.group(3)}END"})
    return out


def get_db_stats(schema=None):
    schema = schema or get_schema()
    objs = get_db_objects()
    if get_db_mode() == 'mysql':
        size = execute_query("""SELECT COALESCE(SUM(DATA_LENGTH + INDEX_LENGTH), 0) AS b FROM information_schema.TABLES
                                WHERE TABLE_SCHEMA = %s""", (Config.MYSQL_DB,), fetch='one')['b']
        version = execute_query("SELECT VERSION() AS v", fetch='one')['v']
    else:
        size = sum(os.path.getsize(Config.SQLITE_PATH + s) for s in ('', '-wal') if os.path.exists(Config.SQLITE_PATH + s))
        version = sqlite3.sqlite_version
    return {
        'engine': 'MySQL' if get_db_mode() == 'mysql' else 'SQLite', 'version': version,
        'tables': len(schema), 'rows': sum(t['rows'] for t in schema),
        'columns': sum(len(t['columns']) for t in schema),
        'foreign_keys': sum(len(t['foreign_keys']) for t in schema),
        'indexes': sum(len(t['indexes']) for t in schema),
        'checks': sum(len(t['checks']) for t in schema),
        'views': len(objs['views']), 'triggers': len(objs['triggers']), 'routines': len(objs['routines']),
        'size_kb': round(size / 1024, 1),
    }


def landing_stats():
    """Cheap catalog counts for the public home page (no per-table introspection)."""
    if get_db_mode() == 'mysql':
        db = Config.MYSQL_DB
        count = lambda sql: execute_query(sql, (db,), fetch='one')['n']
        tables = count("SELECT COUNT(*) AS n FROM information_schema.TABLES WHERE TABLE_SCHEMA = %s AND TABLE_TYPE = 'BASE TABLE'")
        views = count("SELECT COUNT(*) AS n FROM information_schema.VIEWS WHERE TABLE_SCHEMA = %s")
        triggers = count("SELECT COUNT(*) AS n FROM information_schema.TRIGGERS WHERE TRIGGER_SCHEMA = %s")
        indexes = count("SELECT COUNT(DISTINCT TABLE_NAME, INDEX_NAME) AS n FROM information_schema.STATISTICS WHERE TABLE_SCHEMA = %s")
        routines = count("SELECT COUNT(*) AS n FROM information_schema.ROUTINES WHERE ROUTINE_SCHEMA = %s")
    else:
        kinds = {r['type']: r['n'] for r in execute_query(
            "SELECT type, COUNT(*) AS n FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' GROUP BY type")}
        tables, views, triggers, indexes = (kinds.get('table', 0), kinds.get('view', 0),
                                            kinds.get('trigger', 0), kinds.get('index', 0))
        routines = len(_routines_from_file())
    recon = execute_query("""SELECT COUNT(*) AS accounts, SUM(CASE WHEN status = 'BALANCED' THEN 1 ELSE 0 END) AS balanced
                             FROM vw_cash_reconciliation""", fetch='one')
    ledger = execute_query("SELECT COUNT(*) AS n FROM Fund_Transactions", fetch='one')['n']
    trades = execute_query("SELECT COUNT(*) AS n FROM Transactions", fetch='one')['n']
    return {'tables': tables, 'views': views, 'triggers': triggers, 'indexes': indexes, 'routines': routines,
            'accounts': recon['accounts'], 'balanced': recon['balanced'] or 0, 'ledger_entries': ledger,
            'trades': trades, 'queries': len(QUERIES)}


# ---------------------------------------------------------------------------
# Concept query gallery (all read-only; portable unless sql_mysql is given)
# ---------------------------------------------------------------------------
QUERIES = [
    # --- Relational model & keys
    dict(id='pk_fk_join', category='Keys & Relationships', title='Primary/foreign keys: three-table INNER JOIN',
         concept='PK · FK · INNER JOIN',
         description='Every trade references a user (FK → Users.user_id) and a stock (FK → Stocks.stock_id). '
                     'The INNER JOIN follows those keys to rebuild the full picture.',
         sql="""SELECT t.transaction_id, u.name AS investor, s.symbol, t.transaction_type AS side,
       t.quantity, t.price, t.total_amount, t.charges
FROM Transactions t
INNER JOIN Users  u ON u.user_id  = t.user_id
INNER JOIN Stocks s ON s.stock_id = t.stock_id
ORDER BY t.transaction_id DESC
LIMIT 15"""),
    dict(id='mn_junction', category='Keys & Relationships', title='M:N relationship through the Portfolio junction table',
         concept='M:N · Junction table · GROUP_CONCAT',
         description='Users and Stocks are many-to-many. Portfolio (UNIQUE user_id, stock_id) resolves it; '
                     'GROUP_CONCAT folds each investor\'s held symbols into one row.',
         sql="""SELECT u.name AS investor, COUNT(p.stock_id) AS stocks_held,
       GROUP_CONCAT(s.symbol, ', ') AS symbols
FROM Users u
JOIN Portfolio p ON p.user_id = u.user_id AND p.total_quantity > 0
JOIN Stocks s    ON s.stock_id = p.stock_id
GROUP BY u.user_id, u.name
ORDER BY stocks_held DESC""",
         sql_mysql="""SELECT u.name AS investor, COUNT(p.stock_id) AS stocks_held,
       GROUP_CONCAT(s.symbol ORDER BY s.symbol SEPARATOR ', ') AS symbols
FROM Users u
JOIN Portfolio p ON p.user_id = u.user_id AND p.total_quantity > 0
JOIN Stocks s    ON s.stock_id = p.stock_id
GROUP BY u.user_id, u.name
ORDER BY stocks_held DESC"""),
    # --- Joins
    dict(id='left_join', category='Joins', title='LEFT JOIN: every stock, even with no investors',
         concept='LEFT OUTER JOIN · COALESCE',
         description='Stocks without holdings still appear (NULLs from Portfolio become 0 via COALESCE).',
         sql="""SELECT s.symbol, s.company_name,
       COUNT(p.user_id) AS investors,
       COALESCE(SUM(p.total_quantity), 0) AS shares_held
FROM Stocks s
LEFT JOIN Portfolio p ON p.stock_id = s.stock_id AND p.total_quantity > 0
GROUP BY s.stock_id, s.symbol, s.company_name
ORDER BY investors DESC, s.symbol"""),
    dict(id='right_join', category='Joins', title='RIGHT JOIN: every stock and its order count',
         concept='RIGHT OUTER JOIN',
         description='Stocks are on the right side, so stocks with zero orders still appear.',
         sql="""SELECT s.symbol, s.sector_name, COUNT(o.order_id) AS orders,
       COALESCE(SUM(o.quantity), 0) AS ordered_qty
FROM Orders o
RIGHT JOIN Stocks s ON s.stock_id = o.stock_id
GROUP BY s.stock_id, s.symbol, s.sector_name
ORDER BY orders DESC, s.symbol"""),
    dict(id='full_outer', category='Joins', title='FULL OUTER JOIN (emulated with UNION): held vs watched',
         concept='FULL OUTER JOIN · UNION',
         description='MySQL has no FULL OUTER JOIN, so it is emulated as LEFT JOIN ∪ RIGHT JOIN. '
                     'Shows, for investor #3, stocks that are held, watched, or both.',
         sql="""SELECT h.symbol AS held, w.symbol AS watched
FROM (SELECT s.symbol FROM Portfolio p JOIN Stocks s ON s.stock_id = p.stock_id WHERE p.user_id = 3 AND p.total_quantity > 0) h
LEFT JOIN (SELECT s.symbol FROM Portfolio p JOIN Stocks s ON s.stock_id = p.stock_id WHERE p.user_id = 3 AND p.is_watchlisted = 1) w
       ON w.symbol = h.symbol
UNION
SELECT h.symbol, w.symbol
FROM (SELECT s.symbol FROM Portfolio p JOIN Stocks s ON s.stock_id = p.stock_id WHERE p.user_id = 3 AND p.is_watchlisted = 1) w
LEFT JOIN (SELECT s.symbol FROM Portfolio p JOIN Stocks s ON s.stock_id = p.stock_id WHERE p.user_id = 3 AND p.total_quantity > 0) h
       ON h.symbol = w.symbol"""),
    dict(id='self_join', category='Joins', title='SELF JOIN: who assigned each role?',
         concept='SELF JOIN · table aliases',
         description='Users.role_assigned_by references Users again, so Users is joined to itself.',
         sql="""SELECT u.name AS user_name, u.role AS role_name, u.role_assigned_at AS assigned_at,
       COALESCE(a.name, 'system / self-registration') AS assigned_by
FROM Users u
LEFT JOIN Users a ON a.user_id = u.role_assigned_by
ORDER BY u.user_id"""),
    dict(id='cross_join', category='Joins', title='CROSS JOIN: complete sector × side grid',
         concept='CROSS JOIN · Cartesian product',
         description='Builds every (sector, BUY/SELL) pair first, then LEFT JOINs real turnover so empty cells show 0.',
         sql="""SELECT g.sector_name, g.side, COALESCE(SUM(t.total_amount), 0) AS turnover
FROM (SELECT sec.sector_name, sd.side
      FROM (SELECT DISTINCT sector_name FROM Stocks) sec
      CROSS JOIN (SELECT 'BUY' AS side UNION SELECT 'SELL') sd) g
LEFT JOIN Stocks s ON s.sector_name = g.sector_name
LEFT JOIN Transactions t ON t.stock_id = s.stock_id AND t.transaction_type = g.side
GROUP BY g.sector_name, g.side
ORDER BY g.sector_name, g.side"""),
    # --- Aggregation
    dict(id='aggregates', category='Aggregation', title='Aggregate functions over the market',
         concept='COUNT · SUM · AVG · MIN · MAX',
         description='Single-row summary of the listed universe.',
         sql="""SELECT COUNT(*) AS listed_stocks,
       ROUND(AVG(current_price), 2) AS avg_price,
       MIN(current_price) AS cheapest,
       MAX(current_price) AS most_expensive,
       SUM(volume) AS total_volume,
       ROUND(SUM(current_price * shares_outstanding) / 10000000.0, 0) AS market_cap_cr
FROM Stocks WHERE is_active = 1"""),
    dict(id='group_having', category='Aggregation', title='GROUP BY + HAVING: expensive, multi-stock sectors',
         concept='GROUP BY · HAVING',
         description='HAVING filters groups after aggregation (WHERE cannot reference AVG()).',
         sql="""SELECT s.sector_name, COUNT(*) AS stocks,
       ROUND(AVG(s.current_price), 2) AS avg_price,
       MAX(s.current_price) AS max_price
FROM Stocks s
GROUP BY s.sector_name
HAVING COUNT(*) >= 2 AND AVG(s.current_price) > 1500
ORDER BY avg_price DESC"""),
    dict(id='pivot', category='Aggregation', title='Conditional aggregation (pivot): buys vs sells per stock',
         concept='CASE inside SUM · pivot',
         description='Turns BUY/SELL rows into columns with SUM(CASE ...).',
         sql="""SELECT s.symbol,
       SUM(CASE WHEN t.transaction_type = 'BUY'  THEN t.quantity ELSE 0 END) AS qty_bought,
       SUM(CASE WHEN t.transaction_type = 'SELL' THEN t.quantity ELSE 0 END) AS qty_sold,
       ROUND(SUM(CASE WHEN t.transaction_type = 'BUY' THEN t.total_amount ELSE 0 END), 2) AS buy_value,
       ROUND(SUM(CASE WHEN t.transaction_type = 'SELL' THEN t.total_amount ELSE 0 END), 2) AS sell_value
FROM Transactions t JOIN Stocks s ON s.stock_id = t.stock_id
GROUP BY s.symbol
ORDER BY buy_value DESC"""),
    # --- Subqueries
    dict(id='scalar_subquery', category='Subqueries', title='Scalar subquery: above-average stocks',
         concept='Scalar subquery',
         description='The inner query returns one value (the market average) used in the WHERE clause.',
         sql="""SELECT symbol, company_name, current_price
FROM Stocks
WHERE current_price > (SELECT AVG(current_price) FROM Stocks)
ORDER BY current_price DESC"""),
    dict(id='in_subquery', category='Subqueries', title='IN subquery: investors who hold IT stocks',
         concept='IN (subquery)',
         description='Nested subqueries: sector → stocks → holders.',
         sql="""SELECT user_id, name, email
FROM Users
WHERE user_id IN (SELECT p.user_id FROM Portfolio p
                  WHERE p.total_quantity > 0
                    AND p.stock_id IN (SELECT s.stock_id FROM Stocks s
                                       WHERE s.sector_name = 'Information Tech'))"""),
    dict(id='correlated', category='Subqueries', title='Correlated subquery: each stock\'s biggest trade',
         concept='Correlated subquery',
         description='The inner query re-runs for every outer row (it references t.stock_id from outside).',
         sql="""SELECT s.symbol, t.transaction_id, t.transaction_type, t.quantity, t.total_amount
FROM Transactions t JOIN Stocks s ON s.stock_id = t.stock_id
WHERE t.total_amount = (SELECT MAX(t2.total_amount) FROM Transactions t2
                        WHERE t2.stock_id = t.stock_id)
ORDER BY t.total_amount DESC"""),
    dict(id='exists', category='Subqueries', title='NOT EXISTS: investors who have never traded',
         concept='EXISTS / NOT EXISTS',
         description='Anti-join: keep users for whom no matching Transactions row exists.',
         sql="""SELECT u.user_id, u.name, u.cash_balance, u.account_status
FROM Users u
WHERE u.role = 'USER'
  AND NOT EXISTS (SELECT 1 FROM Transactions t WHERE t.user_id = u.user_id)"""),
    # --- Set operations
    dict(id='union', category='Set Operations', title='UNION ALL: unified activity feed',
         concept='UNION ALL',
         description='Trades and cash-ledger entries have different shapes; UNION ALL stacks them into one timeline.',
         sql="""SELECT 'TRADE' AS kind, t.transaction_date AS on_date, s.symbol AS item,
       t.transaction_type AS detail, t.net_amount AS amount
FROM Transactions t JOIN Stocks s ON s.stock_id = t.stock_id WHERE t.user_id = 3
UNION ALL
SELECT 'FUNDS', SUBSTR(f.created_at, 1, 10), f.txn_type, f.direction, f.amount
FROM Fund_Transactions f WHERE f.user_id = 3 AND f.reference_id IS NULL
ORDER BY on_date DESC"""),
    dict(id='intersect', category='Set Operations', title='INTERSECT: stocks that are both held and watched',
         concept='INTERSECT (MySQL 8.0.31+)',
         description='Rows common to both result sets.',
         sql="""SELECT stock_id FROM Portfolio WHERE total_quantity > 0
INTERSECT
SELECT stock_id FROM Portfolio WHERE is_watchlisted = 1"""),
    dict(id='except', category='Set Operations', title='EXCEPT: listed stocks that have never traded',
         concept='EXCEPT / MINUS (MySQL 8.0.31+)',
         description='Rows in the first set but not the second.',
         sql="""SELECT symbol FROM Stocks
EXCEPT
SELECT s.symbol FROM Transactions t JOIN Stocks s ON s.stock_id = t.stock_id"""),
    # --- Advanced SQL
    dict(id='cte_row_number', category='Advanced SQL', title='CTE + ROW_NUMBER(): top 2 holdings per investor',
         concept='WITH (CTE) · ROW_NUMBER() OVER (PARTITION BY)',
         description='Classic "top-N per group" solved with a window function inside a common table expression.',
         sql="""WITH ranked AS (
    SELECT user_name, symbol, current_value,
           ROW_NUMBER() OVER (PARTITION BY user_id ORDER BY current_value DESC) AS rn
    FROM vw_portfolio_summary
)
SELECT user_name, rn AS position, symbol, current_value
FROM ranked
WHERE rn <= 2
ORDER BY user_name, rn"""),
    dict(id='window_rank', category='Advanced SQL', title='RANK() / DENSE_RANK(): investor leaderboard',
         concept='Window functions · RANK · DENSE_RANK',
         description='vw_leaderboard ranks investors by return % and by net worth without collapsing rows.',
         sql="""SELECT return_rank, name, net_deposits, net_worth, total_return, return_percent, net_worth_rank
FROM vw_leaderboard
ORDER BY return_rank"""),
    dict(id='window_running', category='Advanced SQL', title='SUM() OVER: running cash balance',
         concept='Window frame · ROWS UNBOUNDED PRECEDING',
         description='vw_fund_statement computes a bank-style running balance per user; the final value '
                     'must equal Users.cash_balance.',
         sql="""SELECT fund_txn_id, created_at, txn_type, direction, amount, running_balance
FROM vw_fund_statement
WHERE user_id = 3
ORDER BY created_at, fund_txn_id"""),
    dict(id='window_lag', category='Advanced SQL', title='LAG() and moving averages: technical indicators',
         concept='LAG · AVG() OVER (ROWS n PRECEDING)',
         description='Daily return = (close − previous close) / previous close; SMA-20 from a sliding window frame.',
         sql="""SELECT trade_date, close_price, prev_close, daily_return_pct, sma_20, sma_50
FROM vw_stock_technicals
WHERE stock_id = 1
ORDER BY trade_date DESC
LIMIT 20"""),
    dict(id='recursive_cte', category='Advanced SQL', title='Recursive CTE: 14-day calendar with zero-fill',
         concept='WITH RECURSIVE',
         description='Generates every calendar date (even days with no trades) and LEFT JOINs today\'s activity.',
         sql="""WITH RECURSIVE calendar(d) AS (
    SELECT date('now', 'localtime', '-13 days')
    UNION ALL
    SELECT date(d, '+1 day') FROM calendar WHERE d < date('now', 'localtime')
)
SELECT c.d AS trade_date, COUNT(t.transaction_id) AS trades,
       COALESCE(SUM(t.total_amount), 0) AS turnover
FROM calendar c
LEFT JOIN Transactions t ON t.transaction_date = c.d
GROUP BY c.d
ORDER BY c.d""",
         sql_mysql="""WITH RECURSIVE calendar(d) AS (
    SELECT CURDATE() - INTERVAL 13 DAY
    UNION ALL
    SELECT d + INTERVAL 1 DAY FROM calendar WHERE d < CURDATE()
)
SELECT c.d AS trade_date, COUNT(t.transaction_id) AS trades,
       COALESCE(SUM(t.total_amount), 0) AS turnover
FROM calendar c
LEFT JOIN Transactions t ON t.transaction_date = c.d
GROUP BY c.d
ORDER BY c.d"""),
    # --- Views & integrity
    dict(id='view_portfolio', category='Views & Integrity', title='View: live portfolio valuation',
         concept='CREATE VIEW · derived attributes',
         description='vw_portfolio_summary joins holdings with live quotes; value and P&L are computed, never stored.',
         sql="""SELECT user_name, symbol, total_quantity, average_buy_price, current_price,
       current_value, profit_loss, profit_loss_percent
FROM vw_portfolio_summary
ORDER BY profit_loss DESC"""),
    dict(id='recon', category='Views & Integrity', title='Integrity: wallet vs ledger reconciliation',
         concept='Consistency check · LEFT JOIN derived table',
         description='Every user\'s cash_balance must equal SUM(credits) − SUM(debits) in Fund_Transactions.',
         sql="""SELECT user_id, name, cash_balance, ledger_balance, difference, status
FROM vw_cash_reconciliation
ORDER BY status DESC, user_id"""),
    dict(id='fd_check', category='Views & Integrity', title='Normalisation: functional-dependency test',
         concept='3NF · FD symbol → company_name',
         description='If symbol → company_name holds, no symbol maps to two names. Zero rows = the FD holds.',
         sql="""SELECT s.symbol, COUNT(DISTINCT s.company_name) AS names
FROM Stocks s
GROUP BY s.symbol
HAVING COUNT(DISTINCT s.company_name) > 1"""),
    dict(id='index_usage', category='Indexing', title='Index-backed range query (try EXPLAIN)',
         concept='Composite B-Tree index idx_tx_user_date',
         description='Equality on user_id + range on transaction_date is served by the composite index. '
                     'Press EXPLAIN to see the plan.',
         sql="""SELECT transaction_id, transaction_date, transaction_type, quantity, price
FROM Transactions
WHERE user_id = 3 AND transaction_date BETWEEN '2026-01-01' AND '2026-12-31'
ORDER BY transaction_date"""),
]

# Operational names shown in the admin query console (the SQL technique stays in 'concept')
_REPORT_NAMES = {'pk_fk_join': ('Trading activity', 'Recent trades with investor and instrument'), 'mn_junction': ('Investors', 'Holdings by investor'), 'left_join': ('Market data', 'Ownership by stock, incl. unheld'), 'right_join': ('Market data', 'Listings per sector'), 'full_outer': ('Investors', 'Held vs watched symbols (client #3)'), 'self_join': ('Risk & compliance', 'Role assignments and approvers'), 'cross_join': ('Trading activity', 'Turnover by sector and side'), 'aggregates': ('Market data', 'Market summary'), 'group_having': ('Market data', 'High-priced sectors (2+ listings)'), 'pivot': ('Trading activity', 'Buy vs sell volume by stock'), 'scalar_subquery': ('Market data', 'Stocks above market average price'), 'in_subquery': ('Investors', 'Clients holding IT stocks'), 'correlated': ('Trading activity', 'Largest trade per stock'), 'exists': ('Investors', 'Dormant clients (no trades)'), 'union': ('Investors', 'Account activity feed (client #3)'), 'intersect': ('Investors', 'Symbols both held and watched'), 'except': ('Market data', 'Untraded listings'), 'cte_row_number': ('Investors', 'Top two positions per client'), 'window_rank': ('Investors', 'Client performance ranking'), 'window_running': ('Risk & compliance', 'Cash statement with running balance (client #3)'), 'window_lag': ('Market data', 'RELIANCE daily returns and moving averages'), 'recursive_cte': ('Trading activity', 'Daily turnover, last 14 days'), 'view_portfolio': ('Investors', 'Live position valuation'), 'recon': ('Risk & compliance', 'Wallet vs ledger reconciliation'), 'fd_check': ('Risk & compliance', 'Duplicate symbol mapping check'), 'index_usage': ('Performance', 'Client trade history (index check)')}
_CATEGORY_ORDER = ['Trading activity', 'Investors', 'Market data', 'Risk & compliance', 'Performance']
for _rq in QUERIES:
    _rq['category'], _rq['title'] = _REPORT_NAMES.get(_rq['id'], (_rq['category'], _rq['title']))
QUERIES.sort(key=lambda q: _CATEGORY_ORDER.index(q['category']) if q['category'] in _CATEGORY_ORDER else 99)

QUERY_INDEX = {q['id']: q for q in QUERIES}


def query_sql(q):
    return q.get('sql_mysql') if get_db_mode() == 'mysql' and q.get('sql_mysql') else q['sql']


def gallery():
    cats = {}
    for q in QUERIES:
        cats.setdefault(q['category'], []).append(dict(q, sql=query_sql(q)))
    return cats


def explain(sql):
    prefix = 'EXPLAIN ' if get_db_mode() == 'mysql' else 'EXPLAIN QUERY PLAN '
    return run_readonly_query(prefix + sql)


def run_gallery_query(query_id, with_explain=False):
    q = QUERY_INDEX.get(query_id)
    if not q:
        return None
    sql = query_sql(q)
    return explain(sql) if with_explain else run_readonly_query(sql)


# ---------------------------------------------------------------------------
# Integrity checks
# ---------------------------------------------------------------------------
INTEGRITY_CHECKS = [
    ('Cash ledger reconciliation', 'Users.cash_balance = SUM(Fund_Transactions) for every account',
     "SELECT user_id, name, cash_balance, ledger_balance FROM vw_cash_reconciliation WHERE status <> 'BALANCED'"),
    ('Holdings reconciliation', 'Portfolio quantity = net BUY − SELL quantity in the trade book',
     "SELECT * FROM vw_holdings_reconciliation WHERE status <> 'CONSISTENT'"),
    ('No negative balances', 'Domain constraint cash_balance ≥ 0',
     "SELECT user_id, cash_balance FROM Users WHERE cash_balance < 0"),
    ('Executed orders have a trade', 'Every EXECUTED order has exactly one row in Transactions (1:1)',
     "SELECT o.order_id FROM Orders o LEFT JOIN Transactions t ON t.order_id = o.order_id "
     "WHERE o.status = 'EXECUTED' AND t.transaction_id IS NULL"),
    ('Trades point to executed orders', 'No trade references a pending/cancelled/rejected order',
     "SELECT t.transaction_id FROM Transactions t JOIN Orders o ON o.order_id = t.order_id WHERE o.status <> 'EXECUTED'"),
    ('No orphan trades', 'Referential integrity Transactions → Users/Stocks',
     "SELECT t.transaction_id FROM Transactions t LEFT JOIN Users u ON u.user_id = t.user_id "
     "LEFT JOIN Stocks s ON s.stock_id = t.stock_id WHERE u.user_id IS NULL OR s.stock_id IS NULL"),
    ('No empty holdings', 'Non-watchlisted positions with 0 shares are deleted from Portfolio',
     "SELECT portfolio_id FROM Portfolio WHERE total_quantity = 0 AND is_watchlisted = 0"),
    ('Valid OHLC candles', 'low ≤ open, close ≤ high for every candle',
     "SELECT history_id FROM Stock_Price_History WHERE NOT (low_price <= open_price AND open_price <= high_price "
     "AND low_price <= close_price AND close_price <= high_price)"),
    ('Every user has a valid role', 'RBAC: Users.role is one of SUPER_ADMIN, ADMIN, USER',
     "SELECT user_id, role FROM Users WHERE role NOT IN ('SUPER_ADMIN','ADMIN','USER')"),
    ('Ledger direction rules', 'Deposits/sells are credits, withdrawals/buys are debits',
     "SELECT fund_txn_id FROM Fund_Transactions WHERE (txn_type IN ('DEPOSIT','TRADE_SELL','OPENING_BALANCE') "
     "AND direction <> 'CREDIT') OR (txn_type IN ('WITHDRAWAL','TRADE_BUY') AND direction <> 'DEBIT')"),
]


def run_integrity_checks():
    results = []
    for name, rule, sql in INTEGRITY_CHECKS:
        t0 = time.perf_counter()
        try:
            rows = execute_query(sql)
            results.append({'name': name, 'rule': rule, 'sql': sql, 'violations': len(rows), 'sample': rows[:5],
                            'passed': not rows, 'ms': round((time.perf_counter() - t0) * 1000, 2)})
        except Exception as exc:
            results.append({'name': name, 'rule': rule, 'sql': sql, 'violations': None, 'sample': [],
                            'passed': False, 'error': str(exc), 'ms': 0})
    if get_db_mode() == 'sqlite':
        fk = execute_query("PRAGMA foreign_key_check")
        integ = execute_query("PRAGMA quick_check")
        results.append({'name': 'PRAGMA foreign_key_check', 'rule': 'Engine-level FK verification of every row',
                        'sql': 'PRAGMA foreign_key_check', 'violations': len(fk), 'sample': fk[:5], 'passed': not fk, 'ms': 0})
        ok = integ and list(integ[0].values())[0] == 'ok'
        results.append({'name': 'PRAGMA quick_check', 'rule': 'B-tree page and index structure is not corrupted',
                        'sql': 'PRAGMA quick_check', 'violations': 0 if ok else len(integ), 'sample': [] if ok else integ[:5],
                        'passed': bool(ok), 'ms': 0})
    return results


# ---------------------------------------------------------------------------
# ACID demonstrations (every demo rolls back; nothing is persisted)
# ---------------------------------------------------------------------------
def _demo_user():
    return execute_query("""SELECT user_id, name, cash_balance FROM Users
                            WHERE role = 'USER' AND account_status = 'ACTIVE' ORDER BY user_id LIMIT 1""",
                         fetch='one')


def _cash(user_id):
    return execute_query("SELECT cash_balance FROM Users WHERE user_id = %s", (user_id,), fetch='one')['cash_balance']


def demo_atomicity():
    u = _demo_user()
    before = _cash(u['user_id'])
    tx = TransactionScope()
    error, mid = None, None
    try:
        with tx:
            tx.execute("UPDATE Users SET cash_balance = cash_balance - 1000 WHERE user_id = %s", (u['user_id'],))
            mid = tx.execute("SELECT cash_balance FROM Users WHERE user_id = %s", (u['user_id'],)).fetchone()['cash_balance']
            # Step 2 violates CHECK (quantity > 0) -> the whole unit of work must disappear
            tx.execute("""INSERT INTO Transactions (user_id, stock_id, transaction_type, quantity, price, total_amount,
                                                    charges, net_amount, transaction_date, transaction_time)
                          VALUES (%s, 1, 'BUY', 0, 100, 0, 0, 0, '2026-01-01', '10:00:00')""", (u['user_id'],))
    except Exception as exc:
        error = str(exc)
    after = _cash(u['user_id'])
    return {'title': 'Rollback on failure',
            'story': f"Debit ₹1,000 from {u['name']}, then insert an invalid trade (quantity = 0). The CHECK constraint "
                     f"rejects step 2, so step 1 is undone too.",
            'trace': tx.trace, 'error': error,
            'facts': [('Balance before', before), ('Balance inside transaction (after debit)', mid), ('Balance after rollback', after)],
            'passed': abs(before - after) < 0.001 and error is not None}


def demo_consistency():
    u = _demo_user()
    tx = TransactionScope()
    error = None
    try:
        with tx:
            tx.execute("UPDATE Users SET cash_balance = -500 WHERE user_id = %s", (u['user_id'],))
    except Exception as exc:
        error = str(exc)
    return {'title': 'Balance guards',
            'story': 'Try to set a wallet to −₹500. The trigger trg_users_before_update_cash (and CHECK chk_users_cash) '
                     'refuse, keeping the database in a valid state.',
            'trace': tx.trace, 'error': error, 'facts': [('Balance now', _cash(u['user_id']))], 'passed': error is not None}


def demo_immutability():
    tx = TransactionScope()
    error = None
    try:
        with tx:
            tx.execute("DELETE FROM Audit_Log WHERE log_id = (SELECT MIN(log_id) FROM Audit_Log)")
    except Exception as exc:
        error = str(exc)
    return {'title': 'Audit log protection',
            'story': 'Attempt to delete the oldest audit entry. A BEFORE DELETE trigger aborts the statement, '
                     'so compliance records are append-only.',
            'trace': tx.trace, 'error': error,
            'facts': [('Audit rows', execute_query("SELECT COUNT(*) AS n FROM Audit_Log", fetch='one')['n'])],
            'passed': error is not None}


def demo_savepoint():
    u = _demo_user()
    before = _cash(u['user_id'])
    tx = TransactionScope(rollback_only=True)
    with tx:
        tx.execute("UPDATE Users SET cash_balance = cash_balance + 100 WHERE user_id = %s", (u['user_id'],))
        tx.savepoint('bonus_checkpoint')
        tx.execute("UPDATE Users SET cash_balance = cash_balance + 5000 WHERE user_id = %s", (u['user_id'],))
        tx.rollback_to('bonus_checkpoint')
        mid = tx.execute("SELECT cash_balance FROM Users WHERE user_id = %s", (u['user_id'],)).fetchone()['cash_balance']
    return {'title': 'Partial rollback',
            'story': 'Add ₹100, set a savepoint, add ₹5,000, then ROLLBACK TO SAVEPOINT. Only the ₹100 survives inside the '
                     'transaction. (The check then rolls back everything.) The order engine uses the same pattern to '
                     'record REJECTED orders.',
            'trace': tx.trace, 'error': None,
            'facts': [('Balance before', before), ('Balance after +100, +5000, rollback to savepoint', mid),
                      ('Balance after demo', _cash(u['user_id']))],
            'passed': abs(mid - before - 100) < 0.001}


def demo_isolation():
    """Two concurrent transactions compete for the same row/database lock."""
    u = _demo_user()
    steps, error = [], None
    if get_db_mode() == 'mysql':
        a, b = _mysql_connect(), _mysql_connect()
        try:
            ca, cb = a.cursor(), b.cursor()
            ca.execute("START TRANSACTION")
            ca.execute("SELECT cash_balance FROM Users WHERE user_id = %s FOR UPDATE", (u['user_id'],))
            steps.append({'kind': 'begin', 'sql': f"[Session A] START TRANSACTION; SELECT ... FROM Users WHERE user_id = {u['user_id']} FOR UPDATE  -- row locked"})
            cb.execute("SET SESSION innodb_lock_wait_timeout = 1")
            cb.execute("START TRANSACTION")
            steps.append({'kind': 'stmt', 'sql': '[Session B] START TRANSACTION; same SELECT ... FOR UPDATE (waits up to 1 s)'})
            t0 = time.perf_counter()
            try:
                cb.execute("SELECT cash_balance FROM Users WHERE user_id = %s FOR UPDATE", (u['user_id'],))
            except Exception as exc:
                error = f"Session B blocked for {time.perf_counter() - t0:.2f}s → {exc}"
            b.rollback()
            a.rollback()
            steps.append({'kind': 'rollback', 'sql': '[A] ROLLBACK; [B] ROLLBACK'})
        finally:
            a.close()
            b.close()
    else:
        a = sqlite3.connect(Config.SQLITE_PATH, isolation_level=None, timeout=5)
        b = sqlite3.connect(Config.SQLITE_PATH, isolation_level=None, timeout=1)
        try:
            a.execute("BEGIN IMMEDIATE")
            a.execute("UPDATE Users SET cash_balance = cash_balance + 1 WHERE user_id = ?", (u['user_id'],))
            steps.append({'kind': 'begin', 'sql': f'[Session A] BEGIN IMMEDIATE; UPDATE Users ... WHERE user_id = {u["user_id"]}  -- holds the write lock'})
            steps.append({'kind': 'stmt', 'sql': '[Session B] BEGIN IMMEDIATE  (waits up to 1 s for the lock)'})
            t0 = time.perf_counter()
            try:
                b.execute("BEGIN IMMEDIATE")
                b.execute("ROLLBACK")
            except sqlite3.OperationalError as exc:
                error = f"Session B blocked for {time.perf_counter() - t0:.2f}s → {exc}"
            a.execute("ROLLBACK")
            steps.append({'kind': 'rollback', 'sql': '[Session A] ROLLBACK  -- lock released, nothing persisted'})
        finally:
            a.close()
            b.close()
    return {'title': 'Lock contention',
            'story': 'Session A locks the investor\'s row (MySQL: SELECT … FOR UPDATE; SQLite: BEGIN IMMEDIATE). '
                     'Session B tries to write the same data and must wait, so two trades can never spend the same rupee.',
            'trace': steps, 'error': error, 'facts': [('Balance after demo', _cash(u['user_id']))],
            'passed': error is not None}


def demo_durability():
    mode = get_db_mode()
    if mode == 'mysql':
        info = execute_query("SELECT @@innodb_flush_log_at_trx_commit AS flush, @@transaction_isolation AS iso, "
                             "@@autocommit AS autocommit", fetch='one')
        facts = [('innodb_flush_log_at_trx_commit', info['flush']), ('transaction_isolation', info['iso']),
                 ('Total committed trades', execute_query("SELECT COUNT(*) AS n FROM Transactions", fetch='one')['n'])]
        story = ('InnoDB writes each COMMIT to the redo log and flushes it to disk (flush_log_at_trx_commit = 1) before '
                 'acknowledging, so committed trades survive a crash or power loss.')
    else:
        conn = _sqlite_connect()
        try:
            jm = conn.execute('PRAGMA journal_mode').fetchone()[0]
            sync = conn.execute('PRAGMA synchronous').fetchone()[0]
        finally:
            conn.close()
        facts = [('journal_mode', jm), ('synchronous', sync),
                 ('Total committed trades', execute_query("SELECT COUNT(*) AS n FROM Transactions", fetch='one')['n'])]
        story = ('SQLite appends every COMMIT to the write-ahead log (WAL) and fsyncs it before returning, then '
                 'checkpoints into the main file, so committed data survives a crash.')
    return {'title': 'Commit durability', 'story': story, 'trace': [], 'error': None,
            'facts': facts, 'passed': True}


DEMOS = {
    'atomicity': demo_atomicity, 'consistency': demo_consistency, 'isolation': demo_isolation,
    'durability': demo_durability, 'savepoint': demo_savepoint, 'immutability': demo_immutability,
}


# ---------------------------------------------------------------------------
# Chen-notation ER diagram (proper academic ER, NOT a relational schema)
# ---------------------------------------------------------------------------
def chen_er_diagram(schema):
    """Build live-introspected Chen ER metadata (entities, relationships, attributes).

    Identifies M:N associative junction tables (User_Roles, Portfolio, Watchlist),
    excludes redundant FK attributes on child entities, attaches derived view
    attributes (dashed ovals), and derives 1:1 / 1:N / M:N cardinalities and
    total/partial participation from UNIQUE and NOT NULL catalog constraints.
    """
    tbl = {t['name']: t for t in schema}
    referenced_by = {t['name']: 0 for t in schema}
    for t in schema:
        for fk in t['foreign_keys']:
            if fk['ref_table'] in referenced_by and fk['ref_table'] != t['name']:
                referenced_by[fk['ref_table']] += 1

    # Detect M:N junction tables: no incoming FKs, and either composite PK of FKs
    # or a 2-column UNIQUE constraint composed of 2 FKs.
    junction_tables = set()
    for t in schema:
        if referenced_by.get(t['name'], 0) > 0 or len(t['foreign_keys']) < 2:
            continue
        pk_cols = {c['name'] for c in t['columns'] if c['pk']}
        fk_cols = {fk['column'] for fk in t['foreign_keys']}
        if len(pk_cols) >= 2 and pk_cols.issubset(fk_cols):
            junction_tables.add(t['name'])
            continue
        for idx in t['indexes']:
            if idx['unique'] and len(idx['columns']) == 2 and set(idx['columns']).issubset(fk_cols):
                junction_tables.add(t['name'])
                break

    # Derived attributes computed dynamically in views (not stored in base tables)
    derived_map = {
        'Stocks': ['day_change', 'market_cap'],
        'Fund_Transactions': ['running_balance'],
        'Portfolio': ['current_value', 'profit_loss'],
    }

    # Skip noisy housekeeping columns or redundant FK columns on child entities
    skip_cols = {'created_at', 'updated_at', 'listed_at', 'password_hash',
                 'reset_token_hash', 'reset_expiry', 'reset_used', 'role_assigned_at',
                 'watchlisted_at', 'previous_value', 'new_value', 'ip_address', 'user_agent',
                 'failed_login_attempts', 'locked_until', 'day_open', 'day_high',
                 'day_low', 'high_52w', 'low_52w', 'status_reason'}

    def _entity_attrs(t):
        attrs = []
        for c in t['columns']:
            if c['fk'] and not c['pk']:
                continue
            if c['name'] in skip_cols and not c['pk']:
                continue
            attrs.append({
                'name': c['name'],
                'is_pk': bool(c['pk']),
                'is_unique': bool(c['unique'] and not c['pk']),
                'is_derived': False,
            })
        for d_name in derived_map.get(t['name'], []):
            attrs.append({
                'name': d_name,
                'is_pk': False,
                'is_unique': False,
                'is_derived': True,
            })
        return attrs

    entity_tables = [t for t in schema if t['name'] not in junction_tables]
    entities = [{'name': t['name'], 'attrs': _entity_attrs(t)} for t in entity_tables]

    rel_verb_map = {
        ('Orders', 'user_id'): 'Places',
        ('Orders', 'stock_id'): 'Targets',
        ('Transactions', 'order_id'): 'Settles',
        ('Transactions', 'user_id'): 'Executes',
        ('Transactions', 'stock_id'): 'Trades',
        ('Fund_Transactions', 'user_id'): 'Ledger_Of',
        ('Fund_Transactions', 'reference_id'): 'For_Trade',
        ('Price_Alerts', 'user_id'): 'Sets_Alert',
        ('Price_Alerts', 'stock_id'): 'Monitors',
        ('Stock_Price_History', 'stock_id'): 'Has_Candles',
        ('Audit_Log', 'acting_user_id'): 'Performed_By',
        ('Audit_Log', 'affected_user_id'): 'Affects',
        ('Users', 'role_assigned_by'): 'Assigns_Role',
    }
    junction_verb_map = {
        'Portfolio': ('Holds / Watches', 'Portfolio'),
    }

    relationships = []
    seen_rels = set()

    # 1. M:N relationships from junction tables
    for jt_name in sorted(junction_tables):
        jt = tbl[jt_name]
        pair_cols = None
        pk_cols = [c['name'] for c in jt['columns'] if c['pk']]
        fk_by_col = {fk['column']: fk['ref_table'] for fk in jt['foreign_keys']}
        if len(pk_cols) >= 2 and set(pk_cols).issubset(fk_by_col):
            pair_cols = pk_cols[:2]
        else:
            for idx in jt['indexes']:
                if idx['unique'] and len(idx['columns']) == 2 and set(idx['columns']).issubset(fk_by_col):
                    pair_cols = idx['columns']
                    break
        if not pair_cols:
            continue
        e1, e2 = fk_by_col[pair_cols[0]], fk_by_col[pair_cols[1]]
        label, sublabel = junction_verb_map.get(jt_name, (jt_name, jt_name))
        extra_attrs = []
        for c in jt['columns']:
            if c['pk'] or c['name'] in set(pair_cols) or c['name'] in {'created_at', 'updated_at'}:
                continue
            extra_attrs.append({'name': c['name'], 'is_pk': False, 'is_unique': False, 'is_derived': False})
        for d_name in derived_map.get(jt_name, []):
            extra_attrs.append({'name': d_name, 'is_pk': False, 'is_unique': False, 'is_derived': True})

        relationships.append({
            'id': jt_name,
            'name': label,
            'sublabel': sublabel,
            'source_table': jt_name,
            'entities': [
                {'name': e1, 'cardinality': 'M', 'participation': 'partial'},
                {'name': e2, 'cardinality': 'N', 'participation': 'partial'},
            ],
            'attrs': extra_attrs,
        })

    # 2. 1:1, 1:N, and recursive (self-FK) relationships on entity tables
    for t in entity_tables:
        unique_fk_cols = {i['columns'][0] for i in t['indexes']
                          if i['unique'] and len(i['columns']) == 1}
        for fk in t['foreign_keys']:
            if fk['ref_table'] not in tbl:
                continue
            rel_key = (t['name'], fk['ref_table'], fk['column'])
            if rel_key in seen_rels:
                continue
            seen_rels.add(rel_key)
            is_self = fk['ref_table'] == t['name']
            is_one_to_one = (not is_self) and (fk['column'] in unique_fk_cols)
            fk_col_obj = next((c for c in t['columns'] if c['name'] == fk['column']), None)
            child_participation = 'partial' if (fk_col_obj and fk_col_obj.get('nullable', True)) else 'total'
            rel_name = rel_verb_map.get((t['name'], fk['column']),
                                        fk['column'].replace('_id', '').replace('_', ' ').title())
            del_rule = (fk.get('on_delete') or '').upper()
            sub_txt = f"{fk['column']}" + (f" · {del_rule}" if del_rule else '')
            relationships.append({
                'id': f"{t['name']}_{fk['column']}",
                'name': rel_name,
                'sublabel': sub_txt,
                'fk_col': fk['column'],
                'on_delete': del_rule,
                'source_table': t['name'],
                'self_ref': is_self,
                'entities': [
                    {'name': fk['ref_table'], 'cardinality': '1', 'participation': 'partial'},
                    {'name': t['name'], 'cardinality': '1' if is_one_to_one else 'N',
                     'participation': child_participation},
                ],
                'attrs': [],
            })

    return {'entities': entities, 'relationships': relationships}


MEMBER_TABLES = {
    'Users': 1, 'Audit_Log': 1, 'Fund_Transactions': 1,
    'Stocks': 2, 'Stock_Price_History': 2, 'Price_Alerts': 2,
    'Orders': 3, 'Transactions': 3, 'Portfolio': 3,
}


def diagram_context():
    """Shared sanitized context for the interactive Diagram section & Data model."""
    schema = get_schema()
    stats = get_db_stats(schema)
    table_details = {}
    for t in schema:
        table_details[t['name']] = {
            'name': t['name'],
            'member': MEMBER_TABLES.get(t['name'], 3),
            'rows': t['rows'],
            'columns': [
                {
                    'name': c['name'],
                    'type': c['type'],
                    'nullable': c['nullable'],
                    'pk': c['pk'],
                    'fk': c['fk'],
                    'unique': c['unique'],
                }
                for c in t['columns']
            ],
            'foreign_keys': t['foreign_keys'],
            'indexes': [{'name': i['name'], 'unique': i['unique'], 'columns': i['columns']} for i in t['indexes']],
            'checks': t['checks'],
        }
    return {
        'stats': stats,
        'chen_er': chen_er_diagram(schema),
        'er_keys': er_diagram(schema, keys_only=True),
        'er_full': er_diagram(schema),
        'table_details': table_details,
    }
