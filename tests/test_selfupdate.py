"""Unit tests for Nebula self-update release parsing and version tracking."""
from __future__ import annotations

import os
import tempfile
import unittest

from nebula_app.core.selfupdate import (
    get_installed_tag,
    parse_latest_release,
    record_installed_tag,
)


class TestSelfUpdate(unittest.TestCase):
    def test_parse_latest_release_detects_newer_version_and_asset(self) -> None:
        releases = [
            {
                "tag_name": "v0.2.0",
                "name": "Nebula 0.2.0",
                "body": "Lots of fixes.",
                "draft": False,
                "prerelease": False,
                "html_url": "https://github.com/coreydwillis/nebula-gog/releases/tag/v0.2.0",
                "assets": [
                    {
                        "name": "Nebula_0.2.0_Linux.flatpak",
                        "browser_download_url": "https://example.com/Nebula_0.2.0_Linux.flatpak",
                    }
                ],
            }
        ]
        upd = parse_latest_release(releases, "v0.1.0", asset_suffix=".flatpak")
        self.assertIsNotNone(upd)
        assert upd is not None
        self.assertEqual(upd.tag, "v0.2.0")
        self.assertEqual(upd.asset_name, "Nebula_0.2.0_Linux.flatpak")

    def test_parse_latest_release_selects_windows_setup_installer(self) -> None:
        releases = [
            {
                "tag_name": "v0.5.0",
                "name": "Nebula 0.5.0",
                "body": "Windows Fluent installer.",
                "draft": False,
                "prerelease": False,
                "html_url": "https://github.com/coreydwillis/nebula-gog/releases/tag/v0.5.0",
                "assets": [
                    {
                        "name": "Nebula_0.5.0_Windows_Setup.exe",
                        "browser_download_url": "https://github.com/coreydwillis/nebula-gog/releases/download/v0.5.0/Nebula_0.5.0_Windows_Setup.exe",
                    }
                ],
            }
        ]
        upd = parse_latest_release(releases, "v0.4.41", asset_suffix="_windows_setup.exe")
        self.assertIsNotNone(upd)
        assert upd is not None
        self.assertEqual(upd.asset_name, "Nebula_0.5.0_Windows_Setup.exe")

    def test_parse_latest_release_returns_none_when_up_to_date(self) -> None:
        releases = [{"tag_name": "v0.1.0", "draft": False, "prerelease": False, "assets": []}]
        self.assertIsNone(parse_latest_release(releases, "v0.1.0", asset_suffix=".flatpak"))

    def test_installed_tag_persists(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            old_data = os.environ.get("XDG_DATA_HOME")
            os.environ["XDG_DATA_HOME"] = tmp
            try:
                from nebula_app import VERSION

                # Stale older recorded tag should not override newer installed VERSION
                record_installed_tag("v0.1.0")
                self.assertEqual(get_installed_tag(), f"v{VERSION}")

                # Newer self-updated tag persists
                record_installed_tag("v9.9.9")
                self.assertEqual(get_installed_tag(), "v9.9.9")
            finally:
                if old_data is None:
                    os.environ.pop("XDG_DATA_HOME", None)
                else:
                    os.environ["XDG_DATA_HOME"] = old_data


if __name__ == "__main__":
    unittest.main()
