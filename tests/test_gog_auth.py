"""Unit tests for GOG OAuth2 URL building and authorization code parsing."""
from __future__ import annotations

import unittest

from nebula_app.core.gog_auth import build_login_url, extract_auth_code


class TestGogAuth(unittest.TestCase):
    def test_login_url_contains_expected_params(self) -> None:
        url = build_login_url()
        self.assertTrue(url.startswith("https://auth.gog.com/auth?"))
        self.assertIn("response_type=code", url)
        self.assertIn("on_login_success", url)

    def test_extract_auth_code_from_redirect_url(self) -> None:
        url = "https://embed.gog.com/on_login_success?origin=client&code=ABCDEF1234567890"
        self.assertEqual(extract_auth_code(url), "ABCDEF1234567890")

    def test_extract_auth_code_rejects_empty_or_invalid(self) -> None:
        self.assertIsNone(extract_auth_code(""))
        self.assertIsNone(extract_auth_code("https://embed.gog.com/on_login_success?origin=client"))
        self.assertIsNone(extract_auth_code("short"))

    def test_extract_auth_code_accepts_bare_code(self) -> None:
        self.assertEqual(extract_auth_code("  XYZ_9876543210  "), "XYZ_9876543210")


if __name__ == "__main__":
    unittest.main()
