"""Per-game local playtime and last-played tracking."""
from __future__ import annotations

import json
import subprocess
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import _atomic_write_json, data_dir


def playtime_path() -> Path:
    return data_dir() / "playtime.json"


def _load_all() -> dict[str, dict[str, Any]]:
    p = playtime_path()
    if not p.is_file():
        return {}
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            return raw
    except (OSError, ValueError):
        pass
    return {}


def load_all_playtime() -> dict[str, tuple[int, float]]:
    """Loads all playtime records in a single disk read: key -> (seconds, last_played)."""
    out: dict[str, tuple[int, float]] = {}
    for k, rec in _load_all().items():
        if isinstance(rec, dict):
            out[k] = (int(rec.get("seconds") or 0), float(rec.get("last_played") or 0.0))
    return out


def get_playtime(game_key: str) -> tuple[int, float]:
    """Returns (total_seconds, last_played_epoch)."""
    rec = _load_all().get(game_key) or {}
    return int(rec.get("seconds") or 0), float(rec.get("last_played") or 0.0)


def mark_played(game_key: str) -> None:
    """Immediately updates last_played for game_key so Recently Played populates on launch."""
    if not game_key:
        return
    all_pt = _load_all()
    rec = dict(all_pt.get(game_key) or {})
    rec.setdefault("seconds", 0)
    rec["last_played"] = time.time()
    all_pt[game_key] = rec
    _atomic_write_json(playtime_path(), all_pt)


def record_session(game_key: str, elapsed_seconds: float) -> None:
    if not game_key:
        return
    all_pt = _load_all()
    rec = dict(all_pt.get(game_key) or {})
    if elapsed_seconds >= 1:
        rec["seconds"] = int(rec.get("seconds") or 0) + int(elapsed_seconds)
    rec["last_played"] = time.time()
    all_pt[game_key] = rec
    _atomic_write_json(playtime_path(), all_pt)


def format_playtime(total_seconds: int) -> str:
    if total_seconds < 60:
        return "Not played yet" if total_seconds == 0 else "< 1 min"
    minutes = total_seconds // 60
    hours, rem = divmod(minutes, 60)
    if hours > 0:
        return f"{hours}h {rem}m" if rem else f"{hours}h"
    return f"{minutes} min"


def merge_cloud_playtime(cloud_seconds_by_pid: dict[int, int]) -> int:
    """Merges GOG cloud playtime ({product_id: seconds}) into local playtime.json."""
    if not cloud_seconds_by_pid:
        return 0
    all_pt = _load_all()
    updated = 0
    for pid, cloud_secs in cloud_seconds_by_pid.items():
        if pid <= 0 or cloud_secs <= 0:
            continue
        key = f"gog-{pid}"
        rec = dict(all_pt.get(key) or {})
        local_secs = int(rec.get("seconds") or 0)
        if cloud_secs > local_secs:
            rec["seconds"] = int(cloud_secs)
            all_pt[key] = rec
            updated += 1
    if updated:
        _atomic_write_json(playtime_path(), all_pt)
    return updated


def track_process_playtime(
    game_key: str,
    proc: subprocess.Popen,
    *,
    product_id: int = 0,
    game_title: str = "",
    install_dir: str = "",
    runner_kind: str = "native",
    on_cloud_synced: Any = None,
    on_finished: Any = None,
) -> None:
    """Tracks elapsed time of a launched game process and runs post-exit GOG hooks
    (presence clear, cloud playtime upload, and automatic cloud save sync)."""
    mark_played(game_key)
    started = time.monotonic()
    start_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    def waiter() -> None:
        if product_id and game_title:
            try:
                from .galaxy_social import report_playing_presence

                report_playing_presence(product_id, game_title, playing=True)
            except Exception:
                pass
        try:
            proc.wait()
        except Exception:
            return
        elapsed = time.monotonic() - started
        record_session(game_key, elapsed)
        if product_id:
            end_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            try:
                from .galaxy_social import push_cloud_playtime_session, report_playing_presence

                if game_title:
                    report_playing_presence(product_id, game_title, playing=False)
                if elapsed >= 60:
                    push_cloud_playtime_session(product_id, start_iso, end_iso)
            except Exception:
                pass
            try:
                from .cloud_saves import auto_sync_cloud_saves

                res = auto_sync_cloud_saves(
                    product_id,
                    game_key,
                    install_dir,
                    runner_kind=runner_kind,
                    mode="sync",
                )
                if res is not None:
                    up, down = res
                    if callable(on_cloud_synced):
                        on_cloud_synced(up, down)
                    if (up or down) and game_title:
                        from .notifications import send_desktop_notification

                        send_desktop_notification(
                            f"{game_title} - Cloud Saves Synced",
                            f"Uploaded {up}, downloaded {down} save file(s) to GOG Cloud.",
                        )
            except Exception:
                pass
        if callable(on_finished):
            try:
                on_finished()
            except Exception:
                pass

    threading.Thread(target=waiter, daemon=True).start()
