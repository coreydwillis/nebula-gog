"""Modern DOSBox Staging discovery, installer, and GOG DOSBox config detection.

Supports:
- Native Apple Silicon + Intel Universal macOS builds (dosbox-staging/dosbox-staging .dmg)
- Modern Windows x64 builds (.zip)
- Native Linux x86_64 builds (.tar.xz) or system/Flatpak dosbox-staging
"""
from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import zipfile
from pathlib import Path
from typing import Any

from .. import VERSION
from .config import data_dir, load_config

USER_AGENT = f"Nebula/{VERSION}"
DOSBOX_STAGING_RELEASES_URL = (
    "https://api.github.com/repos/dosbox-staging/dosbox-staging/releases/latest"
)


def dosbox_staging_dir() -> Path:
    return data_dir() / "dosbox-staging"


def detect_dosbox_game(install_dir: Path) -> dict[str, Any]:
    """Detects whether an installed game uses DOSBox and collects its .conf files."""
    if not install_dir or not install_dir.is_dir():
        return {"is_dosbox": False, "conf_files": []}

    confs: list[Path] = []
    # Check install_dir, DOSBOX/, and macOS .app/Contents/Resources/
    search_dirs = [install_dir]
    for sub_name in ("DOSBOX", "dosbox", "Contents/Resources"):
        sub = install_dir / sub_name
        if sub.is_dir():
            search_dirs.append(sub)
    # Also check one level deep for *.app/Contents/Resources
    try:
        for child in install_dir.iterdir():
            if child.suffix.lower() == ".app" and (child / "Contents/Resources").is_dir():
                search_dirs.append(child / "Contents/Resources")
    except OSError:
        pass

    seen: set[str] = set()
    for d in search_dirs:
        try:
            for p in sorted(d.glob("*.conf")):
                if "dosbox" in p.name.lower() and p.is_file():
                    rp = str(p.resolve())
                    if rp not in seen:
                        seen.add(rp)
                        confs.append(p)
        except OSError:
            continue

    has_dosbox_dir = any((install_dir / n).is_dir() for n in ("DOSBOX", "dosbox"))
    has_dosbox_bin = any(
        (install_dir / n).exists()
        for n in ("DOSBOX/DOSBox.exe", "dosbox/dosbox.exe", "Contents/MacOS/DOSBox")
    )
    return {
        "is_dosbox": bool(confs or has_dosbox_dir or has_dosbox_bin),
        "conf_files": [str(p) for p in confs],
    }


def find_dosbox_staging_binary() -> str:
    """Finds an installed DOSBox Staging binary (Nebula-managed or system)."""
    root = dosbox_staging_dir()
    if sys.platform == "darwin":
        candidates = [
            root / "DOSBox Staging.app/Contents/MacOS/dosbox",
            Path("/Applications/DOSBox Staging.app/Contents/MacOS/dosbox"),
            Path.home() / "Applications/DOSBox Staging.app/Contents/MacOS/dosbox",
        ]
        for c in candidates:
            if c.is_file():
                return str(c)
    elif sys.platform == "win32":
        for c in root.rglob("dosbox.exe") if root.is_dir() else []:
            if c.is_file():
                return str(c)
    else:
        for c in (root / "dosbox", *(list(root.rglob("dosbox")) if root.is_dir() else [])):
            if c.is_file() and os.access(c, os.X_OK):
                return str(c)

    for cmd in ("dosbox-staging", "dosbox"):
        found = shutil.which(cmd)
        if found:
            return found
    return ""


def dosbox_staging_status() -> dict[str, Any]:
    cfg = load_config()
    bin_path = find_dosbox_staging_binary()
    ver_file = dosbox_staging_dir() / "version.txt"
    version = ver_file.read_text(encoding="utf-8").strip() if ver_file.is_file() else ""
    return {
        "installed": bool(bin_path),
        "version": version or ("system" if bin_path else ""),
        "bin_path": bin_path,
        "enabled": bool(cfg.get("use_modern_dosbox", True)),
    }


def _safe_extract_zip(zf: zipfile.ZipFile, dest_root: Path) -> None:
    root_resolved = dest_root.resolve()
    for info in zf.infolist():
        name = info.filename
        if not name or name.startswith("/") or "\\" in name:
            raise RuntimeError(f"Blocked unsafe ZIP member path: {name!r}")
        target = (root_resolved / name).resolve()
        if not target.is_relative_to(root_resolved):
            raise RuntimeError(f"Blocked ZIP path traversal: {name!r}")
    zf.extractall(root_resolved)


def _safe_extract_tar(tf: tarfile.TarFile, dest_root: Path) -> None:
    root_resolved = dest_root.resolve()
    safe_members: list[tarfile.TarInfo] = []
    for member in tf.getmembers():
        if member.name.startswith("/") or ".." in Path(member.name).parts:
            raise RuntimeError(f"Blocked TAR path traversal: {member.name!r}")
        target = (root_resolved / member.name).resolve()
        if not target.is_relative_to(root_resolved):
            raise RuntimeError(f"Blocked TAR path escape: {member.name!r}")
        if member.issym() or member.islnk():
            link_target = (target.parent / member.linkname).resolve()
            if not link_target.is_relative_to(root_resolved):
                raise RuntimeError(f"Blocked TAR link escape: {member.name!r} -> {member.linkname!r}")
        safe_members.append(member)
    try:
        tf.extractall(path=root_resolved, members=safe_members, filter="tar")
    except TypeError:
        tf.extractall(path=root_resolved, members=safe_members)


def install_dosbox_staging() -> dict[str, Any]:
    """Downloads and installs the latest DOSBox Staging release for the current OS."""
    req = urllib.request.Request(
        DOSBOX_STAGING_RELEASES_URL,
        headers={"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"},
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        rel = json.loads(resp.read().decode("utf-8"))

    tag = str(rel.get("tag_name") or "")
    assets = rel.get("assets") or []

    def _pick(pred) -> tuple[str, str]:
        for a in assets:
            name = str(a.get("name") or "")
            url = str(a.get("browser_download_url") or "")
            if url and pred(name.lower()):
                return name, url
        return "", ""

    if sys.platform == "darwin":
        aname, url = _pick(lambda n: "macos" in n and n.endswith(".dmg"))
    elif sys.platform == "win32":
        aname, url = _pick(lambda n: "windows" in n and n.endswith(".zip"))
    else:
        aname, url = _pick(lambda n: "linux" in n and n.endswith(".tar.xz"))

    if not url:
        raise RuntimeError("No compatible DOSBox Staging release asset found for this OS.")
    if not url.lower().startswith("https://"):
        raise RuntimeError(f"Refusing non-HTTPS DOSBox Staging download URL: {url}")

    safe_aname = Path(aname).name
    if not safe_aname or safe_aname in (".", ".."):
        raise RuntimeError(f"Unsafe DOSBox Staging asset filename: {aname!r}")

    dest_root = dosbox_staging_dir()
    if dest_root.exists():
        shutil.rmtree(dest_root, ignore_errors=True)
    dest_root.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="nebula-dosbox-") as tmp:
        arc = Path(tmp) / safe_aname
        dl_req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(dl_req, timeout=120) as resp, arc.open("wb") as fh:
            shutil.copyfileobj(resp, fh)

        if sys.platform == "darwin":
            mnt = Path(tmp) / "mnt"
            mnt.mkdir(parents=True, exist_ok=True)
            subprocess.run(
                ["hdiutil", "attach", str(arc), "-mountpoint", str(mnt), "-nobrowse", "-readonly", "-quiet"],
                check=True,
            )
            try:
                apps = list(mnt.glob("*.app"))
                if not apps:
                    raise RuntimeError("No .app bundle found inside DOSBox Staging DMG.")
                dst_app = dest_root / apps[0].name
                shutil.copytree(apps[0], dst_app, symlinks=True)
                if shutil.which("xattr"):
                    subprocess.run(["xattr", "-dr", "com.apple.quarantine", str(dst_app)], check=False)
            finally:
                subprocess.run(["hdiutil", "detach", str(mnt), "-quiet"], check=False)
        elif sys.platform == "win32":
            with zipfile.ZipFile(arc) as zf:
                _safe_extract_zip(zf, dest_root)
        else:
            with tarfile.open(arc, "r:xz") as tf:
                _safe_extract_tar(tf, dest_root)
            for p in dest_root.rglob("dosbox"):
                if p.is_file():
                    p.chmod(p.stat().st_mode | 0o755)

    (dest_root / "version.txt").write_text(tag or "installed", encoding="utf-8")
    return dosbox_staging_status()


def build_dosbox_launch_cmd(install_dir: Path, extra_args: list[str] | None = None) -> tuple[list[str], Path] | None:
    """Returns (cmd, cwd) to launch a DOSBox game with DOSBox Staging if enabled and installed."""
    cfg = load_config()
    if not cfg.get("use_modern_dosbox", True):
        return None
    bin_path = find_dosbox_staging_binary()
    if not bin_path:
        return None
    info = detect_dosbox_game(install_dir)
    if not info["is_dosbox"]:
        return None
    confs = info["conf_files"]
    if not confs:
        return None
    cmd = [bin_path]
    for c in confs:
        cmd.extend(["-conf", c])
    if extra_args:
        cmd.extend(extra_args)
    cwd = Path(confs[0]).parent
    if cwd.name == "Resources" and (install_dir / "Contents/Resources").is_dir():
        cwd = install_dir
    return cmd, cwd
