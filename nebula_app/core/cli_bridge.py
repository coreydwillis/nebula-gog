"""Cross-platform JSON CLI bridge for native macOS (SwiftUI) and Windows (WPF) UIs.

Usage:
    python3 -m nebula_app.core.cli_bridge <command> [args...]

Every command prints a single JSON object to stdout: {"ok": true, "data": ...}
or {"ok": false, "error": "..."}.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Any

from .network import require_https, gog_headers
from .detail_layout import LIBRARY_VIEW_IDS

from .achievements import (
    clear_game_achievement,
    compare_game_achievements_with_friend,
    fetch_game_achievements,
)
from .backup import default_backup_filename, export_backup, import_backup
from .bulk_backup import compute_backup_space, scan_account_backup_items
from .cloud_saves import (
    auto_sync_cloud_saves,
    detect_cloud_conflicts,
    fetch_cloud_quota,
    open_cloud_session,
    sync_cloud_saves,
)
from .comet import comet_status, download_comet, ensure_comet_ready_async, ensure_comet_running, stop_comet
from .companions import (
    check_companion_update,
    download_and_install_companion,
    find_companion_by_id,
    find_companion_for_game,
    find_companions_for_game,
    get_installed_companion_version,
    get_use_companion_on_play,
    is_companion_installed,
    launch_companion,
    set_use_companion_on_play,
    should_launch_with_companion,
)
from .config import (
    ALL_DETAILS_COLUMNS,
    default_offline_installers_dir,
    load_config,
    nebula_downloads_dir,
    reset_all_data,
    save_config,
)
from .dlc_manager import (
    fetch_game_dlcs_and_languages,
    record_dlc_installed,
    set_game_language,
)
from .galaxy_builds import GalaxyBuild, check_build_update, fetch_game_builds, get_pinned_build, set_pinned_build
from .galaxy_depot import apply_galaxy_build
from .galaxy_social import (
    block_user,
    fetch_blocked_users,
    fetch_chat_messages,
    fetch_cloud_playtime,
    fetch_friend_invitations,
    fetch_friends_with_presence,
    fetch_game_reviews,
    fetch_game_stats_and_leaderboards,
    fetch_leaderboard_entries,
    fetch_user_profile,
    remove_friend,
    respond_friend_invitation,
    search_gog_users,
    send_chat_message,
    send_friend_invitation,
    send_game_invitation,
    set_user_status,
    unblock_user,
)
from .notifications import send_desktop_notification
from .gog_auth import (
    SUCCESS_PREFIX,
    build_login_url,
    clear_tokens,
    download_installer,
    ensure_valid_tokens,
    exchange_code,
    extract_auth_code,
    fetch_game_account_details,
    fetch_owned_games,
    find_installer_parts,
    list_accounts,
    load_tokens,
    pick_preferred_installer,
    refresh_tokens,
    remove_account,
    switch_account,
)
from .gog_metadata import fetch_store_metadata
from .library import (
    build_library,
    clear_cached_remote_games,
    load_cached_remote_games,
    save_cached_remote_games,
)
from .library_sync import (
    pull_gog_tags_and_hidden,
    push_gog_hidden_state,
    push_gog_tag,
    sync_with_folder,
)
from .playtime import format_playtime, merge_cloud_playtime, track_process_playtime
from .dosbox import dosbox_staging_status, install_dosbox_staging
from .steam_shortcuts import (
    add_steam_shortcut,
    is_steam_shortcut_installed,
    remove_steam_shortcut,
)
from .metal_compat import (
    install_dxmt,
    install_dxvk,
    install_macos_wine_engine,
    install_metal_compat_bundle,
    metal_compat_status,
)
from .runner import (
    discover_windows_game_exe,
    launch_installed_game,
    pick_default_runner,
    run_windows_installer,
)
from .selfupdate import apply_self_update, can_self_install, check_for_update, get_installed_tag
from .tags import (
    SavedView,
    add_game_tag,
    add_saved_view,
    all_known_tags,
    delete_saved_view,
    load_saved_views,
    make_view_id,
    remove_game_tag,
)
from .user_data import get_user_meta, parse_env_vars, save_user_meta
from .verify import verify_and_repair


def _emit(ok: bool, data: Any = None, error: str = "") -> int:
    payload = {"ok": ok, "data": data} if ok else {"ok": False, "error": error}
    print(json.dumps(payload, default=str))
    return 0 if ok else 1


def _cmd_auth_status(_args: argparse.Namespace) -> Any:
    tok = load_tokens()
    return {
        "signed_in": tok is not None,
        "username": tok.username if tok else "",
        "user_id": tok.user_id if tok else "",
        "accounts": [asdict(a) for a in list_accounts()],
    }


def _cmd_accounts_list(_args: argparse.Namespace) -> Any:
    return {"accounts": [asdict(a) for a in list_accounts()]}


def _cmd_account_switch(args: argparse.Namespace) -> Any:
    tok = switch_account(args.user_id)
    try:
        from .comet import restart_comet

        restart_comet(tok)
    except Exception:
        pass
    return {
        "username": tok.username,
        "user_id": tok.user_id,
        "accounts": [asdict(a) for a in list_accounts()],
    }


def _cmd_account_remove(args: argparse.Namespace) -> Any:
    next_tok = remove_account(args.user_id or None)
    return {
        "signed_in": next_tok is not None,
        "username": next_tok.username if next_tok else "",
        "user_id": next_tok.user_id if next_tok else "",
        "accounts": [asdict(a) for a in list_accounts()],
    }


def _cmd_login_url(_args: argparse.Namespace) -> Any:
    # Single source of truth for every platform's embedded sign-in web view:
    # load `url`, watch navigations, and when one starts with `success_prefix`,
    # pass that full URL to `exchange-code`. Never re-implement this per UI.
    return {"url": build_login_url(), "success_prefix": SUCCESS_PREFIX}


def _cmd_exchange_code(args: argparse.Namespace) -> Any:
    code = extract_auth_code(args.url_or_code)
    if not code:
        raise ValueError("Could not find an authorization code in that URL.")
    tok = exchange_code(code)
    return {"username": tok.username, "user_id": tok.user_id}


def _cmd_sign_out(_args: argparse.Namespace) -> Any:
    clear_cached_remote_games()
    clear_tokens()
    return {"signed_in": load_tokens() is not None}


def _cmd_library(args: argparse.Namespace) -> Any:
    cfg = load_config()
    remote = load_cached_remote_games() if load_tokens() else []
    if args.sync:
        tok = ensure_valid_tokens()
        if tok:
            remote = fetch_owned_games(tok)
            save_cached_remote_games(remote, user_id=tok.user_id)
            try:
                merge_cloud_playtime(fetch_cloud_playtime(tok))
            except Exception:
                pass
    games = build_library(library_dir=cfg.get("library_dir", ""), remote_games=remote)
    def _serialize_companion(c, game_key: str, install_dir: str) -> dict[str, Any]:
        gdir = Path(install_dir) if install_dir else None
        inst = False if c.is_gog_mod else is_companion_installed(c, game_dir=gdir)
        d = asdict(c)
        d["is_gog_mod"] = c.is_gog_mod
        d["repo_url"] = c.repo_url
        d["installed"] = inst
        d["installed_version"] = get_installed_companion_version(c, game_dir=gdir) if inst else ""
        d["can_install"] = bool(not c.is_gog_mod and c.github_repo and c.asset_suffix_for_platform())
        d["use_on_play"] = get_use_companion_on_play(game_key, default=c.recommended_by_default, spec_id=c.id)
        return d

    return {
        "games": [
            {
                **asdict(g),
                "playtime_text": format_playtime(g.playtime_seconds),
                "companion": _serialize_companion(c, g.key, g.install_dir) if (c := find_companion_for_game(g.title, g.product_id)) else None,
                "companions": [_serialize_companion(c, g.key, g.install_dir) for c in find_companions_for_game(g.title, g.product_id)],
            }
            for g in games
        ],
        "known_tags": all_known_tags(),
        "saved_views": [v.to_dict() for v in load_saved_views()],
        "config": cfg,
    }


def _cmd_game_details(args: argparse.Namespace) -> Any:
    pid = int(args.product_id)
    pinned = get_pinned_build(f"gog-{pid}") if pid else None
    if getattr(args, "store_only", False):
        meta = fetch_store_metadata(pid) if pid else None
        return {
            "store": asdict(meta) if meta else None,
            "account": None,
            "achievements": [],
            "stats": [],
            "leaderboards": [],
            "reviews": None,
            "builds": [],
            "pinned_build": pinned,
        }

    tok = ensure_valid_tokens()
    include_account = bool(args.include_account) or bool(load_config().get("auto_fetch_bonus_content", False))

    with ThreadPoolExecutor(max_workers=6) as pool:
        f_meta = pool.submit(fetch_store_metadata, pid) if pid else None
        f_acc = pool.submit(fetch_game_account_details, tok, pid) if (tok and pid and include_account) else None
        f_achs = pool.submit(fetch_game_achievements, pid, tok) if (tok and pid) else None
        f_stats = pool.submit(fetch_game_stats_and_leaderboards, pid, tok) if (tok and pid) else None
        f_rev = pool.submit(fetch_game_reviews, pid) if pid else None
        f_bld = pool.submit(fetch_game_builds, pid) if pid else None

        def _safe_res(fut: Any, default: Any) -> Any:
            if not fut:
                return default
            try:
                return fut.result()
            except Exception:
                return default

        meta = _safe_res(f_meta, None)
        account = _safe_res(f_acc, None)
        achs = _safe_res(f_achs, [])
        stats, leaderboards = _safe_res(f_stats, ([], []))
        reviews = _safe_res(f_rev, None)
        builds = _safe_res(f_bld, [])

    return {
        "store": asdict(meta) if meta else None,
        "account": asdict(account) if account else None,
        "achievements": [asdict(a) for a in achs],
        "stats": [asdict(s) for s in stats],
        "leaderboards": [asdict(lb) for lb in leaderboards],
        "reviews": asdict(reviews) if reviews else None,
        "builds": [b.to_dict() for b in builds[:15]],
        "pinned_build": pinned,
    }


def _cmd_builds(args: argparse.Namespace) -> Any:
    pid = int(args.product_id)
    builds = fetch_game_builds(pid)
    pinned = get_pinned_build(args.game_key or f"gog-{pid}")
    return {
        "builds": [b.to_dict() for b in builds[:20]],
        "pinned_build": pinned,
    }


def _cmd_clear_achievement(args: argparse.Namespace) -> Any:
    ok, msg = clear_game_achievement(int(args.product_id), args.achievement_id)
    return {"ok": ok, "message": msg}


def _cmd_leaderboard_entries(args: argparse.Namespace) -> Any:
    entries = fetch_leaderboard_entries(
        int(args.product_id),
        args.leaderboard_id,
        scope=args.scope or "global",
        count=int(getattr(args, "count", 10) or 10),
    )
    return {"entries": [asdict(e) for e in entries]}


def _cmd_cloud_quota(args: argparse.Namespace) -> Any:
    sess = open_cloud_session(
        int(args.product_id),
        args.game_key,
        install_dir=args.install_dir or "",
        runner_kind=args.runner_kind or "native",
    )
    return fetch_cloud_quota(sess)


def _cmd_cloud_conflicts(args: argparse.Namespace) -> Any:
    sess = open_cloud_session(
        int(args.product_id),
        args.game_key,
        install_dir=args.install_dir or "",
        runner_kind=args.runner_kind or "native",
    )
    return {"conflicts": detect_cloud_conflicts(sess)}


def _cmd_block_user(args: argparse.Namespace) -> Any:
    ok, msg = block_user(args.user_id)
    return {"ok": ok, "message": msg}


def _cmd_blocked_users(_args: argparse.Namespace) -> Any:
    return {"users": [asdict(u) for u in fetch_blocked_users()]}


def _cmd_unblock_user(args: argparse.Namespace) -> Any:
    ok, msg = unblock_user(args.user_id)
    return {"ok": ok, "message": msg}


def _cmd_send_game_invite(args: argparse.Namespace) -> Any:
    ok, msg = send_game_invitation(
        args.user_id,
        int(args.product_id),
        connection_string=getattr(args, "connection", "") or "",
    )
    return {"ok": ok, "message": msg}


def _cmd_apply_build(args: argparse.Namespace) -> Any:
    builds = fetch_game_builds(int(args.product_id))
    chosen = next((b for b in builds if b.build_id == args.build_id), None)
    if not chosen:
        raise RuntimeError(f"Build {args.build_id} not found for product {args.product_id}.")
    dest = Path(args.dest_dir).expanduser()
    res = apply_galaxy_build(chosen, dest)
    if not isinstance(res, dict) or not res.get("ok"):
        err = res.get("error") if isinstance(res, dict) else "Failed to apply Galaxy build."
        return {
            "ok": False,
            "error": str(err or "Failed to apply Galaxy build."),
            "build_id": chosen.build_id,
            "version_name": chosen.version_name,
            "dest_dir": str(dest),
        }
    set_pinned_build(f"gog-{int(args.product_id)}", chosen)
    return {"ok": True, "build_id": chosen.build_id, "version_name": chosen.version_name, "dest_dir": str(dest)}


def _cmd_pin_build(args: argparse.Namespace) -> Any:
    if args.clear or not args.build_id:
        set_pinned_build(args.game_key, None)
        return {"pinned_build": None}
    builds = fetch_game_builds(int(args.product_id))
    chosen = next((b for b in builds if b.build_id == args.build_id), None)
    if not chosen:
        chosen = GalaxyBuild(
            build_id=args.build_id,
            product_id=int(args.product_id),
            os_name="windows",
            version_name=args.version_name or args.build_id,
            branch="",
            date_published="",
            generation=2,
            link="",
        )
    set_pinned_build(args.game_key, chosen)
    return {"pinned_build": get_pinned_build(args.game_key)}


def _cmd_comet_status(_args: argparse.Namespace) -> Any:
    return comet_status()


def _cmd_comet_install(_args: argparse.Namespace) -> Any:
    tag, path = download_comet()
    return {"version": tag, "binary_path": str(path), "installed": True}


def _cmd_profile(_args: argparse.Namespace) -> Any:
    prof = fetch_user_profile()
    return asdict(prof) if prof else None


def _cmd_friends(_args: argparse.Namespace) -> Any:
    cfg = load_config()
    return {
        "friends": [asdict(f) for f in fetch_friends_with_presence(raise_on_error=True)],
        "user_status": cfg.get("user_status", "online"),
    }


def _cmd_friend_invitations(_args: argparse.Namespace) -> Any:
    return {"invitations": [asdict(i) for i in fetch_friend_invitations()]}


def _cmd_friend_search(args: argparse.Namespace) -> Any:
    return {"users": [asdict(u) for u in search_gog_users(args.query)]}


def _cmd_friend_action(args: argparse.Namespace) -> Any:
    act = args.action
    uid = args.user_id
    if act == "send":
        ok, msg = send_friend_invitation(uid)
    elif act == "accept":
        ok, msg = respond_friend_invitation(uid, accept=True)
    elif act == "decline":
        ok, msg = respond_friend_invitation(uid, accept=False)
    elif act == "remove":
        ok, msg = remove_friend(uid)
    else:
        raise ValueError(f"Unknown friend action: {act}")
    return {"ok": ok, "message": msg}


def _cmd_set_status(args: argparse.Namespace) -> Any:
    ok = set_user_status(args.status, status_text=args.text or "")
    cfg = load_config()
    cfg["user_status"] = args.status
    save_config(cfg)
    return {"ok": ok, "status": args.status}


def _cmd_chat_history(args: argparse.Namespace) -> Any:
    msgs = fetch_chat_messages(args.friend_user_id, friend_name=args.friend_name or "Friend")
    return {"messages": [asdict(m) for m in msgs]}


def _cmd_chat_send(args: argparse.Namespace) -> Any:
    ok, msg = send_chat_message(args.friend_user_id, args.message)
    return {"ok": ok, "message": msg}


def _cmd_game_dlcs(args: argparse.Namespace) -> Any:
    return fetch_game_dlcs_and_languages(int(args.product_id), install_dir=args.install_dir or "")


def _cmd_set_game_language(args: argparse.Namespace) -> Any:
    ok, msg = set_game_language(args.install_dir or "", int(args.product_id), args.language)
    return {"ok": ok, "message": msg}


def _cmd_download_dlc(args: argparse.Namespace) -> Any:
    tok = ensure_valid_tokens()
    if not tok:
        raise RuntimeError("Sign in to GOG first to download DLCs.")
    cfg = load_config()
    dest_dir = Path(cfg.get("library_dir") or default_offline_installers_dir()) / "DLC"
    path = download_installer(tok, args.downlink, dest_dir)
    if args.title:
        record_dlc_installed(int(args.product_id), args.title, installed=True)
    return {"path": str(path), "title": args.title}


def _cmd_compare_achievements(args: argparse.Namespace) -> Any:
    return compare_game_achievements_with_friend(int(args.product_id), args.friend_user_id)


def _cmd_install_galaxy_build(args: argparse.Namespace) -> Any:
    pid = int(args.product_id)
    builds = fetch_game_builds(pid)
    chosen = next((b for b in builds if b.build_id == args.build_id), None)
    if not chosen:
        raise RuntimeError(f"Galaxy build {args.build_id} not found for product {pid}.")
    return apply_galaxy_build(
        chosen,
        args.install_dir,
        game_key=args.game_key or "",
        language=args.language or "English",
        pin_after_install=bool(args.pin),
    )


def _cmd_notify(args: argparse.Namespace) -> Any:
    sent = send_desktop_notification(args.title, args.body)
    return {"sent": sent}


def _cmd_sync_folder(args: argparse.Namespace) -> Any:
    return sync_with_folder(args.folder or None)


def _cmd_sync_gog_tags(_args: argparse.Namespace) -> Any:
    return pull_gog_tags_and_hidden()


def _cmd_bulk_scan_installers(args: argparse.Namespace) -> Any:
    items = scan_account_backup_items(
        os_filter=args.os or "current",
        include_dlcs=bool(args.include_dlcs),
        include_extras=bool(args.include_extras),
    )
    cfg = load_config()
    dest = args.dest_dir or cfg.get("library_dir") or str(default_offline_installers_dir())
    space = compute_backup_space(items, dest)
    return {
        "items": [c.to_dict() for c in items],
        "space": space,
        "dest_dir": dest,
    }


def _cmd_resolve_download(args: argparse.Namespace) -> Any:
    """Resolves a GOG download URL + Bearer auth header for native resumable downloads on macOS/Windows."""
    if args.downlink:
        require_https(args.downlink)
    tok = ensure_valid_tokens()
    if not tok:
        raise RuntimeError("Sign in to GOG first to download files.")
    if tok.is_expired:
        tok = refresh_tokens(tok)
    cfg = load_config()
    dest_dir = str(Path(args.dest_dir or cfg.get("library_dir") or default_offline_installers_dir()))
    companion_parts: list[dict[str, str]] = []
    if args.downlink:
        url = args.downlink
        title = args.title or f"GOG Download {args.product_id}"
        # If this is Part 1 of a multi-part Windows installer, also return its sibling .bin parts
        if int(args.product_id) > 0:
            try:
                details = fetch_game_account_details(tok, int(args.product_id))
                matched = next((i for i in details.installers if i.downlink == url), None)
                if matched:
                    for sib in find_installer_parts(details.installers, matched):
                        if sib.downlink != url:
                            companion_parts.append({"title": sib.name, "url": require_https(sib.downlink),
                                                    "auth_header": gog_headers(sib.downlink, tok.access_token).get("Authorization", "")})
            except Exception:
                pass
    else:
        details = fetch_game_account_details(tok, int(args.product_id))
        chosen = pick_preferred_installer(details.installers)
        if not chosen:
            raise RuntimeError("No downloadable installer found for this game.")
        url = chosen.downlink
        title = chosen.name or f"GOG Installer {args.product_id}"
        for sib in find_installer_parts(details.installers, chosen):
            if sib.downlink != url:
                companion_parts.append({"title": sib.name, "url": require_https(sib.downlink),
                                                    "auth_header": gog_headers(sib.downlink, tok.access_token).get("Authorization", "")})
    return {
        "title": title,
        "url": url,
        "auth_header": gog_headers(require_https(url), tok.access_token).get("Authorization", ""),
        "dest_dir": dest_dir,
        "product_id": int(args.product_id),
        "companion_parts": companion_parts,
    }


def _cmd_playtime_sync(_args: argparse.Namespace) -> Any:
    cloud = fetch_cloud_playtime()
    updated = merge_cloud_playtime(cloud)
    return {"synced_games": updated, "total_cloud_games": len(cloud)}


def _cmd_download_installer(args: argparse.Namespace) -> Any:
    pid = int(args.product_id)
    tok = ensure_valid_tokens()
    if not tok:
        raise RuntimeError("Sign in to GOG first to download installers.")
    details = fetch_game_account_details(tok, pid)
    chosen = pick_preferred_installer(details.installers)
    if not chosen:
        raise RuntimeError("No downloadable installer found for this game.")
    cfg = load_config()
    dest_dir = Path(cfg.get("library_dir") or default_offline_installers_dir())
    path = download_installer(tok, chosen.downlink, dest_dir)
    part_paths: list[str] = []
    for sib in find_installer_parts(details.installers, chosen):
        if sib.downlink != chosen.downlink:
            pp = download_installer(tok, sib.downlink, dest_dir)
            part_paths.append(str(pp))
    extras_downloaded: list[str] = []
    if cfg.get("auto_fetch_bonus_content", False) and details.extras:
        extras_dir = nebula_downloads_dir() / "Extras" / str(pid)
        for ex in details.extras:
            try:
                ep = download_installer(tok, ex.downlink, extras_dir)
                extras_downloaded.append(str(ep))
            except Exception:
                pass
    return {
        "path": str(path),
        "installer_name": chosen.name,
        "parts_downloaded": part_paths,
        "extras_downloaded": extras_downloaded,
    }


def _cmd_config_get(_args: argparse.Namespace) -> Any:
    cfg = load_config()
    cfg["default_backup_filename"] = default_backup_filename()
    return cfg


def _cmd_config_set(args: argparse.Namespace) -> Any:
    cfg = load_config()
    comet_toggled: bool | None = None
    if args.auto_fetch_bonus_content is not None:
        cfg["auto_fetch_bonus_content"] = args.auto_fetch_bonus_content.lower() in ("1", "true", "yes")
    if args.enable_comet is not None:
        enabled = args.enable_comet.lower() in ("1", "true", "yes")
        cfg["enable_comet"] = enabled
        cfg["comet_user_configured"] = True
        comet_toggled = enabled
    if getattr(args, "enable_notifications", None) is not None:
        cfg["enable_notifications"] = args.enable_notifications.lower() in ("1", "true", "yes")
    if getattr(args, "auto_cloud_sync", None) is not None:
        cfg["auto_cloud_sync"] = args.auto_cloud_sync.lower() in ("1", "true", "yes")
    if getattr(args, "sync_folder", None) is not None:
        cfg["sync_folder"] = args.sync_folder
    if args.install_root is not None:
        cfg["install_root"] = args.install_root
    if args.grid_thumb_size is not None:
        cfg["thumbnail_size"] = max(120, min(360, int(args.grid_thumb_size)))
    if getattr(args, "view_mode", None) in LIBRARY_VIEW_IDS:
        cfg["view_mode"] = args.view_mode
    if getattr(args, "sort_by", None) in ("installed", "recent", "rating", "title_asc", "title_desc", "linux_first"):
        cfg["sort_by"] = args.sort_by
    if getattr(args, "details_columns", None) is not None:
        valid = {k for k, _ in ALL_DETAILS_COLUMNS}
        raw_cols = [c.strip().lower() for c in str(args.details_columns).split(",") if c.strip()]
        cfg["details_columns"] = [c for c in raw_cols if c in valid]
    if getattr(args, "theme", None) in ("system", "light", "dark"):
        cfg["theme"] = args.theme
    if getattr(args, "macos_metal_compat", None) is not None:
        cfg["macos_metal_compat"] = args.macos_metal_compat.lower() in ("1", "true", "yes")
    if getattr(args, "macos_metal_hud", None) is not None:
        cfg["macos_metal_hud"] = args.macos_metal_hud.lower() in ("1", "true", "yes")
    if getattr(args, "use_modern_dosbox", None) is not None:
        cfg["use_modern_dosbox"] = args.use_modern_dosbox.lower() in ("1", "true", "yes")
    save_config(cfg)
    if comet_toggled is True:
        ensure_comet_ready_async()
    elif comet_toggled is False:
        stop_comet()
    return cfg


def _cmd_reset_all(_args: argparse.Namespace) -> Any:
    reset_all_data()
    return {"reset": True}


def _cmd_check_update(_args: argparse.Namespace) -> Any:
    upd = check_for_update()
    if not upd:
        return {"update_available": False, "current": get_installed_tag()}
    return {
        "update_available": True,
        "current": get_installed_tag(),
        "latest": upd.tag,
        "release_url": upd.html_url,
        "can_self_install": can_self_install(upd),
    }


def _cmd_apply_update(_args: argparse.Namespace) -> Any:
    upd = check_for_update()
    if not upd:
        return {"updated": False, "message": "Nebula is already up to date."}
    msg = apply_self_update(upd)
    return {"updated": True, "tag": upd.tag, "message": msg}


def _cmd_cloud_sync(args: argparse.Namespace) -> Any:
    session = open_cloud_session(
        product_id=int(args.product_id),
        game_key=args.game_key,
        install_dir=args.install_dir or "",
        runner_kind=getattr(args, "runner_kind", "native") or "native",
    )
    up, down = sync_cloud_saves(session, args.game_key, mode=args.mode)
    return {"uploaded": up, "downloaded": down}


def _cmd_tag(args: argparse.Namespace) -> Any:
    if args.remove:
        tags = remove_game_tag(args.game_key, args.tag)
    else:
        tags = add_game_tag(args.game_key, args.tag)
    return {"tags": tags, "known_tags": all_known_tags()}


def _cmd_save_view(args: argparse.Namespace) -> Any:
    if args.delete:
        views = delete_saved_view(args.delete)
        return {"saved_views": [v.to_dict() for v in views]}
    existing = load_saved_views()
    sv = SavedView(
        id=make_view_id(args.name, existing),
        name=args.name,
        base_filter=args.filter,
        tags=[t for t in (args.tags or "").split(",") if t.strip()],
        view_mode=args.view_mode,
        sort_by=args.sort_by,
        search_text=getattr(args, "search_text", ""),
        match_all_tags=getattr(args, "match_all_tags", False),
    )
    views = add_saved_view(sv)
    return {"saved_views": [v.to_dict() for v in views]}


def _cmd_set_meta(args: argparse.Namespace) -> Any:
    um = get_user_meta(args.game_key)
    if args.rating is not None:
        um.rating = max(0, min(5, int(args.rating)))
    if args.notes is not None:
        um.notes = args.notes
    if args.hidden is not None:
        um.hidden = args.hidden.lower() in ("1", "true", "yes")
    if args.launch_args is not None:
        um.launch_args = args.launch_args
    if args.env_vars is not None:
        um.env_vars = args.env_vars
    if getattr(args, "cloud_sync", None) is not None:
        um.cloud_sync_enabled = args.cloud_sync.lower() in ("1", "true", "yes")
    save_user_meta(args.game_key, um)
    return um.to_dict()


def _cmd_verify(args: argparse.Namespace) -> Any:
    rep = verify_and_repair(Path(args.install_dir))
    return {"ok": rep.ok, "summary": rep.summary, "checked": rep.checked_files, "repaired": rep.repaired_files}


def _cmd_dosbox_status(_args: argparse.Namespace) -> Any:
    return dosbox_staging_status()


def _cmd_install_companion(args: argparse.Namespace) -> Any:
    spec = find_companion_by_id(args.companion_id)
    if spec is None:
        raise RuntimeError(f"Unknown companion: {args.companion_id}")
    gdir = Path(args.game_dir) if args.game_dir else None
    tag = download_and_install_companion(spec, game_dir=gdir)
    return {
        "ok": True,
        "id": spec.id,
        "name": spec.name,
        "version": tag,
        "installed": is_companion_installed(spec, force_refresh=True, game_dir=gdir),
        "message": f"Installed {spec.name} ({tag}).",
    }


def _cmd_launch_companion(args: argparse.Namespace) -> Any:
    from .playtime import mark_played

    spec = find_companion_by_id(args.companion_id)
    if spec is None:
        raise RuntimeError(f"Unknown companion: {args.companion_id}")
    gdir = Path(args.game_dir) if args.game_dir else None
    proc = launch_companion(spec, game_dir=gdir)
    if args.game_key:
        mark_played(args.game_key)
    return {"ok": True, "pid": proc.pid, "message": f"Launched {spec.name}."}


def _cmd_set_companion_pref(args: argparse.Namespace) -> Any:
    enabled = str(args.enabled).strip().lower() in ("1", "true", "yes", "on")
    set_use_companion_on_play(args.game_key, enabled, spec_id=args.companion_id)
    return {"ok": True, "use_on_play": enabled}


def _cmd_check_companion_update(args: argparse.Namespace) -> Any:
    spec = find_companion_by_id(args.companion_id)
    if spec is None:
        raise RuntimeError(f"Unknown companion: {args.companion_id}")
    gdir = Path(args.game_dir) if args.game_dir else None
    outdated, installed_ver, latest_tag = check_companion_update(spec, game_dir=gdir)
    return {
        "update_available": outdated,
        "installed_version": installed_ver,
        "latest_tag": latest_tag,
    }


def _cmd_install_dosbox_staging(_args: argparse.Namespace) -> Any:
    return install_dosbox_staging()


def _cmd_metal_compat_status(_args: argparse.Namespace) -> Any:
    return metal_compat_status()


def _cmd_install_metal_compat(args: argparse.Namespace) -> Any:
    comp = (getattr(args, "component", "all") or "all").lower()
    if comp == "dxvk":
        install_dxvk()
        return metal_compat_status()
    if comp == "dxmt":
        install_dxmt()
        return metal_compat_status()
    if comp == "wine":
        install_macos_wine_engine()
        return metal_compat_status()
    return install_metal_compat_bundle(include_wine=True)


def _cmd_install_windows_game(args: argparse.Namespace) -> Any:
    from .config import load_installed_games, save_installed_games

    runner = pick_default_runner(args.runner_path or "")
    if not runner:
        raise RuntimeError(
            "No Wine or Proton runner found. Install Wine + Metal Compatibility tools in Preferences first."
        )
    installer = Path(args.installer_path).expanduser().resolve()
    if not installer.is_file():
        raise RuntimeError(f"Installer file not found: {installer}")
    install_dir = Path(args.install_dir).expanduser().resolve()
    run_windows_installer(runner, installer, install_dir)

    exe_path, effective_dir = discover_windows_game_exe(install_dir)
    exe_relpath = ""
    if exe_path:
        try:
            exe_relpath = str(exe_path.relative_to(effective_dir))
        except ValueError:
            exe_relpath = exe_path.name

    pid = int(getattr(args, "product_id", 0) or 0)
    title = (getattr(args, "title", "") or "").strip() or effective_dir.name
    game_key = (getattr(args, "game_key", "") or "").strip() or (f"gog-{pid}" if pid else effective_dir.name.lower())

    installed = load_installed_games()
    installed[game_key] = {
        "title": title,
        "install_dir": str(effective_dir),
        "product_id": pid,
        "runner_kind": runner.kind,
        "runner_path": runner.bin_path,
        "exe_relpath": exe_relpath,
    }
    save_installed_games(installed)

    return {
        "installed": True,
        "install_dir": str(effective_dir),
        "runner": runner.name,
        "exe_relpath": exe_relpath,
        "message": f"Installed {title} via {runner.name}.",
    }


def _cmd_launch(args: argparse.Namespace) -> Any:
    um = get_user_meta(args.game_key)
    pid_num = int(getattr(args, "product_id", 0) or 0)
    title = getattr(args, "game_title", "") or ""
    runner_kind = args.runner_kind or "native"
    runner_path = args.runner_path or ""
    exe_relpath = ""
    if runner_kind == "native" and not runner_path:
        from .config import load_installed_games
        rec = load_installed_games().get(args.game_key) or {}
        if rec.get("runner_kind"):
            runner_kind = rec["runner_kind"]
        if rec.get("runner_path"):
            runner_path = rec["runner_path"]
        exe_relpath = rec.get("exe_relpath") or ""
    if pid_num:
        auto_sync_cloud_saves(
            pid_num,
            args.game_key,
            args.install_dir,
            runner_kind=runner_kind,
            mode="sync",
        )
    gdir = Path(args.install_dir) if args.install_dir else None
    companion = should_launch_with_companion(title, args.game_key, pid_num, game_dir=gdir) if title else None
    if companion is not None:
        proc = launch_companion(companion, gdir)
    else:
        proc = launch_installed_game(
            Path(args.install_dir),
            runner_kind=runner_kind,
            runner_path=runner_path,
            exe_relpath=exe_relpath,
            extra_args=um.launch_args,
            extra_env=parse_env_vars(um.env_vars),
        )
    if getattr(args, "wait", False):
        # Synchronous lifecycle for macOS/Windows background tasks: wait for exit,
        # record playtime, push cloud playtime, and sync cloud saves back to GOG.
        import time
        from datetime import datetime, timezone
        from .galaxy_social import push_cloud_playtime_session, report_playing_presence
        from .playtime import mark_played, record_session

        mark_played(args.game_key)
        started = time.monotonic()
        start_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        if pid_num and title:
            report_playing_presence(pid_num, title, playing=True)
        proc.wait()
        elapsed = time.monotonic() - started
        record_session(args.game_key, elapsed)
        synced = None
        if pid_num:
            end_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            if title:
                report_playing_presence(pid_num, title, playing=False)
            if elapsed >= 60:
                push_cloud_playtime_session(pid_num, start_iso, end_iso)
            synced = auto_sync_cloud_saves(
                pid_num,
                args.game_key,
                args.install_dir,
                runner_kind=runner_kind,
                mode="sync",
            )
        return {
            "pid": proc.pid,
            "elapsed_seconds": int(elapsed),
            "cloud_uploaded": synced[0] if synced else 0,
            "cloud_downloaded": synced[1] if synced else 0,
        }
    track_process_playtime(
        args.game_key,
        proc,
        product_id=pid_num,
        game_title=title,
        install_dir=args.install_dir,
        runner_kind=runner_kind,
    )
    return {"pid": proc.pid}


def _cmd_steam_shortcut(args: argparse.Namespace) -> Any:
    if args.check:
        return {"installed": is_steam_shortcut_installed(args.game_key, args.title)}
    if args.remove:
        return remove_steam_shortcut(args.game_key, args.title)
    return add_steam_shortcut(
        args.game_key,
        args.title,
        args.install_dir,
        product_id=int(getattr(args, "product_id", 0) or 0),
    )


def _cmd_backup_export(args: argparse.Namespace) -> Any:
    s = export_backup(Path(args.dest))
    return {"files": s.files_count, "covers": s.covers_count, "path": str(s.path)}


def _cmd_backup_import(args: argparse.Namespace) -> Any:
    s = import_backup(Path(args.src))
    return {"files": s.files_count, "covers": s.covers_count, "path": str(s.path)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="nebula-bridge")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("auth-status").set_defaults(fn=_cmd_auth_status)
    sub.add_parser("login-url").set_defaults(fn=_cmd_login_url)
    p_ex = sub.add_parser("exchange-code")
    p_ex.add_argument("url_or_code")
    p_ex.set_defaults(fn=_cmd_exchange_code)
    sub.add_parser("sign-out").set_defaults(fn=_cmd_sign_out)
    sub.add_parser("accounts-list").set_defaults(fn=_cmd_accounts_list)

    p_sw = sub.add_parser("account-switch")
    p_sw.add_argument("user_id")
    p_sw.set_defaults(fn=_cmd_account_switch)

    p_rm = sub.add_parser("account-remove")
    p_rm.add_argument("user_id", nargs="?", default="")
    p_rm.set_defaults(fn=_cmd_account_remove)

    p_lib = sub.add_parser("library")
    p_lib.add_argument("--sync", action="store_true")
    p_lib.set_defaults(fn=_cmd_library)

    p_det = sub.add_parser("game-details")
    p_det.add_argument("product_id", type=int)
    p_det.add_argument("--include-account", action="store_true")
    p_det.add_argument("--store-only", action="store_true")
    p_det.set_defaults(fn=_cmd_game_details)

    p_dl = sub.add_parser("download-installer")
    p_dl.add_argument("product_id", type=int)
    p_dl.set_defaults(fn=_cmd_download_installer)

    sub.add_parser("config-get").set_defaults(fn=_cmd_config_get)

    p_cfg = sub.add_parser("config-set")
    p_cfg.add_argument("--auto-fetch-bonus-content", default=None)
    p_cfg.add_argument("--enable-comet", default=None)
    p_cfg.add_argument("--enable-notifications", default=None)
    p_cfg.add_argument("--macos-metal-compat", default=None)
    p_cfg.add_argument("--macos-metal-hud", default=None)
    p_cfg.add_argument("--use-modern-dosbox", default=None)
    p_cfg.add_argument("--auto-cloud-sync", default=None)
    p_cfg.add_argument("--sync-folder", default=None)
    p_cfg.add_argument("--install-root", default=None)
    p_cfg.add_argument("--grid-thumb-size", type=int, default=None)
    p_cfg.add_argument("--view-mode", choices=LIBRARY_VIEW_IDS, default=None)
    p_cfg.add_argument("--sort-by", choices=("installed", "recent", "rating", "title_asc", "title_desc", "linux_first"), default=None)
    p_cfg.add_argument("--details-columns", default=None)
    p_cfg.add_argument("--theme", choices=("system", "light", "dark"), default=None)
    p_cfg.set_defaults(fn=_cmd_config_set)

    sub.add_parser("reset-all").set_defaults(fn=_cmd_reset_all)

    p_bld = sub.add_parser("builds")
    p_bld.add_argument("product_id", type=int)
    p_bld.add_argument("--game-key", default="")
    p_bld.set_defaults(fn=_cmd_builds)

    p_ca = sub.add_parser("clear-achievement")
    p_ca.add_argument("product_id", type=int)
    p_ca.add_argument("achievement_id")
    p_ca.set_defaults(fn=_cmd_clear_achievement)

    p_le = sub.add_parser("leaderboard-entries")
    p_le.add_argument("product_id", type=int)
    p_le.add_argument("leaderboard_id")
    p_le.add_argument("--scope", default="global", choices=["global", "around_user", "friends"])
    p_le.add_argument("--count", type=int, default=10)
    p_le.set_defaults(fn=_cmd_leaderboard_entries)

    p_cq = sub.add_parser("cloud-quota")
    p_cq.add_argument("product_id", type=int)
    p_cq.add_argument("game_key")
    p_cq.add_argument("--install-dir", default="")
    p_cq.add_argument("--runner-kind", default="native")
    p_cq.set_defaults(fn=_cmd_cloud_quota)

    p_cc = sub.add_parser("cloud-conflicts")
    p_cc.add_argument("product_id", type=int)
    p_cc.add_argument("game_key")
    p_cc.add_argument("--install-dir", default="")
    p_cc.add_argument("--runner-kind", default="native")
    p_cc.set_defaults(fn=_cmd_cloud_conflicts)

    p_bu = sub.add_parser("block-user")
    p_bu.add_argument("user_id")
    p_bu.set_defaults(fn=_cmd_block_user)

    sub.add_parser("blocked-users").set_defaults(fn=_cmd_blocked_users)

    p_ubu = sub.add_parser("unblock-user")
    p_ubu.add_argument("user_id")
    p_ubu.set_defaults(fn=_cmd_unblock_user)

    p_sgi = sub.add_parser("send-game-invite")
    p_sgi.add_argument("user_id")
    p_sgi.add_argument("product_id", type=int)
    p_sgi.add_argument("--connection", default="")
    p_sgi.set_defaults(fn=_cmd_send_game_invite)

    p_ab = sub.add_parser("apply-build")
    p_ab.add_argument("product_id", type=int)
    p_ab.add_argument("build_id")
    p_ab.add_argument("dest_dir")
    p_ab.set_defaults(fn=_cmd_apply_build)

    p_pin = sub.add_parser("pin-build")
    p_pin.add_argument("game_key")
    p_pin.add_argument("product_id", type=int)
    p_pin.add_argument("--build-id", default="")
    p_pin.add_argument("--version-name", default="")
    p_pin.add_argument("--clear", action="store_true")
    p_pin.set_defaults(fn=_cmd_pin_build)

    sub.add_parser("comet-status").set_defaults(fn=_cmd_comet_status)
    sub.add_parser("comet-install").set_defaults(fn=_cmd_comet_install)

    sub.add_parser("check-update").set_defaults(fn=_cmd_check_update)
    sub.add_parser("apply-update").set_defaults(fn=_cmd_apply_update)
    sub.add_parser("profile").set_defaults(fn=_cmd_profile)
    sub.add_parser("friends").set_defaults(fn=_cmd_friends)
    sub.add_parser("playtime-sync").set_defaults(fn=_cmd_playtime_sync)

    p_cs = sub.add_parser("cloud-sync")
    p_cs.add_argument("product_id", type=int)
    p_cs.add_argument("game_key")
    p_cs.add_argument("--install-dir", default="")
    p_cs.add_argument("--runner-kind", default="native")
    p_cs.add_argument("--mode", choices=("sync", "download", "upload"), default="sync")
    p_cs.set_defaults(fn=_cmd_cloud_sync)

    p_tag = sub.add_parser("tag")
    p_tag.add_argument("game_key")
    p_tag.add_argument("tag")
    p_tag.add_argument("--remove", action="store_true")
    p_tag.set_defaults(fn=_cmd_tag)

    p_view = sub.add_parser("saved-view")
    p_view.add_argument("--name", default="")
    p_view.add_argument("--filter", default="all")
    p_view.add_argument("--tags", default="")
    p_view.add_argument("--view-mode", default="grid")
    p_view.add_argument("--sort-by", default="installed")
    p_view.add_argument("--search-text", default="")
    p_view.add_argument("--match-all-tags", action="store_true")
    p_view.add_argument("--delete", default="")
    p_view.set_defaults(fn=_cmd_save_view)

    p_meta = sub.add_parser("set-meta")
    p_meta.add_argument("game_key")
    p_meta.add_argument("--rating", type=int, default=None)
    p_meta.add_argument("--notes", default=None)
    p_meta.add_argument("--hidden", default=None)
    p_meta.add_argument("--launch-args", default=None)
    p_meta.add_argument("--env-vars", default=None)
    p_meta.add_argument("--cloud-sync", default=None)
    p_meta.set_defaults(fn=_cmd_set_meta)

    p_ver = sub.add_parser("verify")
    p_ver.add_argument("install_dir")
    p_ver.set_defaults(fn=_cmd_verify)

    sub.add_parser("dosbox-status").set_defaults(fn=_cmd_dosbox_status)
    sub.add_parser("install-dosbox-staging").set_defaults(fn=_cmd_install_dosbox_staging)

    sub.add_parser("metal-compat-status").set_defaults(fn=_cmd_metal_compat_status)

    p_imc = sub.add_parser("install-metal-compat")
    p_imc.add_argument("--component", default="all", choices=["all", "dxvk", "dxmt", "wine"])
    p_imc.set_defaults(fn=_cmd_install_metal_compat)

    p_iwg = sub.add_parser("install-windows-game")
    p_iwg.add_argument("installer_path")
    p_iwg.add_argument("install_dir")
    p_iwg.add_argument("--runner-path", default="")
    p_iwg.add_argument("--game-key", default="")
    p_iwg.add_argument("--product-id", type=int, default=0)
    p_iwg.add_argument("--title", default="")
    p_iwg.set_defaults(fn=_cmd_install_windows_game)

    p_run = sub.add_parser("launch")
    p_run.add_argument("game_key")
    p_run.add_argument("install_dir")
    p_run.add_argument("--runner-kind", default="native")
    p_run.add_argument("--runner-path", default="")
    p_run.add_argument("--product-id", type=int, default=0)
    p_run.add_argument("--game-title", default="")
    p_run.add_argument("--wait", action="store_true")
    p_run.set_defaults(fn=_cmd_launch)

    p_ss = sub.add_parser("steam-shortcut")
    p_ss.add_argument("game_key")
    p_ss.add_argument("title")
    p_ss.add_argument("install_dir", nargs="?", default="")
    p_ss.add_argument("--product-id", type=int, default=0)
    p_ss.add_argument("--remove", action="store_true")
    p_ss.add_argument("--check", action="store_true")
    p_ss.set_defaults(fn=_cmd_steam_shortcut)

    p_be = sub.add_parser("backup-export")
    p_be.add_argument("dest")
    p_be.set_defaults(fn=_cmd_backup_export)

    p_bi = sub.add_parser("backup-import")
    p_bi.add_argument("src")
    p_bi.set_defaults(fn=_cmd_backup_import)

    sub.add_parser("friend-invitations").set_defaults(fn=_cmd_friend_invitations)

    p_fs = sub.add_parser("friend-search")
    p_fs.add_argument("query")
    p_fs.set_defaults(fn=_cmd_friend_search)

    p_fa = sub.add_parser("friend-action")
    p_fa.add_argument("action", choices=("send", "accept", "decline", "remove"))
    p_fa.add_argument("user_id")
    p_fa.set_defaults(fn=_cmd_friend_action)

    p_st = sub.add_parser("set-status")
    p_st.add_argument("status", choices=("online", "away", "offline", "invisible"))
    p_st.add_argument("--text", default="")
    p_st.set_defaults(fn=_cmd_set_status)

    p_ch = sub.add_parser("chat-history")
    p_ch.add_argument("friend_user_id")
    p_ch.add_argument("--friend-name", default="Friend")
    p_ch.set_defaults(fn=_cmd_chat_history)

    p_cs = sub.add_parser("chat-send")
    p_cs.add_argument("friend_user_id")
    p_cs.add_argument("message")
    p_cs.set_defaults(fn=_cmd_chat_send)

    p_dlc = sub.add_parser("game-dlcs")
    p_dlc.add_argument("product_id", type=int)
    p_dlc.add_argument("--install-dir", default="")
    p_dlc.set_defaults(fn=_cmd_game_dlcs)

    p_lang = sub.add_parser("set-game-language")
    p_lang.add_argument("product_id", type=int)
    p_lang.add_argument("language")
    p_lang.add_argument("--install-dir", default="")
    p_lang.set_defaults(fn=_cmd_set_game_language)

    p_ddlc = sub.add_parser("download-dlc")
    p_ddlc.add_argument("product_id", type=int)
    p_ddlc.add_argument("downlink")
    p_ddlc.add_argument("--title", default="")
    p_ddlc.set_defaults(fn=_cmd_download_dlc)

    p_cmp = sub.add_parser("compare-achievements")
    p_cmp.add_argument("product_id", type=int)
    p_cmp.add_argument("friend_user_id")
    p_cmp.set_defaults(fn=_cmd_compare_achievements)

    p_igb = sub.add_parser("install-galaxy-build")
    p_igb.add_argument("product_id", type=int)
    p_igb.add_argument("build_id")
    p_igb.add_argument("install_dir")
    p_igb.add_argument("--game-key", default="")
    p_igb.add_argument("--language", default="English")
    p_igb.add_argument("--pin", action="store_true")
    p_igb.set_defaults(fn=_cmd_install_galaxy_build)

    p_ntf = sub.add_parser("notify")
    p_ntf.add_argument("title")
    p_ntf.add_argument("body")
    p_ntf.set_defaults(fn=_cmd_notify)

    p_sf = sub.add_parser("sync-folder")
    p_sf.add_argument("--folder", default="")
    p_sf.set_defaults(fn=_cmd_sync_folder)

    sub.add_parser("sync-gog-tags").set_defaults(fn=_cmd_sync_gog_tags)

    p_bs = sub.add_parser("bulk-scan-installers")
    p_bs.add_argument("--os", default="current")
    p_bs.add_argument("--include-dlcs", action="store_true")
    p_bs.add_argument("--include-extras", action="store_true")
    p_bs.add_argument("--dest-dir", default="")
    p_bs.set_defaults(fn=_cmd_bulk_scan_installers)

    p_rd = sub.add_parser("resolve-download")
    p_rd.add_argument("product_id", type=int)
    p_rd.add_argument("--downlink", default="")
    p_rd.add_argument("--title", default="")
    p_rd.add_argument("--dest-dir", default="")
    p_rd.set_defaults(fn=_cmd_resolve_download)

    p_ic = sub.add_parser("install-companion")
    p_ic.add_argument("companion_id")
    p_ic.add_argument("--game-dir", default="")
    p_ic.set_defaults(fn=_cmd_install_companion)

    p_lc = sub.add_parser("launch-companion")
    p_lc.add_argument("companion_id")
    p_lc.add_argument("--game-dir", default="")
    p_lc.add_argument("--game-key", default="")
    p_lc.set_defaults(fn=_cmd_launch_companion)

    p_scp = sub.add_parser("set-companion-pref")
    p_scp.add_argument("game_key")
    p_scp.add_argument("companion_id")
    p_scp.add_argument("enabled")
    p_scp.set_defaults(fn=_cmd_set_companion_pref)

    p_ccu = sub.add_parser("check-companion-update")
    p_ccu.add_argument("companion_id")
    p_ccu.add_argument("--game-dir", default="")
    p_ccu.set_defaults(fn=_cmd_check_companion_update)

    args = parser.parse_args(argv)
    try:
        return _emit(True, args.fn(args))
    except Exception as exc:
        return _emit(False, error=str(exc))


if __name__ == "__main__":
    raise SystemExit(main())
