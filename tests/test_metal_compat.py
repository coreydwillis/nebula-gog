import plistlib
import struct
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from nebula_app.core import achievements, cloud_saves, dosbox, galaxy_social, library, metal_compat


class MetalCompatTests(unittest.TestCase):
    def test_prepare_metal_compat_prefix_injects_dxvk_and_dxmt(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dxvk = root / "dxvk"
            dxmt = root / "dxmt"
            prefix = root / "prefix"
            (dxvk / "x32").mkdir(parents=True)
            (dxvk / "x64").mkdir(parents=True)
            (dxmt / "x32").mkdir(parents=True)
            (dxmt / "x64").mkdir(parents=True)
            (dxvk / "x32/d3d9.dll").write_bytes(b"dxvk9-32")
            (dxvk / "x64/d3d9.dll").write_bytes(b"dxvk9-64")
            (dxmt / "x32/d3d11.dll").write_bytes(b"dxmt11-32")
            (dxmt / "x64/d3d11.dll").write_bytes(b"dxmt11-64")
            (dxmt / "x64/dxgi.dll").write_bytes(b"dxmtgi-64")

            with (
                mock.patch.object(metal_compat, "dxvk_dir", return_value=dxvk),
                mock.patch.object(metal_compat, "dxmt_dir", return_value=dxmt),
                mock.patch.object(metal_compat, "find_moltenvk_icd", return_value="/opt/homebrew/share/vulkan/icd.d/MoltenVK_icd.json"),
            ):
                env = metal_compat.prepare_metal_compat_prefix(prefix, enabled=True, metal_hud=True)

            self.assertEqual((prefix / "drive_c/windows/syswow64/d3d9.dll").read_bytes(), b"dxvk9-32")
            self.assertEqual((prefix / "drive_c/windows/system32/d3d9.dll").read_bytes(), b"dxvk9-64")
            self.assertEqual((prefix / "drive_c/windows/system32/d3d11.dll").read_bytes(), b"dxmt11-64")
            self.assertEqual((prefix / "drive_c/windows/system32/dxgi.dll").read_bytes(), b"dxmtgi-64")
            self.assertEqual(env.get("MTL_HUD_ENABLED"), "1")
            self.assertEqual(env.get("DXVK_ASYNC"), "1")
            self.assertIn("d3d9", env.get("WINEDLLOVERRIDES", ""))
            self.assertIn("d3d11", env.get("WINEDLLOVERRIDES", ""))
            self.assertIn("MoltenVK_icd.json", env.get("VK_ICD_FILENAMES", ""))

    def test_metal_compat_status_shape(self) -> None:
        status = metal_compat.metal_compat_status()
        for key in (
            "supported",
            "wine_installed",
            "wine_runners",
            "dxvk_installed",
            "dxmt_installed",
            "moltenvk_installed",
            "metal_compat_enabled",
            "metal_hud_enabled",
        ):
            self.assertIn(key, status)

    def test_detect_macos_app_arch_flags_32bit_and_intel64(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            def make_app(name: str, header: bytes) -> Path:
                app = root / f"{name}.app"
                macos = app / "Contents/MacOS"
                macos.mkdir(parents=True)
                with (app / "Contents/Info.plist").open("wb") as fh:
                    plistlib.dump({"CFBundleExecutable": name}, fh)
                (macos / name).write_bytes(header + b"\x00" * 32)
                return app

            app32 = make_app("OldGame", struct.pack("<II", 0xFEEDFACE, 0x00000007))
            arch32, warn32 = library.detect_macos_app_arch(app32)
            self.assertEqual(arch32, "32bit")
            self.assertIn("32-bit", warn32)

            app_intel = make_app("IntelGame", struct.pack("<II", 0xFEEDFACF, 0x01000007))
            arch_intel, warn_intel = library.detect_macos_app_arch(app_intel)
            self.assertEqual(arch_intel, "intel64")
            self.assertIn("macOS 28", warn_intel)

            fat_hdr = struct.pack(">II", 0xCAFEBABE, 2) + struct.pack(">IIIII", 0x01000007, 3, 0, 0, 0) + struct.pack(">IIIII", 0x0100000C, 0, 0, 0, 0)
            app_uni = make_app("UniversalGame", fat_hdr)
            arch_uni, warn_uni = library.detect_macos_app_arch(app_uni)
            self.assertEqual(arch_uni, "universal")
            self.assertEqual(warn_uni, "")

    def test_detect_dosbox_game_and_launch_cmd(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            game_dir = root / "Doom"
            (game_dir / "DOSBOX").mkdir(parents=True)
            conf = game_dir / "dosbox_doom.conf"
            conf.write_text("[dosbox]\n", encoding="utf-8")
            fake_bin = root / "dosbox"
            fake_bin.write_text("#!/bin/sh\n", encoding="utf-8")

            info = dosbox.detect_dosbox_game(game_dir)
            self.assertTrue(info["is_dosbox"])
            self.assertEqual(info["conf_files"], [str(conf)])

            with mock.patch.object(dosbox, "find_dosbox_staging_binary", return_value=str(fake_bin)):
                res = dosbox.build_dosbox_launch_cmd(game_dir, ["-fullscreen"])
            self.assertIsNotNone(res)
            cmd, cwd = res  # type: ignore[misc]
            self.assertEqual(cmd, [str(fake_bin), "-conf", str(conf), "-fullscreen"])
            self.assertEqual(cwd, game_dir)

    def test_pretty_title_strips_gog_version_arch_build_suffixes(self) -> None:
        p = Path("/tmp/setup_9_years_of_shadows_v1.0.41_(64bit)_(82340).exe")
        self.assertEqual(library._pretty_title(p), "9 Years Of Shadows")

    def test_pretty_title_handles_long_numeric_sequences_without_backtracking(self) -> None:
        # A non-suffix at the end used to force exponential regex backtracking.
        name = "setup_game" + "_0" * 5000 + "_bonus"
        self.assertEqual(library._pretty_title(Path(name + ".exe")),
                         name.removeprefix("setup_").replace("_", " ").title())
        self.assertEqual(library._pretty_title(Path("setup_game_v1.2_0_(64bit)_(123)_gog.exe")), "Game")

    def test_cloud_quota_and_conflicts_and_social_helpers(self) -> None:
        sess = cloud_saves.CloudSession(
            product_id=123,
            client_id="cid",
            user_id="uid",
            token="tok",
            locations=[],
        )
        with mock.patch.object(
            cloud_saves,
            "_http_bytes",
            return_value=(200, {"x-container-bytes-used": "2048", "x-container-meta-quota-bytes": "1048576", "x-container-object-count": "2"}, b"[]"),
        ):
            q = cloud_saves.fetch_cloud_quota(sess)
            self.assertEqual(q["used_bytes"], 2048)
            self.assertEqual(q["quota_bytes"], 1048576)
            self.assertEqual(q["file_count"], 2)

        tok = mock.Mock(user_id="111", access_token="t")
        with mock.patch.object(galaxy_social, "_http_json", return_value={}):
            ok_b, _ = galaxy_social.block_user("222", tokens=tok)
            ok_u, _ = galaxy_social.unblock_user("222", tokens=tok)
            self.assertTrue(ok_b)
            self.assertTrue(ok_u)

        with mock.patch.object(galaxy_social, "send_chat_message", return_value=(True, "Message sent.")) as m_chat:
            ok_inv, _ = galaxy_social.send_game_invitation("222", 1207658691, "lobby-42", tokens=tok)
            self.assertTrue(ok_inv)
            self.assertIn("lobby-42", m_chat.call_args[0][1])

        with (
            mock.patch.object(achievements, "mint_game_client_token", return_value=("cid", "gtok", "111")),
            mock.patch.object(achievements, "_http_bytes", return_value=(204, {}, b"")),
        ):
            ok_clr, _ = achievements.clear_game_achievement(1207658691, "ach_first_step", tokens=tok)
            self.assertTrue(ok_clr)

    def test_macos_wine_discovery_skips_broken_sikarugir_and_finds_wine_staging(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # Wrapper-only Sikarugir bundle missing libinotify.0.dylib
            broken = root / "WS12WineSikarugir11.0_1" / "wswine.bundle" / "bin"
            broken.mkdir(parents=True)
            (broken / "wine").write_bytes(b"bin")
            # Self-contained Gcenx Wine Staging.app bundle
            good = root / "wine-staging-11.23-macos-x64" / "Wine Staging.app" / "Contents" / "Resources" / "wine" / "bin"
            good.mkdir(parents=True)
            (good / "wine").write_bytes(b"bin")

            found = metal_compat._find_wine_in_bundle_dir(root)
            names = [n for n, _ in found]
            self.assertIn("wine-staging-11.23-macos-x64", names)
            self.assertNotIn("WS12WineSikarugir11.0_1", names)


if __name__ == "__main__":
    unittest.main()
