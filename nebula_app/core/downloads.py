"""Centralized Downloads Manager with pause, HTTP Range resume, cancel, and live progress."""
from __future__ import annotations

import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable

from .. import VERSION
from .gog_auth import ensure_valid_tokens, refresh_tokens

USER_AGENT = f"Nebula/{VERSION}"
DownloadListener = Callable[["DownloadTask"], None]


def format_bytes(num_bytes: int) -> str:
    val = float(max(0, num_bytes))
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if val < 1024.0 or unit == "TB":
            return f"{val:.1f} {unit}" if unit != "B" else f"{int(val)} B"
        val /= 1024.0
    return f"{val:.1f} TB"


def _sanitize_filename(raw_name: str, fallback: str = "download.bin") -> str:
    name = urllib.parse.unquote(raw_name or "").replace("\\", "/").split("/")[-1].strip()
    if not name or name in (".", ".."):
        return fallback
    return name


def _require_https(url: str) -> str:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or not parsed.netloc:
        raise ValueError(f"Refusing non-HTTPS download URL: {url!r}")
    return url


@dataclass
class DownloadTask:
    id: str
    title: str
    url: str
    dest_dir: str
    product_id: int = 0
    kind: str = "installer"  # "installer" | "dlc" | "extra" | "companion"
    filename: str = ""
    dest_path: str = ""
    status: str = "queued"  # "queued" | "downloading" | "paused" | "completed" | "cancelled" | "failed"
    downloaded_bytes: int = 0
    total_bytes: int = 0
    speed_bps: float = 0.0
    error: str = ""
    use_gog_auth: bool = True
    _pause_event: threading.Event = field(default_factory=threading.Event, repr=False, compare=False)
    _cancel_event: threading.Event = field(default_factory=threading.Event, repr=False, compare=False)
    _on_complete: Callable[[Path], None] | None = field(default=None, repr=False, compare=False)

    @property
    def progress(self) -> float:
        if self.status == "completed":
            return 1.0
        if self.total_bytes > 0:
            return max(0.0, min(1.0, self.downloaded_bytes / self.total_bytes))
        return 0.0

    @property
    def is_active(self) -> bool:
        return self.status in ("queued", "downloading", "paused")

    def status_summary(self) -> str:
        if self.status == "downloading":
            if self.total_bytes > 0:
                pct = int(self.progress * 100)
                spd = f" • {format_bytes(int(self.speed_bps))}/s" if self.speed_bps > 0 else ""
                return f"{pct}% ({format_bytes(self.downloaded_bytes)} / {format_bytes(self.total_bytes)}){spd}"
            return f"Downloading ({format_bytes(self.downloaded_bytes)})…"
        if self.status == "paused":
            pct = f" ({int(self.progress * 100)}%)" if self.total_bytes > 0 else ""
            return f"Paused{pct} • {format_bytes(self.downloaded_bytes)} downloaded"
        if self.status == "completed":
            return f"Completed • {format_bytes(self.downloaded_bytes or self.total_bytes)}"
        if self.status == "cancelled":
            return "Cancelled"
        if self.status == "failed":
            return f"Failed: {self.error}" if self.error else "Failed"
        return "Queued…"

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "product_id": self.product_id,
            "kind": self.kind,
            "filename": self.filename,
            "dest_path": self.dest_path,
            "status": self.status,
            "downloaded_bytes": self.downloaded_bytes,
            "total_bytes": self.total_bytes,
            "progress": self.progress,
            "speed_bps": self.speed_bps,
            "summary": self.status_summary(),
            "error": self.error,
        }


class DownloadManager:
    """Thread-safe download manager supporting pause, HTTP Range resume, and cancel."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._tasks: dict[str, DownloadTask] = {}
        self._order: list[str] = []
        self._listeners: list[DownloadListener] = []

    def add_listener(self, cb: DownloadListener) -> None:
        with self._lock:
            if cb not in self._listeners:
                self._listeners.append(cb)

    def remove_listener(self, cb: DownloadListener) -> None:
        with self._lock:
            if cb in self._listeners:
                self._listeners.remove(cb)

    def _notify(self, task: DownloadTask) -> None:
        with self._lock:
            listeners = list(self._listeners)
        for cb in listeners:
            try:
                cb(task)
            except Exception:
                pass

    def list_tasks(self) -> list[DownloadTask]:
        with self._lock:
            return [self._tasks[tid] for tid in reversed(self._order) if tid in self._tasks]

    def active_count(self) -> int:
        with self._lock:
            return sum(1 for t in self._tasks.values() if t.is_active)

    def get_task(self, task_id: str) -> DownloadTask | None:
        with self._lock:
            return self._tasks.get(task_id)

    def active_task_for_product(self, product_id: int) -> DownloadTask | None:
        if not product_id:
            return None
        with self._lock:
            for tid in reversed(self._order):
                t = self._tasks.get(tid)
                if t and t.product_id == product_id and t.is_active:
                    return t
        return None

    def enqueue(
        self,
        *,
        title: str,
        url: str,
        dest_dir: Path | str,
        product_id: int = 0,
        kind: str = "installer",
        use_gog_auth: bool = True,
        on_complete: Callable[[Path], None] | None = None,
    ) -> DownloadTask:
        _require_https(url)
        task = DownloadTask(
            id=uuid.uuid4().hex[:12],
            title=title,
            url=url,
            dest_dir=str(dest_dir),
            product_id=product_id,
            kind=kind,
            use_gog_auth=use_gog_auth,
            _on_complete=on_complete,
        )
        with self._lock:
            self._tasks[task.id] = task
            self._order.append(task.id)
        self._notify(task)
        self._start_worker(task)
        return task

    def pause(self, task_id: str) -> bool:
        with self._lock:
            task = self._tasks.get(task_id)
            if not task or task.status != "downloading":
                return False
            task._pause_event.set()
        return True

    def resume(self, task_id: str) -> bool:
        with self._lock:
            task = self._tasks.get(task_id)
            if not task or task.status not in ("paused", "failed"):
                return False
            task._pause_event.clear()
            task._cancel_event.clear()
            task.error = ""
            task.status = "queued"
        self._notify(task)
        self._start_worker(task)
        return True

    def cancel(self, task_id: str) -> bool:
        notify_now = False
        with self._lock:
            task = self._tasks.get(task_id)
            if not task:
                return False
            task._cancel_event.set()
            if task.status in ("paused", "queued", "failed"):
                self._cleanup_part_file(task)
                task.status = "cancelled"
                task.speed_bps = 0.0
                notify_now = True
        if notify_now:
            self._notify(task)
        return True

    def clear_finished(self) -> int:
        removed = 0
        with self._lock:
            keep = []
            for tid in self._order:
                t = self._tasks.get(tid)
                if t and not t.is_active:
                    self._tasks.pop(tid, None)
                    removed += 1
                elif t:
                    keep.append(tid)
            self._order = keep
        return removed

    def _cleanup_part_file(self, task: DownloadTask) -> None:
        if task.filename:
            part = Path(task.dest_dir) / (task.filename + ".part")
            try:
                part.unlink(missing_ok=True)
            except OSError:
                pass

    def _start_worker(self, task: DownloadTask) -> None:
        threading.Thread(target=self._run_download, args=(task,), daemon=True).start()

    def _run_download(self, task: DownloadTask) -> None:
        try:
            self._download(task)
        except Exception as exc:
            # Setup can fail before opening a response (permissions or expired login).
            task.status = "failed"
            task.error = str(exc)
            task.speed_bps = 0.0
            self._notify(task)

    def _download(self, task: DownloadTask) -> None:
        task.status = "downloading"
        task.speed_bps = 0.0
        self._notify(task)

        dest_dir = Path(task.dest_dir)
        dest_dir.mkdir(parents=True, exist_ok=True)

        headers = {"User-Agent": USER_AGENT}
        parsed_host = (urllib.parse.urlparse(task.url).hostname or "").lower()
        is_gog_host = (
            parsed_host == "gog.com"
            or parsed_host.endswith(".gog.com")
            or parsed_host.endswith(".gog-statics.com")
        )
        if task.use_gog_auth and is_gog_host:
            tok = ensure_valid_tokens()
            if tok:
                if tok.is_expired:
                    tok = refresh_tokens(tok)
                headers["Authorization"] = f"Bearer {tok.access_token}"

        existing_bytes = 0
        part_path: Path | None = None
        if task.filename:
            candidate = dest_dir / (task.filename + ".part")
            if candidate.is_file():
                existing_bytes = candidate.stat().st_size
                part_path = candidate
                if existing_bytes > 0:
                    headers["Range"] = f"bytes={existing_bytes}-"

        completed_path: Path | None = None
        try:
            _require_https(task.url)
            req = urllib.request.Request(task.url, headers=headers)
            try:
                resp = urllib.request.urlopen(req, timeout=30)
            except urllib.error.HTTPError as exc:
                if exc.code == 416 and "Range" in headers:
                    if part_path is not None:
                        try:
                            part_path.unlink(missing_ok=True)
                        except OSError:
                            pass
                    headers.pop("Range", None)
                    existing_bytes = 0
                    req = urllib.request.Request(task.url, headers=headers)
                    resp = urllib.request.urlopen(req, timeout=30)
                else:
                    raise

            with resp:
                status_code = getattr(resp, "status", 200)
                final_url = resp.geturl()
                _require_https(final_url)
                if not task.filename:
                    raw_name = Path(urllib.parse.urlparse(final_url).path).name
                    task.filename = _sanitize_filename(raw_name, fallback=f"gog_{task.id}.bin")
                dest_path = dest_dir / task.filename
                part_path = dest_dir / (task.filename + ".part")

                content_len = int(resp.headers.get("Content-Length") or 0)
                if status_code == 206:
                    match = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", resp.headers.get("Content-Range", ""))
                    if not match:
                        raise ValueError("Download server returned an invalid Content-Range.")
                    start, end, size = map(int, match.groups())
                    if start != existing_bytes or end < start or end >= size or end + 1 != size:
                        raise ValueError("Download server returned an unexpected byte range.")
                    if content_len and content_len != end - start + 1:
                        raise ValueError("Download size does not match Content-Range.")
                    content_len = end - start + 1
                    mode = "ab" if existing_bytes > 0 else "wb"
                    task.downloaded_bytes = existing_bytes
                    task.total_bytes = size
                else:
                    mode = "wb"
                    task.downloaded_bytes = 0
                    task.total_bytes = content_len

                self._notify(task)

                last_tick = time.monotonic()
                bytes_since_tick = 0
                with open(part_path, mode) as out:
                    while True:
                        if task._cancel_event.is_set():
                            out.close()
                            self._cleanup_part_file(task)
                            task.status = "cancelled"
                            task.speed_bps = 0.0
                            self._notify(task)
                            return
                        if task._pause_event.is_set():
                            out.flush()
                            task.status = "paused"
                            task.speed_bps = 0.0
                            self._notify(task)
                            return
                        chunk = resp.read(256 * 1024)
                        if not chunk:
                            break
                        out.write(chunk)
                        n = len(chunk)
                        task.downloaded_bytes += n
                        bytes_since_tick += n
                        now = time.monotonic()
                        dt = now - last_tick
                        if dt >= 0.25:
                            task.speed_bps = bytes_since_tick / dt
                            last_tick = now
                            bytes_since_tick = 0
                            self._notify(task)

                if task.total_bytes and task.downloaded_bytes != task.total_bytes:
                    raise IOError("Download was interrupted or its size changed. Retry to resume.")
                os.replace(part_path, dest_path)
                task.dest_path = str(dest_path)
                task.status = "completed"
                task.speed_bps = 0.0
                if task.total_bytes == 0:
                    task.total_bytes = task.downloaded_bytes
                completed_path = dest_path
                self._notify(task)
        except Exception as exc:
            if task._cancel_event.is_set():
                self._cleanup_part_file(task)
                task.status = "cancelled"
            elif task._pause_event.is_set():
                task.status = "paused"
            else:
                task.status = "failed"
                task.error = str(exc)
            task.speed_bps = 0.0
            self._notify(task)
            return

        if completed_path is not None and task._on_complete:
            try:
                task._on_complete(completed_path)
            except Exception:
                pass


_MANAGER = DownloadManager()


def get_download_manager() -> DownloadManager:
    return _MANAGER
