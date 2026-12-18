"""Security regression tests: Tar Slip, Zip Slip, HTTPS enforcement, and PowerShell escaping."""
from __future__ import annotations

import io
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path

from nebula_app.core.runner import _extract_tar_writable
from nebula_app.core.selfupdate import (
    ReleaseUpdate,
    _build_windows_updater_script,
    _safe_extract_zip,
    apply_self_update,
)


class TestSecurity(unittest.TestCase):
    def test_tar_slip_path_traversal_is_blocked(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            archive = tmp_path / "evil.tar.gz"
            with tarfile.open(archive, "w:gz") as tf:
                payload = b"pwned"
                info = tarfile.TarInfo("../escaped.txt")
                info.size = len(payload)
                tf.addfile(info, io.BytesIO(payload))
            with self.assertRaises(RuntimeError):
                _extract_tar_writable(archive, tmp_path / "dest")
            self.assertFalse((tmp_path / "escaped.txt").exists())

    def test_zip_slip_path_traversal_is_blocked(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            zpath = tmp_path / "evil.zip"
            with zipfile.ZipFile(zpath, "w") as zf:
                zf.writestr("../escaped.txt", "pwned")
            with zipfile.ZipFile(zpath, "r") as zf:
                with self.assertRaises(RuntimeError):
                    _safe_extract_zip(zf, tmp_path / "dest")
            self.assertFalse((tmp_path / "escaped.txt").exists())

    def test_self_update_rejects_non_https_url(self) -> None:
        upd = ReleaseUpdate(
            tag="v9.9.9",
            title="Evil",
            notes="",
            html_url="https://github.com/coreydwillis/nebula-gog/releases",
            asset_name="Nebula_9.9.9_Linux.flatpak",
            asset_url="http://example.invalid/evil.flatpak",
        )
        with self.assertRaises(RuntimeError):
            apply_self_update(upd)

    def test_windows_updater_script_escapes_single_quotes(self) -> None:
        script = _build_windows_updater_script(
            Path("C:/Users/O'Brien/Downloads/Update"),
            Path("C:/Users/O'Brien/Apps/Nebula"),
        )
        self.assertIn("O''Brien", script)
        self.assertIn("-LiteralPath", script)


if __name__ == "__main__":
    unittest.main()
