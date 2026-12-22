"""Unit tests for GOG OAuth2 URL building and authorization code parsing."""
from __future__ import annotations

import os
import tempfile
import unittest
from unittest import mock

from nebula_app.core.gog_auth import (
    GogTokens,
    RemoteInstaller,
    build_login_url,
    extract_auth_code,
    list_accounts,
    load_tokens,
    pick_preferred_installer,
    remove_account,
    save_tokens,
    switch_account,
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

    @mock.patch("nebula_app.core.comet.ensure_comet_ready_async")
    @mock.patch("nebula_app.core.comet.stop_comet")
    def test_multi_account_add_switch_and_remove(self, _stop, _ready) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            old_cfg = os.environ.get("XDG_CONFIG_HOME")
            os.environ["XDG_CONFIG_HOME"] = tmp
            try:
                t1 = GogTokens("a1", "r1", 9999999999.0, user_id="101", username="alice")
                t2 = GogTokens("a2", "r2", 9999999999.0, user_id="202", username="bob")
                save_tokens(t1)
                save_tokens(t2)

                accs = list_accounts()
                self.assertEqual(len(accs), 2)
                self.assertEqual(load_tokens().username, "bob")

                switch_account("101")
                self.assertEqual(load_tokens().username, "alice")
                self.assertTrue(next(a for a in list_accounts() if a.user_id == "101").active)

                # Removing active account falls back cleanly to remaining account
                next_tok = remove_account("101")
                self.assertIsNotNone(next_tok)
                assert next_tok is not None
                self.assertEqual(next_tok.username, "bob")
                self.assertEqual(len(list_accounts()), 1)

                # Removing last account signs out completely
                self.assertIsNone(remove_account("202"))
                self.assertIsNone(load_tokens())
                self.assertEqual(list_accounts(), [])
            finally:
                if old_cfg is None:
                    os.environ.pop("XDG_CONFIG_HOME", None)
                else:
                    os.environ["XDG_CONFIG_HOME"] = old_cfg

    def test_find_installer_parts_matches_bin_parts_with_empty_version(self) -> None:
        from nebula_app.core.gog_auth import RemoteInstaller, find_installer_parts

        p1 = RemoteInstaller("windows", "Arx Fatalis (Part 1 of 2)", "1.22", "English", "1 MB", "https://gog.com/p1")
        p2 = RemoteInstaller("windows", "Arx Fatalis (Part 2 of 2)", "", "English", "520 MB", "https://gog.com/p2")
        fr = RemoteInstaller("windows", "Arx Fatalis (Part 1 of 2)", "1.22", "French", "1 MB", "https://gog.com/fr")
        parts = find_installer_parts([p1, p2, fr], p1)
        self.assertEqual([p.downlink for p in parts], ["https://gog.com/p1", "https://gog.com/p2"])


if __name__ == "__main__":
    unittest.main()
