"""Wine and Proton runner discovery, GE-Proton downloader, and Windows game execution.

Runner discovery locations and GE-Proton workflow reference frebergguru/gog-manager
(GPL-3.0-or-later): https://github.com/frebergguru/gog-manager
"""
from __future__ import annotations

import json
import os
import platform
import re
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .config import data_dir, proton_tools_dir

GE_PROTON_RELEASES_URL = (
    "https://api.github.com/repos/GloriousEggroll/proton-ge-custom/releases?per_page=20"
)
USER_AGENT = "Nebula/0.1 (Linux)"


@dataclass
class RunnerInfo:
    kind: str  # "native" | "proton" | "wine"
    name: str
    bin_path: str  # proton dir containing 'proton', or wine executable path


def _proton_sort_key(name: str) -> tuple[int, list[int | str]]:
    is_ge = 0 if name.startswith("GE-Proton") else 1
    parts: list[int | str] = []
    for tok in re.split(r"([0-9]+)", name):
        if tok.isdigit():
            parts.append(int(tok))
        elif tok:
            parts.append(tok.lower())
    return (is_ge, parts)


def _proton_search_dirs() -> list[Path]:
    home = Path.home()
    return [
        proton_tools_dir(),
        data_dir() / "proton",
        home / ".local/share/Steam/compatibilitytools.d",
        home / ".steam/root/compatibilitytools.d",
        home / ".var/app/com.valvesoftware.Steam/data/Steam/compatibilitytools.d",
        home / ".config/heroic/tools/proton",
        home / ".var/app/com.heroicgameslauncher.hgl/config/heroic/tools/proton",
        home / ".local/share/gog-manager/proton",
    ]


def discover_runners() -> list[RunnerInfo]:
    """Discovers available Proton builds and system Wine."""
    protons: list[RunnerInfo] = []
    seen_paths: set[str] = set()

    for root in _proton_search_dirs():
        if not root.is_dir():
            continue
        for child in root.iterdir():
            if not child.is_dir():
                continue
            proton_bin = child / "proton"
            if not proton_bin.is_file():
                continue
            resolved = str(child.resolve())
            if resolved in seen_paths:
                continue
            seen_paths.add(resolved)
            protons.append(RunnerInfo(kind="proton", name=child.name, bin_path=str(child)))

    protons.sort(key=lambda r: _proton_sort_key(r.name))
    # Reverse numeric order for newest-first within GE / non-GE groups
    ge = sorted(
        [r for r in protons if r.name.startswith("GE-Proton")],
        key=lambda r: _proton_sort_key(r.name),
        reverse=True,
    )
    other = sorted(
        [r for r in protons if not r.name.startswith("GE-Proton")],
        key=lambda r: _proton_sort_key(r.name),
        reverse=True,
    )
    runners = ge + other

    wine_bin = shutil.which("wine")
    if wine_bin:
        runners.append(RunnerInfo(kind="wine", name="System Wine", bin_path=wine_bin))

    if platform.system() == "Darwin":
        from .metal_compat import discover_macos_wine_paths

        seen_bins = {r.bin_path for r in runners}
        for item in discover_macos_wine_paths():
            if item["bin_path"] not in seen_bins:
                seen_bins.add(item["bin_path"])
                runners.append(RunnerInfo(kind="wine", name=item["name"], bin_path=item["bin_path"]))

    return runners


def pick_default_runner(preferred: str = "newest-proton") -> RunnerInfo | None:
    runners = discover_runners()
    if not runners:
        return None
    if preferred and preferred != "newest-proton":
        for r in runners:
            if r.bin_path == preferred or r.name == preferred:
                return r
    for r in runners:
        if r.kind == "proton":
            return r
    return runners[0]


def fetch_latest_ge_proton_release() -> tuple[str, str]:
    """Returns (tag_name, download_url) for the newest GE-Proton archive."""
    arch = platform.machine().lower()
    arch_token = "aarch64" if arch in ("aarch64", "arm64") else "x86_64"

    req = urllib.request.Request(
        GE_PROTON_RELEASES_URL,
        headers={"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"},
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        releases = json.loads(resp.read().decode("utf-8"))

    for rel in releases:
        if rel.get("draft") or rel.get("prerelease"):
            continue
        tag = str(rel.get("tag_name") or "")
        assets = rel.get("assets") or []
        best_url = ""
        fallback_url = ""
        for asset in assets:
            name = str(asset.get("name") or "")
            url = str(asset.get("browser_download_url") or "")
            if not name.endswith(".tar.gz"):
                continue
            if arch_token in name:
                best_url = url
                break
            if not fallback_url and "aarch64" not in name and "x86_64" not in name:
                fallback_url = url
        chosen = best_url or fallback_url
        if chosen and tag:
            return tag, chosen

    raise RuntimeError("Could not find a downloadable GE-Proton release for this CPU.")


def _chmod_rmtree(path: Path) -> None:
    """Removes a directory tree even if some directories/files are read-only (0555/0444)."""
    if not path.exists():
        return

    def _on_exc(func, p, _exc) -> None:
        try:
            os.chmod(p, 0o700)
            parent = os.path.dirname(p)
            if parent:
                os.chmod(parent, 0o700)
            func(p)
        except OSError:
            pass

    if sys.version_info >= (3, 12):
        shutil.rmtree(path, onexc=_on_exc)
    else:
        shutil.rmtree(path, onerror=_on_exc)


def _extract_tar_writable(archive: Path, dest: Path) -> Path:
    """Safely extracts a .tar.gz archive ensuring dirs/files are user-writable and blocking Tar Slip."""
    dest.mkdir(parents=True, exist_ok=True)
    dest_resolved = dest.resolve()
    with tarfile.open(archive, "r:gz") as tf:
        members = tf.getmembers()
        safe_members: list[tarfile.TarInfo] = []
        for m in members:
            target = (dest_resolved / m.name).resolve()
            if target != dest_resolved and dest_resolved not in target.parents:
                raise RuntimeError(f"Blocked unsafe tar member path: {m.name}")
            if m.issym() or m.islnk():
                link_target = (target.parent / m.linkname).resolve() if not os.path.isabs(m.linkname) else Path(m.linkname).resolve()
                if link_target != dest_resolved and dest_resolved not in link_target.parents:
                    raise RuntimeError(f"Blocked unsafe tar link target: {m.name} -> {m.linkname}")
            if m.isdir():
                m.mode = (m.mode or 0o755) | 0o700
            elif m.isreg():
                m.mode = (m.mode or 0o644) | 0o600
            safe_members.append(m)
        try:
            tf.extractall(path=dest, members=safe_members, filter="tar")
        except TypeError:
            tf.extractall(path=dest, members=safe_members)
    extracted_roots = [p for p in dest.iterdir() if p.is_dir()]
    return extracted_roots[0] if extracted_roots else dest


def download_ge_proton(
    on_progress: Callable[[float, str], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> Path:
    """Downloads and extracts the newest GE-Proton into proton_tools_dir()."""
    if on_progress:
        on_progress(0.0, "Checking latest GE-Proton release…")
    tag, url = fetch_latest_ge_proton_release()
    tools = proton_tools_dir()
    dest = tools / tag
    if (dest / "proton").is_file():
        if on_progress:
            on_progress(1.0, f"{tag} is already installed.")
        return dest

    with tempfile.TemporaryDirectory(prefix=".ge-proton-", dir=str(tools)) as tmp:
        archive = Path(tmp) / f"{tag}.tar.gz"
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=30) as resp:
            total = int(resp.headers.get("Content-Length") or 0)
            downloaded = 0
            with open(archive, "wb") as out:
                while True:
                    if cancel_event and cancel_event.is_set():
                        raise RuntimeError("Download cancelled.")
                    chunk = resp.read(256 * 1024)
                    if not chunk:
                        break
                    out.write(chunk)
                    downloaded += len(chunk)
                    if on_progress and total > 0:
                        frac = 0.75 * (downloaded / total)
                        on_progress(
                            frac,
                            f"Downloading {tag}… ({downloaded / 1048576:.0f} / {total / 1048576:.0f} MiB)",
                        )

        if on_progress:
            on_progress(0.8, f"Extracting {tag}…")
        extract_dir = Path(tmp) / "extracted"
        src_folder = _extract_tar_writable(archive, extract_dir)
        final_dest = tools / src_folder.name
        if final_dest.exists():
            _chmod_rmtree(final_dest)
        shutil.move(str(src_folder), str(final_dest))
        result = final_dest

    if on_progress:
        on_progress(1.0, f"Installed {result.name}")
    return result


def in_flatpak() -> bool:
    """Returns True when Nebula is running inside a Flatpak sandbox."""
    return Path("/.flatpak-info").exists()


def wrap_host_command(
    cmd: list[str],
    cwd: Path | None = None,
    env_overrides: dict[str, str] | None = None,
    use_flatpak_spawn: bool | None = None,
) -> list[str]:
    """Wraps a command with flatpak-spawn --host when running inside Flatpak."""
    is_fp = in_flatpak() if use_flatpak_spawn is None else use_flatpak_spawn
    if not is_fp:
        return list(cmd)
    wrapped = ["flatpak-spawn", "--host"]
    if cwd is not None:
        wrapped.append(f"--directory={cwd}")
    for key, val in (env_overrides or {}).items():
        wrapped.append(f"--env={key}={val}")
    wrapped.extend(cmd)
    return wrapped


def prefix_dir_for_install(kind: str, install_dir: Path) -> Path:
    return install_dir / ("proton-prefix" if kind == "proton" else "prefix")


def _detect_steam_client_path(fallback: Path) -> str:
    for candidate in (
        Path.home() / ".local/share/Steam",
        Path.home() / ".steam/steam",
        Path.home() / ".var/app/com.valvesoftware.Steam/.local/share/Steam",
    ):
        if candidate.is_dir():
            return str(candidate)
    return str(fallback)


def runner_env_overrides(runner: RunnerInfo, install_dir: Path) -> dict[str, str]:
    prefix = prefix_dir_for_install(runner.kind, install_dir)
    prefix.mkdir(parents=True, exist_ok=True)
    if runner.kind == "proton":
        (prefix / "pfx").mkdir(parents=True, exist_ok=True)
        return {
            "STEAM_COMPAT_DATA_PATH": str(prefix),
            "STEAM_COMPAT_CLIENT_INSTALL_PATH": _detect_steam_client_path(prefix),
        }
    env = {"WINEPREFIX": str(prefix)}
    if "WINEDEBUG" not in os.environ:
        env["WINEDEBUG"] = "-all"
    if platform.system() == "Darwin":
        # Standalone macOS Wine builds bundle dylibs in ../lib (plus Homebrew fallback if present).
        wine_root = Path(runner.bin_path).resolve().parent.parent
        dyld_dirs = [
            str(d) for d in (
                wine_root / "lib",
                wine_root / "lib64",
                Path("/opt/homebrew/lib"),
                Path("/usr/local/lib"),
            )
            if d.is_dir()
        ]
        existing_dyld = os.environ.get("DYLD_FALLBACK_LIBRARY_PATH", "")
        if existing_dyld:
            dyld_dirs.append(existing_dyld)
        if dyld_dirs:
            env["DYLD_FALLBACK_LIBRARY_PATH"] = ":".join(dyld_dirs)
        try:
            from .config import load_config
            from .metal_compat import prepare_metal_compat_prefix

            cfg = load_config()
            env.update(
                prepare_metal_compat_prefix(
                    prefix,
                    enabled=bool(cfg.get("macos_metal_compat", True)),
                    metal_hud=bool(cfg.get("macos_metal_hud", False)),
                )
            )
        except Exception:
            pass
    return env


def build_runner_env(runner: RunnerInfo, install_dir: Path) -> dict[str, str]:
    env = dict(os.environ)
    env.update(runner_env_overrides(runner, install_dir))
    return env


_SKIP_EXE_PREFIXES = (
    "unins",
    "setup",
    "redist",
    "vcredist",
    "dxsetup",
    "crashreporter",
    "unitycrashhandler",
    "ue4prereq",
    "dotnetfx",
    "gog",
)


def _exe_from_goggame_info(search_dir: Path) -> Path | None:
    """Reads GOG's goggame-*.info playTasks to find the official primary game executable."""
    import json

    for info_file in sorted(search_dir.glob("goggame-*.info")):
        try:
            data = json.loads(info_file.read_text(encoding="utf-8"))
        except Exception:
            continue
        tasks = data.get("playTasks") or []
        ordered = sorted(tasks, key=lambda t: (0 if t.get("isPrimary") else 1))
        for task in ordered:
            if not isinstance(task, dict):
                continue
            rel = str(task.get("path") or "").replace("\\", "/").strip()
            if rel.lower().endswith(".exe"):
                cand = (search_dir / rel).resolve()
                if cand.is_file():
                    return cand
    return None


def discover_windows_game_exe(install_dir: Path) -> tuple[Path | None, Path]:
    """Finds the best game executable for an installed Windows game.

    Returns (exe_path, effective_install_dir). Also checks inside Wine prefix
    drive_c/GOG Games in case Inno Setup installed into the default prefix path.
    """
    install_dir = Path(install_dir)
    search_roots: list[Path] = [install_dir]
    for gog_games_dir in (
        install_dir / "prefix" / "drive_c" / "GOG Games",
        install_dir / "proton-prefix" / "pfx" / "drive_c" / "GOG Games",
    ):
        if gog_games_dir.is_dir():
            for sub in sorted(gog_games_dir.iterdir()):
                if sub.is_dir():
                    search_roots.append(sub)

    for root in search_roots:
        if not root.is_dir():
            continue
        from_info = _exe_from_goggame_info(root)
        if from_info:
            return from_info, root

    for root in search_roots:
        if not root.is_dir():
            continue
        top_exes = sorted(
            p for p in root.glob("*.exe")
            if not p.name.lower().startswith(_SKIP_EXE_PREFIXES)
        )
        if top_exes:
            return top_exes[0], root
        deep_exes = sorted(
            p for p in root.rglob("*.exe")
            if "prefix" not in p.relative_to(root).parts
            and "proton-prefix" not in p.relative_to(root).parts
            and not p.name.lower().startswith(_SKIP_EXE_PREFIXES)
        )
        if deep_exes:
            return deep_exes[0], root

    return None, install_dir


def run_windows_installer(
    runner: RunnerInfo,
    installer_exe: Path,
    install_dir: Path,
    on_progress: Callable[[float, str], None] | None = None,
    on_log: Callable[[str], None] | None = None,
    cancel_event: threading.Event | None = None,
    silent: bool = False,
) -> None:
    """Runs a Windows GOG Inno Setup installer under Proton or Wine."""
    installer_exe = Path(installer_exe).resolve()
    install_dir = Path(install_dir).resolve()
    install_dir.mkdir(parents=True, exist_ok=True)

    # Strip macOS quarantine attribute from downloaded .exe and sibling .bin parts
    if platform.system() == "Darwin" and shutil.which("xattr"):
        for candidate in [installer_exe, *installer_exe.parent.glob(f"{installer_exe.stem}*.bin")]:
            try:
                subprocess.run(
                    ["xattr", "-d", "com.apple.quarantine", str(candidate)],
                    check=False,
                    capture_output=True,
                )
            except OSError:
                pass

    overrides = runner_env_overrides(runner, install_dir)
    env = dict(os.environ, **overrides)

    # Inno Setup expects Windows backslash paths for /DIR= (Z:\... under Wine/Proton)
    win_dir = str(install_dir) if os.name == "nt" else ("Z:" + str(install_dir).replace("/", "\\"))
    inno_args = [f"/DIR={win_dir}"]
    if silent:
        inno_args.extend(["/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-"])
    if runner.kind == "proton":
        raw_cmd = [str(Path(runner.bin_path) / "proton"), "run", str(installer_exe), *inno_args]
    else:
        raw_cmd = [runner.bin_path, str(installer_exe), *inno_args]

    installer_cwd = installer_exe.parent if installer_exe.parent.is_dir() else install_dir
    cmd = wrap_host_command(raw_cmd, cwd=installer_cwd, env_overrides=overrides)

    if on_progress:
        on_progress(-1.0, f"Running Windows installer via {runner.name}…")
    if on_log:
        on_log(f"Running: {' '.join(cmd)}")

    proc = subprocess.Popen(
        cmd,
        cwd=str(installer_cwd),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    assert proc.stdout is not None
    tail: list[str] = []
    for line in proc.stdout:
        if cancel_event and cancel_event.is_set():
            proc.terminate()
            raise RuntimeError("Installation cancelled.")
        stripped = line.rstrip()
        if stripped:
            tail.append(stripped)
            if len(tail) > 25:
                tail.pop(0)
        if on_log:
            on_log(stripped)
    rc = proc.wait()
    if rc != 0:
        detail = "\n".join(tail[-8:])
        suffix = f"\n{detail}" if detail else ""
        raise RuntimeError(f"Windows installer exited with code {rc}.{suffix}")
    if on_progress:
        on_progress(1.0, "Installation complete")


def launch_installed_game(
    install_dir: Path,
    runner_kind: str = "native",
    runner_path: str = "",
    exe_relpath: str = "",
    extra_args: str = "",
    extra_env: dict[str, str] | None = None,
) -> subprocess.Popen:
    """Launches an installed native Linux or Windows game."""
    try:
        from .comet import ensure_comet_running

        ensure_comet_running()
    except Exception:
        pass
    install_dir = Path(install_dir)
    parsed_args = (
        shlex.split(extra_args.strip(), posix=(os.name != "nt"))
        if extra_args.strip()
        else []
    )
    overrides = dict(extra_env or {})

    try:
        from .dosbox import build_dosbox_launch_cmd

        dosbox_launch = build_dosbox_launch_cmd(install_dir, parsed_args)
        if dosbox_launch:
            db_cmd, db_cwd = dosbox_launch
            env = dict(os.environ, **overrides)
            cmd = wrap_host_command(db_cmd, cwd=db_cwd, env_overrides=overrides)
            return subprocess.Popen(cmd, cwd=str(db_cwd), env=env)
    except Exception:
        pass

    if os.name == "nt":
        # Native Windows launch (no Wine/Proton needed)
        target_exe = (install_dir / exe_relpath) if exe_relpath else None
        if not target_exe or not target_exe.is_file():
            target_exe, _eff_dir = discover_windows_game_exe(install_dir)
        if not target_exe or not target_exe.is_file():
            exes = sorted(
                p for p in install_dir.glob("*.exe")
                if not p.name.lower().startswith(("unins", "setup"))
            )
            if not exes:
                raise RuntimeError(f"No executable found in {install_dir}")
            target_exe = exes[0]
        env = dict(os.environ, **overrides)
        return subprocess.Popen([str(target_exe), *parsed_args], cwd=str(target_exe.parent), env=env)

    if platform.system() == "Darwin":
        # Native macOS .app bundle launch
        app_bundle: Path | None = None
        if install_dir.suffix.lower() == ".app" and install_dir.is_dir():
            app_bundle = install_dir
        else:
            apps = sorted(install_dir.glob("*.app"))
            if apps:
                app_bundle = apps[0]
        if app_bundle:
            env = dict(os.environ, **overrides)
            cmd = ["open", "-a", str(app_bundle)]
            if parsed_args:
                cmd.extend(["--args", *parsed_args])
            return subprocess.Popen(cmd, cwd=str(app_bundle.parent), env=env)
        # If no .app bundle and runner_kind is native, fall back to discovered macOS Wine + Metal Compat
        if (runner_kind == "native" or not runner_kind) and not (install_dir / "start.sh").is_file():
            wine_runner = pick_default_runner("")
            if wine_runner:
                runner_kind = wine_runner.kind
                runner_path = wine_runner.bin_path

    if runner_kind == "native" or not runner_kind:
        start_sh = install_dir / "start.sh"
        if start_sh.is_file():
            start_sh.chmod(start_sh.stat().st_mode | 0o755)
            raw_cmd = [str(start_sh), *parsed_args]
            cmd = wrap_host_command(raw_cmd, cwd=install_dir, env_overrides=overrides)
            env = dict(os.environ, **overrides)
            return subprocess.Popen(cmd, cwd=str(install_dir), env=env)
        raise RuntimeError(f"Could not find start.sh in {install_dir}")

    if not exe_relpath or not (install_dir / exe_relpath).is_file():
        target_exe, _eff_dir = discover_windows_game_exe(install_dir)
        if not target_exe:
            raise RuntimeError(f"No executable found in {install_dir}")
    else:
        target_exe = install_dir / exe_relpath

    if not runner_path or not Path(runner_path).exists():
        fallback = pick_default_runner("")
        if fallback:
            runner_kind = fallback.kind
            runner_path = fallback.bin_path
        else:
            raise RuntimeError(
                "No Wine or Proton runner found. Install Wine + Metal Compatibility tools in Preferences."
            )

    runner = RunnerInfo(kind=runner_kind, name=runner_kind, bin_path=runner_path)
    overrides = {**runner_env_overrides(runner, install_dir), **overrides}
    # Register Comet's GalaxyCommunication.exe dummy service inside the Wine/Proton prefix
    # so Windows GOG Galaxy multiplayer, matchmaking, and achievements connect to Comet.
    try:
        from .comet import ensure_galaxy_dummy_service_in_prefix

        if runner_kind == "proton" and overrides.get("STEAM_COMPAT_DATA_PATH"):
            ensure_galaxy_dummy_service_in_prefix(Path(overrides["STEAM_COMPAT_DATA_PATH"]) / "pfx")
        elif overrides.get("WINEPREFIX"):
            ensure_galaxy_dummy_service_in_prefix(Path(overrides["WINEPREFIX"]))
    except Exception:
        pass
    env = dict(os.environ, **overrides)
    if runner_kind == "proton":
        raw_cmd = [str(Path(runner_path) / "proton"), "run", str(target_exe), *parsed_args]
    else:
        raw_cmd = [runner_path or "wine", str(target_exe), *parsed_args]
    cmd = wrap_host_command(raw_cmd, cwd=target_exe.parent, env_overrides=overrides)
    return subprocess.Popen(cmd, cwd=str(target_exe.parent), env=env)
