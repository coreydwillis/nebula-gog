"""Steam non-Steam shortcut exporter (binary shortcuts.vdf + grid artwork).

Supports Linux (native Steam, SteamOS/Bazzite, Flatpak Steam), macOS, and Windows.
"""
from __future__ import annotations

import os
import shutil
import struct
import sys
import tempfile
import zlib
from pathlib import Path
from typing import Any

from .. import APP_ID
from .config import covers_cache_dir, current_os

_TYPE_DICT = 0x00
_TYPE_STRING = 0x01
_TYPE_INT32 = 0x02
_TYPE_END = 0x08

_NEBULA_TAG = "Nebula"


def _read_cstring(buf: bytes, pos: int) -> tuple[str, int]:
    end = buf.index(0, pos)
    return buf[pos:end].decode("utf-8", errors="replace"), end + 1


def parse_binary_vdf(data: bytes) -> dict[str, Any]:
    """Parses a Steam binary VDF (shortcuts.vdf) into nested Python dicts."""
    if not data:
        return {"shortcuts": {}}

    def _parse_map(pos: int) -> tuple[dict[str, Any], int]:
        out: dict[str, Any] = {}
        n = len(data)
        while pos < n:
            t = data[pos]
            pos += 1
            if t == _TYPE_END:
                break
            key, pos = _read_cstring(data, pos)
            if t == _TYPE_DICT:
                val, pos = _parse_map(pos)
                out[key] = val
            elif t == _TYPE_STRING:
                val, pos = _read_cstring(data, pos)
                out[key] = val
            elif t == _TYPE_INT32:
                if pos + 4 > n:
                    break
                (val,) = struct.unpack_from("<I", data, pos)
                pos += 4
                out[key] = val
            else:
                # Unknown type byte; abort map gracefully rather than corrupting state.
                break
        return out, pos

    root, _ = _parse_map(0)
    if "shortcuts" not in root or not isinstance(root["shortcuts"], dict):
        return {"shortcuts": {}}
    return root


def encode_binary_vdf(root: dict[str, Any]) -> bytes:
    """Serializes a nested Python dict into Steam binary VDF format."""
    chunks: list[bytes] = []

    def _emit_map(mapping: dict[str, Any]) -> None:
        for key, val in mapping.items():
            kbytes = str(key).encode("utf-8") + b"\x00"
            if isinstance(val, dict):
                chunks.append(bytes([_TYPE_DICT]) + kbytes)
                _emit_map(val)
            elif isinstance(val, int) and not isinstance(val, bool):
                chunks.append(bytes([_TYPE_INT32]) + kbytes + struct.pack("<I", val & 0xFFFFFFFF))
            else:
                sbytes = str(val).encode("utf-8") + b"\x00"
                chunks.append(bytes([_TYPE_STRING]) + kbytes + sbytes)
        chunks.append(bytes([_TYPE_END]))

    _emit_map(root)
    return b"".join(chunks)


def compute_steam_appid(exe: str, app_name: str) -> int:
    """Computes the 32-bit unsigned Steam non-Steam shortcut AppID used for grid art."""
    raw = (exe + app_name).encode("utf-8")
    return (zlib.crc32(raw) & 0xFFFFFFFF) | 0x80000000


def discover_steam_userdata_configs() -> list[Path]:
    """Returns all Steam userdata/<id>/config directories found on this machine."""
    os_name = current_os()
    candidates: list[Path] = []
    if os_name == "windows":
        pf86 = Path(os.environ.get("PROGRAMFILES(X86)") or r"C:\Program Files (x86)")
        local = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
        candidates.extend([pf86 / "Steam" / "userdata", local / "Steam" / "userdata"])
    elif os_name == "macos":
        candidates.append(Path.home() / "Library" / "Application Support" / "Steam" / "userdata")
    else:
        candidates.extend([
            Path.home() / ".local" / "share" / "Steam" / "userdata",
            Path.home() / ".steam" / "steam" / "userdata",
            Path.home() / ".var" / "app" / "com.valvesoftware.Steam" / ".local" / "share" / "Steam" / "userdata",
        ])

    configs: list[Path] = []
    seen: set[str] = set()
    for base in candidates:
        if not base.is_dir():
            continue
        try:
            for user_dir in sorted(base.iterdir()):
                if not user_dir.is_dir() or not user_dir.name.isdigit() or user_dir.name == "0":
                    continue
                cfg_dir = user_dir / "config"
                real = str(cfg_dir.resolve()) if cfg_dir.exists() else str(cfg_dir)
                if real in seen:
                    continue
                seen.add(real)
                cfg_dir.mkdir(parents=True, exist_ok=True)
                configs.append(cfg_dir)
        except OSError:
            continue
    return configs


def _sanitize_vdf_arg(value: str) -> str:
    """Strips control chars and quotes so values interpolated into LaunchOptions cannot inject flags."""
    cleaned = value.replace("\x00", "").replace("\r", " ").replace("\n", " ")
    return cleaned.replace("\\", "\\\\").replace('"', "'")


def _build_launch_spec(game_key: str, title: str, install_dir: Path, product_id: int = 0) -> tuple[str, str, str]:
    """Returns (Exe, StartDir, LaunchOptions) for Steam shortcuts.vdf."""
    os_name = current_os()
    safe_key = _sanitize_vdf_arg(game_key)
    safe_dir = _sanitize_vdf_arg(str(install_dir))
    if os_name == "linux":
        if Path("/.flatpak-info").is_file():
            exe = '"/usr/bin/flatpak"'
            launch_opts = f'run {APP_ID} --launch "{safe_key}"'
            start_dir = f'"{safe_dir}"'
            return exe, start_dir, launch_opts
        nebula_bin = shutil.which("nebula")
        if nebula_bin:
            return f'"{nebula_bin}"', f'"{safe_dir}"', f'--launch "{safe_key}"'
        return f'"{sys.executable}"', f'"{safe_dir}"', f'-m nebula_app --launch "{safe_key}"'

    # macOS & Windows: launch via Nebula's shared cli_bridge with --wait so playtime & cloud sync run.
    # Steam sets no PYTHONPATH, so StartDir must be the folder that contains the nebula_app
    # package (`python -m` puts the working directory on sys.path). The runner always starts
    # the game itself with an explicit cwd, so the game folder is not needed here.
    py = sys.executable or ("python.exe" if os_name == "windows" else "python3")
    # StartDir is a plain path field (not parsed as arguments), so it is quoted but not escaped.
    safe_core = str(_package_root()).replace('"', "")
    safe_title = _sanitize_vdf_arg(title)
    launch_opts = (
        f'-m nebula_app.core.cli_bridge launch "{safe_key}" "{safe_dir}" '
        f'--product-id {int(product_id or 0)} --game-title "{safe_title}" --wait'
    )
    return f'"{py}"', f'"{safe_core}"', launch_opts


def _package_root() -> Path:
    """Returns the directory that contains the nebula_app package (e.g. <AppDir>\\core on Windows)."""
    return Path(__file__).resolve().parent.parent.parent


def _find_cached_cover(game_key: str, product_id: int = 0, install_dir: Path | None = None) -> Path | None:
    cache = covers_cache_dir()
    candidates: list[Path] = []
    if product_id:
        for ext in (".jpg", ".png", ".webp"):
            candidates.append(cache / f"gog-{product_id}{ext}")
            candidates.append(cache / f"{product_id}{ext}")
    for ext in (".jpg", ".png", ".webp"):
        candidates.append(cache / f"{game_key}{ext}")
    if install_dir:
        candidates.append(Path(install_dir) / "support" / "icon.png")
    for p in candidates:
        if p.is_file():
            return p
    return None


def _atomic_write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_file():
        bak = path.with_suffix(path.suffix + ".nebula.bak")
        try:
            shutil.copy2(path, bak)
        except OSError:
            pass
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _matches_shortcut(entry: dict[str, Any], game_key: str, title: str) -> bool:
    if not isinstance(entry, dict):
        return False
    launch_opts = str(entry.get("LaunchOptions") or "")
    if game_key and f'"{game_key}"' in launch_opts:
        return True
    tags = entry.get("tags")
    has_nebula_tag = isinstance(tags, dict) and _NEBULA_TAG in tags.values()
    if has_nebula_tag and str(entry.get("AppName") or entry.get("appname") or "").strip().lower() == title.strip().lower():
        return True
    return False


def is_steam_shortcut_installed(
    game_key: str,
    title: str,
    config_dirs: list[Path] | None = None,
) -> bool:
    dirs = config_dirs if config_dirs is not None else discover_steam_userdata_configs()
    for cfg_dir in dirs:
        vdf_path = cfg_dir / "shortcuts.vdf"
        if not vdf_path.is_file():
            continue
        try:
            parsed = parse_binary_vdf(vdf_path.read_bytes())
        except Exception:
            continue
        for entry in parsed.get("shortcuts", {}).values():
            if _matches_shortcut(entry, game_key, title):
                return True
    return False


def add_steam_shortcut(
    game_key: str,
    title: str,
    install_dir: str | Path,
    *,
    product_id: int = 0,
    cover_path: str | Path | None = None,
    config_dirs: list[Path] | None = None,
) -> dict[str, Any]:
    """Adds (or updates) a non-Steam shortcut and grid cover art across Steam userdata dirs."""
    if not str(install_dir or "").strip():
        return {
            "ok": False,
            "added": False,
            "count": 0,
            "message": "Install directory is missing for this game.",
        }
    dirs = config_dirs if config_dirs is not None else discover_steam_userdata_configs()
    if not dirs:
        return {
            "ok": False,
            "added": False,
            "count": 0,
            "message": "No Steam userdata folder found. Launch Steam once first, then try again.",
        }

    inst_path = Path(install_dir)
    exe, start_dir, launch_opts = _build_launch_spec(game_key, title, inst_path, product_id=product_id)
    appid = compute_steam_appid(exe, title)
    cover = Path(cover_path) if cover_path and Path(cover_path).is_file() else _find_cached_cover(game_key, product_id, inst_path)
    icon_str = str(cover) if cover else ""

    updated = 0
    for cfg_dir in dirs:
        vdf_path = cfg_dir / "shortcuts.vdf"
        parsed = parse_binary_vdf(vdf_path.read_bytes()) if vdf_path.is_file() else {"shortcuts": {}}
        shortcuts = parsed.get("shortcuts", {})
        # Remove any previous Nebula entry for this game before inserting fresh
        kept: list[dict[str, Any]] = [
            entry for entry in shortcuts.values()
            if isinstance(entry, dict) and not _matches_shortcut(entry, game_key, title)
        ]
        new_entry: dict[str, Any] = {
            "appid": appid,
            "AppName": title,
            "Exe": exe,
            "StartDir": start_dir,
            "icon": icon_str,
            "ShortcutPath": "",
            "LaunchOptions": launch_opts,
            "IsHidden": 0,
            "AllowDesktopConfig": 1,
            "AllowOverlay": 1,
            "OpenVR": 0,
            "Devkit": 0,
            "DevkitGameID": "",
            "DevkitOverrideAppID": 0,
            "LastPlayTime": 0,
            "FlatpakAppID": "",
            "tags": {"0": _NEBULA_TAG},
        }
        kept.append(new_entry)
        reindexed = {str(i): item for i, item in enumerate(kept)}
        _atomic_write_bytes(vdf_path, encode_binary_vdf({"shortcuts": reindexed}))
        updated += 1

        # Copy cover art into Steam's grid folder so Big Picture / Gaming Mode shows artwork.
        if cover and cover.is_file():
            grid_dir = cfg_dir / "grid"
            grid_dir.mkdir(parents=True, exist_ok=True)
            ext = cover.suffix.lower() if cover.suffix.lower() in (".jpg", ".jpeg", ".png") else ".jpg"
            for suffix in (f"{appid}{ext}", f"{appid}p{ext}", f"{appid}_hero{ext}"):
                try:
                    shutil.copy2(cover, grid_dir / suffix)
                except OSError:
                    pass

    return {
        "ok": True,
        "added": True,
        "appid": appid,
        "count": updated,
        "message": f"Added {title} to Steam ({updated} profile{'s' if updated != 1 else ''}). Restart Steam to see it in your library.",
    }


def remove_steam_shortcut(
    game_key: str,
    title: str,
    *,
    config_dirs: list[Path] | None = None,
) -> dict[str, Any]:
    """Removes a Nebula-managed non-Steam shortcut from all Steam userdata dirs."""
    dirs = config_dirs if config_dirs is not None else discover_steam_userdata_configs()
    removed = 0
    for cfg_dir in dirs:
        vdf_path = cfg_dir / "shortcuts.vdf"
        if not vdf_path.is_file():
            continue
        parsed = parse_binary_vdf(vdf_path.read_bytes())
        shortcuts = parsed.get("shortcuts", {})
        kept: list[dict[str, Any]] = []
        changed = False
        for entry in shortcuts.values():
            if isinstance(entry, dict) and _matches_shortcut(entry, game_key, title):
                changed = True
                appid = entry.get("appid")
                if isinstance(appid, int):
                    grid_dir = cfg_dir / "grid"
                    for ext in (".jpg", ".jpeg", ".png"):
                        for suffix in (f"{appid}{ext}", f"{appid}p{ext}", f"{appid}_hero{ext}"):
                            p = grid_dir / suffix
                            if p.is_file():
                                try:
                                    p.unlink()
                                except OSError:
                                    pass
            elif isinstance(entry, dict):
                kept.append(entry)
        if changed:
            reindexed = {str(i): item for i, item in enumerate(kept)}
            _atomic_write_bytes(vdf_path, encode_binary_vdf({"shortcuts": reindexed}))
            removed += 1

    return {
        "ok": True,
        "added": False,
        "count": removed,
        "message": f"Removed {title} from Steam." if removed else f"{title} was not in Steam.",
    }
