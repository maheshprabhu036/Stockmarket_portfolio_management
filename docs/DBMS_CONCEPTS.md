# DBMS concepts → where to find them

Every row points at real code and, where possible, a live screen you can open during a viva.
"Lab" = Admin Console → DBMS Lab (sign in at `/admin/login`).

| # | Concept | Implementation | Show it live |
|---|---|---|---|
| 1 | Primary / foreign keys | Every table has a PK; 22 FKs with chosen actions (`schema.sql`) | Lab → Schema explorer |
| 2 | 1:1, 1:N, M:N | Orders↔Transactions (UNIQUE FK), Users→Orders, Users↔Stocks via Portfolio/Watchlist | Lab → ER diagram |
| 3 | Integrity constraints | NOT NULL, UNIQUE, 36 CHECKs (price > 0, OHLC range, order type/limit rule, ledger direction) | Lab → Schema → CHECK constraints |
| 4 | Referential actions | RESTRICT (history), CASCADE (holdings, alerts), SET NULL (audit actor) | Admin → delete a traded stock is refused |
| 5 | Normalisation | Sectors split out; derived values only in views (`docs/NORMALIZATION.md`) | SQL lab → "Functional-dependency test" |
| 6 | Joins | INNER, LEFT, RIGHT, FULL OUTER (UNION emulation), SELF, CROSS | SQL lab → Joins |
| 7 | Aggregates, GROUP BY, HAVING | Sector stats, turnover, P&L reports | SQL lab → Aggregation |
| 8 | Subqueries | Scalar, IN, correlated, EXISTS / NOT EXISTS | SQL lab → Subqueries |
| 9 | Set operations | UNION ALL activity feed, INTERSECT, EXCEPT | SQL lab → Set operations |
| 10 | Views | 13 views (quotes, portfolio, leaderboard, statements, reconciliation) | Lab → Views, triggers, procs |
| 11 | Window functions | RANK, DENSE_RANK, ROW_NUMBER, LAG, SUM() OVER, AVG() OVER frames | Leaderboard, Funds statement, stock chart SMA |
| 12 | CTEs | Top-N per group, recursive calendar | SQL lab → Advanced SQL |
| 13 | Triggers | Candle upsert, alerts, immutable ledgers, state machine, default role | Set a price alert, then Admin → set price |
| 14 | Stored procedures & functions | 8 procedures, 2 functions incl. cursor + loop (MySQL) | Lab → Views, triggers, procs; `CALL sp_buy_stock(...)` |
| 15 | Indexing | 24 secondary B-tree indexes, composite ordering | SQL lab → "Index-backed range query" → EXPLAIN |
| 16 | Transactions (ACID) | Every order: BEGIN → FOR UPDATE locks → SAVEPOINT → writes → COMMIT | Place an order: the SQL trace appears; Lab → ACID demos |
| 17 | Concurrency control | MySQL row locks (REPEATABLE READ); SQLite BEGIN IMMEDIATE | Lab → ACID → Isolation (second session blocks) |
| 18 | Savepoints / partial rollback | Rejected orders recorded after `ROLLBACK TO SAVEPOINT` | Try to oversell, then Orders → Rejected |
| 19 | Recovery / durability | InnoDB redo log, SQLite WAL | Lab → ACID → Durability |
| 20 | Consistency checks | Wallet = ledger, holdings = trades, FK check | Lab → Integrity checks (all must pass) |
| 21 | DCL / privileges | Roles, least-privilege users, column-level GRANT (`database/security.sql`) | Run the script on MySQL, then `SHOW GRANTS` |
| 22 | Security in the DB layer | Parameterised queries, hashed passwords, SHA-256 reset tokens, read-only console, masked credential columns | Lab → SQL lab: try `DELETE` or `SELECT password_hash` |
| 23 | Catalog / metadata | `information_schema` (MySQL), `sqlite_master` + PRAGMA (SQLite) | Lab → ER diagram is generated from it |
