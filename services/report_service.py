"""Investor reports: on-screen, printable statement and CSV export."""
import csv
import io

from services.db import execute_query
from services.portfolio_service import get_holdings, get_portfolio_summary, get_user_transactions

REPORT_TYPES = {
    'all_transactions': 'Complete Trade Book',
    'buy_transactions': 'Buy Trades',
    'sell_transactions': 'Sell Trades',
    'portfolio_holdings': 'Portfolio Holdings',
    'profit_loss': 'Profit & Loss (Realised + Unrealised)',
    'stock_wise_investment': 'Stock-wise Investment',
    'fund_statement': 'Funds Ledger Statement',
}


def get_report_data(user_id, report_type='all_transactions', start_date=None, end_date=None, stock_id=None):
    if report_type not in REPORT_TYPES:
        report_type = 'all_transactions'
    summary = get_portfolio_summary(user_id)
    extra = {}

    if report_type in ('all_transactions', 'buy_transactions', 'sell_transactions'):
        tx_type = {'buy_transactions': 'BUY', 'sell_transactions': 'SELL'}.get(report_type)
        records = get_user_transactions(user_id, stock_id=stock_id, tx_type=tx_type, start_date=start_date, end_date=end_date)
        extra = {'gross': round(sum(r['total_amount'] for r in records), 2),
                 'charges': round(sum(r['charges'] for r in records), 2),
                 'realized': round(sum(r['realized_pnl'] or 0 for r in records), 2)}
    elif report_type == 'portfolio_holdings':
        records = [h for h in get_holdings(user_id) if not stock_id or h['stock_id'] == stock_id]
    elif report_type == 'profit_loss':
        # per-stock realised (closed) + unrealised (open) P&L in one query
        sql = """
            SELECT s.stock_id, s.symbol, s.company_name,
                   COALESCE(r.realized, 0) AS realized_pnl,
                   COALESCE(p.total_quantity, 0) AS open_quantity,
                   COALESCE(p.average_buy_price, 0) AS average_buy_price,
                   s.current_price,
                   ROUND(COALESCE(p.total_quantity * (s.current_price - p.average_buy_price), 0), 2) AS unrealized_pnl,
                   ROUND(COALESCE(r.realized, 0) + COALESCE(p.total_quantity * (s.current_price - p.average_buy_price), 0), 2) AS total_pnl,
                   COALESCE(r.charges, 0) AS charges
            FROM Stocks s
            LEFT JOIN (SELECT stock_id, SUM(COALESCE(realized_pnl, 0)) AS realized, SUM(charges) AS charges
                       FROM Transactions WHERE user_id = %s GROUP BY stock_id) r ON r.stock_id = s.stock_id
            LEFT JOIN Portfolio p ON p.stock_id = s.stock_id AND p.user_id = %s AND p.total_quantity > 0
            WHERE (r.stock_id IS NOT NULL OR p.portfolio_id IS NOT NULL)"""
        params = [user_id, user_id]
        if stock_id:
            sql += " AND s.stock_id = %s"
            params.append(stock_id)
        records = execute_query(sql + " ORDER BY total_pnl DESC", params)
        extra = {'realized': round(sum(r['realized_pnl'] for r in records), 2),
                 'unrealized': round(sum(r['unrealized_pnl'] for r in records), 2),
                 'charges': round(sum(r['charges'] for r in records), 2)}
    elif report_type == 'stock_wise_investment':
        sql = """SELECT symbol, company_name, sector, total_quantity, average_buy_price, current_price,
                        total_investment, current_value, profit_loss, profit_loss_percent,
                        ROUND(current_value * 100.0 / NULLIF((SELECT SUM(v2.current_value) FROM vw_portfolio_summary v2
                                                              WHERE v2.user_id = %s), 0), 2) AS weight_percent
                 FROM vw_portfolio_summary WHERE user_id = %s"""
        params = [user_id, user_id]
        if stock_id:
            sql += " AND stock_id = %s"
            params.append(stock_id)
        records = execute_query(sql + " ORDER BY total_investment DESC", params)
    else:  # fund_statement
        sql = "SELECT * FROM vw_fund_statement WHERE user_id = %s"
        params = [user_id]
        if start_date:
            sql += " AND created_at >= %s"
            params.append(start_date)
        if end_date:
            sql += " AND created_at <= %s"
            params.append(end_date + ' 23:59:59')
        records = execute_query(sql + " ORDER BY created_at, fund_txn_id", params)

    return {'title': REPORT_TYPES[report_type], 'report_type': report_type, 'records': records,
            'summary': summary, 'count': len(records), 'extra': extra}


def _safe(value):
    """Neutralise spreadsheet formula injection (=, +, -, @ at cell start)."""
    if isinstance(value, str) and value[:1] in ('=', '+', '-', '@', '\t', '\r'):
        return "'" + value
    return value


COLUMNS = {
    'trades': [('transaction_id', 'Trade ID'), ('order_id', 'Order ID'), ('transaction_date', 'Date'),
               ('transaction_time', 'Time'), ('symbol', 'Symbol'), ('company_name', 'Company'),
               ('transaction_type', 'Side'), ('quantity', 'Qty'), ('price', 'Price'), ('total_amount', 'Gross'),
               ('charges', 'Charges'), ('net_amount', 'Net Amount'), ('realized_pnl', 'Realised P&L')],
    'portfolio_holdings': [('symbol', 'Symbol'), ('company_name', 'Company'), ('sector', 'Sector'),
                           ('total_quantity', 'Qty'), ('average_buy_price', 'Avg Cost'), ('current_price', 'LTP'),
                           ('total_investment', 'Invested'), ('current_value', 'Current Value'),
                           ('profit_loss', 'P&L'), ('profit_loss_percent', 'P&L %'), ('day_pnl', "Day's P&L")],
    'profit_loss': [('symbol', 'Symbol'), ('company_name', 'Company'), ('open_quantity', 'Open Qty'),
                    ('average_buy_price', 'Avg Cost'), ('current_price', 'LTP'), ('realized_pnl', 'Realised P&L'),
                    ('unrealized_pnl', 'Unrealised P&L'), ('total_pnl', 'Total P&L'), ('charges', 'Charges')],
    'stock_wise_investment': [('symbol', 'Symbol'), ('company_name', 'Company'), ('sector', 'Sector'),
                              ('total_quantity', 'Qty'), ('average_buy_price', 'Avg Cost'), ('current_price', 'LTP'),
                              ('total_investment', 'Invested'), ('current_value', 'Value'), ('profit_loss', 'P&L'),
                              ('profit_loss_percent', 'Return %'), ('weight_percent', 'Weight %')],
    'fund_statement': [('fund_txn_id', 'Entry #'), ('created_at', 'Date/Time'), ('txn_type', 'Type'),
                       ('description', 'Description'), ('direction', 'Dr/Cr'), ('amount', 'Amount'),
                       ('running_balance', 'Balance')],
}


def columns_for(report_type):
    if report_type in ('all_transactions', 'buy_transactions', 'sell_transactions'):
        return COLUMNS['trades']
    return COLUMNS.get(report_type, COLUMNS['trades'])


def generate_csv_report(user_id, report_type='all_transactions', start_date=None, end_date=None, stock_id=None):
    report = get_report_data(user_id, report_type, start_date, end_date, stock_id)
    cols = columns_for(report['report_type'])
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow([label for _, label in cols])
    for r in report['records']:
        writer.writerow([_safe(r.get(key)) for key, _ in cols])
    return out.getvalue()
