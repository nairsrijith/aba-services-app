from app import db, login_manager
import os
from werkzeug.security import generate_password_hash, check_password_hash
from flask_login import UserMixin
from datetime import date, datetime, timedelta
import json, string, secrets
from app.utils.two_factor import generate_totp_secret

@login_manager.user_loader
def load_user(user_id):
    try:
        user = Employee.query.get(int(user_id))
    except Exception:
        return None

    # If user record doesn't exist, or login is disabled, or account inactive -> treat as anonymous
    if not user:
        return None

    # If login is explicitly disabled or employee marked inactive, don't load the user
    if not getattr(user, 'login_enabled', False) or not getattr(user, 'is_active', True):
        return None

    # If account is locked until a future time, don't load
    if getattr(user, 'locked_until', None):
        try:
            if user.locked_until > datetime.utcnow():
                return None
        except Exception:
            # If locked_until is not a datetime for some reason, ignore and continue
            pass

    return user


class Activity(db.Model):
    __tablename__ = 'activities'
    activity_name = db.Column(db.String(51), primary_key=True)
    activity_category = db.Column(db.String(51), nullable=False)


class Designation(db.Model):
    __tablename__ = 'designations'
    designation = db.Column(db.String(51), primary_key=True)


class Employee(db.Model, UserMixin):
    __tablename__ = 'employees'
    id = db.Column(db.Integer, primary_key=True)
    firstname = db.Column(db.String(51), nullable=False)
    lastname = db.Column(db.String(51))
    position = db.Column(db.String(51), db.ForeignKey('designations.designation'), nullable=False)
    rba_number = db.Column(db.String(25), nullable=True, unique=True)
    email = db.Column(db.String(120), unique=True, index=True, nullable=False)
    cell = db.Column(db.String(10), nullable=False)
    address1 = db.Column(db.String(120))
    address2 = db.Column(db.String(120))
    city = db.Column(db.String(51))
    state = db.Column(db.String(2))
    zipcode = db.Column(db.String(6))
    is_active = db.Column(db.Boolean, nullable=True, default=True)  # Controls if employee record is active in the system
    
    # User authentication fields
    password_hash = db.Column(db.String(200), nullable=True)
    user_type = db.Column(db.String(51), default='therapist', nullable=False)  # super, admin, supervisor, therapist
    login_enabled = db.Column(db.Boolean, nullable=False, default=False)  # Controls if user can log in
    locked_until = db.Column(db.DateTime, default=None)
    failed_attempt = db.Column(db.Integer, default=-2, nullable=False)
    activation_key = db.Column(db.String(16), nullable=True, default=None)
    password_reset_key = db.Column(db.String(64), nullable=True, default=None)  # For password reset requests
    password_reset_requested_at = db.Column(db.DateTime, nullable=True, default=None)  # Timestamp when reset was requested
    two_factor_enabled = db.Column(db.Boolean, nullable=False, default=False)
    two_factor_secret = db.Column(db.String(64), nullable=True, default=None)
    two_factor_authenticator_app = db.Column(db.String(80), nullable=True)
    two_factor_device_name = db.Column(db.String(80), nullable=True)
    theme_preference = db.Column(db.String(10), nullable=False, default='system')
    color_scheme_preference = db.Column(db.String(30), nullable=False, default='blue')
    # Profile picture path stored as a relative path under the project (e.g. 'data/profile_pic/filename.png')
    profile_pic = db.Column(db.String(255), nullable=True)

    designation = db.relationship('Designation', backref='employees')
    pay_rates = db.relationship('PayRate', backref='employee', cascade='all, delete-orphan')

    def __init__(self, firstname, lastname, position, rba_number, email, cell, 
                 password=None, user_type='therapist', address1=None, address2=None, 
                 city=None, state=None, zipcode=None, is_active=True, failed_attempt=-2,
                 locked_until=None, login_enabled=False):
        self.firstname = firstname
        self.lastname = lastname
        self.position = position
        self.rba_number = rba_number
        self.email = email
        self.cell = cell
        self.address1 = address1
        self.address2 = address2
        self.city = city
        self.state = state
        self.zipcode = zipcode
        self.is_active = is_active
        self.user_type = user_type
        self.failed_attempt = failed_attempt
        self.locked_until = locked_until
        self.login_enabled = login_enabled
        if password:
            self.set_password(password)
            
    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)
        
    def generate_activation_key(self, length: int = 12, num_lowercase=3, num_uppercase=3, num_digits=3):
        """
        Generates a cryptographically secure activation key with specific character counts.

        Args:
            length (int): The total length of the key. Must be at least num_lower + num_upper + num_digits.
            num_lower (int): The minimum number of lowercase letters.
            num_upper (int): The minimum number of uppercase letters.
            num_digits (int): The minimum number of digits.

        Returns:
            str: A randomly generated activation key.
        
        Raises:
            ValueError: If the total length is too short to meet the minimum character counts.

        The method sets `self.activation_key` and returns the generated key. It does
        not commit the session — callers should commit when ready.
        """

        if length < (num_lowercase + num_uppercase + num_digits):
            raise ValueError("Total length is too short for the specified character requirements")
        
        lowercase = ''.join(secrets.choice(string.ascii_lowercase) for _ in range(num_lowercase))
        uppercase = ''.join(secrets.choice(string.ascii_uppercase) for _ in range(num_uppercase))
        digits = ''.join(secrets.choice(string.digits) for _ in range(num_digits))

        remaining_length = length - (num_lowercase + num_uppercase + num_digits)

        if remaining_length > 0:
            all_possible_characters = string.ascii_lowercase + string.ascii_uppercase + string.digits
            remaining = ''.join(secrets.choice(all_possible_characters) for _ in range(remaining_length))
            all_characters = lowercase + uppercase + digits + remaining
        else:
            all_characters = lowercase + uppercase + digits

        character_list = list(all_characters)
        secrets.SystemRandom().shuffle(character_list)

        key = ''.join(character_list)
        self.activation_key = key
        return key
        
    def generate_password_reset_key(self, length: int = 32):
        """
        Generates a cryptographically secure password reset key.
        
        Args:
            length (int): The total length of the key. Default is 32.
        
        Returns:
            str: A randomly generated password reset key.
        
        The method sets `self.password_reset_key` and `self.password_reset_requested_at` 
        and returns the generated key. It does not commit the session — callers should 
        commit when ready.
        """
        import secrets
        key = secrets.token_urlsafe(length)
        self.password_reset_key = key
        self.password_reset_requested_at = datetime.utcnow()
        return key
    
    def is_password_reset_expired(self, expiry_hours: int = 24):
        """
        Check if the password reset key has expired.
        
        Args:
            expiry_hours (int): Number of hours before reset link expires. Default is 24.
        
        Returns:
            bool: True if reset key is expired or not set, False otherwise.
        """
        if not self.password_reset_key or not self.password_reset_requested_at:
            return True
        
        expiry_time = self.password_reset_requested_at + timedelta(hours=expiry_hours)
        return datetime.utcnow() > expiry_time
    
    def clear_password_reset_key(self):
        """
        Clear the password reset key after successful reset.
        """
        self.password_reset_key = None
        self.password_reset_requested_at = None

    def ensure_two_factor_secret(self):
        if not self.two_factor_secret:
            self.two_factor_secret = generate_totp_secret()
        return self.two_factor_secret

    def enable_two_factor(self):
        self.ensure_two_factor_secret()
        self.two_factor_enabled = True

    def disable_two_factor(self):
        self.two_factor_enabled = False
        self.two_factor_secret = None
        self.two_factor_authenticator_app = None
        self.two_factor_device_name = None
        
    @staticmethod
    def create_super_admin(email, password):
        """
        Creates a super admin employee
        """
        # Get or create Administrator designation
        admin_designation = Designation.query.filter_by(designation="Administrator").first()
        if not admin_designation:
            admin_designation = Designation(designation="Administrator")
            db.session.add(admin_designation)
            db.session.flush()

        # Create employee record with admin privileges
        super_admin = Employee(
            firstname="System",
            lastname="Administrator",
            position="Administrator",
            rba_number=None,
            email=email,
            cell='0000000000',
            password=password,
            user_type='super',
            address1='System',
            city='System',
            state='ON',
            zipcode='000000',
            is_active=True,
            login_enabled=True
        )
        db.session.add(super_admin)
        db.session.flush()

        # Create base pay rate
        base_payrate = PayRate(
            employee_id=super_admin.id,
            client_id=None,
            rate=0.0,
            effective_date=date.today()
        )
        db.session.add(base_payrate)
        db.session.commit()
        
        return super_admin


class ServiceAccount(db.Model):
    __tablename__ = 'service_accounts'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), unique=True, nullable=False)
    description = db.Column(db.String(255), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    def __repr__(self):
        return f"<ServiceAccount {self.name}>"


class AutomationToken(db.Model):
    __tablename__ = 'automation_tokens'
    id = db.Column(db.Integer, primary_key=True)
    service_account_id = db.Column(db.Integer, db.ForeignKey('service_accounts.id'), nullable=False)
    created_by_id = db.Column(db.Integer, db.ForeignKey('employees.id'), nullable=False)
    token_hash = db.Column(db.String(64), nullable=False, index=True)
    expires_at = db.Column(db.DateTime, nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    revoked = db.Column(db.Boolean, nullable=False, default=False)
    last_used = db.Column(db.DateTime, nullable=True)

    service_account = db.relationship('ServiceAccount', backref='tokens')
    created_by = db.relationship('Employee')

    def mark_used(self):
        self.last_used = datetime.utcnow()

    def revoke(self):
        self.revoked = True

    def __repr__(self):
        return f"<AutomationToken service_account={self.service_account.name} expires_at={self.expires_at}>"


class Client(db.Model):
    __tablename__ = 'clients'
    id = db.Column(db.Integer, primary_key=True)
    firstname = db.Column(db.String(51), nullable=False)
    lastname = db.Column(db.String(51))
    dob = db.Column(db.Date, nullable=False)
    gender = db.Column(db.String(51), nullable=False)
    # Legacy parent fields (kept for backward compatibility)
    parentname = db.Column(db.String(101), nullable=True)
    parentemail = db.Column(db.String(120), nullable=True)
    parentemail2 = db.Column(db.String(120), nullable=True)
    parentcell = db.Column(db.String(10), nullable=True)
    # New parent 1 fields
    parent_firstname = db.Column(db.String(51), nullable=True)
    parent_lastname = db.Column(db.String(51), nullable=True)
    parent_email = db.Column(db.String(120), nullable=True)
    parent_cell = db.Column(db.String(10), nullable=True)
    # Parent 2 fields
    parent2_firstname = db.Column(db.String(51), nullable=True)
    parent2_lastname = db.Column(db.String(51), nullable=True)
    parent2_email = db.Column(db.String(120), nullable=True)
    parent2_cell = db.Column(db.String(10), nullable=True)
    # Address and supervision fields
    address1 = db.Column(db.String(120), nullable=False)
    address2 = db.Column(db.String(120))
    city = db.Column(db.String(51), nullable=False)
    state = db.Column(db.String(2), nullable=False)
    zipcode = db.Column(db.String(6), nullable=False)
    supervisor_id = db.Column(db.Integer, db.ForeignKey('employees.id'), nullable=True)
    cost_supervision = db.Column(db.Float, nullable=False, default=0.0)
    cost_therapy = db.Column(db.Float, nullable=False, default=0.0)
    is_active = db.Column(db.Boolean, nullable=True, default=True)

    supervisor = db.relationship('Employee', backref='clients')

    def __init__(self, firstname, lastname, dob, gender, address1, address2, city, state, zipcode, supervisor_id, 
                 parent_firstname=None, parent_lastname=None, parent_email=None, parent_cell=None,
                 parent2_firstname=None, parent2_lastname=None, parent2_email=None, parent2_cell=None,
                 cost_supervision=0.0, cost_therapy=0.0, is_active=True,
                 # Legacy parameters for backward compatibility
                 parentname=None, parentemail=None, parentemail2=None, parentcell=None):
        self.firstname = firstname
        self.lastname = lastname
        self.dob = dob
        self.gender = gender
        # Legacy fields
        self.parentname = parentname
        self.parentemail = parentemail
        self.parentemail2 = parentemail2
        self.parentcell = parentcell
        # New parent 1 fields
        self.parent_firstname = parent_firstname
        self.parent_lastname = parent_lastname
        self.parent_email = parent_email
        self.parent_cell = parent_cell
        # Parent 2 fields
        self.parent2_firstname = parent2_firstname
        self.parent2_lastname = parent2_lastname
        self.parent2_email = parent2_email
        self.parent2_cell = parent2_cell
        # Other fields
        self.address1 = address1
        self.address2 = address2
        self.city = city
        self.state = state
        self.zipcode = zipcode
        self.supervisor_id = supervisor_id
        self.cost_supervision = cost_supervision
        self.cost_therapy = cost_therapy
        self.is_active = is_active
    
    def get_parent1_name(self):
        """Return first parent name, splitting legacy parentname if needed"""
        if self.parent_firstname:
            return f"{self.parent_firstname} {self.parent_lastname}" if self.parent_lastname else self.parent_firstname
        elif self.parentname:
            # Split legacy parentname
            parts = self.parentname.split(maxsplit=1)
            return self.parentname
        return ""
    
    def get_parent1_email(self):
        """Return first parent email"""
        return self.parent_email or self.parentemail or ""
    
    def get_parent1_phone(self):
        """Return first parent phone"""
        return self.parent_cell or self.parentcell or ""


class Intervention(db.Model):
    __tablename__ = 'interventions'
    id = db.Column(db.Integer, primary_key=True)
    # allow NULL for client_id to support base rates (apply to all clients)
    client_id = db.Column(db.Integer, db.ForeignKey('clients.id'), nullable=True)
    employee_id = db.Column(db.Integer, db.ForeignKey('employees.id'), nullable=False)
    intervention_type = db.Column(db.String(51), db.ForeignKey('activities.activity_name') , nullable=False)
    date = db.Column(db.Date, nullable=False)
    start_time = db.Column(db.Time, nullable=False)
    end_time = db.Column(db.Time, nullable=False)
    duration = db.Column(db.Float, nullable=False)  # Duration in hours
    file_names = db.Column(db.Text, nullable=True)  # Comma-separated filenames if multiple files are uploaded
    invoiced = db.Column(db.Boolean, default=False)  # Indicates if the intervention has been invoiced
    invoice_number = db.Column(db.String(25), db.ForeignKey('invoices.invoice_number'), nullable=True)  # Invoice number if invoiced
    is_paid = db.Column(db.Boolean, default=False)  # Indicates if the intervention has been paid

    client = db.relationship('Client', backref='interventions')
    employee = db.relationship('Employee', backref='interventions')
    invoice = db.relationship('Invoice', backref='interventions')
    activity = db.relationship('Activity', backref='interventions')

    _duration = db.Column('duration', db.Float, nullable=False)  # private field

    @property
    def duration(self):
        return round(self._duration, 2) if self._duration is not None else None

    @duration.setter
    def duration(self, value):
        self._duration = round(float(value), 2) if value is not None else None

    def get_file_names(self):
        return json.loads(self.file_names or '[]')
    
    def set_file_names(self, filenames):
        self.file_names = json.dumps(filenames)

    @classmethod
    def has_overlap(cls, employee_id, date, start_time, end_time, exclude_id=None):
        """
        Check if there's any overlapping session for the given employee at the specified time.
        
        Args:
            employee_id: The ID of the employee to check
            date: The date of the session
            start_time: The start time of the session
            end_time: The end time of the session
            exclude_id: Optional intervention ID to exclude from the check (for updates)
            
        Returns:
            bool: True if there's an overlap, False otherwise
        """
        query = cls.query.filter(
            cls.employee_id == employee_id,
            cls.date == date,
            # Check if either the start or end time falls within an existing session
            db.or_(
                # New session starts during an existing session
                db.and_(
                    cls.start_time <= start_time,
                    cls.end_time > start_time
                ),
                # New session ends during an existing session
                db.and_(
                    cls.start_time < end_time,
                    cls.end_time >= end_time
                ),
                # New session completely contains an existing session
                db.and_(
                    cls.start_time >= start_time,
                    cls.end_time <= end_time
                )
            )
        )
        
        # Exclude the current intervention if updating
        if exclude_id is not None:
            query = query.filter(cls.id != exclude_id)
            
        return query.first() is not None

    def __init__(self, client_id, employee_id, intervention_type, date, start_time, end_time, duration, file_names, invoiced=False, invoice_number=None):
        self.client_id = client_id
        self.employee_id = employee_id
        self.intervention_type = intervention_type
        self.date = date
        self.start_time = start_time
        self.end_time = end_time
        self.duration = duration
        self.invoiced = invoiced
        self.file_names = file_names
        self.invoice_number = invoice_number


class InvoicePayment(db.Model):
    __tablename__ = 'invoice_payments'
    __table_args__ = (
        db.CheckConstraint('payment_date <= CURRENT_DATE', name='ck_invoice_payment_payment_date_not_future'),
    )
    id = db.Column(db.Integer, primary_key=True)
    invoice_id = db.Column(db.Integer, db.ForeignKey('invoices.id'), nullable=False)
    amount = db.Column(db.Float, nullable=False, default=0.0)
    payment_date = db.Column(db.Date, nullable=False)
    transaction_number = db.Column(db.String(100), nullable=True)
    payment_comments = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    invoice = db.relationship('Invoice', backref='payments')

    def __init__(self, invoice_id, amount, payment_date, transaction_number=None, payment_comments=None):
        if payment_date is None:
            payment_date = date.today()
        if payment_date > date.today():
            raise ValueError('Payment date cannot be in the future')
        self.invoice_id = invoice_id
        self.amount = amount
        self.payment_date = payment_date
        self.transaction_number = transaction_number
        self.payment_comments = payment_comments


class Invoice(db.Model):
    __tablename__ = 'invoices'
    __table_args__ = (
        db.CheckConstraint('invoiced_date IS NULL OR invoiced_date <= CURRENT_DATE', name='ck_invoice_invoiced_date_not_future'),
        db.CheckConstraint('date_from <= date_to', name='ck_invoice_date_range_valid'),
    )
    id = db.Column(db.Integer, primary_key=True)
    invoice_number = db.Column(db.String(25), unique=True, nullable=False)  # Format: INVYYYYMM00000001
    invoiced_date = db.Column(db.Date, nullable=True)
    payby_date = db.Column(db.Date, nullable=True)
    client_id = db.Column(db.Integer, db.ForeignKey('clients.id'), nullable=False)
    date_from = db.Column(db.Date, nullable=False)
    date_to = db.Column(db.Date, nullable=False)
    invoice_items = db.Column(db.Text, nullable=True)  # JSON snapshot of line items (rate, duration, cost, etc.)
    total_cost = db.Column(db.Float, nullable=False, default=0.0)  # Total cost of the invoice
    status = db.Column(db.String(25)) # Draft, Sent, Paid
    paid_date = db.Column(db.Date)
    payment_comments = db.Column(db.Text)
    last_reminder_sent_date = db.Column(db.DateTime, nullable=True)  # Tracks when last reminder was sent
    reminder_count = db.Column(db.Integer, default=0)  # Tracks how many reminders have been sent
    last_sent_at = db.Column(db.DateTime, nullable=True)
    sent_count = db.Column(db.Integer, nullable=False, default=0)

    client = db.relationship('Client', backref='invoices')

    def __init__(self, invoice_number, invoiced_date, payby_date, client_id, date_from, date_to, total_cost, status, paid_date, payment_comments, invoice_items=None):
        today = date.today()
        if invoiced_date is not None and invoiced_date > today:
            raise ValueError('Invoice date cannot be in the future')
        if date_from > date_to:
            raise ValueError('Invoice start date cannot be after the end date')
        self.invoice_number = invoice_number
        self.invoiced_date = invoiced_date
        self.payby_date = payby_date
        self.client_id = client_id
        self.date_from = date_from
        self.date_to = date_to
        self.total_cost = total_cost  # Initialize total cost
        self.status = status
        self.paid_date = paid_date
        self.payment_comments = payment_comments
        self.invoice_items = invoice_items
        self.last_reminder_sent_date = None
        self.reminder_count = 0

    @property
    def paid_amount(self):
        return round(sum(payment.amount for payment in self.payments), 2) if self.payments else 0.0

    @property
    def pending_amount(self):
        return round(max(self.total_cost - self.paid_amount, 0.0), 2)

    @property
    def payment_status(self):
        if self.pending_amount <= 0:
            return 'Paid'
        if self.paid_amount > 0:
            return 'Partially Paid'
        return 'Pending'

    def reset_to_draft(self):
        old_status = self.status
        self.status = 'Draft'
        self.invoiced_date = None
        self.payby_date = None
        self.paid_date = None
        self.payment_comments = ''
        InvoicePayment.query.filter_by(invoice_id=self.id).delete(synchronize_session=False)
        self.record_status_change(old_status, 'Draft', {'payments_cleared': True})
        return self

    def mark_as_sent(self, sent_date=None):
        old_status = self.status
        sent_date = sent_date or date.today()
        if sent_date > date.today():
            raise ValueError('Invoice sent date cannot be in the future')
        self.status = 'Sent'
        self.invoiced_date = sent_date
        self.payby_date = sent_date + timedelta(days=7)
        self.last_sent_at = datetime.utcnow()
        self.sent_count = int(self.sent_count or 0) + 1
        self.record_status_change(
            old_status,
            'Sent',
            {'invoice_date': sent_date.isoformat(), 'due_date': self.payby_date.isoformat()},
        )
        return sent_date

    def record_status_change(self, from_status, to_status, details=None):
        action_by_id = None
        action_by_name = None
        action_by_email = None
        try:
            from flask import has_request_context, g
            if has_request_context():
                actor = getattr(g, 'current_user', None)
                if actor is None:
                    from flask_login import current_user
                    actor = current_user if current_user.is_authenticated else None
                if actor is not None:
                    action_by_id = getattr(actor, 'id', None)
                    action_by_name = (
                        f"{getattr(actor, 'firstname', '') or ''} "
                        f"{getattr(actor, 'lastname', '') or ''}"
                    ).strip() or None
                    action_by_email = getattr(actor, 'email', None)
        except Exception:
            pass

        if action_by_id is None:
            default_super = Employee.query.filter_by(user_type='super').order_by(Employee.id).first()
            if default_super:
                action_by_id = default_super.id
                action_by_name = (
                    f"{default_super.firstname or ''} {default_super.lastname or ''}"
                ).strip() or None
                action_by_email = default_super.email

        db.session.add(InvoiceStatusHistory(
            invoice_id=self.id,
            invoice_number=self.invoice_number,
            from_status=from_status,
            to_status=to_status,
            details=json.dumps(details or {}),
            action_by_id=action_by_id,
            action_by_name=action_by_name,
            action_by_email=action_by_email,
        ))

    def add_payment(self, amount, payment_date=None, transaction_number=None, payment_comments=None):
        if payment_date is None:
            payment_date = date.today()
        if payment_date > date.today():
            raise ValueError('Payment date cannot be in the future')

        amount = float(amount)
        if amount <= 0:
            raise ValueError('Payment amount must be greater than zero')

        remaining_balance = self.pending_amount
        if amount > remaining_balance + 1e-9:
            raise ValueError('Payment amount exceeds the remaining invoice balance')

        payment = InvoicePayment(
            invoice_id=self.id,
            amount=amount,
            payment_date=payment_date,
            transaction_number=transaction_number,
            payment_comments=payment_comments,
        )
        db.session.add(payment)
        db.session.flush()

        old_status = self.status
        new_total_paid = round(float(self.paid_amount) + amount, 2)
        if new_total_paid >= self.total_cost - 1e-9:
            self.status = 'Paid'
            self.paid_date = payment_date
        else:
            if self.status == 'Paid':
                self.status = 'Sent'
                self.paid_date = None
            elif self.status != 'Draft':
                self.status = 'Sent'
                self.paid_date = None

        if payment_comments:
            self.payment_comments = payment_comments
        if old_status != self.status:
            self.record_status_change(
                old_status,
                self.status,
                {'payment_amount': amount, 'payment_date': payment_date.isoformat()},
            )
        return payment

    @staticmethod
    def generate_invoice_number():
        today = date.today()
        date_str = today.strftime('%Y%m')
        prefix = f'INV{date_str}'

        # Use the highest existing invoice number for the month so deleted invoices
        # do not cause the next invoice to reuse a previously used number.
        last_invoice = Invoice.query.filter(
            Invoice.invoice_number.like(f'{prefix}%')
        ).order_by(Invoice.invoice_number.desc()).first()

        last_sequence = 0
        if last_invoice and len(last_invoice.invoice_number) > len(prefix):
            try:
                last_sequence = int(last_invoice.invoice_number[len(prefix):])
            except ValueError:
                last_sequence = 0

        next_sequence = last_sequence + 1
        return f'{prefix}{str(next_sequence).zfill(4)}'


class InvoiceStatusHistory(db.Model):
    __tablename__ = 'invoice_status_history'
    id = db.Column(db.Integer, primary_key=True)
    invoice_id = db.Column(db.Integer, nullable=True, index=True)
    invoice_number = db.Column(db.String(25), nullable=False, index=True)
    from_status = db.Column(db.String(25), nullable=True)
    to_status = db.Column(db.String(25), nullable=False)
    details = db.Column(db.Text, nullable=True)
    changed_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    action_by_id = db.Column(db.Integer, nullable=True)
    action_by_name = db.Column(db.String(101), nullable=True)
    action_by_email = db.Column(db.String(120), nullable=True)


class PayRate(db.Model):
    __tablename__ = 'payrates'
    id = db.Column(db.Integer, primary_key=True)
    employee_id = db.Column(db.Integer, db.ForeignKey('employees.id'), nullable=False)
    client_id = db.Column(db.Integer, db.ForeignKey('clients.id'), nullable=True)  # Allow NULL for base rates
    rate = db.Column(db.Float, nullable=False)  # hourly rate
    effective_date = db.Column(db.Date, nullable=True)

    # employee relationship is now defined in Employee class with cascade delete
    client = db.relationship('Client', backref='payrates')

    def __repr__(self):
        return f"<PayRate emp={self.employee_id} client={self.client_id} rate={self.rate}>"


class PayStub(db.Model):
    __tablename__ = 'paystubs'
    id = db.Column(db.Integer, primary_key=True)
    employee_id = db.Column(db.Integer, db.ForeignKey('employees.id'), nullable=False)
    period_start = db.Column(db.Date, nullable=False)
    period_end = db.Column(db.Date, nullable=False)
    generated_date = db.Column(db.Date, nullable=False)
    total_hours = db.Column(db.Float, nullable=False, default=0.0)
    total_amount = db.Column(db.Float, nullable=False, default=0.0)
    notes = db.Column(db.Text)
    email_sent = db.Column(db.Boolean, default=False, nullable=False)

    employee = db.relationship('Employee', backref='paystubs')
    items = db.relationship('PayStubItem', backref='paystub', cascade='all, delete-orphan')
    mileage_entries = db.relationship('Mileage', backref='paystub')

    def __repr__(self):
        return f"<PayStub id={self.id} emp={self.employee_id} {self.period_start}..{self.period_end}>"


class PayStubItem(db.Model):
    __tablename__ = 'paystub_items'
    id = db.Column(db.Integer, primary_key=True)
    paystub_id = db.Column(db.Integer, db.ForeignKey('paystubs.id'), nullable=False)
    intervention_id = db.Column(db.Integer, db.ForeignKey('interventions.id'), nullable=False)
    client_id = db.Column(db.Integer, db.ForeignKey('clients.id'), nullable=False)
    rate = db.Column(db.Float, nullable=False)
    hours = db.Column(db.Float, nullable=False)
    amount = db.Column(db.Float, nullable=False)

    intervention = db.relationship('Intervention')
    client = db.relationship('Client')

    def __repr__(self):
        return f"<PayStubItem paystub={self.paystub_id} int={self.intervention_id} amount={self.amount}>"


class MileageRate(db.Model):
    __tablename__ = 'mileage_rates'
    id = db.Column(db.Integer, primary_key=True)
    rate = db.Column(db.Float, nullable=False)  # Rate per kilometer (e.g., 0.36 for CAD 0.36 per km)
    effective_date = db.Column(db.Date, nullable=False)  # Date when this rate becomes effective
    created_date = db.Column(db.Date, default=date.today)  # When the rate was created

    mileages = db.relationship('Mileage', backref='mileage_rate', cascade='all, delete-orphan')

    def __repr__(self):
        return f"<MileageRate rate=${self.rate}/km effective={self.effective_date}>"


class Mileage(db.Model):
    __tablename__ = 'mileages'
    id = db.Column(db.Integer, primary_key=True)
    employee_id = db.Column(db.Integer, db.ForeignKey('employees.id'), nullable=False)
    client_id = db.Column(db.Integer, db.ForeignKey('clients.id'), nullable=False)
    date = db.Column(db.Date, nullable=False)  # Date of travel
    distance = db.Column(db.Float, nullable=False)  # Distance in kilometers
    description = db.Column(db.String(255), nullable=True)  # Optional: reason for travel (e.g., "Therapy session")
    mileage_rate_id = db.Column(db.Integer, db.ForeignKey('mileage_rates.id'), nullable=False)  # Rate used for this entry
    cost = db.Column(db.Float, nullable=False)  # Calculated cost (distance * rate)
    invoice_number = db.Column(db.String(25), db.ForeignKey('invoices.invoice_number'), nullable=True)  # Invoice number if invoiced
    invoiced = db.Column(db.Boolean, default=False)  # Indicates if included in an invoice
    is_paid = db.Column(db.Boolean, default=False)  # Indicates if included in a paystub payment
    paystub_id = db.Column(db.Integer, db.ForeignKey('paystubs.id'), nullable=True, index=True)

    employee = db.relationship('Employee', backref='mileages')
    client = db.relationship('Client', backref='mileages')

    def __init__(self, employee_id, client_id, date, distance, mileage_rate_id, description=None):
        self.employee_id = employee_id
        self.client_id = client_id
        self.date = date
        self.distance = distance
        self.mileage_rate_id = mileage_rate_id
        self.description = description
        # Calculate cost based on the rate
        mileage_rate = MileageRate.query.get(mileage_rate_id)
        if mileage_rate:
            self.cost = round(distance * mileage_rate.rate, 2)
        else:
            self.cost = 0.0

    def __repr__(self):
        return f"<Mileage emp={self.employee_id} client={self.client_id} date={self.date} dist={self.distance}km cost=${self.cost}>"

    @staticmethod
    def get_effective_rate(effective_date):
        """Get the mileage rate that's effective on a given date."""
        # Get the most recent rate that is on or before the effective_date
        rate = MileageRate.query.filter(
            MileageRate.effective_date <= effective_date
        ).order_by(MileageRate.effective_date.desc()).first()
        return rate


class AppSettings(db.Model):
    __tablename__ = 'app_settings'
    id = db.Column(db.Integer, primary_key=True)
    org_name = db.Column(db.String(200))
    org_address = db.Column(db.String(500))
    org_phone = db.Column(db.String(50))
    org_email = db.Column(db.String(120))
    payment_email = db.Column(db.String(120))
    logo_path = db.Column(db.String(500))

    gmail_client_id = db.Column(db.String(200))
    gmail_client_secret = db.Column(db.String(200))
    gmail_refresh_token = db.Column(db.String(200))

    testing_mode = db.Column(db.Boolean, default=False)
    testing_email = db.Column(db.String(120))
    default_cc = db.Column(db.String(120))

    # Invoice reminder settings
    invoice_reminder_enabled = db.Column(db.Boolean, default=False)
    invoice_reminder_days = db.Column(db.Integer, default=5)  # Send reminder X days before due date
    invoice_reminder_repeat_enabled = db.Column(db.Boolean, default=False)
    invoice_reminder_repeat_days = db.Column(db.Integer, default=3)  # Repeat reminder every X days
    invoice_reminder_time = db.Column(db.String(10), default='06:00')  # Time of day to send reminders (HH:MM)

    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    @classmethod
    def get(cls):
        import logging
        logger = logging.getLogger(__name__)
        try:
            s = cls.query.first()
            if s:
                logger.debug(f'AppSettings retrieved from database (ID: {s.id}, invoice_reminder_enabled: {s.invoice_reminder_enabled})')
                return s

            # If no AppSettings row exists, create one from environment defaults
            logger.warning('No AppSettings row found in database, creating default from environment')
            s = cls(
                org_name=os.environ.get('ORG_NAME'),
                org_address=os.environ.get('ORG_ADDRESS'),
                org_phone=os.environ.get('ORG_PHONE'),
                org_email=os.environ.get('ORG_EMAIL'),
                payment_email=os.environ.get('PAYMENT_EMAIL'),
                logo_path=os.environ.get('LOGO_PATH'),
                testing_mode=False,
                testing_email=None,
                default_cc=None,
                invoice_reminder_time=os.environ.get('INVOICE_REMINDER_TIME', '06:00')
            )
            try:
                db.session.add(s)
                db.session.commit()
                logger.info('Created default AppSettings row')
            except Exception as e:
                logger.error(f'Failed to create default AppSettings: {e}')
                db.session.rollback()
            return s
        except Exception as e:
            logger.error(f'Exception in AppSettings.get(): {e}', exc_info=True)
            db.session.rollback()
            return None

