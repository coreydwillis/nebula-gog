"""Unit tests for Wine/Proton runner helpers and Flatpak host-spawn wrapping."""
from __future__ import annotations

import unittest
from pathlib import Path

from nebula_app.core.runner import wrap_host_command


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
        self.assertIn("--directory=/games/Test", wrapped)
        self.assertIn("--env=WINEPREFIX=/games/Test/prefix", wrapped)
        self.assertEqual(wrapped[-3:], cmd)


if __name__ == "__main__":
    unittest.main()
