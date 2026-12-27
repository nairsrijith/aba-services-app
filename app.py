from app import app, csrf, db
from app.models import (
    Activity, Client, Employee, Intervention, Invoice, InvoicePayment, PayStub, PayStubItem
)
from sqlalchemy import func, case, and_
from flask import render_template, redirect, url_for, flash, request, session, jsonify
from flask_login import login_user, logout_user, login_required, current_user
from app.forms import LoginForm, RegistrationForm, PasswordResetRequestForm, PasswordResetForm
from app.utils.two_factor import (
    verify_totp_code,
    build_otpauth_uri,
    generate_qr_code_base64,
    normalize_two_factor_setup_details,
)
from datetime import date, timedelta, datetime, time
from sqlalchemy import and_, extract
import json
import os
from types import SimpleNamespace

from gevent.pywsgi import WSGIServer

from app.utils.settings_utils import get_org_settings
from app.utils.email_utils import queue_email


# Register blueprints
from app.employees.views import employees_bp
app.register_blueprint(employees_bp, url_prefix='/employees')
from app.clients.views import clients_bp
app.register_blueprint(clients_bp, url_prefix='/clients')
from app.interventions.views import interventions_bp
app.register_blueprint(interventions_bp, url_prefix='/interventions')
from app.invoices.views import invoices_bp
app.register_blueprint(invoices_bp, url_prefix='/invoices')
# payroll blueprint (admin-only features: paystubs, payrates)
from app.payroll.views import payroll_bp
app.register_blueprint(payroll_bp, url_prefix='/payroll')
from app.mileage.views import mileage_bp
app.register_blueprint(mileage_bp, url_prefix='/mileage')
from app.users.views import users_bp
app.register_blueprint(users_bp, url_prefix='/users')
from app.manage.views import manage_bp
app.register_blueprint(manage_bp, url_prefix='/manage')
from app.reports.views import reports_bp
app.register_blueprint(reports_bp, url_prefix='/reports')
from app.error_pages.handlers import error_pages
app.register_blueprint(error_pages)
# API blueprint (mirrors web URLs under /api/...)
from app.api import api_bp
csrf.exempt(api_bp)
app.register_blueprint(api_bp, url_prefix='/api')


def get_date_ranges():
    today = date.today()
    # Current Month
    start_month = today.replace(day=1)
    end_month = (start_month + timedelta(days=32)).replace(day=1) - timedelta(days=1)
    # Last Month
    this_month = today.replace(day=1)
    start_prev_month = (this_month - timedelta(days=1)).replace(day=1)
    end_prev_month = (start_prev_month + timedelta(days=32)).replace(day=1) - timedelta(days=1)
    # Current Quarter
    quarter = (today.month - 1) // 3 + 1
    start_quarter = date(today.year, 3 * quarter - 2, 1)
    end_quarter = (start_quarter + timedelta(days=92)).replace(day=1) - timedelta(days=1)
    # Last Quarter
    prev_quarter = (today.month - 4) // 3 + 1
    start_prev_quarter = date(today.year, 3 * prev_quarter - 2, 1)
    end_prev_quarter = (start_prev_quarter + timedelta(days=92)).replace(day=1) - timedelta(days=1)
    # Current Year
    start_year = date(today.year, 1, 1)
    end_year = date(today.year, 12, 31)
    # Last Year
    start_prev_year = date(today.year - 1, 1, 1)
    end_prev_year = date(today.year - 1, 12, 31)

    return {
        'month': (start_month, end_month),
        'last month': (start_prev_month, end_prev_month),
        'quarter': (start_quarter, end_quarter),
        'last quarter': (start_prev_quarter, end_prev_quarter),
        'year': (start_year, end_year),
        'last year': (start_prev_year, end_prev_year)
    }


def get_session_stats(employee_email=None):
    today = date.today()
    
    # Calculate date ranges
    # Current week (Monday to Sunday)
    current_week_start = today - timedelta(days=today.weekday())
    current_week_end = current_week_start + timedelta(days=6)
    
    # Current month
    current_month_start = today.replace(day=1)
    next_month = today.replace(day=28) + timedelta(days=4)
    current_month_end = next_month - timedelta(days=next_month.day)
    
    # Year to date
    year_start = today.replace(month=1, day=1)
    
    # Last week
    last_week_start = current_week_start - timedelta(days=7)
    last_week_end = current_week_start - timedelta(days=1)
    
    # Last month
    last_month_end = current_month_start - timedelta(days=1)
    last_month_start = last_month_end.replace(day=1)
    
    # Last year
    last_year_start = date(today.year - 1, 1, 1)
    last_year_end = date(today.year - 1, 12, 31)
    
    # Base query
    query = db.session.query(
        func.count(Intervention.id).label('session_count'),
        func.sum(Intervention._duration).label('total_hours')  # Use the actual column name
    ).select_from(Intervention)
    
    if employee_email:
        query = query.join(Employee).filter(Employee.email == employee_email)
    
    # Function to get stats for a date range
    def get_stats_for_range(start_date, end_date):
        result = query.filter(Intervention.date.between(start_date, end_date)).first()
        return {
            'sessions': result.session_count or 0,
            'hours': float(result.total_hours or 0)
        }
    
    return {
        'current_week': get_stats_for_range(current_week_start, current_week_end),
        'current_month': get_stats_for_range(current_month_start, current_month_end),
        'year_to_date': get_stats_for_range(year_start, today),
        'last_week': get_stats_for_range(last_week_start, last_week_end),
        'last_month': get_stats_for_range(last_month_start, last_month_end),
        'last_year': get_stats_for_range(last_year_start, last_year_end)
    }


def get_monthly_session_chart_data(employee_email=None):
    today = date.today()
    current_month_index = today.year * 12 + today.month - 1
    month_starts = []
    for months_ago in range(11, -1, -1):
        year, month_index = divmod(current_month_index - months_ago, 12)
        month_starts.append(date(year, month_index + 1, 1))

    query = Intervention.query
    if employee_email:
        query = query.join(Employee).filter(Employee.email == employee_email)
    sessions = query.filter(
        Intervention.date >= month_starts[0],
        Intervention.date <= today
    ).all()

    monthly_stats = {
        (month.year, month.month): {
            'sessions': 0,
            'hours': 0.0,
            'employee_paid': 0.0
        }
        for month in month_starts
    }
    for intervention in sessions:
        month_stat = monthly_stats.get((intervention.date.year, intervention.date.month))
        if month_stat:
            month_stat['sessions'] += 1
            month_stat['hours'] += intervention.duration or 0.0

    session_ids = [intervention.id for intervention in sessions]
    sessions_by_id = {intervention.id: intervention for intervention in sessions}
    paystub_items = PayStubItem.query.filter(
        PayStubItem.intervention_id.in_(session_ids)
    ).all() if session_ids else []
    for item in paystub_items:
        intervention = sessions_by_id.get(item.intervention_id)
        if intervention:
            month_stat = monthly_stats.get((intervention.date.year, intervention.date.month))
            if month_stat:
                month_stat['employee_paid'] += item.amount or 0.0

    return {
        'labels': [month.strftime('%b') for month in month_starts],
        'session_counts': [
            monthly_stats[(month.year, month.month)]['sessions'] for month in month_starts
        ],
        'session_hours': [
            round(monthly_stats[(month.year, month.month)]['hours'], 2)
            for month in month_starts
        ],
        'employee_paid': [
            round(monthly_stats[(month.year, month.month)]['employee_paid'], 2)
            for month in month_starts
        ]
    }


def get_monthly_totals():
    today = date.today()
    start_date = date(today.year - 1, today.month, 1)  # 12 months ago
    
    # Subquery to get the total duration per invoice
    total_duration_per_invoice = db.session.query(
        Intervention.invoice_number,
        func.sum(Intervention._duration).label('total_duration')
    ).filter(Intervention.invoiced == True)\
     .group_by(Intervention.invoice_number)\
     .subquery()

    # Get paid amounts per invoice so partial payments are included in received totals.
    paid_amount_per_invoice = db.session.query(
        InvoicePayment.invoice_id.label('invoice_id'),
        func.coalesce(func.sum(InvoicePayment.amount), 0).label('paid_amount')
    ).group_by(InvoicePayment.invoice_id).subquery()

    # Get monthly data for the past 12 months based on intervention dates with prorated invoice amounts
    monthly_data = db.session.query(
        func.date_trunc('month', Intervention.date).label('month'),
        func.sum(
            case(
                (Intervention.invoiced == True,
                 (Intervention._duration / total_duration_per_invoice.c.total_duration) * Invoice.total_cost)
            , else_=0)
        ).label('total_invoiced'),
        func.sum(
            case(
                (Intervention.invoiced == True,
                 (Intervention._duration / total_duration_per_invoice.c.total_duration) * func.coalesce(paid_amount_per_invoice.c.paid_amount, 0))
            , else_=0)
        ).label('total_received')
    ).join(Invoice, Intervention.invoice_number == Invoice.invoice_number)\
     .outerjoin(paid_amount_per_invoice, Invoice.id == paid_amount_per_invoice.c.invoice_id)\
     .join(total_duration_per_invoice, Intervention.invoice_number == total_duration_per_invoice.c.invoice_number)\
     .filter(Intervention.date >= start_date)\
     .group_by('month')\
     .order_by('month').all()
    
    # Get monthly paystub totals based on intervention dates
    monthly_paystubs = db.session.query(
        func.date_trunc('month', Intervention.date).label('month'),
        func.sum(PayStubItem.amount).label('total_amount')
    ).join(PayStubItem, Intervention.id == PayStubItem.intervention_id)\
     .filter(Intervention.date >= start_date)\
     .group_by('month')\
     .order_by('month').all()
    
    # Initialize result lists
    labels = []
    total_invoices = []
    paid_invoices = []
    paystub_amounts = []
    earnings = []
    
    # Fill in the data for all months
    current = start_date
    while current <= today:
        month_str = current.strftime('%b %Y')
        labels.append(month_str)
        
        # Find invoice data for this month
        month_data = next((d for d in monthly_data if d.month.year == current.year and d.month.month == current.month), None)
        total_invoices.append(float(month_data.total_invoiced if month_data else 0))
        paid_amount = float(month_data.total_received if month_data else 0)
        paid_invoices.append(paid_amount)
        
        # Find paystub data for this month
        paystub_data = next((d for d in monthly_paystubs if d.month.year == current.year and d.month.month == current.month), None)
        paystub_amount = float(paystub_data.total_amount if paystub_data else 0)
        paystub_amounts.append(paystub_amount)
        
        # Calculate earnings (paid invoices - paystub amounts)
        earnings.append(paid_amount - paystub_amount)
        
        # Move to next month
        if current.month == 12:
            current = date(current.year + 1, 1, 1)
        else:
            current = date(current.year, current.month + 1, 1)
    
    return {
        'labels': labels,
        'total_invoices': total_invoices,
        'paid_invoices': paid_invoices,
        'paystub_amounts': paystub_amounts,
        'earnings': earnings
    }


def get_dashboard_monthly_charts(selected_year, selected_month):
    month_start = date(selected_year, selected_month, 1)
    if selected_month == 12:
        next_month = date(selected_year + 1, 1, 1)
    else:
        next_month = date(selected_year, selected_month + 1, 1)
    month_end = next_month - timedelta(days=1)
    invoice_is_issued = db.or_(Invoice.status.is_(None), Invoice.status != 'Draft')

    payments_by_invoice = db.session.query(
        InvoicePayment.invoice_id.label('invoice_id'),
        func.sum(InvoicePayment.amount).label('amount_received')
    ).group_by(InvoicePayment.invoice_id).subquery()

    received_expression = func.coalesce(payments_by_invoice.c.amount_received, 0)
    received = db.session.query(
        func.coalesce(func.sum(
            case(
                (received_expression > Invoice.total_cost, Invoice.total_cost),
                else_=received_expression
            )
        ), 0)
    ).outerjoin(
        payments_by_invoice, Invoice.id == payments_by_invoice.c.invoice_id
    ).filter(
        Invoice.invoiced_date.between(month_start, month_end),
        invoice_is_issued
    ).scalar()

    invoice_duration = db.session.query(
        Intervention.invoice_number.label('invoice_number'),
        func.sum(Intervention._duration).label('total_duration')
    ).filter(
        Intervention.invoiced.is_(True),
        Intervention.invoice_number.isnot(None)
    ).group_by(Intervention.invoice_number).subquery()

    allocated_invoice_amount = (
        Intervention._duration / invoice_duration.c.total_duration * Invoice.total_cost
    )
    allocated_received_amount = (
        Intervention._duration / invoice_duration.c.total_duration * received_expression
    )
    capped_received_expression = case(
        (received_expression > Invoice.total_cost, Invoice.total_cost),
        else_=received_expression
    )
    allocated_capped_received_amount = (
        Intervention._duration / invoice_duration.c.total_duration * capped_received_expression
    )

    financial_month_data = db.session.query(
        func.coalesce(func.sum(allocated_invoice_amount), 0).label('total_invoiced'),
        func.coalesce(func.sum(allocated_received_amount), 0).label('total_received'),
        func.coalesce(func.sum(case(
            (invoice_is_issued, allocated_invoice_amount),
            else_=0
        )), 0).label('issued_total_invoiced'),
        func.coalesce(func.sum(case(
            (invoice_is_issued, allocated_capped_received_amount),
            else_=0
        )), 0).label('issued_total_received')
    ).join(
        Invoice, Intervention.invoice_number == Invoice.invoice_number
    ).outerjoin(
        payments_by_invoice, Invoice.id == payments_by_invoice.c.invoice_id
    ).join(
        invoice_duration, Intervention.invoice_number == invoice_duration.c.invoice_number
    ).filter(
        Intervention.invoiced.is_(True),
        Intervention.date.between(month_start, month_end),
        invoice_duration.c.total_duration > 0
    ).first()

    total_invoiced = round(float(financial_month_data.issued_total_invoiced or 0), 2)
    received = round(float(financial_month_data.issued_total_received or 0), 2)

    financial_paid = db.session.query(
        func.coalesce(func.sum(PayStubItem.amount), 0)
    ).join(
        Intervention, Intervention.id == PayStubItem.intervention_id
    ).filter(
        Intervention.date.between(month_start, month_end)
    ).scalar()
    financial_received = round(float(financial_month_data.total_received or 0), 2)
    financial_paid = round(float(financial_paid or 0), 2)
    financial_earning = round(financial_received - financial_paid, 2)

    analyst_positions = ('Behaviour Analyst',)
    therapist_positions = ('Therapist', 'Senior Therapist')

    def get_employee_earners(positions):
        session_rows = db.session.query(
            Employee.id.label('employee_id'),
            Employee.firstname,
            Employee.lastname,
            Employee.is_active,
            Employee.profile_pic,
            Intervention.id.label('intervention_id'),
            Intervention.invoice_number,
            Intervention._duration.label('duration'),
            Invoice.invoice_items,
            Activity.activity_category,
            Client.cost_therapy,
            Client.cost_supervision
        ).join(
            Intervention, Intervention.employee_id == Employee.id
        ).join(
            Invoice, Intervention.invoice_number == Invoice.invoice_number
        ).join(
            invoice_duration, Intervention.invoice_number == invoice_duration.c.invoice_number
        ).outerjoin(
            Activity, Activity.activity_name == Intervention.intervention_type
        ).outerjoin(
            Client, Client.id == Intervention.client_id
        ).filter(
            Intervention.invoiced.is_(True),
            Intervention.date.between(month_start, month_end),
            invoice_duration.c.total_duration > 0,
            Employee.position.in_(positions),
            invoice_is_issued
        ).all()

        costs_by_invoice = {}
        earners_by_id = {}
        for row in session_rows:
            if row.invoice_number not in costs_by_invoice:
                costs_by_invoice[row.invoice_number] = {
                    int(item['intervention_id']): float(item.get('cost') or 0)
                    for item in (json.loads(row.invoice_items) if row.invoice_items else [])
                    if item.get('type') == 'intervention' and item.get('intervention_id') is not None
                }

            invoice_costs = costs_by_invoice[row.invoice_number]
            if row.intervention_id in invoice_costs:
                session_amount = invoice_costs[row.intervention_id]
            else:
                category = (row.activity_category or '').lower()
                if category == 'therapy':
                    rate = row.cost_therapy
                elif category == 'supervision':
                    rate = row.cost_supervision
                else:
                    rate = 0
                session_amount = float(row.duration or 0) * float(rate or 0)

            earner = earners_by_id.get(row.employee_id)
            if earner is None:
                earner = SimpleNamespace(
                    id=row.employee_id,
                    firstname=row.firstname,
                    lastname=row.lastname,
                    is_active=row.is_active,
                    profile_pic=row.profile_pic,
                    amount=0.0
                )
                earners_by_id[row.employee_id] = earner
            earner.amount += session_amount

        return sorted(
            earners_by_id.values(),
            key=lambda employee: employee.amount,
            reverse=True
        )[:5]

    def get_employee_payouts(positions):
        return db.session.query(
            Employee.id,
            Employee.firstname,
            Employee.lastname,
            Employee.is_active,
            Employee.profile_pic,
            func.sum(PayStubItem.amount).label('amount')
        ).join(
            PayStub, PayStub.employee_id == Employee.id
        ).join(
            PayStubItem, PayStubItem.paystub_id == PayStub.id
        ).join(
            Intervention, PayStubItem.intervention_id == Intervention.id
        ).filter(
            Intervention.date.between(month_start, month_end),
            Employee.position.in_(positions)
        ).group_by(
            Employee.id, Employee.firstname, Employee.lastname, Employee.is_active, Employee.profile_pic
        ).order_by(
            func.sum(PayStubItem.amount).desc()
        ).limit(5).all()

    analyst_earners = get_employee_earners(analyst_positions)
    therapist_earners = get_employee_earners(therapist_positions)
    analyst_payouts = get_employee_payouts(analyst_positions)
    therapist_payouts = get_employee_payouts(therapist_positions)

    def serialize_employees(rows):
        return [
            {
                'id': employee.id,
                'name': ' '.join(filter(None, [employee.firstname, employee.lastname])),
                'initials': (employee.firstname[:1] + (employee.lastname[:1] if employee.lastname else '')).upper(),
                'is_active': employee.is_active,
                'profile_pic': employee.profile_pic,
                'amount': round(float(employee.amount or 0), 2)
            }
            for employee in rows
        ]

    return {
        'total_invoiced': round(float(total_invoiced or 0), 2),
        'received': round(float(received or 0), 2),
        'financial_total_invoiced': round(float(financial_month_data.total_invoiced or 0), 2),
        'financial_received': financial_received,
        'financial_paid': financial_paid,
        'financial_earning': financial_earning,
        'top_analyst_earners': serialize_employees(analyst_earners),
        'top_therapist_earners': serialize_employees(therapist_earners),
        'top_analyst_payouts': serialize_employees(analyst_payouts),
        'top_therapist_payouts': serialize_employees(therapist_payouts)
    }


def _shift_chart_period(year, month, offset):
    month_index = year * 12 + month - 1 + offset
    shifted_year, shifted_month = divmod(month_index, 12)
    return shifted_year, shifted_month + 1


def _get_earliest_dashboard_chart_date(today):
    earliest_invoice_date = db.session.query(func.min(Invoice.invoiced_date)).scalar()
    earliest_intervention_date = db.session.query(func.min(Intervention.date)).scalar()
    earliest_chart_date = min(
        (value for value in [earliest_invoice_date, earliest_intervention_date] if value),
        default=today
    )
    return min(earliest_chart_date, today)


def get_dashboard_invoice_status_cards():
    sent_invoices = Invoice.query.filter(
        Invoice.status == 'Sent'
    ).order_by(
        Invoice.payby_date.asc().nullslast(),
        Invoice.invoice_number.asc()
    ).all()

    draft_invoices = Invoice.query.filter(
        Invoice.status == 'Draft'
    ).order_by(
        Invoice.invoice_number.desc()
    ).all()

    def serialize(invoices):
        items = []
        for invoice in invoices:
            pending_amount = invoice.pending_amount
            if invoice.status == 'Sent' and pending_amount <= 0:
                continue
            client = invoice.client
            items.append({
                'invoice_number': invoice.invoice_number,
                'client_name': ' '.join(filter(None, [client.firstname, client.lastname])) if client else '',
                'client_initials': (
                    (client.firstname[:1] if client else '')
                    + (client.lastname[:1] if client and client.lastname else '')
                ).upper(),
                'client_profile_pic': getattr(client, 'profile_pic', None),
                'is_active': getattr(client, 'is_active', True),
                'pending_amount': pending_amount,
                'due_date': invoice.payby_date.strftime('%Y-%m-%d') if invoice.payby_date else '',
            })
        return items

    return {
        'sent': serialize(sent_invoices),
        'draft': serialize(draft_invoices),
    }


@app.route('/')
def home():
    if not current_user.is_authenticated:
        return redirect(url_for('auth'))

    total_employees = Employee.query.filter(
        Employee.user_type != 'super',
        Employee.is_active.is_(True)
    ).count()
    total_clients = Client.query.filter(Client.is_active.is_(True)).count()
    user_interventions = Intervention.query.join(Employee).filter(Employee.email == current_user.email).count()

    # Get employee record for role-based stats
    employee = Employee.query.filter_by(email=current_user.email).first()

    # Initialize stats
    org_stats = None
    user_stats = None
    user_monthly_chart_data = None

    # Determine which stats to show based on user type and position
    show_org_stats = False
    show_user_stats = False

    if current_user.user_type in ['admin', 'super'] and employee.position == 'Administrator':
        # Admin/super with Administrator position - show only org stats
        show_org_stats = True
    elif current_user.user_type == 'admin' and employee.position in ['Therapist', 'Senior Therapist', 'Behaviour Analyst']:
        # Admin with other positions - show both org and personal stats
        show_org_stats = True
        show_user_stats = True
    else:
        # Regular users (therapists, supervisors) - show only personal stats
        show_user_stats = True

    # Get relevant statistics
    if show_org_stats:
        org_stats = get_session_stats()
    if show_user_stats:
        user_stats = get_session_stats(current_user.email)
        user_monthly_chart_data = get_monthly_session_chart_data(current_user.email)

    # Keep the existing historical financial chart available for all admin dashboards.
    monthly_data = get_monthly_totals()

    today = date.today()
    selected_month = today.month
    selected_year = today.year
    earliest_chart_date = _get_earliest_dashboard_chart_date(today)
    chart_years = range(today.year, earliest_chart_date.year - 1, -1)
    if current_user.user_type in ['admin', 'super']:
        try:
            requested_year = int(request.args.get('year', today.year))
            requested_month = int(request.args.get('month', today.month))
            period_step = request.args.get('period_step', type=int)
            if requested_month < 1 or requested_month > 12:
                raise ValueError
            if period_step not in (None, -1, 1):
                raise ValueError
            if period_step is not None:
                requested_year, requested_month = _shift_chart_period(
                    requested_year, requested_month, period_step
                )
            if requested_year < earliest_chart_date.year or requested_year > today.year:
                raise ValueError
            if (requested_year, requested_month) > (today.year, today.month):
                raise ValueError
            selected_year, selected_month = requested_year, requested_month
        except (TypeError, ValueError):
            flash('Invalid month or year selected. Showing the current month instead.', 'warning')
            selected_year, selected_month = today.year, today.month
        chart_month_data = get_dashboard_monthly_charts(selected_year, selected_month)
        invoice_status_cards = get_dashboard_invoice_status_cards()
    else:
        chart_month_data = None
        invoice_status_cards = None

    settings = get_org_settings()
    return render_template('home.html',
                        total_employees=total_employees,
                        total_clients=total_clients,
                        user_interventions=user_interventions,
                        org_stats=org_stats,
                        user_stats=user_stats,
                        user_monthly_chart_data=user_monthly_chart_data,
                        show_org_stats=show_org_stats,
                        show_user_stats=show_user_stats,
                        org_name=settings['org_name'],
                        org_address=settings['org_address'],
                        org_email=settings['org_email'],
                        org_phone=settings['org_phone'],
                        payment_email=settings['payment_email'],
                        monthly_labels=monthly_data['labels'],
                        monthly_paid_invoices=monthly_data['paid_invoices'],
                        monthly_total_invoices=monthly_data['total_invoices'],
                        monthly_paystubs=monthly_data['paystub_amounts'],
                        monthly_earnings=monthly_data['earnings'],
                        selected_month=selected_month,
                        selected_year=selected_year,
                        chart_current_month=today.month,
                        chart_current_year=today.year,
                        chart_min_year=earliest_chart_date.year,
                        chart_years=chart_years,
                        chart_month_data=chart_month_data,
                        invoice_status_cards=invoice_status_cards)


@app.route('/dashboard/monthly-chart-data')
@login_required
def dashboard_monthly_chart_data():
    if current_user.user_type not in ['admin', 'super']:
        return jsonify({'error': 'You do not have permission to view these charts.'}), 403

    today = date.today()
    earliest_chart_date = _get_earliest_dashboard_chart_date(today)
    try:
        selected_year = int(request.args.get('year', today.year))
        selected_month = int(request.args.get('month', today.month))
    except (TypeError, ValueError):
        return jsonify({'error': 'A valid month and year are required.'}), 400

    if (
        selected_year < earliest_chart_date.year
        or selected_year > today.year
        or selected_month < 1
        or selected_month > 12
        or (selected_year, selected_month) > (today.year, today.month)
    ):
        return jsonify({'error': 'The selected month and year are outside the available range.'}), 400

    chart_data = get_dashboard_monthly_charts(selected_year, selected_month)
    for ranking in (
        'top_analyst_earners',
        'top_therapist_earners',
        'top_analyst_payouts',
        'top_therapist_payouts',
    ):
        for employee in chart_data[ranking]:
            profile_pic = employee.pop('profile_pic', None)
            employee['profile_pic_url'] = (
                url_for('profile_pic', filename=profile_pic.split('/')[-1])
                if profile_pic else None
            )

    response = jsonify(chart_data)
    response.headers['Cache-Control'] = 'no-store'
    return response


@app.route('/logout')
@login_required
def logout():
    logout_user()
    flash('You have been logged out.', 'success')
    return redirect(url_for('home'))


@app.route('/auth', methods=['GET', 'POST'])
def auth():
    if current_user.is_authenticated:
        return redirect(url_for('home'))
    
    login_form = LoginForm()
    register_form = RegistrationForm()
    forgot_form = PasswordResetRequestForm()
    settings = get_org_settings()
    return render_template('auth.html', login_form=login_form, register_form=register_form, forgot_form=forgot_form, org_name=settings['org_name'])


@app.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('home'))

    form = LoginForm()
    register_form = RegistrationForm()  # For the auth template
    forgot_form = PasswordResetRequestForm()  # For the auth template
    if form.validate_on_submit():
        employee = Employee.query.filter_by(email=form.email.data.lower()).first()
        if not employee:
            flash('Your account is not registered. Contact Administrator.', 'danger')
            settings = get_org_settings()
            return render_template('auth.html', login_form=form, register_form=register_form, forgot_form=forgot_form, org_name=settings['org_name'])

        if not employee.login_enabled:
            flash('Your account has not been activated. Contact Administrator.', 'danger')
            settings = get_org_settings()
            return render_template('auth.html', login_form=form, register_form=register_form, forgot_form=forgot_form, org_name=settings['org_name'])

        if not employee.password_hash:
            flash('Your account password has not been set. Contact Administrator.', 'danger')
            settings = get_org_settings()
            return render_template('auth.html', login_form=form, register_form=register_form, forgot_form=forgot_form, org_name=settings['org_name'])

        if employee.failed_attempt == -2 and employee.user_type != 'super':
            flash("Your account has been locked out. Contact Administrator to unlock your account.", "danger")
            settings = get_org_settings()
            return render_template('auth.html', login_form=form, register_form=register_form, forgot_form=forgot_form, org_name=settings['org_name'])

        if not employee.check_password(form.password.data):
            # Only apply lockout logic for non-super users
            if employee.user_type != 'super':
                employee.failed_attempt = employee.failed_attempt - 1
                if employee.failed_attempt <= 0:
                    if not employee.locked_until:
                        employee.locked_until = datetime.now()
                    time_to_remain_locked = -(employee.failed_attempt - 1) * 15
                    employee.locked_until += timedelta(minutes=time_to_remain_locked)
                    remaining_time = employee.locked_until - datetime.now()
                    rem_min = int(remaining_time.total_seconds() / 60)
                    rem_sec = int(remaining_time.total_seconds() % 60)
                    flash(f"Wait for {rem_min} min and {rem_sec} sec for your account to unlock automatically or contact Administrator to unlock it immediately.", 'danger')
                else:
                    flash(f"Incorrect password! {employee.failed_attempt} remaining attempt(s).", 'danger')
            else:
                # Super admins get immediate feedback but no lockout
                flash(f"Incorrect password. Please try again.", 'danger')
            db.session.commit()
            settings = get_org_settings()
            return render_template('auth.html', login_form=form, register_form=register_form, forgot_form=forgot_form, org_name=settings['org_name'])

        if employee.locked_until and datetime.now() < employee.locked_until and employee.user_type != 'super':
            remaining_time = employee.locked_until - datetime.now()
            rem_min = int(remaining_time.total_seconds() / 60)
            rem_sec = int(remaining_time.total_seconds() % 60)
            flash(f"Wait for {rem_min} min and {rem_sec} sec for your account to unlock automatically or contact Administrator to unlock it immediately.", 'danger')
            settings = get_org_settings()
            return render_template('auth.html', login_form=form, register_form=register_form, forgot_form=forgot_form, org_name=settings['org_name'])

        employee.failed_attempt = 3
        employee.locked_until = None
        if employee.password_reset_key:
            employee.clear_password_reset_key()
        db.session.commit()

        # Store user ID and next page in session for 2FA flow
        session['temp_user_id'] = employee.id
        session['temp_user_next'] = request.args.get('next') or url_for('home')
        
        if employee.two_factor_enabled:
            # User has 2FA already enabled - they need to verify
            return redirect(url_for('login') + '?require_2fa=1')
        else:
            # User needs to set up 2FA - redirect to login with setup flag
            return redirect(url_for('login') + '?require_2fa_setup=1')

        if next_page is None or not next_page.startswith('/'):
            next_page = url_for('home')
        return redirect(next_page)

    settings = get_org_settings()
    
    # Check for 2FA flow flags in URL
    require_2fa = request.args.get('require_2fa')
    require_2fa_setup = request.args.get('require_2fa_setup')
    two_factor_qr_image = None
    two_factor_secret = None
    
    if require_2fa_setup and session.get('temp_user_id'):
        # Generate QR code for 2FA setup
        temp_employee = Employee.query.get(session.get('temp_user_id'))
        if temp_employee:
            secret = temp_employee.ensure_two_factor_secret()
            db.session.commit()  # Persist the secret
            qr_uri = build_otpauth_uri(temp_employee.email, secret, 'ABA Services')
            two_factor_qr_image = generate_qr_code_base64(qr_uri)
            two_factor_secret = secret
    
    return render_template('auth.html', 
        login_form=form, 
        register_form=register_form, 
        forgot_form=forgot_form, 
        org_name=settings['org_name'],
        require_two_factor=require_2fa,
        require_2fa_setup=require_2fa_setup,
        two_factor_qr_image=two_factor_qr_image,
        two_factor_secret=two_factor_secret)


@app.route('/api/verify-2fa', methods=['POST'])
def api_verify_2fa():
    """API endpoint for 2FA code verification during login."""
    if current_user.is_authenticated:
        return jsonify({'status': 'error', 'message': 'Already logged in'}), 400

    user_id = session.get('temp_user_id')
    next_page = session.get('temp_user_next') or url_for('home')
    
    if not user_id:
        return jsonify({'status': 'error', 'message': 'Session expired'}), 400

    employee = Employee.query.get(user_id)
    if not employee or not employee.two_factor_enabled:
        return jsonify({'status': 'error', 'message': 'Invalid 2FA state'}), 400

    code = request.form.get('two_factor_code', '').strip()
    if not code or not verify_totp_code(employee.two_factor_secret, code):
        return jsonify({'status': 'error', 'message': 'Invalid code'}), 400

    # Code is valid - complete login
    session.pop('temp_user_id', None)
    session.pop('temp_user_next', None)
    login_user(employee)
    return jsonify({'status': 'success', 'message': 'Login successful', 'redirect': next_page})


@app.route('/api/setup-2fa', methods=['POST'])
def api_setup_2fa():
    """API endpoint for 2FA setup during mandatory setup flow."""
    if current_user.is_authenticated:
        return jsonify({'status': 'error', 'message': 'Already logged in'}), 400

    user_id = session.get('temp_user_id')
    next_page = session.get('temp_user_next') or url_for('home')
    
    if not user_id:
        return jsonify({'status': 'error', 'message': 'Session expired'}), 400

    employee = Employee.query.get(user_id)
    if not employee:
        return jsonify({'status': 'error', 'message': 'User not found'}), 400

    try:
        authenticator_app, device_name = normalize_two_factor_setup_details(
            request.form.get('two_factor_authenticator_app'),
            request.form.get('two_factor_device_name'),
        )
    except ValueError as error:
        return jsonify({'status': 'error', 'message': str(error)}), 400

    code = request.form.get('two_factor_code', '').strip()
    if not code or not verify_totp_code(employee.two_factor_secret, code):
        return jsonify({'status': 'error', 'message': 'Invalid code'}), 400

    # Code is valid - enable 2FA and complete login
    employee.enable_two_factor()
    employee.two_factor_authenticator_app = authenticator_app
    employee.two_factor_device_name = device_name
    db.session.commit()
    session.pop('temp_user_id', None)
    session.pop('temp_user_next', None)
    login_user(employee)
    return jsonify({'status': 'success', 'message': '2FA enabled', 'redirect': next_page})


@app.route('/verify-2fa', methods=['POST'])
def verify_2fa():
    """Legacy redirect for backwards compatibility."""
    return redirect(url_for('login'))


@app.route('/cancel-2fa', methods=['GET'])
def cancel_2fa():
    """Cancel 2FA setup/verification and return to login."""
    session.pop('temp_user_id', None)
    session.pop('temp_user_next', None)
    return redirect(url_for('login'))


@app.route('/register', methods=['GET', 'POST'])
def register():
    if current_user.is_authenticated:
        return redirect(url_for('home'))
    
    login_form = LoginForm()  # For the auth template
    form = RegistrationForm()
    forgot_form = PasswordResetRequestForm()  # For the auth template

    if request.method == 'POST':
        employee = Employee.query.filter_by(email=form.email.data).first()
        if employee:
            if not employee.password_hash:
                # Check activation key
                if not employee.activation_key or employee.activation_key != form.activation_key.data:
                    flash('Invalid activation key. Please check the key provided by your administrator.', 'danger')
                    settings = get_org_settings()
                    return render_template('auth.html', login_form=login_form, register_form=form, forgot_form=forgot_form, org_name=settings['org_name'])
                
                # First time setting up password
                employee.email = form.email.data
                employee.set_password(form.password.data)
                employee.locked_until = None
                employee.failed_attempt = 3
                employee.login_enabled = True  # Enable login access
                # Clear the activation key after successful registration
                employee.activation_key = None
                db.session.commit()
                flash('Account registration complete.', 'success')
                return redirect(url_for('auth'))
            else:
                flash('This account is already registered. Use the login page instead.', 'danger')
                settings = get_org_settings()
                return render_template('auth.html', login_form=login_form, register_form=form, forgot_form=forgot_form, org_name=settings['org_name'])
        else:
            flash('This email is not recognized. You must be an employee to register.', 'danger')
            settings = get_org_settings()
            return render_template('auth.html', login_form=login_form, register_form=form, forgot_form=forgot_form, org_name=settings['org_name'])
    settings = get_org_settings()
    return render_template('auth.html', login_form=login_form, register_form=form, forgot_form=forgot_form, org_name=settings['org_name'])


@app.route('/forgot-password', methods=['GET', 'POST'])
def forgot_password():
    """Handle password reset request"""
    if current_user.is_authenticated:
        return redirect(url_for('home'))
    
    login_form = LoginForm()  # For the auth template
    register_form = RegistrationForm()  # For the auth template
    form = PasswordResetRequestForm()
    settings = get_org_settings()
    
    if form.validate_on_submit():
        employee = Employee.query.filter_by(email=form.email.data.lower()).first()
        
        if employee and employee.password_hash:
            # Generate password reset key
            reset_key = employee.generate_password_reset_key()
            db.session.commit()
            
            # Build reset link
            reset_url = url_for('reset_password', token=reset_key, _external=True)
            
            # Send email with reset link
            try:
                body_text = render_template('email/password_reset_email.txt', firstname=employee.firstname, reset_url=reset_url, org_name=settings['org_name'])
                body_html = render_template('email/password_reset_email.html', firstname=employee.firstname, reset_url=reset_url, org_name=settings['org_name'])
                queue_email(
                    subject='Password Reset Request',
                    recipients=[employee.email],
                    body_text=body_text,
                    body_html=body_html
                )
            except Exception as e:
                flash(f'Error sending email: {str(e)}', 'danger')
                return render_template('auth.html', login_form=login_form, register_form=register_form, forgot_form=form, org_name=settings['org_name'])
            
            flash('A password reset link has been sent to your email. Please check your email.', 'success')
            return redirect(url_for('auth'))
        else:
            # Don't reveal whether email exists for security reasons
            flash('If an account exists with that email address, you will receive a password reset link.', 'info')
            return redirect(url_for('auth'))
    
    return render_template('auth.html', login_form=login_form, register_form=register_form, forgot_form=form, org_name=settings['org_name'])


@app.route('/reset-password/<token>', methods=['GET', 'POST'])
def reset_password(token):
    """Handle password reset completion"""
    if current_user.is_authenticated:
        return redirect(url_for('home'))
    
    # Find employee with this reset token
    employee = Employee.query.filter_by(password_reset_key=token).first()
    
    if not employee:
        flash('Invalid or expired password reset link.', 'danger')
        return redirect(url_for('auth'))
    
    # Check if reset key has expired (24 hours)
    if employee.is_password_reset_expired(expiry_hours=24):
        flash('This password reset link has expired. Please request a new one.', 'danger')
        employee.clear_password_reset_key()
        db.session.commit()
        return redirect(url_for('auth') + '?tab=forgot')
    
    form = PasswordResetForm()
    settings = get_org_settings()
    
    if form.validate_on_submit():
        # Set new password
        employee.set_password(form.new_password.data)
        # Clear the reset key after successful reset
        employee.clear_password_reset_key()
        # Ensure login is enabled
        if not employee.login_enabled:
            employee.login_enabled = True
        db.session.commit()
        
        flash('Your password has been reset successfully. Please log in with your new password.', 'success')
        return redirect(url_for('login'))
    
    return render_template('reset_password.html', form=form, org_name=settings['org_name'], email=employee.email)


if __name__ == '__main__':
    # Development only
    # app.run(debug=True, host='0.0.0.0', port=int("8080"))
    
    # Production: Use a production WSGI server
    http_server = WSGIServer(('0.0.0.0', 8080), app)
    http_server.serve_forever()
