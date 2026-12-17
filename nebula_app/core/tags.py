"""Per-game user tags and saved custom library views."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .config import _atomic_write_json, config_dir, data_dir


def tags_path() -> Path:
    return data_dir() / "tags.json"


def saved_views_path() -> Path:
    return config_dir() / "views.json"


def normalize_tag(tag: str) -> str:
    return " ".join((tag or "").strip().split())


def load_all_tags() -> dict[str, list[str]]:
    path = tags_path()
    if not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            return {
                str(k): sorted({normalize_tag(t) for t in v if normalize_tag(t)})
                for k, v in raw.items()
                if isinstance(v, list)
            }
    except (OSError, ValueError):
        pass
    return {}


def save_all_tags(mapping: dict[str, list[str]]) -> None:
    cleaned = {k: sorted(set(v)) for k, v in mapping.items() if v}
    _atomic_write_json(tags_path(), cleaned)


def get_game_tags(game_key: str) -> list[str]:
    return load_all_tags().get(game_key, [])


def add_game_tag(game_key: str, tag: str) -> list[str]:
    clean = normalize_tag(tag)
    if not clean:
        return get_game_tags(game_key)
    all_tags = load_all_tags()
    current = list(all_tags.get(game_key, []))
    if not any(t.lower() == clean.lower() for t in current):
        current.append(clean)
        current.sort(key=str.lower)
        all_tags[game_key] = current
        save_all_tags(all_tags)
    return current


def remove_game_tag(game_key: str, tag: str) -> list[str]:
    all_tags = load_all_tags()
    current = [t for t in all_tags.get(game_key, []) if t.lower() != tag.lower()]
    if current:
        all_tags[game_key] = current
    else:
        all_tags.pop(game_key, None)
    save_all_tags(all_tags)
    return current


def all_known_tags() -> list[str]:
    seen: dict[str, str] = {}
    for tags in load_all_tags().values():
        for t in tags:
            seen.setdefault(t.lower(), t)
    return sorted(seen.values(), key=str.lower)


@dataclass
class SavedView:
    id: str
    name: str
    base_filter: str = "all"
    tags: list[str] = field(default_factory=list)
    match_all_tags: bool = False
    search_text: str = ""
    view_mode: str = "grid"
    sort_by: str = "installed"

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "base_filter": self.base_filter,
            "tags": list(self.tags),
            "match_all_tags": self.match_all_tags,
            "search_text": self.search_text,
            "view_mode": self.view_mode,
            "sort_by": self.sort_by,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SavedView | None":
        name = str(data.get("name") or "").strip()
        if not name:
            return None
        vid = str(data.get("id") or _slug(name))
        return cls(
            id=vid,
            name=name,
            base_filter=str(data.get("base_filter") or "all"),
            tags=[normalize_tag(t) for t in (data.get("tags") or []) if normalize_tag(t)],
            match_all_tags=bool(data.get("match_all_tags", False)),
            search_text=str(data.get("search_text") or ""),
            view_mode=str(data.get("view_mode") or "grid"),
            sort_by=str(data.get("sort_by") or "installed"),
        )


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "view"


def make_view_id(name: str, existing: list[SavedView]) -> str:
    base = _slug(name)
    taken = {v.id for v in existing}
    if base not in taken:
        return base
    i = 2
    while f"{base}-{i}" in taken:
        i += 1
    return f"{base}-{i}"


def load_saved_views() -> list[SavedView]:
    path = saved_views_path()
    if not path.is_file():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(raw, list):
            out = []
            for item in raw:
                if isinstance(item, dict):
                    sv = SavedView.from_dict(item)
                    if sv:
                        out.append(sv)
            return out
    except (OSError, ValueError):
        pass
    return []


def save_saved_views(views: list[SavedView]) -> None:
    _atomic_write_json(saved_views_path(), [v.to_dict() for v in views])


def add_saved_view(view: SavedView) -> list[SavedView]:
    views = load_saved_views()
    if not view.id:
        view.id = make_view_id(view.name, views)
    views = [v for v in views if v.id != view.id]
    views.append(view)
    save_saved_views(views)
    return views


def delete_saved_view(view_id: str) -> list[SavedView]:
    views = [v for v in load_saved_views() if v.id != view_id]
    save_saved_views(views)
    return views
