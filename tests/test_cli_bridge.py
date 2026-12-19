"""Unit tests for the cross-platform JSON CLI bridge used by macOS and Windows UIs."""
from __future__ import annotations

import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout

from nebula_app.core.cli_bridge import main as bridge_main


def _call_bridge(*args: str) -> dict:
    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = bridge_main(list(args))
    payload = json.loads(buf.getvalue())
    payload["_rc"] = rc
    return payload


class TestCliBridge(unittest.TestCase):
    def test_display_options_and_saved_view_round_trip(self) -> None:
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as tmp, patch.dict(
            os.environ, {"XDG_CONFIG_HOME": tmp, "XDG_DATA_HOME": tmp}
        ):
            result = _call_bridge(
                "config-set", "--grid-thumb-size", "312",
                "--view-mode", "details", "--sort-by", "rating",
            )
            self.assertTrue(result["ok"])
            config = _call_bridge("config-get")["data"]
            self.assertEqual(config["thumbnail_size"], 312)
            self.assertEqual(config["view_mode"], "details")
            self.assertEqual(config["sort_by"], "rating")
            result = _call_bridge(
                "saved-view", "--name", "Favorites", "--filter", "installed",
                "--tags", "Favorites,RPG", "--search-text", "witch",
                "--match-all-tags", "--view-mode", "details", "--sort-by", "rating",
            )
            self.assertTrue(result["ok"])
            view = result["data"]["saved_views"][0]
            self.assertEqual(view["search_text"], "witch")
            self.assertTrue(view["match_all_tags"])
            self.assertEqual(view["tags"], ["Favorites", "RPG"])
            self.assertEqual(view["view_mode"], "details")
            self.assertEqual(view["sort_by"], "rating")
            deleted = _call_bridge("saved-view", "--delete", view["id"])
            self.assertEqual(deleted["data"]["saved_views"], [])

    def test_auth_status_and_login_url(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            old_cfg = os.environ.get("XDG_CONFIG_HOME")
            os.environ["XDG_CONFIG_HOME"] = tmp
            try:
                status = _call_bridge("auth-status")
                self.assertTrue(status["ok"])
                self.assertFalse(status["data"]["signed_in"])

                url_res = _call_bridge("login-url")
                self.assertTrue(url_res["ok"])
                self.assertTrue(url_res["data"]["url"].startswith("https://auth.gog.com/auth?"))
                self.assertEqual(
                    url_res["data"]["success_prefix"], "https://embed.gog.com/on_login_success"
                )
            finally:
                if old_cfg is None:
                    os.environ.pop("XDG_CONFIG_HOME", None)
                else:
                    os.environ["XDG_CONFIG_HOME"] = old_cfg

    def test_tags_and_user_meta_round_trip_via_bridge(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            old_cfg = os.environ.get("XDG_CONFIG_HOME")
            old_data = os.environ.get("XDG_DATA_HOME")
            os.environ["XDG_CONFIG_HOME"] = tmp
            os.environ["XDG_DATA_HOME"] = tmp
            try:
                res = _call_bridge("tag", "gog-10", "Favorites")
                self.assertTrue(res["ok"])
                self.assertEqual(res["data"]["tags"], ["Favorites"])

                meta = _call_bridge("set-meta", "gog-10", "--rating", "5", "--notes", "Great!")
                self.assertTrue(meta["ok"])
                self.assertEqual(meta["data"]["rating"], 5)
                self.assertEqual(meta["data"]["notes"], "Great!")
            finally:
                if old_cfg is None:
                    os.environ.pop("XDG_CONFIG_HOME", None)
                else:
                    os.environ["XDG_CONFIG_HOME"] = old_cfg
                if old_data is None:
                    os.environ.pop("XDG_DATA_HOME", None)
                else:
                    os.environ["XDG_DATA_HOME"] = old_data

    def test_check_update_payload_shape(self) -> None:
        from unittest.mock import patch
        from nebula_app.core.selfupdate import ReleaseUpdate

        fake = ReleaseUpdate(
            tag="v9.9.9",
            title="Nebula v9.9.9",
            notes="Test",
            html_url="https://github.com/coreydwillis/nebula-gog/releases/tag/v9.9.9",
            asset_name="Nebula_9.9.9_macOS.dmg",
            asset_url="https://example.invalid/Nebula_9.9.9_macOS.dmg",
        )
        with patch("nebula_app.core.cli_bridge.check_for_update", return_value=fake):
            res = _call_bridge("check-update")
        self.assertTrue(res["ok"])
        self.assertTrue(res["data"]["update_available"])
        self.assertEqual(res["data"]["latest"], "v9.9.9")
        self.assertEqual(res["data"]["release_url"], fake.html_url)
        self.assertIn("can_self_install", res["data"])

    def test_library_includes_works_on_mac_and_reset_all_clears_state(self) -> None:
        from unittest.mock import patch
        from nebula_app.core.gog_auth import RemoteGame

        fake_game = RemoteGame(
            product_id=42,
            title="Mac Ready Game",
            slug="mac-ready-game",
            cover_url="",
            works_on_linux=True,
            works_on_windows=True,
            works_on_mac=True,
            category="Adventure",
        )
        with tempfile.TemporaryDirectory() as tmp:
            old_cfg = os.environ.get("XDG_CONFIG_HOME")
            old_data = os.environ.get("XDG_DATA_HOME")
            old_cache = os.environ.get("XDG_CACHE_HOME")
            os.environ["XDG_CONFIG_HOME"] = tmp
            os.environ["XDG_DATA_HOME"] = tmp
            os.environ["XDG_CACHE_HOME"] = tmp
            try:
                _call_bridge("tag", "gog-42", "Classic")
                with patch("nebula_app.core.cli_bridge.load_tokens", return_value=object()), \
                     patch("nebula_app.core.cli_bridge.load_cached_remote_games", return_value=[fake_game]), \
                     patch("nebula_app.core.config.default_offline_installers_dir", return_value=os.path.join(tmp, "Offline Installers")):
                    lib = _call_bridge("library")
                self.assertTrue(lib["ok"])
                self.assertEqual(len(lib["data"]["games"]), 1)
                self.assertTrue(lib["data"]["games"][0]["works_on_mac"])

                rst = _call_bridge("reset-all")
                self.assertTrue(rst["ok"])
                self.assertTrue(rst["data"]["reset"])
                lib_after = _call_bridge("library")
                self.assertEqual(lib_after["data"]["known_tags"], [])
            finally:
                for k, v in (("XDG_CONFIG_HOME", old_cfg), ("XDG_DATA_HOME", old_data), ("XDG_CACHE_HOME", old_cache)):
                    if v is None:
                        os.environ.pop(k, None)
                    else:
                        os.environ[k] = v

    def test_config_set_multiple_flags_with_comet(self) -> None:
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as tmp:
            old_cfg = os.environ.get("XDG_CONFIG_HOME")
            os.environ["XDG_CONFIG_HOME"] = tmp
            try:
                with patch("nebula_app.core.cli_bridge.stop_comet") as mock_stop:
                    res = _call_bridge(
                        "config-set",
                        "--enable-comet", "false",
                        "--use-modern-dosbox", "false",
                        "--theme", "dark",
                    )
                self.assertTrue(res["ok"])
                self.assertFalse(res["data"]["enable_comet"])
                self.assertFalse(res["data"]["use_modern_dosbox"])
                self.assertEqual(res["data"]["theme"], "dark")
                mock_stop.assert_called_once()
            finally:
                if old_cfg is None:
                    os.environ.pop("XDG_CONFIG_HOME", None)
                else:
                    os.environ["XDG_CONFIG_HOME"] = old_cfg


if __name__ == "__main__":
    unittest.main()
