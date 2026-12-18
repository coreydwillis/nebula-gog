"""Unit tests for Wine/Proton runner helpers and Flatpak host-spawn wrapping."""
from __future__ import annotations

import io
import os
import tarfile
import tempfile
import unittest
from pathlib import Path

from nebula_app.core.runner import (
    _chmod_rmtree,
    _extract_tar_writable,
    wrap_host_command,
)


class TestRunner(unittest.TestCase):
    def test_wrap_host_command_passthrough_outside_flatpak(self) -> None:
        cmd = ["/games/Psychonauts/start.sh"]
        self.assertEqual(
            wrap_host_command(cmd, cwd=Path("/games/Psychonauts"), use_flatpak_spawn=False),
            cmd,
        )

    def test_wrap_host_command_uses_flatpak_spawn_inside_flatpak(self) -> None:
        cmd = ["/opt/proton/proton", "run", "/games/Test/game.exe"]
        wrapped = wrap_host_command(
            cmd,
            cwd=Path("/games/Test"),
            env_overrides={"WINEPREFIX": "/games/Test/prefix"},
            use_flatpak_spawn=True,
        )
        self.assertEqual(wrapped[0:2], ["flatpak-spawn", "--host"])
        self.assertIn(f"--directory={Path('/games/Test')}", wrapped)
        self.assertIn("--env=WINEPREFIX=/games/Test/prefix", wrapped)
        self.assertEqual(wrapped[-3:], cmd)

    def test_extract_tar_writable_handles_readonly_dirs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            archive = tmp_path / "GE-Proton-test.tar.gz"
            with tarfile.open(archive, "w:gz") as tf:
                d_root = tarfile.TarInfo("GE-Proton-test")
                d_root.type = tarfile.DIRTYPE
                d_root.mode = 0o555
                tf.addfile(d_root)

                d_sub = tarfile.TarInfo("GE-Proton-test/files")
                d_sub.type = tarfile.DIRTYPE
                d_sub.mode = 0o555
                tf.addfile(d_sub)

                payload = b"#!/bin/sh\necho proton\n"
                f_info = tarfile.TarInfo("GE-Proton-test/files/proton")
                f_info.size = len(payload)
                f_info.mode = 0o444
                tf.addfile(f_info, io.BytesIO(payload))

            dest = tmp_path / "extracted"
            root = _extract_tar_writable(archive, dest)
            self.assertEqual(root.name, "GE-Proton-test")
            proton_file = root / "files" / "proton"
            self.assertTrue(proton_file.is_file())
            self.assertEqual(proton_file.read_bytes(), payload)

            # Verify _chmod_rmtree cleans up even if a directory is made read-only
            os.chmod(root / "files", 0o555)
            _chmod_rmtree(root)
            self.assertFalse(root.exists())

    def test_discover_windows_game_exe_prefers_goggame_info_and_prefix_fallback(self) -> None:
        import json
        from nebula_app.core.runner import discover_windows_game_exe

        with tempfile.TemporaryDirectory() as tmp:
            game_dir = Path(tmp) / "ArmedAndDangerous"
            game_dir.mkdir()
            (game_dir / "unins000.exe").write_bytes(b"mz")
            (game_dir / "Config.exe").write_bytes(b"mz")
            (game_dir / "Armed.exe").write_bytes(b"mz")
            (game_dir / "goggame-1234.info").write_text(
                json.dumps({"playTasks": [{"path": "Armed.exe", "isPrimary": True}]}),
                encoding="utf-8",
            )
            exe, eff_dir = discover_windows_game_exe(game_dir)
            self.assertEqual(exe, (game_dir / "Armed.exe").resolve())
            self.assertEqual(eff_dir, game_dir)

            # Fallback when Inno Setup installed inside prefix/drive_c/GOG Games/<Game>
            pref_root = Path(tmp) / "PrefixInstall"
            inner = pref_root / "prefix" / "drive_c" / "GOG Games" / "CoolGame"
            inner.mkdir(parents=True)
            (inner / "CoolGame.exe").write_bytes(b"mz")
            exe2, eff2 = discover_windows_game_exe(pref_root)
            self.assertEqual(exe2, inner / "CoolGame.exe")
            self.assertEqual(eff2, inner)

            # Fallback when Proton Inno Setup installed inside proton-prefix/pfx/drive_c/GOG Games/<Game>
            proton_root = Path(tmp) / "ProtonInstall"
            p_inner = proton_root / "proton-prefix" / "pfx" / "drive_c" / "GOG Games" / "ProtonGame"
            p_inner.mkdir(parents=True)
            (p_inner / "ProtonGame.exe").write_bytes(b"mz")
            exe3, eff3 = discover_windows_game_exe(proton_root)
            self.assertEqual(exe3, p_inner / "ProtonGame.exe")
            self.assertEqual(eff3, p_inner)

    def test_run_windows_installer_uses_backslash_dir_and_installer_cwd(self) -> None:
        from unittest.mock import MagicMock, patch
        from nebula_app.core.runner import RunnerInfo, run_windows_installer

        with tempfile.TemporaryDirectory() as tmp:
            dl_dir = Path(tmp) / "Offline Installers"
            dl_dir.mkdir()
            setup_exe = dl_dir / "setup_game.exe"
            setup_exe.write_bytes(b"mz")
            dest_dir = Path(tmp) / "Games" / "GOG" / "TestGame"
            runner = RunnerInfo(kind="wine", name="Kegworks Wine", bin_path="/opt/wine/bin/wine")

            fake_proc = MagicMock()
            fake_proc.stdout = iter(["Installing...\n"])
            fake_proc.wait.return_value = 0

            with patch("nebula_app.core.runner.subprocess.run"), \
                 patch("nebula_app.core.runner.subprocess.Popen", return_value=fake_proc) as mock_popen:
                run_windows_installer(runner, setup_exe, dest_dir, silent=True)

            cmd_arg = mock_popen.call_args.args[0]
            self.assertEqual(mock_popen.call_args.kwargs["cwd"], str(dl_dir.resolve()))
            dir_flag = next(a for a in cmd_arg if a.startswith("/DIR="))
            if os.name == "nt":
                self.assertTrue(dir_flag.startswith("/DIR="))
            else:
                self.assertTrue(dir_flag.startswith("/DIR=Z:\\"))
            self.assertNotIn("/", dir_flag[len("/DIR="):])
            self.assertIn("/VERYSILENT", cmd_arg)
            self.assertIn("/SUPPRESSMSGBOXES", cmd_arg)
            self.assertIn("/NORESTART", cmd_arg)
            self.assertIn("/SP-", cmd_arg)

    def test_cli_bridge_install_windows_game_registers_installed_entry(self) -> None:
        import io as _io
        import json
        from contextlib import redirect_stdout
        from unittest.mock import patch
        from nebula_app.core.cli_bridge import main as bridge_main
        from nebula_app.core.config import load_installed_games
        from nebula_app.core.runner import RunnerInfo

        with tempfile.TemporaryDirectory() as tmp:
            old_cfg = os.environ.get("XDG_CONFIG_HOME")
            old_data = os.environ.get("XDG_DATA_HOME")
            os.environ["XDG_CONFIG_HOME"] = tmp
            os.environ["XDG_DATA_HOME"] = tmp
            try:
                setup_exe = Path(tmp) / "setup_demo.exe"
                setup_exe.write_bytes(b"mz")
                dest_dir = Path(tmp) / "Games" / "Demo"

                def _fake_install(_runner, _exe, target):
                    target.mkdir(parents=True, exist_ok=True)
                    (target / "DemoGame.exe").write_bytes(b"mz")

                fake_runner = RunnerInfo(kind="wine", name="Kegworks Wine", bin_path="/opt/wine/bin/wine")
                buf = _io.StringIO()
                with patch("nebula_app.core.cli_bridge.pick_default_runner", return_value=fake_runner), \
                     patch("nebula_app.core.cli_bridge.run_windows_installer", side_effect=_fake_install):
                    with redirect_stdout(buf):
                        rc = bridge_main([
                            "install-windows-game",
                            str(setup_exe),
                            str(dest_dir),
                            "--game-key", "gog-777",
                            "--product-id", "777",
                            "--title", "Demo Game",
                        ])
                self.assertEqual(rc, 0)
                payload = json.loads(buf.getvalue())
                self.assertTrue(payload["ok"])
                self.assertTrue(payload["data"]["installed"])
                self.assertEqual(payload["data"]["exe_relpath"], "DemoGame.exe")
                reg = load_installed_games()
                self.assertIn("gog-777", reg)
                self.assertEqual(reg["gog-777"]["runner_kind"], "wine")
                self.assertEqual(reg["gog-777"]["exe_relpath"], "DemoGame.exe")
            finally:
                for k, v in (("XDG_CONFIG_HOME", old_cfg), ("XDG_DATA_HOME", old_data)):
                    if v is None:
                        os.environ.pop(k, None)
                    else:
                        os.environ[k] = v


if __name__ == "__main__":
    unittest.main()
