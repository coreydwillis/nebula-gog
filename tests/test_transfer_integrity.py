"""Behavioral checks for interrupted downloads and safe cloud-save replacement."""
from __future__ import annotations

import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from nebula_app.core import cloud_saves as cloud
from nebula_app.core.downloads import DownloadManager, DownloadTask
from nebula_app.core.gog_auth import GogAuthError, GogTokens, download_installer


class Response(io.BytesIO):
    def __init__(self, data: bytes, *, status: int = 200, **headers: str):
        super().__init__(data)
        self.status = status
        self.headers = headers

    def geturl(self) -> str:
        return "https://cdn.gog.com/game.bin"


class TestDownloadIntegrity(unittest.TestCase):
    def run_download(self, folder: str, response: Response, *, resume: bool = False):
        callback = mock.Mock()
        task = DownloadTask("transfer", "Game", "https://cdn.gog.com/game.bin", folder,
                            filename="game.bin" if resume else "", use_gog_auth=False,
                            _on_complete=callback)
        with mock.patch("nebula_app.core.downloads.open_https", return_value=response):
            DownloadManager()._run_download(task)
        return task, callback

    def test_truncated_download_preserves_previous_file_and_can_resume(self):
        with tempfile.TemporaryDirectory() as folder:
            dest = Path(folder) / "game.bin"
            dest.write_bytes(b"previous")
            task, callback = self.run_download(folder, Response(b"abc", **{"Content-Length": "6"}))
            self.assertEqual(task.status, "failed")
            callback.assert_not_called()
            self.assertEqual(dest.read_bytes(), b"previous")
            self.assertEqual((Path(folder) / "game.bin.part").read_bytes(), b"abc")
            task, callback = self.run_download(folder, Response(b"def", status=206,
                **{"Content-Length": "3", "Content-Range": "bytes 3-5/6"}), resume=True)
            self.assertEqual(task.status, "completed")
            self.assertEqual(dest.read_bytes(), b"abcdef")
            callback.assert_called_once_with(dest)

    def test_invalid_resume_response_does_not_append_or_install(self):
        for content_range in ("", "bytes 0-2/6", "bytes 3-4/6", "bytes 3-6/6"):
            with self.subTest(content_range=content_range), tempfile.TemporaryDirectory() as folder:
                part = Path(folder) / "game.bin.part"
                part.write_bytes(b"abc")
                task, callback = self.run_download(folder, Response(b"def", status=206,
                    **{"Content-Length": "3", "Content-Range": content_range}), resume=True)
                self.assertEqual(task.status, "failed")
                self.assertEqual(part.read_bytes(), b"abc")
                self.assertFalse((Path(folder) / "game.bin").exists())
                callback.assert_not_called()

    def test_server_ignoring_range_restarts_download(self):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "game.bin.part").write_bytes(b"abc")
            task, _ = self.run_download(folder, Response(b"abcdef", **{"Content-Length": "6"}), resume=True)
            self.assertEqual(task.status, "completed")
            self.assertEqual((Path(folder) / "game.bin").read_bytes(), b"abcdef")

    def test_initial_partial_response_replaces_stale_part_instead_of_appending(self):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "game.bin.part").write_bytes(b"stale")
            task, _ = self.run_download(folder, Response(b"abcdef", status=206,
                **{"Content-Length": "6", "Content-Range": "bytes 0-5/6"}))
            self.assertEqual(task.status, "completed")
            self.assertEqual((Path(folder) / "game.bin").read_bytes(), b"abcdef")

    def test_destination_setup_failure_notifies_failed_state(self):
        with tempfile.TemporaryDirectory() as folder:
            dest = Path(folder) / "not-a-directory"
            dest.write_bytes(b"file")
            task = DownloadTask("setup", "Game", "https://cdn.gog.com/game.bin", str(dest), use_gog_auth=False)
            manager = DownloadManager()
            listener = mock.Mock()
            manager.add_listener(listener)
            manager._run_download(task)
            self.assertEqual(task.status, "failed")
            self.assertTrue(task.error)
            self.assertEqual(listener.call_args.args[0].status, "failed")

    def test_direct_installer_download_rejects_truncated_file(self):
        with tempfile.TemporaryDirectory() as folder:
            dest = Path(folder) / "game.bin"
            dest.write_bytes(b"previous")
            token = GogTokens("test", "test", 9999999999)
            with mock.patch("nebula_app.core.gog_auth.open_https", return_value=Response(b"abc", **{"Content-Length": "6"})):
                with self.assertRaises(GogAuthError):
                    download_installer(token, "https://cdn.gog.com/game.bin", Path(folder))
            self.assertEqual(dest.read_bytes(), b"previous")


class TestCloudSaveIntegrity(unittest.TestCase):
    def test_local_scan_excludes_symlink_outside_save_folder(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / "saves"
            root.mkdir()
            secret = Path(folder) / "private.txt"
            secret.write_bytes(b"private")
            try:
                (root / "linked.sav").symlink_to(secret)
            except OSError:
                self.skipTest("Creating symlinks requires Windows Developer Mode or privileges")
            (root / "valid.sav").write_bytes(b"save")
            session = cloud.CloudSession(1, "client", "user", "token", [cloud.CloudLocation("default", "", root)])
            for items in ([], [{"name": "default/linked.sav", "hash": "remote"}]):
                with mock.patch.object(cloud, "_http_bytes", return_value=(200, {}, json.dumps(items).encode())):
                    diff = cloud.list_cloud_diff(session)
                self.assertEqual([f.rel_path for f in diff], ["valid.sav"])

    def test_bad_gzip_or_failed_replace_keeps_existing_save(self):
        with tempfile.TemporaryDirectory() as folder:
            dest = Path(folder) / "save.dat"
            dest.write_bytes(b"original")
            session = cloud.CloudSession(1, "client", "user", "token",
                                         [cloud.CloudLocation("default", "", Path(folder))])
            diff = [cloud.CloudFileStatus("default", "save.dat", dest, cloud_etag="remote", action="download")]
            with mock.patch.object(cloud, "list_cloud_diff", return_value=diff), mock.patch.object(
                cloud, "_http_bytes", return_value=(200, {"content-encoding": "gzip"}, b"invalid")
            ), mock.patch.object(cloud, "_backup_local_file") as backup:
                with self.assertRaises(cloud.CloudSaveError):
                    cloud.sync_cloud_saves(session, "game")
                backup.assert_not_called()
            self.assertEqual(dest.read_bytes(), b"original")
            with mock.patch.object(cloud, "list_cloud_diff", return_value=diff), mock.patch.object(
                cloud, "_http_bytes", return_value=(200, {}, b"replacement")
            ), mock.patch.object(cloud, "_backup_local_file") as backup, mock.patch.object(
                cloud.os, "replace", side_effect=OSError("disk error")
            ):
                with self.assertRaises(OSError):
                    cloud.sync_cloud_saves(session, "game")
                backup.assert_called_once_with("game", "save.dat", dest.resolve())
            self.assertEqual(dest.read_bytes(), b"original")
            self.assertEqual(list(Path(folder).iterdir()), [dest])

    def test_successful_download_backs_up_then_replaces_and_sets_mtime(self):
        with tempfile.TemporaryDirectory() as folder:
            dest = Path(folder) / "save.dat"
            dest.write_bytes(b"original")
            session = cloud.CloudSession(1, "client", "user", "token",
                                         [cloud.CloudLocation("default", "", Path(folder))])
            diff = [cloud.CloudFileStatus("default", "save.dat", dest, cloud_etag="remote",
                                         cloud_mtime=1700000000, action="download")]
            with mock.patch.object(cloud, "list_cloud_diff", return_value=diff), mock.patch.object(
                cloud, "_http_bytes", return_value=(200, {}, b"replacement")
            ), mock.patch.object(cloud, "_backup_local_file", side_effect=lambda *args:
                self.assertEqual(dest.read_bytes(), b"original")) as backup:
                self.assertEqual(cloud.sync_cloud_saves(session, "game"), (0, 1))
                backup.assert_called_once()
            self.assertEqual(dest.read_bytes(), b"replacement")
            self.assertAlmostEqual(dest.stat().st_mtime, 1700000000)
            self.assertEqual(list(Path(folder).iterdir()), [dest])
