from flask import Blueprint, render_template, redirect, url_for, request, flash, make_response, abort, current_app
from app import db
import json
import base64
import os
from app.models import Invoice, Intervention, Client, Activity, Employee, PayStubItem, AppSettings, Mileage, InvoiceStatusHistory
from app.invoices.forms import InvoiceClientSelectionForm
from datetime import date, timedelta, datetime
from sqlalchemy import and_, or_
from sqlalchemy.orm import joinedload
from flask_login import login_required, current_user
from weasyprint import HTML
from app.utils.email_utils import queue_email_with_pdf, queue_email
import os
from app.utils.settings_utils import get_org_settings

invoices_bp = Blueprint('invoices', __name__, template_folder='templates')
INVOICE_STATUS_FILTERS = ("Draft", "Sent", "Paid", "Pending")


## note: org values are resolved per-request via get_org_settings() below


def parse_date(val):
    if isinstance(val, str) and val:
        return datetime.strptime(val, "%Y-%m-%d").date()
    return val


def _extract_mileages(invoice):
    """Return a list of lightweight objects representing mileage entries

    The invoice_items JSON snapshot may include items of type "mileage".  The
    PDF template expects each entry to have attributes like :date, :description,
    :distance, :rate and :cost.  We create a minimal ``MileageSnapshot`` class in
    memory so that the same template logic can operate transparently whether the
    mileage rows originated from real ``Mileage`` models or the invoice snapshot.
    """
    mileages = []
    if invoice.invoice_items:
        try:
            items = json.loads(invoice.invoice_items)
            mileage_items = [item for item in items if item.get('type') == 'mileage']
            for m_item in mileage_items:
                class MileageSnapshot:
                    def __init__(self, data):
                        self.date = data.get('date')
                        self.description = data.get('description')
                        self.distance = data.get('distance')
                        self.rate = data.get('rate')
                        self.cost = data.get('cost')
                mileages.append(MileageSnapshot(m_item))
        except Exception:
            pass
    return mileages


def _last_payment_date(invoice):
    payments = sorted(invoice.payments, key=lambda p: p.payment_date or date.min)
    if payments:
        return payments[-1].payment_date.strftime('%Y-%m-%d') if payments[-1].payment_date else ''
    if invoice.paid_date:
        return invoice.paid_date.strftime('%Y-%m-%d')
    return ''


def _optional_invoice_date(value):
    return value.strftime('%Y-%m-%d') if value else ''


@invoices_bp.route('/list', methods=['GET'])
@login_required
def list_invoices():
    if current_user.is_authenticated and current_user.user_type in ["admin", "super"]:
        # Get pagination parameters
        page = request.args.get('page', 1, type=int)
        per_page = request.args.get('per_page', 10, type=int)
        selected_client_id = request.args.get('client', type=int)
        requested_statuses = request.args.getlist('status')
        selected_statuses = [
            status for status in INVOICE_STATUS_FILTERS
            if status in requested_statuses
        ]
        
        query = Invoice.query
        if selected_client_id:
            query = query.filter(Invoice.client_id == selected_client_id)
        if selected_statuses:
            status_filters = [
                Invoice.status == status
                for status in selected_statuses
                if status != "Pending"
            ]
            if "Pending" in selected_statuses:
                status_filters.append(
                    or_(Invoice.status == "Pending", Invoice.status.is_(None))
                )
            query = query.filter(or_(*status_filters))

        pagination = query.order_by(Invoice.invoice_number.desc()).paginate(
            page=page, per_page=per_page, error_out=False
        )
        invoices = pagination.items
        clients = Client.query.order_by(Client.firstname, Client.lastname).all()
        
        settings = get_org_settings()
        return render_template(
            'list_invoices.html',
            invoices=invoices,
            pagination=pagination,
            per_page=per_page,
            clients=clients,
            selected_client_id=selected_client_id,
            invoice_statuses=INVOICE_STATUS_FILTERS,
            selected_statuses=selected_statuses,
            org_name=settings['org_name']
        )
    else:
        abort(403)


@invoices_bp.route('/invoice_client_selection', methods=['GET', 'POST'])
@login_required
def invoice_client_select():
    if current_user.is_authenticated and current_user.user_type in ["admin", "super"]:
        # Only check if there are any uninvoiced interventions
        interventions = Intervention.query.filter(
            Intervention.invoiced == False
        ).all()
        
        if not interventions:
            flash('No uninvoiced sessions available to create an invoice.', 'warning')
            return redirect(url_for('invoices.list_invoices'))
        
        form = InvoiceClientSelectionForm()
        form.client_id.choices = [(str(c.id), f"{c.firstname} {c.lastname}") for c in Client.query.filter_by(is_active=True).all()]
        if form.validate_on_submit():
            if form.date_from.data > form.date_to.data:
                flash('The invoice start date cannot be after the end date.', 'warning')
                return redirect(url_for('invoices.invoice_client_select'))
            interventions = Intervention.query.filter(and_(Intervention.invoiced == False, Intervention.client_id == form.client_id.data)).all()
            if not interventions:
                flash('No uninvoiced sessions found for the selected client.', 'warning')
                return redirect(url_for('invoices.list_invoices'))
            
            return redirect(url_for(
                'invoices.invoice_preview',
                ci=form.client_id.data,
                df=form.date_from.data,
                dt=form.date_to.data))
        
        settings = get_org_settings()
        return render_template('invoice_client_select.html', form=form, org_name=settings['org_name'])
    else:
        abort(403)


@invoices_bp.route('/invoice_preview', methods=['GET', 'POST'])
@login_required
def invoice_preview():
    if current_user.is_authenticated and current_user.user_type in ["admin", "super"]:
        client_id = request.args.get('ci')
        date_from = parse_date(request.args.get('df'))
        date_to = parse_date(request.args.get('dt'))
        if not date_from or not date_to:
            flash('A valid invoice date range is required.', 'warning')
            return redirect(url_for('invoices.invoice_client_select'))
        if date_from > date_to:
            flash('The invoice start date cannot be after the end date.', 'warning')
            return redirect(url_for('invoices.invoice_client_select'))

        client = Client.query.get(int(client_id))
        
        # Query interventions only checking invoiced status and date range
        interventions = Intervention.query.filter(
            Intervention.client_id == int(client_id),
            Intervention.invoiced == False,
            Intervention.date >= date_from,
            Intervention.date <= date_to
            ).order_by(Intervention.date, Intervention.start_time).all()

        # Get the superivisor's name
        supervisor = Employee.query.get(client.supervisor_id) if client and client.supervisor_id else None
        supervisor_name = f"{supervisor.firstname} {supervisor.lastname}" if supervisor else "N/A"
        supervisor_rba_number = supervisor.rba_number if supervisor else "N/A"

        # Generate invoice number and dates
        invoice_number = Invoice.generate_invoice_number()
        invoice_date = date.today()
        payby_date = invoice_date + timedelta(days=7)

        # Prepare address and parent name
        parent_name = f"{client.parentname}"
        address = f"{client.address1}, "
        address += f"{client.address2}, " if client.address2 else ""
        address += f"{client.city}, {client.state} {client.zipcode}"

        status = "Pending"

        # Fetch all activities for quick lookup
        activity_map = {a.activity_name: a.activity_category for a in Activity.query.all()}

        for i in interventions:
            # Determine category from activity name
            category = activity_map.get(i.intervention_type, '').lower()
            # Get the correct rate from client
            if category == 'therapy':
                rate = client.cost_therapy
            elif category == 'supervision':
                rate = client.cost_supervision
            else:
                rate = 0  # or a default rate
            i.rate = rate  # Store the rate in the intervention for later use
            
            try:
                # Assuming i.duration is in hours (as float or string)
                i.cost = float(i.duration) * float(rate)
            except Exception:
                i.cost = 0

        if request.method == 'POST':
            # Which interventions did the user select on the preview page?
            selected_intervention_raw = request.form.getlist('selected_interventions')
            try:
                selected_intervention_ids = set(int(x) for x in selected_intervention_raw if str(x).isdigit())
            except Exception:
                selected_intervention_ids = set()

            # Which mileages did the user select?
            selected_mileage_raw = request.form.getlist('selected_mileages')
            try:
                selected_mileage_ids = set(int(x) for x in selected_mileage_raw if str(x).isdigit())
            except Exception:
                selected_mileage_ids = set()

            if not selected_intervention_ids and not selected_mileage_ids:
                flash('No sessions or mileage were selected for invoicing. Please pick at least one.', 'warning')
                # redirect back to the same preview so user can select
                return redirect(url_for('invoices.invoice_preview', ci=client_id, df=date_from.strftime('%Y-%m-%d') if date_from else '', dt=date_to.strftime('%Y-%m-%d') if date_to else ''))

            # Filter interventions down to only those selected by the user
            selected_interventions = [i for i in interventions if i.id in selected_intervention_ids]

            # Build a snapshot of invoice line items from selected interventions
            invoice_items = []
            for i in selected_interventions:
                invoice_items.append({
                    'type': 'intervention',
                    'intervention_id': i.id,
                    'date': i.date.strftime('%Y-%m-%d'),
                    'activity': i.intervention_type,
                    'duration': float(i.duration) if i.duration is not None else 0,
                    'rate': float(i.rate) if hasattr(i, 'rate') and i.rate is not None else 0,
                    'cost': float(i.cost) if hasattr(i, 'cost') and i.cost is not None else 0
                })

            # Get all mileage entries for this client in the date range that haven't been invoiced
            all_mileages = Mileage.query.filter(
                Mileage.client_id == int(client_id),
                Mileage.invoiced == False,
                Mileage.date >= date_from,
                Mileage.date <= date_to
            ).order_by(Mileage.date).all()

            # Filter mileages down to only those selected by the user
            selected_mileages = [m for m in all_mileages if m.id in selected_mileage_ids]

            # Add selected mileage entries to invoice items
            for m in selected_mileages:
                invoice_items.append({
                    'type': 'mileage',
                    'mileage_id': m.id,
                    'date': m.date.strftime('%Y-%m-%d'),
                    'description': m.description or 'Mileage',
                    'distance': float(m.distance),
                    'rate': float(m.mileage_rate.rate),
                    'cost': float(m.cost)
                })

            total_cost = sum(item['cost'] for item in invoice_items)

            # 1. Create Invoice record
            invoice = Invoice(
                client_id=client.id,
                invoice_number=invoice_number,
                    invoiced_date=None,
                    payby_date=None,
                date_from=date_from,
                date_to=date_to,
                total_cost=total_cost,
                status="Draft",
                paid_date=None,
                payment_comments="",
                invoice_items=json.dumps(invoice_items)
            )
            db.session.add(invoice)
            db.session.flush()

            # 2. Update only the selected interventions
            for intervention in selected_interventions:
                intervention.invoiced = True
                intervention.invoice_number = invoice_number
                db.session.add(intervention)

            # 3. Mark only selected mileage entries as invoiced
            for mileage in selected_mileages:
                mileage.invoiced = True
                mileage.invoice_number = invoice_number
                db.session.add(mileage)

            db.session.commit()
            flash('Invoice created and saved (status: Draft). Use Send to email the invoice to the client.', 'success')
            return redirect(url_for('invoices.list_invoices'))

        # For GET request - show the preview with both interventions and mileage
        mileages = Mileage.query.options(
            joinedload(Mileage.mileage_rate)
        ).filter(
            Mileage.client_id == int(client_id),
            Mileage.invoiced == False,
            Mileage.date >= date_from,
            Mileage.date <= date_to
        ).order_by(Mileage.date).all()

        settings = get_org_settings()
        return render_template(
            'invoice_preview.html',
            parent_name=parent_name,
            billing_address=address,
            client=client,
            invoice_number=invoice_number,
            invoice_date=invoice_date.strftime('%Y-%m-%d'),
            payby_date=payby_date.strftime('%Y-%m-%d'),
            date_from=date_from.strftime('%Y-%m-%d'),
            date_to=date_to.strftime('%Y-%m-%d'),
            status=status,
            supervisor_name=supervisor_name,
            supervisor_rba_number=supervisor_rba_number,
            interventions=interventions,
            mileages=mileages,
            org_name=settings['org_name'],
            org_address=settings['org_address'],
            org_email=settings['org_email'],
            org_phone=settings['org_phone'],
            payment_email=settings['payment_email'],
            logo_b64=settings.get('logo_b64'),
            logo_url=settings.get('logo_url'),
            logo_web_path=settings.get('logo_web_path'),
            logo_file_uri=settings.get('logo_file_uri')
        )
    else:
        abort(403)


@invoices_bp.route('/download_invoice/<invoice_number>', methods=['GET'])
@login_required
def download_invoice_pdf_by_number(invoice_number):
    if current_user.is_authenticated and current_user.user_type in ["admin", "super"]:
        invoice = Invoice.query.filter_by(invoice_number=invoice_number).first_or_404()
        client = invoice.client
        interventions = Intervention.query.filter_by(invoice_number=invoice_number).order_by(Intervention.date, Intervention.start_time).all()

        # Use invoice_items snapshot if available; otherwise fall back to calculating from current rates
        import json
        if invoice.invoice_items:
            try:
                items = json.loads(invoice.invoice_items)
            except Exception:
                items = []
            # attach snapshot data to interventions by matching ids
            items_map = {item.get('intervention_id'): item for item in items}
            for i in interventions:
                item = items_map.get(i.id)
                if item:
                    i.rate = item.get('rate', 0)
                    i.cost = item.get('cost', 0)
                    i._snapshot = item
                else:
                    # fallback: compute from current client rates
                    from app.models import Activity
                    activity_map = {a.activity_name: a.activity_category for a in Activity.query.all()}
                    category = activity_map.get(i.intervention_type, '').lower()
                    if category == 'therapy':
                        rate = client.cost_therapy
                    elif category == 'supervision':
                        rate = client.cost_supervision
                    else:
                        rate = 0
                    i.rate = rate
                    try:
                        i.cost = float(i.duration) * float(rate)
                    except Exception:
                        i.cost = 0

        parent_name = getattr(client, 'parent_name', '')
        address = f"{client.address1}{', ' + client.address2 if client.address2 else ''}<br>{client.city}, {client.state} {client.zipcode}"

        # Get the superivisor's name
        supervisor = Employee.query.get(client.supervisor_id) if client and client.supervisor_id else None
        supervisor_name = f"{supervisor.firstname} {supervisor.lastname}" if supervisor else "N/A"
        supervisor_rba_number = supervisor.rba_number if supervisor else "N/A"

        status = "Pending" if invoice.status != "Paid" else invoice.status

        # include any mileage line items from the invoice snapshot
        mileages = _extract_mileages(invoice)

        # Resolve org settings and logo context
        settings = get_org_settings()
        logo_b64 = settings.get('logo_b64')
        logo_url = settings.get('logo_url')
        logo_file_uri = settings.get('logo_file_uri')
        logo_web_path = settings.get('logo_web_path')
        

        html = render_template(
            'invoice_pdf.html',  # <-- use the new template!
            parent_name=parent_name,
            billing_address=address,
            client=client,
            invoice=invoice,
            invoice_number=invoice.invoice_number,
            invoice_date=_optional_invoice_date(invoice.invoiced_date),
            payby_date=_optional_invoice_date(invoice.payby_date),
            date_from=invoice.date_from.strftime('%Y-%m-%d'),
            date_to=invoice.date_to.strftime('%Y-%m-%d'),
            supervisor_name=supervisor_name,
            supervisor_rba_number=supervisor_rba_number,
            status=status,
            last_payment_date=_last_payment_date(invoice),
            interventions=interventions,
            mileages=mileages,
            org_name=settings['org_name'],
            org_address=settings['org_address'],
            org_email=settings['org_email'],
            payment_email=settings['payment_email'],
            org_phone=settings['org_phone'],
            logo_b64=logo_b64,
            logo_url=logo_url,
            # For PDF rendering, prefer a file:// URI if available
            logo_path=logo_file_uri or logo_web_path,
            download_time=datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        )

        pdf = HTML(string=html, base_url=request.url_root).write_pdf()
        
        # Create filename with download time, date range, and client name parts
        download_time_str = datetime.now().strftime('%Y%m%d%H%M%S')
        date_range_str = f"{invoice.date_from.strftime('%Y%m%d')}-{invoice.date_to.strftime('%Y%m%d')}"
        
        # Get first 3 letters of first and last name in uppercase
        client = invoice.client
        first_three = client.firstname[:3].upper() if client.firstname else ''
        last_three = client.lastname[:3].upper() if client.lastname else ''
        client_name_code = f"{first_three}{last_three}"
        
        filename = f"{invoice.invoice_number}_{date_range_str}_{client_name_code}_{download_time_str}.pdf"
        
        response = make_response(pdf)
        response.headers['Content-Type'] = 'application/pdf'
        response.headers['Content-Disposition'] = f'attachment; filename={filename}'
        return response
    else:
        abort(403)


@invoices_bp.route('/preview_invoice/<invoice_number>', methods=['GET'])
@login_required
def preview_invoice_by_number(invoice_number):
    if current_user.is_authenticated and current_user.user_type in ["admin", "super"]:
        invoice = Invoice.query.filter_by(invoice_number=invoice_number).first_or_404()
        if invoice.status == 'Draft':
            return redirect(url_for('invoices.edit_draft_invoice', invoice_number=invoice_number))
        client = invoice.client
        interventions = Intervention.query.filter_by(invoice_number=invoice_number).order_by(Intervention.date, Intervention.start_time).all()
        # Use invoice_items snapshot if available; otherwise compute
        import json
        if invoice.invoice_items:
            try:
                items = json.loads(invoice.invoice_items)
            except Exception:
                items = []
            items_map = {item.get('intervention_id'): item for item in items}
            for i in interventions:
                item = items_map.get(i.id)
                if item:
                    i.rate = item.get('rate', 0)
                    i.cost = item.get('cost', 0)
                    i._snapshot = item
                else:
                    from app.models import Activity
                    activity_map = {a.activity_name: a.activity_category for a in Activity.query.all()}
                    category = activity_map.get(i.intervention_type, '').lower()
                    if category == 'therapy':
                        rate = client.cost_therapy
                    elif category == 'supervision':
                        rate = client.cost_supervision
                    else:
                        rate = 0
                    i.rate = rate
                    try:
                        i.cost = float(i.duration) * float(rate)
                    except Exception:
                        i.cost = 0
        parent_name = getattr(client, 'parent_name', '')
        address = f"{client.address1}{', ' + client.address2 if client.address2 else ''}<br>{client.city}, {client.state} {client.zipcode}"

        # Get the superivisor's name
        supervisor = Employee.query.get(client.supervisor_id) if client and client.supervisor_id else None
        supervisor_name = f"{supervisor.firstname} {supervisor.lastname}" if supervisor else "N/A"
        supervisor_rba_number = supervisor.rba_number if supervisor else "N/A"

        status = "Pending" if invoice.status != "Paid" else invoice.status

        # Extract mileage items from invoice_items JSON
        mileages = []
        if invoice.invoice_items:
            try:
                items = json.loads(invoice.invoice_items)
                mileage_items = [item for item in items if item.get('type') == 'mileage']
                # Convert mileage items to objects for template rendering
                for m_item in mileage_items:
                    class MileageSnapshot:
                        def __init__(self, data):
                            self.date = data.get('date')
                            self.description = data.get('description')
                            self.distance = data.get('distance')
                            self.rate = data.get('rate')
                            self.cost = data.get('cost')
                    mileages.append(MileageSnapshot(m_item))
            except Exception:
                pass

        settings = get_org_settings()
        
        return render_template(
            'invoice_preview.html',
            parent_name=parent_name,
            billing_address=address,
            client=client,
            invoice=invoice,
            invoice_number=invoice.invoice_number,
            invoice_date=_optional_invoice_date(invoice.invoiced_date),
            payby_date=_optional_invoice_date(invoice.payby_date),
            date_from=invoice.date_from.strftime('%Y-%m-%d'),
            date_to=invoice.date_to.strftime('%Y-%m-%d'),
            status=status,
            last_payment_date=_last_payment_date(invoice),
            supervisor_name=supervisor_name,
            supervisor_rba_number=supervisor_rba_number,
            interventions=interventions,
            mileages=mileages,
            total_cost=invoice.total_cost,
            status_history=InvoiceStatusHistory.query.filter_by(
                invoice_number=invoice.invoice_number
            ).order_by(InvoiceStatusHistory.changed_at.desc(), InvoiceStatusHistory.id.desc()).all(),
            org_name=settings['org_name'],
            org_address=settings['org_address'],
            org_email=settings['org_email'],
            org_phone=settings['org_phone'],
            payment_email=settings['payment_email'],
            logo_b64=settings.get('logo_b64'),
            logo_url=settings.get('logo_url'),
            logo_web_path=settings.get('logo_web_path'),
            logo_file_uri=settings.get('logo_file_uri')
        )
    else:
        abort(403)


@invoices_bp.route('/edit_draft/<invoice_number>', methods=['GET', 'POST'])
@login_required
def edit_draft_invoice(invoice_number):
    if not current_user.is_authenticated or current_user.user_type not in ['admin', 'super']:
        abort(403)

    invoice = Invoice.query.filter_by(invoice_number=invoice_number).first_or_404()
    if invoice.status != 'Draft':
        flash('Only Draft invoices can be edited.', 'warning')
        return redirect(url_for('invoices.preview_invoice_by_number', invoice_number=invoice_number))

    client = invoice.client

    if request.method == 'POST':
        selected_intervention_ids = {
            int(value) for value in request.form.getlist('selected_interventions')
            if str(value).isdigit()
        }
        selected_mileage_ids = {
            int(value) for value in request.form.getlist('selected_mileages')
            if str(value).isdigit()
        }
        if not selected_intervention_ids and not selected_mileage_ids:
            flash('An invoice must include at least one session or mileage record.', 'warning')
            return redirect(url_for('invoices.edit_draft_invoice', invoice_number=invoice_number))

        old_interventions = Intervention.query.filter_by(invoice_number=invoice_number).all()
        old_mileages = Mileage.query.filter_by(invoice_number=invoice_number).all()
        old_intervention_ids = {item.id for item in old_interventions}
        old_mileage_ids = {item.id for item in old_mileages}

        available_interventions = Intervention.query.filter(
            Intervention.client_id == client.id,
            or_(
                Intervention.id.in_(old_intervention_ids),
                and_(Intervention.invoiced == False, Intervention.invoice_number.is_(None)),
            ),
        ).all() if old_intervention_ids else Intervention.query.filter(
            Intervention.client_id == client.id,
            Intervention.invoiced == False,
            Intervention.invoice_number.is_(None),
        ).all()

        available_mileages = Mileage.query.filter(
            Mileage.client_id == client.id,
            or_(
                Mileage.id.in_(old_mileage_ids),
                and_(Mileage.invoiced == False, Mileage.invoice_number.is_(None)),
            ),
        ).all() if old_mileage_ids else Mileage.query.filter(
            Mileage.client_id == client.id,
            Mileage.invoiced == False,
            Mileage.invoice_number.is_(None),
        ).all()

        selected_interventions = [
            item for item in available_interventions if item.id in selected_intervention_ids
        ]
        selected_mileages = [
            item for item in available_mileages if item.id in selected_mileage_ids
        ]
        if len(selected_interventions) != len(selected_intervention_ids):
            flash('One or more selected sessions are unavailable.', 'warning')
            return redirect(url_for('invoices.edit_draft_invoice', invoice_number=invoice_number))
        if len(selected_mileages) != len(selected_mileage_ids):
            flash('One or more selected mileage records are unavailable.', 'warning')
            return redirect(url_for('invoices.edit_draft_invoice', invoice_number=invoice_number))

        for item in old_interventions:
            item.invoiced = False
            item.invoice_number = None
        for item in old_mileages:
            item.invoiced = False
            item.invoice_number = None

        invoice_items = []
        total_cost = 0.0
        activity_map = {a.activity_name: a.activity_category for a in Activity.query.all()}
        selected_dates = []
        for item in selected_interventions:
            category = activity_map.get(item.intervention_type, '').lower()
            rate = client.cost_therapy if category == 'therapy' else client.cost_supervision if category == 'supervision' else 0
            cost = round(float(item.duration or 0) * float(rate or 0), 2)
            selected_dates.append(item.date)
            invoice_items.append({
                'type': 'intervention',
                'intervention_id': item.id,
                'date': item.date.strftime('%Y-%m-%d'),
                'activity': item.intervention_type,
                'duration': float(item.duration or 0),
                'rate': float(rate or 0),
                'cost': cost,
            })
            item.invoiced = True
            item.invoice_number = invoice_number
            total_cost += cost

        for item in selected_mileages:
            cost = float(item.cost or 0)
            selected_dates.append(item.date)
            invoice_items.append({
                'type': 'mileage',
                'mileage_id': item.id,
                'date': item.date.strftime('%Y-%m-%d'),
                'description': item.description or 'Mileage',
                'distance': float(item.distance or 0),
                'rate': float(item.mileage_rate.rate if item.mileage_rate else 0),
                'cost': cost,
            })
            item.invoiced = True
            item.invoice_number = invoice_number
            total_cost += cost

        invoice.invoice_items = json.dumps(invoice_items)
        invoice.total_cost = round(total_cost, 2)
        invoice.date_from = min(selected_dates)
        invoice.date_to = max(selected_dates)
        invoice.record_status_change(
            'Draft',
            'Draft',
            {
                'line_items_updated': True,
                'sessions_added': sorted(selected_intervention_ids - old_intervention_ids),
                'sessions_removed': sorted(old_intervention_ids - selected_intervention_ids),
                'mileage_added': sorted(selected_mileage_ids - old_mileage_ids),
                'mileage_removed': sorted(old_mileage_ids - selected_mileage_ids),
            },
        )
        db.session.commit()
        flash('Draft invoice updated with the selected sessions and mileage.', 'success')
        return redirect(url_for('invoices.preview_invoice_by_number', invoice_number=invoice_number))

    interventions = Intervention.query.filter(
        Intervention.client_id == client.id,
        or_(
            Intervention.invoice_number == invoice_number,
            and_(Intervention.invoiced == False, Intervention.invoice_number.is_(None)),
        ),
    ).order_by(Intervention.date, Intervention.start_time).all()
    mileages = Mileage.query.filter(
        Mileage.client_id == client.id,
        or_(
            Mileage.invoice_number == invoice_number,
            and_(Mileage.invoiced == False, Mileage.invoice_number.is_(None)),
        ),
    ).order_by(Mileage.date).all()

    activity_map = {a.activity_name: a.activity_category for a in Activity.query.all()}
    for item in interventions:
        category = activity_map.get(item.intervention_type, '').lower()
        rate = client.cost_therapy if category == 'therapy' else client.cost_supervision if category == 'supervision' else 0
        item.rate = rate
        item.cost = round(float(item.duration or 0) * float(rate or 0), 2)
    supervisor = Employee.query.get(client.supervisor_id) if client.supervisor_id else None

    settings = get_org_settings()
    return render_template(
        'invoice_preview.html',
        parent_name=getattr(client, 'parentname', ''),
        billing_address=f"{client.address1}{', ' + client.address2 if client.address2 else ''}<br>{client.city}, {client.state} {client.zipcode}",
        client=client,
        invoice=invoice,
        invoice_number=invoice.invoice_number,
        invoice_date='',
        payby_date='',
        date_from=invoice.date_from.strftime('%Y-%m-%d'),
        date_to=invoice.date_to.strftime('%Y-%m-%d'),
        status='Draft',
        supervisor_name=f"{supervisor.firstname} {supervisor.lastname}" if supervisor else 'N/A',
        supervisor_rba_number=supervisor.rba_number if supervisor else 'N/A',
        interventions=interventions,
        mileages=mileages,
        org_name=settings['org_name'],
        org_address=settings['org_address'],
        org_email=settings['org_email'],
        org_phone=settings['org_phone'],
        payment_email=settings['payment_email'],
        logo_b64=settings.get('logo_b64'),
        logo_url=settings.get('logo_url'),
        logo_web_path=settings.get('logo_web_path'),
        logo_file_uri=settings.get('logo_file_uri'),
        status_history=InvoiceStatusHistory.query.filter_by(
            invoice_number=invoice.invoice_number
        ).order_by(InvoiceStatusHistory.changed_at.desc(), InvoiceStatusHistory.id.desc()).all(),
        edit_mode=True,
    )


@invoices_bp.route('/delete_invoice/<invoice_number>', methods=['POST'])
@login_required
def delete_invoice(invoice_number):
    if current_user.is_authenticated and current_user.user_type in ["admin", "super"]:
        try:
            invoice = Invoice.query.filter_by(invoice_number=invoice_number).first_or_404()
            
            # Get all intervention IDs from invoice_items
            intervention_ids = set()  # Using set to avoid duplicates
            if invoice.invoice_items:
                try:
                    items = json.loads(invoice.invoice_items)
                    intervention_ids.update(item.get('intervention_id') for item in items if item.get('intervention_id'))
                except json.JSONDecodeError:
                    flash('Warning: Could not parse invoice items', 'warning')
            
            # Also get intervention IDs from linked interventions
            linked_interventions = Intervention.query.filter_by(invoice_number=invoice_number).all()
            intervention_ids.update(i.id for i in linked_interventions)
            
            if not intervention_ids:
                flash('Warning: No interventions found for this invoice', 'warning')
            
            # Update the interventions
            updated_count = Intervention.query.filter(Intervention.id.in_(intervention_ids)).update(
                {
                    Intervention.invoiced: False,
                    Intervention.invoice_number: None
                },
                synchronize_session=False
            )

            # Update Mileages linked to this invoice
            mileage_updated_count = Mileage.query.filter_by(invoice_number=invoice_number).update(
                {
                    Mileage.invoiced: False,
                    Mileage.invoice_number: None
                },
                synchronize_session=False
            )

            # Delete the invoice
            invoice.record_status_change(
                invoice.status,
                'Deleted',
                {
                    'sessions_released': updated_count,
                    'mileage_released': mileage_updated_count,
                },
            )
            db.session.delete(invoice)
            db.session.commit()

            # Verify the updates
            still_linked = Intervention.query.filter(
                db.or_(
                    Intervention.invoice_number == invoice_number,
                    Intervention.id.in_(intervention_ids),
                    Intervention.invoiced == True
                )
            ).all()

            if still_linked:
                flash(f'Warning: Found {len(still_linked)} sessions that may still be linked. Please check.', 'warning')
            
            flash(f'Invoice deleted, {updated_count} sessions and {mileage_updated_count} mileage entries were marked as uninvoiced.', 'success')
            
        except Exception as e:
            db.session.rollback()
            flash(f'Error deleting invoice: {str(e)}', 'error')
            
        return redirect(url_for('invoices.list_invoices'))
    else:
        abort(403)


@invoices_bp.route('/mark_sent/<invoice_number>', methods=['POST'])
@login_required
def mark_sent(invoice_number):
    if current_user.is_authenticated and current_user.user_type in ["admin", "super"]:
        invoice = Invoice.query.filter_by(invoice_number=invoice_number).first_or_404()
        client = invoice.client
        sent_date = date.today()
        due_date = sent_date + timedelta(days=7)

        # Build interventions list (use snapshot if available)
        interventions = Intervention.query.filter_by(invoice_number=invoice_number).order_by(Intervention.date, Intervention.start_time).all()
        import json as _json
        if invoice.invoice_items:
            try:
                items = _json.loads(invoice.invoice_items)
            except Exception:
                items = []
            items_map = {item.get('intervention_id'): item for item in items}
            for i in interventions:
                item = items_map.get(i.id)
                if item:
                    i.rate = item.get('rate', 0)
                    i.cost = item.get('cost', 0)
                    i._snapshot = item
                else:
                    from app.models import Activity
                    activity_map = {a.activity_name: a.activity_category for a in Activity.query.all()}
                    category = activity_map.get(i.intervention_type, '').lower()
                    if category == 'therapy':
                        rate = client.cost_therapy
                    elif category == 'supervision':
                        rate = client.cost_supervision
                    else:
                        rate = 0
                    i.rate = rate
                    try:
                        i.cost = float(i.duration) * float(rate)
                    except Exception:
                        i.cost = 0

        # prepare address and supervisor data
        parent_name = getattr(client, 'parentname', '')
        address = f"{client.address1}{', ' + client.address2 if client.address2 else ''}<br>{client.city}, {client.state} {client.zipcode}"
        supervisor = Employee.query.get(client.supervisor_id) if client and client.supervisor_id else None
        supervisor_name = f"{supervisor.firstname} {supervisor.lastname}" if supervisor else "N/A"
        supervisor_rba_number = supervisor.rba_number if supervisor else "N/A"

        # include any mileage line items from the invoice snapshot
        mileages = _extract_mileages(invoice)

        # Generate PDF and send email
        try:
            # Resolve org settings and logo context
            settings = get_org_settings()
            logo_b64 = settings.get('logo_b64')
            logo_url = settings.get('logo_url')
            logo_file_uri = settings.get('logo_file_uri')
            logo_web_path = settings.get('logo_web_path')
            

            html = render_template(
                'invoice_pdf.html',
                parent_name=parent_name,
                billing_address=address,
                client=client,
                invoice=invoice,
                invoice_number=invoice.invoice_number,
                invoice_date=_optional_invoice_date(invoice.invoiced_date),
                payby_date=_optional_invoice_date(invoice.payby_date),
                date_from=invoice.date_from.strftime('%Y-%m-%d'),
                date_to=invoice.date_to.strftime('%Y-%m-%d'),
                supervisor_name=supervisor_name,
                supervisor_rba_number=supervisor_rba_number,
                status=invoice.status or 'Pending',
                last_payment_date=_last_payment_date(invoice),
                interventions=interventions,
                mileages=mileages,
                org_name=settings['org_name'],
                org_address=settings['org_address'],
                org_email=settings['org_email'],
                payment_email=settings['payment_email'],
                org_phone=settings['org_phone'],
                logo_b64=logo_b64,
                logo_url=logo_url,
                logo_path=logo_file_uri or logo_web_path,
                download_time=datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            )
            pdf_bytes = HTML(string=html, base_url=request.url_root).write_pdf()
            
            subject = f"Invoice {invoice.invoice_number} from {settings['org_name']}"
            # Render nice HTML and plain text email templates for invoice
            body_text = render_template('email/invoice_email.txt', client=client, invoice=invoice, org_name=settings['org_name'])
            body_html = render_template('email/invoice_email.html', client=client, invoice=invoice, org_name=settings['org_name'])
            # Send to primary parent email and also to secondary parent email if present
            recipients = []
            if getattr(client, 'parentemail', None):
                recipients.append(client.parentemail)
            if getattr(client, 'parentemail2', None):
                recipients.append(client.parentemail2)
            # de-duplicate while preserving order
            seen = set()
            recipients = [x for x in recipients if x and not (x in seen or seen.add(x))]

            # Enforce testing override at call site: if testing_mode is set in AppSettings,
            # send emails only to testing_email to avoid accidental sends.
            try:
                appsettings_obj = settings.get('appsettings')
                if appsettings_obj and getattr(appsettings_obj, 'testing_mode', False) and getattr(appsettings_obj, 'testing_email', None):
                    test_addr = appsettings_obj.testing_email
                    # preserve original recipients in X-Original-To header via the email util
                    recipients = [test_addr]
            except Exception:
                pass

            sent = queue_email_with_pdf(recipients=recipients, subject=subject, body_text=body_text, pdf_bytes=pdf_bytes, filename=f"{invoice.invoice_number}.pdf", body_html=body_html)
            if sent:
                invoice.mark_as_sent(date.today())
                db.session.commit()
                flash('Invoice marked as Sent and is emailed to the client.', 'success')
            else:
                flash('Failed to enqueue invoice email to client. Invoice remains in Draft.', 'warning')
        except Exception as e:
            db.session.rollback()
            flash(f'Error generating/sending invoice: {str(e)}. Invoice remains in Draft.', 'danger')

        return redirect(url_for('invoices.list_invoices'))
    else:
        abort(403)


@invoices_bp.route('/email_invoice/<invoice_number>', methods=['POST'])
@login_required
def email_invoice(invoice_number):
    if current_user.is_authenticated and current_user.user_type in ["admin", "super"]:
        invoice = Invoice.query.filter_by(invoice_number=invoice_number).first_or_404()
        client = invoice.client

        # Build interventions list (use snapshot if available)
        interventions = Intervention.query.filter_by(invoice_number=invoice_number).order_by(Intervention.date, Intervention.start_time).all()
        import json as _json
        if invoice.invoice_items:
            try:
                items = _json.loads(invoice.invoice_items)
            except Exception:
                items = []
            items_map = {item.get('intervention_id'): item for item in items}
            for i in interventions:
                item = items_map.get(i.id)
                if item:
                    i.rate = item.get('rate', 0)
                    i.cost = item.get('cost', 0)
                    i._snapshot = item
                else:
                    from app.models import Activity
                    activity_map = {a.activity_name: a.activity_category for a in Activity.query.all()}
                    category = activity_map.get(i.intervention_type, '').lower()
                    if category == 'therapy':
                        rate = client.cost_therapy
                    elif category == 'supervision':
                        rate = client.cost_supervision
                    else:
                        rate = 0
                    i.rate = rate
                    try:
                        i.cost = float(i.duration) * float(rate)
                    except Exception:
                        i.cost = 0

        # prepare address and supervisor data
        parent_name = getattr(client, 'parentname', '')
        address = f"{client.address1}{', ' + client.address2 if client.address2 else ''}<br>{client.city}, {client.state} {client.zipcode}"
        supervisor = Employee.query.get(client.supervisor_id) if client and client.supervisor_id else None
        supervisor_name = f"{supervisor.firstname} {supervisor.lastname}" if supervisor else "N/A"
        supervisor_rba_number = supervisor.rba_number if supervisor else "N/A"

        # include any mileage line items from the invoice snapshot
        mileages = _extract_mileages(invoice)

        # Generate PDF and send email
        try:
            # Resolve org settings and logo context
            settings = get_org_settings()
            logo_b64 = settings.get('logo_b64')
            logo_url = settings.get('logo_url')
            logo_file_uri = settings.get('logo_file_uri')
            logo_web_path = settings.get('logo_web_path')
            

            html = render_template(
                'invoice_pdf.html',
                parent_name=parent_name,
                billing_address=address,
                client=client,
                invoice=invoice,
                invoice_number=invoice.invoice_number,
                invoice_date=_optional_invoice_date(invoice.invoiced_date),
                payby_date=_optional_invoice_date(invoice.payby_date),
                date_from=invoice.date_from.strftime('%Y-%m-%d'),
                date_to=invoice.date_to.strftime('%Y-%m-%d'),
                supervisor_name=supervisor_name,
                supervisor_rba_number=supervisor_rba_number,
                status=invoice.status or 'Pending',
                last_payment_date=_last_payment_date(invoice),
                interventions=interventions,
                # include mileage records extracted from invoice_items snapshot (if any)
                mileages=mileages,
                org_name=settings['org_name'],
                org_address=settings['org_address'],
                org_email=settings['org_email'],
                payment_email=settings['payment_email'],
                org_phone=settings['org_phone'],
                logo_b64=logo_b64,
                logo_url=logo_url,
                logo_path=logo_file_uri or logo_web_path,
                download_time=datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            )
            pdf_bytes = HTML(string=html, base_url=request.url_root).write_pdf()
            
            subject = f"Invoice {invoice.invoice_number} from {settings['org_name']}"
            # Render appropriate email templates based on invoice status
            if invoice.status == 'Paid':
                paid_date = invoice.paid_date.strftime('%Y-%m-%d') if invoice.paid_date else ''
                body_text = render_template('email/paid_invoice_email.txt', client=client, invoice=invoice, org_name=settings['org_name'], paid_date=paid_date)
                body_html = render_template('email/paid_invoice_email.html', client=client, invoice=invoice, org_name=settings['org_name'], paid_date=paid_date)
            else:
                body_text = render_template('email/invoice_email.txt', client=client, invoice=invoice, org_name=settings['org_name'])
                body_html = render_template('email/invoice_email.html', client=client, invoice=invoice, org_name=settings['org_name'])
            # Send to primary parent email and also to secondary parent email if present
            recipients = []
            if getattr(client, 'parentemail', None):
                recipients.append(client.parentemail)
            if getattr(client, 'parentemail2', None):
                recipients.append(client.parentemail2)
            # de-duplicate while preserving order
            seen = set()
            recipients = [x for x in recipients if x and not (x in seen or seen.add(x))]

            # Enforce testing override at call site: if testing_mode is set in AppSettings,
            # send emails only to testing_email to avoid accidental sends.
            try:
                appsettings_obj = settings.get('appsettings')
                if appsettings_obj and getattr(appsettings_obj, 'testing_mode', False) and getattr(appsettings_obj, 'testing_email', None):
                    test_addr = appsettings_obj.testing_email
                    # preserve original recipients in X-Original-To header via the email util
                    recipients = [test_addr]
            except Exception:
                pass

            sent = queue_email_with_pdf(recipients=recipients, subject=subject, body_text=body_text, pdf_bytes=pdf_bytes, filename=f"{invoice.invoice_number}.pdf", body_html=body_html)
            if sent:
                flash('Invoice emailed to client.', 'success')
            else:
                flash('Failed to enqueue invoice email to client.', 'warning')
        except Exception as e:
            flash(f'Error generating/sending invoice: {str(e)}.', 'danger')

        return redirect(url_for('invoices.list_invoices'))
    else:
        abort(403)


@invoices_bp.route('/mark_draft/<invoice_number>', methods=['POST'])
@login_required
def mark_draft(invoice_number):
    if current_user.is_authenticated and current_user.user_type in ["admin", "super"]:
        invoice = Invoice.query.filter_by(invoice_number=invoice_number).first_or_404()
        invoice.reset_to_draft()
        db.session.commit()
        flash('Invoice sent back to Draft.', 'success')
        return redirect(url_for('invoices.list_invoices'))
    else:
        abort(403)


@invoices_bp.route('/mark_paid/<invoice_number>', methods=['POST'])
@login_required
def mark_paid(invoice_number):
    if current_user.is_authenticated and current_user.user_type in ["admin", "super"]:
        invoice = Invoice.query.filter_by(invoice_number=invoice_number).first_or_404()
        try:
            paid_date = datetime.strptime(request.form.get('paid_date'), '%Y-%m-%d').date()
        except Exception:
            flash('A valid payment date is required.', 'warning')
            return redirect(url_for('invoices.list_invoices'))
        if paid_date > date.today():
            flash('Payment date cannot be in the future.', 'warning')
            return redirect(url_for('invoices.list_invoices'))

        payment_amount_raw = (request.form.get('amount') or '').strip()
        try:
            payment_amount = float(payment_amount_raw) if payment_amount_raw else invoice.pending_amount
        except ValueError:
            flash('Payment amount must be a valid number.', 'warning')
            return redirect(url_for('invoices.list_invoices'))

        transaction_number = (request.form.get('transaction_number') or '').strip() or None
        payment_comments = request.form.get('payment_comments', '').strip()

        try:
            payment = invoice.add_payment(
                amount=payment_amount,
                payment_date=paid_date,
                transaction_number=transaction_number,
                payment_comments=payment_comments,
            )
            db.session.commit()
        except ValueError as exc:
            flash(str(exc), 'warning')
            return redirect(url_for('invoices.list_invoices'))
        
        # Send notification email to client parent about each new payment with invoice PDF attached
        try:
            client = Client.query.get(invoice.client_id)
            settings = get_org_settings()
            if client and client.parentemail:
                # Generate invoice PDF
                interventions = Intervention.query.filter_by(invoice_number=invoice_number).order_by(Intervention.date, Intervention.start_time).all()
                
                # Use invoice_items snapshot if available; otherwise fall back to calculating from current rates
                if invoice.invoice_items:
                    try:
                        items = json.loads(invoice.invoice_items)
                    except Exception:
                        items = []
                    items_map = {item.get('intervention_id'): item for item in items}
                    for i in interventions:
                        item = items_map.get(i.id)
                        if item:
                            i.rate = item.get('rate', 0)
                            i.cost = item.get('cost', 0)
                            i._snapshot = item
                        else:
                            from app.models import Activity
                            activity_map = {a.activity_name: a.activity_category for a in Activity.query.all()}
                            category = activity_map.get(i.intervention_type, '').lower()
                            if category == 'therapy':
                                rate = client.cost_therapy
                            elif category == 'supervision':
                                rate = client.cost_supervision
                            else:
                                rate = 0
                            i.rate = rate
                            try:
                                i.cost = float(i.duration) * float(rate)
                            except Exception:
                                i.cost = 0
                
                # include any mileage line items from the invoice snapshot
                mileages = _extract_mileages(invoice)
                
                parent_name = getattr(client, 'parent_name', '')
                address = f"{client.address1}{', ' + client.address2 if client.address2 else ''}<br>{client.city}, {client.state} {client.zipcode}"
                supervisor = Employee.query.get(client.supervisor_id) if client and client.supervisor_id else None
                supervisor_name = f"{supervisor.firstname} {supervisor.lastname}" if supervisor else "N/A"
                supervisor_rba_number = supervisor.rba_number if supervisor else "N/A"
                
                logo_b64 = settings.get('logo_b64')
                logo_url = settings.get('logo_url')
                logo_file_uri = settings.get('logo_file_uri')
                logo_web_path = settings.get('logo_web_path')
                
                html = render_template(
                    'invoice_pdf.html',
                    parent_name=parent_name,
                    billing_address=address,
                    client=client,
                    invoice=invoice,
                    invoice_number=invoice.invoice_number,
                    invoice_date=_optional_invoice_date(invoice.invoiced_date),
                    payby_date=_optional_invoice_date(invoice.payby_date),
                    date_from=invoice.date_from.strftime('%Y-%m-%d'),
                    date_to=invoice.date_to.strftime('%Y-%m-%d'),
                    supervisor_name=supervisor_name,
                    supervisor_rba_number=supervisor_rba_number,
                    status=invoice.payment_status,
                    last_payment_date=_last_payment_date(invoice),
                    interventions=interventions,
                    # mileages list may be empty if no mileage entries exist
                    mileages=mileages,
                    org_name=settings['org_name'],
                    org_address=settings['org_address'],
                    org_email=settings['org_email'],
                    payment_email=settings['payment_email'],
                    org_phone=settings['org_phone'],
                    logo_b64=logo_b64,
                    logo_url=logo_url,
                    logo_path=logo_file_uri or logo_web_path,
                    download_time=datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                )
                
                pdf_bytes = HTML(string=html, base_url=request.url_root).write_pdf()
                
                # Create filename for PDF attachment
                download_time_str = datetime.now().strftime('%Y%m%d%H%M%S')
                date_range_str = f"{invoice.date_from.strftime('%Y%m%d')}-{invoice.date_to.strftime('%Y%m%d')}"
                first_three = client.firstname[:3].upper() if client.firstname else ''
                last_three = client.lastname[:3].upper() if client.lastname else ''
                client_name_code = f"{first_three}{last_three}"
                pdf_filename = f"{invoice.invoice_number}_{date_range_str}_{client_name_code}_{download_time_str}.pdf"
                
                # Prepare email content
                payment_status_label = 'Paid' if invoice.payment_status == 'Paid' else 'Partially Paid'
                subject = f"{settings['org_name']} - Invoice {invoice.invoice_number} {payment_status_label}"
                body_text = render_template(
                    'email/paid_invoice_email.txt',
                    invoice=invoice,
                    client=client,
                    paid_date=paid_date.strftime('%Y-%m-%d'),
                    org_name=settings['org_name'],
                    payment_status=payment_status_label,
                    payment_amount=payment.amount,
                    pending_amount=invoice.pending_amount
                )
                body_html = render_template(
                    'email/paid_invoice_email.html',
                    invoice=invoice,
                    client=client,
                    paid_date=paid_date.strftime('%Y-%m-%d'),
                    payment_status=payment_status_label,
                    payment_amount=payment.amount,
                    pending_amount=invoice.pending_amount
                )
                
                # Send email with PDF attachment
                queue_email_with_pdf(
                    recipients=client.parentemail,
                    subject=subject,
                    body_text=body_text,
                    body_html=body_html,
                    pdf_bytes=pdf_bytes,
                    filename=pdf_filename
                )
        except Exception as e:
            # Log but don't fail the payment marking if email fails
            current_app.logger.exception(f'Failed to send paid invoice email for {invoice_number}: {e}')
        
        flash(f'Payment of {payment.amount:.2f} recorded for invoice {invoice_number}.', 'success')
        return redirect(url_for('invoices.list_invoices'))
    else:
        abort(403)


@invoices_bp.route('/send_reminder/<invoice_number>', methods=['POST'])
@login_required
def send_reminder(invoice_number):
    """Manually trigger sending a reminder email for an unpaid invoice."""
    if current_user.is_authenticated and current_user.user_type in ["admin", "super"]:
        try:
            from app.utils.invoice_reminder import send_invoice_reminder
            
            invoice = Invoice.query.filter_by(invoice_number=invoice_number).first_or_404()
            
            # Only allow reminders for invoices that are in the 'Sent' state
            if invoice.status != 'Sent':
                flash('Reminders can only be sent for invoices with status Sent.', 'warning')
                return redirect(url_for('invoices.list_invoices'))
            
            # Get app settings
            settings = AppSettings.get()
            if not settings:
                flash('Application settings not configured.', 'danger')
                return redirect(url_for('invoices.list_invoices'))
            
            # Check if Gmail is configured
            if not settings.gmail_client_id or not settings.gmail_client_secret or not settings.gmail_refresh_token:
                flash('Gmail OAuth not configured. Please configure it in Application Settings.', 'danger')
                return redirect(url_for('invoices.list_invoices'))
            
            # Send the reminder
            success = send_invoice_reminder(invoice, settings)
            
            if success:
                flash(f'Reminder sent successfully for invoice {invoice_number}. Total reminders sent: {invoice.reminder_count}', 'success')
            else:
                flash(f'Failed to send reminder for invoice {invoice_number}. Check logs for details.', 'danger')
            
        except Exception as e:
            current_app.logger.exception(f'Error sending reminder for invoice {invoice_number}: {e}')
            flash(f'Error sending reminder: {str(e)}', 'danger')
        
        return redirect(url_for('invoices.list_invoices'))
    else:
        abort(403)
