-- =============================================================================
-- StockPulse — Sample data (9-table schema v3; runs on MySQL 8 and SQLite 3.35+)
--
-- Demo credentials
--   superadmin@stockpulse.com / Admin@123      (SUPER_ADMIN)
--   admin@stockpulse.com      / Admin@123      (ADMIN)
--   aravind@gmail.com         / Password@123   (investor, plus 9 more investors)
--
-- 260 trading days of OHLC candles and the cash ledger are generated afterwards
-- by database/setup_database.py (post-seed step).
-- =============================================================================

USE stock_portfolio_db;

-- 1. Users (RBAC role + self-FK assigner + scrypt password hashes) -----------
INSERT INTO Users (user_id, name, email, phone, password_hash, role, role_assigned_by, role_assigned_at, cash_balance, account_status, created_at) VALUES
(1,  'Super Administrator', 'superadmin@stockpulse.com',  '9800000001', 'scrypt:32768:8:1$qEohFtSbWikdWp0G$7a1b76313f5f0f4bb92728214331686d4a6c188b37ecc05dd43539b6f9db41b0eee383e6c00d3543a1e9c7bd8d0f36857f60a1d231f9d172206e96300d348f01', 'SUPER_ADMIN', NULL, '2026-01-01 09:00:00', 0.00,      'ACTIVE',    '2026-01-01 09:00:00'),
(2,  'Compliance Admin',    'admin@stockpulse.com',       '9800000002', 'scrypt:32768:8:1$qEohFtSbWikdWp0G$7a1b76313f5f0f4bb92728214331686d4a6c188b37ecc05dd43539b6f9db41b0eee383e6c00d3543a1e9c7bd8d0f36857f60a1d231f9d172206e96300d348f01', 'ADMIN',       1,    '2026-01-02 09:30:00', 0.00,      'ACTIVE',    '2026-01-02 09:30:00'),
(3,  'Aravind Sharma',      'aravind@gmail.com',          '9876543210', 'scrypt:32768:8:1$Sz98oCqOJ1F5fEvb$ac097edd489549aae61127840427f82bac53d2bde6a9463243b4516604b1dfd9e662c4d37d2e6e96aa9d6ba43a4d189426b5cfa50f5c136b232af0ca54eaa731', 'USER',        NULL, '2026-01-10 10:00:00', 145200.00, 'ACTIVE',    '2026-01-10 10:00:00'),
(4,  'Priya Nair',          'priya.nair@outlook.com',     '9876543211', 'scrypt:32768:8:1$Sz98oCqOJ1F5fEvb$ac097edd489549aae61127840427f82bac53d2bde6a9463243b4516604b1dfd9e662c4d37d2e6e96aa9d6ba43a4d189426b5cfa50f5c136b232af0ca54eaa731', 'USER',        NULL, '2026-01-12 11:30:00', 82500.00,  'ACTIVE',    '2026-01-12 11:30:00'),
(5,  'Rahul Verma',         'rahul.verma@gmail.com',      '9876543212', 'scrypt:32768:8:1$Sz98oCqOJ1F5fEvb$ac097edd489549aae61127840427f82bac53d2bde6a9463243b4516604b1dfd9e662c4d37d2e6e96aa9d6ba43a4d189426b5cfa50f5c136b232af0ca54eaa731', 'USER',        NULL, '2026-01-15 09:15:00', 94000.00,  'ACTIVE',    '2026-01-15 09:15:00'),
(6,  'Ananya Iyer',         'ananya.iyer@yahoo.com',      '9876543213', 'scrypt:32768:8:1$Sz98oCqOJ1F5fEvb$ac097edd489549aae61127840427f82bac53d2bde6a9463243b4516604b1dfd9e662c4d37d2e6e96aa9d6ba43a4d189426b5cfa50f5c136b232af0ca54eaa731', 'USER',        NULL, '2026-01-18 14:20:00', 120500.00, 'ACTIVE',    '2026-01-18 14:20:00'),
(7,  'Vikram Singh',        'vikram.singh@gmail.com',     '9876543214', 'scrypt:32768:8:1$Sz98oCqOJ1F5fEvb$ac097edd489549aae61127840427f82bac53d2bde6a9463243b4516604b1dfd9e662c4d37d2e6e96aa9d6ba43a4d189426b5cfa50f5c136b232af0ca54eaa731', 'USER',        NULL, '2026-01-20 16:45:00', 67000.00,  'ACTIVE',    '2026-01-20 16:45:00'),
(8,  'Sneha Patel',         'sneha.patel@rediffmail.com', '9876543215', 'scrypt:32768:8:1$Sz98oCqOJ1F5fEvb$ac097edd489549aae61127840427f82bac53d2bde6a9463243b4516604b1dfd9e662c4d37d2e6e96aa9d6ba43a4d189426b5cfa50f5c136b232af0ca54eaa731', 'USER',        NULL, '2026-01-22 12:10:00', 115000.00, 'ACTIVE',    '2026-01-22 12:10:00'),
(9,  'Rohan Kulkarni',      'rohan.k@gmail.com',          '9876543216', 'scrypt:32768:8:1$Sz98oCqOJ1F5fEvb$ac097edd489549aae61127840427f82bac53d2bde6a9463243b4516604b1dfd9e662c4d37d2e6e96aa9d6ba43a4d189426b5cfa50f5c136b232af0ca54eaa731', 'USER',        NULL, '2026-01-25 15:30:00', 78900.00,  'ACTIVE',    '2026-01-25 15:30:00'),
(10, 'Divya Menon',         'divya.menon@gmail.com',      '9876543217', 'scrypt:32768:8:1$Sz98oCqOJ1F5fEvb$ac097edd489549aae61127840427f82bac53d2bde6a9463243b4516604b1dfd9e662c4d37d2e6e96aa9d6ba43a4d189426b5cfa50f5c136b232af0ca54eaa731', 'USER',        NULL, '2026-01-28 10:40:00', 135000.00, 'ACTIVE',    '2026-01-28 10:40:00'),
(11, 'Karthik Raja',        'karthik.raja@zoho.com',      '9876543218', 'scrypt:32768:8:1$Sz98oCqOJ1F5fEvb$ac097edd489549aae61127840427f82bac53d2bde6a9463243b4516604b1dfd9e662c4d37d2e6e96aa9d6ba43a4d189426b5cfa50f5c136b232af0ca54eaa731', 'USER',        NULL, '2026-02-01 11:00:00', 99500.00,  'ACTIVE',    '2026-02-01 11:00:00'),
(12, 'Neha Gupta',          'neha.gupta@gmail.com',       '9876543219', 'scrypt:32768:8:1$Sz98oCqOJ1F5fEvb$ac097edd489549aae61127840427f82bac53d2bde6a9463243b4516604b1dfd9e662c4d37d2e6e96aa9d6ba43a4d189426b5cfa50f5c136b232af0ca54eaa731', 'USER',        NULL, '2026-02-05 13:25:00', 150000.00, 'SUSPENDED', '2026-02-05 13:25:00');

-- 2. Stocks (22 NSE equities; constrained sector_name) -------------------------
INSERT INTO Stocks (stock_id, symbol, company_name, sector_name, exchange, current_price, previous_close, day_open, day_high, day_low, high_52w, low_52w, volume, shares_outstanding, is_active) VALUES
(1,  'RELIANCE',   'Reliance Industries Limited',       'Energy & Petrochem',  'NSE', 2945.50,  2913.10,  2909.00,  2950.65,  2896.60,  3024.90, 2220.30, 4820300,  6766000000,  1),
(2,  'TCS',        'Tata Consultancy Services Ltd',     'Information Tech',    'NSE', 4180.25,  4196.05,  4181.70,  4197.10,  4168.45,  4254.75, 3313.00, 1925400,  3618000000,  1),
(3,  'INFY',       'Infosys Limited',                   'Information Tech',    'NSE', 1865.00,  1846.50,  1839.95,  1871.60,  1837.75,  1935.00, 1358.35, 6215000,  4151000000,  1),
(4,  'HDFCBANK',   'HDFC Bank Limited',                 'Banking & Finance',   'NSE', 1648.75,  1640.55,  1639.70,  1650.95,  1637.30,  1794.00, 1363.55, 9840200,  7600000000,  1),
(5,  'ICICIBANK',  'ICICI Bank Limited',                'Banking & Finance',   'NSE', 1232.10,  1217.50,  1216.75,  1238.45,  1214.80,  1257.80, 913.00,  7150400,  7030000000,  1),
(6,  'SBIN',       'State Bank of India',               'Banking & Finance',   'NSE', 815.40,   819.60,   817.80,   821.20,   810.70,   891.55,  555.25,  11450000, 8925000000,  1),
(7,  'BHARTIARTL', 'Bharti Airtel Limited',             'Telecommunications',  'NSE', 1540.00,  1517.90,  1518.85,  1544.60,  1509.90,  1610.00, 880.00,  3950000,  5980000000,  1),
(8,  'ITC',        'ITC Limited',                       'FMCG',                'NSE', 492.30,   489.15,   487.40,   494.90,   486.20,   514.90,  399.30,  8430000,  12500000000, 1),
(9,  'HINDUNILVR', 'Hindustan Unilever Limited',        'FMCG',                'NSE', 2725.00,  2743.70,  2735.90,  2740.25,  2718.05,  3035.00, 2172.05, 1420000,  2350000000,  1),
(10, 'LT',         'Larsen & Toubro Limited',           'Infrastructure',      'NSE', 3620.00,  3575.00,  3584.05,  3626.90,  3570.05,  3919.90, 2871.10, 2100500,  1375000000,  1),
(11, 'TATAMOTORS', 'Tata Motors Limited',               'Automobile',          'NSE', 980.50,   992.80,   993.90,   996.75,   976.85,   1179.05, 648.00,  7850000,  3680000000,  1),
(12, 'MARUTI',     'Maruti Suzuki India Limited',       'Automobile',          'NSE', 12450.00, 12340.00, 12296.85, 12466.15, 12271.90, 13680.00,9737.50, 430200,   314000000,   1),
(13, 'WIPRO',      'Wipro Limited',                     'Information Tech',    'NSE', 545.60,   543.50,   544.30,   547.30,   542.90,   564.00,  375.00,  5120000,  10450000000, 1),
(14, 'SUNPHARMA',  'Sun Pharmaceutical Industries Ltd', 'Healthcare & Pharma', 'NSE', 1790.00,  1775.00,  1776.20,  1795.85,  1771.75,  1835.00, 1110.00, 1870000,  2400000000,  1),
(15, 'BAJFINANCE', 'Bajaj Finance Limited',             'Financial Services',  'NSE', 7150.00,  7235.00,  7252.05,  7284.65,  7134.10,  8192.00, 6187.80, 1250000,  620000000,   1),
(16, 'TITAN',      'Titan Company Limited',             'Consumer Goods',      'NSE', 3480.00,  3454.50,  3456.55,  3492.60,  3437.95,  3886.95, 2925.00, 1105000,  888000000,   1),
(17, 'ADANIENT',   'Adani Enterprises Limited',         'Conglomerate',        'NSE', 2950.00,  2985.00,  2990.50,  2997.80,  2932.60,  3743.00, 2142.00, 2340000,  1150000000,  1),
(18, 'NTPC',       'NTPC Limited',                      'Power & Utilities',   'NSE', 412.80,   406.40,   405.15,   414.10,   403.20,   435.00,  231.25,  8900000,  9700000000,  1),
(19, 'ONGC',       'Oil and Natural Gas Corporation Ltd','Energy & Petrochem', 'NSE', 295.20,   297.00,   296.15,   297.15,   294.85,   344.75,  183.00,  9300000,  12580000000, 1),
(20, 'POWERGRID',  'Power Grid Corporation of India Ltd','Power & Utilities',  'NSE', 338.50,   334.30,   334.75,   340.15,   333.45,   366.25,  200.50,  6700000,  9300000000,  1),
(21, 'KOTAKBANK',  'Kotak Mahindra Bank Limited',       'Banking & Finance',   'NSE', 1785.00,  1775.50,  1780.85,  1789.60,  1772.90,  1925.00, 1543.85, 3120000,  1990000000,  1),
(22, 'ASIANPAINT', 'Asian Paints Limited',              'Consumer Goods',      'NSE', 2890.00,  2912.00,  2914.20,  2925.55,  2880.50,  3422.95, 2670.10, 1340000,  959000000,   1);

-- 3. Orders (22 executed market orders + open/cancelled/rejected limit orders) --
INSERT INTO Orders (order_id, user_id, stock_id, order_side, order_type, quantity, limit_price, status, executed_price, status_reason, placed_at, updated_at) VALUES
(1,  3, 1,  'BUY',  'MARKET', 15,  NULL,     'EXECUTED',  2850.00,  'Filled at market', '2026-01-15 10:15:20', '2026-01-15 10:15:20'),
(2,  3, 3,  'BUY',  'MARKET', 25,  NULL,     'EXECUTED',  1820.00,  'Filled at market', '2026-01-18 11:42:10', '2026-01-18 11:42:10'),
(3,  3, 4,  'BUY',  'MARKET', 20,  NULL,     'EXECUTED',  1620.00,  'Filled at market', '2026-01-20 14:05:00', '2026-01-20 14:05:00'),
(4,  3, 1,  'BUY',  'MARKET', 5,   NULL,     'EXECUTED',  2900.00,  'Filled at market', '2026-01-28 09:30:15', '2026-01-28 09:30:15'),
(5,  3, 3,  'SELL', 'MARKET', 5,   NULL,     'EXECUTED',  1860.00,  'Filled at market', '2026-02-02 13:20:45', '2026-02-02 13:20:45'),
(6,  4, 2,  'BUY',  'MARKET', 10,  NULL,     'EXECUTED',  4150.00,  'Filled at market', '2026-01-16 10:30:00', '2026-01-16 10:30:00'),
(7,  4, 5,  'BUY',  'MARKET', 30,  NULL,     'EXECUTED',  1210.00,  'Filled at market', '2026-01-22 12:15:30', '2026-01-22 12:15:30'),
(8,  4, 8,  'BUY',  'MARKET', 50,  NULL,     'EXECUTED',  485.00,   'Filled at market', '2026-01-25 15:10:00', '2026-01-25 15:10:00'),
(9,  4, 5,  'SELL', 'MARKET', 10,  NULL,     'EXECUTED',  1235.00,  'Filled at market', '2026-02-03 11:05:00', '2026-02-03 11:05:00'),
(10, 5, 6,  'BUY',  'MARKET', 60,  NULL,     'EXECUTED',  805.00,   'Filled at market', '2026-01-19 09:45:00', '2026-01-19 09:45:00'),
(11, 5, 11, 'BUY',  'MARKET', 40,  NULL,     'EXECUTED',  965.00,   'Filled at market', '2026-01-23 14:50:20', '2026-01-23 14:50:20'),
(12, 5, 18, 'BUY',  'MARKET', 50,  NULL,     'EXECUTED',  405.00,   'Filled at market', '2026-01-30 10:20:00', '2026-01-30 10:20:00'),
(13, 6, 7,  'BUY',  'MARKET', 25,  NULL,     'EXECUTED',  1510.00,  'Filled at market', '2026-01-21 11:15:00', '2026-01-21 11:15:00'),
(14, 6, 14, 'BUY',  'MARKET', 20,  NULL,     'EXECUTED',  1750.00,  'Filled at market', '2026-01-26 13:40:00', '2026-01-26 13:40:00'),
(15, 6, 16, 'BUY',  'MARKET', 10,  NULL,     'EXECUTED',  3420.00,  'Filled at market', '2026-02-01 15:00:00', '2026-02-01 15:00:00'),
(16, 7, 10, 'BUY',  'MARKET', 15,  NULL,     'EXECUTED',  3580.00,  'Filled at market', '2026-01-24 10:00:00', '2026-01-24 10:00:00'),
(17, 7, 19, 'BUY',  'MARKET', 100, NULL,     'EXECUTED',  290.00,   'Filled at market', '2026-01-27 12:30:00', '2026-01-27 12:30:00'),
(18, 7, 19, 'SELL', 'MARKET', 30,  NULL,     'EXECUTED',  298.00,   'Filled at market', '2026-02-04 14:15:00', '2026-02-04 14:15:00'),
(19, 8, 9,  'BUY',  'MARKET', 15,  NULL,     'EXECUTED',  2690.00,  'Filled at market', '2026-01-26 11:00:00', '2026-01-26 11:00:00'),
(20, 8, 12, 'BUY',  'MARKET', 3,   NULL,     'EXECUTED',  12300.00, 'Filled at market', '2026-01-29 14:20:00', '2026-01-29 14:20:00'),
(21, 9, 13, 'BUY',  'MARKET', 80,  NULL,     'EXECUTED',  538.00,   'Filled at market', '2026-01-28 10:45:00', '2026-01-28 10:45:00'),
(22, 9, 20, 'BUY',  'MARKET', 100, NULL,     'EXECUTED',  330.00,   'Filled at market', '2026-02-02 12:00:00', '2026-02-02 12:00:00'),
(23, 3, 2,  'BUY',  'LIMIT',  5,   4095.00,  'PENDING',   NULL,     'Waiting for price to reach limit', '2026-02-05 10:05:00', NULL),
(24, 4, 8,  'SELL', 'LIMIT',  20,  505.00,   'PENDING',   NULL,     'Waiting for price to reach limit', '2026-02-05 11:20:00', NULL),
(25, 5, 15, 'BUY',  'LIMIT',  4,   6950.00,  'PENDING',   NULL,     'Waiting for price to reach limit', '2026-02-05 12:45:00', NULL),
(26, 6, 12, 'BUY',  'LIMIT',  2,   11800.00, 'CANCELLED', NULL,     'Cancelled by investor',            '2026-02-03 09:50:00', '2026-02-04 10:10:00'),
(27, 7, 17, 'BUY',  'LIMIT',  10,  2500.00,  'REJECTED',  NULL,     'Insufficient funds at execution',  '2026-02-02 13:30:00', '2026-02-02 13:31:00');

-- 4. Trade book: charges = MIN(₹20, 0.03% of turnover) -------------------------
INSERT INTO Transactions (transaction_id, order_id, user_id, stock_id, transaction_type, quantity, price, total_amount, charges, net_amount, realized_pnl, transaction_date, transaction_time, transaction_status) VALUES
(1,  1,  3, 1,  'BUY',  15,  2850.00,  42750.00, 12.83, 42762.83, NULL,   '2026-01-15', '10:15:20', 'COMPLETED'),
(2,  2,  3, 3,  'BUY',  25,  1820.00,  45500.00, 13.65, 45513.65, NULL,   '2026-01-18', '11:42:10', 'COMPLETED'),
(3,  3,  3, 4,  'BUY',  20,  1620.00,  32400.00, 9.72,  32409.72, NULL,   '2026-01-20', '14:05:00', 'COMPLETED'),
(4,  4,  3, 1,  'BUY',  5,   2900.00,  14500.00, 4.35,  14504.35, NULL,   '2026-01-28', '09:30:15', 'COMPLETED'),
(5,  5,  3, 3,  'SELL', 5,   1860.00,  9300.00,  2.79,  9297.21,  200.00, '2026-02-02', '13:20:45', 'COMPLETED'),
(6,  6,  4, 2,  'BUY',  10,  4150.00,  41500.00, 12.45, 41512.45, NULL,   '2026-01-16', '10:30:00', 'COMPLETED'),
(7,  7,  4, 5,  'BUY',  30,  1210.00,  36300.00, 10.89, 36310.89, NULL,   '2026-01-22', '12:15:30', 'COMPLETED'),
(8,  8,  4, 8,  'BUY',  50,  485.00,   24250.00, 7.28,  24257.28, NULL,   '2026-01-25', '15:10:00', 'COMPLETED'),
(9,  9,  4, 5,  'SELL', 10,  1235.00,  12350.00, 3.71,  12346.29, 250.00, '2026-02-03', '11:05:00', 'COMPLETED'),
(10, 10, 5, 6,  'BUY',  60,  805.00,   48300.00, 14.49, 48314.49, NULL,   '2026-01-19', '09:45:00', 'COMPLETED'),
(11, 11, 5, 11, 'BUY',  40,  965.00,   38600.00, 11.58, 38611.58, NULL,   '2026-01-23', '14:50:20', 'COMPLETED'),
(12, 12, 5, 18, 'BUY',  50,  405.00,   20250.00, 6.08,  20256.08, NULL,   '2026-01-30', '10:20:00', 'COMPLETED'),
(13, 13, 6, 7,  'BUY',  25,  1510.00,  37750.00, 11.33, 37761.33, NULL,   '2026-01-21', '11:15:00', 'COMPLETED'),
(14, 14, 6, 14, 'BUY',  20,  1750.00,  35000.00, 10.50, 35010.50, NULL,   '2026-01-26', '13:40:00', 'COMPLETED'),
(15, 15, 6, 16, 'BUY',  10,  3420.00,  34200.00, 10.26, 34210.26, NULL,   '2026-02-01', '15:00:00', 'COMPLETED'),
(16, 16, 7, 10, 'BUY',  15,  3580.00,  53700.00, 16.11, 53716.11, NULL,   '2026-01-24', '10:00:00', 'COMPLETED'),
(17, 17, 7, 19, 'BUY',  100, 290.00,   29000.00, 8.70,  29008.70, NULL,   '2026-01-27', '12:30:00', 'COMPLETED'),
(18, 18, 7, 19, 'SELL', 30,  298.00,   8940.00,  2.68,  8937.32,  240.00, '2026-02-04', '14:15:00', 'COMPLETED'),
(19, 19, 8, 9,  'BUY',  15,  2690.00,  40350.00, 12.11, 40362.11, NULL,   '2026-01-26', '11:00:00', 'COMPLETED'),
(20, 20, 8, 12, 'BUY',  3,   12300.00, 36900.00, 11.07, 36911.07, NULL,   '2026-01-29', '14:20:00', 'COMPLETED'),
(21, 21, 9, 13, 'BUY',  80,  538.00,   43040.00, 12.91, 43052.91, NULL,   '2026-01-28', '10:45:00', 'COMPLETED'),
(22, 22, 9, 20, 'BUY',  100, 330.00,   33000.00, 9.90,  33009.90, NULL,   '2026-02-02', '12:00:00', 'COMPLETED');

-- 5. Portfolio (holdings + watchlist) -----------------------------------------
INSERT INTO Portfolio (portfolio_id, user_id, stock_id, total_quantity, average_buy_price, is_watchlisted, watchlisted_at, updated_at) VALUES
(1,  3, 1,  20,  2862.50,  0, NULL,                  '2026-01-28 09:30:15'),
(2,  3, 3,  20,  1820.00,  0, NULL,                  '2026-02-02 13:20:45'),
(3,  3, 4,  20,  1620.00,  0, NULL,                  '2026-01-20 14:05:00'),
(4,  4, 2,  10,  4150.00,  0, NULL,                  '2026-01-16 10:30:00'),
(5,  4, 5,  20,  1210.00,  0, NULL,                  '2026-02-03 11:05:00'),
(6,  4, 8,  50,  485.00,   0, NULL,                  '2026-01-25 15:10:00'),
(7,  5, 6,  60,  805.00,   0, NULL,                  '2026-01-19 09:45:00'),
(8,  5, 11, 40,  965.00,   0, NULL,                  '2026-01-23 14:50:20'),
(9,  5, 18, 50,  405.00,   0, NULL,                  '2026-01-30 10:20:00'),
(10, 6, 7,  25,  1510.00,  0, NULL,                  '2026-01-21 11:15:00'),
(11, 6, 14, 20,  1750.00,  0, NULL,                  '2026-01-26 13:40:00'),
(12, 6, 16, 10,  3420.00,  0, NULL,                  '2026-02-01 15:00:00'),
(13, 7, 10, 15,  3580.00,  0, NULL,                  '2026-01-24 10:00:00'),
(14, 7, 19, 70,  290.00,   0, NULL,                  '2026-02-04 14:15:00'),
(15, 8, 9,  15,  2690.00,  0, NULL,                  '2026-01-26 11:00:00'),
(16, 8, 12, 3,   12300.00, 0, NULL,                  '2026-01-29 14:20:00'),
(17, 9, 13, 80,  538.00,   0, NULL,                  '2026-01-28 10:45:00'),
(18, 9, 20, 100, 330.00,   0, NULL,                  '2026-02-02 12:00:00'),
(19, 3, 2,  0,   0.00,     1, '2026-01-12 12:00:00', '2026-01-12 12:00:00'),
(20, 3, 5,  0,   0.00,     1, '2026-01-14 15:20:00', '2026-01-14 15:20:00'),
(21, 3, 11, 0,   0.00,     1, '2026-01-20 09:40:00', '2026-01-20 09:40:00'),
(22, 3, 15, 0,   0.00,     1, '2026-01-25 14:10:00', '2026-01-25 14:10:00'),
(23, 3, 7,  0,   0.00,     1, '2026-01-26 10:00:00', '2026-01-26 10:00:00'),
(24, 3, 12, 0,   0.00,     1, '2026-01-27 11:30:00', '2026-01-27 11:30:00'),
(25, 4, 1,  0,   0.00,     1, '2026-01-15 11:30:00', '2026-01-15 11:30:00'),
(26, 4, 7,  0,   0.00,     1, '2026-01-20 16:00:00', '2026-01-20 16:00:00'),
(27, 5, 3,  0,   0.00,     1, '2026-01-18 10:00:00', '2026-01-18 10:00:00'),
(28, 5, 10, 0,   0.00,     1, '2026-01-22 13:15:00', '2026-01-22 13:15:00'),
(29, 6, 1,  0,   0.00,     1, '2026-01-19 14:45:00', '2026-01-19 14:45:00'),
(30, 6, 4,  0,   0.00,     1, '2026-01-24 16:30:00', '2026-01-24 16:30:00'),
(31, 7, 2,  0,   0.00,     1, '2026-01-21 09:30:00', '2026-01-21 09:30:00'),
(32, 8, 16, 0,   0.00,     1, '2026-01-27 10:15:00', '2026-01-27 10:15:00');

-- 6. Price alerts --------------------------------------------------------------
INSERT INTO Price_Alerts (alert_id, user_id, stock_id, alert_condition, target_price, status, triggered_price, is_read, created_at, triggered_at) VALUES
(1, 3, 2,  'BELOW', 4120.00, 'ACTIVE',    NULL,    0, '2026-02-05 09:40:00', NULL),
(2, 3, 11, 'ABOVE', 1000.00, 'ACTIVE',    NULL,    0, '2026-02-05 09:45:00', NULL),
(3, 4, 7,  'ABOVE', 1500.00, 'TRIGGERED', 1517.90, 1, '2026-02-01 10:00:00', '2026-02-04 11:12:00'),
(4, 5, 3,  'BELOW', 1800.00, 'ACTIVE',    NULL,    0, '2026-02-03 15:00:00', NULL);

-- 7. Unified Audit_Log (compliance trail + persisted config + login security) --
INSERT INTO Audit_Log (log_id, log_category, acting_user_id, affected_user_id, action, table_name, record_id, previous_value, new_value, description, email_attempted, portal, login_status, ip_address, user_agent, action_timestamp) VALUES
(1,  'AUDIT', 1,    2,    'ROLE_CHANGE',    'Users',                   2,    'USER',       'ADMIN',              'Super Admin promoted Compliance Admin to ADMIN', NULL, NULL, NULL, NULL, NULL, '2026-01-02 09:30:00'),
(2,  'AUDIT', 3,    3,    'BUY_ORDER',      'Transactions',            1,    NULL,         '15 shares @ 2850.00', 'Purchased 15 shares of RELIANCE',               NULL, NULL, NULL, NULL, NULL, '2026-01-15 10:15:20'),
(3,  'AUDIT', 3,    3,    'BUY_ORDER',      'Transactions',            2,    NULL,         '25 shares @ 1820.00', 'Purchased 25 shares of INFY',                   NULL, NULL, NULL, NULL, NULL, '2026-01-18 11:42:10'),
(4,  'AUDIT', 3,    3,    'SELL_ORDER',     'Transactions',            5,    'Shares: 25', 'Shares: 20',         'Sold 5 shares of INFY at 1860.00',              NULL, NULL, NULL, NULL, NULL, '2026-02-02 13:20:45'),
(5,  'AUDIT', 2,    NULL, 'PRICE_UPDATE',   'Stocks',                  1,    '2913.10',    '2945.50',            'Admin updated RELIANCE market price',           NULL, NULL, NULL, NULL, NULL, '2026-02-05 15:30:00'),
(6,  'AUDIT', 2,    NULL, 'PRICE_UPDATE',   'Stocks',                  2,    '4196.05',    '4180.25',            'Admin updated TCS market price',                NULL, NULL, NULL, NULL, NULL, '2026-02-05 15:30:00'),
(7,  'AUDIT', 2,    12,   'STATUS_CHANGE',  'Users',                   12,   'ACTIVE',     'SUSPENDED',          'KYC review pending: account suspended',         NULL, NULL, NULL, NULL, NULL, '2026-02-06 10:00:00'),
(8,  'AUDIT', NULL, NULL, 'SETTING_CHANGE', 'System:market_status',      NULL, NULL,         'OPEN',               'Initial market status',                         NULL, NULL, NULL, NULL, NULL, '2026-01-01 09:00:00'),
(9,  'AUDIT', NULL, NULL, 'SETTING_CHANGE', 'System:simulation_enabled', NULL, NULL,         '1',                  'Initial price simulation flag',                 NULL, NULL, NULL, NULL, NULL, '2026-01-01 09:00:00'),
(10, 'AUDIT', NULL, NULL, 'SETTING_CHANGE', 'System:schema_version',     NULL, NULL,         '3',                  '9-table schema v3 installed',                   NULL, NULL, NULL, NULL, NULL, '2026-01-01 09:00:00'),
(11, 'LOGIN', 3,    3,    'LOGIN_SUCCESS',  'Users',                   3,    NULL,         'SUCCESS',            'Signed in on INVESTOR portal',                  'aravind@gmail.com',      'INVESTOR', 'SUCCESS', '10.0.0.21', 'Chrome on Windows', '2026-02-05 09:31:00'),
(12, 'LOGIN', NULL, NULL, 'LOGIN_FAILED',   'Users',                   NULL, NULL,         'FAILED',             'Failed sign-in on ADMIN portal',                'unknown@hacker.io',      'ADMIN',    'FAILED',  '45.33.12.9', 'curl/8.0',         '2026-02-05 09:35:00'),
(13, 'LOGIN', 2,    2,    'LOGIN_SUCCESS',  'Users',                   2,    NULL,         'SUCCESS',            'Signed in on ADMIN portal',                     'admin@stockpulse.com',   'ADMIN',    'SUCCESS', '10.0.0.5',  'Edge on Windows',   '2026-02-05 15:20:00'),
(14, 'LOGIN', 4,    4,    'LOGIN_FAILED',   'Users',                   4,    NULL,         'FAILED',             'Failed sign-in on INVESTOR portal',             'priya.nair@outlook.com', 'INVESTOR', 'FAILED',  '10.0.0.34', 'Safari on iPhone',  '2026-02-05 11:02:00'),
(15, 'LOGIN', 4,    4,    'LOGIN_SUCCESS',  'Users',                   4,    NULL,         'SUCCESS',            'Signed in on INVESTOR portal',                  'priya.nair@outlook.com', 'INVESTOR', 'SUCCESS', '10.0.0.34', 'Safari on iPhone',  '2026-02-05 11:03:00');
