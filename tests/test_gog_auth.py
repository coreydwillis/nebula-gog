"""Unit tests for GOG OAuth2 URL building and authorization code parsing."""
from __future__ import annotations

import unittest

from nebula_app.core.gog_auth import (
    RemoteInstaller,
    build_login_url,
    extract_auth_code,
    pick_preferred_installer,
)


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

    def test_pick_preferred_installer_respects_os_and_language(self) -> None:
        installers = [
            RemoteInstaller("windows", "Game (FR)", "1.0", "French", "2 GB", "/fr"),
            RemoteInstaller("windows", "Game (EN)", "1.0", "English", "2 GB", "/en-win"),
            RemoteInstaller("linux", "Game Linux (EN)", "1.0", "English", "2 GB", "/en-lin"),
            RemoteInstaller("mac", "Game Mac (EN)", "1.0", "English", "2 GB", "/en-mac"),
        ]
        self.assertEqual(pick_preferred_installer(installers, target_os="linux").downlink, "/en-lin")
        self.assertEqual(pick_preferred_installer(installers, target_os="windows").downlink, "/en-win")
        self.assertEqual(pick_preferred_installer(installers, target_os="mac").downlink, "/en-mac")
        # Linux falls back to Windows English when no Linux installer exists
        win_only = installers[:2]
        self.assertEqual(pick_preferred_installer(win_only, target_os="linux").downlink, "/en-win")


if __name__ == "__main__":
    unittest.main()
