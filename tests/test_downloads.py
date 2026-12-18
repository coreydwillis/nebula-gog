"""Tests for centralized DownloadManager (pause, HTTP Range resume, cancel, security)."""
from __future__ import annotations

import threading
import tempfile
import unittest
from pathlib import Path

from nebula_app.core.downloads import (
    DownloadManager,
    DownloadTask,
    _require_https,
    _sanitize_filename,
    format_bytes,
)


class TestDownloadManager(unittest.TestCase):
    def test_format_bytes_and_sanitize_filename(self) -> None:
        self.assertEqual(format_bytes(512), "512 B")
        self.assertEqual(format_bytes(1024 * 1024), "1.0 MB")
        self.assertEqual(_sanitize_filename("../../evil/installer.sh"), "installer.sh")
        self.assertEqual(_sanitize_filename(".."), "download.bin")

    def test_rejects_non_https_urls(self) -> None:
        dm = DownloadManager()
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                dm.enqueue(title="Bad", url="http://example.com/file.sh", dest_dir=tmp)
        with self.assertRaises(ValueError):
            _require_https("file:///etc/passwd")

    def test_pause_cancel_and_clear_finished_state_transitions(self) -> None:
        dm = DownloadManager()
        t = DownloadTask(
            id="t1",
            title="Psychonauts",
            url="https://cdn.gog.com/psychonauts.sh",
            dest_dir=tempfile.gettempdir(),
            product_id=1207658924,
            status="downloading",
            downloaded_bytes=500,
            total_bytes=1000,
        )
        with dm._lock:
            dm._tasks[t.id] = t
            dm._order.append(t.id)

        self.assertEqual(dm.active_count(), 1)
        self.assertEqual(dm.active_task_for_product(1207658924), t)
        self.assertAlmostEqual(t.progress, 0.5)

        self.assertTrue(dm.pause("t1"))
        self.assertTrue(t._pause_event.is_set())

        t.status = "paused"
        self.assertTrue(dm.cancel("t1"))
        self.assertEqual(t.status, "cancelled")
        self.assertEqual(dm.active_count(), 0)
        self.assertIsNone(dm.active_task_for_product(1207658924))

        removed = dm.clear_finished()
        self.assertEqual(removed, 1)
        self.assertEqual(dm.list_tasks(), [])


if __name__ == "__main__":
    unittest.main()
