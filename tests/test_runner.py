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


if __name__ == "__main__":
    unittest.main()
