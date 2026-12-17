"""Unit tests for GOG Linux .sh inspector, EULA extraction, and split-file reassembly."""
from __future__ import annotations

import io
import stat
import os
import tempfile
import unittest
import zipfile
from pathlib import Path

from nebula_app.core.sh_installer import inspect_sh_installer, install_sh_game


def _make_fake_gog_sh(path: Path, with_splits: bool = False) -> None:
    """Writes a synthetic Makeself preamble + appended ZIP matching GOG's layout."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("data/noarch/gameinfo", "Test Adventure\n1.2.3\n9999\nen-US\n123456\n")
        zf.writestr(
            "data/noarch/docs/End User License Agreement.txt",
            "End User License Agreement\nLine 2 of EULA.",
        )
        zf.writestr("data/noarch/support/icon.png", b"\x89PNG\r\n\x1a\nFAKE")
        start_info = zipfile.ZipInfo("data/noarch/start.sh")
        start_info.external_attr = (stat.S_IFREG | 0o755) << 16
        zf.writestr(start_info, "#!/bin/sh\necho hi\n")

        if with_splits:
            zf.writestr("data/noarch/support/split_files", "game/big.pak\n")
            zf.writestr("data/noarch/game/big.pak.split00", b"HELLO_")
            zf.writestr("data/noarch/game/big.pak.split01", b"WORLD!")
            zf.writestr(
                "data/noarch/support/postinst.sh",
                '#!/bin/bash\nSplitFilesList="../support/split_files"\nyad/yad.sh\ncat "../${SplitFile}".split*\n',
            )
        else:
            zf.writestr("data/noarch/game/data.bin", b"GAME_BYTES_12345")

    # Prepend a Makeself shell header just like real GOG .sh installers
    header = b"#!/bin/sh\n# Makeself stub\nexit 0\n"
    path.write_bytes(header + buf.getvalue())


class TestShInstaller(unittest.TestCase):
    def test_inspect_reads_metadata_and_eula(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sh = Path(tmp) / "gog_test_1.0.sh"
            _make_fake_gog_sh(sh, with_splits=False)

            info = inspect_sh_installer(sh)
            self.assertEqual(info.title, "Test Adventure")
            self.assertEqual(info.version, "1.2.3")
            self.assertEqual(info.gog_id, "123456")
            self.assertIn("Line 2 of EULA.", info.eula_text)
            self.assertEqual(info.icon_bytes, b"\x89PNG\r\n\x1a\nFAKE")
            self.assertFalse(info.has_split_files)
            self.assertGreater(info.total_bytes, 0)

    def test_install_extracts_and_reassembles_split_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sh = Path(tmp) / "gog_big_game.sh"
            dest = Path(tmp) / "installed"
            _make_fake_gog_sh(sh, with_splits=True)

            progress_values: list[float] = []
            info = install_sh_game(
                sh,
                dest,
                on_progress=lambda f, _m: progress_values.append(f),
            )

            self.assertEqual(info.title, "Test Adventure")
            self.assertTrue((dest / "start.sh").is_file())
            if os.name != "nt":
                self.assertTrue(bool((dest / "start.sh").stat().st_mode & 0o111))
            # Split parts should be reassembled and removed
            self.assertEqual((dest / "game" / "big.pak").read_bytes(), b"HELLO_WORLD!")
            self.assertFalse((dest / "game" / "big.pak.split00").exists())
            self.assertFalse((dest / "game" / "big.pak.split01").exists())
            self.assertIn(1.0, progress_values)


if __name__ == "__main__":
    unittest.main()
