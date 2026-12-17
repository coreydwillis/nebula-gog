"""Unit tests for GOG account details (DLCs, CD key, changelog), achievements, and playtime."""
from __future__ import annotations

import os
import tempfile
import unittest

from nebula_app.core.achievements import parse_achievements
from nebula_app.core.gog_auth import parse_game_account_details
from nebula_app.core.playtime import format_playtime, get_playtime, record_session


class TestGogFeatures(unittest.TestCase):
    def test_parse_game_account_details_extracts_dlcs_key_changelog_and_extras(self) -> None:
        raw = {
            "downloads": [
                ["English", {"linux": [{"name": "Game", "version": "1.2", "size": "2 GB", "manualUrl": "/down/g"}]}]
            ],
            "extras": [{"name": "Wallpapers", "type": "wallpapers", "info": "20 MB", "manualUrl": "/down/w"}],
            "dlcs": [
                {
                    "title": "Expansion Pack",
                    "downloads": [
                        ["English", {"linux": [{"name": "Exp", "version": "1.0", "size": "500 MB", "manualUrl": "/down/d"}]}]
                    ],
                }
            ],
            "changelog": "<p>Fixed crash on startup.</p>",
            "cdKey": "ABCD-1234-EFGH-5678",
        }
        details = parse_game_account_details(raw)
        self.assertEqual(len(details.installers), 1)
        self.assertEqual(len(details.extras), 1)
        self.assertEqual(len(details.dlcs), 1)
        self.assertEqual(details.dlcs[0].title, "Expansion Pack")
        self.assertEqual(details.cd_key, "ABCD-1234-EFGH-5678")
        self.assertIn("Fixed crash", details.changelog)

    def test_parse_achievements_sorts_unlocked_first(self) -> None:
        raw = {
            "items": [
                {"achievement_key": "a1", "name": "Locked One", "description": "Desc", "date_unlocked": None, "rarity": 10.5},
                {"achievement_key": "a2", "name": "Unlocked One", "description": "Done", "date_unlocked": "2026-01-05T12:00:00+0000", "rarity": 55.2},
            ]
        }
        achs = parse_achievements(raw)
        self.assertEqual(len(achs), 2)
        self.assertTrue(achs[0].unlocked)
        self.assertEqual(achs[0].name, "Unlocked One")
        self.assertEqual(achs[0].date_unlocked, "2026-01-05")
        self.assertFalse(achs[1].unlocked)

    def test_playtime_recording_and_formatting(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            old_data = os.environ.get("XDG_DATA_HOME")
            os.environ["XDG_DATA_HOME"] = tmp
            try:
                record_session("gog-1", 4500)
                secs, last = get_playtime("gog-1")
                self.assertEqual(secs, 4500)
                self.assertGreater(last, 0)
                self.assertEqual(format_playtime(secs), "1h 15m")
                self.assertEqual(format_playtime(0), "Not played yet")
            finally:
                if old_data is None:
                    os.environ.pop("XDG_DATA_HOME", None)
                else:
                    os.environ["XDG_DATA_HOME"] = old_data


if __name__ == "__main__":
    unittest.main()
