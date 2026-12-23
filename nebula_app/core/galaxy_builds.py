"""Official GOG Galaxy Builds, Branches, and Version Rollback manager.

Queries content-system.gog.com/products/{id}/os/{os}/builds to list all published
builds and branches for a game, detect newer builds than the installed version,
and let users pin/roll back to a specific version.
"""
from __future__ import annotations

import json
import urllib.request
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from .. import VERSION
from .companions import is_version_outdated
from .config import _atomic_write_json, config_dir, current_os
from .network import open_https

USER_AGENT = f"Nebula/{VERSION}"


@dataclass
class GalaxyBuild:
    build_id: str
    product_id: int
    os_name: str
    version_name: str
    branch: str
    date_published: str
    generation: int
    link: str

    @property
    def display_label(self) -> str:
        ver = self.version_name or f"Build {self.build_id}"
        branch_part = f" [{self.branch}]" if self.branch else ""
        date_part = f" • {self.date_published}" if self.date_published else ""
        return f"{ver}{branch_part}{date_part}"

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["display_label"] = self.display_label
        return d


def parse_galaxy_builds(data: Any, product_id: int, os_name: str = "windows") -> list[GalaxyBuild]:
    """Parses content-system.gog.com builds JSON into newest-first GalaxyBuild entries."""
    items = data.get("items") if isinstance(data, dict) else (data if isinstance(data, list) else [])
    out: list[GalaxyBuild] = []
    seen: set[str] = set()
    for item in items or []:
        if not isinstance(item, dict):
            continue
        bid = str(item.get("build_id") or "").strip()
        if not bid or bid in seen:
            continue
        seen.add(bid)
        raw_date = str(item.get("date_published") or "")
        date_short = raw_date.split("T", 1)[0] if "T" in raw_date else raw_date[:10]
        branch = str(item.get("branch") or "").strip()
        ver = str(item.get("version_name") or "").strip()
        gen = int(item.get("generation") or 2)
        link = str(item.get("link") or "")
        out.append(
            GalaxyBuild(
                build_id=bid,
                product_id=int(item.get("product_id") or product_id),
                os_name=str(item.get("os") or os_name),
                version_name=ver,
                branch=branch,
                date_published=date_short,
                generation=gen,
                link=link,
            )
        )
    out.sort(key=lambda b: (b.date_published, b.generation, b.build_id), reverse=True)
    return out


def _gog_os_candidates(target_os: str | None = None) -> list[str]:
    os_name = target_os or current_os()
    if os_name in ("macos", "mac", "osx", "darwin"):
        return ["osx", "windows"]
    if os_name == "linux":
        return ["linux", "windows"]
    return ["windows"]


def fetch_game_builds(product_id: int, target_os: str | None = None) -> list[GalaxyBuild]:
    """Fetches published GOG Galaxy builds for product_id across applicable OS channels."""
    if not product_id:
        return []
    for gog_os in _gog_os_candidates(target_os):
        url = f"https://content-system.gog.com/products/{product_id}/os/{gog_os}/builds?generation=2"
        try:
            req = urllib.request.Request(
                url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"}
            )
            with open_https(req, timeout=12) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
            builds = parse_galaxy_builds(data, product_id, os_name=gog_os)
            if builds:
                return builds
        except Exception:
            continue
    return []


def check_build_update(
    installed_version: str, builds: list[GalaxyBuild]
) -> GalaxyBuild | None:
    """Returns the newest default-branch GalaxyBuild if it is newer than installed_version."""
    if not installed_version or not builds:
        return None
    default_builds = [b for b in builds if not b.branch]
    if not default_builds:
        return None
    newest = default_builds[0]
    if not newest.version_name:
        return None
    if is_version_outdated(installed_version, newest.version_name):
        return newest
    return None


# ---- Per-game Pinned Build / Rollback State ----

def pinned_builds_path() -> Path:
    return config_dir() / "pinned_builds.json"


def _load_pinned_builds() -> dict[str, dict[str, Any]]:
    p = pinned_builds_path()
    if not p.is_file():
        return {}
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            return raw
    except (OSError, ValueError):
        pass
    return {}


def get_pinned_build(game_key: str) -> dict[str, Any] | None:
    return _load_pinned_builds().get(game_key)


def set_pinned_build(game_key: str, build: GalaxyBuild | None) -> None:
    """Pins a game to a specific Galaxy build (rollback) or clears the pin (None = latest)."""
    data = _load_pinned_builds()
    if build is None:
        data.pop(game_key, None)
    else:
        data[game_key] = {
            "build_id": build.build_id,
            "version_name": build.version_name,
            "branch": build.branch,
            "date_published": build.date_published,
            "os_name": build.os_name,
            "link": build.link,
        }
    _atomic_write_json(pinned_builds_path(), data)
