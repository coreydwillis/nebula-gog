"""Comet (imLinguin/comet) open-source GOG Galaxy Communication Service integration.

Downloads and manages the native Comet daemon binary so games linking libGalaxy.so
or Galaxy64.dll can unlock Galaxy achievements, record stats/leaderboards, and use
Galaxy multiplayer while running on Linux, macOS, and Windows.

Credits: imLinguin/comet (https://github.com/imLinguin/comet)
"""
from __future__ import annotations

import atexit
import json
import os
import platform
import subprocess
import threading
import urllib.request
from pathlib import Path
from typing import Callable

from .. import VERSION
from .config import _atomic_write_json, current_os, data_dir, default_install_root, load_config
from .gog_auth import GogTokens, ensure_valid_tokens
from .runner import in_flatpak, wrap_host_command

COMET_REPO = "imLinguin/comet"
COMET_RELEASES_URL = f"https://api.github.com/repos/{COMET_REPO}/releases?per_page=5"
USER_AGENT = f"Nebula/{VERSION}"

_comet_lock = threading.Lock()
_comet_proc: subprocess.Popen | None = None
_auto_setup_in_progress = False


def comet_tools_dir() -> Path:
    """Host-visible folder for the Comet daemon binary."""
    if current_os() == "linux":
        path = default_install_root() / "Tools"
    else:
        path = data_dir() / "tools"
    path.mkdir(parents=True, exist_ok=True)
    return path


def comet_asset_name(target_os: str | None = None, arch: str | None = None) -> str:
    """Returns the official imLinguin/comet release asset filename for this OS & CPU."""
    os_name = target_os or current_os()
    machine = (arch or platform.machine()).lower()
    is_arm = machine in ("arm64", "aarch64")
    cpu = "aarch64" if is_arm else "x86_64"
    if os_name == "macos":
        return f"comet-{cpu}-apple-darwin"
    if os_name == "windows":
        return f"comet-{cpu}-pc-windows-msvc.exe"
    return f"comet-{cpu}-unknown-linux-gnu"


def comet_binary_path() -> Path:
    name = "comet.exe" if current_os() == "windows" else "comet"
    return comet_tools_dir() / name


def _comet_state_path() -> Path:
    return data_dir() / "comet_state.json"


def get_comet_version() -> str:
    p = _comet_state_path()
    if p.is_file():
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                return str(raw.get("version") or "")
        except (OSError, ValueError):
            pass
    return ""


def is_comet_installed() -> bool:
    return comet_binary_path().is_file()


def is_comet_running() -> bool:
    with _comet_lock:
        return _comet_proc is not None and _comet_proc.poll() is None


def comet_status() -> dict[str, object]:
    cfg = load_config()
    return {
        "installed": is_comet_installed(),
        "version": get_comet_version(),
        "enabled": bool(cfg.get("enable_comet", True)),
        "running": is_comet_running(),
        "binary_path": str(comet_binary_path()),
    }


def fetch_latest_comet_release(
    target_os: str | None = None, arch: str | None = None
) -> tuple[str, str]:
    """Returns (tag_name, download_url) for the newest imLinguin/comet binary."""
    want = comet_asset_name(target_os, arch)
    req = urllib.request.Request(
        COMET_RELEASES_URL,
        headers={"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"},
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        releases = json.loads(resp.read().decode("utf-8"))
    for rel in releases:
        if not isinstance(rel, dict) or rel.get("draft"):
            continue
        tag = str(rel.get("tag_name") or "")
        for asset in rel.get("assets") or []:
            if str(asset.get("name") or "") == want and asset.get("browser_download_url"):
                return tag, str(asset["browser_download_url"])
    raise RuntimeError(f"Could not find Comet release asset '{want}' on GitHub.")


def download_comet(
    on_progress: Callable[[float, str], None] | None = None,
) -> tuple[str, Path]:
    """Downloads the latest native Comet binary into comet_tools_dir()."""
    if on_progress:
        on_progress(0.05, "Checking latest Comet release…")
    tag, url = fetch_latest_comet_release()
    if not url.startswith("https://"):
        raise RuntimeError("Refusing to download Comet over non-HTTPS URL.")
    dest = comet_binary_path()
    tmp = dest.with_suffix(dest.suffix + ".tmp")

    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=30) as resp:
        total = int(resp.headers.get("Content-Length") or 0)
        done = 0
        with open(tmp, "wb") as out:
            while True:
                chunk = resp.read(128 * 1024)
                if not chunk:
                    break
                out.write(chunk)
                done += len(chunk)
                if on_progress and total > 0:
                    on_progress(0.1 + 0.85 * (done / total), f"Downloading Comet {tag}…")

    if current_os() != "windows":
        os.chmod(tmp, 0o755)
    os.replace(tmp, dest)
    _atomic_write_json(_comet_state_path(), {"version": tag})
    if on_progress:
        on_progress(1.0, f"Installed Comet {tag}")
    return tag, dest


def build_comet_command(
    binary: Path,
    tokens: GogTokens,
    *,
    use_flatpak_spawn: bool | None = None,
) -> list[str]:
    """Builds the argv to launch the Comet Galaxy communication daemon."""
    raw = [
        str(binary),
        "--token",
        tokens.access_token,
        "--refresh_token",
        tokens.refresh_token,
        "--user-id",
        tokens.user_id,
        "--username",
        tokens.username or "Player",
    ]
    return wrap_host_command(raw, use_flatpak_spawn=use_flatpak_spawn)


def ensure_comet_running(tokens: GogTokens | None = None) -> bool:
    """Starts Comet in the background if enabled, installed, and signed in."""
    cfg = load_config()
    if not cfg.get("enable_comet", True):
        return False
    binary = comet_binary_path()
    if not binary.is_file():
        return False
    with _comet_lock:
        global _comet_proc
        if _comet_proc is not None and _comet_proc.poll() is None:
            return True
        tok = tokens or ensure_valid_tokens()
        if not tok or not tok.user_id:
            return False
        cmd = build_comet_command(binary, tok)
        kwargs: dict[str, object] = {
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.DEVNULL,
        }
        if current_os() == "windows":
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            _comet_proc = subprocess.Popen(cmd, **kwargs)
            return True
        except OSError:
            return False


def ensure_comet_ready_async(
    tokens: GogTokens | None = None,
    on_done: Callable[[bool, str], None] | None = None,
) -> None:
    """Silently downloads Comet (if missing) and starts it in the background when enabled."""
    global _auto_setup_in_progress
    cfg = load_config()
    if not cfg.get("enable_comet", True):
        return
    with _comet_lock:
        if _auto_setup_in_progress:
            return
        _auto_setup_in_progress = True

    def worker() -> None:
        global _auto_setup_in_progress
        ok = False
        msg = ""
        try:
            if not is_comet_installed():
                tag, _ = download_comet()
                msg = f"Installed Comet {tag}"
            tok = tokens or ensure_valid_tokens()
            if tok and tok.user_id:
                ensure_comet_running(tok)
            ok = is_comet_installed()
        except Exception as exc:
            msg = str(exc)
        finally:
            with _comet_lock:
                _auto_setup_in_progress = False
        if on_done:
            on_done(ok, msg)

    threading.Thread(target=worker, daemon=True).start()


def stop_comet() -> None:
    """Cleanly stops the Comet background daemon if Nebula started it."""
    with _comet_lock:
        global _comet_proc
        if _comet_proc is not None and _comet_proc.poll() is None:
            try:
                _comet_proc.terminate()
                _comet_proc.wait(timeout=3)
            except Exception:
                try:
                    _comet_proc.kill()
                except Exception:
                    pass
        _comet_proc = None


atexit.register(stop_comet)
