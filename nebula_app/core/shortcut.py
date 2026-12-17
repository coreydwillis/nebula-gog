"""Freedesktop .desktop shortcut creation and removal for installed GOG games."""
from __future__ import annotations

import os
import re
import shutil
from pathlib import Path

from .config import icons_cache_dir


def _slug(key: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9._-]+", "-", key).strip("-")
    return safe or "game"


def shortcut_path(game_key: str) -> Path:
    base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    return base / "applications" / f"nebula-{_slug(game_key)}.desktop"


def escape_exec_arg(path: str) -> str:
    """Escapes a single path for a Desktop Entry Exec= key per freedesktop spec."""
    quoted = ['"']
    for ch in path:
        if ch == "%":
            quoted.append("%%")
        elif ch in '"`$\\':
            quoted.append("\\" + ch)
        else:
            quoted.append(ch)
    quoted.append('"')
    joined = "".join(quoted)
    # Second pass: Desktop Entry string escaping
    out = []
    for ch in joined:
        if ch == "\\":
            out.append("\\\\")
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\r":
            out.append("\\r")
        else:
            out.append(ch)
    return "".join(out)


def _escape_string(text: str) -> str:
    return (
        text.replace("\\", "\\\\")
        .replace("\n", " ")
        .replace("\r", " ")
        .replace("\t", " ")
    )


def create_shortcut(
    game_key: str,
    title: str,
    install_dir: Path,
    icon_source: Path | None = None,
) -> Path:
    """Creates a .desktop menu entry launching the installed game."""
    install_dir = Path(install_dir)
    start_sh = install_dir / "start.sh"
    exec_target = str(start_sh if start_sh.is_file() else install_dir)

    icon_value = "applications-games"
    candidate_icon = icon_source
    if not candidate_icon or not candidate_icon.is_file():
        bundled = install_dir / "support" / "icon.png"
        if bundled.is_file():
            candidate_icon = bundled

    if candidate_icon and candidate_icon.is_file():
        cached_icon = icons_cache_dir() / f"{_slug(game_key)}{candidate_icon.suffix or '.png'}"
        shutil.copy2(candidate_icon, cached_icon)
        icon_value = str(cached_icon)

    dest = shortcut_path(game_key)
    dest.parent.mkdir(parents=True, exist_ok=True)
    content = (
        "[Desktop Entry]\n"
        "Type=Application\n"
        f"Name={_escape_string(title)}\n"
        f"Exec={escape_exec_arg(exec_target)}\n"
        f"Path={_escape_string(str(install_dir))}\n"
        f"Icon={_escape_string(icon_value)}\n"
        "Categories=Game;\n"
        "Terminal=false\n"
    )
    dest.write_text(content, encoding="utf-8")
    dest.chmod(0o755)
    return dest


def remove_shortcut(game_key: str) -> None:
    path = shortcut_path(game_key)
    if path.exists():
        path.unlink()


def shortcut_exists(game_key: str) -> bool:
    return shortcut_path(game_key).is_file()
