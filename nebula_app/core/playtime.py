"""Per-game local playtime and last-played tracking."""
from __future__ import annotations

import json
import subprocess
import threading
import time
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


def get_playtime(game_key: str) -> tuple[int, float]:
    """Returns (total_seconds, last_played_epoch)."""
    rec = _load_all().get(game_key) or {}
    return int(rec.get("seconds") or 0), float(rec.get("last_played") or 0.0)


def record_session(game_key: str, elapsed_seconds: float) -> None:
    if elapsed_seconds < 1:
        return
    all_pt = _load_all()
    rec = dict(all_pt.get(game_key) or {})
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


def track_process_playtime(game_key: str, proc: subprocess.Popen) -> None:
    """Tracks elapsed time of a launched game process in the background."""
    started = time.monotonic()

    def waiter() -> None:
        try:
            proc.wait()
        except Exception:
            return
        record_session(game_key, time.monotonic() - started)

    threading.Thread(target=waiter, daemon=True).start()
