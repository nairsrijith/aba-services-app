import importlib.util
import os
import unittest
from datetime import date, time
from pathlib import Path

os.environ['DATABASE_URL'] = 'sqlite:///:memory:'

from app import create_app, db
from app.models import Activity, Client, Designation, Employee, Intervention, Invoice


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
        db.session.add(Activity(activity_name='Session', activity_category='Direct'))
        self.employee = Employee(
            firstname='Alex',
            lastname='Analyst',
            position='Behaviour Analyst',
            rba_number=None,
            email='alex@example.com',
            cell='5555555555',
        )
        db.session.add(self.employee)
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
            total_cost=300.0,
            status='Sent',
            paid_date=None,
            payment_comments='',
            invoice_items='[]',
        )
        db.session.add(self.invoice)
        db.session.flush()
        self.invoice.add_payment(amount=150.0, payment_date=date(2026, 5, 5))

        for session_date, duration in [
            (date(2026, 3, 15), 2.0),
            (date(2026, 4, 15), 1.0),
        ]:
            db.session.add(Intervention(
                client_id=self.client_record.id,
                employee_id=self.employee.id,
                intervention_type='Session',
                date=session_date,
                start_time=time(9, 0),
                end_time=time(11, 0),
                duration=duration,
                file_names='[]',
                invoiced=True,
                invoice_number=self.invoice.invoice_number,
            ))
        db.session.commit()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.app_context.pop()

    def test_collection_amounts_follow_session_dates_not_invoice_or_payment_dates(self):
        march_data = _dashboard_routes.get_dashboard_monthly_charts(2026, 3)
        april_data = _dashboard_routes.get_dashboard_monthly_charts(2026, 4)

        self.assertEqual(march_data['total_invoiced'], 200.0)
        self.assertEqual(march_data['received'], 100.0)
        self.assertEqual(april_data['total_invoiced'], 100.0)
        self.assertEqual(april_data['received'], 50.0)


if __name__ == '__main__':
    unittest.main()
