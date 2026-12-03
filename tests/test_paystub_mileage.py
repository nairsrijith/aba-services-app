import os
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace

os.environ['DATABASE_URL'] = 'sqlite:///:memory:'

from jinja2 import ChoiceLoader, DictLoader, Environment, FileSystemLoader, select_autoescape

from app import create_app, db
from app.models import Client, Designation, Employee, Mileage, MileageRate, PayStub
from app.payroll.views import payroll_bp


class PaystubMileageTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app()
        self.app.config['TESTING'] = True
        self.app.config['WTF_CSRF_ENABLED'] = False
        self.app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///:memory:'
        self.app_context = self.app.app_context()
        self.app_context.push()
        self.app.register_blueprint(payroll_bp, url_prefix='/payroll')
        db.drop_all()
        db.create_all()

        db.session.add(Designation(designation='Therapist'))
        self.employee = Employee(
            firstname='Sam',
            lastname='Staff',
            position='Therapist',
            rba_number=None,
            email='sam@example.com',
            cell='5555555555',
            user_type='admin',
            is_active=True,
            login_enabled=True,
        )
        db.session.add(self.employee)
        db.session.flush()

        self.client_record = Client(
            firstname='Jane',
            lastname='Client',
            dob=date(1990, 1, 1),
            gender='Female',
            address1='123 Main St',
            address2='',
            city='Toronto',
            state='ON',
            zipcode='M1M1M1',
            supervisor_id=None,
            is_active=True,
        )
        db.session.add(self.client_record)
        self.rate = MileageRate(rate=0.5, effective_date=date(2026, 1, 1))
        db.session.add(self.rate)
        db.session.commit()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.app_context.pop()

    def test_paid_mileage_is_associated_with_and_displayed_on_its_paystub(self):
        mileage = Mileage(
            employee_id=self.employee.id,
            client_id=self.client_record.id,
            date=date(2026, 1, 15),
            distance=10,
            mileage_rate_id=self.rate.id,
            description='Travel to client',
        )
        db.session.add(mileage)
        db.session.commit()

        browser = self.app.test_client()
        with browser.session_transaction() as session:
            session['_user_id'] = str(self.employee.id)
            session['_fresh'] = True

        response = browser.post('/payroll/paystubs/create', data={
            'employee': str(self.employee.id),
            'start_date': '2026-01-01',
            'end_date': '2026-01-31',
            'save': '1',
        })
        self.assertEqual(response.status_code, 302)

        paystub = PayStub.query.one()
        self.assertTrue(mileage.is_paid)
        self.assertEqual(mileage.paystub_id, paystub.id)
        self.assertEqual(paystub.mileage_entries, [mileage])

        templates = Path(__file__).parents[1] / 'app' / 'payroll' / 'templates'
        environment = Environment(
            loader=ChoiceLoader([
                DictLoader({
                    'base.html': (
                        '{% block body_class %}{% endblock %}'
                        '{% block styles %}{% endblock %}'
                        '{% block page_banner %}{% endblock %}'
                        '{% block content %}{% endblock %}'
                    )
                }),
                FileSystemLoader(str(templates)),
            ]),
            autoescape=select_autoescape(['html']),
        )
        environment.globals['url_for'] = lambda *args, **kwargs: '#'
        environment.globals['current_org_name'] = lambda: 'Test Organization'
        environment.globals['current_org_logo'] = lambda: '#'

        detail_html = environment.get_template('view_paystub.html').render(
            paystub=paystub,
            current_user=SimpleNamespace(user_type='admin'),
        )
        actions = detail_html[detail_html.index('employee-form-header-actions'):]
        self.assertLess(actions.index('Download PDF'), actions.index('>Email</button>'))
        self.assertLess(actions.index('>Email</button>'), actions.index('Back to List'))

        pdf_html = environment.get_template('paystub_pdf.html').render(
            paystub=paystub,
            download_time='2026/02/01 12:00:00',
            org_address='Test Address',
            org_phone='555-555-5555',
            org_email='test@example.com',
            logo_b64=None,
            logo_url=None,
            logo_path=None,
        )
        for rendered in (detail_html, pdf_html):
            self.assertIn('Travel to client', rendered)
            self.assertIn('10.00 km', rendered)
            self.assertIn('5.00', rendered)

        response = browser.post(f'/payroll/paystubs/{paystub.id}/delete')
        self.assertEqual(response.status_code, 302)
        db.session.refresh(mileage)
        self.assertFalse(mileage.is_paid)
        self.assertIsNone(mileage.paystub_id)
