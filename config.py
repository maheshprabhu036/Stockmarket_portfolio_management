"""
StockPulse configuration.

All values can be overridden with environment variables (or a .env file).
"""
import os
import secrets
from datetime import timedelta

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

try:  # optional .env support
    from dotenv import load_dotenv
    load_dotenv(os.path.join(BASE_DIR, '.env'))
except Exception:  # pragma: no cover - dotenv is optional
    pass


def _bool(name, default):
    val = os.environ.get(name)
    if val is None:
        return default
    return val.strip().lower() in ('1', 'true', 'yes', 'on')


def _load_secret_key():
    """
    Use SECRET_KEY from the environment. Otherwise generate a random key once
    and persist it to instance/.secret_key so sessions survive restarts.
    (The old code shipped a hard-coded default key, which lets anyone forge
    session cookies and log in as any user, including the super admin.)
    """
    env_key = os.environ.get('SECRET_KEY')
    if env_key:
        return env_key
    instance_dir = os.path.join(BASE_DIR, 'instance')
    os.makedirs(instance_dir, exist_ok=True)
    key_path = os.path.join(instance_dir, '.secret_key')
    if os.path.exists(key_path):
        with open(key_path, 'r', encoding='utf-8') as f:
            key = f.read().strip()
            if key:
                return key
    key = secrets.token_hex(32)
    with open(key_path, 'w', encoding='utf-8') as f:
        f.write(key)
    return key


class Config:
    SECRET_KEY = _load_secret_key()

    # 'auto' tries MySQL first and falls back to SQLite; 'mysql' or 'sqlite' forces one.
    DB_ENGINE = os.environ.get('DB_ENGINE', 'auto').lower()

    MYSQL_HOST = os.environ.get('MYSQL_HOST', 'localhost')
    MYSQL_PORT = int(os.environ.get('MYSQL_PORT', 3306))
    MYSQL_USER = os.environ.get('MYSQL_USER', 'root')
    MYSQL_PASSWORD = os.environ.get('MYSQL_PASSWORD', '')
    MYSQL_DB = os.environ.get('MYSQL_DB', 'stock_portfolio_db')

    SQLITE_PATH = os.environ.get('SQLITE_PATH', os.path.join(BASE_DIR, 'instance', 'stockpulse.db'))

    # Trading rules
    INITIAL_CASH_BALANCE = 100000.00      # ₹1,00,000 welcome paper-trading funds
    BROKERAGE_RATE = 0.0003               # 0.03 % of turnover ...
    BROKERAGE_CAP = 20.00                 # ... capped at ₹20 per executed order
    MAX_ORDER_QUANTITY = 100000
    MAX_DEPOSIT = 1000000.00              # ₹10 lakh per deposit request
    TICK_SIZE = 0.05                      # NSE equity tick size

    # Live market simulator (prices move only while the market is OPEN)
    MARKET_TICK_SECONDS = float(os.environ.get('MARKET_TICK_SECONDS', 4))

    # Security
    MAX_FAILED_LOGINS = 5
    LOCKOUT_MINUTES = 15
    RESET_TOKEN_MINUTES = 15
    PASSWORD_MIN_LENGTH = 8

    # Presentation / lab conveniences. Turn DEMO_MODE off for any real deployment:
    # it shows demo credentials on the login pages and shows password-reset
    # links on screen instead of e-mailing them.
    DEMO_MODE = _bool('DEMO_MODE', True)

    SQL_CONSOLE_ROW_LIMIT = 500
    ITEMS_PER_PAGE = 25

    # Session cookie hardening
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = 'Lax'
    SESSION_COOKIE_SECURE = _bool('SESSION_COOKIE_SECURE', False)  # set True behind HTTPS
    PERMANENT_SESSION_LIFETIME = timedelta(hours=2)
    MAX_CONTENT_LENGTH = 1 * 1024 * 1024
