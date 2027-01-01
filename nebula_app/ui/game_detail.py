"""Game detail view: Store Info, Companions, Tags, Installers, and Bonus Content."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import re
import threading
import time
from pathlib import Path
from typing import Any, Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Gtk, Pango  # noqa: E402

from ..core.achievements import (  # noqa: E402
    Achievement,
    compare_game_achievements_with_friend,
    fetch_game_achievements,
)
from ..core.cloud_saves import (  # noqa: E402
    CloudNotSupportedError,
    auto_sync_cloud_saves,
    detect_cloud_conflicts,
    fetch_cloud_quota,
    get_cloud_folder,
    is_auto_cloud_sync_enabled,
    open_cloud_session,
    set_cloud_folder,
    sync_cloud_saves,
)
from ..core.companions import (  # noqa: E402
    CompanionSpec,
    check_companion_update,
    download_and_install_companion,
    find_companions_for_game,
    get_installed_companion_version,
    get_use_companion_on_play,
    is_companion_installed,
    launch_companion,
    set_use_companion_on_play,
    should_launch_with_companion,
)
from ..core.config import default_offline_installers_dir, load_config, nebula_downloads_dir  # noqa: E402
from ..core.dlc_manager import (  # noqa: E402
    fetch_game_dlcs_and_languages,
    record_dlc_installed,
    set_game_language,
)
from ..core.downloads import DownloadTask, get_download_manager  # noqa: E402
from ..core.galaxy_builds import (  # noqa: E402
    GalaxyBuild,
    check_build_update,
    fetch_game_builds,
    get_pinned_build,
    set_pinned_build,
)
from ..core.galaxy_depot import apply_galaxy_build  # noqa: E402
from ..core.account_cache import AccountCache, active_account_id  # noqa: E402
from ..core.detail_layout import (  # noqa: E402
    CONTENT_WIDTH, PAGE_PADDING, SECTION_SPACING, HERO_HEIGHT,
    MEDIA_WIDTH, MEDIA_HEIGHT, TRAILER_REFERER, section_rank, section_expanded,
)
from ..core.galaxy_social import (  # noqa: E402
    GameReviewsSummary,
    GameStat,
    LeaderboardInfo,
    fetch_friends_with_presence,
    fetch_game_reviews,
    fetch_game_stats_and_leaderboards,
)
from ..core.gog_auth import (  # noqa: E402
    GameAccountDetails,
    RemoteExtra,
    RemoteInstaller,
    download_installer,
    ensure_valid_tokens,
    fetch_game_account_details,
    find_installer_parts,
    pick_preferred_installer,
)
from ..core.gog_metadata import (  # noqa: E402
    StoreMetadata,
    StoreVideo,
    _strip_html,
    fetch_cached_screenshot,
    fetch_cached_video_thumbnail,
    fetch_store_metadata,
)
from ..core.library import GameEntry, fetch_cached_cover, uninstall_game  # noqa: E402
from ..core.playtime import format_playtime, get_playtime, mark_played, track_process_playtime  # noqa: E402
from ..core.runner import launch_installed_game  # noqa: E402
from ..core.shortcut import create_shortcut, remove_shortcut, shortcut_exists  # noqa: E402
from ..core.steam_shortcuts import (  # noqa: E402
    add_steam_shortcut,
    is_steam_shortcut_installed,
    remove_steam_shortcut,
)
from ..core.tags import add_game_tag, all_known_tags, get_game_tags, remove_game_tag  # noqa: E402
from ..core.user_data import (  # noqa: E402
    clear_custom_cover,
    format_stars,
    get_user_meta,
    parse_env_vars,
    save_user_meta,
    set_custom_cover,
)
from ..core.verify import verify_and_repair  # noqa: E402
from .widgets import action_row, button, esc, group, open_folder, open_uri, texture_from_path  # noqa: E402

_DETAIL_EXECUTOR = ThreadPoolExecutor(max_workers=4, thread_name_prefix="nebula-detail")
_DETAIL_CACHE = AccountCache()


def _cache_get(kind: str, product_id: int) -> tuple[bool, Any]:
    return _DETAIL_CACHE.get(kind, product_id)


def _cache_set(kind: str, product_id: int, value: Any, owner: str) -> None:
    _DETAIL_CACHE.set(kind, product_id, value, owner=owner)


class GameDetailView(Gtk.ScrolledWindow):
    """Clean, responsive detail page for a single game."""

    def __init__(
        self,
        window: Gtk.Window,
        on_install_file: Callable[[Path, int], None],
        on_changed: Callable[[], None],
        on_toast: Callable[[str], None],
    ):
        super().__init__(hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.window = window
        self.on_install_file = on_install_file
        self.on_changed = on_changed
        self.on_toast = on_toast
        self.entry: GameEntry | None = None
        self._cancel_dl = threading.Event()
        self._load_gen = 0
        self._account_id = active_account_id()

        self.clamp = Adw.Clamp(
            maximum_size=CONTENT_WIDTH,
            tightening_threshold=CONTENT_WIDTH,
            margin_top=24,
            margin_bottom=24,
            margin_start=PAGE_PADDING,
            margin_end=PAGE_PADDING,
        )
        self.body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=SECTION_SPACING)
        self.body.add_css_class("game-detail-page")
        self.clamp.set_child(self.body)
        self.set_child(self.clamp)

    def show_game(self, entry: GameEntry) -> None:
        self.entry = entry
        self._account_id = active_account_id()
        self._load_gen += 1
        self._rebuild()

    def _clear_box(self, box: Gtk.Box) -> None:
        child = box.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            box.remove(child)
            child = nxt

    def _append_detail_section(self, section: str, widget: Gtk.Widget) -> None:
        """Insert into its fixed position before asynchronous data arrives."""
        widget._detail_section = section
        previous = None
        child = self.body.get_first_child()
        while child is not None:
            if section_rank(child._detail_section) > section_rank(section):
                break
            previous = child
            child = child.get_next_sibling()
        self.body.insert_child_after(widget, previous)

    def _rebuild(self) -> None:
        self._clear_box(self.body)
        entry = self.entry
        if not entry:
            return
        gen = self._load_gen

        # ---- Hero key-art banner (hidden until StoreMetadata.background_url loads) ----
        self._hero_banner = Gtk.Overlay(css_classes=["gog-hero-banner"], visible=False)
        self._hero_banner.set_size_request(-1, HERO_HEIGHT)
        self._hero_bg_pic = Gtk.Picture(content_fit=Gtk.ContentFit.COVER, can_shrink=True)
        self._hero_bg_pic.set_size_request(-1, HERO_HEIGHT)
        self._hero_banner.set_child(self._hero_bg_pic)
        fade_box = Gtk.Box(css_classes=["gog-hero-fade"], vexpand=True, hexpand=True)
        self._hero_banner.add_overlay(fade_box)
        self._append_detail_section("hero", self._hero_banner)

        # ---- Hero header ----
        hero = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=18)
        cover_pic = Gtk.Picture(
            content_fit=Gtk.ContentFit.COVER,
            can_shrink=True,
            css_classes=["gog-cover"],
        )
        cover_pic.set_size_request(96, 96)
        fallback = Gtk.Image.new_from_icon_name("applications-games-symbolic")
        fallback.set_pixel_size(72)
        cover_stack = Gtk.Stack()
        cover_stack.add_named(fallback, "fallback")
        cover_stack.add_named(cover_pic, "cover")
        hero.append(cover_stack)

        def load_cover() -> None:
            p = fetch_cached_cover(entry)
            if p:
                GLib.idle_add(self._apply_cover, cover_pic, cover_stack, p)

        threading.Thread(target=load_cover, daemon=True).start()

        info_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, valign=Gtk.Align.CENTER, hexpand=True)
        info_box.append(Gtk.Label(label=entry.title, css_classes=["title-1"], xalign=0, wrap=True))

        badges = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        if entry.installed:
            badges.append(Gtk.Label(label="Installed", css_classes=["gog-pill-badge", "gog-pill-installed"]))
        if entry.works_on_linux:
            badges.append(Gtk.Label(label="Linux Native", css_classes=["gog-pill-badge"]))
        if entry.works_on_windows:
            badges.append(Gtk.Label(label="Windows", css_classes=["gog-pill-badge"]))
        if entry.category:
            badges.append(Gtk.Label(label=entry.category, css_classes=["gog-pill-badge"]))
        if entry.version:
            badges.append(Gtk.Label(label=f"v{entry.version}", css_classes=["gog-pill-badge"]))
        info_box.append(badges)

        # Primary action row
        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8, margin_top=6)
        if entry.installed:
            actions.append(
                button(
                    "Play",
                    self._on_play,
                    icon="media-playback-start-symbolic",
                    styles=("suggested-action", "pill"),
                )
            )
            actions.append(
                button(
                    "Open Folder",
                    lambda: open_folder(self.window, entry.install_dir),
                    styles=("pill",),
                )
            )
        elif entry.local_installers:
            preferred = next(
                (p for p in entry.local_installers if p.lower().endswith(".sh")),
                entry.local_installers[0],
            )
            actions.append(
                button(
                    "Install",
                    lambda p=preferred: self.on_install_file(Path(p), entry.product_id),
                    icon="document-save-symbolic",
                    styles=("suggested-action", "pill"),
                )
            )
        elif entry.product_id:
            self._quick_install_btn = button(
                "Install",
                self._quick_install_remote,
                icon="folder-download-symbolic",
                styles=("suggested-action", "pill"),
            )
            actions.append(self._quick_install_btn)
        info_box.append(actions)
        hero.append(info_box)
        self._append_detail_section("hero", hero)

        # ---- Top-of-page Hero Download Progress (right below Install button) ----
        self.hero_dl_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, visible=False)
        self._append_detail_section("hero", self.hero_dl_box)
        if not hasattr(self, "_dl_listener_registered"):
            self._dl_listener_registered = True
            get_download_manager().add_listener(self._on_download_manager_event)
        existing_dl = get_download_manager().active_task_for_product(entry.product_id)
        if existing_dl:
            self._render_hero_download(existing_dl)

        # ---- Store Metadata placeholder (auto-loaded in background) ----
        self.store_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, visible=False)
        self._append_detail_section("about", self.store_box)
        if entry.product_id:
            self._load_store_metadata_async(entry.product_id, gen)

        # ---- Recommended companion / enhancement launcher cards ----
        companions = find_companions_for_game(entry.title, entry.product_id)
        if companions:
            self._append_detail_section("enhancements", self._build_companions_group(companions, entry))

        # ---- User Tags ----
        self._append_detail_section("tags", self._build_tags_group(entry))

        # ---- Personal: Rating, Notes, Custom Cover, Hide ----
        self._append_detail_section("personal", self._build_personal_group(entry))

        # ---- GOG Cloud Saves ----
        if entry.product_id:
            self._append_detail_section("cloud", self._build_cloud_saves_group(entry))

        # ---- Installed management group ----
        if entry.installed:
            shortcut_row = Adw.SwitchRow(
                title="Application Menu Shortcut",
                subtitle="Show this game in your desktop launcher.",
                active=shortcut_exists(entry.key),
            )
            shortcut_row.connect("notify::active", self._on_shortcut_toggled)

            steam_row = Adw.SwitchRow(
                title="Steam Library Shortcut",
                subtitle="Add to Steam / Gaming Mode with cover art (tracks playtime & cloud saves).",
                active=is_steam_shortcut_installed(entry.key, entry.title),
            )

            def _on_steam_toggled(row: Adw.SwitchRow, _pspec, e: GameEntry = entry) -> None:
                if row.get_active():
                    res = add_steam_shortcut(
                        e.key,
                        e.title,
                        e.install_dir,
                        product_id=e.product_id,
                    )
                    if not res.get("ok"):
                        row.set_active(False)
                    self.on_toast(res.get("message") or "Updated Steam shortcut.")
                else:
                    res = remove_steam_shortcut(e.key, e.title)
                    self.on_toast(res.get("message") or "Removed Steam shortcut.")

            steam_row.connect("notify::active", _on_steam_toggled)

            pt_secs, _ = get_playtime(entry.key)
            um = get_user_meta(entry.key)
            verify_btn = button("Verify & Repair", lambda e=entry: self._on_verify(e))
            uninstall_btn = button("Uninstall", self._on_uninstall, styles=("destructive-action",))

            # Launch parameters expander
            launch_exp = Adw.ExpanderRow(
                title="Launch Parameters",
                subtitle=esc(um.launch_args or um.env_vars or "Custom arguments & environment variables"),
            )
            args_row = Adw.EntryRow(title="Extra Launch Arguments (e.g. -windowed)")
            args_row.set_text(um.launch_args)
            args_row.connect("changed", lambda r, k=entry.key: self._save_launch_param(k, "launch_args", r.get_text()))
            env_row = Adw.EntryRow(title="Environment Variables (e.g. MANGOHUD=1)")
            env_row.set_text(um.env_vars)
            env_row.connect("changed", lambda r, k=entry.key: self._save_launch_param(k, "env_vars", r.get_text()))
            launch_exp.add_row(args_row)
            launch_exp.add_row(env_row)

            rows = [
                action_row("Install Location", entry.install_dir),
                action_row("Runner", "Native Linux" if entry.runner_kind == "native" else entry.runner_kind.title()),
                action_row("Playtime", format_playtime(pt_secs)),
                launch_exp,
                action_row("File Integrity", "Check permissions and verify installed files.", verify_btn),
                shortcut_row,
                steam_row,
                action_row("Remove Game", "Deletes the game files and shortcut.", uninstall_btn),
            ]
            self._append_detail_section("installation", group("Installation", "", *rows))

        # ---- Achievements, Stats, Leaderboards, DLCs, Builds & Community Reviews (async) ----
        # Keep empty async containers hidden until populated so they never add blank vertical gaps.
        self.dlc_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, visible=False)
        self._append_detail_section("dlc", self.dlc_box)
        self.achievements_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, visible=False)
        self._append_detail_section("achievements", self.achievements_box)
        self.stats_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, visible=False)
        self._append_detail_section("stats", self.stats_box)
        self.builds_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, visible=False)
        self._append_detail_section("builds", self.builds_box)
        self.reviews_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, visible=False)
        self._append_detail_section("reviews", self.reviews_box)
        if entry.product_id:
            self._load_dlcs_async(entry, gen)
            self._load_achievements_async(entry.product_id, gen)
            self._load_stats_and_reviews_async(entry.product_id, gen)
            self._load_builds_async(entry.product_id, entry.key, entry.version, gen)

        # ---- Local installers group ----
        if entry.local_installers:
            inst_rows = []
            for path_str in entry.local_installers:
                p = Path(path_str)
                kind = "Linux .sh Installer" if p.suffix.lower() == ".sh" else "Windows .exe Installer"
                inst_btn = button(
                    "Install…",
                    lambda fp=p: self.on_install_file(fp, entry.product_id),
                    styles=("suggested-action",),
                )
                inst_rows.append(action_row(p.name, kind, inst_btn))
            self._append_detail_section("downloads", group("Local Installers", "", *inst_rows))

        # ---- Remote GOG installers & Bonus Content (on-demand by default; optional auto-fetch) ----
        self.remote_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        self._append_detail_section("downloads", self.remote_box)
        if entry.product_id:
            if load_config().get("auto_fetch_bonus_content", False):
                self._auto_load_downloads(entry.product_id, gen)
            else:
                fetch_btn = button(
                    "Browse GOG Files",
                    self._fetch_remote_downloads,
                    icon="folder-download-symbolic",
                )
                self.remote_box.append(
                    group(
                        "Other Downloads",
                        "",
                        action_row(
                            "Installers, DLCs & Bonus Content",
                            "Browse alternate OS installers, owned DLCs, wallpapers, soundtracks, serial keys, and changelogs.",
                            fetch_btn,
                        ),
                    )
                )

    # ---- Store metadata ----

    def _load_store_metadata_async(self, product_id: int, gen: int) -> None:
        def worker() -> None:
            meta = fetch_store_metadata(product_id)
            if meta:
                GLib.idle_add(self._render_store_metadata, meta, gen)

        threading.Thread(target=worker, daemon=True).start()

    def _render_store_metadata(self, meta: StoreMetadata, gen: int) -> bool:
        if gen != self._load_gen or self._account_id != active_account_id():
            return False
        self._clear_box(self.store_box)

        if meta.background_url and hasattr(self, "_hero_banner"):
            def _load_bg() -> None:
                p = fetch_cached_screenshot(meta.product_id, -1, meta.background_url)
                if p and p.is_file():
                    def _apply_bg() -> bool:
                        if gen == self._load_gen:
                            self._hero_bg_pic.set_filename(str(p))
                            self._hero_banner.set_visible(True)
                        return False
                    GLib.idle_add(_apply_bg)
            threading.Thread(target=_load_bg, daemon=True).start()

        rows: list[Gtk.Widget] = []
        if meta.summary:
            summary_lbl = Gtk.Label(
                label=meta.summary,
                wrap=True,
                xalign=0,
                margin_top=12,
                margin_bottom=12,
                margin_start=14,
                margin_end=14,
            )
            summary_row = Adw.PreferencesRow(activatable=False, child=summary_lbl)
            rows.append(summary_row)

        if meta.release_date:
            rows.append(action_row("Release Date", meta.release_date))
        if meta.languages:
            shown = ", ".join(meta.languages[:8])
            if len(meta.languages) > 8:
                shown += f" (+{len(meta.languages) - 8} more)"
            rows.append(action_row("Languages", shown))
        if meta.store_url:
            store_btn = button(
                "View on GOG",
                lambda u=meta.store_url: open_uri(self.window, u),
                icon="external-link-symbolic",
                styles=("flat",),
            )
            rows.append(action_row("Store Page", "Open product page in your browser", store_btn))

        if meta.videos:
            vids = list(meta.videos[:6])
            t_strip = Gtk.Box(
                orientation=Gtk.Orientation.HORIZONTAL,
                spacing=12,
                margin_top=10,
                margin_bottom=10,
                margin_start=12,
                margin_end=12,
            )
            for idx, vid in enumerate(vids):
                ov = Gtk.Overlay()
                pic = Gtk.Picture(
                    content_fit=Gtk.ContentFit.COVER,
                    can_shrink=True,
                    css_classes=["gog-cover"],
                )
                pic.set_size_request(MEDIA_WIDTH, MEDIA_HEIGHT)
                ov.set_child(pic)
                play_badge = Gtk.Image.new_from_icon_name("media-playback-start-symbolic")
                play_badge.set_pixel_size(28)
                play_badge.set_halign(Gtk.Align.CENTER)
                play_badge.set_valign(Gtk.Align.CENTER)
                play_badge.add_css_class("osd")
                play_badge.add_css_class("circular")
                ov.add_overlay(play_badge)

                card_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
                card_box.append(ov)
                card_box.append(
                    Gtk.Label(
                        label=vid.title or f"Trailer {idx + 1}",
                        xalign=0,
                        css_classes=["caption", "dim-label"],
                    )
                )
                t_btn = Gtk.Button(
                    child=card_box,
                    css_classes=["flat"],
                    tooltip_text=f"Play {vid.title}",
                )
                t_btn.set_cursor_from_name("pointer")
                t_btn.connect("clicked", lambda _b, v=vid: self._open_trailer_player(v))
                t_strip.append(t_btn)
                if vid.thumbnail_url:
                    self._load_trailer_thumb_async(meta.product_id, idx, vid.thumbnail_url, pic, gen)
            t_scroll = Gtk.ScrolledWindow(
                vscrollbar_policy=Gtk.PolicyType.NEVER,
                min_content_height=168,
                child=t_strip,
            )
            rows.append(Adw.PreferencesRow(activatable=False, child=t_scroll))

        if meta.screenshot_urls:
            shots = list(meta.screenshot_urls[:6])
            strip = Gtk.Box(
                orientation=Gtk.Orientation.HORIZONTAL,
                spacing=10,
                margin_top=10,
                margin_bottom=10,
                margin_start=12,
                margin_end=12,
            )
            for idx, shot_url in enumerate(shots):
                pic = Gtk.Picture(
                    content_fit=Gtk.ContentFit.COVER,
                    can_shrink=True,
                    css_classes=["gog-cover"],
                )
                pic.set_size_request(MEDIA_WIDTH, MEDIA_HEIGHT)
                shot_btn = Gtk.Button(
                    child=pic,
                    css_classes=["flat"],
                    tooltip_text="Click to view larger screenshot",
                )
                shot_btn.set_cursor_from_name("pointer")
                shot_btn.connect(
                    "clicked",
                    lambda _b, pid=meta.product_id, all_urls=shots, i=idx: self._open_screenshot_lightbox(
                        pid, all_urls, i
                    ),
                )
                strip.append(shot_btn)
                self._load_screenshot_async(meta.product_id, idx, shot_url, pic, gen)
            scroll = Gtk.ScrolledWindow(
                vscrollbar_policy=Gtk.PolicyType.NEVER,
                min_content_height=152,
                child=strip,
            )
            rows.append(Adw.PreferencesRow(activatable=False, child=scroll))

        if rows:
            self.store_box.append(group("About This Game", "", *rows))
            self.store_box.set_visible(True)
        return False

    def _load_trailer_thumb_async(
        self, product_id: int, idx: int, url: str, pic: Gtk.Picture, gen: int
    ) -> None:
        def worker() -> None:
            p = fetch_cached_video_thumbnail(product_id, idx, url)
            if p:
                GLib.idle_add(self._apply_screenshot, pic, p, gen)

        threading.Thread(target=worker, daemon=True).start()

    def _open_trailer_player(self, vid: StoreVideo) -> None:
        try:
            gi.require_version("WebKit", "6.0")
            from gi.repository import WebKit  # type: ignore
        except Exception:
            open_uri(self.get_root(), vid.watch_url or vid.video_url)
            return

        win = Adw.Window(
            transient_for=self.get_root() if isinstance(self.get_root(), Gtk.Window) else None,
            modal=True,
            title=f"{self.entry.title} - {vid.title}",
            default_width=880,
            default_height=540,
        )
        tb = Adw.ToolbarView()
        hb = Adw.HeaderBar()
        ext_btn = button(
            "Open in Browser",
            lambda: open_uri(self.get_root(), vid.watch_url or vid.video_url),
            icon="external-link-symbolic",
        )
        hb.pack_end(ext_btn)
        tb.add_top_bar(hb)

        wv = WebKit.WebView()
        request = WebKit.URIRequest.new(vid.video_url)
        request.get_http_headers().replace("Referer", TRAILER_REFERER)
        wv.load_request(request)
        tb.set_content(wv)
        win.set_content(tb)
        win.present()

    def _load_screenshot_async(
        self, product_id: int, idx: int, url: str, pic: Gtk.Picture, gen: int
    ) -> None:
        def worker() -> None:
            p = fetch_cached_screenshot(product_id, idx, url)
            if p:
                GLib.idle_add(self._apply_screenshot, pic, p, gen)

        threading.Thread(target=worker, daemon=True).start()

    def _apply_screenshot(self, pic: Gtk.Picture, path: Path, gen: int) -> bool:
        if gen != self._load_gen or pic.get_parent() is None:
            return False
        tex = texture_from_path(path)
        if tex:
            pic.set_paintable(tex)
        return False

    def _open_screenshot_lightbox(
        self, product_id: int, urls: list[str], start_idx: int
    ) -> None:
        if not urls:
            return
        state = {"idx": max(0, min(start_idx, len(urls) - 1))}
        dlg = Adw.Dialog(
            title=f"Screenshot {state['idx'] + 1} of {len(urls)}",
            content_width=920,
            content_height=600,
        )
        toolbar = Adw.ToolbarView()
        header = Adw.HeaderBar()

        prev_btn = Gtk.Button(icon_name="go-previous-symbolic", tooltip_text="Previous screenshot")
        next_btn = Gtk.Button(icon_name="go-next-symbolic", tooltip_text="Next screenshot")
        if len(urls) > 1:
            header.pack_start(prev_btn)
            header.pack_start(next_btn)
        toolbar.add_top_bar(header)

        pic = Gtk.Picture(
            content_fit=Gtk.ContentFit.CONTAIN,
            can_shrink=True,
            hexpand=True,
            vexpand=True,
            margin_top=12,
            margin_bottom=12,
            margin_start=12,
            margin_end=12,
        )
        toolbar.set_content(pic)
        dlg.set_child(toolbar)

        def show_index(new_idx: int) -> None:
            idx = new_idx % len(urls)
            state["idx"] = idx
            dlg.set_title(f"Screenshot {idx + 1} of {len(urls)}")
            url = urls[idx]

            def worker() -> None:
                p = fetch_cached_screenshot(product_id, idx, url)
                if p:
                    GLib.idle_add(_apply_lightbox, idx, p)

            threading.Thread(target=worker, daemon=True).start()

        def _apply_lightbox(expected_idx: int, path: Path) -> bool:
            if state["idx"] != expected_idx:
                return False
            tex = texture_from_path(path)
            if tex:
                pic.set_paintable(tex)
            return False

        prev_btn.connect("clicked", lambda *_: show_index(state["idx"] - 1))
        next_btn.connect("clicked", lambda *_: show_index(state["idx"] + 1))
        show_index(state["idx"])
        dlg.present(self.window)

    # ---- DLCs & Language (IApps) ----

    def _load_dlcs_async(self, entry: GameEntry, gen: int) -> None:
        owner = active_account_id()
        hit, cached = _cache_get("dlcs", entry.product_id)
        if hit:
            if cached and (cached.get("dlcs") or len(cached.get("available_languages") or []) > 1):
                self._render_dlcs_and_language(entry, cached, gen)
            return

        def worker() -> None:
            try:
                info = fetch_game_dlcs_and_languages(entry.product_id, install_dir=entry.install_dir)
                _cache_set("dlcs", entry.product_id, info, owner)
                if info.get("dlcs") or len(info.get("available_languages") or []) > 1:
                    GLib.idle_add(self._render_dlcs_and_language, entry, info, gen)
            except Exception:
                pass

        _DETAIL_EXECUTOR.submit(worker)

    def _render_dlcs_and_language(
        self, entry: GameEntry, info: dict, gen: int
    ) -> bool:
        if gen != self._load_gen or self._account_id != active_account_id():
            return False
        self._clear_box(self.dlc_box)
        rows = []

        langs = info.get("available_languages") or ["English"]
        cur_lang = info.get("current_language") or "English"
        if len(langs) > 1 or entry.installed:
            lang_row = Adw.ComboRow(
                title="Game Language",
                subtitle="Updates goggame info for Galaxy SDK games.",
                model=Gtk.StringList.new(langs),
                selected=langs.index(cur_lang) if cur_lang in langs else 0,
            )

            def _on_lang_changed(row: Adw.ComboRow, _pspec) -> None:
                idx = row.get_selected()
                if 0 <= idx < len(langs):
                    ok, msg = set_game_language(entry.install_dir, entry.product_id, langs[idx])
                    self.on_toast(msg)

            lang_row.connect("notify::selected", _on_lang_changed)
            rows.append(lang_row)

        dlcs = info.get("dlcs") or []
        if dlcs:
            installed_n = sum(1 for d in dlcs if d.get("installed"))
            exp = Adw.ExpanderRow(
                title=esc("Owned DLCs"),
                subtitle=esc(f"{installed_n} of {len(dlcs)} installed"),
                expanded=section_expanded("dlc"),
            )
            for d in dlcs:
                is_inst = bool(d.get("installed"))
                sub = f"{'Installed' if is_inst else 'Not installed'} • {d.get('size_text') or d.get('os_name', '')}"

                def _install_dlc(dlc=d) -> None:
                    self.on_toast(f"Downloading DLC: {dlc['title']}…")
                    dest = nebula_downloads_dir() / "DLC"

                    def _done(path: Path, title=dlc["title"], pid=entry.product_id) -> None:
                        record_dlc_installed(pid, title, installed=True)
                        GLib.idle_add(self.on_install_file, path, pid)

                    task = get_download_manager().enqueue(
                        title=f"DLC: {dlc['title']}",
                        url=dlc["downlink"],
                        dest_dir=dest,
                        product_id=entry.product_id,
                        kind="dlc",
                        on_complete=_done,
                    )
                    self._render_hero_download(task)

                btn = button(
                    "Reinstall" if is_inst else "Install DLC",
                    _install_dlc,
                    styles=("flat",) if is_inst else ("suggested-action",),
                )
                exp.add_row(action_row(d["title"], sub, btn))
            rows.append(exp)

        if rows:
            self.dlc_box.append(group("DLCs & Language", "", *rows))
            self.dlc_box.set_visible(True)
        return False

    # ---- GOG Achievements ----

    def _load_achievements_async(self, product_id: int, gen: int) -> None:
        owner = active_account_id()
        hit, cached = _cache_get("achievements", product_id)
        if hit:
            if cached:
                self._render_achievements(product_id, cached, gen)
            return

        def worker() -> None:
            try:
                achs = fetch_game_achievements(product_id)
                _cache_set("achievements", product_id, achs, owner)
                if achs:
                    GLib.idle_add(self._render_achievements, product_id, achs, gen)
            except Exception:
                pass

        _DETAIL_EXECUTOR.submit(worker)

    def _render_achievements(self, product_id: int, achievements: list[Achievement], gen: int) -> bool:
        if gen != self._load_gen or self._account_id != active_account_id():
            return False
        self._clear_box(self.achievements_box)
        total = len(achievements)
        unlocked = sum(1 for a in achievements if a.unlocked)
        pct = int(100 * unlocked / max(1, total))

        exp = Adw.ExpanderRow(
            title="Achievements",
            subtitle=f"{unlocked} of {total} unlocked ({pct}%)",
            expanded=section_expanded("achievements"),
        )
        for ach in achievements[:40]:
            parts = []
            if ach.unlocked and ach.date_unlocked:
                parts.append(f"Unlocked {ach.date_unlocked}")
            if ach.rarity_label:
                parts.append(ach.rarity_label)
            if ach.description:
                parts.append(ach.description)
            sub = " • ".join(parts)
            row = action_row(ach.name, sub)
            icon_name = "emblem-ok-symbolic" if ach.unlocked else "changes-prevent-symbolic"
            row.add_prefix(Gtk.Image.new_from_icon_name(icon_name))
            if ach.unlocked and ach.key and self.entry and self.entry.product_id:
                pid_val = self.entry.product_id
                ach_key = ach.key
                ach_title = ach.name

                def _confirm_clear(k=ach_key, t=ach_title, pid=pid_val) -> None:
                    dlg = Adw.AlertDialog(
                        heading="Clear Achievement?",
                        body=f"Reset “{t}” on GOG Galaxy so it can be unlocked again?",
                    )
                    dlg.add_response("cancel", "Cancel")
                    dlg.add_response("clear", "Clear Achievement")
                    dlg.set_response_appearance("clear", Adw.ResponseAppearance.DESTRUCTIVE)

                    def _on_resp(_d, resp: str) -> None:
                        if resp != "clear":
                            return

                        def _w() -> None:
                            from ..core.achievements import clear_game_achievement

                            ok, msg = clear_game_achievement(pid, k)
                            GLib.idle_add(self.on_toast, msg)
                            if ok:
                                _DETAIL_CACHE.forget("achievements", pid)
                                GLib.idle_add(self._load_achievements_async, pid, gen)

                        _DETAIL_EXECUTOR.submit(_w)

                    dlg.connect("response", _on_resp)
                    dlg.present(self.window)

                clr_btn = button("Reset", _confirm_clear, styles=("flat",))
                clr_btn.set_valign(Gtk.Align.CENTER)
                row.add_suffix(clr_btn)
            exp.add_row(row)

        prog_box = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=4,
            margin_top=10,
            margin_bottom=10,
            margin_start=14,
            margin_end=14,
        )
        prog_box.append(Gtk.ProgressBar(fraction=unlocked / max(1, total)))
        prog_row = Adw.PreferencesRow(activatable=False, child=prog_box)

        cmp_btn = button(
            "Compare with Friend",
            lambda pid=product_id: self._open_compare_achievements_dialog(pid),
            icon="system-users-symbolic",
            styles=("flat",),
        )
        grp = group(f"Achievements ({unlocked}/{total})", "", prog_row, exp)
        grp.set_header_suffix(cmp_btn)
        self.achievements_box.append(grp)
        self.achievements_box.set_visible(True)
        return False

    def _open_compare_achievements_dialog(self, product_id: int) -> None:
        dlg = Adw.Dialog(title="Compare Achievements", content_width=480, content_height=540)
        toolbar = Adw.ToolbarView()
        toolbar.add_top_bar(Adw.HeaderBar())
        scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        body = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=12,
            margin_top=14,
            margin_bottom=16,
            margin_start=16,
            margin_end=16,
        )
        body.append(Gtk.Label(label="Loading friends…", css_classes=["dim-label"]))
        scroll.set_child(body)
        toolbar.set_content(scroll)
        dlg.set_child(toolbar)
        dlg.present(self)

        def load_friends() -> None:
            friends = fetch_friends_with_presence()
            GLib.idle_add(show_friends, friends)

        def show_friends(friends) -> bool:
            self._clear_box(body)
            if not friends:
                body.append(Gtk.Label(label="No GOG friends found to compare with.", css_classes=["dim-label"]))
                return False
            f_rows = []
            for fr in friends[:30]:
                def _pick(friend=fr) -> None:
                    self._clear_box(body)
                    body.append(Gtk.Label(label=f"Comparing with {friend.username}…", css_classes=["dim-label"]))

                    def cw() -> None:
                        res = compare_game_achievements_with_friend(product_id, friend.user_id)
                        GLib.idle_add(show_comparison, friend.username, res)

                    threading.Thread(target=cw, daemon=True).start()

                f_rows.append(action_row(fr.username, fr.status.title(), button("Compare", _pick, styles=("suggested-action",))))
            body.append(group("Select a Friend", "", *f_rows))
            return False

        def show_comparison(friend_name: str, res: dict) -> bool:
            self._clear_box(body)
            items = res.get("items") or []
            if not items:
                body.append(Gtk.Label(label="No achievement data available for comparison.", css_classes=["dim-label"]))
                return False
            summary = f"You: {res['mine_unlocked']}/{res['total']}  •  {friend_name}: {res['friend_unlocked']}/{res['total']}"
            c_rows = []
            for it in items[:50]:
                m_str = "You ✓" if it["mine_unlocked"] else "You -"
                f_str = f"{friend_name} ✓" if it["friend_unlocked"] else f"{friend_name} -"
                c_rows.append(action_row(it["name"], f"{m_str}  •  {f_str}"))
            body.append(group(summary, "", *c_rows))
            return False

        threading.Thread(target=load_friends, daemon=True).start()

    def _load_stats_and_reviews_async(self, product_id: int, gen: int) -> None:
        owner = active_account_id()
        hit_r, cached_r = _cache_get("reviews", product_id)
        hit_s, cached_s = _cache_get("stats", product_id)
        if hit_r and cached_r:
            self._render_reviews(cached_r, gen)
        if hit_s and cached_s and (cached_s[0] or cached_s[1]):
            self._render_stats_and_leaderboards(cached_s[0], cached_s[1], gen)
        if hit_r and hit_s:
            return

        def worker() -> None:
            if not hit_r:
                try:
                    reviews = fetch_game_reviews(product_id)
                    _cache_set("reviews", product_id, reviews, owner)
                    if reviews:
                        GLib.idle_add(self._render_reviews, reviews, gen)
                except Exception:
                    pass
            if not hit_s:
                try:
                    tokens = ensure_valid_tokens()
                    if tokens:
                        stats, lbs = fetch_game_stats_and_leaderboards(product_id, tokens)
                        _cache_set("stats", product_id, (stats, lbs), owner)
                        if stats or lbs:
                            GLib.idle_add(self._render_stats_and_leaderboards, stats, lbs, gen)
                except Exception:
                    pass

        _DETAIL_EXECUTOR.submit(worker)

    def _render_stats_and_leaderboards(
        self, stats: list[GameStat], leaderboards: list[LeaderboardInfo], gen: int
    ) -> bool:
        if gen != self._load_gen or self._account_id != active_account_id():
            return False
        self._clear_box(self.stats_box)
        rows = []
        if stats:
            exp = Adw.ExpanderRow(title="Game Stats", subtitle=f"{len(stats)} tracked stats",
                                  expanded=section_expanded("stats"))
            for st in stats[:25]:
                exp.add_row(action_row(st.name, st.value))
            rows.append(exp)
        for lb in leaderboards[:3]:
            exp = Adw.ExpanderRow(title=esc(lb.name), subtitle="GOG Galaxy Leaderboard",
                                  expanded=section_expanded("stats"))
            entry_rows: list[Gtk.Widget] = []

            def _set_lb_rows(items_list, target_exp=exp, tracked=entry_rows) -> bool:
                for old_r in tracked:
                    target_exp.remove(old_r)
                tracked.clear()
                if not items_list:
                    r = action_row("No entries found", "Try another leaderboard scope.")
                    target_exp.add_row(r)
                    tracked.append(r)
                else:
                    for e in items_list[:10]:
                        r = action_row(f"#{e.rank} {e.username}", str(e.score))
                        target_exp.add_row(r)
                        tracked.append(r)
                return False

            if lb.leaderboard_id and self.entry and self.entry.product_id:
                scope_dd = Gtk.DropDown.new_from_strings(["Global", "Around Me", "Friends"])
                scope_dd.set_valign(Gtk.Align.CENTER)
                scope_keys = ["global", "around_user", "friends"]
                pid_val = self.entry.product_id

                def _on_scope_change(dd, _pspec, lid=lb.leaderboard_id, pid=pid_val, cb=_set_lb_rows, expected_gen=gen) -> None:
                    sc = scope_keys[dd.get_selected()]

                    def _w() -> None:
                        from ..core.galaxy_social import fetch_leaderboard_entries

                        ents = fetch_leaderboard_entries(pid, lid, scope=sc, count=10)

                        def _apply() -> bool:
                            if self._load_gen != expected_gen:
                                return False
                            cb(ents)
                            return False

                        GLib.idle_add(_apply)

                    _DETAIL_EXECUTOR.submit(_w)

                scope_dd.connect("notify::selected", _on_scope_change)
                exp.add_suffix(scope_dd)

            _set_lb_rows(lb.entries)
            rows.append(exp)
        if rows:
            self.stats_box.append(group("Stats & Leaderboards", "", *rows))
            self.stats_box.set_visible(True)
        return False

    def _render_reviews(self, summary: GameReviewsSummary, gen: int) -> bool:
        if gen != self._load_gen or self._account_id != active_account_id():
            return False
        self._clear_box(self.reviews_box)
        exp = Adw.ExpanderRow(
            title=f"Community Rating: {summary.average_rating:.1f} / 5.0 ★",
            subtitle=f"Based on {summary.review_count} GOG reviews",
            expanded=section_expanded("reviews"),
        )
        for rev in summary.reviews[:5]:
            badge = "Verified Owner • " if rev.verified_owner else ""
            header = f"{rev.author} ({rev.rating:.1f}★)"
            if rev.title:
                header = f"{rev.title} - {header}"
            body_preview = (rev.body[:240] + "…") if len(rev.body) > 240 else rev.body
            exp.add_row(action_row(header, f"{badge}{body_preview}"))
        self.reviews_box.append(group("GOG Community Reviews", "", exp))
        self.reviews_box.set_visible(True)
        return False

    def _load_builds_async(
        self, product_id: int, game_key: str, installed_version: str, gen: int
    ) -> None:
        owner = active_account_id()
        hit, cached = _cache_get("builds", product_id)
        if hit:
            if cached:
                self._render_builds(cached, game_key, installed_version, gen)
            return

        def worker() -> None:
            try:
                builds = fetch_game_builds(product_id)
                _cache_set("builds", product_id, builds, owner)
                if builds:
                    GLib.idle_add(self._render_builds, builds, game_key, installed_version, gen)
            except Exception:
                pass

        _DETAIL_EXECUTOR.submit(worker)

    def _render_builds(
        self,
        builds: list[GalaxyBuild],
        game_key: str,
        installed_version: str,
        gen: int,
    ) -> bool:
        if gen != self._load_gen or self._account_id != active_account_id():
            return False
        self._clear_box(self.builds_box)
        pinned = get_pinned_build(game_key)
        update = check_build_update(installed_version, builds) if not pinned else None

        if pinned:
            status_sub = f"Pinned to {pinned.get('version_name') or pinned.get('build_id')}"
        elif update:
            status_sub = f"Update available: {update.version_name} (installed {installed_version})"
        else:
            status_sub = f"{len(builds)} published GOG Galaxy builds"

        exp = Adw.ExpanderRow(title=esc("Versions & Rollback"), subtitle=esc(status_sub))
        build_progress = Gtk.ProgressBar(
            show_text=True,
            ellipsize=Pango.EllipsizeMode.END,
        )
        build_prog_box = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            margin_top=10,
            margin_bottom=10,
            margin_start=14,
            margin_end=14,
        )
        build_prog_box.append(build_progress)
        build_prog_row = Adw.PreferencesRow(activatable=False, child=build_prog_box, visible=False)

        entry = self.current_entry
        can_delta = bool(entry and entry.installed and entry.install_dir)

        def _apply_build(target_build: GalaxyBuild, pin_after: bool) -> None:
            if not entry or not entry.install_dir:
                self.on_toast("Install the game first to apply Galaxy delta updates or rollbacks.")
                return
            build_prog_row.set_visible(True)
            build_progress.set_fraction(0.02)
            build_progress.set_text(f"Starting Galaxy depot sync for {target_build.version_name or target_build.build_id}…")

            def _cb(frac: float, msg: str) -> None:
                GLib.idle_add(build_progress.set_fraction, frac)
                GLib.idle_add(build_progress.set_text, msg)

            def worker() -> None:
                res = apply_galaxy_build(
                    target_build,
                    entry.install_dir,
                    game_key=game_key,
                    pin_after_install=pin_after,
                    progress_cb=_cb,
                )
                def _done() -> bool:
                    if res.get("ok"):
                        self.on_toast(
                            f"Build {res.get('version')}: updated {res.get('files_updated', 0)} files "
                            f"({res.get('files_skipped', 0)} unchanged)."
                        )
                        self._render_builds(builds, game_key, str(res.get("version") or installed_version), gen)
                    else:
                        build_progress.set_text(f"Failed: {res.get('error', 'Unknown error')}")
                        self.on_toast(f"Build update failed: {res.get('error')}")
                    return False
                GLib.idle_add(_done)

            threading.Thread(target=worker, daemon=True).start()

        if update and can_delta:
            upd_btn = button(
                f"Delta Update to {update.version_name}",
                lambda b=update: _apply_build(b, False),
                icon="software-update-available-symbolic",
                styles=("suggested-action",),
            )
            exp.add_row(action_row("Update Available", f"Download only changed files for {update.version_name}.", upd_btn))

        if pinned:
            clear_btn = button(
                "Use Latest",
                lambda k=game_key, b=builds, iv=installed_version, g=gen: self._pin_build(k, None, b, iv, g),
                styles=("flat",),
            )
            exp.add_row(action_row("Pinned Build", status_sub, clear_btn))

        for b in builds[:12]:
            is_pinned = bool(pinned and pinned.get("build_id") == b.build_id)
            pin_btn = button(
                "Pinned" if is_pinned else "Pin Version",
                lambda k=game_key, item=b, all_b=builds, iv=installed_version, g=gen: self._pin_build(k, item, all_b, iv, g),
                styles=("suggested-action",) if is_pinned else ("flat",),
            )
            sub = f"Build {b.build_id} • {b.os_name.title()} • {b.date_published}"
            if b.branch:
                sub = f"Branch: {b.branch} • {sub}"
            if can_delta:
                apply_btn = button(
                    "Install / Rollback",
                    lambda item=b: _apply_build(item, True),
                    styles=("flat",),
                )
                exp.add_row(action_row(b.version_name or f"Build {b.build_id}", sub, apply_btn, pin_btn))
            else:
                exp.add_row(action_row(b.version_name or f"Build {b.build_id}", sub, pin_btn))

        grp = group("GOG Galaxy Builds", "", exp, build_prog_row)
        self.builds_box.append(grp)
        self.builds_box.set_visible(True)
        return False

    def _pin_build(
        self,
        game_key: str,
        build: GalaxyBuild | None,
        builds: list[GalaxyBuild],
        installed_version: str,
        gen: int,
    ) -> None:
        set_pinned_build(game_key, build)
        if build is None:
            self.on_toast("Cleared version pin - tracking latest build.")
        else:
            self.on_toast(f"Pinned to {build.version_name or build.build_id}")
        self._render_builds(builds, game_key, installed_version, gen)

    # ---- User Tags ----

    def _build_tags_group(self, entry: GameEntry) -> Gtk.Widget:
        current = get_game_tags(entry.key)
        entry.tags = list(current)

        chips_flow = Gtk.FlowBox(
            selection_mode=Gtk.SelectionMode.NONE,
            column_spacing=6,
            row_spacing=6,
            max_children_per_line=8,
            margin_top=10,
            margin_bottom=10,
            margin_start=12,
            margin_end=12,
        )
        if current:
            for tag in current:
                chip = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4, css_classes=["gog-pill-badge"])
                chip.append(Gtk.Label(label=tag))
                rm = Gtk.Button(
                    icon_name="window-close-symbolic",
                    css_classes=["flat", "circular"],
                    tooltip_text=f"Remove tag '{tag}'",
                )
                rm.connect("clicked", lambda *_, t=tag: self._remove_tag(t))
                chip.append(rm)
                chips_flow.append(chip)
        else:
            chips_flow.append(
                Gtk.Label(label="No tags yet - add tags below to organize and filter your library.", css_classes=["dim-label", "caption"], xalign=0)
            )

        tags_row = Adw.PreferencesRow(activatable=False, child=chips_flow)

        tag_entry = Adw.EntryRow(title="Add tag (e.g. Favorites, Backlog, Cozy)")
        add_btn = button("Add", lambda: self._add_tag(tag_entry), styles=("suggested-action",))
        add_btn.set_valign(Gtk.Align.CENTER)
        tag_entry.add_suffix(add_btn)
        tag_entry.connect("entry-activated", lambda *_: self._add_tag(tag_entry))

        rows: list[Gtk.Widget] = [tags_row, tag_entry]

        # Quick-pick existing tags from other games
        existing_lower = {t.lower() for t in current}
        suggestions = [t for t in all_known_tags() if t.lower() not in existing_lower][:10]
        if suggestions:
            sug_flow = Gtk.FlowBox(
                selection_mode=Gtk.SelectionMode.NONE,
                column_spacing=6,
                row_spacing=6,
                max_children_per_line=8,
                margin_top=8,
                margin_bottom=8,
                margin_start=12,
                margin_end=12,
            )
            for tag in suggestions:
                sbtn = button(f"+ {tag}", lambda t=tag: self._add_tag_text(t), styles=("pill", "flat"))
                sug_flow.append(sbtn)
            rows.append(Adw.PreferencesRow(activatable=False, child=sug_flow))

        return group("Tags", "Use tags to filter your library and build saved custom views.", *rows)

    # ---- Personal: Rating, Notes, Custom Cover, Hide ----

    def _build_personal_group(self, entry: GameEntry) -> Gtk.Widget:
        um = get_user_meta(entry.key)

        rating_labels = [
            "Not Rated",
            "★☆☆☆☆ (1 / 5)",
            "★★☆☆☆ (2 / 5)",
            "★★★☆☆ (3 / 5)",
            "★★★★☆ (4 / 5)",
            "★★★★★ (5 / 5)",
        ]
        rating_row = Adw.ComboRow(
            title="My Rating",
            model=Gtk.StringList.new(rating_labels),
            selected=um.rating,
        )
        rating_row.connect(
            "notify::selected",
            lambda r, *_: self._on_rating_changed(entry.key, r.get_selected()),
        )

        # Notes expander
        preview = um.notes.splitlines()[0][:60] if um.notes.strip() else "Add personal notes, builds, or reminders"
        notes_exp = Adw.ExpanderRow(title="Notes", subtitle=esc(preview))
        notes_view = Gtk.TextView(
            wrap_mode=Gtk.WrapMode.WORD_CHAR,
            top_margin=8,
            bottom_margin=8,
            left_margin=10,
            right_margin=10,
        )
        notes_view.get_buffer().set_text(um.notes)
        notes_scroll = Gtk.ScrolledWindow(min_content_height=110, child=notes_view)
        notes_box = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=8,
            margin_top=8,
            margin_bottom=10,
            margin_start=12,
            margin_end=12,
        )
        notes_box.append(Gtk.Frame(child=notes_scroll))
        save_notes_btn = button(
            "Save Notes",
            lambda: self._on_save_notes(entry.key, notes_view, notes_exp),
            styles=("suggested-action",),
        )
        save_notes_btn.set_halign(Gtk.Align.END)
        notes_box.append(save_notes_btn)
        notes_exp.add_row(Adw.PreferencesRow(activatable=False, child=notes_box))

        # Custom Cover Art
        cover_btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6, valign=Gtk.Align.CENTER)
        cover_btns.append(button("Choose Image…", lambda e=entry: self._pick_custom_cover(e)))
        if um.custom_cover:
            cover_btns.append(button("Reset", lambda e=entry: self._reset_custom_cover(e), styles=("flat",)))
        cover_row = action_row(
            "Custom Cover Art",
            Path(um.custom_cover).name if um.custom_cover else "Using default GOG cover art",
            cover_btns,
        )

        # Hide from Library
        hide_row = Adw.SwitchRow(
            title="Hide from Library",
            subtitle="Moves this game to the Hidden view in the sidebar.",
            active=um.hidden,
        )
        hide_row.connect(
            "notify::active",
            lambda r, *_: self._on_hidden_toggled(entry.key, r.get_active()),
        )

        return group("Personal", "", rating_row, notes_exp, cover_row, hide_row)

    def _on_rating_changed(self, game_key: str, rating: int) -> None:
        um = get_user_meta(game_key)
        if um.rating == rating:
            return
        um.rating = int(rating)
        save_user_meta(game_key, um)
        if self.entry:
            self.entry.rating = um.rating
        self.on_changed()

    def _on_save_notes(self, game_key: str, view: Gtk.TextView, exp: Adw.ExpanderRow) -> None:
        buf = view.get_buffer()
        text = buf.get_text(buf.get_start_iter(), buf.get_end_iter(), True).strip()
        um = get_user_meta(game_key)
        um.notes = text
        save_user_meta(game_key, um)
        preview = text.splitlines()[0][:60] if text else "Add personal notes, builds, or reminders"
        exp.set_subtitle(esc(preview))
        self.on_toast("Notes saved")

    def _pick_custom_cover(self, entry: GameEntry) -> None:
        dialog = Gtk.FileDialog(title=f"Choose Cover Image for {entry.title}")
        flt = Gtk.FileFilter()
        flt.set_name("Images (*.png, *.jpg, *.webp)")
        for pat in ("*.png", "*.jpg", "*.jpeg", "*.webp"):
            flt.add_pattern(pat)
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(flt)
        dialog.set_filters(filters)

        def on_done(dlg, res) -> None:
            try:
                f = dlg.open_finish(res)
            except Exception:
                return
            if f and f.get_path():
                dest = set_custom_cover(entry.key, Path(f.get_path()))
                entry.custom_cover = str(dest)
                self.on_toast("Custom cover updated")
                self._rebuild()
                self.on_changed()

        dialog.open(self.window, None, on_done)

    def _reset_custom_cover(self, entry: GameEntry) -> None:
        clear_custom_cover(entry.key)
        entry.custom_cover = ""
        self.on_toast("Reset to default cover")
        self._rebuild()
        self.on_changed()

    def _on_hidden_toggled(self, game_key: str, hidden: bool) -> None:
        um = get_user_meta(game_key)
        if um.hidden == hidden:
            return
        um.hidden = hidden
        save_user_meta(game_key, um)
        if self.entry:
            self.entry.hidden = hidden
        self.on_toast("Game hidden from main library" if hidden else "Game restored to library")
        self.on_changed()

    def _save_launch_param(self, game_key: str, field: str, value: str) -> None:
        um = get_user_meta(game_key)
        setattr(um, field, value.strip())
        save_user_meta(game_key, um)

    def _on_verify(self, entry: GameEntry) -> None:
        self.on_toast(f"Verifying {entry.title}…")
        installer_sh = next(
            (Path(p) for p in entry.local_installers if p.lower().endswith(".sh")),
            None,
        )

        def worker() -> None:
            rep = verify_and_repair(
                Path(entry.install_dir),
                runner_kind=entry.runner_kind,
                installer_sh=installer_sh,
            )
            GLib.idle_add(self.on_toast, rep.summary)

        threading.Thread(target=worker, daemon=True).start()

    # ---- GOG Cloud Saves ----

    def _build_cloud_saves_group(self, entry: GameEntry) -> Gtk.Widget:
        saved_dir = get_cloud_folder(entry.key)
        folder_text = str(saved_dir) if saved_dir else "Auto-detect (or choose save folder for Linux ports)"
        folder_btn = button("Choose Folder…", lambda e=entry: self._pick_cloud_folder(e))
        um = get_user_meta(entry.key)
        auto_sync_switch = Adw.SwitchRow(
            title="Auto-Sync Cloud Saves",
            subtitle="Automatically sync GOG cloud saves on launch and when the game closes.",
            active=bool(um.cloud_sync_enabled),
        )

        def _on_cloud_toggle(row: Adw.SwitchRow, _pspec, k=entry.key) -> None:
            m = get_user_meta(k)
            m.cloud_sync_enabled = bool(row.get_active())
            save_user_meta(k, m)
            self.on_toast(
                "Auto cloud sync enabled for this game."
                if m.cloud_sync_enabled
                else "Auto cloud sync disabled for this game."
            )

        auto_sync_switch.connect("notify::active", _on_cloud_toggle)
        self.cloud_folder_row = action_row("Local Save Folder", folder_text, folder_btn)

        card = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=8,
            margin_top=12,
            margin_bottom=12,
            margin_start=14,
            margin_end=14,
        )
        status_lbl = Gtk.Label(
            label="Sync saves with official GOG Galaxy Cloud Storage. Automatic local backups are created before overwriting.",
            xalign=0,
            wrap=True,
            css_classes=["dim-label", "caption"],
        )
        card.append(status_lbl)

        prog_bar = Gtk.ProgressBar(
            show_text=True,
            ellipsize=Pango.EllipsizeMode.END,
            visible=False,
        )
        btn_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        btn_box.append(
            button(
                "Sync Now",
                lambda e=entry, lbl=status_lbl, bar=prog_bar: self._run_cloud_sync(e, "sync", lbl, bar),
                icon="emblem-synchronizing-symbolic",
                styles=("suggested-action",),
            )
        )
        btn_box.append(
            button(
                "Download",
                lambda e=entry, lbl=status_lbl, bar=prog_bar: self._run_cloud_sync(e, "download", lbl, bar),
                icon="folder-download-symbolic",
            )
        )
        btn_box.append(
            button(
                "Upload",
                lambda e=entry, lbl=status_lbl, bar=prog_bar: self._run_cloud_sync(e, "upload", lbl, bar),
                icon="document-send-symbolic",
            )
        )
        card.append(btn_box)
        card.append(prog_bar)

        actions_row = Adw.PreferencesRow(activatable=False, child=card)
        return group(
            "GOG Cloud Saves",
            "Official GOG Galaxy cloud save synchronization.",
            auto_sync_switch,
            self.cloud_folder_row,
            actions_row,
        )

    def _pick_cloud_folder(self, entry: GameEntry) -> None:
        dialog = Gtk.FileDialog(title=f"Choose Save Folder for {entry.title}")
        cur = get_cloud_folder(entry.key)
        if cur and cur.is_dir():
            dialog.set_initial_folder(Gio.File.new_for_path(str(cur)))

        def on_done(dlg, res) -> None:
            try:
                folder = dlg.select_folder_finish(res)
            except Exception:
                return
            if folder and folder.get_path():
                set_cloud_folder(entry.key, folder.get_path())
                self.cloud_folder_row.set_subtitle(esc(folder.get_path()))
                self.on_toast("Saved cloud-save folder")

        dialog.select_folder(self.window, None, on_done)

    def _run_cloud_sync(
        self,
        entry: GameEntry,
        mode: str,
        status_lbl: Gtk.Label,
        prog_bar: Gtk.ProgressBar,
    ) -> None:
        prog_bar.set_visible(True)
        prog_bar.set_fraction(0.0)
        prog_bar.set_text("Connecting to GOG Cloud Storage…")
        status_lbl.set_label("Checking GOG Cloud Saves…")

        def on_prog(frac: float, msg: str) -> None:
            GLib.idle_add(self._set_dl_prog, prog_bar, frac, msg)

        def worker() -> None:
            try:
                session = open_cloud_session(
                    product_id=entry.product_id,
                    game_key=entry.key,
                    install_dir=entry.install_dir,
                    runner_kind=entry.runner_kind,
                )
                if not any(loc.local_dir for loc in session.locations):
                    GLib.idle_add(
                        self._on_cloud_done,
                        prog_bar,
                        status_lbl,
                        "Choose your local save folder above first so Nebula knows where to store saves.",
                        False,
                    )
                    return
                if mode == "sync":
                    conflicts = detect_cloud_conflicts(session)
                    if conflicts:
                        names = ", ".join(c["rel_path"] for c in conflicts[:4])
                        if len(conflicts) > 4:
                            names += f" (+{len(conflicts) - 4} more)"

                        def _prompt_conflict() -> bool:
                            prog_bar.set_visible(False)
                            dlg = Adw.AlertDialog(
                                heading="Cloud Save Conflict Detected",
                                body=f"Local and GOG Cloud copies both changed recently for: {names}. Choose which version to keep.",
                            )
                            dlg.add_response("cancel", "Cancel")
                            dlg.add_response("download", "Keep Cloud (Download)")
                            dlg.add_response("upload", "Keep Local (Upload)")
                            dlg.set_response_appearance("upload", Adw.ResponseAppearance.SUGGESTED)
                            dlg.set_default_response("download")

                            def _on_choice(_d, resp: str) -> None:
                                if resp in ("upload", "download"):
                                    self._run_cloud_sync(entry, resp, status_lbl, prog_bar)
                                else:
                                    status_lbl.set_label("Cloud sync cancelled.")

                            dlg.connect("response", _on_choice)
                            dlg.present(self.window)
                            return False

                        GLib.idle_add(_prompt_conflict)
                        return
                up, down = sync_cloud_saves(session, entry.key, mode=mode, on_progress=on_prog)
                quota_suffix = ""
                try:
                    q = fetch_cloud_quota(session)
                    used = q.get("used_bytes", 0)
                    total_q = q.get("quota_bytes", 0)
                    files_n = q.get("file_count", 0)
                    if used > 0 or files_n > 0:
                        used_mb = f"{used / (1024 * 1024):.2f} MB" if used >= 1024 * 1024 else f"{max(1, used // 1024)} KB"
                        if total_q > 0:
                            q_mb = f"{total_q / (1024 * 1024):.0f} MB"
                            quota_suffix = f" ({used_mb} / {q_mb}, {files_n} files)"
                        else:
                            quota_suffix = f" ({used_mb} used, {files_n} files)"
                except Exception:
                    pass
                if up == 0 and down == 0:
                    msg = f"Cloud saves are already up to date.{quota_suffix}"
                else:
                    msg = f"Synced: {up} uploaded, {down} downloaded.{quota_suffix}"
                GLib.idle_add(self._on_cloud_done, prog_bar, status_lbl, msg, True)
            except CloudNotSupportedError as exc:
                GLib.idle_add(self._on_cloud_done, prog_bar, status_lbl, str(exc), False)
            except Exception as exc:
                GLib.idle_add(self._on_cloud_done, prog_bar, status_lbl, f"Cloud sync failed: {exc}", False)

        threading.Thread(target=worker, daemon=True).start()

    def _on_cloud_done(
        self, prog_bar: Gtk.ProgressBar, status_lbl: Gtk.Label, msg: str, ok: bool
    ) -> bool:
        prog_bar.set_visible(False)
        status_lbl.set_label(msg)
        self.on_toast(msg)
        return False

    def _add_tag(self, entry_row: Adw.EntryRow) -> None:
        text = entry_row.get_text().strip()
        if not text:
            return
        entry_row.set_text("")
        self._add_tag_text(text)

    def _add_tag_text(self, text: str) -> None:
        if not self.entry:
            return
        self.entry.tags = add_game_tag(self.entry.key, text)
        self._rebuild()
        self.on_changed()

    def _remove_tag(self, tag: str) -> None:
        if not self.entry:
            return
        self.entry.tags = remove_game_tag(self.entry.key, tag)
        self._rebuild()
        self.on_changed()

    # ---- Companions ----

    def _build_companions_group(
        self, specs: list[CompanionSpec], entry: GameEntry
    ) -> Gtk.Widget:
        rows = [self._build_companion_row(spec, entry) for spec in specs]
        heading = "Recommended Enhancements" if len(specs) > 1 else "Recommended Enhancement"
        subtitle = (
            "Community launchers and mods for a better experience with this game."
            if len(specs) > 1
            else "Community launcher for a better experience with this game."
        )
        return group(heading, subtitle, *rows)

    def _build_companion_row(self, spec: CompanionSpec, entry: GameEntry) -> Gtk.Widget:
        installed = False if spec.is_gog_mod else is_companion_installed(spec)
        ver = get_installed_companion_version(spec) if installed else ""

        card = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=10,
            margin_top=14,
            margin_bottom=14,
            margin_start=16,
            margin_end=16,
        )

        # Header line: Title + optional badge + Update badge + GitHub link
        hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        hdr.append(Gtk.Label(label=spec.name, css_classes=["heading"], xalign=0))

        if spec.badge:
            hdr.append(
                Gtk.Label(
                    label=spec.badge,
                    css_classes=["gog-pill-badge", "gog-pill-update"],
                    valign=Gtk.Align.CENTER,
                )
            )

        update_badge = Gtk.Label(
            label="Update Available",
            css_classes=["gog-pill-badge", "gog-pill-update"],
            visible=False,
            valign=Gtk.Align.CENTER,
        )
        hdr.append(update_badge)
        hdr.append(Gtk.Box(hexpand=True))

        repo_btn = Gtk.Button(
            icon_name="external-link-symbolic",
            css_classes=["flat", "circular"],
            tooltip_text=f"View {spec.name} on {'GOG' if spec.is_gog_mod else 'GitHub'}",
            valign=Gtk.Align.CENTER,
        )
        repo_btn.connect("clicked", lambda *_, u=spec.repo_url: open_uri(self.window, u))
        hdr.append(repo_btn)
        card.append(hdr)

        # Full-width readable description
        desc_text = spec.description
        if ver:
            desc_text = f"Installed ({ver}) • {spec.description}"
        desc_lbl = Gtk.Label(
            label=desc_text,
            xalign=0,
            wrap=True,
            css_classes=["dim-label", "caption"],
        )
        card.append(desc_lbl)

        # Compact action buttons row (at most one primary suggested-action)
        btn_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8, margin_top=2)
        prog_bar = Gtk.ProgressBar(
            show_text=True,
            ellipsize=Pango.EllipsizeMode.END,
            visible=False,
            margin_top=4,
        )

        launch_btn: Gtk.Button | None = None
        update_btn: Gtk.Button | None = None
        if spec.is_gog_mod:
            dl_mod_btn = button(
                "Download & Install",
                lambda s=spec, bar=prog_bar: self._install_gog_mod(s, bar),
                icon="folder-download-symbolic",
                styles=("suggested-action",),
            )
            btn_box.append(dl_mod_btn)
            store_btn = button(
                "Get on GOG",
                lambda u=spec.repo_url: open_uri(self.window, u),
                icon="external-link-symbolic",
                styles=("flat",),
            )
            btn_box.append(store_btn)
        elif installed:
            launch_btn = button(
                "Open",
                lambda s=spec, e=entry: self._launch_companion(s, e),
                icon="media-playback-start-symbolic",
                styles=("suggested-action",),
            )
            btn_box.append(launch_btn)
            update_btn = button(
                "Check / Reinstall",
                lambda s=spec, bar=prog_bar: self._install_companion(s, bar),
                styles=("flat",),
            )
            btn_box.append(update_btn)
        else:
            inst_btn = button(
                "Install",
                lambda s=spec, bar=prog_bar: self._install_companion(s, bar),
                icon="folder-download-symbolic",
                styles=("suggested-action",),
            )
            btn_box.append(inst_btn)

        card.append(btn_box)
        if installed:
            use_cb = Gtk.CheckButton(
                label=f"Launch {spec.name} when pressing Play",
                active=get_use_companion_on_play(
                    entry.key,
                    default=spec.recommended_by_default,
                    spec_id=spec.id,
                ),
                margin_top=2,
            )
            use_cb.connect(
                "toggled",
                lambda cb, k=entry.key, s=spec: self._on_use_companion_toggled(
                    k, cb.get_active(), s
                ),
            )
            card.append(use_cb)
        card.append(prog_bar)

        row = Adw.PreferencesRow(activatable=False, child=card)

        if installed and update_btn is not None:
            gen = self._load_gen

            def check_worker() -> None:
                try:
                    outdated, inst_v, latest_tag = check_companion_update(spec)
                    if outdated:
                        GLib.idle_add(
                            self._flag_companion_update,
                            gen,
                            desc_lbl,
                            spec,
                            update_badge,
                            launch_btn,
                            update_btn,
                            inst_v,
                            latest_tag,
                        )
                except Exception:
                    pass

            threading.Thread(target=check_worker, daemon=True).start()

        return row

    def _flag_companion_update(
        self,
        gen: int,
        desc_lbl: Gtk.Label,
        spec: CompanionSpec,
        badge: Gtk.Label,
        launch_btn: Gtk.Button | None,
        update_btn: Gtk.Button,
        installed_v: str,
        latest_tag: str,
    ) -> bool:
        if gen != self._load_gen or self._account_id != active_account_id():
            return False
        badge.set_label(f"Update {latest_tag}")
        badge.set_visible(True)
        if launch_btn is not None:
            launch_btn.remove_css_class("suggested-action")
        update_btn.set_label("Update")
        update_btn.set_tooltip_text(f"Update to {latest_tag}")
        update_btn.remove_css_class("flat")
        update_btn.add_css_class("suggested-action")
        ver_note = f"{installed_v} → {latest_tag}" if installed_v else f"New release {latest_tag}"
        desc_lbl.set_label(f"Out of date ({ver_note}) • {spec.description}")
        return False

    def _launch_companion(self, spec: CompanionSpec, entry: GameEntry) -> None:
        try:
            gdir = Path(entry.install_dir) if entry.install_dir else None
            launch_companion(spec, gdir)
            mark_played(entry.key)
            self.on_changed()
            self.on_toast(f"Launching {spec.name}…")
        except Exception as exc:
            self.on_toast(f"Could not launch {spec.name}: {exc}")

    def _install_gog_mod(self, spec: CompanionSpec, prog_bar: Gtk.ProgressBar) -> None:
        prog_bar.set_visible(True)
        prog_bar.set_fraction(0.0)
        prog_bar.set_text(f"Checking GOG for {spec.name}…")

        def on_prog(done: int, total: int, fname: str) -> None:
            frac = (done / total) if total > 0 else 0.0
            label = (
                f"Downloading {fname}… ({done / 1048576:.0f} / {total / 1048576:.0f} MiB)"
                if total > 0
                else f"Downloading {fname}…"
            )
            GLib.idle_add(self._set_dl_prog, prog_bar, frac, label)

        def worker() -> None:
            try:
                tokens = ensure_valid_tokens()
                if not tokens:
                    raise RuntimeError("Sign in to GOG first to download GOG mods.")
                details = fetch_game_account_details(tokens, spec.gog_product_id)
                chosen = pick_preferred_installer(details.installers)
                if not chosen:
                    raise RuntimeError(
                        "Not in your GOG library yet. Click 'Get on GOG' to claim this free mod first."
                    )
                cfg = load_config()
                dest_dir = Path(cfg.get("library_dir") or default_offline_installers_dir())
                downloaded = download_installer(
                    tokens,
                    chosen.downlink,
                    dest_dir,
                    on_progress=on_prog,
                    cancel_event=self._cancel_dl,
                )
                GLib.idle_add(self._on_gog_mod_done, prog_bar, downloaded, spec.gog_product_id, "")
            except Exception as exc:
                GLib.idle_add(self._on_gog_mod_done, prog_bar, None, spec.gog_product_id, str(exc))

        threading.Thread(target=worker, daemon=True).start()

    def _on_gog_mod_done(
        self, prog_bar: Gtk.ProgressBar, path: Path | None, pid: int, err: str
    ) -> bool:
        prog_bar.set_visible(False)
        if err or path is None:
            self.on_toast(err or "Could not download GOG mod.")
        else:
            self.on_toast(f"Downloaded {path.name}")
            self.on_install_file(path, pid)
        return False

    def _install_companion(self, spec: CompanionSpec, prog_bar: Gtk.ProgressBar) -> None:
        prog_bar.set_visible(True)
        prog_bar.set_fraction(0.0)
        prog_bar.set_text(f"Downloading {spec.name}…")

        def on_prog(frac: float, msg: str) -> None:
            GLib.idle_add(self._set_dl_prog, prog_bar, frac, msg)

        def worker() -> None:
            try:
                tag = download_and_install_companion(spec, on_progress=on_prog)
                GLib.idle_add(self._on_companion_done, prog_bar, spec.name, tag, "")
            except Exception as exc:
                GLib.idle_add(self._on_companion_done, prog_bar, spec.name, "", str(exc))

        threading.Thread(target=worker, daemon=True).start()

    def _on_companion_done(
        self, prog_bar: Gtk.ProgressBar, name: str, tag: str, err: str
    ) -> bool:
        prog_bar.set_visible(False)
        if err:
            self.on_toast(f"Could not install {name}: {err}")
        else:
            self.on_toast(f"Installed {name} ({tag})")
            self._rebuild()
        return False

    # ---- Playback & Uninstall ----

    def _apply_cover(self, pic: Gtk.Picture, stack: Gtk.Stack, path: Path) -> bool:
        tex = texture_from_path(path)
        if tex:
            pic.set_paintable(tex)
            stack.set_visible_child_name("cover")
        return False

    def _on_use_companion_toggled(
        self, game_key: str, active: bool, spec: CompanionSpec
    ) -> None:
        set_use_companion_on_play(game_key, active, spec_id=spec.id)
        self.on_toast(
            f"Play will launch {spec.name}" if active else "Play will launch the game directly"
        )
        self._rebuild()

    def _on_play(self) -> None:
        if not self.entry:
            return
        entry = self.entry
        companion = should_launch_with_companion(
            entry.title, entry.key, entry.product_id
        )
        if companion:
            self._launch_companion(companion, entry)
            return

        do_sync = bool(entry.product_id and is_auto_cloud_sync_enabled(entry.key))
        self.on_toast(
            f"Syncing cloud saves and launching {entry.title}…"
            if do_sync
            else f"Launching {entry.title}…"
        )

        def worker() -> None:
            if do_sync:
                auto_sync_cloud_saves(
                    entry.product_id,
                    entry.key,
                    entry.install_dir,
                    runner_kind=entry.runner_kind,
                    mode="sync",
                )
            try:
                um = get_user_meta(entry.key)
                proc = launch_installed_game(
                    Path(entry.install_dir),
                    runner_kind=entry.runner_kind,
                    runner_path=entry.runner_path,
                    extra_args=um.launch_args,
                    extra_env=parse_env_vars(um.env_vars),
                )
                track_process_playtime(
                    entry.key,
                    proc,
                    product_id=entry.product_id,
                    game_title=entry.title,
                    install_dir=entry.install_dir,
                    runner_kind=entry.runner_kind,
                    on_cloud_synced=lambda up, down: (
                        GLib.idle_add(
                            self.on_toast,
                            f"Cloud saves synced for {entry.title} (↑{up} ↓{down}).",
                        )
                        if (up or down)
                        else None
                    ),
                    on_finished=lambda: GLib.idle_add(self.on_changed),
                )
                GLib.idle_add(self.on_changed)
            except Exception as exc:
                GLib.idle_add(self.on_toast, f"Could not launch: {exc}")

        threading.Thread(target=worker, daemon=True).start()

    def _on_shortcut_toggled(self, row: Adw.SwitchRow, _param) -> None:
        if not self.entry:
            return
        if row.get_active():
            create_shortcut(self.entry.key, self.entry.title, Path(self.entry.install_dir))
            self.on_toast("Shortcut created")
        else:
            remove_shortcut(self.entry.key)
            self.on_toast("Shortcut removed")

    def _on_uninstall(self) -> None:
        if not self.entry:
            return
        entry = self.entry
        dialog = Adw.AlertDialog(
            heading=f"Uninstall {entry.title}?",
            body=f"This will permanently delete {entry.install_dir}.",
        )
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("uninstall", "Uninstall")
        dialog.set_response_appearance("uninstall", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_default_response("cancel")

        def on_resp(_dlg, response: str) -> None:
            if response == "uninstall":
                try:
                    uninstall_game(entry)
                    self.on_toast(f"Uninstalled {entry.title}")
                    self.on_changed()
                except Exception as exc:
                    self.on_toast(f"Uninstall failed: {exc}")

        dialog.connect("response", on_resp)
        dialog.present(self.window)

    # ---- Remote Installers & Bonus Content (Extras) ----

    def _auto_load_downloads(self, pid: int, gen: int) -> None:
        def worker() -> None:
            try:
                tokens = ensure_valid_tokens()
                if not tokens:
                    return
                details = fetch_game_account_details(tokens, pid)
                GLib.idle_add(self._show_remote_account_details, details, gen)
            except Exception:
                pass

        threading.Thread(target=worker, daemon=True).start()

    def _quick_install_remote(self) -> None:
        if not self.entry or not self.entry.product_id:
            return
        pid = self.entry.product_id
        title = self.entry.title
        gen = self._load_gen
        btn = getattr(self, "_quick_install_btn", None)
        if btn is not None:
            btn.set_sensitive(False)
        self.on_toast(f"Finding installer for {title}…")

        def worker() -> None:
            try:
                tokens = ensure_valid_tokens()
                if not tokens:
                    GLib.idle_add(self._on_quick_install_err, "Sign in to GOG first to install games.", gen)
                    return
                details = fetch_game_account_details(tokens, pid)
                GLib.idle_add(self._on_quick_install_ready, details, gen)
            except Exception as exc:
                GLib.idle_add(self._on_quick_install_err, f"Could not fetch installer: {exc}", gen)

        threading.Thread(target=worker, daemon=True).start()

    def _on_quick_install_err(self, msg: str, gen: int) -> bool:
        if gen != self._load_gen or self._account_id != active_account_id():
            return False
        btn = getattr(self, "_quick_install_btn", None)
        if btn is not None:
            btn.set_sensitive(True)
        self.on_toast(msg)
        return False

    def _on_quick_install_ready(self, details: GameAccountDetails, gen: int) -> bool:
        if gen != self._load_gen or self._account_id != active_account_id():
            return False
        btn = getattr(self, "_quick_install_btn", None)
        if btn is not None:
            btn.set_sensitive(True)
        self._remote_installers = list(details.installers or [])
        chosen = pick_preferred_installer(details.installers)
        if not chosen:
            self.on_toast("No downloadable installer found for this game.")
            return False
        self._download_and_install(chosen, all_installers=details.installers)
        if load_config().get("auto_fetch_bonus_content", False) and details.extras:
            for ex in details.extras:
                self._download_extra(ex)
        return False

    def _fetch_remote_downloads(self) -> None:
        if not self.entry or not self.entry.product_id:
            return
        pid = self.entry.product_id
        gen = self._load_gen
        self.on_toast("Fetching installers, DLCs & bonus content from GOG…")

        def worker() -> None:
            try:
                tokens = ensure_valid_tokens()
                if not tokens:
                    GLib.idle_add(self.on_toast, "Sign in to GOG first to download files.")
                    return
                details = fetch_game_account_details(tokens, pid)
                GLib.idle_add(self._show_remote_account_details, details, gen)
            except Exception as exc:
                GLib.idle_add(self.on_toast, f"Could not fetch downloads: {exc}")

        threading.Thread(target=worker, daemon=True).start()

    def _show_remote_downloads(
        self,
        installers: list[RemoteInstaller],
        extras: list[RemoteExtra],
        gen: int,
    ) -> bool:
        return self._show_remote_account_details(
            GameAccountDetails(installers=installers, extras=extras, dlcs=[]),
            gen,
        )

    def _copy_to_clipboard(self, text: str, label: str) -> None:
        self.window.get_clipboard().set(text)
        self.on_toast(f"Copied {label} to clipboard")

    def _show_remote_account_details(
        self, details: GameAccountDetails, gen: int
    ) -> bool:
        if gen != self._load_gen or self._account_id != active_account_id():
            return False
        self._clear_box(self.remote_box)

        # Serial / CD Key (if GOG provides one for this game)
        if details.cd_key:
            copy_btn = button(
                "Copy Key",
                lambda k=details.cd_key: self._copy_to_clipboard(k, "serial key"),
                icon="edit-copy-symbolic",
            )
            self.remote_box.append(
                group("Serial Key", "", action_row("CD Key", details.cd_key, copy_btn))
            )

        # Offline Installers (+ update indicator if installed version differs)
        self._remote_installers = list(details.installers or [])
        if details.installers:
            ordered = sorted(
                details.installers, key=lambda i: (0 if i.os_name == "linux" else 1, i.name)
            )
            installed_ver = self.entry.version if (self.entry and self.entry.installed) else ""
            rows = []
            for inst in ordered:
                siblings = find_installer_parts(ordered, inst)
                subtitle = f"{inst.os_name.title()} • {inst.language} • {inst.size_text}"
                if inst.version:
                    subtitle = f"v{inst.version} • {subtitle}"
                    if installed_ver and inst.version != installed_ver and inst.os_name == "linux":
                        subtitle = f"Update available (installed v{installed_ver}) • {subtitle}"
                is_secondary_part = (
                    inst.os_name == "windows"
                    and len(siblings) > 1
                    and "part 1 of" not in (inst.name or "").lower()
                    and "(1/" not in (inst.name or "").lower()
                    and ("part " in (inst.name or "").lower() or ".bin" in (inst.name or "").lower())
                )
                if is_secondary_part:
                    continue
                btn_label = (
                    f"Download & Install ({len(siblings)} Parts)"
                    if inst.os_name == "windows" and len(siblings) > 1
                    else "Download & Install"
                )
                dl_btn = button(
                    btn_label,
                    lambda item=inst: self._download_and_install(item),
                    icon="folder-download-symbolic",
                    styles=("suggested-action",),
                )
                rows.append(action_row(inst.name or "Offline Installer", subtitle, dl_btn))
            self.remote_box.append(group("Download from GOG", "", *rows))

        # Owned DLCs
        if details.dlcs:
            dlc_rows = []
            for dlc in details.dlcs:
                preferred = next(
                    (i for i in dlc.installers if i.os_name == "linux"),
                    dlc.installers[0],
                )
                sub = f"{preferred.os_name.title()} • {preferred.size_text}"
                if preferred.version:
                    sub = f"v{preferred.version} • {sub}"
                dl_btn = button(
                    "Download",
                    lambda item=preferred: self._download_and_install(item),
                    icon="folder-download-symbolic",
                )
                dlc_rows.append(action_row(dlc.title, sub, dl_btn))
            self.remote_box.append(group("Owned DLCs", "", *dlc_rows))

        # Bonus Content & Extras
        if details.extras:
            extra_rows = []
            for ex in details.extras:
                sub = " • ".join(p for p in (ex.extra_type, ex.size_text) if p)
                dl_btn = button(
                    "Download",
                    lambda item=ex: self._download_extra(item),
                    icon="folder-download-symbolic",
                )
                extra_rows.append(action_row(ex.name, sub, dl_btn))
            self.remote_box.append(
                group(
                    "Bonus Content & Extras",
                    "Wallpapers, soundtracks, manuals, artworks, and other owned extras.",
                    *extra_rows,
                )
            )

        # Version Changelog
        clean_log = _strip_html(details.changelog)
        if clean_log:
            log_lbl = Gtk.Label(
                label=clean_log[:3000],
                wrap=True,
                xalign=0,
                margin_top=10,
                margin_bottom=10,
                margin_start=14,
                margin_end=14,
                css_classes=["caption"],
            )
            exp = Adw.ExpanderRow(title="Version Changelog", subtitle="Official release notes from GOG")
            exp.add_row(Adw.PreferencesRow(activatable=False, child=log_lbl))
            self.remote_box.append(group("Release Notes", "", exp))
        return False

    def _on_download_manager_event(self, task: DownloadTask) -> None:
        if self.entry and task.product_id and task.product_id == self.entry.product_id:
            GLib.idle_add(self._render_hero_download, task)

    def _render_hero_download(self, task: DownloadTask) -> bool:
        if not self.entry or task.product_id != self.entry.product_id:
            return False
        if not task.is_active:
            self._clear_box(self.hero_dl_box)
            self.hero_dl_box.set_visible(False)
            return False

        self._clear_box(self.hero_dl_box)
        dm = get_download_manager()
        card = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=8,
            margin_top=10,
            margin_bottom=10,
            margin_start=14,
            margin_end=14,
        )
        top_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        title_lbl = Gtk.Label(
            label=task.title,
            xalign=0,
            hexpand=True,
            ellipsize=Pango.EllipsizeMode.END,
            css_classes=["heading"],
        )
        pause_btn = button(
            "Resume" if task.status == "paused" else "Pause",
            lambda tid=task.id, paused=(task.status == "paused"): (
                dm.resume(tid) if paused else dm.pause(tid)
            ),
            icon="media-playback-start-symbolic" if task.status == "paused" else "media-playback-pause-symbolic",
            styles=("flat",),
        )
        cancel_btn = button(
            "Cancel",
            lambda tid=task.id: dm.cancel(tid),
            icon="process-stop-symbolic",
            styles=("flat", "destructive-action"),
        )
        top_row.append(title_lbl)
        top_row.append(pause_btn)
        top_row.append(cancel_btn)

        bar = Gtk.ProgressBar(
            fraction=task.progress,
            show_text=True,
            text=task.status_summary(),
            ellipsize=Pango.EllipsizeMode.END,
        )
        card.append(top_row)
        card.append(bar)
        row = Adw.PreferencesRow(activatable=False, child=card)
        self.hero_dl_box.append(group("", "", row))
        self.hero_dl_box.set_visible(True)
        return False

    def _download_and_install(
        self,
        inst: RemoteInstaller,
        all_installers: list[RemoteInstaller] | None = None,
    ) -> None:
        if not self.entry:
            return
        pid = self.entry.product_id
        game_title = self.entry.title
        cfg = load_config()
        dest_dir = Path(cfg.get("library_dir") or default_offline_installers_dir())

        all_insts = all_installers if all_installers is not None else (getattr(self, "_remote_installers", None) or [inst])
        parts_to_fetch = find_installer_parts(all_insts, inst)

        dm = get_download_manager()
        if len(parts_to_fetch) == 1:
            self.on_toast(f"Downloading {inst.name}…")

            def _done(path: Path) -> None:
                GLib.idle_add(self._on_dl_done_path, path, pid, game_title)

            task = dm.enqueue(
                title=inst.name or game_title,
                url=inst.downlink,
                dest_dir=dest_dir,
                product_id=pid,
                kind="installer",
                on_complete=_done,
            )
            self._render_hero_download(task)
            return

        # Multi-part Windows installer: download all parts into dest_dir, then open InstallWizard on the .exe
        self.on_toast(f"Downloading {game_title} ({len(parts_to_fetch)} installer parts)…")
        lock = threading.Lock()
        remaining = [len(parts_to_fetch)]
        downloaded_paths: list[Path] = []

        def _part_done(path: Path) -> None:
            with lock:
                downloaded_paths.append(path)
                remaining[0] -= 1
                left = remaining[0]
            if left == 0:
                exe_path = next((p for p in downloaded_paths if p.suffix.lower() == ".exe"), downloaded_paths[0])
                GLib.idle_add(self._on_dl_done_path, exe_path, pid, game_title)
            else:
                GLib.idle_add(self.on_toast, f"Downloaded {path.name} ({left} part(s) remaining)…")

        first_task = None
        for part in parts_to_fetch:
            t = dm.enqueue(
                title=part.name or game_title,
                url=part.downlink,
                dest_dir=dest_dir,
                product_id=pid,
                kind="installer",
                on_complete=_part_done,
            )
            if first_task is None:
                first_task = t
        if first_task:
            self._render_hero_download(first_task)

    def _download_extra(self, extra: RemoteExtra) -> None:
        if not self.entry:
            return
        pid = self.entry.product_id
        safe_title = re.sub(r'[<>:"/\\|?*]+', "", self.entry.title).strip(" .") or "Game"
        dest_dir = nebula_downloads_dir() / "Extras" / safe_title
        self.on_toast(f"Downloading {extra.name}…")

        def _done(path: Path) -> None:
            GLib.idle_add(self._on_extra_done_path, path)

        task = get_download_manager().enqueue(
            title=extra.name,
            url=extra.downlink,
            dest_dir=dest_dir,
            product_id=pid,
            kind="extra",
            on_complete=_done,
        )
        self._render_hero_download(task)

    def _on_dl_done_path(self, path: Path, pid: int, game_title: str = "") -> bool:
        self.on_toast(f"Downloaded {path.name}")
        if path.suffix.lower() == ".bin":
            return False
        try:
            self.on_install_file(path, pid, game_title)
        except TypeError:
            self.on_install_file(path, pid)
        return False

    def _on_extra_done_path(self, path: Path) -> bool:
        self.on_toast(f"Saved bonus content to {path.parent}")
        open_folder(self.window, path.parent)
        return False
