"""Unit tests for Nebula's recommended companion/launcher registry."""
from __future__ import annotations

import os
import tempfile
import unittest

from nebula_app.core.companions import (
    find_companion_binary,
    find_companion_by_id,
    find_companion_for_game,
    find_companions_for_game,
    get_use_companion_on_play,
    is_version_outdated,
    set_use_companion_on_play,
)


class TestCompanions(unittest.TestCase):
    def test_use_companion_on_play_preference(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            old_cfg = os.environ.get("XDG_CONFIG_HOME")
            os.environ["XDG_CONFIG_HOME"] = tmp
            try:
                self.assertTrue(get_use_companion_on_play("gog-1"))
                set_use_companion_on_play("gog-1", False)
                self.assertFalse(get_use_companion_on_play("gog-1"))
                set_use_companion_on_play("gog-1", True)
                self.assertTrue(get_use_companion_on_play("gog-1"))
                set_use_companion_on_play("gog-1", True, spec_id="psycoopdx")
                self.assertTrue(get_use_companion_on_play("gog-1", spec_id="psycoopdx"))
                self.assertFalse(get_use_companion_on_play("gog-1", spec_id="psychonauts-launcher"))
            finally:
                if old_cfg is None:
                    os.environ.pop("XDG_CONFIG_HOME", None)
                else:
                    os.environ["XDG_CONFIG_HOME"] = old_cfg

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

        all_psy = find_companions_for_game("Psychonauts")
        ids = [c.id for c in all_psy]
        self.assertEqual(ids, ["psychonauts-launcher", "psycoopdx"])
        coop = all_psy[1]
        self.assertEqual(coop.name, "PsyCoopDX Multiplayer Mod")
        self.assertEqual(coop.badge, "")
        self.assertNotIn("early preview", coop.description.lower())
        self.assertFalse(coop.recommended_by_default)
        self.assertEqual(c1.asset_suffix_for_platform("darwin"), ".dmg")
        self.assertEqual(c1.asset_suffix_for_platform("win32"), ".exe")
        self.assertEqual(c1.windows_exe_name, "PsychonautsLauncher.exe")
        self.assertEqual(c1.macos_app_name, "Psychonauts Launcher.app")
        self.assertEqual(coop.asset_suffix_for_platform("linux"), ".flatpak")
        self.assertEqual(coop.asset_suffix_for_platform("darwin"), ".dmg")
        self.assertEqual(coop.asset_suffix_for_platform("win32"), ".exe")
        self.assertEqual(coop.windows_exe_name, "PsyCoopDX.exe")
        self.assertEqual(coop.macos_app_name, "psycoopdx.app")

        c2 = find_companion_for_game("Psychonauts 2")
        self.assertIsNone(c2)
        self.assertEqual(find_companions_for_game("Psychonauts 2"), [])

    def test_matches_dark_corners_of_the_earth(self) -> None:
        c = find_companion_for_game("Call of Cthulhu: Dark Corners of the Earth")
        self.assertIsNotNone(c)
        assert c is not None
        self.assertEqual(c.id, "dcote-launcher")
        self.assertEqual(c.github_repo, "coreydwillis/DCotE-Launcher")

    def test_returns_none_for_unlinked_game(self) -> None:
        self.assertIsNone(find_companion_for_game("Some Random Indie Game"))

    def test_find_companion_by_id_and_windows_detection(self) -> None:
        from pathlib import Path
        from unittest import mock

        psy = find_companion_by_id("psychonauts-launcher")
        coop = find_companion_by_id("psycoopdx")
        dcote = find_companion_by_id("dcote-launcher")
        self.assertIsNotNone(psy)
        self.assertIsNotNone(coop)
        self.assertIsNotNone(dcote)
        assert psy is not None and coop is not None and dcote is not None
        self.assertEqual(coop.badge, "")

        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "Programs" / "PsyCoopDX" / "PsyCoopDX.exe"
            exe.parent.mkdir(parents=True, exist_ok=True)
            exe.write_bytes(b"MZ")
            with mock.patch("nebula_app.core.companions.sys.platform", "win32"), \
                 mock.patch("nebula_app.core.companions._windows_reg_value", return_value=""), \
                 mock.patch.dict(os.environ, {"LOCALAPPDATA": tmp}):
                found = find_companion_binary(coop)
                self.assertEqual(found, exe)

            dcote_game = Path(tmp) / "dcote"
            dcote_exe = dcote_game / "Engine" / "DCotELauncher.exe"
            dcote_exe.parent.mkdir(parents=True, exist_ok=True)
            dcote_exe.write_bytes(b"MZ")
            with mock.patch("nebula_app.core.companions.sys.platform", "win32"):
                self.assertEqual(find_companion_binary(dcote, dcote_game), dcote_exe)

    def test_matches_official_gog_mods(self) -> None:
        from nebula_app.core.companions import BUILTIN_COMPANIONS

        gog_mods = [c for c in BUILTIN_COMPANIONS if c.is_gog_mod]
        self.assertEqual(len(gog_mods), 30)

        f4_ids = [c.id for c in find_companions_for_game("Fallout 4: Game of the Year Edition")]
        self.assertIn("gog-mod-fallout-london", f4_ids)
        self.assertIn("gog-mod-america-rising-2", f4_ids)

        mw_ids = [c.id for c in find_companions_for_game("The Elder Scrolls III: Morrowind GOTY")]
        self.assertIn("gog-mod-openmw", mw_ids)
        self.assertIn("gog-mod-tamriel-rebuilt", mw_ids)

        d1_ids = [c.id for c in find_companions_for_game("Diablo + Hellfire")]
        self.assertIn("gog-mod-devilutionx", d1_ids)
        self.assertIn("gog-mod-diablo-belzebub", d1_ids)
        self.assertEqual(find_companions_for_game("Diablo II"), [])

        vtmb = find_companions_for_game("Vampire: The Masquerade - Bloodlines")
        self.assertEqual([c.id for c in vtmb], ["gog-mod-vtmb-unofficial-patch"])
        self.assertTrue(vtmb[0].is_gog_mod)
        self.assertEqual(vtmb[0].badge, "GOG Mod")


if __name__ == "__main__":
    unittest.main()
