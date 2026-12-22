"""Cross-device library metadata sync:
1. Two-way GOG Account sync for Tags and Hidden Games (embed.gog.com).
2. Optional user Sync Folder (Syncthing, Nextcloud, iCloud, OneDrive, Dropbox, Google Drive)
   that merges Tags, Saved Views, Star Ratings, Notes, Hidden flags, Launch Args, and Custom Covers.

Never syncs credentials (tokens.json / accounts.json).
"""
from __future__ import annotations

import json
import shutil
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from .network import open_https

from .. import VERSION
from .config import _atomic_write_json, load_config
from .gog_auth import GogTokens, ensure_valid_tokens, refresh_tokens
from .tags import SavedView, add_game_tag, load_all_tags, load_saved_views, save_all_tags, save_saved_views
from .user_data import UserGameMeta, custom_covers_dir, get_user_meta, load_all_user_meta, save_user_meta

USER_AGENT = f"Nebula/{VERSION}"
SYNC_FILENAME = "nebula_library_sync.json"


def _gog_request_json(
    url: str,
    tokens: GogTokens,
    *,
    method: str = "GET",
    timeout: int = 12,
) -> Any:
    if tokens.is_expired:
        tokens = refresh_tokens(tokens)
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
            "Authorization": f"Bearer {tokens.access_token}",
        },
        method=method,
    )
    with open_https(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8", errors="replace").strip()
        return json.loads(raw) if raw else {}


def parse_gog_filtered_tags_and_hidden(
    page_data: dict[str, Any],
) -> tuple[dict[int, list[str]], set[int]]:
    """Extracts ({product_id: [tag_names]}, {hidden_product_ids}) from getFilteredProducts JSON."""
    tag_map: dict[str, str] = {}
    for t in page_data.get("tags") or []:
        if isinstance(t, dict) and t.get("id") and t.get("name"):
            tag_map[str(t["id"])] = str(t["name"]).strip()

    tags_by_pid: dict[int, list[str]] = {}
    hidden_pids: set[int] = set()
    for p in page_data.get("products") or []:
        if not isinstance(p, dict):
            continue
        try:
            pid = int(p.get("id") or 0)
        except (TypeError, ValueError):
            continue
        if pid <= 0:
            continue
        raw_tags = p.get("tags") or []
        resolved: list[str] = []
        for rt in raw_tags:
            name = tag_map.get(str(rt), str(rt) if not str(rt).isdigit() else "")
            if name and name not in resolved:
                resolved.append(name)
        if resolved:
            tags_by_pid[pid] = resolved
        if p.get("isHidden") or p.get("hidden"):
            hidden_pids.add(pid)
    return tags_by_pid, hidden_pids


def pull_gog_tags_and_hidden(tokens: GogTokens | None = None) -> dict[str, int]:
    """Pulls tags and hidden games from the signed-in GOG account and merges them locally."""
    tok = tokens or ensure_valid_tokens()
    if not tok:
        return {"tags_merged": 0, "hidden_merged": 0}

    tags_merged = 0
    hidden_merged = 0
    for hidden_flag in (0, 1):
        page = 1
        while page <= 20:
            url = (
                "https://embed.gog.com/account/getFilteredProducts"
                f"?mediaType=1&hiddenFlag={hidden_flag}&page={page}"
            )
            try:
                data = _gog_request_json(url, tok)
            except Exception:
                break
            if not isinstance(data, dict):
                break
            tags_by_pid, hidden_pids = parse_gog_filtered_tags_and_hidden(data)
            if hidden_flag == 1:
                for p in data.get("products") or []:
                    if isinstance(p, dict) and p.get("id"):
                        try:
                            hidden_pids.add(int(p["id"]))
                        except (TypeError, ValueError):
                            pass

            for pid, tag_names in tags_by_pid.items():
                gkey = f"gog-{pid}"
                for tname in tag_names:
                    add_game_tag(gkey, tname)
                    tags_merged += 1
            for pid in hidden_pids:
                gkey = f"gog-{pid}"
                um = get_user_meta(gkey)
                if not um.hidden:
                    um.hidden = True
                    save_user_meta(gkey, um)
                    hidden_merged += 1

            total_pages = int(data.get("totalPages") or 1)
            if page >= total_pages:
                break
            page += 1
    return {"tags_merged": tags_merged, "hidden_merged": hidden_merged}


def push_gog_hidden_state(
    product_id: int, hidden: bool, tokens: GogTokens | None = None
) -> bool:
    """Best-effort sync of a game's hidden flag back to the user's GOG account."""
    if not product_id:
        return False
    tok = tokens or ensure_valid_tokens()
    if not tok:
        return False
    action = "hideProduct" if hidden else "revealProduct"
    url = f"https://embed.gog.com/account/{action}/{int(product_id)}"
    try:
        _gog_request_json(url, tok, method="POST", timeout=8)
        return True
    except Exception:
        return False


def push_gog_tag(
    product_id: int,
    tag: str,
    *,
    remove: bool = False,
    tokens: GogTokens | None = None,
) -> bool:
    """Best-effort sync of a game tag addition/removal back to the user's GOG account."""
    clean = (tag or "").strip()
    if not product_id or not clean:
        return False
    tok = tokens or ensure_valid_tokens()
    if not tok:
        return False
    try:
        # Resolve or create tag ID on GOG account
        add_url = f"https://embed.gog.com/account/tags/add?name={urllib.parse.quote(clean)}"
        res = _gog_request_json(add_url, tok, method="POST", timeout=8)
        tag_id = str(res.get("id") or "") if isinstance(res, dict) else ""
        if not tag_id:
            return False
        op = "detach" if remove else "attach"
        op_url = (
            f"https://embed.gog.com/account/tags/{op}"
            f"?product_id={int(product_id)}&tag_id={urllib.parse.quote(tag_id)}"
        )
        _gog_request_json(op_url, tok, method="POST", timeout=8)
        return True
    except Exception:
        return False


# ---- Optional Cross-Device Sync Folder ----

def _safe_basename(name: str) -> str:
    base = Path(name or "").name
    if not base or base in (".", ".."):
        return ""
    return base


def sync_with_folder(folder: Path | str | None = None) -> dict[str, Any]:
    """Merges local Tags, Saved Views, User Meta, and Custom Covers with a shared Sync Folder."""
    folder_str = str(folder) if folder is not None else str(load_config().get("sync_folder") or "")
    if not folder_str.strip():
        return {"ok": False, "error": "No Sync Folder configured."}

    sync_root = Path(folder_str).expanduser()
    sync_root.mkdir(parents=True, exist_ok=True)
    sync_file = sync_root / SYNC_FILENAME
    sync_covers = sync_root / "covers"
    sync_covers.mkdir(parents=True, exist_ok=True)

    remote: dict[str, Any] = {}
    if sync_file.is_file():
        try:
            loaded = json.loads(sync_file.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                remote = loaded
        except (OSError, ValueError):
            remote = {}

    # 1. Merge Tags (union per game)
    local_tags = load_all_tags()
    remote_tags = remote.get("tags") if isinstance(remote.get("tags"), dict) else {}
    merged_tags: dict[str, list[str]] = {}
    for gkey in set(local_tags.keys()) | set(remote_tags.keys()):
        l_list = [str(t) for t in (local_tags.get(gkey) or []) if str(t).strip()]
        r_list = [str(t) for t in (remote_tags.get(gkey) or []) if str(t).strip()]
        combined = sorted(set(l_list) | set(r_list), key=str.lower)
        if combined:
            merged_tags[gkey] = combined
    save_all_tags(merged_tags)

    # 2. Merge Saved Views (by id, local wins on conflict)
    local_views = {v.id: v for v in load_saved_views()}
    remote_views_raw = remote.get("saved_views") if isinstance(remote.get("saved_views"), list) else []
    merged_views: dict[str, SavedView] = {}
    for rv in remote_views_raw:
        if isinstance(rv, dict) and rv.get("id") and rv.get("name"):
            sv = SavedView.from_dict(rv)
            merged_views[sv.id] = sv
    for vid, sv in local_views.items():
        merged_views[vid] = sv
    save_saved_views(list(merged_views.values()))

    # 3. Merge User Meta (ratings, notes, hidden, launch_args, env_vars, cloud_sync_enabled, covers)
    local_meta = load_all_user_meta()
    remote_meta = remote.get("user_meta") if isinstance(remote.get("user_meta"), dict) else {}
    local_covers_dir = custom_covers_dir()
    merged_meta_out: dict[str, dict[str, Any]] = {}
    covers_synced = 0

    for gkey in set(local_meta.keys()) | set(remote_meta.keys()):
        lm = local_meta.get(gkey) or UserGameMeta()
        rm_raw = remote_meta.get(gkey) if isinstance(remote_meta.get(gkey), dict) else {}
        rm = UserGameMeta.from_dict(rm_raw) if rm_raw else UserGameMeta()

        merged = UserGameMeta(
            rating=lm.rating if lm.rating > 0 else rm.rating,
            notes=lm.notes if lm.notes.strip() else rm.notes,
            hidden=lm.hidden or rm.hidden,
            custom_cover=lm.custom_cover,
            launch_args=lm.launch_args if lm.launch_args.strip() else rm.launch_args,
            env_vars=lm.env_vars if lm.env_vars.strip() else rm.env_vars,
            cloud_sync_enabled=lm.cloud_sync_enabled and rm.cloud_sync_enabled,
        )

        # Sync custom cover image by basename (never storing machine-specific paths in sync JSON)
        cover_name = ""
        if lm.custom_cover and Path(lm.custom_cover).is_file():
            cover_name = _safe_basename(lm.custom_cover)
            if cover_name:
                dest_cov = sync_covers / cover_name
                if not dest_cov.is_file():
                    try:
                        shutil.copy2(lm.custom_cover, dest_cov)
                        covers_synced += 1
                    except OSError:
                        pass
        elif rm_raw.get("custom_cover_name"):
            cover_name = _safe_basename(str(rm_raw["custom_cover_name"]))
            src_cov = sync_covers / cover_name if cover_name else None
            if src_cov and src_cov.is_file():
                local_dest = local_covers_dir / cover_name
                if not local_dest.is_file():
                    try:
                        shutil.copy2(src_cov, local_dest)
                        covers_synced += 1
                    except OSError:
                        pass
                merged.custom_cover = str(local_dest)

        save_user_meta(gkey, merged)
        d = merged.to_dict()
        d["custom_cover"] = ""
        if cover_name:
            d["custom_cover_name"] = cover_name
        merged_meta_out[gkey] = d

    payload = {
        "schema_version": 1,
        "updated_at": time.time(),
        "tags": merged_tags,
        "saved_views": [v.to_dict() for v in merged_views.values()],
        "user_meta": merged_meta_out,
    }
    _atomic_write_json(sync_file, payload)
    return {
        "ok": True,
        "sync_file": str(sync_file),
        "games_with_tags": len(merged_tags),
        "saved_views": len(merged_views),
        "user_meta_entries": len(merged_meta_out),
        "covers_synced": covers_synced,
    }
