import os
import tempfile
import unittest

os.environ['DATABASE_URL'] = 'sqlite:///:memory:'
os.environ['SECRET_KEY'] = 'unit-test-secret-key'

from app import create_app, db
from scripts.seed_2026_load_test_data import add_test_employee_avatars, build_employees


class LoadTestEmployeeAvatarSeedTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app()
        self.avatar_dir = tempfile.TemporaryDirectory()
        self.app.config['PROFILE_PIC_FOLDER'] = self.avatar_dir.name
        self.app_context = self.app.app_context()
        self.app_context.push()
        db.drop_all()
        db.create_all()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.app_context.pop()
        self.avatar_dir.cleanup()

    def test_seeded_employees_receive_distinct_persistent_avatars(self):
        employees, _, added = build_employees()
        db.session.commit()

        self.assertEqual(added, 20)
        avatar_contents = []
        for number, employee in enumerate(employees, start=1):
            filename = f'loadtest-2026-employee-{number:02d}.svg'
            self.assertEqual(employee.profile_pic, f'data/profile_pic/{filename}')
            with open(os.path.join(self.avatar_dir.name, filename), encoding='utf-8') as avatar:
                avatar_contents.append(avatar.read())

        self.assertEqual(len(set(avatar_contents)), 20)

        first_avatar = os.path.join(self.avatar_dir.name, 'loadtest-2026-employee-01.svg')
        employees[0].profile_pic = None
        os.remove(first_avatar)
        db.session.commit()
        self.assertEqual(add_test_employee_avatars(), 1)
        self.assertTrue(os.path.isfile(first_avatar))

        employees[0].profile_pic = 'data/profile_pic/custom-photo.png'
        db.session.commit()
        rerun_employees, _, added = build_employees()

        self.assertEqual(added, 0)
        self.assertEqual(rerun_employees[0].profile_pic, 'data/profile_pic/custom-photo.png')


if __name__ == '__main__':
    unittest.main()
