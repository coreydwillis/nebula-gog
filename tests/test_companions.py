"""Unit tests for Nebula's recommended companion/launcher registry."""
from __future__ import annotations

import unittest

from nebula_app.core.companions import find_companion_for_game, is_version_outdated


class TestCompanions(unittest.TestCase):
    def test_version_outdated_comparison(self) -> None:
        self.assertTrue(is_version_outdated("v0.1.0-alpha.1", "v0.1.1-alpha.1"))
        self.assertTrue(is_version_outdated("v0.1.0-alpha.1", "v0.1.0"))
        self.assertTrue(is_version_outdated("0.1.0", "v0.1.1-alpha.1"))
        self.assertFalse(is_version_outdated("v0.1.1-alpha.1", "v0.1.1-alpha.1"))
        self.assertFalse(is_version_outdated("0.1.1", "v0.1.1-alpha.1"))
        self.assertFalse(is_version_outdated("v0.2.0", "v0.1.1"))

    def test_matches_psychonauts_but_not_psychonauts_2(self) -> None:
        c1 = find_companion_for_game("Psychonauts")
        self.assertIsNotNone(c1)
        assert c1 is not None
        self.assertEqual(c1.id, "psychonauts-launcher")
        self.assertTrue(c1.recommended_by_default)

        c2 = find_companion_for_game("Psychonauts 2")
        self.assertIsNone(c2)

    def test_matches_dark_corners_of_the_earth(self) -> None:
        c = find_companion_for_game("Call of Cthulhu: Dark Corners of the Earth")
        self.assertIsNotNone(c)
        assert c is not None
        self.assertEqual(c.id, "dcote-launcher")
        self.assertEqual(c.github_repo, "coreydwillis/DCotE-Launcher")

    def test_returns_none_for_unlinked_game(self) -> None:
        self.assertIsNone(find_companion_for_game("Some Random Indie Game"))


if __name__ == "__main__":
    unittest.main()
