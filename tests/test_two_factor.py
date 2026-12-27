import unittest
import os

os.environ['SECRET_KEY'] = 'unit-test-secret-key'

from app.utils.two_factor import (
    build_otpauth_uri,
    generate_totp_code,
    generate_totp_secret,
    normalize_two_factor_setup_details,
    verify_totp_code,
)


class TwoFactorTests(unittest.TestCase):
    def test_generate_totp_secret_returns_b32_string(self):
        secret = generate_totp_secret()
        self.assertTrue(secret)
        self.assertRegex(secret, r'^[A-Z2-7]+=*$')

    def test_generate_and_verify_totp_code(self):
        secret = 'JBSWY3DPEHPK3PXP'
        code = generate_totp_code(secret, for_time=1700000000)
        self.assertTrue(verify_totp_code(secret, code, for_time=1700000000))
        self.assertFalse(verify_totp_code(secret, '000000', for_time=1700000000))

    def test_build_otpauth_uri_includes_required_parts(self):
        uri = build_otpauth_uri('user@example.com', 'JBSWY3DPEHPK3PXP', 'ABA Services')
        self.assertIn('otpauth://totp/', uri)
        self.assertIn('user%40example.com', uri)
        self.assertIn('ABA%20Services', uri)

    def test_normalize_two_factor_setup_details_trims_and_validates_values(self):
        self.assertEqual(
            normalize_two_factor_setup_details(' Google Authenticator ', ' Personal phone '),
            ('Google Authenticator', 'Personal phone'),
        )
        with self.assertRaisesRegex(ValueError, 'authenticator app name'):
            normalize_two_factor_setup_details(' ', 'Personal phone')
        with self.assertRaisesRegex(ValueError, '80 characters or fewer'):
            normalize_two_factor_setup_details('A' * 81, 'Personal phone')
        with self.assertRaisesRegex(ValueError, 'device'):
            normalize_two_factor_setup_details('Authenticator', '')


if __name__ == '__main__':
    unittest.main()
