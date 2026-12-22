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

    def test_on_complete_exception_does_not_mark_download_failed(self) -> None:
        import io
        from unittest import mock

        class _FakeResp:
            status = 200
            headers = {"Content-Length": "4"}

            def __init__(self) -> None:
                self._buf = io.BytesIO(b"data")

            def geturl(self) -> str:
                return "https://cdn.gog.com/game.bin"

            def read(self, n: int = -1) -> bytes:
                return self._buf.read(n)

            def __enter__(self) -> "_FakeResp":
                return self

            def __exit__(self, *_a: object) -> None:
                return None

        dm = DownloadManager()
        with tempfile.TemporaryDirectory() as tmp:
            def _boom(_p: Path) -> None:
                raise RuntimeError("callback failure")

            task = DownloadTask(
                id="t_cb",
                title="Game",
                url="https://cdn.gog.com/game.bin",
                dest_dir=tmp,
                use_gog_auth=False,
                _on_complete=_boom,
            )
            with mock.patch("nebula_app.core.downloads.open_https", return_value=_FakeResp()):
                dm._run_download(task)
            self.assertEqual(task.status, "completed")
            self.assertEqual(task.error, "")
            self.assertTrue((Path(tmp) / "game.bin").is_file())


if __name__ == "__main__":
    unittest.main()
