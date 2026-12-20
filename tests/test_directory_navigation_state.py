import unittest
import os

from flask import Blueprint, Flask, redirect, request, url_for

os.environ['SECRET_KEY'] = 'unit-test-secret-key'

from app import _install_directory_navigation_state


class DirectoryNavigationStateTests(unittest.TestCase):
    def setUp(self):
        test_app = Flask(__name__)
        test_app.config['SECRET_KEY'] = 'test-secret'

        invoices = Blueprint('invoices', __name__)
        clients = Blueprint('clients', __name__)

        @invoices.route('/invoices')
        def list_invoices():
            return {
                'page': request.args.get('page'),
                'status': request.args.getlist('status'),
            }

        @invoices.route('/invoices/mark-paid')
        def mark_invoice_paid():
            return redirect(url_for('invoices.list_invoices'))

        @clients.route('/clients')
        def list_clients():
            return 'clients'

        test_app.register_blueprint(invoices)
        test_app.register_blueprint(clients)
        _install_directory_navigation_state(test_app)
        self.client = test_app.test_client()

    def test_action_redirect_restores_page_and_repeated_filters(self):
        self.client.get('/invoices?page=5&status=Sent&status=Pending')

        response = self.client.get('/invoices/mark-paid')

        self.assertEqual(response.status_code, 302)
        restored = self.client.get(response.headers['Location'], follow_redirects=True)
        self.assertEqual(restored.json, {
            'page': '5',
            'status': ['Sent', 'Pending'],
        })

    def test_pagination_only_query_keeps_existing_filters(self):
        self.client.get('/invoices?page=5&status=Sent&status=Pending')

        response = self.client.get('/invoices?page=6')

        self.assertEqual(response.status_code, 302)
        self.assertIn('status=Sent', response.headers['Location'])
        self.assertIn('status=Pending', response.headers['Location'])
        self.assertIn('page=6', response.headers['Location'])

    def test_switching_sections_clears_previous_directory_state(self):
        self.client.get('/invoices?page=5&status=Sent')
        self.client.get('/clients')

        response = self.client.get('/invoices/mark-paid')
        restored = self.client.get(response.headers['Location'])

        self.assertIsNone(restored.json['page'])
        self.assertEqual(restored.json['status'], [])

    def test_clear_state_signal_does_not_restore_saved_filters(self):
        self.client.get('/invoices?page=5&status=Sent')

        response = self.client.get('/invoices?_clear_list_state=1')

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers['Location'], '/invoices')
        cleared = self.client.get(response.headers['Location'])
        self.assertIsNone(cleared.json['page'])
        self.assertEqual(cleared.json['status'], [])


if __name__ == '__main__':
    unittest.main()
