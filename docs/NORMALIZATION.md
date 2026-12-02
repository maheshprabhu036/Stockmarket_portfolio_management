# Normalization (1NF → 3NF / BCNF)

## Starting point: one unnormalised trading log

Imagine the platform stored everything in a single wide table:

| user_email | user_name | phone | cash | role | symbol | company | sector | sector_desc | price | prev_close | day_change | qty | side | holdings (list) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|

Problems: `holdings` is a repeating group; changing a company name or sector description must touch every trade row (**update anomaly**); a new stock cannot exist until someone trades it (**insertion anomaly**); deleting a user's last trade loses the user (**deletion anomaly**); `day_change` can disagree with `price − prev_close`.

## 1NF — atomic values, no repeating groups

* Every column holds one value. Holdings become rows in `Portfolio`, watchlist items rows in `Watchlist`, role assignments rows in `User_Roles`.
* Every table has a primary key (surrogate `*_id` with `AUTO_INCREMENT` / `AUTOINCREMENT`).

## 2NF — no partial dependency on a composite key

The junction tables are the only places with natural composite keys:

| Table | Natural key | Non-key attributes | Depends on the whole key? |
|---|---|---|---|
| `Portfolio` | (user_id, stock_id) | total_quantity, average_buy_price | Yes — a holding is per user *and* stock |
| `Watchlist` | (user_id, stock_id) | added_at | Yes |
| `User_Roles` | (user_id, role_id) | assigned_by, assigned_at | Yes |
| `Stock_Price_History` | (stock_id, trade_date) | OHLC, volume | Yes |

`company_name` is **not** in `Portfolio` (it depends on `stock_id` alone), so there is no partial dependency. Natural keys are enforced with `UNIQUE` constraints next to the surrogate PK.

## 3NF — no transitive dependency

| Removed dependency | Fix |
|---|---|
| `stock_id → sector_name → sector description` | New `Sectors` table; `Stocks.sector_id` is a foreign key |
| `stock_id → (current_price, previous_close) → day_change, day_change_percent` | Not stored. Computed in `vw_market_quotes` |
| `stock_id → (current_price, shares_outstanding) → market_cap` | Not stored. Computed in `vw_market_quotes` |
| `(user, holdings, prices) → portfolio value, P&L, net worth` | Not stored. Computed in `vw_portfolio_summary`, `vw_user_performance` |
| `ledger rows → running balance` | Not stored. `SUM() OVER (...)` in `vw_fund_statement` |
| `user_id → role_name` | `User_Roles` ⋈ `Roles` instead of a role string on `Users` |

### Functional dependencies (key relations)

```
Users:              user_id → name, email, phone, password_hash, cash_balance, account_status, ...
                    email → user_id                       (candidate key, UNIQUE)
Sectors:            sector_id → sector_name;  sector_name → sector_id
Stocks:             stock_id → symbol, company_name, sector_id, current_price, previous_close, ...
                    symbol → stock_id                     (candidate key, UNIQUE)
Orders:             order_id → user_id, stock_id, side, type, quantity, limit_price, status, ...
Transactions:       transaction_id → order_id, user_id, stock_id, quantity, price, charges, ...
                    order_id → transaction_id             (UNIQUE: 1:1 with executed orders)
Portfolio:          (user_id, stock_id) → total_quantity, average_buy_price
Fund_Transactions:  fund_txn_id → user_id, txn_type, direction, amount, reference_id, created_at
```

Every determinant is a candidate key, so the core relations are in **BCNF**. The SQL lab includes a live functional-dependency test (`symbol → company_name`, expect zero rows).

## Deliberate, justified redundancy

| Column | Why it is stored |
|---|---|
| `Transactions.realized_pnl` | Historical snapshot: the cost basis changes after later buys, so it cannot be recomputed later. |
| `Transactions.total_amount`, `charges`, `net_amount` | Contract-note values at execution time; brokerage rules may change. |
| `Users.cash_balance` | Fast reads for every order; kept honest by the ledger. `vw_cash_reconciliation` proves `cash_balance = SUM(ledger)` for every account. |
| `Stocks.high_52w / low_52w` | Maintained by trigger; derivable from history but needed on every quote. |

Each redundancy is protected by a constraint, trigger or reconciliation view, so it cannot silently drift.
