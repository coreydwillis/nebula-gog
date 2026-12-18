"""Per-game user customizations: star ratings, notes, custom covers, hidden flag, launch args."""
from __future__ import annotations

import json
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .config import _atomic_write_json, data_dir


def user_meta_path() -> Path:
    return data_dir() / "user_meta.json"


def custom_covers_dir() -> Path:
    d = data_dir() / "custom_covers"
    d.mkdir(parents=True, exist_ok=True)
    return d


@dataclass
class UserGameMeta:
    rating: int = 0          # 0 = unrated, 1..5 stars
    notes: str = ""
    hidden: bool = False
    custom_cover: str = ""   # path to custom cover image
    launch_args: str = ""
    env_vars: str = ""       # space-separated KEY=VALUE pairs
    cloud_sync_enabled: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "rating": self.rating,
            "notes": self.notes,
            "hidden": self.hidden,
            "custom_cover": self.custom_cover,
            "launch_args": self.launch_args,
            "env_vars": self.env_vars,
            "cloud_sync_enabled": self.cloud_sync_enabled,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "UserGameMeta":
        return cls(
            rating=max(0, min(5, int(data.get("rating") or 0))),
            notes=str(data.get("notes") or ""),
            hidden=bool(data.get("hidden", False)),
            custom_cover=str(data.get("custom_cover") or ""),
            launch_args=str(data.get("launch_args") or ""),
            env_vars=str(data.get("env_vars") or ""),
            cloud_sync_enabled=bool(data.get("cloud_sync_enabled", True)),
        )


def load_all_user_meta() -> dict[str, UserGameMeta]:
    p = user_meta_path()
    if not p.is_file():
        return {}
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            return {
                str(k): UserGameMeta.from_dict(v)
                for k, v in raw.items()
                if isinstance(v, dict)
            }
    except (OSError, ValueError):
        pass
    return {}


def get_user_meta(game_key: str) -> UserGameMeta:
    return load_all_user_meta().get(game_key) or UserGameMeta()


def save_user_meta(game_key: str, meta: UserGameMeta) -> None:
    all_meta = load_all_user_meta()
    all_meta[game_key] = meta
    _atomic_write_json(user_meta_path(), {k: v.to_dict() for k, v in all_meta.items()})


def set_custom_cover(game_key: str, source_image: Path) -> Path:
    """Copies a user-chosen cover image into Nebula's data directory and saves it."""
    src = Path(source_image)
    ext = src.suffix.lower() if src.suffix else ".png"
    dest = custom_covers_dir() / f"{game_key}{ext}"
    shutil.copy2(src, dest)
    meta = get_user_meta(game_key)
    meta.custom_cover = str(dest)
    save_user_meta(game_key, meta)
    return dest


def clear_custom_cover(game_key: str) -> None:
    meta = get_user_meta(game_key)
    if meta.custom_cover:
        try:
            Path(meta.custom_cover).unlink(missing_ok=True)
        except OSError:
            pass
    meta.custom_cover = ""
    save_user_meta(game_key, meta)


def parse_env_vars(raw: str) -> dict[str, str]:
    """Parses 'KEY=VAL FOO=BAR' into an environment override dict."""
    out: dict[str, str] = {}
    for token in (raw or "").split():
        if "=" in token:
            k, v = token.split("=", 1)
            k = k.strip()
            if k:
                out[k] = v
    return out


def format_stars(rating: int) -> str:
    if rating <= 0:
        return "-"
    r = max(1, min(5, int(rating)))
    return "★" * r + "☆" * (5 - r)
