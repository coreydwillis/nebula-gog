"""Unit tests for GOG Galaxy Cloud Saves parsing and folder persistence."""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from nebula_app.core.cloud_saves import (
    _gzip_and_md5,
    get_cloud_folder,
    parse_cloud_locations,
    set_cloud_folder,
)


class TestCloudSaves(unittest.TestCase):
    def test_parse_cloud_locations_reads_enabled_entries(self) -> None:
        payload = {
            "content": {
                "Windows": {
                    "cloudStorage": {
                        "enabled": True,
                        "locations": [
                            {"name": "__default", "location": "<?APPLICATION_DATA_LOCAL?>/Game/Saves"},
                        ],
                    }
                }
            }
        }
        locs = parse_cloud_locations(payload, "12345")
        self.assertEqual(len(locs), 1)
        self.assertEqual(locs[0].name, "__default")
        self.assertIn("APPLICATION_DATA_LOCAL", locs[0].template)

    def test_parse_cloud_locations_skips_disabled(self) -> None:
        payload = {"content": {"Windows": {"cloudStorage": {"enabled": False, "locations": []}}}}
        self.assertEqual(parse_cloud_locations(payload, "12345"), [])

    def test_gzip_and_md5_is_deterministic(self) -> None:
        gz1, md5_1 = _gzip_and_md5(b"savegame-payload")
        gz2, md5_2 = _gzip_and_md5(b"savegame-payload")
        self.assertEqual(gz1, gz2)
        self.assertEqual(md5_1, md5_2)
        self.assertEqual(len(md5_1), 32)

    def test_cloud_folder_override_persists(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            old_cfg = os.environ.get("XDG_CONFIG_HOME")
            os.environ["XDG_CONFIG_HOME"] = tmp
            try:
                set_cloud_folder("gog-123", "/home/user/.local/share/Psychonauts/Profiles")
                self.assertEqual(
                    get_cloud_folder("gog-123"),
                    Path("/home/user/.local/share/Psychonauts/Profiles"),
                )
            finally:
                if old_cfg is None:
                    os.environ.pop("XDG_CONFIG_HOME", None)
                else:
                    os.environ["XDG_CONFIG_HOME"] = old_cfg

    def test_auto_cloud_sync_enabled_by_default_and_respects_overrides(self) -> None:
        from nebula_app.core.cloud_saves import is_auto_cloud_sync_enabled
        from nebula_app.core.config import load_config, save_config
        from nebula_app.core.user_data import get_user_meta, save_user_meta

        with tempfile.TemporaryDirectory() as tmp:
            old_cfg = os.environ.get("XDG_CONFIG_HOME")
            old_data = os.environ.get("XDG_DATA_HOME")
            os.environ["XDG_CONFIG_HOME"] = tmp
            os.environ["XDG_DATA_HOME"] = tmp
            try:
                self.assertTrue(is_auto_cloud_sync_enabled("gog-999"))

                # Per-game disable
                meta = get_user_meta("gog-999")
                meta.cloud_sync_enabled = False
                save_user_meta("gog-999", meta)
                self.assertFalse(is_auto_cloud_sync_enabled("gog-999"))
                self.assertTrue(is_auto_cloud_sync_enabled("gog-1000"))

                # Global disable
                cfg = load_config()
                cfg["auto_cloud_sync"] = False
                save_config(cfg)
                self.assertFalse(is_auto_cloud_sync_enabled("gog-1000"))
            finally:
                if old_cfg is None:
                    os.environ.pop("XDG_CONFIG_HOME", None)
                else:
                    os.environ["XDG_CONFIG_HOME"] = old_cfg
                if old_data is None:
                    os.environ.pop("XDG_DATA_HOME", None)
                else:
                    os.environ["XDG_DATA_HOME"] = old_data


if __name__ == "__main__":
    unittest.main()
