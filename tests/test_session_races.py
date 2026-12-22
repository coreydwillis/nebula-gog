"""Late replies and concurrent bridge processes must not change account ownership."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from types import SimpleNamespace

from nebula_app.core import gog_auth as auth
from nebula_app.core import galaxy_social, library, cli_bridge
from nebula_app.core.account_cache import AccountCache


class TestSessionRaces(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.environment = mock.patch.dict(os.environ, {key: self.folder.name for key in
            ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME")})
        self.environment.start()
        self.addCleanup(self.environment.stop)
        self.first = auth.GogTokens("first-access", "first-refresh", 9999999999, user_id="101")
        self.second = auth.GogTokens("second-access", "second-refresh", 9999999999, user_id="202")
        auth.save_tokens(self.first)

    def refresh_response(self):
        return {"access_token": "refreshed-first", "refresh_token": "new-refresh", "expires_in": 3600, "user_id": "101"}

    def test_late_token_refresh_updates_original_account_without_activating_it(self):
        def response(_url):
            auth.save_tokens(self.second)
            return self.refresh_response()
        with mock.patch.object(auth, "_http_json", side_effect=response):
            self.assertEqual(auth.refresh_tokens(self.first).access_token, "refreshed-first")
        self.assertEqual(auth.load_tokens().user_id, "202")
        store = json.loads(auth.accounts_path().read_text(encoding="utf-8"))
        self.assertEqual(store["accounts"]["101"]["access_token"], "refreshed-first")
        mirror = json.loads(auth.tokens_path().read_text(encoding="utf-8"))
        self.assertEqual(mirror["user_id"], "202")

    def test_sign_out_during_refresh_cannot_restore_account(self):
        def response(_url):
            auth.clear_all_accounts()
            return self.refresh_response()
        with mock.patch.object(auth, "_http_json", side_effect=response):
            auth.refresh_tokens(self.first)
        self.assertIsNone(auth.load_tokens())
        self.assertEqual(auth.list_accounts(), [])
        self.assertFalse(auth.tokens_path().exists())

    def test_profile_id_repair_preserves_a_different_active_account(self):
        def profile(_tokens):
            auth.save_tokens(self.second)
            return {"galaxyUserId": "303", "username": "first-profile"}
        with mock.patch.object(galaxy_social, "fetch_user_info", side_effect=profile):
            self.assertTrue(galaxy_social._sync_galaxy_user_id(self.first))
        self.assertEqual(auth.load_tokens().user_id, "202")
        self.assertEqual({a.user_id for a in auth.list_accounts()}, {"202", "303"})

    def test_late_library_fetch_saves_under_its_original_owner(self):
        def game(product_id, title):
            return auth.RemoteGame(product_id, title, "", "", True, True, True, "")
        old_games = [game(1, "First Account")]
        current_games = [game(2, "Second Account")]
        auth.save_tokens(self.second)
        library.save_cached_remote_games(current_games, user_id="202")
        library.save_cached_remote_games(old_games, user_id="101")
        self.assertEqual([g.product_id for g in library.load_cached_remote_games()], [2])
        self.assertEqual(json.loads(library.library_cache_path(user_id="101").read_text())[0]["product_id"], 1)

    def test_ui_cache_does_not_share_values_between_accounts_or_accept_stale_result(self):
        current = ["101"]
        cache = AccountCache(owner=lambda: current[0])
        self.assertTrue(cache.set("achievements", 1, "first-result", owner="101"))
        current[0] = "202"
        self.assertEqual(cache.get("achievements", 1), (False, None))
        self.assertFalse(cache.set("achievements", 1, "late-first-result", owner="101"))
        self.assertTrue(cache.set("achievements", 1, "second-result", owner="202"))
        self.assertEqual(cache.get("achievements", 1), (True, "second-result"))
        current[0] = "101"
        self.assertEqual(cache.get("achievements", 1), (True, "first-result"))

    def test_bridge_library_sync_keeps_cache_bound_to_request_owner(self):
        old_game = auth.RemoteGame(1, "First Account", "", "", True, True, True, "")
        current_game = auth.RemoteGame(2, "Second Account", "", "", True, True, True, "")
        library.save_cached_remote_games([current_game], user_id="202")

        def response(_tokens):
            auth.save_tokens(self.second)
            return [old_game]

        with mock.patch.object(cli_bridge, "ensure_valid_tokens", return_value=self.first), mock.patch.object(
            cli_bridge, "fetch_owned_games", side_effect=response
        ), mock.patch.object(cli_bridge, "fetch_cloud_playtime", return_value={}), mock.patch.object(
            cli_bridge, "build_library", return_value=[]
        ):
            cli_bridge._cmd_library(SimpleNamespace(sync=True))
        self.assertEqual([g.product_id for g in library.load_cached_remote_games()], [2])
        self.assertEqual(json.loads(library.library_cache_path(user_id="101").read_text())[0]["product_id"], 1)

    def test_concurrent_bridge_processes_preserve_all_account_entries(self):
        script = '''
import os, sys, time
from pathlib import Path
from nebula_app.core import gog_auth as auth
folder, uid, start = sys.argv[1:]
for key in ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME"):
    os.environ[key] = folder
while not Path(start).exists():
    time.sleep(0.01)
load = auth._load_accounts_store
def delayed_load():
    store = load()
    time.sleep(0.05)
    return store
auth._load_accounts_store = delayed_load
auth.save_tokens(auth.GogTokens("test", "test", 9999999999, user_id=uid))
'''
        start = Path(self.folder.name) / "start"
        processes = [subprocess.Popen([sys.executable, "-c", script, self.folder.name, str(uid), str(start)],
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                     for uid in range(401, 407)]
        try:
            start.touch()
            for process in processes:
                output, error = process.communicate(timeout=20)
                self.assertEqual(process.returncode, 0, error.decode(errors="replace"))
            self.assertEqual({a.user_id for a in auth.list_accounts()}, {"101", "401", "402", "403", "404", "405", "406"})
        finally:
            for process in processes:
                if process.poll() is None:
                    process.kill()
                    process.wait()

    def test_unidentified_sessions_do_not_share_ui_cache_entries(self):
        cache = AccountCache(owner=lambda: "unidentified")
        self.assertFalse(cache.set("achievements", 1, "private", owner="unidentified"))
        self.assertEqual(cache.get("achievements", 1), (False, None))

    def test_unidentified_library_does_not_read_legacy_unscoped_cache(self):
        cache = library.library_cache_path(user_id="")
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text('[{"product_id":1,"title":"Legacy Account"}]', encoding="utf-8")
        auth.save_tokens(auth.GogTokens("unknown", "unknown", 9999999999))
        self.assertEqual(library.load_cached_remote_games(), [])
