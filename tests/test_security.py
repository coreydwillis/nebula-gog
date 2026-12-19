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

    def test_dosbox_extractors_block_zip_slip_and_tar_symlink_escape(self) -> None:
        from nebula_app.core.dosbox import _safe_extract_tar as dosbox_tar
        from nebula_app.core.dosbox import _safe_extract_zip as dosbox_zip

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            zpath = tmp_path / "dosbox_evil.zip"
            with zipfile.ZipFile(zpath, "w") as zf:
                zf.writestr("../escape.txt", "nope")
            with zipfile.ZipFile(zpath, "r") as zf:
                with self.assertRaises(RuntimeError):
                    dosbox_zip(zf, tmp_path / "out")

            tpath = tmp_path / "dosbox_sym.tar"
            with tarfile.open(tpath, "w") as tf:
                sym = tarfile.TarInfo("evil_link")
                sym.type = tarfile.SYMTYPE
                sym.linkname = "/etc/passwd"
                tf.addfile(sym)
            with tarfile.open(tpath, "r") as tf:
                with self.assertRaises(RuntimeError):
                    dosbox_tar(tf, tmp_path / "out")

    def test_metal_compat_download_rejects_non_https(self) -> None:
        from nebula_app.core.metal_compat import _download_file

        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(RuntimeError):
                _download_file("http://example.invalid/dxvk.tar.gz", Path(tmp) / "a.tar.gz")
            with self.assertRaises(RuntimeError):
                _download_file("file:///etc/passwd", Path(tmp) / "b")

    def test_cloud_saves_safe_subpath_blocks_traversal(self) -> None:
        from nebula_app.core.cloud_saves import _safe_subpath

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "saves"
            root.mkdir()
            self.assertIsNotNone(_safe_subpath(root, "slot1/save.dat"))
            self.assertIsNone(_safe_subpath(root, "../../.bashrc"))
            self.assertIsNone(_safe_subpath(root, "/etc/passwd"))
            self.assertIsNone(_safe_subpath(root, "a\\..\\b"))
            self.assertIsNone(_safe_subpath(root, "save\x00.dat"))

    def test_steam_shortcut_vdf_arg_sanitization(self) -> None:
        from nebula_app.core.steam_shortcuts import _sanitize_vdf_arg

        cleaned = _sanitize_vdf_arg('Game "Name"\n--evil\x00')
        self.assertNotIn('"', cleaned)
        self.assertNotIn("\n", cleaned)
        self.assertNotIn("\x00", cleaned)

    def test_flatpak_sandbox_icons_and_appstream_completeness(self) -> None:
        repo_root = Path(__file__).resolve().parent.parent
        flatpak_sh = (repo_root / "packaging" / "flatpak.sh").read_text(encoding="utf-8")
        metainfo = (repo_root / "packaging" / "io.github.coreydwillis.Nebula.metainfo.xml").read_text(encoding="utf-8")
        window_py = (repo_root / "nebula_app" / "ui" / "window.py").read_text(encoding="utf-8")
        icon_png = repo_root / "packaging" / "nebula-256.png"

        self.assertTrue(icon_png.is_file(), "256x256 PNG icon must exist for Flatpak/AppStream")
        self.assertTrue(icon_png.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))

        # Wayland-native and least-privilege device access
        self.assertIn("--socket=wayland", flatpak_sh)
        self.assertIn("--socket=fallback-x11", flatpak_sh)
        self.assertIn("--device=dri", flatpak_sh)
        self.assertNotIn("--socket=x11", flatpak_sh)
        self.assertNotIn("--device=all", flatpak_sh)

        # Offline AppStream catalog + cached icons for Bazaar / GNOME Software
        self.assertIn("hicolor/256x256/apps/$id.png", flatpak_sh)
        self.assertIn("share/app-info/icons/flatpak/256x256", flatpak_sh)
        self.assertIn("share/app-info/xmls/$id.xml.gz", flatpak_sh)
        self.assertIn('<icon type="cached" width="256" height="256">', flatpak_sh)

        # Complete AppStream metadata & source code links
        self.assertIn('<url type="homepage">https://github.com/coreydwillis/nebula-gog</url>', metainfo)
        self.assertIn('<url type="bugtracker">https://github.com/coreydwillis/nebula-gog/issues</url>', metainfo)
        self.assertIn('<url type="vcs-browser">https://github.com/coreydwillis/nebula-gog</url>', metainfo)
        self.assertIn("<content_rating", metainfo)
        self.assertIn("<developer", metainfo)

        # About dialog uses Nebula's real app icon and links to source + issues
        self.assertIn('application_icon="io.github.coreydwillis.Nebula"', window_py)
        self.assertIn('website="https://github.com/coreydwillis/nebula-gog"', window_py)
        self.assertIn('issue_url="https://github.com/coreydwillis/nebula-gog/issues"', window_py)


if __name__ == "__main__":
    unittest.main()
