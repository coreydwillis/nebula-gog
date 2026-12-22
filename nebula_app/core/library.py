"""Unified game library combining installed games, local installers, and GOG account."""
from __future__ import annotations

import json
import os
import platform
import plistlib
import re
import shutil
import struct
import sys
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .config import (
    _atomic_write_json,
    cache_dir,
    covers_cache_dir,
    load_installed_games,
    record_installed_game,
    remove_installed_game,
)
from .gog_auth import RemoteGame
from .playtime import load_all_playtime
from .shortcut import remove_shortcut
from .tags import load_all_tags
from .user_data import load_all_user_meta


@dataclass
class GameEntry:
    key: str
    title: str
    product_id: int = 0
    version: str = ""
    category: str = ""
    works_on_linux: bool = False
    works_on_windows: bool = False
    works_on_mac: bool = False
    installed: bool = False
    install_dir: str = ""
    runner_kind: str = "native"
    runner_path: str = ""
    icon_path: str = ""
    cover_url: str = ""
    local_installers: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    rating: int = 0
    notes: str = ""
    hidden: bool = False
    custom_cover: str = ""
    launch_args: str = ""
    env_vars: str = ""
    playtime_seconds: int = 0
    last_played: float = 0.0
    mac_arch: str = ""
    mac_compat_warning: str = ""
    is_dosbox: bool = False

    @property
    def has_local_linux(self) -> bool:
        return any(p.lower().endswith(".sh") for p in self.local_installers)

    @property
    def has_local_windows(self) -> bool:
        return any(p.lower().endswith(".exe") for p in self.local_installers)


def make_game_key(title: str, product_id: int = 0) -> str:
    if product_id:
        return f"gog-{product_id}"
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    return f"local-{slug or 'game'}"


def _pretty_title(path: Path) -> str:
    stem = path.stem
    stem = re.sub(r"^(gog_|setup_)", "", stem, flags=re.IGNORECASE)
    # Check each suffix token once; overlapping repeated regex groups can stall
    # library scanning on installer names containing long numeric sequences.
    parts = stem.split("_")
    suffix = re.compile(r"(?:v?[0-9][0-9.-]*|\((?:32|64)bit\)|\([0-9]+\)|gog)", re.IGNORECASE)
    end = len(parts)
    while end > 1 and suffix.fullmatch(parts[end - 1]):
        end -= 1
    stem = "_".join(parts[:end])
    return stem.replace("_", " ").strip().title() or path.stem


def _parse_macho_archs(exe_path: Path) -> set[str]:
    """Reads Mach-O header magic/cputype from a macOS executable without spawning tools."""
    archs: set[str] = set()
    try:
        data = exe_path.read_bytes()[:512]
    except OSError:
        return archs
    if len(data) < 8:
        return archs
    magic_be = struct.unpack(">I", data[:4])[0]
    magic_le = struct.unpack("<I", data[:4])[0]

    def _cpu_name(cputype: int) -> str:
        if cputype == 0x0100000C:
            return "arm64"
        if cputype == 0x01000007:
            return "x86_64"
        if cputype in (0x00000007, 0x00000012):
            return "32bit"
        return ""

    if magic_be == 0xCAFEBABE:
        nfat = min(struct.unpack(">I", data[4:8])[0], 16)
        for i in range(nfat):
            off = 8 + i * 20
            if off + 4 > len(data):
                break
            cpu = struct.unpack(">I", data[off : off + 4])[0]
            name = _cpu_name(cpu)
            if name:
                archs.add(name)
    elif magic_le in (0xFEEDFACE, 0xFEEDFACF):
        cpu = struct.unpack("<I", data[4:8])[0]
        name = _cpu_name(cpu) or ("32bit" if magic_le == 0xFEEDFACE else "")
        if name:
            archs.add(name)
    elif magic_be in (0xFEEDFACE, 0xFEEDFACF):
        cpu = struct.unpack(">I", data[4:8])[0]
        name = _cpu_name(cpu) or ("32bit" if magic_be == 0xFEEDFACE else "")
        if name:
            archs.add(name)
    return archs


def detect_macos_app_arch(app_or_dir: Path) -> tuple[str, str]:
    """Detects macOS .app binary architecture and macOS 28+ compatibility warning."""
    app = app_or_dir
    if app.suffix.lower() != ".app" and app.is_dir():
        apps = sorted(p for p in app.glob("*.app") if p.is_dir())
        if not apps:
            return ("", "")
        app = apps[0]
    if not (app / "Contents/MacOS").is_dir():
        return ("", "")

    exe_path: Path | None = None
    plist_path = app / "Contents/Info.plist"
    if plist_path.is_file():
        try:
            with plist_path.open("rb") as fh:
                info = plistlib.load(fh)
            exe_name = str(info.get("CFBundleExecutable") or "")
            if exe_name:
                cand = app / "Contents/MacOS" / exe_name
                if cand.is_file():
                    exe_path = cand
        except Exception:
            pass
    if exe_path is None:
        files = sorted(p for p in (app / "Contents/MacOS").iterdir() if p.is_file())
        if files:
            exe_path = files[0]
    if exe_path is None:
        return ("", "")

    archs = _parse_macho_archs(exe_path)
    if "arm64" in archs and "x86_64" in archs:
        return ("universal", "")
    if "arm64" in archs:
        return ("arm64", "")
    if "x86_64" in archs:
        return (
            "intel64",
            "Intel-only (x86_64 / Rosetta 2): no native Apple Silicon binary; will stop running when Rosetta 2 is removed in macOS 28.",
        )
    if "32bit" in archs:
        return (
            "32bit",
            "32-bit macOS app: incompatible with modern macOS (and macOS 28+). Consider running the Windows version via Wine + Metal Compatibility.",
        )
    return ("", "")


def scan_local_installers(folder: Path) -> list[Path]:
    """Finds GOG .sh and .exe installers in a folder (up to 2 levels deep)."""
    if not folder or not folder.is_dir():
        return []
    found: list[Path] = []
    for p in folder.iterdir():
        if p.is_file() and p.suffix.lower() in (".sh", ".exe"):
            found.append(p)
        elif p.is_dir() and not p.name.startswith("."):
            for child in p.iterdir():
                if child.is_file() and child.suffix.lower() in (".sh", ".exe"):
                    found.append(child)
    return sorted(found)


def build_library(
    library_dir: str = "",
    remote_games: list[RemoteGame] | None = None,
) -> list[GameEntry]:
    """Merges installed games, local installers, and signed-in GOG account games."""
    by_key: dict[str, GameEntry] = {}
    by_title: dict[str, str] = {}

    def _norm(title: str) -> str:
        return re.sub(r"[^a-z0-9]+", "", title.lower())

    # 1. Signed-in GOG account games
    for rg in remote_games or []:
        key = make_game_key(rg.title, rg.product_id)
        entry = GameEntry(
            key=key,
            title=rg.title,
            product_id=rg.product_id,
            category=rg.category,
            works_on_linux=rg.works_on_linux,
            works_on_windows=rg.works_on_windows,
            works_on_mac=rg.works_on_mac,
            cover_url=rg.cover_url,
        )
        by_key[key] = entry
        by_title[_norm(rg.title)] = key

    # 2. Installed games from local state
    for key, rec in load_installed_games().items():
        install_dir = str(rec.get("install_dir") or "")
        if not install_dir or not Path(install_dir).is_dir():
            continue
        title = str(rec.get("title") or key)
        pid = int(rec.get("product_id") or 0)
        target_key = key
        if key not in by_key and _norm(title) in by_title:
            target_key = by_title[_norm(title)]
        entry = by_key.get(target_key)
        if not entry:
            entry = GameEntry(key=target_key, title=title, product_id=pid)
            by_key[target_key] = entry
            by_title[_norm(title)] = target_key
        entry.installed = True
        entry.install_dir = install_dir
        entry.version = str(rec.get("version") or entry.version)
        entry.runner_kind = str(rec.get("runner_kind") or "native")
        entry.runner_path = str(rec.get("runner_path") or "")
        if entry.runner_kind == "native":
            if sys.platform.startswith("linux"):
                entry.works_on_linux = True
            elif os.name == "nt":
                entry.works_on_windows = True
            elif sys.platform == "darwin":
                entry.works_on_mac = True
        else:
            entry.works_on_windows = True
        icon = Path(install_dir) / "support" / "icon.png"
        if icon.is_file():
            entry.icon_path = str(icon)

    # 3. Local offline installers in library_dir
    if library_dir:
        for inst in scan_local_installers(Path(library_dir)):
            title = _pretty_title(inst)
            norm = _norm(title)
            target_key = by_title.get(norm)
            if not target_key:
                target_key = make_game_key(title)
                entry = GameEntry(key=target_key, title=title)
                by_key[target_key] = entry
                by_title[norm] = target_key
            else:
                entry = by_key[target_key]
            if str(inst) not in entry.local_installers:
                entry.local_installers.append(str(inst))
            if inst.suffix.lower() == ".sh":
                entry.works_on_linux = True
            elif inst.suffix.lower() == ".exe":
                entry.works_on_windows = True

    # 4. macOS native .app bundles in /Applications, ~/Applications, and ~/Games
    if platform.system() == "Darwin":
        app_dirs = [Path("/Applications"), Path.home() / "Applications", Path.home() / "Games"]
        discovered_apps: list[Path] = []
        for root in app_dirs:
            if not root.is_dir():
                continue
            try:
                for child in root.iterdir():
                    if child.suffix.lower() == ".app" and child.is_dir():
                        discovered_apps.append(child)
                    elif child.is_dir() and root.name == "Games" and not child.name.startswith("."):
                        for sub in child.iterdir():
                            if sub.suffix.lower() == ".app" and sub.is_dir():
                                discovered_apps.append(sub)
            except OSError:
                continue
        for app in discovered_apps:
            app_norm = _norm(app.stem)
            if not app_norm:
                continue
            target_key = by_title.get(app_norm)
            if not target_key and len(app_norm) >= 4:
                for k_norm, k_key in by_title.items():
                    cand_entry = by_key.get(k_key)
                    if cand_entry and cand_entry.works_on_mac and (k_norm.startswith(app_norm) or app_norm.startswith(k_norm)):
                        target_key = k_key
                        break
            if target_key:
                entry = by_key[target_key]
                if not entry.installed:
                    entry.installed = True
                    entry.install_dir = str(app)
                    entry.runner_kind = "native"
                    entry.works_on_mac = True
                if not entry.mac_arch:
                    entry.mac_arch, entry.mac_compat_warning = detect_macos_app_arch(app)
        for entry in by_key.values():
            if entry.installed and entry.install_dir and not entry.mac_arch:
                entry.mac_arch, entry.mac_compat_warning = detect_macos_app_arch(Path(entry.install_dir))

    # 5. Windows native GOG installs (Registry + C:\GOG Games / ~/Games/GOG goggame-*.info)
    if platform.system() == "Windows":
        win_found: list[tuple[int, str, Path, str]] = []
        try:
            import winreg

            for root_hive, subkey in (
                (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\GOG.com\Games"),
                (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\GOG.com\Games"),
                (winreg.HKEY_CURRENT_USER, r"SOFTWARE\GOG.com\Games"),
            ):
                try:
                    with winreg.OpenKey(root_hive, subkey) as games_key:
                        idx = 0
                        while True:
                            try:
                                pid_name = winreg.EnumKey(games_key, idx)
                            except OSError:
                                break
                            idx += 1
                            try:
                                with winreg.OpenKey(games_key, pid_name) as gk:
                                    gpath, _ = winreg.QueryValueEx(gk, "path")
                                    try:
                                        gname, _ = winreg.QueryValueEx(gk, "gameName")
                                    except OSError:
                                        gname = ""
                                    try:
                                        gver, _ = winreg.QueryValueEx(gk, "ver")
                                    except OSError:
                                        gver = ""
                                if gpath and Path(str(gpath)).is_dir():
                                    pid_int = int(pid_name) if pid_name.isdigit() else 0
                                    win_found.append((pid_int, str(gname or ""), Path(str(gpath)), str(gver or "")))
                            except OSError:
                                continue
                except OSError:
                    continue
        except ImportError:
            pass

        for scan_root in (Path(r"C:\GOG Games"), Path.home() / "Games" / "GOG"):
            if not scan_root.is_dir():
                continue
            try:
                for child in scan_root.iterdir():
                    if not child.is_dir():
                        continue
                    for info_file in child.glob("goggame-*.info"):
                        try:
                            raw = json.loads(info_file.read_text(encoding="utf-8-sig"))
                            pid_str = str(raw.get("gameId") or "").strip()
                            pid_int = int(pid_str) if pid_str.isdigit() else 0
                            gname = str(raw.get("name") or child.name)
                            win_found.append((pid_int, gname, child, ""))
                        except (OSError, ValueError):
                            continue
            except OSError:
                continue

        for pid_int, gname, gpath, gver in win_found:
            target_key = f"gog-{pid_int}" if pid_int and f"gog-{pid_int}" in by_key else None
            if not target_key and gname:
                target_key = by_title.get(_norm(gname))
            if target_key and target_key in by_key:
                entry = by_key[target_key]
                if not entry.installed:
                    entry.installed = True
                    entry.install_dir = str(gpath)
                    entry.runner_kind = "native"
                    entry.works_on_windows = True
                if gver and not entry.version:
                    entry.version = gver

    from .dosbox import detect_dosbox_game

    for entry in by_key.values():
        if entry.installed and entry.install_dir and not entry.is_dosbox:
            entry.is_dosbox = bool(detect_dosbox_game(Path(entry.install_dir)).get("is_dosbox"))

    tags_map = load_all_tags()
    meta_map = load_all_user_meta()
    playtime_map = load_all_playtime()
    for key, entry in by_key.items():
        entry.tags = list(tags_map.get(key, []))
        um = meta_map.get(key)
        if um:
            entry.rating = um.rating
            entry.notes = um.notes
            entry.hidden = um.hidden
            entry.custom_cover = um.custom_cover
            entry.launch_args = um.launch_args
            entry.env_vars = um.env_vars
        pt, lp = playtime_map.get(key, (0, 0.0))
        entry.playtime_seconds = pt
        entry.last_played = lp

    return sorted(by_key.values(), key=lambda g: (not g.installed, g.title.lower()))


def save_install_record(
    title: str,
    install_dir: Path,
    version: str = "",
    product_id: int = 0,
    runner_kind: str = "native",
    runner_path: str = "",
    exe_relpath: str = "",
) -> str:
    key = make_game_key(title, product_id)
    record_installed_game(
        key,
        {
            "title": title,
            "product_id": product_id,
            "version": version,
            "install_dir": str(install_dir),
            "runner_kind": runner_kind,
            "runner_path": runner_path,
            "exe_relpath": exe_relpath,
        },
    )
    return key


def uninstall_game(entry: GameEntry) -> None:
    if entry.install_dir:
        target = Path(entry.install_dir).resolve()
        # Safety guard against deleting home, filesystem root, or Windows drive roots
        if (
            target != target.parent
            and target not in (Path("/"), Path.home().resolve())
            and target.is_dir()
        ):
            shutil.rmtree(target)
    remove_shortcut(entry.key)
    remove_installed_game(entry.key)


def library_cache_path(*, user_id: str | None = None) -> Path:
    from .gog_auth import load_tokens

    if user_id is None:
        tok = load_tokens()
        user_id = tok.user_id if tok else ""
    if user_id:
        safe_uid = re.sub(r"[^a-zA-Z0-9_-]+", "", user_id)
        if safe_uid:
            return cache_dir() / f"library_cache_{safe_uid}.json"
    return cache_dir() / "library_cache.json"


def load_cached_remote_games() -> list[RemoteGame]:
    """Loads the last synced GOG account library from disk for instant startup."""
    from .gog_auth import load_tokens
    tokens = load_tokens()
    if tokens and not tokens.user_id:
        return []
    path = library_cache_path()
    if not path.is_file():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(raw, list):
            out = []
            for item in raw:
                if isinstance(item, dict):
                    rg = RemoteGame.from_dict(item)
                    if rg:
                        out.append(rg)
            return out
    except (OSError, ValueError):
        pass
    return []


def save_cached_remote_games(games: list[RemoteGame], *, user_id: str | None = None) -> None:
    if user_id == "":
        return
    _atomic_write_json(library_cache_path(user_id=user_id), [g.to_dict() for g in games])


def clear_cached_remote_games() -> None:
    p = library_cache_path()
    if p.exists():
        p.unlink()


def cached_cover_path(entry: GameEntry) -> Path | None:
    """Returns local cover/icon path immediately if already on disk (no network)."""
    if entry.custom_cover and Path(entry.custom_cover).is_file():
        return Path(entry.custom_cover)
    if entry.icon_path and Path(entry.icon_path).is_file():
        return Path(entry.icon_path)
    if not entry.cover_url:
        return None
    dest = covers_cache_dir() / f"{entry.key}.jpg"
    return dest if dest.is_file() and dest.stat().st_size > 0 else None


def fetch_cached_cover(entry: GameEntry) -> Path | None:
    """Downloads and caches a game's cover art if available."""
    existing = cached_cover_path(entry)
    if existing:
        return existing
    if not entry.cover_url:
        return None
    dest = covers_cache_dir() / f"{entry.key}.jpg"
    tmp = dest.with_suffix(".jpg.tmp")
    try:
        req = urllib.request.Request(
            entry.cover_url,
            headers={"User-Agent": "Nebula/0.1 (Linux)"},
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = resp.read()
        if not data:
            return None
        tmp.write_bytes(data)
        os.replace(tmp, dest)
        return dest
    except Exception:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        return None
