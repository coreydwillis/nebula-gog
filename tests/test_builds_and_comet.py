"""Unit tests for GOG Galaxy Builds & Rollback and Comet In-Game Galaxy SDK bridge."""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from nebula_app.core.comet import build_comet_command, comet_asset_name
from nebula_app.core.galaxy_builds import (
    check_build_update,
    get_pinned_build,
    parse_galaxy_builds,
    set_pinned_build,
)
from nebula_app.core.gog_auth import GogTokens


class TestBuildsAndComet(unittest.TestCase):
    def test_parse_galaxy_builds_and_detect_update(self) -> None:
        raw = {
            "items": [
                {
                    "build_id": "100",
                    "product_id": "1207658929",
                    "os": "windows",
                    "branch": None,
                    "version_name": "1.0.0",
                    "date_published": "2020-01-01T00:00:00+0000",
                    "generation": 2,
                    "link": "https://cdn/old",
                },
                {
                    "build_id": "200",
                    "product_id": "1207658929",
                    "os": "windows",
                    "branch": None,
                    "version_name": "1.2.0",
                    "date_published": "2025-08-14T13:09:02+0000",
                    "generation": 2,
                    "link": "https://cdn/new",
                },
                {
                    "build_id": "201",
                    "product_id": "1207658929",
                    "os": "windows",
                    "branch": "Alternate Version",
                    "version_name": "1.0 SNEG",
                    "date_published": "2025-08-15T00:00:00+0000",
                    "generation": 2,
                    "link": "https://cdn/alt",
                },
            ]
        }
        builds = parse_galaxy_builds(raw, 1207658929)
        self.assertEqual(len(builds), 3)
        self.assertEqual(builds[0].build_id, "201")
        upd = check_build_update("1.0.0", builds)
        self.assertIsNotNone(upd)
        assert upd is not None
        self.assertEqual(upd.version_name, "1.2.0")
        self.assertIsNone(check_build_update("1.2.0", builds))

    def test_pin_and_unpin_build_persists(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            old_cfg = os.environ.get("XDG_CONFIG_HOME")
            os.environ["XDG_CONFIG_HOME"] = tmp
            try:
                builds = parse_galaxy_builds(
                    [{"build_id": "555", "version_name": "1.0.4", "date_published": "2024-05-01"}],
                    123,
                )
                self.assertIsNone(get_pinned_build("gog-123"))
                set_pinned_build("gog-123", builds[0])
                pinned = get_pinned_build("gog-123")
                self.assertIsNotNone(pinned)
                assert pinned is not None
                self.assertEqual(pinned["build_id"], "555")
                self.assertEqual(pinned["version_name"], "1.0.4")
                set_pinned_build("gog-123", None)
                self.assertIsNone(get_pinned_build("gog-123"))
            finally:
                if old_cfg is None:
                    os.environ.pop("XDG_CONFIG_HOME", None)
                else:
                    os.environ["XDG_CONFIG_HOME"] = old_cfg

    def test_comet_asset_name_matrix(self) -> None:
        self.assertEqual(comet_asset_name("linux", "x86_64"), "comet-x86_64-unknown-linux-gnu")
        self.assertEqual(comet_asset_name("linux", "aarch64"), "comet-aarch64-unknown-linux-gnu")
        self.assertEqual(comet_asset_name("macos", "arm64"), "comet-aarch64-apple-darwin")
        self.assertEqual(comet_asset_name("macos", "x86_64"), "comet-x86_64-apple-darwin")
        self.assertEqual(comet_asset_name("windows", "AMD64"), "comet-x86_64-pc-windows-msvc.exe")
        self.assertEqual(comet_asset_name("windows", "ARM64"), "comet-aarch64-pc-windows-msvc.exe")

    def test_build_comet_command_passes_tokens_and_flatpak_spawn(self) -> None:
        tok = GogTokens(
            access_token="ACC",
            refresh_token="REF",
            expires_at=9999999999.0,
            user_id="42",
            username="raz",
        )
        cmd = build_comet_command(Path("/tools/comet"), tok, use_flatpak_spawn=True)
        self.assertEqual(cmd[:2], ["flatpak-spawn", "--host"])
        self.assertIn("--token", cmd)
        self.assertIn("ACC", cmd)
        self.assertIn("--refresh_token", cmd)
        self.assertIn("REF", cmd)
        self.assertIn("--user-id", cmd)
        self.assertIn("42", cmd)

    def test_comet_default_migration_from_legacy_config(self) -> None:
        import json
        from nebula_app.core.config import config_path, load_config, save_config

        with tempfile.TemporaryDirectory() as tmp:
            old_cfg = os.environ.get("XDG_CONFIG_HOME")
            os.environ["XDG_CONFIG_HOME"] = tmp
            try:
                # Legacy config saved enable_comet=False without comet_user_configured
                p = config_path()
                p.write_text(json.dumps({"enable_comet": False}), encoding="utf-8")
                cfg = load_config()
                self.assertTrue(cfg["enable_comet"])
                self.assertTrue(cfg["comet_user_configured"])

                # Explicit user disable stays False
                cfg["enable_comet"] = False
                cfg["comet_user_configured"] = True
                save_config(cfg)
                self.assertFalse(load_config()["enable_comet"])
            finally:
                if old_cfg is None:
                    os.environ.pop("XDG_CONFIG_HOME", None)
                else:
                    os.environ["XDG_CONFIG_HOME"] = old_cfg

    def test_galaxy_dummy_service_prefix_install_and_sdk_detection(self) -> None:
        from unittest.mock import patch
        from nebula_app.core.comet import detect_galaxy_sdk, ensure_galaxy_dummy_service_in_prefix

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fake_exe = root / "GalaxyCommunication.exe"
            fake_exe.write_bytes(b"MZ_FAKE_DUMMY")

            pfx = root / "pfx"
            (pfx / "drive_c").mkdir(parents=True)
            sys_reg = pfx / "system.reg"
            sys_reg.write_text("WINE REGISTRY Version 2\n", encoding="utf-8")

            with patch("nebula_app.core.comet.dummy_service_exe_path", return_value=fake_exe):
                self.assertTrue(ensure_galaxy_dummy_service_in_prefix(pfx))
                installed = pfx / "drive_c" / "ProgramData" / "GOG.com" / "Galaxy" / "redists" / "GalaxyCommunication.exe"
                self.assertTrue(installed.is_file())
                reg_text = sys_reg.read_text(encoding="utf-8")
                self.assertEqual(reg_text.count("Services\\\\GalaxyCommunication"), 1)
                # Idempotent on second launch
                self.assertTrue(ensure_galaxy_dummy_service_in_prefix(pfx))
                self.assertEqual(sys_reg.read_text(encoding="utf-8").count("Services\\\\GalaxyCommunication"), 1)

            game_dir = root / "game"
            game_dir.mkdir()
            self.assertFalse(detect_galaxy_sdk(game_dir))
            (game_dir / "Galaxy64.dll").write_bytes(b"dll")
            self.assertTrue(detect_galaxy_sdk(game_dir))


if __name__ == "__main__":
    unittest.main()
