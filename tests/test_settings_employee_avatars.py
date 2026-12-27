import os
import unittest
from datetime import date

os.environ['DATABASE_URL'] = 'sqlite:///:memory:'
os.environ['SECRET_KEY'] = 'unit-test-secret-key'

from jinja2 import ChoiceLoader, DictLoader

from app import create_app, db
from app.payroll.views import payroll_bp
from app.users.views import users_bp
from app.models import Designation, Employee, PayRate


class SettingsEmployeeAvatarTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app()
        self.app.config['TESTING'] = True
        self.app.config['WTF_CSRF_ENABLED'] = False
        self.app.register_blueprint(users_bp, url_prefix='/users')
        self.app.register_blueprint(payroll_bp, url_prefix='/payroll')
        self.app.jinja_loader = ChoiceLoader([
            DictLoader({
                'base.html': (
                    '{% block styles %}{% endblock %}'
                    '{% block body_class %}{% endblock %}'
                    '{% block page_banner %}{% endblock %}'
                    '{% block content %}{% endblock %}'
                    '{% block scripts %}{% endblock %}'
                )
            }),
            self.app.jinja_loader,
        ])
        self.app_context = self.app.app_context()
        self.app_context.push()
        db.drop_all()
        db.create_all()

        db.session.add_all([
            Designation(designation='Administrator'),
            Designation(designation='Therapist'),
        ])
        self.admin = Employee(
            firstname='Admin',
            lastname='User',
            position='Administrator',
            rba_number=None,
            email='admin@example.com',
            cell='5555555555',
            user_type='admin',
            login_enabled=True,
        )
        self.employee = Employee(
            firstname='Test',
            lastname='Therapist',
            position='Therapist',
            rba_number=None,
            email='test@example.com',
            cell='5555555556',
            user_type='therapist',
            login_enabled=True,
        )
        self.employee.profile_pic = 'data/profile_pic/test-therapist.png'
        db.session.add_all([self.admin, self.employee])
        db.session.flush()
        db.session.add(PayRate(
            employee_id=self.employee.id,
            client_id=None,
            rate=45.0,
            effective_date=date(2026, 1, 1),
        ))
        db.session.commit()

        self.browser = self.app.test_client()
        with self.browser.session_transaction() as session:
            session['_user_id'] = str(self.admin.id)
            session['_fresh'] = True

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.app_context.pop()

    def test_users_and_pay_rates_show_employee_profile_photos(self):
        for path in ('/users/list', '/payroll/payrates'):
            response = self.browser.get(path)

            self.assertEqual(response.status_code, 200)
            self.assertIn(
                b'<img class="avatar-photo" src="/profile_pic/test-therapist.png" alt="" onerror="this.remove()">',
                response.data,
            )
            self.assertIn(b'Test Therapist', response.data)

    def test_admin_users_list_shows_2fa_app_and_device(self):
        self.employee.two_factor_enabled = True
        self.employee.two_factor_authenticator_app = 'Microsoft Authenticator'
        self.employee.two_factor_device_name = 'Work phone'
        db.session.commit()

        response = self.browser.get('/users/list')

        self.assertEqual(response.status_code, 200)
        self.assertIn(b'Microsoft Authenticator', response.data)
        self.assertIn(b'Work phone', response.data)
        self.assertIn(b'2FA Setup', response.data)


if __name__ == '__main__':
    unittest.main()
