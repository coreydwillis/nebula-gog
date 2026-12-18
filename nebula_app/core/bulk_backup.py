"""Bulk Offline Installer Backup scanner & storage space calculator (Issue #1).

Scans the signed-in GOG account's owned games in parallel, collects offline
installers (plus optional DLCs & bonus extras) with parsed byte sizes, and
computes total required storage vs. available free disk space.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import re
import shutil
import threading
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable

from .config import current_os
from .downloads import format_bytes
from .gog_auth import (
    GogTokens,
    ensure_valid_tokens,
    fetch_game_account_details,
    fetch_owned_games,
)

_SIZE_RE = re.compile(r"([0-9]+(?:\.[0-9]+)?)\s*(B|KB|KiB|MB|MiB|GB|GiB|TB|TiB)", re.IGNORECASE)
_UNIT_MULT = {
    "b": 1,
    "kb": 1024,
    "kib": 1024,
    "mb": 1024**2,
    "mib": 1024**2,
    "gb": 1024**3,
    "gib": 1024**3,
    "tb": 1024**4,
    "tib": 1024**4,
}


def parse_size_to_bytes(size_text: str) -> int:
    """Parses GOG size strings like '1.4 GB' or '512 MB' into approximate byte counts."""
    m = _SIZE_RE.search(size_text or "")
    if not m:
        return 0
    val = float(m.group(1))
    mult = _UNIT_MULT.get(m.group(2).lower(), 1)
    return int(round(val * mult))


@dataclass
class BackupCandidate:
    id: str
    product_id: int
    game_title: str
    item_name: str
    kind: str  # "installer" | "dlc" | "extra"
    os_name: str
    language: str
    size_text: str
    size_bytes: int
    downlink: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _matches_os(item_os: str, os_filter: str) -> bool:
    filt = (os_filter or "all").lower()
    if filt == "all":
        return True
    if filt == "current":
        cur = current_os()
        filt = "mac" if cur == "macos" else cur
    norm = (item_os or "").lower()
    if filt in ("mac", "macos", "osx"):
        return norm in ("mac", "macos", "osx")
    return norm == filt


def scan_account_backup_items(
    tokens: GogTokens | None = None,
    *,
    os_filter: str = "current",
    include_dlcs: bool = False,
    include_extras: bool = False,
    on_progress: Callable[[int, int, str], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> list[BackupCandidate]:
    """Scans owned GOG games in parallel and returns downloadable BackupCandidates."""
    tok = tokens or ensure_valid_tokens()
    if not tok:
        raise RuntimeError("Sign in to GOG first to scan offline installers.")

    games = fetch_owned_games(tok)
    total = len(games)
    if total == 0:
        return []

    results: list[BackupCandidate] = []
    done = 0

    def _fetch_one(g):
        if cancel_event and cancel_event.is_set():
            return []
        try:
            details = fetch_game_account_details(tok, g.product_id)
        except Exception:
            return []
        items: list[BackupCandidate] = []
        for idx, inst in enumerate(details.installers):
            if not _matches_os(inst.os_name, os_filter):
                continue
            sb = parse_size_to_bytes(inst.size_text)
            items.append(
                BackupCandidate(
                    id=f"inst-{g.product_id}-{idx}",
                    product_id=g.product_id,
                    game_title=g.title,
                    item_name=inst.name or f"{g.title} ({inst.os_name})",
                    kind="installer",
                    os_name=inst.os_name,
                    language=inst.language,
                    size_text=inst.size_text or format_bytes(sb),
                    size_bytes=sb,
                    downlink=inst.downlink,
                )
            )
        if include_dlcs:
            for d_idx, dlc in enumerate(details.dlcs):
                for i_idx, inst in enumerate(dlc.installers):
                    if not _matches_os(inst.os_name, os_filter):
                        continue
                    sb = parse_size_to_bytes(inst.size_text)
                    items.append(
                        BackupCandidate(
                            id=f"dlc-{g.product_id}-{d_idx}-{i_idx}",
                            product_id=g.product_id,
                            game_title=g.title,
                            item_name=f"DLC: {dlc.title}",
                            kind="dlc",
                            os_name=inst.os_name,
                            language=inst.language,
                            size_text=inst.size_text or format_bytes(sb),
                            size_bytes=sb,
                            downlink=inst.downlink,
                        )
                    )
        if include_extras:
            for e_idx, ex in enumerate(details.extras):
                sb = parse_size_to_bytes(ex.size_text)
                items.append(
                    BackupCandidate(
                        id=f"extra-{g.product_id}-{e_idx}",
                        product_id=g.product_id,
                        game_title=g.title,
                        item_name=f"Extra: {ex.name}",
                        kind="extra",
                        os_name="all",
                        language="",
                        size_text=ex.size_text or format_bytes(sb),
                        size_bytes=sb,
                        downlink=ex.downlink,
                    )
                )
        return items

    with ThreadPoolExecutor(max_workers=6, thread_name_prefix="nebula-scan") as pool:
        futs = {pool.submit(_fetch_one, g): g for g in games}
        for fut in as_completed(futs):
            if cancel_event and cancel_event.is_set():
                break
            g = futs[fut]
            done += 1
            try:
                results.extend(fut.result())
            except Exception:
                pass
            if on_progress:
                on_progress(done, total, g.title)

    results.sort(key=lambda c: (c.game_title.lower(), c.kind, c.item_name.lower()))
    return results


def compute_backup_space(
    selected: list[BackupCandidate], dest_dir: Path | str
) -> dict[str, Any]:
    """Calculates total required space vs. free disk space on the destination drive."""
    total_bytes = sum(max(0, c.size_bytes) for c in selected)
    path = Path(dest_dir).expanduser()
    check_path = path if path.exists() else path.parent
    while not check_path.exists() and check_path != check_path.parent:
        check_path = check_path.parent
    try:
        free_bytes = shutil.disk_usage(check_path).free
    except OSError:
        free_bytes = 0
    return {
        "count": len(selected),
        "total_bytes": total_bytes,
        "free_bytes": free_bytes,
        "total_human": format_bytes(total_bytes),
        "free_human": format_bytes(free_bytes),
        "fits": free_bytes == 0 or total_bytes <= free_bytes,
    }
