"""Unit tests for Steam non-Steam shortcut exporter (binary shortcuts.vdf + grid art)."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from nebula_app.core.steam_shortcuts import (
    add_steam_shortcut,
    compute_steam_appid,
    encode_binary_vdf,
    is_steam_shortcut_installed,
    parse_binary_vdf,
    remove_steam_shortcut,
)


class TestSteamShortcuts(unittest.TestCase):
    def test_binary_vdf_round_trip_preserves_existing_entries(self) -> None:
        original = {
            "shortcuts": {
                "0": {
                    "appid": 2147483649,
                    "AppName": "Existing Non-Steam App",
                    "Exe": '"/usr/bin/mygame"',
                    "StartDir": '"/home/user/games"',
                    "LaunchOptions": "--fullscreen",
                    "AllowOverlay": 1,
                    "tags": {"0": "Favorites"},
                }
            }
        }
        raw = encode_binary_vdf(original)
        parsed = parse_binary_vdf(raw)
        self.assertEqual(parsed["shortcuts"]["0"]["AppName"], "Existing Non-Steam App")
        self.assertEqual(parsed["shortcuts"]["0"]["appid"], 2147483649)
        self.assertEqual(parsed["shortcuts"]["0"]["tags"]["0"], "Favorites")

    def test_compute_steam_appid_sets_high_bit(self) -> None:
        appid = compute_steam_appid('"/usr/bin/flatpak"', "Psychonauts")
        self.assertTrue(appid & 0x80000000)
        self.assertEqual(appid, compute_steam_appid('"/usr/bin/flatpak"', "Psychonauts"))

    def test_add_check_and_remove_shortcut_with_grid_art(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_dir = Path(tmp) / "userdata" / "12345" / "config"
            cfg_dir.mkdir(parents=True)
            vdf_path = cfg_dir / "shortcuts.vdf"
            # Seed with an unrelated shortcut to verify it is preserved
            vdf_path.write_bytes(
                encode_binary_vdf(
                    {
                        "shortcuts": {
                            "0": {
                                "appid": 2147483650,
                                "AppName": "Other Game",
                                "Exe": '"/bin/other"',
                                "StartDir": '"/tmp"',
                                "tags": {"0": "Other"},
                            }
                        }
                    }
                )
            )
            cover = Path(tmp) / "cover.jpg"
            cover.write_bytes(b"\xff\xd8\xff\xe0fakejpg")

            self.assertFalse(is_steam_shortcut_installed("gog-1207658924", "Psychonauts", config_dirs=[cfg_dir]))

            res = add_steam_shortcut(
                "gog-1207658924",
                "Psychonauts",
                Path(tmp) / "Psychonauts",
                product_id=1207658924,
                cover_path=cover,
                config_dirs=[cfg_dir],
            )
            self.assertTrue(res["ok"])
            self.assertTrue(res["added"])
            self.assertTrue(is_steam_shortcut_installed("gog-1207658924", "Psychonauts", config_dirs=[cfg_dir]))
            self.assertTrue((cfg_dir / "shortcuts.vdf.nebula.bak").is_file())

            # Verify both existing and new shortcuts exist and grid art was copied
            parsed = parse_binary_vdf(vdf_path.read_bytes())
            names = [e["AppName"] for e in parsed["shortcuts"].values()]
            self.assertIn("Other Game", names)
            self.assertIn("Psychonauts", names)
            appid = res["appid"]
            self.assertTrue((cfg_dir / "grid" / f"{appid}p.jpg").is_file())
            self.assertTrue((cfg_dir / "grid" / f"{appid}_hero.jpg").is_file())

            # Remove should delete only Psychonauts + its grid art, keeping Other Game
            rm = remove_steam_shortcut("gog-1207658924", "Psychonauts", config_dirs=[cfg_dir])
            self.assertTrue(rm["ok"])
            self.assertFalse(is_steam_shortcut_installed("gog-1207658924", "Psychonauts", config_dirs=[cfg_dir]))
            parsed_after = parse_binary_vdf(vdf_path.read_bytes())
            names_after = [e["AppName"] for e in parsed_after["shortcuts"].values()]
            self.assertEqual(names_after, ["Other Game"])
            self.assertFalse((cfg_dir / "grid" / f"{appid}p.jpg").exists())

    def test_headless_launch_flag_runs_without_gtk(self) -> None:
        from unittest.mock import MagicMock, patch
        from nebula_app.__main__ import main as app_main

        fake_proc = MagicMock()
        fake_proc.wait.return_value = 0
        installed = {
            "gog-99": {
                "title": "Test Game",
                "install_dir": "/tmp/test-game",
                "product_id": 99,
                "runner_kind": "native",
            }
        }

        def _fake_track(_k, _p, *, on_finished=None, **_kw):
            if on_finished:
                on_finished()

        with patch("nebula_app.core.config.load_installed_games", return_value=installed), \
             patch("nebula_app.core.cloud_saves.auto_sync_cloud_saves") as mock_sync, \
             patch("nebula_app.core.runner.launch_installed_game", return_value=fake_proc) as mock_launch, \
             patch("nebula_app.core.playtime.track_process_playtime", side_effect=_fake_track) as mock_track:
            rc = app_main(["--launch", "gog-99"])

        self.assertEqual(rc, 0)
        mock_sync.assert_called_once()
        mock_launch.assert_called_once()
        mock_track.assert_called_once()

    def test_native_frontend_shortcut_starts_in_package_root(self) -> None:
        """Steam gives no PYTHONPATH, so StartDir must contain the nebula_app package."""
        from unittest.mock import patch
        import nebula_app
        from nebula_app.core import steam_shortcuts

        pkg_root = Path(nebula_app.__file__).resolve().parent.parent
        for os_name in ("windows", "macos"):
            with patch.object(steam_shortcuts, "current_os", return_value=os_name):
                exe, start_dir, opts = steam_shortcuts._build_launch_spec(
                    "gog-1", "My Game", Path(tempfile.gettempdir()) / "My Game", 1
                )
            self.assertEqual(start_dir, f'"{pkg_root}"')
            self.assertTrue((Path(start_dir.strip('"')) / "nebula_app" / "__init__.py").is_file())
            self.assertIn("-m nebula_app.core.cli_bridge launch", opts)
            self.assertIn("My Game", opts)
            self.assertIn("--wait", opts)


if __name__ == "__main__":
    unittest.main()
