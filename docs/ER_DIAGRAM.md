# Entity-Relationship Diagram (9-Table Consolidated Schema v3)

Generated from the live foreign-key metadata (**Admin Console → Data Platform → Data Model** renders the interactive Chen-notation ER diagram alongside the relational schema views).

## 3-Member Table Ownership

- **Member 1 (Identity, Security & Cash Ledger):** `Users`, `Audit_Log`, `Fund_Transactions`
- **Member 2 (Market Universe, History & Alerts):** `Stocks`, `Stock_Price_History`, `Price_Alerts`
- **Member 3 (Trading & Portfolio):** `Orders`, `Transactions`, `Portfolio`

```mermaid
erDiagram
    Users ||--o{ Users : "role_assigned_by"
    Stocks ||--o{ Stock_Price_History : "stock_id"
    Stocks ||--o{ Orders : "stock_id"
    Users ||--o{ Orders : "user_id"
    Stocks ||--o{ Transactions : "stock_id"
    Users ||--o{ Transactions : "user_id"
    Orders ||--o| Transactions : "order_id"
    Stocks ||--o{ Portfolio : "stock_id"
    Users ||--o{ Portfolio : "user_id"
    Transactions ||--o{ Fund_Transactions : "reference_id"
    Users ||--o{ Fund_Transactions : "user_id"
    Stocks ||--o{ Price_Alerts : "stock_id"
    Users ||--o{ Price_Alerts : "user_id"
    Users ||--o{ Audit_Log : "affected_user_id"
    Users ||--o{ Audit_Log : "acting_user_id"
    Users {
        int user_id PK
        varchar email UK
        varchar reset_token_hash UK
        int role_assigned_by FK
    }
    Stocks {
        int stock_id PK
        varchar symbol UK
        enum sector_name
    }
    Stock_Price_History {
        int history_id PK
        int stock_id FK
    }
    Orders {
        int order_id PK
        int user_id FK
        int stock_id FK
    }
    Transactions {
        int transaction_id PK
        int order_id FK,UK
        int user_id FK
        int stock_id FK
    }
    Portfolio {
        int portfolio_id PK
        int user_id FK
        int stock_id FK
        tinyint is_watchlisted
    }
    Fund_Transactions {
        int fund_txn_id PK
        int user_id FK
        int reference_id FK
    }
    Price_Alerts {
        int alert_id PK
        int user_id FK
        int stock_id FK
    }
    Audit_Log {
        int log_id PK
        int acting_user_id FK
        int affected_user_id FK
    }
```

## Relationships

| Relationship | Foreign key | Cardinality | ON DELETE |
| --- | --- | --- | --- |
| Users → Users (self-FK) | `Users.role_assigned_by` → `Users.user_id` | 1 : N | SET NULL |
| Stocks → Stock_Price_History | `Stock_Price_History.stock_id` → `Stocks.stock_id` | 1 : N | CASCADE |
| Stocks → Orders | `Orders.stock_id` → `Stocks.stock_id` | 1 : N | RESTRICT |
| Users → Orders | `Orders.user_id` → `Users.user_id` | 1 : N | RESTRICT |
| Stocks → Transactions | `Transactions.stock_id` → `Stocks.stock_id` | 1 : N | RESTRICT |
| Users → Transactions | `Transactions.user_id` → `Users.user_id` | 1 : N | RESTRICT |
| Orders → Transactions | `Transactions.order_id` → `Orders.order_id` | 1 : 0..1 | RESTRICT |
| Stocks → Portfolio | `Portfolio.stock_id` → `Stocks.stock_id` | 1 : N | RESTRICT |
| Users → Portfolio | `Portfolio.user_id` → `Users.user_id` | 1 : N | CASCADE |
| Transactions → Fund_Transactions | `Fund_Transactions.reference_id` → `Transactions.transaction_id` | 1 : N | RESTRICT |
| Users → Fund_Transactions | `Fund_Transactions.user_id` → `Users.user_id` | 1 : N | RESTRICT |
| Stocks → Price_Alerts | `Price_Alerts.stock_id` → `Stocks.stock_id` | 1 : N | CASCADE |
| Users → Price_Alerts | `Price_Alerts.user_id` → `Users.user_id` | 1 : N | CASCADE |
| Users → Audit_Log | `Audit_Log.affected_user_id` → `Users.user_id` | 1 : N | SET NULL |
| Users → Audit_Log | `Audit_Log.acting_user_id` → `Users.user_id` | 1 : N | SET NULL |
