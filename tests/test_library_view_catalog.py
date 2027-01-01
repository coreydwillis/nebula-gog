import unittest
from contextlib import redirect_stdout
from io import StringIO
from unittest.mock import patch

from nebula_app.core.detail_layout import LIBRARY_NAVIGATION, LIBRARY_VIEW_IDS, LIBRARY_VIEWS, THEME_IDS, THEME_OPTIONS, valid_library_view


class LibraryViewCatalogTests(unittest.TestCase):
    def test_navigation_ids_are_unique_and_include_platform_filters(self):
        ids = [item["id"] for item in LIBRARY_NAVIGATION]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(ids, ["all", "recent", "installed", "linux", "mac", "windows", "hidden"])
    def test_theme_options_match_supported_settings(self):
        self.assertEqual(THEME_IDS, ("system", "light", "dark"))
        self.assertTrue(all(option["label"] for option in THEME_OPTIONS))

    def test_saved_ids_and_fallback(self):
        self.assertEqual(LIBRARY_VIEW_IDS, ("grid", "mosaic", "list", "details"))
        for view in LIBRARY_VIEWS:
            self.assertEqual(valid_library_view(view["id"]), view["id"])
            self.assertTrue(view["label"])
            self.assertTrue(view["description"])
        self.assertEqual(valid_library_view("removed"), "grid")

    def test_cli_accepts_each_catalog_view(self):
        from nebula_app.core import cli_bridge
        for mode in LIBRARY_VIEW_IDS:
            with patch.object(cli_bridge, "_cmd_config_set", side_effect=lambda args: args.view_mode), redirect_stdout(StringIO()) as output:
                self.assertEqual(cli_bridge.main(["config-set", "--view-mode", mode]), 0)
                self.assertIn(mode, output.getvalue())


if __name__ == "__main__":
    unittest.main()
