"""Self-update and GitHub release version checking for Nebula."""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import tempfile
import threading
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .. import VERSION
from .companions import is_version_outdated
from .config import _atomic_write_json, current_os, data_dir, nebula_downloads_dir
from .runner import in_flatpak, wrap_host_command
from .network import open_https, require_https

NEBULA_REPO = "coreydwillis/nebula-gog"
RELEASES_URL = f"https://api.github.com/repos/{NEBULA_REPO}/releases?per_page=10"
USER_AGENT = f"Nebula/{VERSION} ({current_os()})"


@dataclass
class ReleaseUpdate:
    tag: str
    title: str
    notes: str
    html_url: str
    asset_name: str = ""
    asset_url: str = ""
    prerelease: bool = False
    asset_sha256: str = ""
    asset_size: int = 0


def _update_state_path() -> Path:
    return data_dir() / "update_state.json"


def get_installed_tag() -> str:
    pkg_tag = f"v{VERSION}"
    p = _update_state_path()
    if p.is_file():
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(raw, dict) and raw.get("installed_tag"):
                saved = str(raw["installed_tag"])
                # Return whichever is newer so manual installs never look older than update_state.json
                if is_version_outdated(pkg_tag, saved):
                    return saved
        except (OSError, ValueError):
            pass
    return pkg_tag


def record_installed_tag(tag: str) -> None:
    _atomic_write_json(_update_state_path(), {"installed_tag": tag})


def _desired_asset_suffix() -> str:
    os_name = current_os()
    if os_name == "macos":
        return ".dmg"
    if os_name == "windows":
        return "_windows_setup.exe"
    if os.environ.get("APPIMAGE"):
        return ".appimage"
    return ".flatpak"


def parse_latest_release(
    releases: list[dict],
    current_tag: str,
    *,
    include_prereleases: bool = True,
    asset_suffix: str | None = None,
) -> ReleaseUpdate | None:
    """Returns a ReleaseUpdate if a newer release exists in the GitHub API list."""
    want_suffix = (asset_suffix or _desired_asset_suffix()).lower()
    latest = None
    for rel in releases:
        if not isinstance(rel, dict) or rel.get("draft"):
            continue
        is_pre = bool(rel.get("prerelease"))
        if is_pre and not include_prereleases:
            continue
        tag = str(rel.get("tag_name") or "").strip()
        if not tag:
            continue
        if not is_version_outdated(current_tag, tag):
            continue
        if latest and not is_version_outdated(latest.tag, tag):
            continue

        asset_name = ""
        asset_url = ""
        asset_sha256 = ""
        asset_size = 0
        for asset in rel.get("assets") or []:
            if not isinstance(asset, dict):
                continue
            name = str(asset.get("name") or "")
            dl = str(asset.get("browser_download_url") or "")
            if name.lower().endswith(want_suffix) and dl:
                asset_name = name
                asset_url = dl
                digest = str(asset.get("digest") or "")
                if re.fullmatch(r"sha256:[0-9a-fA-F]{64}", digest):
                    asset_sha256 = digest[7:].lower()
                size = asset.get("size")
                if type(size) is int and size > 0:
                    asset_size = size
                break

        latest = ReleaseUpdate(
            tag=tag,
            title=str(rel.get("name") or f"Nebula {tag}"),
            notes=str(rel.get("body") or "").strip(),
            html_url=str(rel.get("html_url") or f"https://github.com/{NEBULA_REPO}/releases"),
            asset_name=asset_name,
            asset_url=asset_url,
            prerelease=is_pre,
            asset_sha256=asset_sha256,
            asset_size=asset_size,
        )
    return latest


def check_for_update(include_prereleases: bool = True) -> ReleaseUpdate | None:
    """Queries GitHub Releases for a newer version of Nebula."""
    req = urllib.request.Request(
        RELEASES_URL,
        headers={"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"},
    )
    with open_https(req, timeout=15) as resp:
        releases = json.loads(resp.read().decode("utf-8"))
    if not isinstance(releases, list):
        return None
    return parse_latest_release(
        releases,
        get_installed_tag(),
        include_prereleases=include_prereleases,
    )


def _validate_update_asset(update: ReleaseUpdate) -> None:
    try:
        require_https(update.asset_url)
    except ValueError:
        raise RuntimeError("Refusing to download update without a valid HTTPS URL.") from None
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", update.asset_name):
        raise RuntimeError("The update package filename is unsafe.")
    if (not re.fullmatch(r"[0-9a-fA-F]{64}", update.asset_sha256)
            or type(update.asset_size) is not int or update.asset_size <= 0):
        raise RuntimeError("This release has no valid package checksum and size. Open its release page to update manually.")


def can_self_install(update: ReleaseUpdate) -> bool:
    try:
        _validate_update_asset(update)
    except RuntimeError:
        return False
    lower = update.asset_name.lower()
    if in_flatpak() and lower.endswith(".flatpak"):
        return True
    if os.environ.get("APPIMAGE") and lower.endswith(".appimage"):
        return True
    if current_os() == "macos" and lower.endswith(".dmg"):
        return True
    if current_os() == "windows" and (lower.endswith(".exe") or lower.endswith(".zip")):
        return True
    return False


def _safe_extract_zip(zf, dest: Path) -> None:
    """Extracts a ZipFile into dest while blocking Zip Slip path traversal."""
    dest_resolved = dest.resolve()
    dest_resolved.mkdir(parents=True, exist_ok=True)
    for info in zf.infolist():
        target = (dest_resolved / info.filename).resolve()
        if target != dest_resolved and dest_resolved not in target.parents:
            raise RuntimeError(f"Blocked unsafe zip entry path: {info.filename}")
    zf.extractall(dest_resolved)


def _ps_single_quote(value: str) -> str:
    """Safely quotes a string as a PowerShell single-quoted literal."""
    return "'" + value.replace("'", "''") + "'"


def _build_windows_updater_script(extract_root: Path, app_dir: Path) -> str:
    src = _ps_single_quote(str(extract_root))
    dst = _ps_single_quote(str(app_dir))
    exe = _ps_single_quote(str(app_dir / "Nebula.exe"))
    return (
        f"Start-Sleep -Seconds 2; "
        f"Get-ChildItem -LiteralPath {src} -Force | Copy-Item -Destination {dst} -Recurse -Force; "
        f"Start-Process -FilePath {exe}"
    )


def apply_self_update(
    update: ReleaseUpdate,
    on_progress: Callable[[float, str], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> str:
    """Downloads and installs a Nebula update (Flatpak, AppImage, macOS DMG, or Windows ZIP)."""
    _validate_update_asset(update)

    stage_parent = nebula_downloads_dir()
    stage_parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix=".nebula-update-", dir=str(stage_parent)) as tmp:
        dest = Path(tmp) / update.asset_name
        req = urllib.request.Request(update.asset_url, headers={"User-Agent": USER_AGENT})
        with open_https(req, timeout=30) as resp:
            length = resp.headers.get("Content-Length")
            if length is not None and int(length) != update.asset_size:
                raise RuntimeError("Update package size does not match the release metadata.")
            total = update.asset_size
            done = 0
            digest = hashlib.sha256()
            with open(dest, "wb") as out:
                while True:
                    if cancel_event and cancel_event.is_set():
                        raise RuntimeError("Update cancelled.")
                    chunk = resp.read(128 * 1024)
                    if not chunk:
                        break
                    done += len(chunk)
                    if done > total:
                        raise RuntimeError("Update package exceeds its expected size.")
                    digest.update(chunk)
                    out.write(chunk)
                    if on_progress and total > 0:
                        on_progress(0.7 * (done / total), f"Downloading Nebula {update.tag}…")

        if done != total or digest.hexdigest() != update.asset_sha256.lower():
            raise RuntimeError("Update package verification failed. Nothing was installed; try downloading again.")
        if cancel_event and cancel_event.is_set():
            raise RuntimeError("Update cancelled.")

        if in_flatpak() and update.asset_name.lower().endswith(".flatpak"):
            if on_progress:
                on_progress(0.8, f"Installing Nebula {update.tag}…")
            cmd = wrap_host_command(
                ["flatpak", "install", "--user", "-y", "--noninteractive", "--reinstall", str(dest)]
            )
            proc = subprocess.run(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                check=False,
            )
            if proc.returncode != 0:
                # If org.freedesktop.Flatpak was revoked (e.g. via Flatseal), hand the
                # downloaded .flatpak bundle to the system Software Center via XDG Portal.
                updates_dir = Path.home() / ".local" / "share" / "nebula" / "updates"
                updates_dir.mkdir(parents=True, exist_ok=True)
                bundle_copy = updates_dir / update.asset_name
                bundle_copy.write_bytes(dest.read_bytes())
                opened = False
                for opener in ("xdg-open", "gio"):
                    open_cmd = [opener, "open", str(bundle_copy)] if opener == "gio" else [opener, str(bundle_copy)]
                    try:
                        res = subprocess.run(open_cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
                        if res.returncode == 0:
                            opened = True
                            break
                    except OSError:
                        continue
                if opened:
                    if on_progress:
                        on_progress(1.0, f"Opened Nebula {update.tag} in your Software Center.")
                    return f"Opened Nebula {update.tag} in your Software Center to finish installing."
                lines = (proc.stdout or "").strip().splitlines()
                reason = lines[-1] if lines else f"flatpak exited {proc.returncode}"
                raise RuntimeError(f"Update failed: {reason}")
            record_installed_tag(update.tag)
            if on_progress:
                on_progress(1.0, f"Updated to Nebula {update.tag}. Restart Nebula to use the new version.")
            return f"Updated to Nebula {update.tag}. Restart Nebula to apply."

        appimage_path = os.environ.get("APPIMAGE")
        if appimage_path and update.asset_name.lower().endswith(".appimage"):
            target = Path(appimage_path)
            dest.chmod(0o755)
            tmp_target = target.with_suffix(".AppImage.new")
            tmp_target.write_bytes(dest.read_bytes())
            tmp_target.chmod(0o755)
            os.replace(tmp_target, target)
            record_installed_tag(update.tag)
            if on_progress:
                on_progress(1.0, f"Updated AppImage to {update.tag}. Restart Nebula to apply.")
            return f"Updated AppImage to {update.tag}. Restart Nebula to apply."

        if current_os() == "macos" and update.asset_name.lower().endswith(".dmg"):
            if on_progress:
                on_progress(0.8, f"Installing Nebula {update.tag}…")
            mnt = Path(tmp) / "mnt"
            mnt.mkdir(parents=True, exist_ok=True)
            attach = subprocess.run(
                ["hdiutil", "attach", "-nobrowse", "-quiet", "-mountpoint", str(mnt), str(dest)],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                check=False,
            )
            if attach.returncode != 0:
                raise RuntimeError(f"Could not mount update DMG: {(attach.stdout or '').strip()}")
            try:
                src_app = mnt / "Nebula.app"
                if not src_app.is_dir():
                    apps = list(mnt.glob("*.app"))
                    if not apps:
                        raise RuntimeError("Update DMG did not contain Nebula.app.")
                    src_app = apps[0]
                target_app = Path(os.environ.get("NEBULA_APP_BUNDLE") or "/Applications/Nebula.app")
                staged_app = target_app.parent / f".{target_app.name}.new"
                if staged_app.exists():
                    subprocess.run(["rm", "-rf", str(staged_app)], check=False)
                cp = subprocess.run(
                    ["ditto", str(src_app), str(staged_app)],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    check=False,
                )
                if cp.returncode != 0:
                    raise RuntimeError(f"Could not copy updated app: {(cp.stdout or '').strip()}")
                backup_app = target_app.parent / f".{target_app.name}.old"
                if backup_app.exists():
                    subprocess.run(["rm", "-rf", str(backup_app)], check=False)
                if target_app.exists():
                    target_app.rename(backup_app)
                staged_app.rename(target_app)
                if backup_app.exists():
                    subprocess.run(["rm", "-rf", str(backup_app)], check=False)
            finally:
                subprocess.run(["hdiutil", "detach", "-quiet", str(mnt)], check=False)
            record_installed_tag(update.tag)
            if on_progress:
                on_progress(1.0, f"Updated to Nebula {update.tag}. Restart Nebula to apply.")
            return f"Updated to Nebula {update.tag}. Restart Nebula to apply."

        if current_os() == "windows" and update.asset_name.lower().endswith(".exe"):
            import shutil

            if on_progress:
                on_progress(0.85, f"Starting Nebula {update.tag} installer...")
            setup_copy = stage_parent / update.asset_name
            shutil.copy2(dest, setup_copy)
            app_dir = os.environ.get("NEBULA_APP_DIR", "").strip().rstrip("\\/")
            wait_pid = os.environ.get("NEBULA_PID", "").strip()
            cmd = [str(setup_copy), "/install", "/open", "/keepshortcuts"]
            if app_dir and Path(app_dir).is_dir():
                cmd.append(f"/dir={app_dir}")
            if wait_pid.isdigit():
                cmd.append(f"/waitpid={wait_pid}")
            subprocess.Popen(cmd, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            record_installed_tag(update.tag)
            return f"Updating to Nebula {update.tag}. Nebula will restart automatically."

        if current_os() == "windows" and update.asset_name.lower().endswith(".zip"):
            import zipfile

            if on_progress:
                on_progress(0.8, f"Extracting Nebula {update.tag}…")
            extract_root = Path(tempfile.mkdtemp(prefix="Nebula-Update-", dir=str(stage_parent)))
            with zipfile.ZipFile(dest, "r") as zf:
                _safe_extract_zip(zf, extract_root)
            app_dir = os.environ.get("NEBULA_APP_DIR", "").strip()
            if app_dir and Path(app_dir).is_dir():
                ps_script = _build_windows_updater_script(extract_root, Path(app_dir))
                subprocess.Popen(
                    ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_script],
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                record_installed_tag(update.tag)
                return f"Updating to Nebula {update.tag}. Nebula will restart automatically."
            record_installed_tag(update.tag)
            return f"Extracted Nebula {update.tag} to {extract_root}."

    raise RuntimeError("Automatic self-update is not supported for this install type.")
