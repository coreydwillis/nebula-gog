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

    def test_list_cloud_diff_matches_gzip_etag_and_avoids_false_conflict(self) -> None:
        import json
        import time
        from unittest import mock
        from nebula_app.core.cloud_saves import (
            CloudLocation,
            CloudSession,
            detect_cloud_conflicts,
            list_cloud_diff,
        )

        with tempfile.TemporaryDirectory() as tmp:
            save_dir = Path(tmp) / "saves"
            save_dir.mkdir()
            save_file = save_dir / "slot1.sav"
            raw = b"hero-save-data-v2"
            save_file.write_bytes(raw)
            _, gz_etag = _gzip_and_md5(raw)
            # Set local mtime 60s behind cloud mtime so only ETag matching marks it "same"
            now = time.time()
            os.utime(save_file, (now - 60, now - 60))
            cloud_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now))

            session = CloudSession(
                product_id=123,
                client_id="cid",
                user_id="uid",
                token="tok",
                locations=[CloudLocation(name="__default", template="", local_dir=save_dir)],
            )
            listing = json.dumps(
                [{"name": "__default/slot1.sav", "hash": gz_etag, "last_modified": cloud_iso}]
            ).encode("utf-8")

            with mock.patch("nebula_app.core.cloud_saves._http_bytes", return_value=(200, {}, listing)):
                diff = list_cloud_diff(session)
                self.assertEqual(len(diff), 1)
                self.assertEqual(diff[0].action, "same")
                self.assertEqual(detect_cloud_conflicts(session), [])

    def test_resolve_location_dir_windows_macos_linux_and_wine(self) -> None:
        from unittest import mock
        from nebula_app.core.cloud_saves import CloudLocation, _resolve_location_dir

        loc_local = CloudLocation(name="__default", template="<?APPLICATION_DATA_LOCAL?>/MyGame/Saves")
        loc_roaming = CloudLocation(name="roaming", template="<?APPLICATION_DATA_ROAMING?>/MyGame")
        loc_docs = CloudLocation(name="docs", template="<?DOCUMENTS?>/MyGame")

        with tempfile.TemporaryDirectory() as tmp:
            old_cfg = os.environ.get("XDG_CONFIG_HOME")
            os.environ["XDG_CONFIG_HOME"] = tmp
            try:
                # Native Windows
                with mock.patch("nebula_app.core.cloud_saves.os.name", "nt"), mock.patch(
                    "nebula_app.core.cloud_saves.sys.platform", "win32"
                ), mock.patch.dict(
                    os.environ,
                    {"LOCALAPPDATA": r"C:\Users\Alice\AppData\Local", "APPDATA": r"C:\Users\Alice\AppData\Roaming"},
                ):
                    p_local = _resolve_location_dir(loc_local, "gog-1", runner_kind="native")
                    p_roam = _resolve_location_dir(loc_roaming, "gog-1", runner_kind="native")
                    self.assertIsNotNone(p_local)
                    self.assertIn("AppData", str(p_local))
                    self.assertTrue(str(p_local).endswith("Saves"))
                    self.assertIsNotNone(p_roam)
                    self.assertIn("Roaming", str(p_roam))

                # Native macOS
                with mock.patch("nebula_app.core.cloud_saves.sys.platform", "darwin"), mock.patch(
                    "nebula_app.core.cloud_saves.Path.home", return_value=Path("/Users/alice")
                ):
                    p_mac = _resolve_location_dir(loc_local, "gog-2", runner_kind="native")
                    p_docs = _resolve_location_dir(loc_docs, "gog-2", runner_kind="native")
                    self.assertEqual(p_mac, Path("/Users/alice/Library/Application Support/MyGame/Saves"))
                    self.assertEqual(p_docs, Path("/Users/alice/Documents/MyGame"))

                # Wine prefix
                p_wine = _resolve_location_dir(loc_local, "gog-3", install_dir=tmp, runner_kind="wine")
                self.assertIsNotNone(p_wine)
                self.assertIn("drive_c", str(p_wine))
                self.assertIn("AppData", str(p_wine))
            finally:
                if old_cfg is None:
                    os.environ.pop("XDG_CONFIG_HOME", None)
                else:
                    os.environ["XDG_CONFIG_HOME"] = old_cfg

    def test_parse_cloud_locations_prefers_osx_on_macos(self) -> None:
        from unittest import mock

        payload = {
            "content": {
                "Windows": {
                    "cloudStorage": {
                        "enabled": True,
                        "locations": [{"name": "win", "location": "<?DOCUMENTS?>/Win"}],
                    }
                },
                "OSX": {
                    "cloudStorage": {
                        "enabled": True,
                        "locations": [{"name": "mac", "location": "<?APPLICATION_SUPPORT?>/Mac"}],
                    }
                },
            }
        }
        with mock.patch("nebula_app.core.cloud_saves.sys.platform", "darwin"):
            locs = parse_cloud_locations(payload, "cid")
            self.assertEqual(len(locs), 1)
            self.assertEqual(locs[0].name, "mac")

    def test_fetch_cloud_quota_handles_gzipped_json(self) -> None:
        import gzip
        import json
        from unittest import mock
        from nebula_app.core.cloud_saves import CloudSession, fetch_cloud_quota

        session = CloudSession(product_id=1, client_id="c", user_id="u", token="t")
        gz_payload = gzip.compress(json.dumps([{"bytes": 128}, {"bytes": 256}]).encode("utf-8"))
        with mock.patch("nebula_app.core.cloud_saves._http_bytes", return_value=(200, {}, gz_payload)):
            q = fetch_cloud_quota(session)
            self.assertEqual(q["file_count"], 2)
            self.assertEqual(q["used_bytes"], 384)


if __name__ == "__main__":
    unittest.main()
