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


if __name__ == "__main__":
    unittest.main()
