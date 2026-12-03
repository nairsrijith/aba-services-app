import unittest
from pathlib import Path
from types import SimpleNamespace

from jinja2 import ChoiceLoader, DictLoader, Environment, FileSystemLoader, select_autoescape


class InvoicePreviewActionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        template_dir = Path(__file__).parents[1] / 'app' / 'invoices' / 'templates'
        cls.environment = Environment(
            loader=ChoiceLoader([
                DictLoader({
                    'base.html': (
                        '{% block styles %}{% endblock %}'
                        '{% block body_class %}{% endblock %}'
                        '{% block page_banner %}{% endblock %}'
                        '{% block content %}{% endblock %}'
                        '{% block scripts %}{% endblock %}'
                    )
                }),
                FileSystemLoader(str(template_dir)),
            ]),
            autoescape=select_autoescape(['html']),
        )
        cls.environment.globals['current_org_name'] = lambda: 'Test Organization'
        cls.environment.globals['current_org_logo'] = lambda: '#'
        cls.environment.globals['url_for'] = cls.url_for

    @staticmethod
    def url_for(endpoint, **values):
        if endpoint == 'invoices.download_invoice_pdf_by_number':
            return f"/invoices/download_invoice/{values['invoice_number']}"
        if endpoint == 'invoices.email_invoice':
            return f"/invoices/email_invoice/{values['invoice_number']}"
        if endpoint == 'invoices.list_invoices':
            return '/invoices/list'
        return '#'

    def render_preview(self, status=None):
        client = SimpleNamespace(
            parentname='Parent Name',
            address1='1 Main St',
            address2='',
            city='Toronto',
            state='ON',
            zipcode='M1M1M1',
            firstname='Jane',
            lastname='Client',
        )
        context = {
            'client': client,
            'invoice_number': 'INV20261200000001',
            'invoice_date': '2026-12-01',
            'payby_date': '2026-12-08',
            'date_from': '2026-11-01',
            'date_to': '2026-11-30',
            'status': 'Pending',
            'supervisor_name': 'Sam Staff',
            'supervisor_rba_number': 'RBA123',
            'interventions': [],
            'mileages': [],
            'org_address': 'Test Address',
            'org_email': 'test@example.com',
            'org_phone': '5555555555',
            'payment_email': 'payments@example.com',
            'logo_b64': None,
            'logo_url': None,
            'logo_web_path': None,
            'logo_file_uri': None,
        }
        if status is not None:
            context.update({
                'invoice': SimpleNamespace(
                    status=status,
                    payment_status='Pending',
                    pending_amount=100.0,
                    payments=[],
                ),
                'total_cost': 100.0,
                'last_payment_date': '',
            })
        return self.environment.get_template('invoice_preview.html').render(**context)

    def test_draft_invoice_email_button_is_disabled(self):
        html = self.render_preview(status='Draft')

        self.assertIn('invoice-preview-email-disabled', html)
        self.assertIn('disabled aria-disabled="true"', html)
        self.assertNotIn('action="/invoices/email_invoice/', html)
        self.assertIn('Download PDF', html)
        self.assertIn('>Email</button>', html)

    def test_non_draft_invoice_email_button_posts_to_email_route(self):
        html = self.render_preview(status='Sent')

        self.assertIn('action="/invoices/email_invoice/INV20261200000001"', html)
        self.assertIn('>Email</button>', html)
        self.assertNotIn('disabled aria-disabled="true"', html)
        actions = html[html.index('employee-form-header-actions'):]
        self.assertLess(actions.index('Download PDF'), actions.index('>Email</button>'))
        self.assertLess(actions.index('>Email</button>'), actions.index('Back to List'))

    def test_unsaved_invoice_preview_keeps_save_action_without_download_or_email(self):
        html = self.render_preview()

        self.assertIn('Save Invoice', html)
        self.assertNotIn('Download PDF', html)
        self.assertNotIn('>Email</button>', html)


if __name__ == '__main__':
    unittest.main()
