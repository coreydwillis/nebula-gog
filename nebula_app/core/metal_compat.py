"""macOS Metal compatibility layer for running Windows games via open-source tools.

Discovers and installs:
- Wine engines on macOS (Nebula-managed Kegworks Wine, Kegworks, Wineskin, Whisky, Homebrew, CrossOver)
- DXVK (doitsujin/dxvk, Zlib) for Direct3D 8/9/10/11 -> Vulkan -> MoltenVK -> Metal
- DXMT (3Shain/dxmt, Zlib/MIT) for native Direct3D 10/11 -> Metal
- MoltenVK ICD discovery for Vulkan -> Metal
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path
from typing import Any, Callable

from .. import VERSION
from .config import data_dir, load_config

USER_AGENT = f"Nebula/{VERSION}"
DXVK_RELEASES_URL = "https://api.github.com/repos/doitsujin/dxvk/releases/latest"
DXMT_RELEASES_URL = "https://api.github.com/repos/3Shain/dxmt/releases/latest"
MACOS_WINE_RELEASES_URL = "https://api.github.com/repos/Gcenx/macOS_Wine_builds/releases/latest"
KEGWORKS_ENGINES_URL = "https://api.github.com/repos/Kegworks-App/Engines/releases/latest"

MOLTENVK_ICD_CANDIDATES = (
    Path("/opt/homebrew/share/vulkan/icd.d/MoltenVK_icd.json"),
    Path("/usr/local/share/vulkan/icd.d/MoltenVK_icd.json"),
    Path("/opt/homebrew/etc/vulkan/icd.d/MoltenVK_icd.json"),
    Path("/usr/local/etc/vulkan/icd.d/MoltenVK_icd.json"),
)


def metal_compat_dir() -> Path:
    return data_dir() / "metal-compat"


def macos_wine_dir() -> Path:
    return data_dir() / "macos-wine"


def dxvk_dir() -> Path:
    return metal_compat_dir() / "dxvk"


def dxmt_dir() -> Path:
    return metal_compat_dir() / "dxmt"


def _read_version_file(folder: Path) -> str:
    vf = folder / "version.txt"
    if vf.is_file():
        try:
            return vf.read_text(encoding="utf-8").strip()
        except OSError:
            pass
    return ""


def find_moltenvk_icd() -> str:
    """Finds an installed MoltenVK Vulkan ICD JSON on macOS."""
    for cand in MOLTENVK_ICD_CANDIDATES:
        if cand.is_file():
            return str(cand)
    # Also check inside Kegworks / Whisky / Nebula Wine bundles
    search_roots = [
        macos_wine_dir(),
        Path.home() / "Library/Application Support/Kegworks",
        Path.home() / "Library/Application Support/com.isaacmarovitz.Whisky",
    ]
    for root in search_roots:
        if not root.is_dir():
            continue
        for match in root.rglob("MoltenVK_icd.json"):
            if match.is_file():
                return str(match)
    return ""


def _is_usable_macos_wine_bundle(child: Path, bin_path: str) -> bool:
    """Rejects wrapper-only Sikarugir engines missing libinotify.0.dylib when not available on host."""
    if "sikarugir" not in child.name.lower():
        return True
    lib_dir = Path(bin_path).resolve().parent.parent / "lib"
    for cand in (
        lib_dir / "libinotify.0.dylib",
        Path("/opt/homebrew/lib/libinotify.0.dylib"),
        Path("/usr/local/lib/libinotify.0.dylib"),
    ):
        if cand.is_file():
            return True
    return False


def _find_wine_in_bundle_dir(root: Path) -> list[tuple[str, str]]:
    """Finds (display_name, wine_bin_path) inside an engines directory."""
    found: list[tuple[str, str]] = []
    if not root.is_dir():
        return found
    for child in sorted(root.iterdir(), reverse=True):
        if not child.is_dir():
            continue
        candidates = [
            child / "Wine Staging.app/Contents/Resources/wine/bin/wine64",
            child / "Wine Staging.app/Contents/Resources/wine/bin/wine",
            child / "Wine Devel.app/Contents/Resources/wine/bin/wine64",
            child / "Wine Devel.app/Contents/Resources/wine/bin/wine",
            child / "Contents/Resources/wine/bin/wine64",
            child / "Contents/Resources/wine/bin/wine",
            child / "wswine.bundle/Contents/SharedSupport/wine/bin/wine64",
            child / "wswine.bundle/Contents/SharedSupport/wine/bin/wine",
            child / "Contents/SharedSupport/wine/bin/wine64",
            child / "Contents/SharedSupport/wine/bin/wine",
            child / "bin/wine64",
            child / "bin/wine",
        ]
        matched = ""
        for cand in candidates:
            if cand.is_file():
                matched = str(cand)
                break
        if not matched:
            for bin_name in ("wine64", "wine"):
                hits = sorted(p for p in child.rglob(bin_name) if p.is_file() and p.parent.name == "bin")
                if hits:
                    matched = str(hits[0])
                    break
        if matched and _is_usable_macos_wine_bundle(child, matched):
            found.append((child.name, matched))
    return found


def discover_macos_wine_paths() -> list[dict[str, str]]:
    """Discovers available Wine binaries on macOS."""
    results: list[dict[str, str]] = []
    seen: set[str] = set()

    def _add(name: str, path_str: str) -> None:
        if not path_str:
            return
        p = Path(path_str)
        if not p.is_file():
            return
        resolved = str(p.resolve())
        if resolved in seen:
            return
        seen.add(resolved)
        results.append({"kind": "wine", "name": name, "bin_path": str(p)})

    home = Path.home()
    engine_roots = [
        ("Nebula Wine", macos_wine_dir()),
        ("Kegworks", home / "Library/Application Support/Kegworks/Engines"),
        ("Sikarugir", home / "Library/Application Support/Sikarugir/Engines"),
        ("Wineskin", home / "Library/Application Support/Wineskin/Engines"),
    ]
    for prefix_label, root in engine_roots:
        for eng_name, bin_path in _find_wine_in_bundle_dir(root):
            _add(f"{prefix_label}: {eng_name}", bin_path)

    _add("Whisky Wine", str(home / "Library/Application Support/com.isaacmarovitz.Whisky/Libraries/Wine/bin/wine64"))
    _add("CrossOver", "/Applications/CrossOver.app/Contents/SharedSupport/CrossOver/bin/wine")
    _add("Homebrew Wine (64-bit)", "/opt/homebrew/bin/wine64")
    _add("Homebrew Wine", "/opt/homebrew/bin/wine")
    _add("Wine (usr/local)", "/usr/local/bin/wine64")
    _add("Wine (usr/local)", "/usr/local/bin/wine")

    for cmd in ("wine64", "wine"):
        w = shutil.which(cmd)
        if w:
            _add("System Wine", w)

    return results


def _github_latest_asset(api_url: str, asset_matcher: Callable[[str], bool]) -> tuple[str, str]:
    req = urllib.request.Request(
        api_url,
        headers={"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"},
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        rel = json.loads(resp.read().decode("utf-8"))
    tag = str(rel.get("tag_name") or "")
    for asset in rel.get("assets") or []:
        name = str(asset.get("name") or "")
        url = str(asset.get("browser_download_url") or "")
        if url and asset_matcher(name):
            return tag, url
    raise RuntimeError(f"No matching release asset found at {api_url}")


def _download_file(url: str, dest: Path, on_progress: Callable[[float, str], None] | None = None, label: str = "") -> None:
    if not str(url).lower().startswith("https://"):
        raise RuntimeError(f"Refusing non-HTTPS download URL: {url}")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=60) as resp:
        total = int(resp.headers.get("Content-Length") or 0)
        done = 0
        with dest.open("wb") as fh:
            while True:
                chunk = resp.read(256 * 1024)
                if not chunk:
                    break
                fh.write(chunk)
                done += len(chunk)
                if on_progress and total > 0:
                    on_progress(min(0.85, done / total * 0.85), f"Downloading {label}…")


def _strip_quarantine(path: Path) -> None:
    if sys.platform == "darwin" and shutil.which("xattr"):
        subprocess.run(["xattr", "-dr", "com.apple.quarantine", str(path)], check=False, capture_output=True)


def _extract_dll_archive(
    archive_path: Path,
    dest_root: Path,
    tag: str,
    *,
    x32_tokens: tuple[str, ...] = ("x32", "i386-windows", "syswow64"),
    x64_tokens: tuple[str, ...] = ("x64", "x86_64-windows", "system32"),
) -> None:
    if dest_root.exists():
        shutil.rmtree(dest_root, ignore_errors=True)
    x32_dir = dest_root / "x32"
    x64_dir = dest_root / "x64"
    x32_dir.mkdir(parents=True, exist_ok=True)
    x64_dir.mkdir(parents=True, exist_ok=True)

    with tarfile.open(archive_path, "r:*") as tf:
        for member in tf.getmembers():
            if not member.isfile():
                continue
            low = member.name.lower()
            if not low.endswith(".dll"):
                continue
            parts = Path(member.name).parts
            fname = Path(member.name).name
            target_dir: Path | None = None
            if any(tok in parts for tok in x32_tokens):
                target_dir = x32_dir
            elif any(tok in parts for tok in x64_tokens):
                target_dir = x64_dir
            if target_dir is None:
                continue
            src = tf.extractfile(member)
            if src is None:
                continue
            with src, (target_dir / fname).open("wb") as out:
                shutil.copyfileobj(src, out)

    (dest_root / "version.txt").write_text(tag or "installed", encoding="utf-8")


def install_dxvk(on_progress: Callable[[float, str], None] | None = None) -> str:
    """Downloads and installs open-source DXVK (DX8/DX9/DX10/DX11 -> Vulkan -> Metal)."""
    tag, url = _github_latest_asset(DXVK_RELEASES_URL, lambda n: n.endswith(".tar.gz"))
    with tempfile.TemporaryDirectory(prefix="nebula-dxvk-") as tmp:
        arc = Path(tmp) / "dxvk.tar.gz"
        _download_file(url, arc, on_progress=on_progress, label=f"DXVK {tag}")
        if on_progress:
            on_progress(0.9, f"Extracting DXVK {tag}…")
        _extract_dll_archive(arc, dxvk_dir(), tag)
    if on_progress:
        on_progress(1.0, f"DXVK {tag} installed")
    return tag


def install_dxmt(on_progress: Callable[[float, str], None] | None = None) -> str:
    """Downloads and installs open-source DXMT (DX10/DX11 -> Metal)."""
    tag, url = _github_latest_asset(DXMT_RELEASES_URL, lambda n: n.endswith(".tar.gz"))
    with tempfile.TemporaryDirectory(prefix="nebula-dxmt-") as tmp:
        arc = Path(tmp) / "dxmt.tar.gz"
        _download_file(url, arc, on_progress=on_progress, label=f"DXMT {tag}")
        if on_progress:
            on_progress(0.9, f"Extracting DXMT {tag}…")
        _extract_dll_archive(arc, dxmt_dir(), tag)
    if on_progress:
        on_progress(1.0, f"DXMT {tag} installed")
    return tag


def install_macos_wine_engine(on_progress: Callable[[float, str], None] | None = None) -> str:
    """Downloads a self-contained open-source macOS Wine Staging build into Nebula's data dir."""
    req = urllib.request.Request(
        MACOS_WINE_RELEASES_URL,
        headers={"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"},
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        rel = json.loads(resp.read().decode("utf-8"))

    assets = rel.get("assets") or []
    # Prefer self-contained wine-staging-*.tar.xz, then wine-devel-*.tar.xz from Gcenx/macOS_Wine_builds
    candidates = [
        a for a in assets
        if str(a.get("name") or "").endswith((".tar.xz", ".tar.gz"))
        and "macos" in str(a.get("name") or "").lower()
    ]
    candidates.sort(
        key=lambda a: (0 if "staging" in str(a.get("name") or "").lower() else 1, str(a.get("name") or "")),
    )
    if not candidates:
        raise RuntimeError("No compatible self-contained macOS Wine build found in Gcenx/macOS_Wine_builds.")

    chosen = candidates[0]
    asset_name = Path(str(chosen["name"])).name
    url = str(chosen["browser_download_url"])
    engine_name = re.sub(r"[^A-Za-z0-9._-]+", "_", re.sub(r"\.tar\.(xz|gz)$", "", asset_name)).strip("._") or "wine_staging"
    target_dir = (macos_wine_dir() / engine_name).resolve()
    if not target_dir.is_relative_to(macos_wine_dir().resolve()):
        raise RuntimeError(f"Unsafe Wine engine target directory: {engine_name!r}")

    # Clean up any previously downloaded broken wrapper-only Sikarugir engine in Nebula's folder
    for old_child in list(macos_wine_dir().iterdir()):
        if old_child.is_dir() and "sikarugir" in old_child.name.lower():
            shutil.rmtree(old_child, ignore_errors=True)

    with tempfile.TemporaryDirectory(prefix="nebula-wine-") as tmp:
        arc = Path(tmp) / asset_name
        _download_file(url, arc, on_progress=on_progress, label=engine_name)
        if on_progress:
            on_progress(0.9, f"Extracting {engine_name}…")
        if target_dir.exists():
            shutil.rmtree(target_dir, ignore_errors=True)
        target_dir.mkdir(parents=True, exist_ok=True)
        with tarfile.open(arc, "r:*") as tf:
            safe_members: list[tarfile.TarInfo] = []
            for member in tf.getmembers():
                if member.name.startswith("/") or ".." in Path(member.name).parts:
                    raise RuntimeError(f"Blocked TAR path traversal: {member.name!r}")
                m_target = (target_dir / member.name).resolve()
                if not m_target.is_relative_to(target_dir):
                    raise RuntimeError(f"Blocked TAR path escape: {member.name!r}")
                if member.issym() or member.islnk():
                    link_target = (m_target.parent / member.linkname).resolve()
                    if not link_target.is_relative_to(target_dir):
                        raise RuntimeError(f"Blocked TAR link escape: {member.name!r}")
                safe_members.append(member)
            try:
                tf.extractall(path=target_dir, members=safe_members, filter="tar")
            except TypeError:
                tf.extractall(path=target_dir, members=safe_members)
        _strip_quarantine(target_dir)

    if on_progress:
        on_progress(1.0, f"{engine_name} installed")
    return engine_name


def metal_compat_status() -> dict[str, Any]:
    """Returns current macOS Wine + DXVK + DXMT + MoltenVK compatibility status."""
    cfg = load_config()
    wine_runners = discover_macos_wine_paths()
    dxvk_ver = _read_version_file(dxvk_dir())
    dxmt_ver = _read_version_file(dxmt_dir())
    mvk_icd = find_moltenvk_icd()
    return {
        "supported": sys.platform == "darwin",
        "wine_installed": bool(wine_runners),
        "wine_runners": wine_runners,
        "dxvk_installed": bool(dxvk_ver and (dxvk_dir() / "x32/d3d9.dll").is_file()),
        "dxvk_version": dxvk_ver,
        "dxmt_installed": bool(dxmt_ver and (dxmt_dir() / "x64").is_dir()),
        "dxmt_version": dxmt_ver,
        "moltenvk_installed": bool(mvk_icd),
        "moltenvk_icd": mvk_icd,
        "metal_compat_enabled": bool(cfg.get("macos_metal_compat", True)),
        "metal_hud_enabled": bool(cfg.get("macos_metal_hud", False)),
    }


def install_metal_compat_bundle(*, include_wine: bool = True) -> dict[str, Any]:
    """Installs DXVK, DXMT, and optionally a macOS Wine engine, then returns status."""
    dxvk_tag = install_dxvk()
    dxmt_tag = install_dxmt()
    wine_tag = ""
    if include_wine and not discover_macos_wine_paths():
        wine_tag = install_macos_wine_engine()
    status = metal_compat_status()
    status["installed"] = {
        "dxvk": dxvk_tag,
        "dxmt": dxmt_tag,
        "wine": wine_tag,
    }
    return status


def _copy_dlls_if_present(src_dir: Path, dst_dir: Path, dll_names: tuple[str, ...]) -> list[str]:
    copied: list[str] = []
    if not src_dir.is_dir():
        return copied
    dst_dir.mkdir(parents=True, exist_ok=True)
    for name in dll_names:
        src = src_dir / name
        if src.is_file():
            shutil.copy2(src, dst_dir / name)
            copied.append(name.removesuffix(".dll"))
    return copied


def prepare_metal_compat_prefix(
    prefix_dir: Path,
    *,
    enabled: bool = True,
    metal_hud: bool = False,
) -> dict[str, str]:
    """Injects DXVK (DX8/9) & DXMT (DX10/11) DLLs into a Wine prefix and returns env overrides."""
    env: dict[str, str] = {}
    if metal_hud:
        env["MTL_HUD_ENABLED"] = "1"

    mvk_icd = find_moltenvk_icd()
    if mvk_icd:
        env["VK_ICD_FILENAMES"] = mvk_icd
        env["VK_DRIVER_FILES"] = mvk_icd

    if not enabled:
        return env

    sys32 = prefix_dir / "drive_c/windows/system32"
    syswow64 = prefix_dir / "drive_c/windows/syswow64"

    dx9_dlls = ("d3d9.dll", "d3d8.dll")
    dx11_dlls = ("d3d10core.dll", "d3d11.dll", "dxgi.dll")
    active_overrides: set[str] = set()

    # Inject DXVK for DirectX 8/9 -> Vulkan -> MoltenVK -> Metal
    if (dxvk_dir() / "x32").is_dir():
        active_overrides.update(_copy_dlls_if_present(dxvk_dir() / "x32", syswow64, dx9_dlls))
        active_overrides.update(_copy_dlls_if_present(dxvk_dir() / "x64", sys32, dx9_dlls))
        env["DXVK_ASYNC"] = "1"

    # Prefer DXMT for DirectX 10/11 -> Metal, falling back to DXVK if DXMT is not installed
    if (dxmt_dir() / "x64").is_dir():
        active_overrides.update(_copy_dlls_if_present(dxmt_dir() / "x32", syswow64, dx11_dlls))
        active_overrides.update(_copy_dlls_if_present(dxmt_dir() / "x64", sys32, dx11_dlls))
    elif (dxvk_dir() / "x32").is_dir():
        active_overrides.update(_copy_dlls_if_present(dxvk_dir() / "x32", syswow64, dx11_dlls))
        active_overrides.update(_copy_dlls_if_present(dxvk_dir() / "x64", sys32, dx11_dlls))

    if active_overrides:
        existing = os.environ.get("WINEDLLOVERRIDES", "")
        override_str = ",".join(sorted(active_overrides)) + "=n,b"
        env["WINEDLLOVERRIDES"] = f"{override_str};{existing}".strip(";")

    return env
