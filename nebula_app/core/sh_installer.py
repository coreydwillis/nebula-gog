"""Native GOG Linux .sh (Makeself + MojoSetup + ZIP) inspector and installer.

Reads metadata, EULA text, icon/splash art, and game payloads directly from the
appended ZIP archive inside GOG .sh installers: no chmod +x, no GTK2/MojoSetup,
no terminal EULA 'y' spam, and native handling of GOG split_files without yad.
"""
from __future__ import annotations

import os
import re
import shutil
import stat
import subprocess
import threading
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

NOARCH_PREFIX = "data/noarch/"
COPY_CHUNK_SIZE = 1024 * 1024  # 1 MiB


class InstallerError(RuntimeError):
    """Raised when inspecting or installing a GOG archive fails."""


@dataclass
class ShInstallerInfo:
    path: Path
    title: str
    version: str = ""
    build_id: str = ""
    language: str = ""
    gog_id: str = ""
    eula_text: str = ""
    icon_bytes: bytes | None = None
    splash_bytes: bytes | None = None
    total_bytes: int = 0
    file_count: int = 0
    has_split_files: bool = False
    has_postinst: bool = False
    split_entries: list[str] = field(default_factory=list)

    @property
    def suggested_folder_name(self) -> str:
        safe = re.sub(r'[<>:"/\\|?*]+', "", self.title).strip(" .")
        return safe or self.path.stem


def _parse_gameinfo(raw: str, fallback_title: str) -> tuple[str, str, str, str, str]:
    lines = [line.strip() for line in raw.splitlines()]
    title = lines[0] if len(lines) > 0 and lines[0] else fallback_title
    version = lines[1] if len(lines) > 1 else ""
    build_id = lines[2] if len(lines) > 2 else ""
    language = lines[3] if len(lines) > 3 else ""
    gog_id = lines[4] if len(lines) > 4 else ""
    return title, version, build_id, language, gog_id


def _find_eula_entry(names: list[str]) -> str | None:
    preferred = [
        f"{NOARCH_PREFIX}docs/End User License Agreement.txt",
        f"{NOARCH_PREFIX}docs/EULA.txt",
        f"{NOARCH_PREFIX}docs/eula.txt",
    ]
    name_set = set(names)
    for candidate in preferred:
        if candidate in name_set:
            return candidate
    for name in names:
        low = name.lower()
        if low.startswith(f"{NOARCH_PREFIX}docs/") and (
            "eula" in low or "license" in low or "agreement" in low
        ):
            return name
    return None


def _pretty_title_from_filename(path: Path) -> str:
    stem = path.stem
    stem = re.sub(r"^gog_", "", stem, flags=re.IGNORECASE)
    stem = re.sub(r"_[0-9][0-9._-]+$", "", stem)
    return stem.replace("_", " ").strip().title() or path.stem


def inspect_sh_installer(path: Path) -> ShInstallerInfo:
    """Inspects a GOG Linux .sh installer without executing it."""
    path = Path(path)
    if not path.is_file():
        raise InstallerError(f"Installer file not found: {path}")
    try:
        zf = zipfile.ZipFile(path, "r")
    except zipfile.BadZipFile as exc:
        raise InstallerError(
            f"'{path.name}' does not look like a standard GOG MojoSetup/ZIP installer."
        ) from exc

    with zf:
        infos = zf.infolist()
        names = [i.filename for i in infos]
        name_set = set(names)

        fallback_title = _pretty_title_from_filename(path)
        title = fallback_title
        version = build_id = language = gog_id = ""
        gameinfo_entry = f"{NOARCH_PREFIX}gameinfo"
        if gameinfo_entry in name_set:
            raw_info = zf.read(gameinfo_entry).decode("utf-8", "replace")
            title, version, build_id, language, gog_id = _parse_gameinfo(
                raw_info, fallback_title
            )

        eula_text = ""
        eula_entry = _find_eula_entry(names)
        if eula_entry:
            eula_text = zf.read(eula_entry).decode("utf-8", "replace").strip()

        icon_bytes = None
        for icon_entry in (f"{NOARCH_PREFIX}support/icon.png",):
            if icon_entry in name_set:
                icon_bytes = zf.read(icon_entry)
                break

        splash_bytes = None
        if "meta/splash.png" in name_set:
            splash_bytes = zf.read("meta/splash.png")

        split_entries: list[str] = []
        split_entry = f"{NOARCH_PREFIX}support/split_files"
        if split_entry in name_set:
            raw_splits = zf.read(split_entry).decode("utf-8", "replace")
            split_entries = [line.strip() for line in raw_splits.splitlines() if line.strip()]

        has_postinst = f"{NOARCH_PREFIX}support/postinst.sh" in name_set

        has_noarch = any(n.startswith(NOARCH_PREFIX) for n in names)
        total_bytes = 0
        file_count = 0
        for zi in infos:
            if zi.is_dir():
                continue
            if has_noarch and not zi.filename.startswith(NOARCH_PREFIX):
                continue
            total_bytes += zi.file_size
            file_count += 1

        return ShInstallerInfo(
            path=path,
            title=title,
            version=version,
            build_id=build_id,
            language=language,
            gog_id=gog_id,
            eula_text=eula_text,
            icon_bytes=icon_bytes,
            splash_bytes=splash_bytes,
            total_bytes=total_bytes,
            file_count=file_count,
            has_split_files=bool(split_entries),
            has_postinst=has_postinst,
            split_entries=split_entries,
        )


def _safe_target(base_dir: Path, rel_path: str) -> Path | None:
    rel = rel_path.lstrip("/")
    if not rel:
        return None
    target = (base_dir / rel).resolve()
    base_resolved = base_dir.resolve()
    try:
        target.relative_to(base_resolved)
    except ValueError:
        return None
    return target


def _is_standard_split_postinst(postinst_path: Path) -> bool:
    """Returns True when postinst.sh only reassembles support/split_files via yad."""
    try:
        text = postinst_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    return "SplitFilesList" in text and "split*" in text and "yad/yad.sh" in text


def _reassemble_split_files(
    install_dir: Path,
    split_entries: list[str],
    on_progress: Callable[[float, str], None] | None,
    on_log: Callable[[str], None] | None,
    cancel_event: threading.Event | None,
    progress_start: float,
    progress_end: float,
) -> None:
    """Reassembles GOG .split* files natively with progress (avoiding yad)."""
    work: list[tuple[Path, list[Path]]] = []
    total_split_bytes = 0
    for rel in split_entries:
        target = _safe_target(install_dir, rel)
        if not target:
            continue
        parent = target.parent
        prefix = target.name + ".split"
        parts = sorted(
            p for p in parent.iterdir() if p.is_file() and p.name.startswith(prefix)
        ) if parent.is_dir() else []
        if not parts:
            continue
        work.append((target, parts))
        total_split_bytes += sum(p.stat().st_size for p in parts)

    if not work:
        return

    done_bytes = 0
    for target, parts in work:
        if on_log:
            on_log(f"Reassembling {target.name} ({len(parts)} parts)…")
        with open(target, "wb") as out:
            for part in parts:
                if cancel_event and cancel_event.is_set():
                    out.close()
                    target.unlink(missing_ok=True)
                    raise InstallerError("Installation cancelled.")
                with open(part, "rb") as src:
                    while True:
                        if cancel_event and cancel_event.is_set():
                            out.close()
                            target.unlink(missing_ok=True)
                            raise InstallerError("Installation cancelled.")
                        chunk = src.read(COPY_CHUNK_SIZE)
                        if not chunk:
                            break
                        out.write(chunk)
                        done_bytes += len(chunk)
                        if on_progress and total_split_bytes > 0:
                            frac = progress_start + (progress_end - progress_start) * (
                                done_bytes / total_split_bytes
                            )
                            on_progress(min(frac, 0.99), f"Reassembling {target.name}…")
        for part in parts:
            part.unlink(missing_ok=True)


def install_sh_game(
    installer_path: Path,
    install_dir: Path,
    on_progress: Callable[[float, str], None] | None = None,
    on_log: Callable[[str], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> ShInstallerInfo:
    """Extracts a GOG Linux .sh installer cleanly into install_dir."""
    info = inspect_sh_installer(installer_path)
    install_dir = Path(install_dir)
    created_root = not install_dir.exists()
    install_dir.mkdir(parents=True, exist_ok=True)

    extract_weight = 0.85 if info.has_split_files else 0.98
    extracted_bytes = 0
    last_reported_pct = -1

    try:
        with zipfile.ZipFile(installer_path, "r") as zf:
            entries = zf.infolist()
            has_noarch = any(e.filename.startswith(NOARCH_PREFIX) for e in entries)

            if on_log:
                on_log(
                    f"Extracting {info.title} ({info.file_count} files, "
                    f"{info.total_bytes / (1024 * 1024):.1f} MiB)…"
                )

            for zi in entries:
                if cancel_event and cancel_event.is_set():
                    raise InstallerError("Installation cancelled.")

                fname = zi.filename
                if has_noarch:
                    if not fname.startswith(NOARCH_PREFIX):
                        continue
                    rel = fname[len(NOARCH_PREFIX) :]
                else:
                    rel = fname

                if not rel:
                    continue

                target = _safe_target(install_dir, rel)
                if target is None:
                    continue

                unix_mode = (zi.external_attr >> 16) & 0xFFFF

                if zi.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                    continue

                target.parent.mkdir(parents=True, exist_ok=True)

                # Preserve symlinks stored in the archive.
                if stat.S_ISLNK(unix_mode):
                    link_target = zf.read(zi).decode("utf-8", "replace")
                    if target.exists() or target.is_symlink():
                        target.unlink()
                    os.symlink(link_target, target)
                    continue

                with zf.open(zi, "r") as src, open(target, "wb") as dst:
                    while True:
                        if cancel_event and cancel_event.is_set():
                            raise InstallerError("Installation cancelled.")
                        chunk = src.read(COPY_CHUNK_SIZE)
                        if not chunk:
                            break
                        dst.write(chunk)
                        extracted_bytes += len(chunk)
                        if on_progress and info.total_bytes > 0:
                            frac = extract_weight * (extracted_bytes / info.total_bytes)
                            pct = int(frac * 100)
                            if pct != last_reported_pct:
                                last_reported_pct = pct
                                on_progress(
                                    min(frac, extract_weight),
                                    f"Extracting {target.name}… ({pct}%)",
                                )

                # Restore UNIX permissions from the ZIP header.
                perm = stat.S_IMODE(unix_mode)
                if perm:
                    os.chmod(target, perm)

        # Ensure key launch/support scripts are executable.
        for script_rel in ("start.sh", "support/gog-system-report.sh"):
            script_path = install_dir / script_rel
            if script_path.is_file():
                script_path.chmod(script_path.stat().st_mode | 0o755)

        # Handle split_files natively (avoids broken yad/GTK2 popup in postinst.sh).
        if info.has_split_files:
            _reassemble_split_files(
                install_dir,
                info.split_entries,
                on_progress=on_progress,
                on_log=on_log,
                cancel_event=cancel_event,
                progress_start=extract_weight,
                progress_end=0.98,
            )

        # Run custom postinst.sh only when it does more than split_files reassembly.
        postinst = install_dir / "support" / "postinst.sh"
        if postinst.is_file() and not (
            info.has_split_files and _is_standard_split_postinst(postinst)
        ):
            if on_progress:
                on_progress(0.98, "Running post-install script…")
            if on_log:
                on_log("Running support/postinst.sh…")
            postinst.chmod(postinst.stat().st_mode | 0o755)
            proc = subprocess.run(
                [str(postinst)],
                cwd=str(postinst.parent),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                check=False,
            )
            if proc.stdout and on_log:
                for line in proc.stdout.splitlines():
                    on_log(line)
            if proc.returncode != 0 and on_log:
                on_log(f"Post-install exited with status {proc.returncode} (continuing).")

        if on_progress:
            on_progress(1.0, "Installation complete")
        if on_log:
            on_log(f"Installed {info.title} to {install_dir}")
        return info

    except Exception:
        if cancel_event and cancel_event.is_set() and created_root:
            shutil.rmtree(install_dir, ignore_errors=True)
        raise


def free_space_bytes(path: Path) -> int | None:
    """Returns available bytes on the filesystem containing path (or nearest parent)."""
    probe = Path(path)
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    try:
        return shutil.disk_usage(probe).free
    except OSError:
        return None
