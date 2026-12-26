import importlib.util
import json
import os
import unittest
from datetime import date, time
from pathlib import Path

os.environ['DATABASE_URL'] = 'sqlite:///:memory:'
os.environ['SECRET_KEY'] = 'unit-test-secret-key'

from app import create_app, db
from app.models import (
    Activity,
    Client,
    Designation,
    Employee,
    Intervention,
    Invoice,
    PayStub,
    PayStubItem,
)


_dashboard_spec = importlib.util.spec_from_file_location(
    'dashboard_routes',
    Path(__file__).parents[1] / 'app.py',
)
_dashboard_routes = importlib.util.module_from_spec(_dashboard_spec)
_dashboard_spec.loader.exec_module(_dashboard_routes)


class DashboardMonthlyChartTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app()
        self.app.config['TESTING'] = True
        self.app_context = self.app.app_context()
        self.app_context.push()
        db.drop_all()
        db.create_all()

        db.session.add(Designation(designation='Behaviour Analyst'))
        db.session.add(Designation(designation='Therapist'))
        db.session.add(Activity(activity_name='Session', activity_category='Therapy'))
        self.employee = Employee(
            firstname='Alex',
            lastname='Analyst',
            position='Behaviour Analyst',
            rba_number=None,
            email='alex@example.com',
            cell='5555555555',
        )
        self.employee.profile_pic = 'data/profile_pic/alex.png'
        self.therapist = Employee(
            firstname='Taylor',
            lastname='Therapist',
            position='Therapist',
            rba_number=None,
            email='taylor@example.com',
            cell='5555555556',
        )
        db.session.add(self.employee)
        db.session.add(self.therapist)
        self.client_record = Client(
            firstname='Jamie',
            lastname='Client',
            dob=date(1990, 1, 1),
            gender='Other',
            address1='123 Main St',
            address2='',
            city='Toronto',
            state='ON',
            zipcode='M1M1M1',
            supervisor_id=None,
            cost_therapy=100.0,
        )
        db.session.add(self.client_record)
        db.session.flush()

        self.invoice = Invoice(
            invoice_number='INVTEST0001',
            invoiced_date=date(2026, 4, 5),
            payby_date=date(2026, 5, 5),
            client_id=self.client_record.id,
            date_from=date(2026, 3, 1),
            date_to=date(2026, 4, 30),
            total_cost=400.0,
            status='Sent',
            paid_date=None,
            payment_comments='',
            invoice_items='[]',
        )
        db.session.add(self.invoice)
        db.session.flush()
        self.invoice.add_payment(amount=200.0, payment_date=date(2026, 5, 5))

        session_items = []
        for employee, session_date, duration, cost in [
            (self.employee, date(2026, 3, 15), 2.0, 120.0),
            (self.therapist, date(2026, 3, 20), 1.0, 80.0),
            (self.therapist, date(2026, 4, 15), 1.0, 200.0),
        ]:
            intervention = Intervention(
                client_id=self.client_record.id,
                employee_id=employee.id,
                intervention_type='Session',
                date=session_date,
                start_time=time(9, 0),
                end_time=time(11, 0),
                duration=duration,
                file_names='[]',
                invoiced=True,
                invoice_number=self.invoice.invoice_number,
            )
            db.session.add(intervention)
            session_items.append((intervention, cost))
        db.session.flush()
        self.invoice.invoice_items = json.dumps([
            {
                'type': 'intervention',
                'intervention_id': intervention.id,
                'cost': cost,
            }
            for intervention, cost in session_items
        ])
        db.session.commit()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.app_context.pop()

    def test_collection_and_earner_amounts_follow_session_dates_and_invoice_items(self):
        march_data = _dashboard_routes.get_dashboard_monthly_charts(2026, 3)
        april_data = _dashboard_routes.get_dashboard_monthly_charts(2026, 4)

        self.assertEqual(march_data['total_invoiced'], 300.0)
        self.assertEqual(march_data['received'], 150.0)
        self.assertEqual(april_data['total_invoiced'], 100.0)
        self.assertEqual(april_data['received'], 50.0)
        self.assertEqual(march_data['top_analyst_earners'][0]['amount'], 120.0)
        self.assertEqual(march_data['top_therapist_earners'][0]['amount'], 80.0)
        self.assertEqual(april_data['top_therapist_earners'][0]['amount'], 200.0)
        self.assertEqual(
            march_data['top_analyst_earners'][0]['profile_pic'],
            'data/profile_pic/alex.png',
        )

    def test_legacy_invoice_without_session_snapshots_uses_client_rate(self):
        self.invoice.invoice_items = None
        db.session.commit()

        march_data = _dashboard_routes.get_dashboard_monthly_charts(2026, 3)

        self.assertEqual(march_data['top_analyst_earners'][0]['amount'], 200.0)
        self.assertEqual(march_data['top_therapist_earners'][0]['amount'], 100.0)

    def test_paid_session_amount_is_reported_without_invoice_receipts(self):
        invoice = Invoice(
            invoice_number='INVTEST0002',
            invoiced_date=date(2026, 11, 30),
            payby_date=date(2026, 12, 30),
            client_id=self.client_record.id,
            date_from=date(2026, 11, 1),
            date_to=date(2026, 11, 30),
            total_cost=200.0,
            status='Sent',
            paid_date=None,
            payment_comments='',
            invoice_items='[]',
        )
        db.session.add(invoice)
        db.session.flush()

        intervention = Intervention(
            client_id=self.client_record.id,
            employee_id=self.employee.id,
            intervention_type='Session',
            date=date(2026, 11, 15),
            start_time=time(9, 0),
            end_time=time(10, 0),
            duration=1.0,
            file_names='[]',
            invoiced=True,
            invoice_number=invoice.invoice_number,
        )
        db.session.add(intervention)
        db.session.flush()

        paystub = PayStub(
            employee_id=self.employee.id,
            period_start=date(2026, 11, 1),
            period_end=date(2026, 11, 30),
            generated_date=date(2026, 12, 1),
            total_hours=1.0,
            total_amount=75.0,
        )
        db.session.add(paystub)
        db.session.flush()
        db.session.add(PayStubItem(
            paystub_id=paystub.id,
            intervention_id=intervention.id,
            client_id=self.client_record.id,
            rate=75.0,
            hours=1.0,
            amount=75.0,
        ))
        db.session.commit()

        november_data = _dashboard_routes.get_dashboard_monthly_charts(2026, 11)

        self.assertEqual(november_data['financial_total_invoiced'], 200.0)
        self.assertEqual(november_data['financial_received'], 0.0)
        self.assertEqual(november_data['financial_paid'], 75.0)
        self.assertEqual(november_data['financial_earning'], -75.0)
        self.assertEqual(november_data['top_analyst_payouts'][0]['amount'], 75.0)

    def test_dashboard_invoice_status_cards_include_partial_and_draft_invoices(self):
        draft_invoice = Invoice(
            invoice_number='INVDRAFT0001',
            invoiced_date=None,
            payby_date=None,
            client_id=self.client_record.id,
            date_from=date(2026, 12, 1),
            date_to=date(2026, 12, 31),
            total_cost=250.0,
            status='Draft',
            paid_date=None,
            payment_comments='',
            invoice_items='[]',
        )
        db.session.add(draft_invoice)
        db.session.commit()

        cards = _dashboard_routes.get_dashboard_invoice_status_cards()

        sent_card = next(
            (item for item in cards['sent'] if item['invoice_number'] == self.invoice.invoice_number),
            None,
        )
        draft_card = next(
            (item for item in cards['draft'] if item['invoice_number'] == draft_invoice.invoice_number),
            None,
        )
        self.assertIsNotNone(sent_card)
        self.assertEqual(sent_card['pending_amount'], 200.0)
        self.assertEqual(sent_card['client_name'], 'Jamie Client')
        self.assertEqual(sent_card['due_date'], '2026-05-05')
        self.assertIsNotNone(draft_card)
        self.assertEqual(draft_card['pending_amount'], 250.0)


if __name__ == '__main__':
    unittest.main()
