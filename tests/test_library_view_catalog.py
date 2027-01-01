import unittest
import re
from pathlib import Path
from contextlib import redirect_stdout
from io import StringIO
from unittest.mock import patch

from nebula_app.core.detail_layout import LIBRARY_NAVIGATION, LIBRARY_VIEW_IDS, LIBRARY_VIEWS, CLOUD_ACTIONS, visible_hero_actions, PREFERENCE_SECTIONS, THEME_IDS, THEME_OPTIONS, valid_library_view


class LibraryViewCatalogTests(unittest.TestCase):
    def test_navigation_ids_are_unique_and_include_platform_filters(self):
        ids = [item["id"] for item in LIBRARY_NAVIGATION]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(ids, ["all", "recent", "installed", "linux", "mac", "windows", "hidden"])
    def test_hero_action_visibility(self):
        cases = [
            (False, False, False, []),
            (False, True, True, ["install"]),
            (True, False, True, ["play"]),
            (True, True, False, ["play", "folder"]),
        ]
        for installed, folder, can_install, expected in cases:
            with self.subTest(installed=installed, folder=folder, can_install=can_install):
                actions = visible_hero_actions(installed=installed, has_folder=folder, can_install=can_install)
                self.assertEqual([a["id"] for a in actions], expected)
                self.assertLessEqual(sum(a["primary"] for a in actions), 1)

    def test_cloud_actions_have_unique_modes_and_one_primary(self):
        self.assertEqual([a["id"] for a in CLOUD_ACTIONS], ["sync", "download", "upload"])
        self.assertEqual([a["id"] for a in CLOUD_ACTIONS if a["primary"]], ["sync"])
        self.assertTrue(all(a["label"] for a in CLOUD_ACTIONS))

    def test_preferences_sections_have_platforms_and_unique_ids(self):
        ids = [section["id"] for section in PREFERENCE_SECTIONS]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(ids[0], "accounts")
        self.assertEqual(ids[-1], "reset")
        for platform in ("linux", "macos", "windows"):
            visible = [section["id"] for section in PREFERENCE_SECTIONS if platform in section["platforms"]]
            self.assertIn("appearance", visible)
            self.assertIn("backup", visible)
        self.assertEqual(next(s["platforms"] for s in PREFERENCE_SECTIONS if s["id"] == "folders"), ["linux"])

    def test_native_preferences_renderers_cover_declared_sections(self):
        root = Path(__file__).resolve().parents[1]
        sources = {
            "linux": ("nebula_app/ui/preferences_dialog.py", r'add_section\("([a-z]+)"'),
            "windows": ("platforms/windows/MainWindow.xaml.cs", r'Section\("([a-z]+)"\)'),
            "macos": ("platforms/macos/Sources/NebulaApp.swift", r'case "([a-z]+)":'),
        }
        for platform, (path, pattern) in sources.items():
            source = (root / path).read_text(encoding="utf-8")
            if platform == "windows":
                source = source.split("private void PreferencesButton_Click(", 1)[1].split("private async void AuthButton_Click(", 1)[0]
            if platform == "macos":
                source = source.split("private func preferenceSection(", 1)[1].split("var body: some View", 1)[0]
            rendered = set(re.findall(pattern, source))
            expected = {s["id"] for s in PREFERENCE_SECTIONS if platform in s["platforms"]}
            self.assertEqual(rendered, expected, platform)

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
