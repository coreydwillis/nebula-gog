"""Extensible registry of recommended game launchers, mods, and enhancements.

Links GOG games (such as Psychonauts and Call of Cthulhu: Dark Corners of the Earth)
to companion Flatpak launchers/enhancers hosted on GitHub Releases. Users can also
extend this list via ~/.config/nebula/companions.json.
"""
from __future__ import annotations

import json
import re
import subprocess
import tempfile
import threading
import time
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from .config import _atomic_write_json, config_dir, data_dir, nebula_downloads_dir
from .runner import wrap_host_command

USER_AGENT = "Nebula/0.1 (Linux)"


@dataclass
class CompanionSpec:
    id: str
    name: str
    description: str
    github_repo: str
    flatpak_app_id: str
    asset_suffix: str = ".flatpak"
    match_titles: tuple[str, ...] = ()
    exclude_titles: tuple[str, ...] = ()
    match_product_ids: tuple[int, ...] = ()
    recommended_by_default: bool = True
    passes_game_dir_flag: bool = False
    website: str = ""
    badge: str = ""

    @property
    def repo_url(self) -> str:
        return self.website or f"https://github.com/{self.github_repo}"


BUILTIN_COMPANIONS: tuple[CompanionSpec, ...] = (
    CompanionSpec(
        id="psychonauts-launcher",
        name="Psychonauts Launcher",
        description=(
            "Configure resolution, fullscreen, VSync, shadows, anti-aliasing, gamma, "
            "and SDL video driver before launching Psychonauts."
        ),
        github_repo="coreydwillis/psychonauts-launcher",
        flatpak_app_id="io.github.coreydwillis.PsychonautsLauncher",
        asset_suffix=".flatpak",
        match_titles=("psychonauts",),
        exclude_titles=("psychonauts 2", "psychonauts in the rhombus"),
        recommended_by_default=True,
        passes_game_dir_flag=True,
    ),
    CompanionSpec(
        id="psycoopdx",
        name="psycoopdx Multiplayer Mod",
        description=(
            "Early Preview: online co-op campaign, Hide & Seek, and Tag multiplayer mod "
            "for Psychonauts (2005) with shared progression and LAN/Invite Code lobbies. "
            "Under active development; expect rough edges."
        ),
        github_repo="coreydwillis/psycoopdx",
        flatpak_app_id="io.github.coreydwillis.PsyCoopDX",
        asset_suffix=".flatpak",
        match_titles=("psychonauts",),
        exclude_titles=("psychonauts 2", "psychonauts in the rhombus"),
        recommended_by_default=False,
        passes_game_dir_flag=True,
        badge="Early Preview",
    ),
    CompanionSpec(
        id="dcote-launcher",
        name="Dark Corners of the Earth Launcher",
        description=(
            "Native Linux enhancement launcher with widescreen, modern controller support, "
            "graphics fixes, and mod packs for Call of Cthulhu: Dark Corners of the Earth."
        ),
        github_repo="coreydwillis/DCotE-Launcher",
        flatpak_app_id="io.github.coreydwillis.DCoTELauncher",
        asset_suffix=".flatpak",
        match_titles=(
            "call of cthulhu dark corners of the earth",
            "dark corners of the earth",
            "dcote",
        ),
        recommended_by_default=True,
        passes_game_dir_flag=False,
    ),
)


def _normalize_title(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (title or "").lower()).strip()


def custom_companions_path() -> Path:
    return config_dir() / "companions.json"


def all_companions() -> list[CompanionSpec]:
    """Returns built-in companions plus any user-defined entries in companions.json."""
    items = list(BUILTIN_COMPANIONS)
    custom_file = custom_companions_path()
    if custom_file.is_file():
        try:
            raw = json.loads(custom_file.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                for entry in raw:
                    if not isinstance(entry, dict) or not entry.get("github_repo"):
                        continue
                    items.append(
                        CompanionSpec(
                            id=str(entry.get("id") or entry["github_repo"]),
                            name=str(entry.get("name") or entry["github_repo"]),
                            description=str(entry.get("description") or ""),
                            github_repo=str(entry["github_repo"]),
                            flatpak_app_id=str(entry.get("flatpak_app_id") or ""),
                            asset_suffix=str(entry.get("asset_suffix") or ".flatpak"),
                            match_titles=tuple(entry.get("match_titles") or ()),
                            exclude_titles=tuple(entry.get("exclude_titles") or ()),
                            match_product_ids=tuple(int(x) for x in (entry.get("match_product_ids") or ())),
                            recommended_by_default=bool(entry.get("recommended_by_default", True)),
                            passes_game_dir_flag=bool(entry.get("passes_game_dir_flag", False)),
                            website=str(entry.get("website") or ""),
                            badge=str(entry.get("badge") or ""),
                        )
                    )
        except (OSError, ValueError):
            pass
    return items


def find_companions_for_game(title: str, product_id: int = 0) -> list[CompanionSpec]:
    """Returns all matching recommended launchers/mods for a game."""
    norm = _normalize_title(title)
    matches: list[CompanionSpec] = []
    seen: set[str] = set()
    for spec in all_companions():
        if spec.id in seen:
            continue
        if product_id and product_id in spec.match_product_ids:
            matches.append(spec)
            seen.add(spec.id)
            continue
        if any(_normalize_title(ex) in norm for ex in spec.exclude_titles):
            continue
        for pat in spec.match_titles:
            norm_pat = _normalize_title(pat)
            if not norm_pat:
                continue
            if norm == norm_pat or norm_pat in norm:
                matches.append(spec)
                seen.add(spec.id)
                break
    return matches


def find_companion_for_game(title: str, product_id: int = 0) -> CompanionSpec | None:
    """Finds the primary matching recommended launcher/mod companion for a game."""
    matches = find_companions_for_game(title, product_id)
    return matches[0] if matches else None


def companion_versions_path() -> Path:
    return data_dir() / "companion_versions.json"


def _load_companion_versions() -> dict[str, str]:
    p = companion_versions_path()
    if not p.is_file():
        return {}
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            return {str(k): str(v) for k, v in raw.items()}
    except (OSError, ValueError):
        pass
    return {}


def record_companion_version(spec_id: str, tag: str) -> None:
    if not tag:
        return
    versions = _load_companion_versions()
    versions[spec_id] = tag
    _atomic_write_json(companion_versions_path(), versions)


def get_installed_companion_version(spec: CompanionSpec) -> str:
    """Returns the installed tag/version for a companion, or empty string if unknown."""
    saved = _load_companion_versions().get(spec.id, "")
    if saved:
        return saved
    if not spec.flatpak_app_id:
        return ""
    cmd = wrap_host_command(["flatpak", "info", "--show-version", spec.flatpak_app_id])
    try:
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, check=False)
        if res.returncode == 0 and res.stdout.strip():
            return res.stdout.strip()
    except OSError:
        pass
    return ""


def _version_tuple(tag: str) -> tuple[tuple[int, ...], int, str]:
    """Parses tags like 'v0.1.0-alpha.1' or '0.1.1' for reliable comparison."""
    clean = (tag or "").strip().lstrip("vV")
    if "-" in clean:
        base, pre = clean.split("-", 1)
        is_final = 0
    else:
        base, pre = clean, ""
        is_final = 1
    nums = tuple(int(p) for p in re.findall(r"[0-9]+", base)) or (0,)
    return (nums, is_final, pre.lower())


def is_version_outdated(installed: str, latest: str) -> bool:
    """Returns True when latest GitHub tag is newer than installed version."""
    if not latest:
        return False
    if not installed:
        return True
    if installed.strip().lstrip("vV").lower() == latest.strip().lstrip("vV").lower():
        return False
    inst_t = _version_tuple(installed)
    lat_t = _version_tuple(latest)
    # If base versions match and installed came from flatpak (no prerelease suffix),
    # treat equal base versions as up to date unless latest has a newer base version.
    if inst_t[0] == lat_t[0] and inst_t[1] == 1 and lat_t[1] == 0:
        return False
    return lat_t > inst_t


def check_companion_update(spec: CompanionSpec) -> tuple[bool, str, str]:
    """Returns (update_available, installed_version, latest_tag)."""
    installed = get_installed_companion_version(spec)
    latest_tag, _, _ = fetch_latest_companion_asset(spec)
    return is_version_outdated(installed, latest_tag), installed, latest_tag


_INSTALL_CACHE: dict[str, tuple[float, bool]] = {}
_INSTALL_CACHE_TTL = 30.0  # seconds


def invalidate_companion_cache(spec_id: str | None = None) -> None:
    if spec_id:
        _INSTALL_CACHE.pop(spec_id, None)
    else:
        _INSTALL_CACHE.clear()


def is_companion_installed(spec: CompanionSpec, force_refresh: bool = False) -> bool:
    if not spec.flatpak_app_id:
        return False
    now = time.monotonic()
    if not force_refresh and spec.id in _INSTALL_CACHE:
        ts, val = _INSTALL_CACHE[spec.id]
        if now - ts < _INSTALL_CACHE_TTL:
            return val
    cmd = wrap_host_command(["flatpak", "info", spec.flatpak_app_id])
    try:
        res = subprocess.run(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        found = res.returncode == 0
    except OSError:
        found = False
    _INSTALL_CACHE[spec.id] = (now, found)
    return found


def fetch_latest_companion_asset(spec: CompanionSpec) -> tuple[str, str, str]:
    """Returns (tag, filename, download_url) from the companion's GitHub Releases."""
    url = f"https://api.github.com/repos/{spec.github_repo}/releases?per_page=10"
    req = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"},
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        releases = json.loads(resp.read().decode("utf-8"))

    suffix = spec.asset_suffix.lower()
    for rel in releases:
        if rel.get("draft"):
            continue
        tag = str(rel.get("tag_name") or "")
        for asset in rel.get("assets") or []:
            name = str(asset.get("name") or "")
            dl = str(asset.get("browser_download_url") or "")
            if name.lower().endswith(suffix) and dl:
                return tag, name, dl

    raise RuntimeError(
        f"No downloadable '{spec.asset_suffix}' release asset found in {spec.github_repo}."
    )


def download_and_install_companion(
    spec: CompanionSpec,
    on_progress: Callable[[float, str], None] | None = None,
    on_log: Callable[[str], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> str:
    """Downloads the latest Flatpak release of a companion and installs it for the user."""
    if on_progress:
        on_progress(0.0, f"Checking latest {spec.name} release…")
    tag, filename, dl_url = fetch_latest_companion_asset(spec)
    if on_log:
        on_log(f"Downloading {spec.name} ({tag}): {filename}")

    # Download into ~/Games/GOG/Downloads (host-visible and writable under ~/Games:create,
    # avoiding rw permission on xdg-download).
    stage_parent = nebula_downloads_dir()
    stage_parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".nebula-companion-", dir=str(stage_parent)) as tmp:
        bundle_path = Path(tmp) / filename
        req = urllib.request.Request(dl_url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=30) as resp:
            total = int(resp.headers.get("Content-Length") or 0)
            done = 0
            with open(bundle_path, "wb") as out:
                while True:
                    if cancel_event and cancel_event.is_set():
                        raise RuntimeError("Companion install cancelled.")
                    chunk = resp.read(128 * 1024)
                    if not chunk:
                        break
                    out.write(chunk)
                    done += len(chunk)
                    if on_progress and total > 0:
                        on_progress(0.65 * (done / total), f"Downloading {spec.name}…")

        if on_progress:
            on_progress(0.75, f"Installing {spec.name}…")
        if on_log:
            on_log(f"Installing Flatpak bundle {filename}…")

        install_args = ["flatpak", "install", "--user", "-y", "--noninteractive"]
        if is_companion_installed(spec):
            install_args.append("--reinstall")
        install_args.append(str(bundle_path))
        cmd = wrap_host_command(install_args)
        proc = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            check=False,
        )
        if proc.stdout and on_log:
            for line in proc.stdout.splitlines():
                on_log(line)
        if proc.returncode != 0:
            detail = (proc.stdout or "").strip().splitlines()
            reason = detail[-1] if detail else f"flatpak exited {proc.returncode}"
            raise RuntimeError(f"Failed to install {spec.name}: {reason}")

    record_companion_version(spec.id, tag)
    invalidate_companion_cache(spec.id)
    if on_progress:
        on_progress(1.0, f"{spec.name} installed")
    return tag


def companion_prefs_path() -> Path:
    return config_dir() / "companion_prefs.json"


def _load_companion_prefs() -> dict[str, bool | str]:
    p = companion_prefs_path()
    if not p.is_file():
        return {}
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            out: dict[str, bool | str] = {}
            for k, v in raw.items():
                out[str(k)] = v if isinstance(v, (bool, str)) else bool(v)
            return out
    except (OSError, ValueError):
        pass
    return {}


def get_use_companion_on_play(
    game_key: str, default: bool = True, spec_id: str | None = None
) -> bool:
    prefs = _load_companion_prefs()
    val = prefs.get(game_key, default)
    if isinstance(val, str):
        if not val:
            return False
        return True if spec_id is None else (val == spec_id)
    return bool(val)


def set_use_companion_on_play(
    game_key: str, enabled: bool, spec_id: str | None = None
) -> None:
    prefs = _load_companion_prefs()
    if enabled and spec_id:
        prefs[game_key] = spec_id
    elif enabled:
        prefs[game_key] = True
    else:
        prefs[game_key] = False
    _atomic_write_json(companion_prefs_path(), prefs)


def should_launch_with_companion(
    title: str, game_key: str, product_id: int = 0
) -> CompanionSpec | None:
    """Returns the CompanionSpec if Play should launch it instead of the raw game."""
    specs = find_companions_for_game(title, product_id)
    if not specs:
        return None
    prefs = _load_companion_prefs()
    pref = prefs.get(game_key, True)
    if pref is False or pref == "":
        return None
    if isinstance(pref, str):
        for spec in specs:
            if spec.id == pref and is_companion_installed(spec):
                return spec
        return None
    for spec in specs:
        if spec.recommended_by_default and is_companion_installed(spec):
            return spec
    for spec in specs:
        if is_companion_installed(spec):
            return spec
    return None


def launch_companion(spec: CompanionSpec, game_dir: Path | None = None) -> subprocess.Popen:
    """Launches an installed companion Flatpak."""
    raw = ["flatpak", "run", spec.flatpak_app_id]
    if spec.passes_game_dir_flag and game_dir:
        raw.extend(["--game-dir", str(game_dir)])
    cmd = wrap_host_command(raw)
    return subprocess.Popen(cmd)
