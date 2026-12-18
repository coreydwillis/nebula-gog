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
import shutil
import subprocess
import threading
import urllib.request
import zipfile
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


def dummy_service_exe_path() -> Path:
    return comet_tools_dir() / "dummy-service" / "GalaxyCommunication.exe"


def is_dummy_service_installed() -> bool:
    return dummy_service_exe_path().is_file()


def detect_galaxy_sdk(install_dir: str | Path) -> bool:
    """Returns True if an installed game ships GOG Galaxy SDK libraries for multiplayer/achievements."""
    if not install_dir:
        return False
    root = Path(install_dir)
    if not root.is_dir():
        return False
    sdk_names = {"galaxy64.dll", "galaxy.dll", "libgalaxy64.so", "libgalaxy.so", "libgalaxy.dylib"}
    try:
        for p in root.rglob("*"):
            if p.name.lower() in sdk_names and p.is_file():
                return True
    except OSError:
        pass
    return False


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
        "dummy_service_installed": is_dummy_service_installed(),
        "version": get_comet_version(),
        "enabled": bool(cfg.get("enable_comet", True)),
        "running": is_comet_running(),
        "binary_path": str(comet_binary_path()),
    }


def fetch_latest_comet_release(
    target_os: str | None = None, arch: str | None = None
) -> tuple[str, str]:
    """Returns (tag_name, download_url) for the newest imLinguin/comet binary."""
    tag, bin_url, _ = _fetch_latest_comet_assets(target_os, arch)
    return tag, bin_url


def _fetch_latest_comet_assets(
    target_os: str | None = None, arch: str | None = None
) -> tuple[str, str, str]:
    """Returns (tag_name, binary_url, dummy_service_zip_url) for the newest Comet release."""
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
        bin_url = ""
        dummy_url = ""
        for asset in rel.get("assets") or []:
            name = str(asset.get("name") or "")
            url = str(asset.get("browser_download_url") or "")
            if name == want and url:
                bin_url = url
            elif name == "dummy-service.zip" and url:
                dummy_url = url
        if bin_url:
            return tag, bin_url, dummy_url
    raise RuntimeError(f"Could not find Comet release asset '{want}' on GitHub.")


def _download_dummy_service(dummy_url: str) -> bool:
    """Downloads and safely extracts GalaxyCommunication.exe from imLinguin/comet dummy-service.zip."""
    if not dummy_url or not dummy_url.startswith("https://"):
        return False
    dest_dir = comet_tools_dir() / "dummy-service"
    dest_dir.mkdir(parents=True, exist_ok=True)
    zip_tmp = dest_dir / "dummy-service.zip.tmp"
    try:
        req = urllib.request.Request(dummy_url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=30) as resp:
            zip_tmp.write_bytes(resp.read())
        root = dest_dir.resolve()
        with zipfile.ZipFile(zip_tmp) as zf:
            for member in zf.infolist():
                if member.is_dir():
                    continue
                target = (root / Path(member.filename).name).resolve()
                target.relative_to(root)
                with zf.open(member) as src, open(target, "wb") as dst:
                    shutil.copyfileobj(src, dst)
        return is_dummy_service_installed()
    except Exception:
        return False
    finally:
        zip_tmp.unlink(missing_ok=True)


def ensure_galaxy_dummy_service_in_prefix(prefix_dir: str | Path) -> bool:
    """Installs & registers Comet's GalaxyCommunication.exe inside a Wine/Proton prefix.

    Required by many GOG Galaxy multiplayer, matchmaking, and achievement titles
    running under Wine/Proton so Galaxy64.dll connects to Comet on localhost:9977.
    """
    exe = dummy_service_exe_path()
    if not exe.is_file() or not prefix_dir:
        return False
    pfx = Path(prefix_dir)
    drive_c = pfx / "drive_c"
    if not drive_c.is_dir():
        return False
    redists = drive_c / "ProgramData" / "GOG.com" / "Galaxy" / "redists"
    redists.mkdir(parents=True, exist_ok=True)
    target_exe = redists / "GalaxyCommunication.exe"
    try:
        if not target_exe.is_file() or target_exe.stat().st_size != exe.stat().st_size:
            shutil.copy2(exe, target_exe)
    except OSError:
        return False

    # Register the Windows service in Wine's system.reg if not already registered
    sys_reg = pfx / "system.reg"
    if sys_reg.is_file():
        try:
            content = sys_reg.read_text(encoding="utf-8", errors="replace")
            if "Services\\\\GalaxyCommunication" not in content:
                entry = (
                    "\n[System\\\\CurrentControlSet\\\\Services\\\\GalaxyCommunication] 1700000000\n"
                    '"DisplayName"="GOG Galaxy Communication Service"\n'
                    '"ErrorControl"=dword:00000001\n'
                    '"ImagePath"="C:\\\\ProgramData\\\\GOG.com\\\\Galaxy\\\\redists\\\\GalaxyCommunication.exe"\n'
                    '"ObjectName"="LocalSystem"\n'
                    '"Start"=dword:00000003\n'
                    '"Type"=dword:00000010\n'
                )
                with open(sys_reg, "a", encoding="utf-8") as fh:
                    fh.write(entry)
        except OSError:
            pass
    return True


def download_comet(
    on_progress: Callable[[float, str], None] | None = None,
) -> tuple[str, Path]:
    """Downloads the latest native Comet binary (and Wine/Proton dummy service) into comet_tools_dir()."""
    if on_progress:
        on_progress(0.05, "Checking latest Comet release…")
    tag, url, dummy_url = _fetch_latest_comet_assets()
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
                    on_progress(0.1 + 0.8 * (done / total), f"Downloading Comet {tag}…")

    if current_os() != "windows":
        os.chmod(tmp, 0o755)
    os.replace(tmp, dest)
    if dummy_url:
        if on_progress:
            on_progress(0.93, "Installing Galaxy multiplayer dummy service…")
        _download_dummy_service(dummy_url)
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
            if not is_comet_installed() or not is_dummy_service_installed():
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


def restart_comet(tokens: GogTokens | None = None) -> None:
    """Restarts Comet with the active GOG account's tokens (e.g., after switching accounts)."""
    stop_comet()
    ensure_comet_ready_async(tokens)


atexit.register(stop_comet)
