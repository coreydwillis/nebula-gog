"""Cloud sync must preserve differing saves and keep recoverable backups."""
from __future__ import annotations

import gzip
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from nebula_app.core import cloud_saves as cloud


class TestCloudConflictSafety(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name) / "saves"
        self.root.mkdir()
        self.path = self.root / "save.dat"
        self.path.write_bytes(b"local save")
        os.utime(self.path, (1700000000, 1700000000))
        self.session = cloud.CloudSession(1, "client", "user", "test-token",
            [cloud.CloudLocation("default", "", self.root)])

    def listing(self, *, timestamp="2023-11-14T22:13:20", etag="different-content"):
        return (200, {}, json.dumps([{
            "name": "default/save.dat", "last_modified": timestamp, "hash": etag,
        }]).encode())

    def test_equal_timestamps_with_different_content_are_conflicts(self):
        with mock.patch.object(cloud, "_http_bytes", return_value=self.listing()):
            diff = cloud.list_cloud_diff(self.session)
            conflicts = cloud.detect_cloud_conflicts(self.session)
        self.assertEqual(diff[0].action, "conflict")
        self.assertTrue(diff[0].cloud_exists)
        self.assertEqual(len(conflicts), 1)

    def test_automatic_sync_transfers_nothing_for_recent_conflicting_changes(self):
        with mock.patch.object(cloud, "_http_bytes", return_value=self.listing(timestamp="2023-11-14T22:13:40")) as http:
            with self.assertRaises(cloud.CloudConflictError):
                cloud.sync_cloud_saves(self.session, "game")
        http.assert_called_once()
        self.assertEqual(self.path.read_bytes(), b"local save")

    def test_explicit_upload_can_resolve_equal_time_conflict(self):
        with mock.patch.object(cloud, "_http_bytes", side_effect=[self.listing(), (201, {}, b"")]) as http:
            self.assertEqual(cloud.sync_cloud_saves(self.session, "game", mode="upload"), (1, 0))
        self.assertEqual(http.call_args.kwargs["method"], "PUT")
        self.assertEqual(gzip.decompress(http.call_args.kwargs["body"]), b"local save")

    def test_explicit_download_works_when_listing_omits_etag(self):
        self.path.unlink()
        with mock.patch.object(cloud, "_http_bytes", side_effect=[self.listing(etag=""), (200, {}, b"cloud save")]):
            self.assertEqual(cloud.sync_cloud_saves(self.session, "game", mode="download"), (0, 1))
        self.assertEqual(self.path.read_bytes(), b"cloud save")

    def test_invalid_cloud_listing_never_uploads_local_files(self):
        with mock.patch.object(cloud, "_http_bytes", return_value=(200, {}, b'{"error":"unavailable"}')) as http:
            with self.assertRaises(cloud.CloudSaveError):
                cloud.sync_cloud_saves(self.session, "game")
        http.assert_called_once()

    def test_naive_server_timestamps_are_utc_on_every_platform(self):
        self.assertEqual(cloud._parse_iso_time("2023-11-14T22:13:20"), 1700000000)
        self.assertEqual(cloud._parse_iso_time("2023-11-14T22:13:20Z"), 1700000000)

    def test_rapid_backups_with_same_relative_name_never_overwrite(self):
        with mock.patch.object(cloud, "data_dir", return_value=Path(self.folder.name) / "data"), mock.patch.object(
            cloud.time, "strftime", return_value="same-second"
        ):
            cloud._backup_local_file("game", "save.dat", self.path)
            self.path.write_bytes(b"second save")
            cloud._backup_local_file("game", "save.dat", self.path)
        backups = list((Path(self.folder.name) / "data").rglob("save.dat"))
        self.assertEqual(len(backups), 2)
        self.assertEqual({p.read_bytes() for p in backups}, {b"local save", b"second save"})

    def symlink_available(self, link, target):
        try:
            link.symlink_to(target)
            link.unlink()
        except OSError:
            self.skipTest("Symlink creation needs Windows Developer Mode or privileges")

    def test_download_rechecks_path_after_network_response(self):
        self.path.unlink()
        outside = Path(self.folder.name) / "private.dat"
        outside.write_bytes(b"private")
        self.symlink_available(self.path, outside)
        diff = [cloud.CloudFileStatus("default", "save.dat", self.path, cloud_etag="remote", action="download")]

        def response(*_args, **_kwargs):
            self.path.symlink_to(outside)
            return 200, {}, b"replacement"

        with mock.patch.object(cloud, "list_cloud_diff", return_value=diff), mock.patch.object(cloud, "_http_bytes", side_effect=response):
            with self.assertRaises(cloud.CloudSaveError):
                cloud.sync_cloud_saves(self.session, "game", mode="download")
        self.assertEqual(outside.read_bytes(), b"private")

    def test_upload_rechecks_path_after_progress_callback(self):
        outside = Path(self.folder.name) / "private.dat"
        outside.write_bytes(b"private")
        link = self.root / "probe"
        self.symlink_available(link, outside)
        diff = [cloud.CloudFileStatus("default", "save.dat", self.path, action="upload")]

        def swap(*_args):
            self.path.unlink()
            self.path.symlink_to(outside)

        with mock.patch.object(cloud, "list_cloud_diff", return_value=diff), mock.patch.object(cloud, "_http_bytes") as http:
            with self.assertRaises(cloud.CloudSaveError):
                cloud.sync_cloud_saves(self.session, "game", mode="upload", on_progress=swap)
            http.assert_not_called()

    def test_invalid_sync_mode_is_rejected_before_network(self):
        with mock.patch.object(cloud, "list_cloud_diff") as listing:
            with self.assertRaises(ValueError):
                cloud.sync_cloud_saves(self.session, "game", mode="unsupported")
            listing.assert_not_called()
