"""Account imports and native download headers must respect explicit boundaries."""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from nebula_app.core import gog_auth as auth
from nebula_app.core import cli_bridge as bridge


class TestAccountIsolation(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.addCleanup(mock.patch.stopall)
        mock.patch.dict(os.environ, {key: self.folder.name for key in
            ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME")}).start()
        self.token = auth.GogTokens("access-test", "refresh-test", 9999999999, user_id="101", username="test")
        self.external = auth.lgogdownloader_tokens_path()
        self.external.parent.mkdir(parents=True)
        self.external.write_text(json.dumps(self.token.to_dict()), encoding="utf-8")

    def test_external_import_is_persisted_and_listed(self):
        self.assertEqual(auth.load_tokens().user_id, "101")
        self.assertTrue(auth.accounts_path().is_file())
        self.assertTrue(auth.tokens_path().is_file())
        self.assertEqual([a.user_id for a in auth.list_accounts()], ["101"])

    def test_sign_out_stays_signed_out_with_external_tokens_present(self):
        auth.load_tokens()
        original = self.external.read_bytes()
        self.assertIsNone(auth.remove_account())
        for _ in range(3):
            self.assertIsNone(auth.load_tokens())
            self.assertEqual(auth.list_accounts(), [])
        self.assertEqual(self.external.read_bytes(), original)
        self.assertFalse(auth.tokens_path().exists())

    def test_clear_all_accounts_blocks_reimport_but_explicit_sign_in_works(self):
        auth.load_tokens()
        auth.clear_all_accounts()
        self.assertIsNone(auth.load_tokens())
        replacement = auth.GogTokens("new-access", "new-refresh", 9999999999, user_id="202")
        auth.save_tokens(replacement)
        self.assertEqual(auth.load_tokens().user_id, "202")

    def test_corrupted_account_store_does_not_fall_back_to_other_credentials(self):
        auth.load_tokens()
        auth.accounts_path().write_text("{broken", encoding="utf-8")
        self.assertIsNone(auth.load_tokens())

    def test_removing_inactive_account_preserves_active_session(self):
        auth.save_tokens(self.token)
        second = auth.GogTokens("second", "second-refresh", 9999999999, user_id="202")
        auth.save_tokens(second)
        auth.remove_account("101")
        self.assertEqual(auth.load_tokens().user_id, "202")

    def test_native_resolver_never_returns_gog_credentials_for_other_hosts(self):
        for url, authenticated in (("https://embed.gog.com/game.exe", True),
                                   ("https://gog.com.other.example/game.exe", False)):
            args = SimpleNamespace(product_id=0, downlink=url, dest_dir=self.folder.name, title="Game")
            with mock.patch.object(bridge, "ensure_valid_tokens", return_value=self.token):
                result = bridge._cmd_resolve_download(args)
            self.assertEqual(bool(result["auth_header"]), authenticated)

    def test_native_resolver_rejects_http_before_loading_credentials(self):
        args = SimpleNamespace(downlink="http://gog.com/game.exe")
        with mock.patch.object(bridge, "ensure_valid_tokens") as credentials:
            with self.assertRaises(ValueError):
                bridge._cmd_resolve_download(args)
            credentials.assert_not_called()

    def test_direct_installer_download_does_not_send_credentials_to_external_host(self):
        response = mock.MagicMock()
        response.geturl.return_value = "https://other.example/game.exe"
        response.headers = {"Content-Length": "3"}
        response.read.side_effect = [b"abc", b""]
        context = mock.MagicMock()
        context.__enter__.return_value = response
        with mock.patch.object(auth, "open_https", return_value=context) as transport:
            result = auth.download_installer(self.token, "https://other.example/game.exe", Path(self.folder.name))
        self.assertEqual(result.read_bytes(), b"abc")
        self.assertIsNone(transport.call_args.args[0].get_header("Authorization"))

    def test_multipart_headers_are_scoped_per_sibling_url(self):
        first = auth.RemoteInstaller("windows", "Game (Part 1 of 2)", "1", "English", "1 MB", "https://gog.com/first")
        second = auth.RemoteInstaller("windows", "Game (Part 2 of 2)", "1", "English", "1 MB", "https://other.example/second")
        args = SimpleNamespace(product_id=1, downlink=first.downlink, dest_dir=self.folder.name, title="Game")
        with mock.patch.object(bridge, "ensure_valid_tokens", return_value=self.token), mock.patch.object(
            bridge, "fetch_game_account_details", return_value=SimpleNamespace(installers=[first, second])
        ):
            result = bridge._cmd_resolve_download(args)
        self.assertEqual(result["auth_header"], "Bearer access-test")
        self.assertEqual(result["companion_parts"][0]["auth_header"], "")
