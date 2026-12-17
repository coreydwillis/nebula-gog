"""Unit tests for Nebula local database Backup & Restore."""
from __future__ import annotations

import os
import tempfile
import unittest
import zipfile
from pathlib import Path

from nebula_app.core.backup import export_backup, import_backup
from nebula_app.core.gog_auth import GogTokens, save_tokens
from nebula_app.core.playtime import get_playtime, record_session
from nebula_app.core.tags import SavedView, add_game_tag, add_saved_view, get_game_tags, load_saved_views
from nebula_app.core.user_data import UserGameMeta, get_user_meta, save_user_meta, set_custom_cover


class TestBackupRestore(unittest.TestCase):
    def test_export_and_import_round_trip_excludes_tokens_and_remaps_covers(self) -> None:
        with tempfile.TemporaryDirectory() as src_env, tempfile.TemporaryDirectory() as dst_env:
            backup_zip = Path(src_env) / "backup.zip"
            fake_img = Path(src_env) / "cover.png"
            fake_img.write_bytes(b"\x89PNG\r\n\x1a\nCUSTOMCOVER")

            old_cfg = os.environ.get("XDG_CONFIG_HOME")
            old_data = os.environ.get("XDG_DATA_HOME")
            try:
                # Populate source environment
                os.environ["XDG_CONFIG_HOME"] = src_env
                os.environ["XDG_DATA_HOME"] = src_env

                save_tokens(GogTokens("secret-access", "secret-refresh", 9999999999, "1", "corey"))
                add_game_tag("gog-1", "Favorites")
                add_saved_view(SavedView(id="favs", name="Favorites", tags=["Favorites"], view_mode="details"))
                save_user_meta("gog-1", UserGameMeta(rating=5, notes="Must play!", launch_args="-windowed"))
                set_custom_cover("gog-1", fake_img)
                record_session("gog-1", 3600)

                summary = export_backup(backup_zip)
                self.assertGreaterEqual(summary.files_count, 4)
                self.assertEqual(summary.covers_count, 1)

                # Verify GOG tokens are NEVER leaked into the backup
                with zipfile.ZipFile(backup_zip, "r") as zf:
                    names = zf.namelist()
                    self.assertFalse(any("tokens.json" in n for n in names))
                    self.assertIn("manifest.json", names)

                # Restore into a completely fresh target environment
                os.environ["XDG_CONFIG_HOME"] = dst_env
                os.environ["XDG_DATA_HOME"] = dst_env

                restored = import_backup(backup_zip)
                self.assertGreaterEqual(restored.files_count, 4)
                self.assertEqual(restored.covers_count, 1)

                self.assertEqual(get_game_tags("gog-1"), ["Favorites"])
                views = load_saved_views()
                self.assertEqual(len(views), 1)
                self.assertEqual(views[0].name, "Favorites")

                um = get_user_meta("gog-1")
                self.assertEqual(um.rating, 5)
                self.assertEqual(um.notes, "Must play!")
                self.assertEqual(um.launch_args, "-windowed")
                self.assertTrue(Path(um.custom_cover).is_file())
                self.assertTrue(um.custom_cover.startswith(dst_env))

                secs, _ = get_playtime("gog-1")
                self.assertEqual(secs, 3600)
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
