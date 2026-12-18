"""Cross-platform JSON CLI bridge for native macOS (SwiftUI) and Windows (WPF) UIs.

Usage:
    python3 -m nebula_app.core.cli_bridge <command> [args...]

Every command prints a single JSON object to stdout: {"ok": true, "data": ...}
or {"ok": false, "error": "..."}.
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Any

from .achievements import fetch_game_achievements
from .backup import default_backup_filename, export_backup, import_backup
from .cloud_saves import open_cloud_session, sync_cloud_saves
from .comet import comet_status, download_comet, ensure_comet_running, stop_comet
from .companions import find_companion_for_game, find_companions_for_game
from .config import load_config, nebula_downloads_dir, save_config
from .galaxy_builds import GalaxyBuild, check_build_update, fetch_game_builds, get_pinned_build, set_pinned_build
from .galaxy_social import (
    fetch_cloud_playtime,
    fetch_friends_with_presence,
    fetch_game_reviews,
    fetch_game_stats_and_leaderboards,
    fetch_user_profile,
)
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
    list_accounts,
    load_tokens,
    pick_preferred_installer,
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
from .playtime import format_playtime, merge_cloud_playtime, track_process_playtime
from .runner import launch_installed_game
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
    clear_tokens()
    clear_cached_remote_games()
    return {"signed_in": False}


def _cmd_library(args: argparse.Namespace) -> Any:
    cfg = load_config()
    remote = load_cached_remote_games() if load_tokens() else []
    if args.sync:
        tok = ensure_valid_tokens()
        if tok:
            remote = fetch_owned_games(tok)
            save_cached_remote_games(remote)
            try:
                merge_cloud_playtime(fetch_cloud_playtime(tok))
            except Exception:
                pass
    games = build_library(library_dir=cfg.get("library_dir", ""), remote_games=remote)
    def _serialize_companion(c) -> dict[str, Any]:
        d = asdict(c)
        d["is_gog_mod"] = c.is_gog_mod
        d["repo_url"] = c.repo_url
        return d

    return {
        "games": [
            {
                **asdict(g),
                "playtime_text": format_playtime(g.playtime_seconds),
                "companion": _serialize_companion(c) if (c := find_companion_for_game(g.title, g.product_id)) else None,
                "companions": [_serialize_companion(c) for c in find_companions_for_game(g.title, g.product_id)],
            }
            for g in games
        ],
        "known_tags": all_known_tags(),
        "saved_views": [v.to_dict() for v in load_saved_views()],
        "config": cfg,
    }


def _cmd_game_details(args: argparse.Namespace) -> Any:
    pid = int(args.product_id)
    meta = fetch_store_metadata(pid)
    tok = ensure_valid_tokens()
    include_account = bool(args.include_account) or bool(load_config().get("auto_fetch_bonus_content", False))
    account = fetch_game_account_details(tok, pid) if (tok and pid and include_account) else None
    achs = fetch_game_achievements(pid, tok) if (tok and pid) else []
    stats, leaderboards = fetch_game_stats_and_leaderboards(pid, tok) if (tok and pid) else ([], [])
    reviews = fetch_game_reviews(pid) if pid else None
    builds = fetch_game_builds(pid) if pid else []
    pinned = get_pinned_build(f"gog-{pid}") if pid else None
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
    return {"friends": [asdict(f) for f in fetch_friends_with_presence()]}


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
    dest_dir = Path(cfg.get("library_dir") or nebula_downloads_dir())
    path = download_installer(tok, chosen.downlink, dest_dir)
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
        "extras_downloaded": extras_downloaded,
    }


def _cmd_config_get(_args: argparse.Namespace) -> Any:
    cfg = load_config()
    cfg["default_backup_filename"] = default_backup_filename()
    return cfg


def _cmd_config_set(args: argparse.Namespace) -> Any:
    cfg = load_config()
    if args.auto_fetch_bonus_content is not None:
        cfg["auto_fetch_bonus_content"] = args.auto_fetch_bonus_content.lower() in ("1", "true", "yes")
    if args.enable_comet is not None:
        enabled = args.enable_comet.lower() in ("1", "true", "yes")
        cfg["enable_comet"] = enabled
        save_config(cfg)
        if enabled:
            ensure_comet_running()
        else:
            stop_comet()
        return cfg
    if args.install_root is not None:
        cfg["install_root"] = args.install_root
    if args.grid_thumb_size is not None:
        cfg["grid_thumb_size"] = max(90, min(240, int(args.grid_thumb_size)))
    save_config(cfg)
    return cfg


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
    save_user_meta(args.game_key, um)
    return um.to_dict()


def _cmd_verify(args: argparse.Namespace) -> Any:
    rep = verify_and_repair(Path(args.install_dir))
    return {"ok": rep.ok, "summary": rep.summary, "checked": rep.checked_files, "repaired": rep.repaired_files}


def _cmd_launch(args: argparse.Namespace) -> Any:
    um = get_user_meta(args.game_key)
    proc = launch_installed_game(
        Path(args.install_dir),
        runner_kind=args.runner_kind or "native",
        runner_path=args.runner_path or "",
        extra_args=um.launch_args,
        extra_env=parse_env_vars(um.env_vars),
    )
    track_process_playtime(args.game_key, proc)
    return {"pid": proc.pid}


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
    p_det.set_defaults(fn=_cmd_game_details)

    p_dl = sub.add_parser("download-installer")
    p_dl.add_argument("product_id", type=int)
    p_dl.set_defaults(fn=_cmd_download_installer)

    sub.add_parser("config-get").set_defaults(fn=_cmd_config_get)

    p_cfg = sub.add_parser("config-set")
    p_cfg.add_argument("--auto-fetch-bonus-content", default=None)
    p_cfg.add_argument("--enable-comet", default=None)
    p_cfg.add_argument("--install-root", default=None)
    p_cfg.add_argument("--grid-thumb-size", type=int, default=None)
    p_cfg.set_defaults(fn=_cmd_config_set)

    p_bld = sub.add_parser("builds")
    p_bld.add_argument("product_id", type=int)
    p_bld.add_argument("--game-key", default="")
    p_bld.set_defaults(fn=_cmd_builds)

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
    p_view.add_argument("--delete", default="")
    p_view.set_defaults(fn=_cmd_save_view)

    p_meta = sub.add_parser("set-meta")
    p_meta.add_argument("game_key")
    p_meta.add_argument("--rating", type=int, default=None)
    p_meta.add_argument("--notes", default=None)
    p_meta.add_argument("--hidden", default=None)
    p_meta.add_argument("--launch-args", default=None)
    p_meta.add_argument("--env-vars", default=None)
    p_meta.set_defaults(fn=_cmd_set_meta)

    p_ver = sub.add_parser("verify")
    p_ver.add_argument("install_dir")
    p_ver.set_defaults(fn=_cmd_verify)

    p_run = sub.add_parser("launch")
    p_run.add_argument("game_key")
    p_run.add_argument("install_dir")
    p_run.add_argument("--runner-kind", default="native")
    p_run.add_argument("--runner-path", default="")
    p_run.set_defaults(fn=_cmd_launch)

    p_be = sub.add_parser("backup-export")
    p_be.add_argument("dest")
    p_be.set_defaults(fn=_cmd_backup_export)

    p_bi = sub.add_parser("backup-import")
    p_bi.add_argument("src")
    p_bi.set_defaults(fn=_cmd_backup_import)

    args = parser.parse_args(argv)
    try:
        return _emit(True, args.fn(args))
    except Exception as exc:
        return _emit(False, error=str(exc))


if __name__ == "__main__":
    raise SystemExit(main())
