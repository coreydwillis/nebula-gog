"""Portable Backup & Restore for Nebula's user-definable local databases.

Exports and restores tags, saved views, ratings, personal notes, hidden games,
launch parameters, playtime, custom covers, cloud-save folder mappings,
companion preferences, and app settings into a single .zip archive.

Intentionally excludes tokens.json so backups never leak GOG credentials.
"""
from __future__ import annotations

import datetime
import json
import zipfile
from dataclasses import dataclass
from pathlib import Path

from .. import VERSION
from .config import _atomic_write_json, config_dir, data_dir
from .user_data import custom_covers_dir

BACKUP_FORMAT_VERSION = 1

CONFIG_FILES = (
    "config.json",
    "views.json",
    "cloud_folders.json",
    "companion_prefs.json",
    "companions.json",
)

DATA_FILES = (
    "tags.json",
    "user_meta.json",
    "playtime.json",
)


@dataclass
class BackupSummary:
    files_count: int
    covers_count: int
    path: Path


def default_backup_filename() -> str:
    stamp = datetime.date.today().isoformat()
    return f"nebula-backup-{stamp}.zip"


def export_backup(dest_zip: Path) -> BackupSummary:
    """Exports Nebula's user databases and custom covers into a portable .zip file."""
    dest_zip = Path(dest_zip)
    dest_zip.parent.mkdir(parents=True, exist_ok=True)

    cdir = config_dir()
    ddir = data_dir()
    covers_dir = custom_covers_dir()

    included_files: list[str] = []
    covers_count = 0

    with zipfile.ZipFile(dest_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name in CONFIG_FILES:
            src = cdir / name
            if src.is_file():
                arc = f"config/{name}"
                zf.write(src, arc)
                included_files.append(arc)

        for name in DATA_FILES:
            src = ddir / name
            if src.is_file():
                arc = f"data/{name}"
                zf.write(src, arc)
                included_files.append(arc)

        if covers_dir.is_dir():
            for img in sorted(covers_dir.iterdir()):
                if img.is_file():
                    arc = f"data/custom_covers/{img.name}"
                    zf.write(img, arc)
                    included_files.append(arc)
                    covers_count += 1

        manifest = {
            "format_version": BACKUP_FORMAT_VERSION,
            "app_version": VERSION,
            "created_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "files": included_files,
        }
        zf.writestr("manifest.json", json.dumps(manifest, indent=2) + "\n")

    return BackupSummary(
        files_count=len(included_files) - covers_count,
        covers_count=covers_count,
        path=dest_zip,
    )


def import_backup(src_zip: Path) -> BackupSummary:
    """Restores Nebula's user databases and custom covers from a backup .zip file."""
    src_zip = Path(src_zip)
    if not src_zip.is_file():
        raise FileNotFoundError(f"Backup file not found: {src_zip}")

    try:
        zf = zipfile.ZipFile(src_zip, "r")
    except zipfile.BadZipFile as exc:
        raise ValueError("Selected file is not a valid Nebula backup archive.") from exc

    cdir = config_dir()
    ddir = data_dir()
    covers_dir = custom_covers_dir()

    restored_files = 0
    restored_covers = 0

    with zf:
        if "manifest.json" not in zf.namelist():
            raise ValueError("Archive is missing manifest.json and is not a Nebula backup.")

        for name in CONFIG_FILES:
            arc = f"config/{name}"
            if arc in zf.namelist():
                raw = json.loads(zf.read(arc).decode("utf-8"))
                _atomic_write_json(cdir / name, raw)
                restored_files += 1

        for name in DATA_FILES:
            arc = f"data/{name}"
            if arc in zf.namelist():
                raw = json.loads(zf.read(arc).decode("utf-8"))
                # Remap custom_cover paths to this machine's custom_covers_dir()
                if name == "user_meta.json" and isinstance(raw, dict):
                    for entry in raw.values():
                        if isinstance(entry, dict) and entry.get("custom_cover"):
                            leaf = Path(str(entry["custom_cover"]).replace("\\", "/")).name
                            entry["custom_cover"] = str(covers_dir / leaf)
                _atomic_write_json(ddir / name, raw)
                restored_files += 1

        for zi in zf.infolist():
            if zi.is_dir():
                continue
            if zi.filename.startswith("data/custom_covers/"):
                leaf = Path(zi.filename).name
                if not leaf or leaf in (".", ".."):
                    continue
                dest = covers_dir / leaf
                dest.write_bytes(zf.read(zi))
                restored_covers += 1

    return BackupSummary(
        files_count=restored_files,
        covers_count=restored_covers,
        path=src_zip,
    )
