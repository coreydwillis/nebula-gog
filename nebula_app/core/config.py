"""Configuration, XDG paths, and installed-game state persistence."""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

APP_DIR_NAME = "nebula"


def current_os() -> str:
    """Returns 'windows', 'macos', or 'linux'."""
    if sys.platform.startswith("win"):
        return "windows"
    if sys.platform == "darwin":
        return "macos"
    return "linux"


def config_dir() -> Path:
    if os.environ.get("XDG_CONFIG_HOME"):
        path = Path(os.environ["XDG_CONFIG_HOME"]) / APP_DIR_NAME
    elif current_os() == "windows":
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
        path = base / "Nebula"
    elif current_os() == "macos":
        path = Path.home() / "Library" / "Application Support" / "Nebula"
    else:
        path = Path.home() / ".config" / APP_DIR_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


def data_dir() -> Path:
    if os.environ.get("XDG_DATA_HOME"):
        path = Path(os.environ["XDG_DATA_HOME"]) / APP_DIR_NAME
    elif current_os() == "windows":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
        path = base / "Nebula"
    elif current_os() == "macos":
        path = Path.home() / "Library" / "Application Support" / "Nebula" / "Data"
    else:
        path = Path.home() / ".local" / "share" / APP_DIR_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


def cache_dir() -> Path:
    if os.environ.get("XDG_CACHE_HOME"):
        path = Path(os.environ["XDG_CACHE_HOME"]) / APP_DIR_NAME
    elif current_os() == "windows":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
        path = base / "Nebula" / "Cache"
    elif current_os() == "macos":
        path = Path.home() / "Library" / "Caches" / "Nebula"
    else:
        path = Path.home() / ".cache" / APP_DIR_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


def default_install_root() -> Path:
    return Path.home() / "Games" / "GOG"


def default_downloads_dir() -> Path:
    return Path.home() / "Downloads"


def nebula_downloads_dir() -> Path:
    """Host-writable downloads folder inside ~/Games/GOG (works with read-only xdg-download)."""
    path = default_install_root() / "Downloads"
    path.mkdir(parents=True, exist_ok=True)
    return path


def default_offline_installers_dir() -> Path:
    """Default folder for GOG offline installers inside ~/Games/GOG."""
    path = default_install_root() / "Offline Installers"
    path.mkdir(parents=True, exist_ok=True)
    return path


def proton_tools_dir() -> Path:
    """Host-visible Proton tools folder (inside ~/Games/GOG so Flatpak host-spawn works)."""
    path = default_install_root() / "Proton"
    path.mkdir(parents=True, exist_ok=True)
    return path


def icons_cache_dir() -> Path:
    path = cache_dir() / "icons"
    path.mkdir(parents=True, exist_ok=True)
    return path


def covers_cache_dir() -> Path:
    path = cache_dir() / "covers"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _atomic_write_json(path: Path, payload: Any, mode: int | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2, sort_keys=True)
            handle.write("\n")
        if mode is not None:
            os.chmod(tmp_name, mode)
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


DEFAULT_DETAILS_COLUMNS: list[str] = ["genre", "platform", "status"]
ALL_DETAILS_COLUMNS: tuple[tuple[str, str], ...] = (
    ("genre", "Genre"),
    ("platform", "Platform"),
    ("status", "Status"),
    ("rating", "Rating"),
    ("playtime", "Playtime"),
    ("tags", "Tags"),
    ("version", "Version"),
    ("location", "Location"),
)

DEFAULT_CONFIG: dict[str, Any] = {
    "install_root": str(default_install_root()),
    "library_dir": "",
    "sync_folder": "",
    "default_runner": "newest-proton",
    "create_desktop_shortcut": True,
    "auto_fetch_bonus_content": False,
    "auto_cloud_sync": True,
    "enable_comet": True,
    "comet_user_configured": False,
    "enable_notifications": True,
    "user_status": "online",
    "check_updates_on_start": True,
    "onboarding_completed": False,
    "theme": "system",
    "view_mode": "grid",
    "card_size": "medium",
    "thumbnail_size": 220,
    "details_columns": list(DEFAULT_DETAILS_COLUMNS),
    "sort_by": "installed",
    "show_cover_art": True,
    "show_badges": True,
    "macos_metal_compat": True,
    "macos_metal_hud": False,
    "use_modern_dosbox": True,
}


def config_path() -> Path:
    return config_dir() / "config.json"


def load_config() -> dict[str, Any]:
    cfg = dict(DEFAULT_CONFIG)
    path = config_path()
    if path.is_file():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                cfg.update(loaded)
                # One-time migration: earlier builds saved enable_comet=False by default.
                # Enable Comet by default unless the user explicitly toggled it.
                if not loaded.get("comet_user_configured") and loaded.get("enable_comet") is False:
                    cfg["enable_comet"] = True
                    cfg["comet_user_configured"] = True
                    try:
                        save_config(cfg)
                    except OSError:
                        pass
        except (OSError, ValueError):
            pass
    old_default = str(default_install_root() / "Downloads")
    if not cfg.get("library_dir"):
        cfg["library_dir"] = str(default_offline_installers_dir())
    elif cfg.get("library_dir") == old_default:
        # Migrate the old automatic default if it has no offline installers yet.
        old_path = Path(old_default)
        try:
            has_files = old_path.is_dir() and any(old_path.iterdir())
        except OSError:
            has_files = False
        if not has_files:
            cfg["library_dir"] = str(default_offline_installers_dir())
    return cfg


def save_config(cfg: dict[str, Any]) -> None:
    _atomic_write_json(config_path(), cfg)


def state_path() -> Path:
    return data_dir() / "installed.json"


def load_installed_games() -> dict[str, dict[str, Any]]:
    """Returns mapping of game_key -> install metadata dict."""
    path = state_path()
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    except (OSError, ValueError):
        pass
    return {}


def save_installed_games(games: dict[str, dict[str, Any]]) -> None:
    _atomic_write_json(state_path(), games)


def record_installed_game(game_key: str, entry: dict[str, Any]) -> None:
    games = load_installed_games()
    games[game_key] = entry
    save_installed_games(games)


def remove_installed_game(game_key: str) -> None:
    games = load_installed_games()
    if game_key in games:
        del games[game_key]
        save_installed_games(games)


def reset_all_data() -> None:
    """Resets Nebula configuration, cached accounts/tokens, local metadata, and caches to defaults.

    Installed game folders on disk (e.g. ~/Games/GOG) are left untouched.
    """
    for folder in (config_dir(), data_dir(), cache_dir()):
        if not folder.is_dir():
            continue
        for child in list(folder.iterdir()):
            try:
                if child.is_dir():
                    shutil.rmtree(child, ignore_errors=True)
                else:
                    child.unlink(missing_ok=True)
            except OSError:
                pass
