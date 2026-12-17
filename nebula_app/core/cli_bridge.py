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
from .backup import export_backup, import_backup
from .cloud_saves import open_cloud_session, sync_cloud_saves
from .companions import find_companion_for_game
from .config import load_config
from .gog_auth import (
    build_login_url,
    clear_tokens,
    ensure_valid_tokens,
    exchange_code,
    extract_auth_code,
    fetch_game_account_details,
    fetch_owned_games,
    load_tokens,
)
from .gog_metadata import fetch_store_metadata
from .library import (
    build_library,
    clear_cached_remote_games,
    load_cached_remote_games,
    save_cached_remote_games,
)
from .playtime import format_playtime, track_process_playtime
from .runner import launch_installed_game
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
    }


def _cmd_login_url(_args: argparse.Namespace) -> Any:
    return {"url": build_login_url()}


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
    games = build_library(library_dir=cfg.get("library_dir", ""), remote_games=remote)
    return {
        "games": [
            {
                **asdict(g),
                "playtime_text": format_playtime(g.playtime_seconds),
                "companion": asdict(c) if (c := find_companion_for_game(g.title, g.product_id)) else None,
            }
            for g in games
        ],
        "known_tags": all_known_tags(),
        "saved_views": [v.to_dict() for v in load_saved_views()],
    }


def _cmd_game_details(args: argparse.Namespace) -> Any:
    pid = int(args.product_id)
    meta = fetch_store_metadata(pid)
    tok = ensure_valid_tokens()
    account = fetch_game_account_details(tok, pid) if (tok and pid) else None
    achs = fetch_game_achievements(pid, tok) if (tok and pid) else []
    return {
        "store": asdict(meta) if meta else None,
        "account": asdict(account) if account else None,
        "achievements": [asdict(a) for a in achs],
    }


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

    p_lib = sub.add_parser("library")
    p_lib.add_argument("--sync", action="store_true")
    p_lib.set_defaults(fn=_cmd_library)

    p_det = sub.add_parser("game-details")
    p_det.add_argument("product_id", type=int)
    p_det.set_defaults(fn=_cmd_game_details)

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
