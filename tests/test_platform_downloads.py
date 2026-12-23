"""Prevent cross-platform automatic downloads and accidental branch switches."""
from __future__ import annotations

import unittest
from unittest.mock import patch

from nebula_app.core.gog_auth import RemoteInstaller, pick_preferred_installer, GameAccountDetails, RemoteDlc
from nebula_app.core.dlc_manager import fetch_game_dlcs_and_languages
from nebula_app.core.galaxy_builds import parse_galaxy_builds, check_build_update, _gog_os_candidates


class PlatformDownloadTests(unittest.TestCase):
    def setUp(self):
        self.installers = [RemoteInstaller(os_name, os_name, "1", "English", "1 MB", "/" + os_name)
                           for os_name in ("linux", "windows", "mac")]

    def test_macos_aliases_prefer_native_installer(self):
        for alias in ("mac", "macos", "osx", "darwin"):
            with self.subTest(alias=alias):
                self.assertEqual(pick_preferred_installer(self.installers, alias).os_name, "mac")
                self.assertEqual(_gog_os_candidates(alias)[0], "osx")

    def test_automatic_selection_rejects_incompatible_native_downloads(self):
        for target, installers in (("windows", [self.installers[0], self.installers[2]]),
                                   ("macos", [self.installers[0]]), ("linux", [self.installers[2]]),
                                   ("unknown", self.installers)):
            with self.subTest(target=target):
                self.assertIsNone(pick_preferred_installer(installers, target))

    def test_windows_compatibility_fallback_is_preserved(self):
        for target in ("macos", "linux", "windows"):
            self.assertEqual(pick_preferred_installer([self.installers[1]], target).os_name, "windows")

    def test_dlc_selection_uses_macos_and_omits_incompatible_content(self):
        details = GameAccountDetails([], [], [RemoteDlc("All platforms", self.installers),
                                             RemoteDlc("Linux only", [self.installers[0]])])
        with patch("nebula_app.core.dlc_manager.ensure_valid_tokens", return_value=object()), \
                patch("nebula_app.core.dlc_manager.fetch_game_account_details", return_value=details), \
                patch("nebula_app.core.dlc_manager.detect_installed_dlcs", return_value=set()), \
                patch("nebula_app.core.dlc_manager.detect_game_language", return_value="English"), \
                patch("nebula_app.core.dlc_manager.current_os", return_value="macos"):
            result = fetch_game_dlcs_and_languages(123, "")
        self.assertEqual([d["title"] for d in result["dlcs"]], ["All platforms"])
        self.assertEqual(result["dlcs"][0]["os_name"], "mac")

    def test_no_automatic_update_from_alternate_branch(self):
        builds = parse_galaxy_builds({"items": [{"build_id": "10", "branch": "beta", "version_name": "9.0"}]}, 123)
        self.assertIsNone(check_build_update("1.0", builds))

    def test_default_branch_update_still_selected(self):
        builds = parse_galaxy_builds({"items": [
            {"build_id": "10", "branch": "beta", "version_name": "9.0", "date_published": "2026-12-22"},
            {"build_id": "9", "version_name": "2.0", "date_published": "2026-12-21"}]}, 123)
        self.assertEqual(check_build_update("1.0", builds).build_id, "9")


if __name__ == "__main__":
    unittest.main()
