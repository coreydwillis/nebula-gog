"""Update packages must be verified before any installer or replacement runs."""
from __future__ import annotations

from dataclasses import replace
import hashlib
import io
from pathlib import Path
import os
import tempfile
import threading
import unittest
from unittest.mock import patch

from nebula_app.core import selfupdate
from scripts.release_checksums import write_checksums


class UpdateIntegrityTests(unittest.TestCase):
    def setUp(self):
        self.payload = b"a fixture package, never an executable"
        self.update = selfupdate.ReleaseUpdate(
            "v9.9.9", "Test", "", "https://github.com/coreydwillis/nebula-gog/releases",
            asset_name="Nebula_9.9.9_Windows_Setup.exe", asset_url="https://example.com/update",
            asset_sha256=hashlib.sha256(self.payload).hexdigest(), asset_size=len(self.payload),
        )

    def response(self, payload, length=None):
        response = io.BytesIO(payload)
        response.headers = {} if length is None else {"Content-Length": str(length)}
        return response

    def test_metadata_required_before_staging_or_network(self):
        for changes in ({"asset_sha256": ""}, {"asset_sha256": "z" * 64},
                        {"asset_size": 0}, {"asset_size": True},
                        {"asset_name": "../outside.exe"}, {"asset_name": "C:\\outside.exe"},
                        {"asset_name": "/outside.exe"}, {"asset_url": "http://example.com/a"}):
            with self.subTest(changes=changes), patch.object(selfupdate, "nebula_downloads_dir") as stage, \
                    patch.object(selfupdate, "open_https") as network:
                update = replace(self.update, **changes)
                self.assertFalse(selfupdate.can_self_install(update))
                with self.assertRaises(RuntimeError):
                    selfupdate.apply_self_update(update)
                stage.assert_not_called()
                network.assert_not_called()

    def test_corrupt_truncated_oversized_and_header_mismatch_never_install(self):
        cases = [(b"x" * len(self.payload), None), (self.payload[:-1], None),
                 (self.payload + b"x", None), (self.payload, len(self.payload) + 1)]
        for payload, length in cases:
            with self.subTest(payload=payload, length=length), tempfile.TemporaryDirectory() as tmp, \
                    patch.object(selfupdate, "nebula_downloads_dir", return_value=Path(tmp)), \
                    patch.object(selfupdate, "open_https", return_value=self.response(payload, length)), \
                    patch.object(selfupdate.subprocess, "Popen") as spawn, \
                    patch.object(selfupdate.subprocess, "run") as run, \
                    patch.object(selfupdate.os, "replace") as move, \
                    patch.object(selfupdate, "record_installed_tag") as record:
                with self.assertRaises(RuntimeError):
                    selfupdate.apply_self_update(self.update)
                spawn.assert_not_called()
                run.assert_not_called()
                move.assert_not_called()
                record.assert_not_called()
                self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_verified_package_reaches_mock_installer_on_each_platform(self):
        for os_name, suffix in (("windows", ".exe"), ("macos", ".dmg"), ("linux", ".flatpak")):
            with self.subTest(os=os_name), tempfile.TemporaryDirectory() as tmp, \
                    patch.object(selfupdate, "nebula_downloads_dir", return_value=Path(tmp)), \
                    patch.object(selfupdate, "open_https", return_value=self.response(self.payload)), \
                    patch.object(selfupdate, "current_os", return_value=os_name), \
                    patch.object(selfupdate, "in_flatpak", return_value=os_name == "linux"), \
                    patch.object(selfupdate, "wrap_host_command", side_effect=lambda cmd: cmd), \
                    patch.object(selfupdate.subprocess, "Popen", side_effect=RuntimeError("mock installer reached")), \
                    patch.object(selfupdate.subprocess, "run", side_effect=RuntimeError("mock installer reached")), \
                    patch.object(selfupdate, "record_installed_tag") as record:
                with self.assertRaisesRegex(RuntimeError, "mock installer reached"):
                    selfupdate.apply_self_update(replace(self.update, asset_name="Nebula" + suffix))
                record.assert_not_called()

    def test_cancelled_verified_download_never_installs(self):
        cancelled = threading.Event()
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(selfupdate, "nebula_downloads_dir", return_value=Path(tmp)), \
                patch.object(selfupdate, "open_https", return_value=self.response(self.payload)), \
                patch.object(selfupdate.subprocess, "Popen") as spawn:
            with self.assertRaisesRegex(RuntimeError, "cancelled"):
                selfupdate.apply_self_update(self.update, lambda *_: cancelled.set(), cancelled)
            spawn.assert_not_called()

    def test_verified_appimage_replaces_only_after_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "Nebula.AppImage"
            target.write_bytes(b"old fixture")
            with patch.dict(os.environ, {"APPIMAGE": str(target)}), \
                    patch.object(selfupdate, "nebula_downloads_dir", return_value=Path(tmp) / "stage"), \
                    patch.object(selfupdate, "open_https", return_value=self.response(self.payload)), \
                    patch.object(selfupdate, "in_flatpak", return_value=False), \
                    patch.object(selfupdate, "record_installed_tag") as record:
                selfupdate.apply_self_update(replace(self.update, asset_name="Nebula.AppImage"))
                self.assertEqual(target.read_bytes(), self.payload)
                record.assert_called_once_with(self.update.tag)

    def test_github_digest_and_size_are_parsed(self):
        update = selfupdate.parse_latest_release([{"tag_name": "v9.9.9", "assets": [{
            "name": self.update.asset_name, "browser_download_url": self.update.asset_url,
            "digest": "sha256:" + self.update.asset_sha256, "size": self.update.asset_size,
        }]}], "v1.0.0", asset_suffix=".exe")
        self.assertEqual(update.asset_sha256, self.update.asset_sha256)
        self.assertEqual(update.asset_size, len(self.payload))

    def test_unsorted_releases_select_highest_eligible_version(self):
        releases = [{"tag_name": "v1.0.0"}, {"tag_name": "v2.0.0"},
                    {"tag_name": "v3.0.0", "draft": True}, {"tag_name": "v1.5.0"},
                    {"tag_name": "v4.0.0-beta", "prerelease": True}]
        self.assertEqual(selfupdate.parse_latest_release(
            releases, "v1.0.0", include_prereleases=False).tag, "v2.0.0")

    def test_manifest_covers_all_assets_and_is_repeatable(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            for name in ("linux.flatpak", "mac.dmg", "windows.exe", "windows.exe.sha256"):
                (directory / name).write_bytes(self.payload)
            manifest = write_checksums(directory)
            first = manifest.read_bytes()
            self.assertEqual(len(first.splitlines()), 4)
            for line in first.decode().splitlines():
                digest, name = line.split("  ")
                self.assertEqual(digest, hashlib.sha256((directory / name).read_bytes()).hexdigest())
            write_checksums(directory)
            self.assertEqual(manifest.read_bytes(), first)


if __name__ == "__main__":
    unittest.main()
