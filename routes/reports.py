from datetime import date

from flask import Blueprint, Response, render_template, request, session

from services.auth_service import current_user, login_required
from services.market_service import get_quotes
from services.report_service import REPORT_TYPES, columns_for, generate_csv_report, get_report_data

reports_bp = Blueprint('reports', __name__)


def _args():
    rtype = request.args.get('type', 'all_transactions')
    return (rtype if rtype in REPORT_TYPES else 'all_transactions', request.args.get('start_date') or None,
            request.args.get('end_date') or None, request.args.get('stock_id', type=int))


@reports_bp.route('/reports')
@login_required
def index():
    rtype, start, end, stock_id = _args()
    report = get_report_data(session['user_id'], rtype, start, end, stock_id)
    return render_template('reports/index.html', report=report, report_types=REPORT_TYPES, columns=columns_for(rtype),
                           report_type=rtype, start_date=start, end_date=end, stock_id=stock_id,
                           stocks=get_quotes(include_inactive=True))


@reports_bp.route('/reports/export/csv')
@login_required
def export_csv():
    rtype, start, end, stock_id = _args()
    content = generate_csv_report(session['user_id'], rtype, start, end, stock_id)
    filename = f"stockpulse_{rtype}_{date.today().isoformat()}.csv"
    return Response('﻿' + content, mimetype='text/csv; charset=utf-8',
                    headers={'Content-Disposition': f'attachment; filename="{filename}"'})


@reports_bp.route('/reports/printable')
@login_required
def printable():
    rtype, start, end, stock_id = _args()
    report = get_report_data(session['user_id'], rtype, start, end, stock_id)
    return render_template('reports/printable.html', report=report, columns=columns_for(rtype), user=current_user(),
                           start_date=start, end_date=end, generated=date.today())
