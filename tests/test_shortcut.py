"""Unit tests for freedesktop .desktop shortcut creation and escaping."""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from nebula_app.core.shortcut import create_shortcut, escape_exec_arg, remove_shortcut


class TestShortcut(unittest.TestCase):
    def test_escape_exec_arg_quotes_spaces_and_percents(self) -> None:
        escaped = escape_exec_arg('/home/user/Games/Psychonauts 2/100% start.sh')
        self.assertEqual(escaped, '"/home/user/Games/Psychonauts 2/100%% start.sh"')

    def test_create_and_remove_shortcut(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            old_xdg = os.environ.get("XDG_DATA_HOME")
            os.environ["XDG_DATA_HOME"] = tmp
            try:
                game_dir = Path(tmp) / "My Game"
                game_dir.mkdir()
                (game_dir / "start.sh").write_text("#!/bin/sh\n", encoding="utf-8")

                desktop = create_shortcut("test-game", "My Game", game_dir)
                self.assertTrue(desktop.is_file())
                content = desktop.read_text(encoding="utf-8")
                self.assertIn("Name=My Game", content)
                self.assertIn("Categories=Game;", content)

                remove_shortcut("test-game")
                self.assertFalse(desktop.exists())
            finally:
                if old_xdg is None:
                    os.environ.pop("XDG_DATA_HOME", None)
                else:
                    os.environ["XDG_DATA_HOME"] = old_xdg


if __name__ == "__main__":
    unittest.main()
