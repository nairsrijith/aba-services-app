import os
import tempfile
import unittest
from io import BytesIO

os.environ['DATABASE_URL'] = 'sqlite:///:memory:'
os.environ['SECRET_KEY'] = 'unit-test-secret-key'

from jinja2 import ChoiceLoader, DictLoader
from PIL import Image

from app import create_app, db
from app.models import Designation, Employee
from app.utils.two_factor import generate_totp_code
from app.users.views import users_bp


class ProfileUpdateTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app()
        self.app.config['TESTING'] = True
        self.app.config['WTF_CSRF_ENABLED'] = False
        self.app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///:memory:'
        self.profile_upload_dir = tempfile.TemporaryDirectory()
        self.app.config['PROFILE_PIC_FOLDER'] = self.profile_upload_dir.name
        self.app.register_blueprint(users_bp, url_prefix='/users')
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
        self.employee = Employee(
            firstname='Alex',
            lastname='Smith',
            position='Therapist',
            rba_number=None,
            email='alex@example.com',
            cell='4165550100',
            user_type='therapist',
            login_enabled=True,
        )
        self.employee.two_factor_enabled = True
        db.session.add(self.employee)
        db.session.commit()

        self.client = self.app.test_client()
        with self.client.session_transaction() as session:
            session['_user_id'] = str(self.employee.id)
            session['_fresh'] = True

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.app_context.pop()
        self.profile_upload_dir.cleanup()

    def test_profile_information_cannot_change_name_email_or_designation(self):
        response = self.client.get('/users/update_profile')
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'id="profile-firstname"', response.data)
        self.assertIn(b'id="profile-lastname"', response.data)
        self.assertIn(b'id="profile-email"', response.data)
        self.assertIn(b'id="profile-designation"', response.data)
        self.assertNotIn(b'name="firstname"', response.data)
        self.assertNotIn(b'name="lastname"', response.data)

        response = self.client.post('/users/update_profile', data={
            'action': 'update_information',
            'firstname': 'alexandra',
            'lastname': 'jones',
            'cell': '416-555-0101',
            'address1': '12 main street',
            'address2': 'unit 4',
            'city': 'toronto',
            'state': 'ON',
            'zipcode': 'm1m1m1',
            'email': 'changed@example.com',
            'position': 'Administrator',
        })

        self.assertEqual(response.status_code, 302)
        db.session.refresh(self.employee)
        self.assertEqual(self.employee.firstname, 'Alex')
        self.assertEqual(self.employee.lastname, 'Smith')
        self.assertEqual(self.employee.cell, '4165550101')
        self.assertEqual(self.employee.address1, '12 Main Street')
        self.assertEqual(self.employee.address2, 'Unit 4')
        self.assertEqual(self.employee.city, 'Toronto')
        self.assertEqual(self.employee.state, 'ON')
        self.assertEqual(self.employee.zipcode, 'M1M1M1')
        self.assertEqual(self.employee.email, 'alex@example.com')
        self.assertEqual(self.employee.position, 'Therapist')

    def test_profile_security_card_shows_2fa_app_and_device(self):
        self.employee.two_factor_authenticator_app = 'Google Authenticator'
        self.employee.two_factor_device_name = 'Personal phone'
        db.session.commit()

        response = self.client.get('/users/update_profile')

        self.assertEqual(response.status_code, 200)
        self.assertIn(b'Authenticator app', response.data)
        self.assertIn(b'Google Authenticator', response.data)
        self.assertIn(b'Personal phone', response.data)
        self.assertNotIn(b'Two-factor authentication is currently enabled.', response.data)

    def test_profile_picture_crop_controls_and_square_png_upload(self):
        response = self.client.get('/users/update_profile')
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'id="profile-crop-dialog"', response.data)
        self.assertIn(b'id="profile-crop-viewport"', response.data)
        self.assertIn(b'id="profile-crop-zoom"', response.data)
        self.assertIn(b'Use this crop', response.data)
        self.assertIn(b'profile-picture-preview', response.data)

        image_data = BytesIO()
        Image.new('RGB', (512, 512), color='red').save(image_data, format='PNG')
        image_data.seek(0)
        response = self.client.post('/users/update_profile', data={
            'action': 'update_picture',
            'profile_pic': (image_data, 'profile-picture.png'),
        }, content_type='multipart/form-data')

        self.assertEqual(response.status_code, 302)
        db.session.refresh(self.employee)
        saved_path = os.path.join(self.profile_upload_dir.name, self.employee.profile_pic.split('/')[-1])
        self.assertTrue(os.path.isfile(saved_path))
        with Image.open(saved_path) as saved_image:
            self.assertEqual(saved_image.size, (512, 512))

    def test_theme_preference_defaults_to_system_and_can_be_updated(self):
        db.session.refresh(self.employee)
        self.assertEqual(self.employee.theme_preference, 'system')
        response = self.client.get('/users/update_profile')
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'name="theme_preference"', response.data)

        response = self.client.post('/users/update_profile', data={
            'action': 'update_theme',
            'theme_preference': 'dark',
        })
        self.assertEqual(response.status_code, 302)
        db.session.refresh(self.employee)
        self.assertEqual(self.employee.theme_preference, 'dark')

        response = self.client.post('/users/theme', data={
            'theme_preference': 'light',
        })
        self.assertEqual(response.status_code, 200)
        db.session.refresh(self.employee)
        self.assertEqual(self.employee.theme_preference, 'light')

    def test_color_scheme_defaults_to_blue_and_can_be_updated(self):
        db.session.refresh(self.employee)
        self.assertEqual(self.employee.color_scheme_preference, 'blue')

        for scheme in ('terracotta-table', 'clay-oat', 'olive-grove', 'desert-dusk', 'walnut-study'):
            response = self.client.post('/users/color-scheme', data={
                'color_scheme': scheme,
            })
            self.assertEqual(response.status_code, 200)
            db.session.refresh(self.employee)
            self.assertEqual(self.employee.color_scheme_preference, scheme)

        response = self.client.post('/users/color-scheme', data={
            'color_scheme': 'lavender-haze',
        })
        self.assertEqual(response.status_code, 200)
        db.session.refresh(self.employee)
        self.assertEqual(self.employee.color_scheme_preference, 'lavender-haze')

        response = self.client.post('/users/update_profile', data={
            'action': 'update_theme',
            'theme_preference': 'dark',
            'color_scheme': 'walnut-study',
        })
        self.assertEqual(response.status_code, 302)
        db.session.refresh(self.employee)
        self.assertEqual(self.employee.theme_preference, 'dark')
        self.assertEqual(self.employee.color_scheme_preference, 'walnut-study')

    def test_password_update_redirects_to_logout(self):
        self.employee.set_password('OldPassword1!')
        db.session.commit()

        response = self.client.post('/users/update_profile', data={
            'action': 'update_password',
            'current_password': 'OldPassword1!',
            'new_password': 'NewPassword2!',
            'confirm_password': 'NewPassword2!',
        })
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.headers['Location'].endswith('/auth'))
        db.session.refresh(self.employee)
        self.assertTrue(self.employee.check_password('NewPassword2!'))

    def test_2fa_update_replaces_setup_instead_of_disabling_forever(self):
        self.employee.two_factor_secret = 'OLDSECRET'
        self.employee.two_factor_enabled = True
        self.employee.two_factor_authenticator_app = 'Old Authenticator'
        self.employee.two_factor_device_name = 'Old phone'
        db.session.commit()

        response = self.client.post('/users/update_profile', data={
            'action': 'update_2fa',
        })
        self.assertEqual(response.status_code, 302)
        db.session.refresh(self.employee)
        self.assertTrue(self.employee.two_factor_enabled)
        self.assertNotEqual(self.employee.two_factor_secret, 'OLDSECRET')

        response = self.client.get('/users/update_profile?update_2fa=1')
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'id="update2faModal"', response.data)
        self.assertIn(b'name="action" value="enable_2fa"', response.data)
        self.assertIn(b'name="action" value="cancel_2fa_update"', response.data)
        self.assertIn(b'name="two_factor_authenticator_app"', response.data)
        self.assertIn(b'name="two_factor_device_name"', response.data)
        self.assertIn(b'Step 1: Scan the QR code', response.data)
        self.assertIn(b'Step 2: Enter the 6-digit code', response.data)
        self.assertEqual(response.data.count(b'class="otp-box"'), 6)
        self.assertIn(b'Confirm', response.data)
        self.assertIn(b'Cancel', response.data)

        response = self.client.post('/users/update_profile', data={
            'action': 'cancel_2fa_update',
        })
        self.assertEqual(response.status_code, 302)
        db.session.refresh(self.employee)
        self.assertTrue(self.employee.two_factor_enabled)
        self.assertEqual(self.employee.two_factor_secret, 'OLDSECRET')
        self.assertEqual(self.employee.two_factor_authenticator_app, 'Old Authenticator')
        self.assertEqual(self.employee.two_factor_device_name, 'Old phone')

    def test_2fa_update_saves_device_and_app_after_valid_code(self):
        self.employee.two_factor_secret = 'OLDSECRET'
        self.employee.two_factor_enabled = True
        db.session.commit()

        response = self.client.post('/users/update_profile', data={
            'action': 'update_2fa',
        })
        self.assertEqual(response.status_code, 302)
        db.session.refresh(self.employee)
        code = generate_totp_code(self.employee.two_factor_secret)

        response = self.client.post('/users/update_profile', data={
            'action': 'enable_2fa',
            'two_factor_code': code,
            'two_factor_authenticator_app': '  Microsoft Authenticator ',
            'two_factor_device_name': '  Work phone ',
        })

        self.assertEqual(response.status_code, 302)
        db.session.refresh(self.employee)
        self.assertTrue(self.employee.two_factor_enabled)
        self.assertEqual(self.employee.two_factor_authenticator_app, 'Microsoft Authenticator')
        self.assertEqual(self.employee.two_factor_device_name, 'Work phone')


if __name__ == '__main__':
    unittest.main()
