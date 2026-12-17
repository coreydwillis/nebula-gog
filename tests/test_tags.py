"""Unit tests for user tags, saved custom views, and store metadata parsing."""
from __future__ import annotations

import os
import tempfile
import unittest

from nebula_app.core.gog_metadata import _strip_html
from nebula_app.core.tags import (
    SavedView,
    add_game_tag,
    add_saved_view,
    all_known_tags,
    delete_saved_view,
    get_game_tags,
    load_saved_views,
    remove_game_tag,
)


class TestTagsAndViews(unittest.TestCase):
    def test_add_remove_and_list_tags(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            old_data = os.environ.get("XDG_DATA_HOME")
            os.environ["XDG_DATA_HOME"] = tmp
            try:
                add_game_tag("gog-1", "Favorites")
                add_game_tag("gog-1", "Cozy")
                add_game_tag("gog-2", "Cozy")
                self.assertEqual(get_game_tags("gog-1"), ["Cozy", "Favorites"])
                self.assertEqual(all_known_tags(), ["Cozy", "Favorites"])

                remove_game_tag("gog-1", "Cozy")
                self.assertEqual(get_game_tags("gog-1"), ["Favorites"])
            finally:
                if old_data is None:
                    os.environ.pop("XDG_DATA_HOME", None)
                else:
                    os.environ["XDG_DATA_HOME"] = old_data

    def test_saved_views_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            old_cfg = os.environ.get("XDG_CONFIG_HOME")
            os.environ["XDG_CONFIG_HOME"] = tmp
            try:
                sv = SavedView(
                    id="cozy-deck",
                    name="Cozy Deck Games",
                    base_filter="linux",
                    tags=["Cozy", "Favorites"],
                    view_mode="details",
                    sort_by="title_asc",
                )
                add_saved_view(sv)
                loaded = load_saved_views()
                self.assertEqual(len(loaded), 1)
                self.assertEqual(loaded[0].name, "Cozy Deck Games")
                self.assertEqual(loaded[0].tags, ["Cozy", "Favorites"])

                delete_saved_view("cozy-deck")
                self.assertEqual(load_saved_views(), [])
            finally:
                if old_cfg is None:
                    os.environ.pop("XDG_CONFIG_HOME", None)
                else:
                    os.environ["XDG_CONFIG_HOME"] = old_cfg

    def test_strip_html_produces_clean_paragraphs(self) -> None:
        raw = "<p>Hello <b>Psychonauts</b>!<br/>Ready to explore &amp; jump?</p>"
        self.assertEqual(_strip_html(raw), "Hello Psychonauts!\nReady to explore & jump?")


if __name__ == "__main__":
    unittest.main()
