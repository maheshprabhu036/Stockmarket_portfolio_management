"""
Live market simulator.

Persistent settings (market_status, simulation_enabled, trading_date) live in
Audit_Log (action = 'SETTING_CHANGE', table_name = 'System:<key>'), while the
short 5-second tick cooldown lives in-process under a threading lock so polling
never spams database writes.
"""
import math
import random
import threading
import time
from datetime import date

from config import Config
from services.audit_service import log_action
from services.db import TransactionScope, execute_query

_rng = random.Random()
_sim_lock = threading.Lock()
_last_tick_at = 0.0


def get_setting(key, default=None):
    row = execute_query(
        "SELECT new_value FROM Audit_Log WHERE log_category = 'AUDIT' "
        "AND action = 'SETTING_CHANGE' AND table_name = %s ORDER BY log_id DESC LIMIT 1",
        (f"System:{key}",), fetch='one')
    return row['new_value'] if row else default


def set_setting(key, value, acting_user_id=None, tx=None):
    old = get_setting(key)
    log_action(acting_user_id, None, 'SETTING_CHANGE', f"System:{key}", None,
               f'{key} set to {value}', previous_value=old, new_value=str(value), tx=tx)


def market_state():
    return {
        'status': get_setting('market_status', 'OPEN'),
        'simulation': get_setting('simulation_enabled', '1') == '1',
        'trading_date': get_setting('trading_date', ''),
        'last_tick_at': _last_tick_at,
    }


def rollover_if_needed():
    """Start a new trading session when the calendar date changes."""
    today = date.today().isoformat()
    if get_setting('trading_date', '') == today:
        return False
    with _sim_lock:
        if get_setting('trading_date', '') == today:
            return False
        with TransactionScope() as tx:
            tx.execute("""UPDATE Stocks SET previous_close = current_price, day_open = current_price,
                                            day_high = current_price, day_low = current_price, volume = 0""")
            set_setting('trading_date', today, tx=tx)
    return True


def _round_tick(x):
    return round(round(x / Config.TICK_SIZE) * Config.TICK_SIZE, 2)


def maybe_tick(force=False):
    """Advance prices if the market is open and the tick interval has elapsed."""
    global _last_tick_at
    state = market_state()
    if not force and (state['status'] != 'OPEN' or not state['simulation']):
        return 0
    now = time.time()
    if not force and now - _last_tick_at < Config.MARKET_TICK_SECONDS:
        return 0
    rollover_if_needed()

    with _sim_lock:
        if not force and time.time() - _last_tick_at < Config.MARKET_TICK_SECONDS:
            return 0
        _last_tick_at = time.time()
        updated = []
        with TransactionScope(label='market_tick') as tx:
            market_move = _rng.gauss(0.00005, 0.0007)
            stocks = tx.execute("SELECT stock_id, current_price, previous_close, volume FROM Stocks WHERE is_active = 1").fetchall()
            for s in stocks:
                price, prev = float(s['current_price']), float(s['previous_close'])
                beta = 0.6 + (s['stock_id'] % 7) * 0.12
                pull = -0.015 * math.log(price / prev)
                r = beta * market_move + _rng.gauss(0, 0.0013) + pull
                new = _round_tick(min(prev * 1.09, max(prev * 0.91, price * (1 + r))))
                if new <= 0 or new == price:
                    continue
                vol = int(s['volume']) + _rng.randint(200, 6000) * (1 + int(abs(r) * 4000))
                tx.execute("UPDATE Stocks SET current_price = %s, volume = %s WHERE stock_id = %s", (new, vol, s['stock_id']))
                updated.append(s['stock_id'])

    if updated:
        from services.trade_service import match_pending_orders
        match_pending_orders(updated)
    return len(updated)


def set_market_status(status, acting_user_id):
    status = 'OPEN' if status == 'OPEN' else 'CLOSED'
    set_setting('market_status', status, acting_user_id)
    filled = 0
    if status == 'OPEN':
        rollover_if_needed()
        from services.trade_service import match_pending_orders
        filled = match_pending_orders()
    return filled


def set_simulation(enabled, acting_user_id):
    set_setting('simulation_enabled', '1' if enabled else '0', acting_user_id)
