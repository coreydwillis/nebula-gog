"""Unit tests for GOG library disk cache."""
from __future__ import annotations

import os
import tempfile
import unittest

from nebula_app.core.gog_auth import RemoteGame
from nebula_app.core.library import (
    clear_cached_remote_games,
    load_cached_remote_games,
    save_cached_remote_games,
)


class TestLibraryCache(unittest.TestCase):
    def test_remote_games_cache_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            old_cache = os.environ.get("XDG_CACHE_HOME")
            os.environ["XDG_CACHE_HOME"] = tmp
            try:
                games = [
                    RemoteGame(
                        product_id=101,
                        title="Psychonauts",
                        slug="psychonauts",
                        cover_url="https://example.com/p1.jpg",
                        works_on_linux=True,
                        works_on_windows=True,
                        works_on_mac=True,
                        category="Adventure",
                    )
                ]
                save_cached_remote_games(games)
                loaded = load_cached_remote_games()
                self.assertEqual(len(loaded), 1)
                self.assertEqual(loaded[0].title, "Psychonauts")
                self.assertEqual(loaded[0].category, "Adventure")

                clear_cached_remote_games()
                self.assertEqual(load_cached_remote_games(), [])
            finally:
                if old_cache is None:
                    os.environ.pop("XDG_CACHE_HOME", None)
                else:
                    os.environ["XDG_CACHE_HOME"] = old_cache

    def test_build_library_populates_user_meta_notes_launch_args_and_env_vars(self) -> None:
        from dataclasses import asdict
        from nebula_app.core.library import build_library
        from nebula_app.core.user_data import UserGameMeta, save_user_meta

        with tempfile.TemporaryDirectory() as tmp:
            old_cfg = os.environ.get("XDG_CONFIG_HOME")
            old_data = os.environ.get("XDG_DATA_HOME")
            os.environ["XDG_CONFIG_HOME"] = tmp
            os.environ["XDG_DATA_HOME"] = tmp
            try:
                save_user_meta(
                    "gog-777",
                    UserGameMeta(
                        rating=5,
                        notes="Play with controller",
                        hidden=False,
                        launch_args="--fullscreen --skip-intro",
                        env_vars="DXVK_HUD=fps PROTON_LOG=1",
                    ),
                )
                entries = build_library(
                    remote_games=[
                        RemoteGame(
                            product_id=777,
                            title="Hollow Knight",
                            slug="hollow_knight",
                            cover_url="",
                            works_on_linux=True,
                            works_on_windows=True,
                            works_on_mac=True,
                            category="Action",
                        )
                    ]
                )
                self.assertEqual(len(entries), 1)
                entry = entries[0]
                self.assertEqual(entry.notes, "Play with controller")
                self.assertEqual(entry.launch_args, "--fullscreen --skip-intro")
                self.assertEqual(entry.env_vars, "DXVK_HUD=fps PROTON_LOG=1")
                payload = asdict(entry)
                self.assertEqual(payload["notes"], "Play with controller")
                self.assertEqual(payload["launch_args"], "--fullscreen --skip-intro")
                self.assertEqual(payload["env_vars"], "DXVK_HUD=fps PROTON_LOG=1")
            finally:
                if old_cfg is None:
                    os.environ.pop("XDG_CONFIG_HOME", None)
                else:
                    os.environ["XDG_CONFIG_HOME"] = old_cfg
                if old_data is None:
                    os.environ.pop("XDG_DATA_HOME", None)
                else:
                    os.environ["XDG_DATA_HOME"] = old_data

    def test_cached_cover_path_ignores_zero_byte_file(self) -> None:
        from pathlib import Path
        from nebula_app.core.config import covers_cache_dir
        from nebula_app.core.library import GameEntry, cached_cover_path

        with tempfile.TemporaryDirectory() as tmp:
            old_cache = os.environ.get("XDG_CACHE_HOME")
            os.environ["XDG_CACHE_HOME"] = tmp
            try:
                entry = GameEntry(key="gog-888", title="Test", cover_url="https://example.com/c.jpg")
                zero_file = covers_cache_dir() / "gog-888.jpg"
                zero_file.write_bytes(b"")
                self.assertIsNone(cached_cover_path(entry))
                zero_file.write_bytes(b"\xff\xd8\xff\xe0")
                self.assertEqual(cached_cover_path(entry), zero_file)
            finally:
                if old_cache is None:
                    os.environ.pop("XDG_CACHE_HOME", None)
                else:
                    os.environ["XDG_CACHE_HOME"] = old_cache


if __name__ == "__main__":
    unittest.main()
