import os
import unittest
from datetime import date

os.environ['DATABASE_URL'] = 'sqlite:///:memory:'
os.environ['SECRET_KEY'] = 'unit-test-secret-key'

from jinja2 import ChoiceLoader, DictLoader

from app import create_app, db
from app.clients.views import clients_bp
from app.employees.views import employees_bp
from app.models import Client, Designation, Employee


class ClientCardSupervisorAvatarTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app()
        self.app.config['TESTING'] = True
        self.app.config['WTF_CSRF_ENABLED'] = False
        self.app.register_blueprint(clients_bp, url_prefix='/clients')
        self.app.register_blueprint(employees_bp, url_prefix='/employees')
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

        db.session.add(Designation(designation='Therapist'))
        self.admin = Employee(
            firstname='Admin',
            lastname='User',
            position='Therapist',
            rba_number=None,
            email='admin@example.com',
            cell='5555555555',
            user_type='admin',
            login_enabled=True,
        )
        self.supervisor = Employee(
            firstname='Alex',
            lastname='Ng',
            position='Therapist',
            rba_number=None,
            email='alex@example.com',
            cell='5555555556',
        )
        self.supervisor.profile_pic = 'data/profile_pic/supervisor.png'
        db.session.add_all([self.admin, self.supervisor])
        db.session.flush()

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
            supervisor_id=self.supervisor.id,
        )
        db.session.add(self.client_record)
        db.session.commit()

        self.browser = self.app.test_client()
        with self.browser.session_transaction() as session:
            session['_user_id'] = str(self.admin.id)
            session['_fresh'] = True

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.app_context.pop()

    def test_client_card_displays_supervisor_photo(self):
        response = self.browser.get('/clients/cards')

        self.assertEqual(response.status_code, 200)
        self.assertIn(b'class="directory-person-avatar client-directory-supervisor-avatar"', response.data)
        self.assertIn(b'<img class="client-directory-supervisor-photo" src="/profile_pic/supervisor.png"', response.data)
        self.assertIn(b'directory-status-dot-active', response.data)
        self.assertIn(b'AN', response.data)
        self.assertIn(b'href="/employees/info/2"', response.data)

    def test_client_card_uses_supervisor_initials_without_photo(self):
        self.supervisor.profile_pic = None
        self.supervisor.is_active = False
        db.session.commit()

        response = self.browser.get('/clients/cards')

        self.assertEqual(response.status_code, 200)
        self.assertIn(b'class="directory-person-avatar client-directory-supervisor-avatar"', response.data)
        self.assertNotIn(b'class="client-directory-supervisor-photo"', response.data)
        self.assertIn(b'directory-status-dot-inactive', response.data)
        self.assertIn(b'AN', response.data)

    def test_employee_card_displays_available_profile_photo(self):
        response = self.browser.get('/employees/list')

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            b'<img class="avatar-photo" src="/profile_pic/supervisor.png" alt="" onerror="this.remove()">',
            response.data,
        )
        self.assertIn(b'AN', response.data)

    def test_employee_card_uses_initials_for_generated_organization_logo(self):
        logo_filename = f'user_{self.supervisor.id}_logo.png'
        self.supervisor.profile_pic = f'data/profile_pic/{logo_filename}'
        db.session.commit()

        response = self.browser.get('/employees/list')

        self.assertEqual(response.status_code, 200)
        self.assertIn(b'AN', response.data)
        self.assertNotIn(f'src="/profile_pic/{logo_filename}"'.encode(), response.data)

    def test_new_employee_uses_initials_without_organization_logo(self):
        response = self.browser.post('/employees/add', data={
            'firstname': 'New',
            'lastname': 'Staff',
            'position': 'Therapist',
            'email': 'new.staff@example.com',
            'cell': '4165550123',
            'address1': '',
            'address2': '',
            'city': '',
            'state': 'ON',
            'zipcode': '',
            'basepay': '45.00',
        })

        self.assertEqual(response.status_code, 302)
        employee = Employee.query.filter_by(email='new.staff@example.com').one()
        self.assertIsNone(employee.profile_pic)

        cards_response = self.browser.get('/employees/list')
        self.assertEqual(cards_response.status_code, 200)
        self.assertIn(b'NS', cards_response.data)
        self.assertNotIn(f'user_{employee.id}_logo.'.encode(), cards_response.data)


if __name__ == '__main__':
    unittest.main()
