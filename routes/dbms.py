"""Data platform (admin only): data model, schema browser, query console, data integrity, transaction health."""
from flask import Blueprint, jsonify, render_template, request, session

from services import dbms_lab
from services.audit_service import log_action
from services.auth_service import admin_required
from services.db import QueryRejected, run_readonly_query

dbms_bp = Blueprint('dbms', __name__, url_prefix='/admin/dbms')


@dbms_bp.route('/')
@admin_required
def overview():
    schema = dbms_lab.get_schema()
    import json
    return render_template('dbms/overview.html', schema=schema, stats=dbms_lab.get_db_stats(schema),
                           er_full=dbms_lab.er_diagram(schema), er_keys=dbms_lab.er_diagram(schema, keys_only=True),
                           chen_er=json.dumps(dbms_lab.chen_er_diagram(schema)))


@dbms_bp.route('/diagram')
@admin_required
def diagram():
    ctx = dbms_lab.diagram_context()
    return render_template('diagram.html', layout_template='_admin.html', **ctx)


@dbms_bp.route('/schema')
@admin_required
def schema():
    tables = dbms_lab.get_schema()
    selected = request.args.get('table') or (tables[0]['name'] if tables else None)
    return render_template('dbms/schema.html', tables=tables, selected=selected)


@dbms_bp.route('/objects')
@admin_required
def objects():
    return render_template('dbms/objects.html', objs=dbms_lab.get_db_objects())


@dbms_bp.route('/sql')
@admin_required
def sql_lab():
    return render_template('dbms/sql_lab.html', gallery=dbms_lab.gallery(), selected=request.args.get('q'))


@dbms_bp.route('/run', methods=['POST'])
@admin_required
def run():
    data = request.get_json(silent=True) or {}
    explain = bool(data.get('explain'))
    try:
        if data.get('query_id'):
            res = dbms_lab.run_gallery_query(data['query_id'], with_explain=explain)
            if res is None:
                return jsonify({'success': False, 'message': 'Unknown query.'}), 404
        else:
            sql = (data.get('sql') or '')[:5000]
            res = dbms_lab.explain(sql) if explain else run_readonly_query(sql)
            log_action(session['user_id'], None, 'SQL_CONSOLE', 'Query_Console', None, sql[:500])
        return jsonify({'success': True, **res})
    except QueryRejected as exc:
        return jsonify({'success': False, 'message': str(exc)}), 400
    except Exception as exc:
        return jsonify({'success': False, 'message': f'{exc.__class__.__name__}: {exc}'}), 400


@dbms_bp.route('/integrity')
@admin_required
def integrity():
    return render_template('dbms/integrity.html', checks=dbms_lab.run_integrity_checks())


@dbms_bp.route('/acid')
@admin_required
def acid():
    return render_template('dbms/acid.html', demos=list(dbms_lab.DEMOS.keys()))


@dbms_bp.route('/acid/<demo>', methods=['POST'])
@admin_required
def acid_run(demo):
    fn = dbms_lab.DEMOS.get(demo)
    if not fn:
        return jsonify({'success': False, 'message': 'Unknown check.'}), 404
    try:
        return jsonify({'success': True, **fn()})
    except Exception as exc:
        return jsonify({'success': False, 'message': f'{exc.__class__.__name__}: {exc}'}), 500
