"""Unit tests for per-game user metadata (ratings, notes, covers, env vars) and Verify & Repair."""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from nebula_app.core.sh_installer import install_sh_game
from nebula_app.core.user_data import (
    UserGameMeta,
    format_stars,
    get_user_meta,
    parse_env_vars,
    save_user_meta,
)
from nebula_app.core.verify import verify_and_repair
from tests.test_sh_installer import _make_fake_gog_sh


class TestUserDataAndVerify(unittest.TestCase):
    def test_user_meta_round_trip_and_helpers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            old_data = os.environ.get("XDG_DATA_HOME")
            os.environ["XDG_DATA_HOME"] = tmp
            try:
                save_user_meta(
                    "gog-42",
                    UserGameMeta(
                        rating=5,
                        notes="Awesome game",
                        hidden=True,
                        launch_args="-windowed",
                        env_vars="MANGOHUD=1 GAMEMODERUN=1",
                    ),
                )
                loaded = get_user_meta("gog-42")
                self.assertEqual(loaded.rating, 5)
                self.assertEqual(loaded.notes, "Awesome game")
                self.assertTrue(loaded.hidden)
                self.assertEqual(format_stars(loaded.rating), "★★★★★")
                self.assertEqual(
                    parse_env_vars(loaded.env_vars),
                    {"MANGOHUD": "1", "GAMEMODERUN": "1"},
                )
            finally:
                if old_data is None:
                    os.environ.pop("XDG_DATA_HOME", None)
                else:
                    os.environ["XDG_DATA_HOME"] = old_data

    def test_verify_and_repair_fixes_missing_file_and_permissions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sh = Path(tmp) / "gog_test.sh"
            dest = Path(tmp) / "installed"
            _make_fake_gog_sh(sh, with_splits=False)
            install_sh_game(sh, dest)

            # Break permissions and delete a game file
            (dest / "start.sh").chmod(0o644)
            (dest / "game" / "data.bin").unlink()

            rep = verify_and_repair(dest, runner_kind="native", installer_sh=sh)
            self.assertTrue(rep.ok)
            self.assertEqual(rep.fixed_permissions, 1)
            self.assertEqual(rep.repaired_files, 1)
            self.assertTrue((dest / "game" / "data.bin").is_file())
            if os.name != "nt":
                self.assertTrue(bool((dest / "start.sh").stat().st_mode & 0o111))


if __name__ == "__main__":
    unittest.main()
