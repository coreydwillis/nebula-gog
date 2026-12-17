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


if __name__ == "__main__":
    unittest.main()
