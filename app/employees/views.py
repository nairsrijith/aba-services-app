from flask import Blueprint, render_template, redirect, url_for, flash, request, abort
from app import db
from app.models import Activity, Employee, Designation, Intervention, Client, PayRate, PayStub, Invoice, PayStubItem
from sqlalchemy import or_
from datetime import date
import json
from app.employees.forms import AddEmployeeForm, UpdateEmployeeForm
from flask_login import login_required, current_user
from app.utils.email_utils import queue_email
from app.utils.settings_utils import get_org_settings
from app import app as flask_app
import os, re, datetime
from dateutil.relativedelta import relativedelta
from werkzeug.utils import secure_filename
import shutil, time, base64

employees_bp = Blueprint('employees', __name__, template_folder='templates')

# org values resolved per-request via get_org_settings()

def determine_user_type(position, current_user_type=None):
    """
    Helper function to determine user_type based on position.
    If current_user_type is 'super', it won't be changed.
    """
    if current_user_type == 'super':
        return 'super'
    
    if position == 'Administrator':
        return 'admin'
    elif position == 'Behaviour Analyst':
        return 'supervisor'
    else:  # Therapist
        return 'therapist'

@employees_bp.route('/add', methods=['GET', 'POST'])
@login_required
def add_employee():
    if current_user.is_authenticated and current_user.user_type in ["admin","super"]:
        form = AddEmployeeForm()
        form.position.choices = [(d.designation, d.designation) for d in Designation.query.all()]
        form.state.choices = [("AB", "Alberta"), ("BC", "British Columbia"), ("MB", "Manitoba"),
                            ("NB", "New Brunswick"), ("NL", "Newfoundland and Labrador"),
                            ("NS", "Nova Scotia"), ("ON", "Ontario"), ("PE", "Prince Edward Island"),
                            ("QC", "Quebec"), ("SK", "Saskatchewan"), ("NT", "Northwest Territories"),
                            ("NU", "Nunavut"), ("YT", "Yukon")]

        settings = get_org_settings()

        if form.validate_on_submit():
            try:
                # First check if an employee with this email already exists
                existing_employee = Employee.query.filter_by(email=form.email.data).first()
                if existing_employee:
                    flash('An employee with this email already exists.', 'danger')
                    return render_template('add_emp.html', form=form, org_name=settings['org_name'])

                # Set rba_number to None if position is not Behaviour Analyst
                rba_number = form.rba_number.data if form.position.data == 'Behaviour Analyst' else None
                
                # Validate RBA number requirement for Behaviour Analyst
                if form.position.data == 'Behaviour Analyst' and not rba_number:
                    form.rba_number.errors.append('RBA Number is required for Behaviour Analysts')
                    return render_template('add_emp.html', form=form, org_name=settings['org_name'])

                # Normalize phone number to digits-only before storing (DB column is String(10))
                normalized_cell = re.sub(r'\D', '', (form.cell.data or ''))

                # Set user_type based on position
                user_type = determine_user_type(form.position.data)
                
                new_employee = Employee(firstname=form.firstname.data.title(),
                                    lastname=form.lastname.data.title(),
                                    position=form.position.data.title(),
                                    rba_number=rba_number,
                                    email=form.email.data,
                                    cell=normalized_cell,
                                    address1=form.address1.data.title(),
                                    address2=form.address2.data.title(),
                                    city=form.city.data.title(),
                                    state=form.state.data,
                                    zipcode=form.zipcode.data.upper(),
                                    user_type=user_type,  # Set the user_type explicitly
                                    is_active=True,  # Employee record is active
                                    login_enabled=False,  # Login disabled until registration
                                    failed_attempt=-2,  # Start with -2 failed attempts
                                    locked_until=None)
                # Generate activation key for the new employee
                activation_key = new_employee.generate_activation_key()
                db.session.add(new_employee)
                db.session.flush()  # get new_employee.id before creating pay rate

                # Set default profile picture for the new employee from org logo (best-effort)
                try:
                    settings = get_org_settings()
                    logo_file_uri = settings.get('logo_file_uri')
                    logo_b64 = settings.get('logo_b64')
                    profile_folder = flask_app.config.get('PROFILE_PIC_FOLDER')
                    os.makedirs(profile_folder, exist_ok=True)
                    pic_filename = None
                    if logo_file_uri:
                        # strip file:// if present
                        src = logo_file_uri
                        if src.startswith('file://'):
                            src = src[7:]
                        if os.path.exists(src):
                            ext = src.rsplit('.', 1)[-1] if '.' in src else 'png'
                            pic_filename = f"user_{new_employee.id}_logo.{ext}"
                            dest = os.path.join(profile_folder, secure_filename(pic_filename))
                            try:
                                shutil.copyfile(src, dest)
                                new_employee.profile_pic = os.path.join('data', 'profile_pic', pic_filename).replace('\\', '/')
                            except Exception:
                                pic_filename = None
                    elif logo_b64:
                        # logo_b64 may be data:... base64 or plain base64
                        try:
                            data = logo_b64
                            if data.startswith('data:'):
                                header, data = data.split(',', 1)
                                # try to guess extension from header
                                if 'png' in header:
                                    ext = 'png'
                                elif 'jpeg' in header or 'jpg' in header:
                                    ext = 'jpg'
                                elif 'gif' in header:
                                    ext = 'gif'
                                else:
                                    ext = 'png'
                            else:
                                ext = 'png'
                            binary = base64.b64decode(data)
                            pic_filename = f"user_{new_employee.id}_logo.{ext}"
                            dest = os.path.join(profile_folder, secure_filename(pic_filename))
                            with open(dest, 'wb') as fh:
                                fh.write(binary)
                            new_employee.profile_pic = os.path.join('data', 'profile_pic', pic_filename).replace('\\', '/')
                        except Exception:
                            pic_filename = None
                except Exception:
                    # don't fail employee creation just because profile pic couldn't be set
                    pass

                # Add base pay rate for new employee (client_id=None means base rate)
                base_rate = form.basepay.data  # Default base rate, can be changed or set via form later
                base_payrate = PayRate(employee_id=new_employee.id, client_id=None, rate=base_rate, effective_date=date.today())
                db.session.add(base_payrate)
                
                db.session.commit()
                flash('Employee added successfully! Base pay rate set to CA${:.2f} effective {}. Send activation email from Users page.'.format(
                    base_rate, date.today().strftime('%Y-%m-%d')), 'success')
                return redirect(url_for('employees.list_employees'))
            except Exception as e:
                db.session.rollback()
                if 'employees_rba_number_key' in str(e):
                    form.rba_number.errors.append('This RBA Number is already in use')
                    settings = get_org_settings()
                    return render_template('add_emp.html', form=form, org_name=settings['org_name'])
                flash(f'Error adding employee: {str(e)}', 'danger')
                settings = get_org_settings()
                return render_template('add_emp.html', form=form, org_name=settings['org_name'])
        # For GET requests (or when the form isn't submitted/valid), render the add employee form
        settings = get_org_settings()
        return render_template('add_emp.html', form=form, org_name=settings['org_name'])
    else:
        abort(403)


@employees_bp.route('/deactivate/<int:employee_id>', methods=['POST'])
@login_required
def deactivate_employee(employee_id):
    if current_user.is_authenticated and current_user.user_type in ["admin","super"]:
        employee = Employee.query.get_or_404(employee_id)
        
        # Only allow deactivation if employee is not a supervisor for any active clients
        active_clients = Client.query.filter_by(supervisor_id=employee.id, is_active=True).all()
        if active_clients:
            flash('Cannot deactivate employee who is supervising active clients. Please reassign their clients first.', 'danger')
            return redirect(url_for('employees.list_employees'))

        employee.is_active = False

        # Clear and update authentication fields
        employee.password_hash = None  # Clear password to prevent login
        employee.activation_key = None  # Clear any existing activation key
        employee.locked_until = datetime.datetime.now() + relativedelta(years=1000)  # Lock until 1000 years from now
        employee.failed_attempt = -5  # Set to -5 failed attempts
        employee.login_enabled = False  # Disable login access
        # Note: is_active remains unchanged - employee record stays active
        
        db.session.commit()
        flash('Employee has been deactivated and login access removed.', 'success')
        return redirect(url_for('employees.list_employees'))
    else:
        abort(403)


@employees_bp.route('/reactivate/<int:employee_id>', methods=['POST'])
@login_required
def reactivate_employee(employee_id):
    if current_user.is_authenticated and current_user.user_type in ["admin","super"]:
        employee = Employee.query.get_or_404(employee_id)
        # Update user_type based on position
        employee.user_type = determine_user_type(employee.position, employee.user_type)

        # Set up for reactivation
        employee.password_hash = None  # Ensure password is cleared
        activation_key = employee.generate_activation_key()  # Generate new activation key
        employee.locked_until = None  # Clear any previous lock
        employee.failed_attempt = -2  # Reset failed attempts
        employee.is_active = True  # Set employee record as active
        employee.login_enabled = False  # Keep login disabled until re-registration completed
        
        db.session.commit()
        # Attempt to email activation key
        try:
            settings = get_org_settings()
            subject = f"{settings['org_name']} - Account Reactivation"
            body_text = render_template('email/activation_email.txt', firstname=employee.firstname, activation_key=activation_key, org_name=settings['org_name'])
            body_html = render_template('email/activation_email.html', firstname=employee.firstname, activation_key=activation_key, org_name=settings['org_name'])
            queue_email(subject=subject, recipients=employee.email, body_text=body_text, body_html=body_html)
            flash('Employee has been prepared for reactivation. Activation key emailed to user.', 'info')
        except Exception:
            flash(f'Employee has been prepared for reactivation. Please provide them with the activation code: {activation_key}', 'info')
        flash('Their account will be activated once they complete the registration process.', 'info')
        
        # Check if there's a next parameter to determine where to redirect
        next_url = request.args.get('next')
        if next_url:
            return redirect(next_url)
        return redirect(url_for('employees.list_employees'))
    else:
        abort(403)


@employees_bp.route('/list', methods=['GET', 'POST'])
@login_required
def list_employees():
    if current_user.is_authenticated and current_user.user_type in ["admin","super"]:
        # Respect the `show_inactive` toggle: when not set, only show active employees.
        show_inactive = request.args.get('show_inactive', '0')

        # Optional search query (search by first/last name or city)
        q = request.args.get('q', '')
        q = q.strip() if q is not None else ''

        query = Employee.query.filter(Employee.user_type != 'super')
        if show_inactive == '1':
            # include both active and inactive, active first
            query = query.order_by(Employee.is_active.desc(), Employee.firstname, Employee.lastname)
        else:
            # only active employees
            query = query.filter_by(is_active=True).order_by(Employee.firstname, Employee.lastname)

        if q:
            pattern = f"%{q}%"
            # case-insensitive search on firstname, lastname or city
            query = query.filter(
                or_(
                    Employee.firstname.ilike(pattern),
                    Employee.lastname.ilike(pattern),
                    Employee.city.ilike(pattern)
                )
            )

        employees = query.all()
        settings = get_org_settings()
        return render_template(
            'employee_cards.html',
            employees=employees,
            org_name=settings['org_name']
        )
    else:
        abort(403)


@employees_bp.route('/info/<int:employee_id>', methods=['GET'])
@login_required
def employee_info(employee_id):
    if not (current_user.is_authenticated and current_user.user_type in ["admin", "super"]):
        abort(403)

    employee = Employee.query.get_or_404(employee_id)
    today = date.today()
    current_month_index = today.year * 12 + today.month - 1
    month_starts = []
    for months_ago in range(11, -1, -1):
        year, month_index = divmod(current_month_index - months_ago, 12)
        month_starts.append(date(year, month_index + 1, 1))

    sessions = Intervention.query.filter(
        Intervention.employee_id == employee.id,
        Intervention.date >= month_starts[0],
        Intervention.date <= today
    ).order_by(Intervention.date.asc()).all()

    monthly_stats = {
        (month.year, month.month): {
            'sessions': 0,
            'hours': 0.0,
            'organization_income': 0.0,
            'employee_paid': 0.0
        }
        for month in month_starts
    }

    invoice_numbers = {
        intervention.invoice_number
        for intervention in sessions
        if intervention.invoiced and intervention.invoice_number
    }
    if invoice_numbers:
        invoices_by_number = {
            invoice.invoice_number: invoice
            for invoice in Invoice.query.filter(Invoice.invoice_number.in_(invoice_numbers)).all()
        }
        invoiced_session_amounts = {}
        for invoice in invoices_by_number.values():
            if not invoice.invoice_items:
                continue
            for item in json.loads(invoice.invoice_items):
                if item.get('type') == 'intervention' and item.get('intervention_id') is not None:
                    invoiced_session_amounts[
                        (invoice.invoice_number, int(item['intervention_id']))
                    ] = float(item.get('cost') or 0.0)
    else:
        invoices_by_number = {}
        invoiced_session_amounts = {}

    session_ids = [intervention.id for intervention in sessions]
    sessions_by_id = {intervention.id: intervention for intervention in sessions}
    client_ids = {intervention.client_id for intervention in sessions if intervention.client_id}
    clients_by_id = {
        client.id: client
        for client in Client.query.filter(Client.id.in_(client_ids)).all()
    } if client_ids else {}
    activity_categories = {
        activity.activity_name: activity.activity_category.lower()
        for activity in Activity.query.all()
    }
    if session_ids:
        paystub_items = PayStubItem.query.filter(
            PayStubItem.intervention_id.in_(session_ids)
        ).all()
    else:
        paystub_items = []

    for intervention in sessions:
        month_stat = monthly_stats.get((intervention.date.year, intervention.date.month))
        if not month_stat:
            continue

        duration = intervention.duration or 0.0
        month_stat['sessions'] += 1
        month_stat['hours'] += duration

        if intervention.invoiced and intervention.invoice_number:
            invoice_key = (intervention.invoice_number, intervention.id)
            if intervention.invoice_number not in invoices_by_number:
                continue
            if invoice_key in invoiced_session_amounts:
                session_income = invoiced_session_amounts[invoice_key]
            else:
                client = clients_by_id.get(intervention.client_id)
                category = activity_categories.get(intervention.intervention_type)
                if not client or category not in ('therapy', 'supervision'):
                    continue
                rate = client.cost_therapy if category == 'therapy' else client.cost_supervision
                session_income = duration * (rate or 0.0)
            month_stat['organization_income'] += session_income

    for item in paystub_items:
        intervention = sessions_by_id.get(item.intervention_id)
        if intervention:
            month_stat = monthly_stats.get((intervention.date.year, intervention.date.month))
            if month_stat:
                month_stat['employee_paid'] += item.amount or 0.0

    monthly_chart_data = {
        'labels': [month.strftime('%b') for month in month_starts],
        'session_counts': [
            monthly_stats[(month.year, month.month)]['sessions'] for month in month_starts
        ],
        'session_hours': [
            round(monthly_stats[(month.year, month.month)]['hours'], 2)
            for month in month_starts
        ],
        'organization_income': [
            round(monthly_stats[(month.year, month.month)]['organization_income'], 2)
            for month in month_starts
        ],
        'employee_paid': [
            round(monthly_stats[(month.year, month.month)]['employee_paid'], 2)
            for month in month_starts
        ]
    }

    return render_template(
        'employee_info.html',
        employee=employee,
        monthly_chart_data=monthly_chart_data,
        org_name=get_org_settings()['org_name']
    )


@employees_bp.route('/delete/<int:employee_id>', methods=['GET', 'POST'])
@login_required
def delete_employee(employee_id):
    if current_user.is_authenticated and current_user.user_type in ["admin","super"]:
        employee = Employee.query.get_or_404(employee_id)
        
        # Check for critical dependencies first
        
        # Check for interventions
        interventions = Intervention.query.filter_by(employee_id=employee.id).all()
        if interventions:
            flash('Cannot delete employee with associated interventions. Please reassign or delete interventions first.', 'danger')
            return redirect(url_for('employees.list_employees'))
        
        # Check for supervised clients
        clients = Client.query.filter_by(supervisor_id=employee.id).all()
        if clients:
            flash('Cannot delete employee who is a supervisor for clients. Please reassign clients to another supervisor.', 'danger')
            return redirect(url_for('employees.list_employees'))
            
        # Check for pay stubs
        pay_stubs = PayStub.query.filter_by(employee_id=employee.id).all()
        if pay_stubs:
            flash('Cannot delete employee with associated pay stubs. Please delete pay stubs first.', 'danger')
            return redirect(url_for('employees.list_employees'))
        # If no critical dependencies found, proceed with deletion
        try:
            # The employee deletion will automatically cascade to pay rates and user account
            db.session.delete(employee)
            db.session.commit()
            flash("Employee and all associated records deleted successfully.", 'success')
        except Exception as e:
            db.session.rollback()
            flash('Error deleting employee. Please try again.', 'danger')
        
        return redirect(url_for('employees.list_employees'))
    else:
        abort(403)


@employees_bp.route('/update/<int:employee_id>', methods=['GET', 'POST'])
@login_required
def update_employee(employee_id):
    # Permission check
    if not (current_user.is_authenticated and current_user.user_type in ["admin", "super"]):
        abort(403)

    employee = Employee.query.get_or_404(employee_id)
    form = UpdateEmployeeForm(obj=employee)
    form.employee_id.data = str(employee_id)
    form.position.choices = [(d.designation, d.designation) for d in Designation.query.all()]
    form.state.choices = [
        ("AB", "Alberta"), ("BC", "British Columbia"), ("MB", "Manitoba"),
        ("NB", "New Brunswick"), ("NL", "Newfoundland and Labrador"),
        ("NS", "Nova Scotia"), ("ON", "Ontario"), ("PE", "Prince Edward Island"),
        ("QC", "Quebec"), ("SK", "Saskatchewan"), ("NT", "Northwest Territories"),
        ("NU", "Nunavut"), ("YT", "Yukon")
    ]

    settings = get_org_settings()

    # Handle POST (form submission)
    if form.validate_on_submit():
        try:
            rba_number = form.rba_number.data if form.position.data == 'Behaviour Analyst' else None

            employee.firstname = form.firstname.data.title()
            employee.lastname = form.lastname.data.title()
            employee.position = form.position.data.title()
            employee.rba_number = rba_number
            previous_email = employee.email
            employee.email = form.email.data
            employee.cell = re.sub(r'\D', '', (form.cell.data or ''))
            employee.address1 = form.address1.data.title()
            employee.address2 = form.address2.data.title()
            employee.city = form.city.data.title()
            employee.state = form.state.data
            employee.zipcode = form.zipcode.data.upper()
            employee.user_type = determine_user_type(form.position.data, employee.user_type)

            db.session.commit()
            flash('Employee and associated user account updated successfully!', 'success')
            return redirect(url_for('employees.list_employees'))
        except Exception:
            db.session.rollback()
            flash('Error updating employee. Please check the form and try again.', 'danger')
            return render_template('update_emp.html', form=form, employee=employee, org_name=settings['org_name'])

    # For GET or when validation fails, render the update form
    return render_template('update_emp.html', form=form, employee=employee, org_name=settings['org_name'])


