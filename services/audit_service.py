"""Append-only unified Audit_Log service (audit trail, login attempts, persisted config)."""
from services.db import execute_query, execute_update


def _ip():
    try:
        from flask import has_request_context
        from services.security import client_ip
        return client_ip() if has_request_context() else None
    except Exception:
        return None


def log_action(acting_user_id, affected_user_id, action, table_name, record_id, description,
               previous_value=None, new_value=None, tx=None):
    """Write an audit row inside the caller's transaction when `tx` is given."""
    sql = """INSERT INTO Audit_Log (log_category, acting_user_id, affected_user_id, action, table_name,
                                    record_id, previous_value, new_value, description, ip_address)
             VALUES ('AUDIT', %s, %s, %s, %s, %s, %s, %s, %s, %s)"""
    params = (acting_user_id, affected_user_id, action, table_name, record_id,
              previous_value, new_value, description, _ip())
    if tx is not None:
        tx.execute(sql, params)
    else:
        execute_update(sql, params)


def log_login(user_id, email_attempted, portal, login_status, ip_address, user_agent, timestamp):
    """Write a login security attempt row into Audit_Log."""
    execute_update("""
        INSERT INTO Audit_Log (log_category, acting_user_id, affected_user_id, action, table_name,
                               record_id, new_value, description, email_attempted, portal,
                               login_status, ip_address, user_agent, action_timestamp)
        VALUES ('LOGIN', %s, %s, %s, 'Users', %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                   (user_id, user_id, f'LOGIN_{login_status}', user_id, login_status,
                    f"{login_status.title()} sign-in on {portal} portal",
                    email_attempted[:120], portal, login_status, ip_address, user_agent, timestamp))


def get_audit_logs(action=None, search=None, limit=50, offset=0):
    where, params = ["a.log_category = 'AUDIT'"], []
    if action and action != 'ALL':
        where.append("a.action = %s")
        params.append(action)
    if search:
        where.append("(a.description LIKE %s OR actor.email LIKE %s OR target.email LIKE %s)")
        like = f"%{search}%"
        params.extend([like, like, like])
    base = f"""
        FROM Audit_Log a
        LEFT JOIN Users actor  ON actor.user_id  = a.acting_user_id
        LEFT JOIN Users target ON target.user_id = a.affected_user_id
        WHERE {' AND '.join(where)}"""
    total = execute_query("SELECT COUNT(*) AS n " + base, params, fetch='one')['n']
    rows = execute_query(f"""
        SELECT a.log_id, a.action, a.table_name, a.record_id, a.previous_value, a.new_value,
               a.description, a.ip_address, a.action_timestamp,
               actor.name AS actor_name, actor.email AS actor_email,
               target.name AS target_name, target.email AS target_email
        {base}
        ORDER BY a.log_id DESC
        LIMIT %s OFFSET %s""", params + [int(limit), int(offset)])
    return rows, total


def get_audit_actions():
    return [r['action'] for r in execute_query(
        "SELECT DISTINCT action FROM Audit_Log WHERE log_category = 'AUDIT' ORDER BY action")]
