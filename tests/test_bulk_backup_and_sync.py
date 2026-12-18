"""Tests for Issues #1 and #3:
- Bulk offline installer backup size parsing & storage space calculation
- GOG account tags/hidden parsing & cross-device Sync Folder merging (excluding tokens)
"""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

from nebula_app.core.bulk_backup import BackupCandidate, compute_backup_space, parse_size_to_bytes
from nebula_app.core.library_sync import parse_gog_filtered_tags_and_hidden, sync_with_folder
from nebula_app.core.tags import SavedView, add_game_tag, add_saved_view, get_game_tags, load_saved_views
from nebula_app.core.user_data import UserGameMeta, get_user_meta, save_user_meta


class TestBulkBackupAndSync(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self._old_cfg = os.environ.get("XDG_CONFIG_HOME")
        self._old_data = os.environ.get("XDG_DATA_HOME")
        os.environ["XDG_CONFIG_HOME"] = str(Path(self._tmp.name) / "cfg")
        os.environ["XDG_DATA_HOME"] = str(Path(self._tmp.name) / "data")

    def tearDown(self) -> None:
        if self._old_cfg is None:
            os.environ.pop("XDG_CONFIG_HOME", None)
        else:
            os.environ["XDG_CONFIG_HOME"] = self._old_cfg
        if self._old_data is None:
            os.environ.pop("XDG_DATA_HOME", None)
        else:
            os.environ["XDG_DATA_HOME"] = self._old_data
        self._tmp.cleanup()

    def test_parse_size_to_bytes_and_compute_space(self) -> None:
        self.assertEqual(parse_size_to_bytes("512 MB"), 512 * 1024 * 1024)
        self.assertEqual(parse_size_to_bytes("1.5 GB"), int(round(1.5 * 1024**3)))
        self.assertEqual(parse_size_to_bytes("800 KB"), 800 * 1024)
        self.assertEqual(parse_size_to_bytes(""), 0)

        items = [
            BackupCandidate(
                id="1", product_id=10, game_title="Game A", item_name="A.sh",
                kind="installer", os_name="linux", language="English",
                size_text="100 MB", size_bytes=100 * 1024 * 1024, downlink="https://cdn.gog.com/a",
            ),
            BackupCandidate(
                id="2", product_id=20, game_title="Game B", item_name="B.exe",
                kind="installer", os_name="windows", language="English",
                size_text="200 MB", size_bytes=200 * 1024 * 1024, downlink="https://cdn.gog.com/b",
            ),
        ]
        sp = compute_backup_space(items, self._tmp.name)
        self.assertEqual(sp["count"], 2)
        self.assertEqual(sp["total_bytes"], 300 * 1024 * 1024)
        self.assertGreater(sp["free_bytes"], 0)
        self.assertTrue(sp["fits"])

    def test_parse_gog_filtered_tags_and_hidden(self) -> None:
        raw = {
            "tags": [{"id": "1", "name": "Favorites"}, {"id": "2", "name": "Co-op"}],
            "products": [
                {"id": 1207658924, "tags": ["1", "2"], "isHidden": False},
                {"id": 999999, "tags": ["1"], "isHidden": True},
            ],
        }
        tags_map, hidden_set = parse_gog_filtered_tags_and_hidden(raw)
        self.assertEqual(tags_map[1207658924], ["Favorites", "Co-op"])
        self.assertEqual(hidden_set, {999999})

    def test_sync_with_folder_merges_two_devices_and_excludes_tokens(self) -> None:
        sync_dir = Path(self._tmp.name) / "shared_sync"
        sync_dir.mkdir()
        # Simulate another device's existing sync file
        (sync_dir / "nebula_library_sync.json").write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "tags": {"gog-100": ["Classic", "RPG"]},
                    "saved_views": [
                        {"id": "v-remote", "name": "Remote RPGs", "base_filter": "all", "tags": ["RPG"]}
                    ],
                    "user_meta": {
                        "gog-100": {"rating": 5, "notes": "Great game", "hidden": False}
                    },
                }
            ),
            encoding="utf-8",
        )

        # Local device has its own tag, saved view, and rating on another game
        add_game_tag("gog-100", "Favorites")
        add_saved_view(SavedView(id="v-local", name="Local Favs", base_filter="installed", tags=["Favorites"]))
        save_user_meta("gog-200", UserGameMeta(rating=4, notes="Local note", hidden=True))

        res = sync_with_folder(sync_dir)
        self.assertTrue(res["ok"])
        self.assertEqual(set(get_game_tags("gog-100")), {"Classic", "Favorites", "RPG"})
        view_ids = {v.id for v in load_saved_views()}
        self.assertEqual(view_ids, {"v-remote", "v-local"})
        self.assertEqual(get_user_meta("gog-100").rating, 5)
        self.assertEqual(get_user_meta("gog-200").rating, 4)

        # Ensure tokens are never written to sync folder
        synced_text = (sync_dir / "nebula_library_sync.json").read_text(encoding="utf-8")
        self.assertNotIn("access_token", synced_text)
        self.assertNotIn("refresh_token", synced_text)


if __name__ == "__main__":
    unittest.main()
