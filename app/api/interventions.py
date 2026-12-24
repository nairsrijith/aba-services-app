from flask import request, jsonify, g
from . import api_bp, token_required
from app import db
from app.models import Client, Employee, Intervention, PayStubItem
from datetime import date, time, datetime


def _serialize_int(i: Intervention):
    return {
        'id': i.id,
        'client_id': i.client_id,
        'employee_id': i.employee_id,
        'intervention_type': i.intervention_type,
        'date': i.date.isoformat() if i.date else None,
        'start_time': i.start_time.strftime('%H:%M') if i.start_time else None,
        'end_time': i.end_time.strftime('%H:%M') if i.end_time else None,
        'duration': float(i.duration) if i.duration is not None else None,
        'invoiced': bool(i.invoiced),
        'invoice_number': i.invoice_number
    }


def _compute_duration(start_time, end_time):
    if end_time <= start_time:
        return None
    delta = datetime.combine(date.min, end_time) - datetime.combine(date.min, start_time)
    return round(delta.seconds / 3600.0, 2)


def _can_access_intervention(intervention, user):
    if user.user_type in ['admin', 'super']:
        return True
    if user.user_type == 'therapist':
        return intervention.employee_id == user.id
    if user.user_type == 'supervisor':
        return bool(intervention.client and intervention.client.supervisor_id == user.id)
    return False


def _can_assign_intervention(client, employee, user, current=None):
    if user.user_type in ['admin', 'super']:
        return True
    if user.user_type == 'therapist':
        return employee.id == user.id
    if user.user_type == 'supervisor':
        employee_is_assignable = (
            employee.id == user.id
            or (
                employee.is_active
                and employee.position in ['Therapist', 'Senior Therapist']
            )
            or (current is not None and employee.id == current.employee_id)
        )
        return client.supervisor_id == user.id and employee_is_assignable
    return False


@api_bp.route('/interventions', methods=['GET'])
@token_required
def list_interventions():
    query = Intervention.query
    if g.current_user.user_type == 'therapist':
        query = query.filter_by(employee_id=g.current_user.id)
    elif g.current_user.user_type == 'supervisor':
        query = query.join(Client).filter(Client.supervisor_id == g.current_user.id)
    elif g.current_user.user_type not in ['admin', 'super']:
        return jsonify({'error': 'access denied'}), 403
    items = query.order_by(Intervention.date.desc()).limit(200).all()
    return jsonify([_serialize_int(i) for i in items])


@api_bp.route('/interventions/<int:int_id>', methods=['GET'])
@token_required
def get_intervention(int_id):
    i = Intervention.query.get_or_404(int_id)
    if not _can_access_intervention(i, g.current_user):
        return jsonify({'error': 'access denied'}), 403
    return jsonify(_serialize_int(i))


@api_bp.route('/interventions', methods=['POST'])
@token_required
def create_intervention():
    data = request.get_json() or {}
    required = ['client_id', 'employee_id', 'intervention_type', 'date', 'start_time', 'end_time']
    for f in required:
        if f not in data:
            return jsonify({'error': f'missing field: {f}'}), 400

    try:
        d = date.fromisoformat(data.get('date'))
        st = time.fromisoformat(data.get('start_time'))
        et = time.fromisoformat(data.get('end_time'))
    except Exception:
        return jsonify({'error': 'date/time fields must be ISO format'}), 400

    duration = _compute_duration(st, et)
    if duration is None:
        return jsonify({'error': 'end_time must be later than start_time'}), 400

    try:
        employee_id = int(data.get('employee_id'))
        client_id = int(data.get('client_id'))
    except (TypeError, ValueError):
        return jsonify({'error': 'client_id and employee_id must be integers'}), 400
    employee = Employee.query.get(employee_id)
    client = Client.query.get(client_id)
    if not employee or not client or not employee.is_active or not client.is_active:
        return jsonify({'error': 'active client and employee are required'}), 400
    if not _can_assign_intervention(client, employee, g.current_user):
        return jsonify({'error': 'access denied'}), 403

    intervention_type = data.get('intervention_type')

    if Intervention.has_overlap(employee_id, d, st, et):
        return jsonify({'error': 'session overlap detected for this employee'}), 400

    i = Intervention(
        client_id=client_id,
        employee_id=employee_id,
        intervention_type=intervention_type,
        date=d,
        start_time=st,
        end_time=et,
        duration=duration,
        file_names='[]',
        invoiced=False,
        invoice_number=None
    )
    db.session.add(i)
    db.session.commit()
    return jsonify(_serialize_int(i)), 201


@api_bp.route('/interventions/<int:int_id>', methods=['PUT'])
@token_required
def update_intervention(int_id):
    i = Intervention.query.get_or_404(int_id)
    if not _can_access_intervention(i, g.current_user):
        return jsonify({'error': 'access denied'}), 403
    if i.invoiced or i.is_paid:
        return jsonify({'error': 'invoiced or paid interventions cannot be updated'}), 400

    data = request.get_json() or {}
    try:
        employee_id = int(data.get('employee_id', i.employee_id))
        client_id = int(data.get('client_id', i.client_id))
    except (TypeError, ValueError):
        return jsonify({'error': 'client_id and employee_id must be integers'}), 400
    employee = Employee.query.get(employee_id)
    client = Client.query.get(client_id)
    if not employee or not client:
        return jsonify({'error': 'client or employee not found'}), 400
    if (
        not _can_assign_intervention(client, employee, g.current_user, current=i)
        or (not employee.is_active and employee.id != i.employee_id)
        or (not client.is_active and client.id != i.client_id)
    ):
        return jsonify({'error': 'access denied'}), 403
    if 'invoice_number' in data and g.current_user.user_type not in ['admin', 'super']:
        return jsonify({'error': 'admin access required to assign invoices'}), 403

    i.employee_id = employee_id
    i.client_id = client_id
    if 'intervention_type' in data:
        i.intervention_type = data['intervention_type']
    if 'invoice_number' in data:
        i.invoice_number = data['invoice_number']

    if 'date' in data:
        try:
            i.date = date.fromisoformat(data.get('date'))
        except Exception:
            return jsonify({'error': 'date must be YYYY-MM-DD'}), 400

    if 'start_time' in data:
        try:
            i.start_time = time.fromisoformat(data.get('start_time'))
        except Exception:
            return jsonify({'error': 'start_time must be HH:MM format'}), 400

    if 'end_time' in data:
        try:
            i.end_time = time.fromisoformat(data.get('end_time'))
        except Exception:
            return jsonify({'error': 'end_time must be HH:MM format'}), 400

    duration = _compute_duration(i.start_time, i.end_time)
    if duration is None:
        return jsonify({'error': 'end_time must be later than start_time'}), 400
    i.duration = duration

    if Intervention.has_overlap(i.employee_id, i.date, i.start_time, i.end_time, exclude_id=i.id):
        return jsonify({'error': 'session overlap detected for this employee'}), 400

    db.session.commit()
    return jsonify(_serialize_int(i))


@api_bp.route('/interventions/<int:int_id>', methods=['DELETE'])
@token_required
def delete_intervention(int_id):
    i = Intervention.query.get_or_404(int_id)
    if not _can_access_intervention(i, g.current_user):
        return jsonify({'error': 'access denied'}), 403
    if i.invoiced or i.is_paid or PayStubItem.query.filter_by(intervention_id=i.id).first():
        return jsonify({'error': 'invoiced, paid, or paystub interventions cannot be deleted'}), 400
    db.session.delete(i)
    db.session.commit()
    return jsonify({'status': 'deleted'})
