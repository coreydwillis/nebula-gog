"""Main resizable libadwaita window with GOG onboarding, library grid, and drag-and-drop."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import threading
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, GObject, Gtk, Pango  # noqa: E402

from .. import APP_NAME, VERSION  # noqa: E402
from ..core.bulk_backup import BackupCandidate, compute_backup_space, scan_account_backup_items  # noqa: E402
from ..core.comet import ensure_comet_ready_async  # noqa: E402
from ..core.companions import launch_companion, should_launch_with_companion  # noqa: E402
from ..core.config import (  # noqa: E402
    ALL_DETAILS_COLUMNS,
    DEFAULT_DETAILS_COLUMNS,
    default_downloads_dir,
    default_offline_installers_dir,
    load_config,
    save_config,
)
from ..core.downloads import DownloadTask, get_download_manager  # noqa: E402
from ..core.galaxy_social import (  # noqa: E402
    ChatMessage,
    FriendInfo,
    FriendInvitation,
    fetch_chat_messages,
    fetch_cloud_playtime,
    fetch_friend_invitations,
    fetch_friends_with_presence,
    remove_friend,
    respond_friend_invitation,
    search_gog_users,
    send_chat_message,
    send_friend_invitation,
    set_user_status,
)
from ..core.notifications import PresenceNotifier, send_desktop_notification  # noqa: E402
from ..core.gog_auth import (  # noqa: E402
    RemoteGame,
    clear_tokens,
    ensure_valid_tokens,
    fetch_owned_games,
    list_accounts,
    load_tokens,
    switch_account,
)
from ..core.library import (  # noqa: E402
    GameEntry,
    build_library,
    cached_cover_path,
    clear_cached_remote_games,
    fetch_cached_cover,
    load_cached_remote_games,
    save_cached_remote_games,
)
from ..core.playtime import format_playtime, mark_played, merge_cloud_playtime, track_process_playtime  # noqa: E402
from ..core.runner import launch_installed_game  # noqa: E402
from ..core.selfupdate import (  # noqa: E402
    ReleaseUpdate,
    apply_self_update,
    can_self_install,
    check_for_update,
)
from ..core.tags import (  # noqa: E402
    SavedView,
    add_saved_view,
    all_known_tags,
    delete_saved_view,
    load_saved_views,
    make_view_id,
)
from ..core.user_data import format_stars, get_user_meta, parse_env_vars  # noqa: E402
from .game_detail import GameDetailView  # noqa: E402
from .install_wizard import InstallWizard  # noqa: E402
from .login_dialog import LoginDialog  # noqa: E402
from .preferences_dialog import PreferencesDialog  # noqa: E402
from .widgets import action_row, button, esc, group, open_uri, texture_from_path  # noqa: E402

from ..core.detail_layout import LIBRARY_NAVIGATION

_FILTER_ICONS = {
    "all": "view-grid-symbolic", "recent": "document-open-recent-symbolic",
    "installed": "emblem-ok-symbolic", "linux": "computer-symbolic",
    "mac": "computer-symbolic", "windows": "application-x-executable-symbolic",
    "hidden": "view-conceal-symbolic",
}
FILTERS = tuple((item["id"], item["label"], _FILTER_ICONS.get(item["id"], "view-grid-symbolic"))
                for item in LIBRARY_NAVIGATION)


class _GameRow(GObject.Object):
    """GObject wrapper around GameEntry for Gtk.ColumnView / Gio.ListStore."""

    def __init__(self, entry: GameEntry):
        super().__init__()
        self.entry = entry

    @property
    def genre_text(self) -> str:
        return self.entry.category or "-"

    @property
    def platform_text(self) -> str:
        parts = []
        if self.entry.works_on_linux:
            parts.append("Linux")
        if self.entry.works_on_windows:
            parts.append("Windows")
        return ", ".join(parts) if parts else "-"

    @property
    def status_text(self) -> str:
        if self.entry.installed:
            return "Installed"
        if self.entry.local_installers:
            return "Local Installer"
        return "GOG Library"

    @property
    def version_text(self) -> str:
        return self.entry.version or "-"

    @property
    def tags_text(self) -> str:
        return ", ".join(self.entry.tags) if self.entry.tags else "-"

    @property
    def rating_text(self) -> str:
        return format_stars(self.entry.rating)

    @property
    def playtime_text(self) -> str:
        return format_playtime(self.entry.playtime_seconds) if self.entry.playtime_seconds else "-"

    @property
    def location_text(self) -> str:
        if self.entry.installed and self.entry.install_dir:
            return self.entry.install_dir
        if self.entry.local_installers:
            n = len(self.entry.local_installers)
            return f"{n} local {'file' if n == 1 else 'files'}"
        return "GOG Account"


class LauncherWindow(Adw.ApplicationWindow):
    def __init__(self, app: Adw.Application, initial_installer: Path | None = None):
        super().__init__(application=app, title=APP_NAME)
        self.set_default_size(1040, 720)
        self.set_size_request(360, 480)

        self.cfg = load_config()
        has_tokens = load_tokens() is not None
        self.remote_games: list[RemoteGame] = load_cached_remote_games() if has_tokens else []
        self.all_games: list[GameEntry] = []
        self.active_filter = "all"
        self.selected_tags: set[str] = set()
        self.active_saved_view_name = ""
        self.search_text = ""
        self._search_timer_id = 0
        self._size_save_timer_id = 0
        self._grid_card_refs: list[tuple[Gtk.Box, Gtk.Widget, Gtk.Label]] = []
        self._mosaic_tile_refs: list[tuple[Gtk.Box, Gtk.Widget, Gtk.Label]] = []
        self._details_columns: dict[str, Gtk.ColumnViewColumn] = {}
        self._syncing = False
        self._menu_buttons: list[Gtk.MenuButton] = []
        self._texture_cache: dict[str, Gdk.Texture] = {}
        self._cover_pool = ThreadPoolExecutor(max_workers=6, thread_name_prefix="nebula-art")
        self._cover_waiters: dict[str, list[tuple[Gtk.Picture, Gtk.Stack]]] = {}
        self._pending_update: ReleaseUpdate | None = None

        self._register_actions()

        self.toast_overlay = Adw.ToastOverlay()
        self.root_stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)
        self.toast_overlay.set_child(self.root_stack)
        self.set_content(self.toast_overlay)

        self.root_stack.add_named(self._build_welcome(), "welcome")
        self.root_stack.add_named(self._build_main(), "main")

        # Responsive breakpoint: collapse sidebar smoothly on narrow windows
        bp = Adw.Breakpoint.new(Adw.BreakpointCondition.parse("max-width: 680sp"))
        bp.add_setter(self.split_view, "collapsed", True)
        self.add_breakpoint(bp)

        # Drag-and-drop .sh / .exe installers directly onto the window
        self._setup_drop_target()

        # Decide initial view: prompt to sign in on first run unless already signed in
        show_welcome = (
            not initial_installer
            and not has_tokens
            and not self.cfg.get("onboarding_completed")
        )
        self.root_stack.set_visible_child_name("welcome" if show_welcome else "main")

        self.reload_library()
        if has_tokens:
            self.sync_gog_library(silent=True)
            ensure_comet_ready_async()
            self._refresh_sidebar_friends()
        GLib.timeout_add_seconds(120, self._periodic_friends_refresh)

        if initial_installer:
            GLib.idle_add(self.open_install_wizard, initial_installer, 0)
        elif self.cfg.get("check_updates_on_start", True):
            self.check_app_updates(manual=False)

    # ---- actions & menu ----

    def _register_actions(self) -> None:
        actions = {
            "install-file": lambda *_: self.pick_installer_file(),
            "sign-in": lambda *_: self.open_login_dialog(),
            "sign-out": lambda *_: self.sign_out(),
            "sync": lambda *_: self.sync_gog_library(silent=False),
            "friends": lambda *_: self.open_friends_dialog(),
            "bulk-backup": lambda *_: self.open_bulk_backup_dialog(),
            "preferences": lambda *_: self.open_preferences(),
            "check-updates": lambda *_: self.check_app_updates(manual=True),
            "about": lambda *_: self.open_about(),
        }
        for name, cb in actions.items():
            act = Gio.SimpleAction.new(name, None)
            act.connect("activate", cb)
            self.add_action(act)

        sw_act = Gio.SimpleAction.new("switch-account", GLib.VariantType.new("s"))
        sw_act.connect("activate", lambda _a, param: self.switch_gog_account(param.get_string()))
        self.add_action(sw_act)

        key_ctrl = Gtk.EventControllerKey()
        key_ctrl.connect("key-pressed", self._on_window_key_pressed)
        self.add_controller(key_ctrl)

    def _on_window_key_pressed(self, _ctrl, keyval: int, _keycode: int, state: Gdk.ModifierType) -> bool:
        ctrl = bool(state & Gdk.ModifierType.CONTROL_MASK)
        if ctrl and keyval in (Gdk.KEY_f, Gdk.KEY_F):
            if hasattr(self, "nav_view") and self.nav_view.get_visible_page() != self.library_nav_page:
                self.nav_view.pop_to_page(self.library_nav_page)
            if hasattr(self, "search_bar"):
                self.search_bar.set_search_mode(True)
                self.search_entry.grab_focus()
                return True
        elif ctrl and keyval in (Gdk.KEY_r, Gdk.KEY_R):
            self.sync_gog_library(silent=False)
            return True
        elif keyval == Gdk.KEY_F5:
            self.sync_gog_library(silent=False)
            return True
        elif ctrl and keyval == Gdk.KEY_comma:
            self.open_preferences()
            return True
        elif keyval == Gdk.KEY_Escape:
            if hasattr(self, "nav_view") and self.nav_view.get_visible_page() != self.library_nav_page:
                self.nav_view.pop_to_page(self.library_nav_page)
                return True
            if hasattr(self, "search_bar") and self.search_bar.get_search_mode():
                self.search_bar.set_search_mode(False)
                return True
        return False

    def _build_main_menu_model(self) -> Gio.Menu:
        tokens = load_tokens()
        accounts = list_accounts()
        menu = Gio.Menu()
        s1 = Gio.Menu()
        s1.append("Install Local File…", "win.install-file")
        if tokens:
            label = f"Sign Out ({tokens.username})" if tokens.username else "Sign Out of GOG"
            s1.append(label, "win.sign-out")
            s1.append("Add Another GOG Account…", "win.sign-in")
            if len(accounts) > 1:
                sub = Gio.Menu()
                for acc in accounts:
                    title = f"✓ {acc.username}" if acc.active else acc.username
                    item = Gio.MenuItem.new(title, None)
                    item.set_action_and_target_value("win.switch-account", GLib.Variant.new_string(acc.user_id))
                    sub.append_item(item)
                s1.append_submenu("Switch Account", sub)
            s1.append("GOG Friends…", "win.friends")
            s1.append("Bulk Offline Backup…", "win.bulk-backup")
            s1.append("Sync GOG Library", "win.sync")
        else:
            s1.append("Sign In to GOG…", "win.sign-in")
        menu.append_section(None, s1)

        s2 = Gio.Menu()
        s2.append("Preferences", "win.preferences")
        s2.append("Check for Updates", "win.check-updates")
        s2.append(f"About {APP_NAME}", "win.about")
        menu.append_section(None, s2)
        return menu

    def _refresh_menu(self) -> None:
        model = self._build_main_menu_model()
        for btn in self._menu_buttons:
            btn.set_menu_model(model)

    def _build_menu_button(self) -> Gtk.MenuButton:
        btn = Gtk.MenuButton(
            icon_name="open-menu-symbolic",
            menu_model=self._build_main_menu_model(),
            tooltip_text="Main Menu",
        )
        self._menu_buttons.append(btn)
        return btn

    # ---- drag and drop ----

    def _setup_drop_target(self) -> None:
        drop = Gtk.DropTarget.new(Gio.File, Gdk.DragAction.COPY)
        drop.connect("enter", lambda *_: self._set_drop_highlight(True))
        drop.connect("leave", lambda *_: self._set_drop_highlight(False))
        drop.connect("drop", self._on_file_dropped)
        self.toast_overlay.add_controller(drop)

    def _set_drop_highlight(self, active: bool) -> Gdk.DragAction:
        if active:
            self.toast_overlay.add_css_class("gog-drop-active")
        else:
            self.toast_overlay.remove_css_class("gog-drop-active")
        return Gdk.DragAction.COPY

    def _on_file_dropped(self, _target, value, _x, _y) -> bool:
        self._set_drop_highlight(False)
        if not isinstance(value, Gio.File) or not value.get_path():
            return False
        path = Path(value.get_path())
        if path.suffix.lower() not in (".sh", ".exe"):
            self.show_toast("Drop a GOG .sh or .exe installer file.")
            return False
        self._enter_main()
        self.open_install_wizard(path)
        return True

    # ---- welcome / onboarding ----

    def _build_welcome(self) -> Gtk.Widget:
        toolbar = Adw.ToolbarView()
        header = Adw.HeaderBar(show_title=False)
        header.pack_end(self._build_menu_button())
        toolbar.add_top_bar(header)

        page = Adw.StatusPage(
            icon_name="applications-games-symbolic",
            title=f"Welcome to {APP_NAME}",
            description=(
                "Sign in to your GOG account to browse and download your library, "
                "or install any local GOG .sh or .exe installer right away - no terminal required."
            ),
        )

        btn_box = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=10,
            halign=Gtk.Align.CENTER,
        )
        btn_box.append(
            button(
                "Sign In to GOG",
                self.open_login_dialog,
                icon="avatar-default-symbolic",
                styles=("suggested-action", "pill"),
            )
        )
        btn_box.append(
            button(
                "Install Local .sh / .exe File…",
                self.pick_installer_file,
                icon="document-open-symbolic",
                styles=("pill",),
            )
        )
        btn_box.append(
            button(
                "Continue to Library",
                self._enter_main,
                styles=("flat",),
            )
        )
        page.set_child(btn_box)
        toolbar.set_content(page)
        return toolbar

    def _enter_main(self) -> None:
        if not self.cfg.get("onboarding_completed"):
            self.cfg["onboarding_completed"] = True
            save_config(self.cfg)
        self.root_stack.set_visible_child_name("main")

    # ---- main view ----

    def _build_main(self) -> Gtk.Widget:
        self.split_view = Adw.NavigationSplitView(
            min_sidebar_width=210,
            max_sidebar_width=260,
        )

        # Sidebar
        self.nav_list = Gtk.ListBox(
            css_classes=["navigation-sidebar"],
            activate_on_single_click=True,
        )
        self.nav_rows: dict[str, Gtk.ListBoxRow] = {}
        for key, label, icon_name in FILTERS:
            row_box = Gtk.Box(spacing=12, margin_top=6, margin_bottom=6, margin_start=6, margin_end=6)
            row_box.append(Gtk.Image.new_from_icon_name(icon_name))
            row_box.append(Gtk.Label(label=label, xalign=0, hexpand=True))
            row = Gtk.ListBoxRow(child=row_box)
            row._filter_key = key  # type: ignore[attr-defined]
            self.nav_rows[key] = row
            self.nav_list.append(row)
        self.nav_list.connect("row-selected", self._on_nav_selected)
        self.nav_list.connect("row-activated", self._on_nav_selected)

        # Saved custom views section in sidebar
        side_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        side_box.append(self.nav_list)

        self.saved_views_heading = Gtk.Label(
            label="Saved Views",
            xalign=0,
            css_classes=["caption-heading", "dim-label"],
            margin_start=16,
            margin_top=8,
            visible=False,
        )
        side_box.append(self.saved_views_heading)

        self.saved_views_list = Gtk.ListBox(
            css_classes=["navigation-sidebar"],
            selection_mode=Gtk.SelectionMode.NONE,
        )
        side_box.append(self.saved_views_list)

        side_toolbar = Adw.ToolbarView()
        side_header = Adw.HeaderBar(title_widget=Adw.WindowTitle(title=APP_NAME))
        side_header.pack_end(self._build_menu_button())
        side_toolbar.add_top_bar(side_header)
        side_toolbar.set_content(
            Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, child=side_box)
        )

        # Bottom-left bar: pop-up Friends drawer + Quick Install button
        bottom_bar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.friends_sidebar_box = self._build_friends_sidebar_section()
        bottom_bar.append(self.friends_sidebar_box)

        install_side_btn = button(
            "Install File…",
            self.pick_installer_file,
            icon="list-add-symbolic",
            styles=("suggested-action",),
        )
        install_side_btn.set_margin_top(2)
        install_side_btn.set_margin_bottom(12)
        install_side_btn.set_margin_start(12)
        install_side_btn.set_margin_end(12)
        bottom_bar.append(install_side_btn)
        side_toolbar.add_bottom_bar(bottom_bar)

        self.split_view.set_sidebar(Adw.NavigationPage(child=side_toolbar, title=APP_NAME))

        # Content: NavigationView (Library -> Game Detail)
        self.nav_view = Adw.NavigationView()

        # Library page
        lib_toolbar = Adw.ToolbarView()
        self.content_title = Adw.WindowTitle(title="All Games")
        content_header = Adw.HeaderBar(title_widget=self.content_title)

        self.search_toggle = Gtk.ToggleButton(
            icon_name="system-search-symbolic",
            tooltip_text="Search Library",
        )
        content_header.pack_start(self.search_toggle)

        # Compact view-mode switcher (Grid / Mosaic / List / Details)
        self.view_buttons: dict[str, Gtk.ToggleButton] = {}
        view_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, css_classes=["linked"])
        from ..core.detail_layout import LIBRARY_VIEWS, valid_library_view
        icons = {"grid": "view-grid-symbolic", "mosaic": "insert-image-symbolic",
                 "list": "view-list-symbolic", "details": "format-justify-left-symbolic"}
        view_specs = ((v["id"], icons.get(v["id"], "view-more-symbolic"), v["description"])
                      for v in LIBRARY_VIEWS)
        first_btn: Gtk.ToggleButton | None = None
        saved_mode = valid_library_view(self.cfg.get("view_mode", "grid"))
        for mode, icon_name, tip in view_specs:
            tb = Gtk.ToggleButton(icon_name=icon_name, tooltip_text=tip)
            if first_btn is None:
                first_btn = tb
            else:
                tb.set_group(first_btn)
            if mode == saved_mode:
                tb.set_active(True)
            tb.connect("toggled", self._on_view_mode_toggled, mode)
            self.view_buttons[mode] = tb
            view_box.append(tb)
        content_header.pack_start(view_box)

        # Display & sort options popover
        self.view_opts_popover = self._build_view_options_popover()
        self.view_opts_popover.connect("show", lambda *_: self._refresh_view_options_popover())
        view_opts_btn = Gtk.MenuButton(
            icon_name="view-more-symbolic",
            tooltip_text="Display, Tags & Saved Views",
            popover=self.view_opts_popover,
        )
        content_header.pack_end(view_opts_btn)

        self.sync_btn = Gtk.Button(
            icon_name="emblem-synchronizing-symbolic",
            tooltip_text="Sync GOG Library",
        )
        self.sync_btn.connect("clicked", lambda *_: self.sync_gog_library(silent=False))
        content_header.pack_end(self.sync_btn)

        self.downloads_btn = Gtk.Button(
            icon_name="folder-download-symbolic",
            tooltip_text="Downloads Manager",
        )
        self.downloads_btn.connect("clicked", lambda *_: self.open_downloads_dialog())
        content_header.pack_end(self.downloads_btn)
        get_download_manager().add_listener(lambda _t: GLib.idle_add(self._update_downloads_badge))
        lib_toolbar.add_top_bar(content_header)

        self.search_entry = Gtk.SearchEntry(placeholder_text="Search games…")
        self.search_entry.connect("search-changed", self._on_search_changed)
        self.search_bar = Gtk.SearchBar(child=self.search_entry, key_capture_widget=self)
        self.search_toggle.bind_property(
            "active",
            self.search_bar,
            "search-mode-enabled",
            GObject.BindingFlags.BIDIRECTIONAL,
        )
        lib_toolbar.add_top_bar(self.search_bar)

        self.update_banner = Adw.Banner(
            title="A new version of Nebula is available",
            button_label="Update",
            revealed=False,
        )
        self.update_banner.connect("button-clicked", lambda *_: self._open_update_dialog())
        lib_toolbar.add_top_bar(self.update_banner)

        self._sub_toolbar = self._build_sub_toolbar()
        lib_toolbar.add_top_bar(self._sub_toolbar)

        self.lib_stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)

        # Empty library state (dynamically updated based on active filter & auth state)
        self.empty_status = Adw.StatusPage(
            icon_name="applications-games-symbolic",
            title="No Games Yet",
            description="Drop a GOG .sh or .exe installer here, or sign in to your GOG account.",
        )
        empty_btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10, halign=Gtk.Align.CENTER)
        self.empty_sign_in_btn = button(
            "Sign In to GOG",
            self.open_login_dialog,
            icon="avatar-default-symbolic",
            styles=("suggested-action", "pill"),
        )
        self.empty_sync_btn = button(
            "Sync GOG Library",
            self.sync_gog_library,
            icon="emblem-synchronizing-symbolic",
            styles=("suggested-action", "pill"),
        )
        self.empty_sync_btn.set_visible(False)
        self.empty_install_btn = button(
            "Install File…",
            self.pick_installer_file,
            icon="document-open-symbolic",
            styles=("pill",),
        )
        empty_btns.append(self.empty_sign_in_btn)
        empty_btns.append(self.empty_sync_btn)
        empty_btns.append(self.empty_install_btn)
        self.empty_status.set_child(empty_btns)
        self.lib_stack.add_named(self.empty_status, "empty")

        # Responsive FlowBox grid
        self.flow_box = Gtk.FlowBox(
            valign=Gtk.Align.START,
            halign=Gtk.Align.FILL,
            selection_mode=Gtk.SelectionMode.NONE,
            column_spacing=12,
            row_spacing=12,
            homogeneous=True,
            min_children_per_line=1,
            max_children_per_line=12,
            margin_top=16,
            margin_bottom=16,
            margin_start=16,
            margin_end=16,
            css_classes=["gog-flow"],
        )
        grid_scroll = Gtk.ScrolledWindow(
            hscrollbar_policy=Gtk.PolicyType.NEVER,
            child=self.flow_box,
        )
        self.lib_stack.add_named(grid_scroll, "grid")

        # Full-bleed Art Mosaic view
        self.mosaic_flow_box = Gtk.FlowBox(
            valign=Gtk.Align.START,
            halign=Gtk.Align.FILL,
            selection_mode=Gtk.SelectionMode.NONE,
            column_spacing=6,
            row_spacing=6,
            homogeneous=True,
            min_children_per_line=1,
            max_children_per_line=16,
            margin_top=10,
            margin_bottom=10,
            margin_start=10,
            margin_end=10,
            css_classes=["gog-flow"],
        )
        mosaic_scroll = Gtk.ScrolledWindow(
            hscrollbar_policy=Gtk.PolicyType.NEVER,
            child=self.mosaic_flow_box,
        )
        self.lib_stack.add_named(mosaic_scroll, "mosaic")

        # Compact List view
        self.list_box = Gtk.ListBox(
            selection_mode=Gtk.SelectionMode.NONE,
            css_classes=["boxed-list"],
        )
        list_clamp = Adw.Clamp(
            maximum_size=820,
            margin_top=16,
            margin_bottom=16,
            margin_start=16,
            margin_end=16,
            child=self.list_box,
        )
        self.lib_stack.add_named(
            Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, child=list_clamp),
            "list",
        )

        # Details view: true sortable Gtk.ColumnView table with clickable column headers
        self.details_store = Gio.ListStore.new(_GameRow)
        self.details_column_view = self._build_details_column_view()
        self.lib_stack.add_named(
            Gtk.ScrolledWindow(child=self.details_column_view),
            "details",
        )

        lib_toolbar.set_content(self.lib_stack)
        self.library_nav_page = Adw.NavigationPage(child=lib_toolbar, title="Library", tag="library")
        self.nav_view.add(self.library_nav_page)

        # Detail page
        detail_toolbar = Adw.ToolbarView()
        self.detail_title = Adw.WindowTitle(title="Game")
        self._detail_header = Adw.HeaderBar(title_widget=self.detail_title)
        detail_toolbar.add_top_bar(self._detail_header)
        self.detail_view = GameDetailView(
            window=self,
            on_install_file=self.open_install_wizard,
            on_changed=self._on_game_changed,
            on_toast=self.show_toast,
        )
        detail_toolbar.set_content(self.detail_view)
        self.detail_nav_page = Adw.NavigationPage(child=detail_toolbar, title="Details", tag="detail")

        self.nav_view.set_hexpand(True)
        self._active_chat_friend: FriendInfo | None = None
        self._chat_poll_id: int = 0
        self._content_header = content_header
        self._chat_panel = self._build_docked_chat_panel()

        self._content_paned = Gtk.Paned(
            orientation=Gtk.Orientation.HORIZONTAL,
            wide_handle=True,
            start_child=self.nav_view,
            end_child=self._chat_panel,
            resize_start_child=True,
            shrink_start_child=False,
            resize_end_child=False,
            shrink_end_child=False,
        )
        self.split_view.set_content(Adw.NavigationPage(child=self._content_paned, title="Library"))
        self.nav_list.select_row(self.nav_rows["all"])
        return self.split_view

    # ---- display options & library rendering ----

    def _build_view_options_popover(self) -> Gtk.Popover:
        pop = Gtk.Popover()
        box = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=12,
            css_classes=["gog-view-popover"],
        )
        box.set_size_request(240, -1)

        # Sort By
        sort_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        sort_box.append(Gtk.Label(label="Sort By", xalign=0, css_classes=["caption-heading", "dim-label"]))
        sort_keys = ("installed", "title_asc", "title_desc", "linux_first", "rating", "recent")
        sort_labels = [
            "Installed First",
            "Title (A–Z)",
            "Title (Z–A)",
            "Linux Native First",
            "My Rating",
            "Recently Played",
        ]
        sort_dd = Gtk.DropDown.new_from_strings(sort_labels)
        cur_sort = self.cfg.get("sort_by", "installed")
        sort_dd.set_selected(sort_keys.index(cur_sort) if cur_sort in sort_keys else 0)
        sort_dd.connect(
            "notify::selected",
            lambda dd, *_: self._set_display_opt("sort_by", sort_keys[dd.get_selected()]),
        )
        sort_box.append(sort_dd)
        box.append(sort_box)

        self._opt_art_sep = Gtk.Separator()
        box.append(self._opt_art_sep)

        # Show Cover Art toggle (Grid & List views)
        self._opt_art_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._opt_art_row.append(Gtk.Label(label="Show Cover Art", xalign=0, hexpand=True))
        art_sw = Gtk.Switch(active=bool(self.cfg.get("show_cover_art", True)), valign=Gtk.Align.CENTER)
        art_sw.connect("notify::active", lambda sw, *_: self._set_display_opt("show_cover_art", sw.get_active()))
        self._opt_art_row.append(art_sw)
        box.append(self._opt_art_row)

        # Show Platform / Status Badges toggle (Grid & Mosaic views)
        self._opt_badge_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._opt_badge_row.append(Gtk.Label(label="Show Badges", xalign=0, hexpand=True))
        badge_sw = Gtk.Switch(active=bool(self.cfg.get("show_badges", True)), valign=Gtk.Align.CENTER)
        badge_sw.connect("notify::active", lambda sw, *_: self._set_display_opt("show_badges", sw.get_active()))
        self._opt_badge_row.append(badge_sw)
        box.append(self._opt_badge_row)

        self._opt_cols_sep = Gtk.Separator()
        box.append(self._opt_cols_sep)

        # Details View Columns toggle grid (Details view only)
        self._opt_cols_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self._opt_cols_box.append(Gtk.Label(label="Details Columns", xalign=0, css_classes=["caption-heading", "dim-label"]))
        cols_grid = Gtk.Grid(column_spacing=12, row_spacing=4, column_homogeneous=True)
        enabled_cols = self._get_details_columns()
        for idx, (col_key, col_label) in enumerate(ALL_DETAILS_COLUMNS):
            chk = Gtk.CheckButton(label=col_label, active=(col_key in enabled_cols))
            chk.connect("toggled", lambda btn, k=col_key: self._toggle_details_column(k, btn.get_active()))
            cols_grid.attach(chk, idx % 2, idx // 2, 1, 1)
        self._opt_cols_box.append(cols_grid)
        box.append(self._opt_cols_box)

        box.append(Gtk.Separator())

        # Tag filter section
        tag_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        tag_hdr.append(Gtk.Label(label="Filter by Tags", xalign=0, hexpand=True, css_classes=["caption-heading", "dim-label"]))
        clear_tags_btn = button("Clear", self._clear_tag_filters, styles=("flat",))
        tag_hdr.append(clear_tags_btn)
        box.append(tag_hdr)

        self.tag_filter_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        tag_scroll = Gtk.ScrolledWindow(
            hscrollbar_policy=Gtk.PolicyType.NEVER,
            max_content_height=150,
            propagate_natural_height=True,
            child=self.tag_filter_box,
        )
        box.append(tag_scroll)

        save_view_btn = button(
            "Save Current View…",
            lambda: (pop.popdown(), self._prompt_save_view()),
            icon="bookmark-new-symbolic",
            styles=("suggested-action",),
        )
        box.append(save_view_btn)

        pop.set_child(box)
        self._refresh_view_options_popover()
        return pop

    def _build_sub_toolbar(self) -> Gtk.Widget:
        bar = Gtk.Box(
            orientation=Gtk.Orientation.HORIZONTAL,
            spacing=10,
            css_classes=["gog-sub-toolbar"],
        )

        # Left: quick tag filter pills (matching macOS & Windows)
        self._sub_tag_box = Gtk.Box(
            orientation=Gtk.Orientation.HORIZONTAL,
            spacing=6,
            valign=Gtk.Align.CENTER,
        )
        tag_scroll = Gtk.ScrolledWindow(
            hscrollbar_policy=Gtk.PolicyType.AUTOMATIC,
            vscrollbar_policy=Gtk.PolicyType.NEVER,
            hexpand=True,
            valign=Gtk.Align.CENTER,
            propagate_natural_height=True,
            child=self._sub_tag_box,
        )
        bar.append(tag_scroll)

        # Right (Grid & Mosaic): visible Thumbnail Size slider
        self._sub_size_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6, valign=Gtk.Align.CENTER)
        self._sub_size_box.append(Gtk.Image.new_from_icon_name("insert-image-symbolic"))
        cur_px = self._get_thumbnail_size()
        self._sub_size_lbl = Gtk.Label(
            label=f"{cur_px} px",
            width_chars=6,
            xalign=1,
            css_classes=["numeric", "dim-label", "caption"],
        )
        self._sub_size_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 120, 360, 4)
        self._sub_size_scale.set_increments(4, 16)
        self._sub_size_scale.set_draw_value(False)
        self._sub_size_scale.set_size_request(130, -1)
        self._sub_size_scale.set_value(cur_px)
        self._sub_size_scale.connect("value-changed", self._on_thumbnail_slider_changed, self._sub_size_lbl)
        self._sub_size_box.append(self._sub_size_scale)
        self._sub_size_box.append(self._sub_size_lbl)
        bar.append(self._sub_size_box)

        # Right (Details): quick Columns popover button
        cols_pop = Gtk.Popover()
        cols_pop_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin_top=10, margin_bottom=10, margin_start=12, margin_end=12)
        cols_pop_box.append(Gtk.Label(label="Visible Columns", xalign=0, css_classes=["caption-heading", "dim-label"]))
        enabled_cols = self._get_details_columns()
        for col_key, col_label in ALL_DETAILS_COLUMNS:
            chk = Gtk.CheckButton(label=col_label, active=(col_key in enabled_cols))
            chk.connect("toggled", lambda btn, k=col_key: self._toggle_details_column(k, btn.get_active()))
            cols_pop_box.append(chk)
        cols_pop.set_child(cols_pop_box)

        self._sub_cols_btn = Gtk.MenuButton(
            label="Columns",
            popover=cols_pop,
            css_classes=["flat"],
            valign=Gtk.Align.CENTER,
        )
        bar.append(self._sub_cols_btn)

        self._refresh_sub_toolbar()
        return bar

    def _refresh_sub_toolbar(self) -> None:
        if not hasattr(self, "_sub_size_box"):
            return
        mode = self.cfg.get("view_mode", "grid")
        show_size = mode in ("grid", "mosaic")
        show_cols = mode == "details"
        self._sub_size_box.set_visible(show_size)
        self._sub_cols_btn.set_visible(show_cols)
        has_tags = self._rebuild_sub_toolbar_tags()
        if hasattr(self, "_sub_toolbar"):
            self._sub_toolbar.set_visible(has_tags or show_size or show_cols)

    def _rebuild_sub_toolbar_tags(self) -> bool:
        if not hasattr(self, "_sub_tag_box"):
            return False
        self._clear_container(self._sub_tag_box)
        tags = all_known_tags()
        if not tags:
            return False
        all_btn = Gtk.Button(
            label="All",
            valign=Gtk.Align.CENTER,
            css_classes=["gog-filter-chip", "suggested-action"] if not self.selected_tags else ["gog-filter-chip"],
        )
        all_btn.connect("clicked", lambda *_: self._clear_tag_filters())
        self._sub_tag_box.append(all_btn)
        for t in tags[:14]:
            active = t in self.selected_tags
            btn = Gtk.Button(
                label=t,
                valign=Gtk.Align.CENTER,
                css_classes=["gog-filter-chip", "suggested-action"] if active else ["gog-filter-chip"],
            )
            btn.connect("clicked", lambda *_, tag=t, is_on=active: self._toggle_tag_filter(tag, not is_on))
            self._sub_tag_box.append(btn)
        return True

    def _refresh_view_options_popover(self) -> None:
        mode = self.cfg.get("view_mode", "grid")
        show_art = mode in ("grid", "list")
        show_badges = mode in ("grid", "mosaic")
        show_cols = mode == "details"

        self._opt_art_row.set_visible(show_art)
        self._opt_badge_row.set_visible(show_badges)
        self._opt_art_sep.set_visible(show_art or show_badges)
        self._opt_cols_box.set_visible(show_cols)
        self._opt_cols_sep.set_visible(show_cols)
        if hasattr(self, "tag_filter_box"):
            self._refresh_tag_filter_box()

    def _refresh_tag_filter_box(self) -> None:
        self._clear_container(self.tag_filter_box)
        tags = all_known_tags()
        if not tags:
            self.tag_filter_box.append(
                Gtk.Label(
                    label="Add tags on any game page to filter here.",
                    xalign=0,
                    wrap=True,
                    css_classes=["dim-label", "caption"],
                )
            )
            return
        for tag in tags:
            cb = Gtk.CheckButton(label=tag, active=(tag in self.selected_tags))
            cb.connect("toggled", self._on_tag_filter_toggled, tag)
            self.tag_filter_box.append(cb)

    def _toggle_tag_filter(self, tag: str, active: bool) -> None:
        if active:
            self.selected_tags.add(tag)
        else:
            self.selected_tags.discard(tag)
        self.active_saved_view_name = ""
        self._refresh_tag_filter_box()
        self._update_content_title()
        self._refresh_sub_toolbar()
        self._render_library()

    def _on_tag_filter_toggled(self, cb: Gtk.CheckButton, tag: str) -> None:
        if cb.get_active():
            self.selected_tags.add(tag)
        else:
            self.selected_tags.discard(tag)
        self.active_saved_view_name = ""
        self._update_content_title()
        self._refresh_sub_toolbar()
        self._render_library()

    def _clear_tag_filters(self) -> None:
        self.selected_tags.clear()
        self.active_saved_view_name = ""
        self._refresh_tag_filter_box()
        self._update_content_title()
        self._refresh_sub_toolbar()
        self._render_library()

    def _prompt_save_view(self) -> None:
        dialog = Adw.AlertDialog(
            heading="Save Current View",
            body="Saves your active filter, selected tags, search, layout, and sort order to the sidebar.",
        )
        entry = Gtk.Entry(placeholder_text="e.g. Favorites, Cozy Deck Games, Backlog")
        dialog.set_extra_child(entry)
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("save", "Save View")
        dialog.set_response_appearance("save", Adw.ResponseAppearance.SUGGESTED)
        dialog.set_default_response("save")

        def on_resp(_dlg, resp: str) -> None:
            if resp != "save":
                return
            name = entry.get_text().strip()
            if not name:
                return
            existing = load_saved_views()
            sv = SavedView(
                id=make_view_id(name, existing),
                name=name,
                base_filter=self.active_filter,
                tags=sorted(self.selected_tags),
                search_text=self.search_text,
                view_mode=self.cfg.get("view_mode", "grid"),
                sort_by=self.cfg.get("sort_by", "installed"),
            )
            add_saved_view(sv)
            self.active_saved_view_name = sv.name
            self._rebuild_saved_views_sidebar()
            self._update_content_title()
            self.show_toast(f"Saved view “{sv.name}”")

        dialog.connect("response", on_resp)
        dialog.present(self)

    def _rebuild_saved_views_sidebar(self) -> None:
        self._clear_container(self.saved_views_list)
        views = load_saved_views()
        self.saved_views_heading.set_visible(bool(views))
        for sv in views:
            row_box = Gtk.Box(spacing=8, margin_top=4, margin_bottom=4, margin_start=6, margin_end=4)
            apply_btn = Gtk.Button(css_classes=["flat"], hexpand=True)
            lbl_box = Gtk.Box(spacing=10)
            lbl_box.append(Gtk.Image.new_from_icon_name("starred-symbolic"))
            lbl_box.append(Gtk.Label(label=sv.name, xalign=0, ellipsize=3, hexpand=True))
            apply_btn.set_child(lbl_box)
            apply_btn.connect("clicked", lambda *_, view=sv: self._apply_saved_view(view))
            row_box.append(apply_btn)

            rm_btn = Gtk.Button(
                icon_name="window-close-symbolic",
                css_classes=["flat", "circular"],
                tooltip_text=f"Delete saved view “{sv.name}”",
                valign=Gtk.Align.CENTER,
            )
            rm_btn.connect("clicked", lambda *_, vid=sv.id, vname=sv.name: self._delete_saved_view(vid, vname))
            row_box.append(rm_btn)

            self.saved_views_list.append(Gtk.ListBoxRow(child=row_box, activatable=False))

    def _apply_saved_view(self, sv: SavedView) -> None:
        self.active_filter = sv.base_filter
        self.selected_tags = set(sv.tags)
        self.search_text = sv.search_text
        self.search_entry.set_text(sv.search_text)
        self.active_saved_view_name = sv.name
        self.cfg["view_mode"] = sv.view_mode
        self.cfg["sort_by"] = sv.sort_by
        save_config(self.cfg)
        if sv.view_mode in self.view_buttons:
            self.view_buttons[sv.view_mode].set_active(True)
        if self.nav_view.get_visible_page() != self.library_nav_page:
            self.nav_view.pop_to_page(self.library_nav_page)
        self.split_view.set_show_content(True)
        self._update_content_title()
        self._refresh_sub_toolbar()
        self._render_library()

    def _delete_saved_view(self, view_id: str, view_name: str) -> None:
        delete_saved_view(view_id)
        if self.active_saved_view_name == view_name:
            self.active_saved_view_name = ""
            self._update_content_title()
        self._rebuild_saved_views_sidebar()
        self.show_toast(f"Removed view “{view_name}”")

    def _update_content_title(self) -> None:
        if self.active_saved_view_name:
            self.content_title.set_title(self.active_saved_view_name)
            return
        title_map = {k: lbl for k, lbl, _ in FILTERS}
        base = title_map.get(self.active_filter, "Library")
        if self.selected_tags:
            tags_str = ", ".join(sorted(self.selected_tags))
            self.content_title.set_title(f"{base} • {tags_str}")
        else:
            self.content_title.set_title(base)

    def _set_display_opt(self, key: str, value) -> None:
        if self.cfg.get(key) == value:
            return
        self.cfg[key] = value
        save_config(self.cfg)
        if key == "view_mode":
            self._refresh_sub_toolbar()
            self._refresh_view_options_popover()
        self._render_library()

    def _on_view_mode_toggled(self, btn: Gtk.ToggleButton, mode: str) -> None:
        if btn.get_active():
            self._set_display_opt("view_mode", mode)

    def _on_nav_selected(self, _box, row: Gtk.ListBoxRow | None) -> None:
        if not row:
            return
        self.active_filter = getattr(row, "_filter_key", "all")
        self.selected_tags.clear()
        self.active_saved_view_name = ""
        self._update_content_title()
        if self.nav_view.get_visible_page() != self.library_nav_page:
            self.nav_view.pop_to_page(self.library_nav_page)
        self.split_view.set_show_content(True)
        self._render_library()

    def _on_search_changed(self, entry: Gtk.SearchEntry) -> None:
        self.search_text = entry.get_text().strip().lower()
        if self._search_timer_id:
            GLib.source_remove(self._search_timer_id)
        self._search_timer_id = GLib.timeout_add(120, self._flush_search)

    def _flush_search(self) -> bool:
        self._search_timer_id = 0
        self._render_library()
        return False

    def reload_library(self) -> None:
        self.cfg = load_config()
        if load_tokens() is None:
            self.remote_games = []
        self._refresh_menu()
        self._rebuild_saved_views_sidebar()
        self.all_games = build_library(
            library_dir=self.cfg.get("library_dir", ""),
            remote_games=self.remote_games,
        )
        self._render_library()
        self._refresh_sub_toolbar()
        if load_tokens() is not None:
            self._refresh_sidebar_friends()
        elif hasattr(self, "friends_sidebar_box"):
            self.friends_sidebar_box.set_visible(False)

    def _build_friends_sidebar_section(self) -> Gtk.Box:
        outer = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=6,
            css_classes=["gog-friends-bar"],
            visible=load_tokens() is not None,
        )

        # Inline slide-up drawer inside the left sidebar (stays open until toggled closed)
        self._friends_revealer = Gtk.Revealer(
            reveal_child=False,
            transition_type=Gtk.RevealerTransitionType.SLIDE_UP,
        )
        drawer = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=8,
            margin_top=6,
            margin_bottom=4,
            margin_start=4,
            margin_end=4,
        )

        pop_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        pop_hdr.append(Gtk.Label(label="GOG Friends", xalign=0, hexpand=True, css_classes=["caption-heading", "dim-label"]))

        add_btn = Gtk.Button(
            icon_name="contact-new-symbolic",
            tooltip_text="Add Friend & Manage Requests",
            css_classes=["flat", "circular"],
        )
        add_btn.connect("clicked", lambda *_: self.open_friends_dialog())

        refresh_btn = Gtk.Button(
            icon_name="view-refresh-symbolic",
            tooltip_text="Refresh Friends",
            css_classes=["flat", "circular"],
        )
        refresh_btn.connect("clicked", lambda *_: self._refresh_sidebar_friends())

        pop_hdr.append(add_btn)
        pop_hdr.append(refresh_btn)
        drawer.append(pop_hdr)

        # Inline status dropdown (Online / Away / Invisible)
        statuses = ["online", "away", "invisible"]
        status_labels = ["Online", "Away", "Invisible"]
        cur_st = str(self.cfg.get("user_status", "online"))
        self._sidebar_status_dd = Gtk.DropDown.new_from_strings(status_labels)
        self._sidebar_status_dd.set_selected(
            statuses.index(cur_st) if cur_st in statuses else 0
        )

        def _on_sidebar_status(dd: Gtk.DropDown, _pspec) -> None:
            idx = dd.get_selected()
            st = statuses[idx] if 0 <= idx < len(statuses) else "online"
            if self.cfg.get("user_status") == st:
                return
            self.cfg["user_status"] = st
            save_config(self.cfg)
            threading.Thread(target=set_user_status, args=(st,), daemon=True).start()
            self.show_toast(f"GOG status set to {status_labels[idx]}.")

        self._sidebar_status_dd.connect("notify::selected", _on_sidebar_status)
        drawer.append(self._sidebar_status_dd)

        # Incoming friend requests
        self._sidebar_invites_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        drawer.append(self._sidebar_invites_box)

        # Scrollable friends list (clicking opens direct chat, drawer stays open)
        self._sidebar_friends_list = Gtk.ListBox(
            css_classes=["navigation-sidebar"],
            selection_mode=Gtk.SelectionMode.NONE,
        )
        friends_scroll = Gtk.ScrolledWindow(
            hscrollbar_policy=Gtk.PolicyType.NEVER,
            max_content_height=220,
            propagate_natural_height=True,
            child=self._sidebar_friends_list,
        )
        drawer.append(friends_scroll)

        self._friends_revealer.set_child(drawer)
        outer.append(self._friends_revealer)

        # Bottom-left toggle button (same width as sidebar)
        self._friends_title_lbl = Gtk.Label(
            label="Friends",
            xalign=0,
            hexpand=True,
            css_classes=["heading"],
        )
        self._friends_chevron = Gtk.Image.new_from_icon_name("pan-up-symbolic")
        btn_inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        btn_inner.append(Gtk.Image.new_from_icon_name("system-users-symbolic"))
        btn_inner.append(self._friends_title_lbl)
        btn_inner.append(self._friends_chevron)

        friends_btn = Gtk.Button(
            child=btn_inner,
            css_classes=["flat"],
            hexpand=True,
            tooltip_text="Toggle GOG Friends List",
        )

        def _toggle_friends(*_a) -> None:
            now = not self._friends_revealer.get_reveal_child()
            self._friends_revealer.set_reveal_child(now)
            self._friends_chevron.set_from_icon_name(
                "pan-down-symbolic" if now else "pan-up-symbolic"
            )

        friends_btn.connect("clicked", _toggle_friends)
        outer.append(friends_btn)
        return outer

    def _periodic_friends_refresh(self) -> bool:
        if load_tokens() is not None:
            self._refresh_sidebar_friends()
        return True

    def _refresh_sidebar_friends(self) -> None:
        if not hasattr(self, "friends_sidebar_box"):
            return
        if load_tokens() is None:
            self.friends_sidebar_box.set_visible(False)
            return
        self.friends_sidebar_box.set_visible(True)

        def worker() -> None:
            friends = fetch_friends_with_presence()
            invites = fetch_friend_invitations()
            if not hasattr(self, "_presence_notifier"):
                self._presence_notifier = PresenceNotifier()
            for n_title, n_body in self._presence_notifier.diff_events(friends, invites):
                GLib.idle_add(
                    send_desktop_notification,
                    n_title,
                    n_body,
                    app=self.get_application(),
                )
            GLib.idle_add(self._populate_sidebar_friends, friends, invites)

        threading.Thread(target=worker, daemon=True).start()

    def _populate_sidebar_friends(
        self, friends: list[FriendInfo], invites: list[FriendInvitation]
    ) -> bool:
        online_n = sum(1 for f in friends if f.status == "online" or f.game_title)
        self._friends_title_lbl.set_label(
            f"Friends ({online_n} online)" if friends else "Friends"
        )

        # Render incoming invites inline
        self._clear_container(self._sidebar_invites_box)
        incoming = [i for i in invites if i.direction == "incoming"]
        for inv in incoming[:3]:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
            lbl = Gtk.Label(
                label=f"Request: {inv.username}",
                xalign=0,
                hexpand=True,
                ellipsize=Pango.EllipsizeMode.END,
                css_classes=["caption"],
            )

            def _resp(uid=inv.user_id, accept=True) -> None:
                def rw() -> None:
                    ok, msg = respond_friend_invitation(uid, accept=accept)
                    GLib.idle_add(self.show_toast, msg)
                    if ok:
                        GLib.idle_add(self._refresh_sidebar_friends)
                threading.Thread(target=rw, daemon=True).start()

            acc = Gtk.Button(
                icon_name="emblem-ok-symbolic",
                tooltip_text="Accept",
                css_classes=["flat", "circular"],
            )
            acc.connect("clicked", lambda *_, u=inv.user_id: _resp(u, True))
            dec = Gtk.Button(
                icon_name="window-close-symbolic",
                tooltip_text="Decline",
                css_classes=["flat", "circular"],
            )
            dec.connect("clicked", lambda *_, u=inv.user_id: _resp(u, False))
            row.append(lbl)
            row.append(acc)
            row.append(dec)
            self._sidebar_invites_box.append(row)

        # Render friends list inline
        while True:
            child = self._sidebar_friends_list.get_first_child()
            if child is None:
                break
            self._sidebar_friends_list.remove(child)

        if not friends:
            empty_lbl = Gtk.Label(
                label="No friends online",
                xalign=0,
                margin_start=12,
                margin_top=4,
                margin_bottom=4,
                css_classes=["caption", "dim-label"],
            )
            self._sidebar_friends_list.append(Gtk.ListBoxRow(child=empty_lbl, activatable=False))
            return False

        for f in friends[:25]:
            if f.game_title:
                sub = f"Playing {f.game_title}"
                icon = "media-playback-start-symbolic"
            elif f.status == "online":
                sub = f.presence_text or "Online"
                icon = "user-available-symbolic"
            elif f.status == "away":
                sub = f.presence_text or "Away"
                icon = "user-away-symbolic"
            else:
                sub = "Offline"
                icon = "user-offline-symbolic"

            vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1, hexpand=True)
            name_lbl = Gtk.Label(
                label=f.username,
                xalign=0,
                ellipsize=Pango.EllipsizeMode.END,
                css_classes=["caption-heading"],
            )
            sub_lbl = Gtk.Label(
                label=sub,
                xalign=0,
                ellipsize=Pango.EllipsizeMode.END,
                css_classes=["caption", "dim-label"],
            )
            vbox.append(name_lbl)
            vbox.append(sub_lbl)

            hbox = Gtk.Box(
                orientation=Gtk.Orientation.HORIZONTAL,
                spacing=8,
                margin_top=4,
                margin_bottom=4,
                margin_start=4,
                margin_end=4,
            )
            hbox.append(Gtk.Image.new_from_icon_name(icon))
            hbox.append(vbox)

            click_btn = Gtk.Button(
                child=hbox,
                css_classes=["flat"],
                tooltip_text=f"Chat with {f.username}",
            )
            click_btn.connect("clicked", lambda *_, fr=f: self._open_friend_chat_dialog(fr))
            self._sidebar_friends_list.append(Gtk.ListBoxRow(child=click_btn, activatable=False))
        return False

    def _filtered_games(self) -> list[GameEntry]:
        out: list[GameEntry] = []
        for g in self.all_games:
            if self.active_filter == "hidden":
                if not g.hidden:
                    continue
            else:
                if g.hidden:
                    continue
            if self.active_filter == "recent" and g.last_played <= 0:
                continue
            if self.active_filter == "installed" and not g.installed:
                continue
            if self.active_filter == "linux" and not g.works_on_linux:
                continue
            if self.active_filter == "mac" and not g.works_on_mac:
                continue
            if self.active_filter == "windows" and not g.works_on_windows:
                continue
            if self.selected_tags:
                game_tags_low = {t.lower() for t in g.tags}
                if not any(sel.lower() in game_tags_low for sel in self.selected_tags):
                    continue
            if self.search_text:
                haystack = " ".join([g.title, g.category, *g.tags]).lower()
                if self.search_text not in haystack:
                    continue
            out.append(g)

        sort_by = self.cfg.get("sort_by", "installed")
        if self.active_filter == "recent" or sort_by == "recent":
            out.sort(key=lambda g: (-g.last_played, g.title.lower()))
        elif sort_by == "rating":
            out.sort(key=lambda g: (-g.rating, g.title.lower()))
        elif sort_by == "title_asc":
            out.sort(key=lambda g: g.title.lower())
        elif sort_by == "title_desc":
            out.sort(key=lambda g: g.title.lower(), reverse=True)
        elif sort_by == "linux_first":
            out.sort(key=lambda g: (not g.works_on_linux, not g.installed, g.title.lower()))
        else:
            out.sort(key=lambda g: (not g.installed, g.title.lower()))
        return out

    @staticmethod
    def _clear_container(container) -> None:
        child = container.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            container.remove(child)
            child = nxt

    def _update_empty_status(self) -> None:
        signed_in = load_tokens() is not None
        self.empty_sign_in_btn.set_visible(False)
        self.empty_sync_btn.set_visible(False)
        self.empty_install_btn.set_visible(False)

        if self.search_text or self.selected_tags:
            self.empty_status.set_icon_name("system-search-symbolic")
            self.empty_status.set_title("No Matching Games")
            self.empty_status.set_description("Try clearing your search or tag filter.")
            return

        if getattr(self, "active_saved_view", None) is not None:
            self.empty_status.set_icon_name("starred-symbolic")
            self.empty_status.set_title(f"No Games in {self.active_saved_view.name}")
            self.empty_status.set_description("No games match this saved view's filters yet.")
            return

        if self.active_filter == "hidden":
            self.empty_status.set_icon_name("view-conceal-symbolic")
            self.empty_status.set_title("No Hidden Games")
            self.empty_status.set_description("Games you hide from their detail page will appear here.")
            return

        if self.active_filter == "recent":
            self.empty_status.set_icon_name("document-open-recent-symbolic")
            self.empty_status.set_title("No Recently Played Games")
            self.empty_status.set_description("Games you launch in Nebula will appear here.")
            return

        if self.active_filter == "installed":
            self.empty_status.set_icon_name("applications-games-symbolic")
            self.empty_status.set_title("No Installed Games")
            self.empty_status.set_description(
                "Install a game from your GOG library or drop a .sh or .exe installer here."
            )
            self.empty_install_btn.set_visible(True)
            self.empty_sign_in_btn.set_visible(not signed_in)
            return

        self.empty_status.set_icon_name("applications-games-symbolic")
        if signed_in:
            self.empty_status.set_title("No Games Here")
            self.empty_status.set_description(
                "Sync your GOG library or drop a GOG .sh or .exe installer here."
            )
            self.empty_sync_btn.set_visible(True)
            self.empty_install_btn.set_visible(True)
        else:
            self.empty_status.set_title("No Games Yet")
            self.empty_status.set_description(
                "Drop a GOG .sh or .exe installer here, or sign in to your GOG account."
            )
            self.empty_sign_in_btn.set_visible(True)
            self.empty_install_btn.set_visible(True)

    def _render_library(self) -> None:
        self._grid_card_refs.clear()
        self._mosaic_tile_refs.clear()
        self._clear_container(self.flow_box)
        self._clear_container(self.mosaic_flow_box)
        self._clear_container(self.list_box)
        self.details_store.remove_all()

        games = self._filtered_games()
        if not games:
            self._update_empty_status()
            self.lib_stack.set_visible_child_name("empty")
            self.content_title.set_subtitle("")
            return

        self.content_title.set_subtitle(f"{len(games)} {'game' if len(games) == 1 else 'games'}")
        mode = self.cfg.get("view_mode", "grid")
        if mode == "mosaic":
            for entry in games:
                self.mosaic_flow_box.append(self._make_mosaic_tile(entry))
            self.lib_stack.set_visible_child_name("mosaic")
        elif mode == "list":
            for entry in games:
                self.list_box.append(self._make_list_row(entry))
            self.lib_stack.set_visible_child_name("list")
        elif mode == "details":
            for entry in games:
                self.details_store.append(_GameRow(entry))
            self.lib_stack.set_visible_child_name("details")
        else:
            for entry in games:
                self.flow_box.append(self._make_game_card(entry))
            self.lib_stack.set_visible_child_name("grid")

    def _make_art_widget(
        self, entry: GameEntry, width: int, height: int, icon_px: int, css_class: str
    ) -> Gtk.Widget:
        fallback = Gtk.Image.new_from_icon_name("applications-games-symbolic")
        fallback.set_pixel_size(icon_px)
        fallback.set_halign(Gtk.Align.CENTER)
        fallback.set_valign(Gtk.Align.CENTER)
        fallback.set_hexpand(True)
        fallback.set_vexpand(True)

        def _wrap_fixed(widget: Gtk.Widget) -> Gtk.Widget:
            box = Gtk.Box(
                orientation=Gtk.Orientation.VERTICAL,
                overflow=Gtk.Overflow.HIDDEN,
                hexpand=False,
                vexpand=False,
                halign=Gtk.Align.CENTER,
                valign=Gtk.Align.CENTER,
                css_classes=[css_class],
            )
            box.set_size_request(width, height)
            box.append(widget)
            return box

        if not self.cfg.get("show_cover_art", True):
            return _wrap_fixed(fallback)

        pic = Gtk.Picture(
            content_fit=Gtk.ContentFit.COVER,
            can_shrink=True,
            hexpand=True,
            vexpand=True,
        )

        # Fast path: already decoded in memory
        tex = self._texture_cache.get(entry.key)
        if tex is not None:
            pic.set_paintable(tex)
            return _wrap_fixed(pic)

        stack = Gtk.Stack(hexpand=True, vexpand=True)
        stack.add_named(fallback, "fallback")
        stack.add_named(pic, "cover")

        if entry.cover_url or entry.custom_cover:
            waiters = self._cover_waiters.get(entry.key)
            if waiters is not None:
                waiters.append((pic, stack))
            else:
                self._cover_waiters[entry.key] = [(pic, stack)]
                self._cover_pool.submit(self._fetch_cover_worker, entry)
        return _wrap_fixed(stack)

    def _fetch_cover_worker(self, entry: GameEntry) -> None:
        path = cached_cover_path(entry) or fetch_cached_cover(entry)
        tex = texture_from_path(path) if path else None
        GLib.idle_add(self._on_cover_fetched, entry.key, tex)

    def _on_cover_fetched(self, key: str, tex: Gdk.Texture | None) -> bool:
        waiters = self._cover_waiters.pop(key, [])
        if tex is None:
            return False
        self._texture_cache[key] = tex
        for pic, stack in waiters:
            if pic.get_parent() is not None:
                pic.set_paintable(tex)
                stack.set_visible_child_name("cover")
        return False

    def _make_badges_box(self, entry: GameEntry) -> Gtk.Widget | None:
        if not self.cfg.get("show_badges", True):
            return None
        badges = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        if entry.installed:
            badges.append(Gtk.Label(label="Installed", css_classes=["gog-pill-badge", "gog-pill-installed"]))
        if entry.works_on_linux:
            badges.append(Gtk.Label(label="Linux", css_classes=["gog-pill-badge"]))
        if entry.works_on_windows:
            badges.append(Gtk.Label(label="Windows", css_classes=["gog-pill-badge"]))
        return badges

    def _quick_play(self, entry: GameEntry) -> None:
        companion = should_launch_with_companion(entry.title, entry.key, entry.product_id)
        if companion:
            try:
                gdir = Path(entry.install_dir) if entry.install_dir else None
                launch_companion(companion, gdir)
                mark_played(entry.key)
                self.reload_library()
                self.show_toast(f"Launching {companion.name}…")
                return
            except Exception as exc:
                self.show_toast(f"Could not launch {companion.name}: {exc}")
                return

        from ..core.cloud_saves import auto_sync_cloud_saves, is_auto_cloud_sync_enabled

        do_sync = bool(entry.product_id and is_auto_cloud_sync_enabled(entry.key))
        self.show_toast(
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
                            self.show_toast,
                            f"Cloud saves synced for {entry.title} (↑{up} ↓{down}).",
                        )
                        if (up or down)
                        else None
                    ),
                    on_finished=lambda: GLib.idle_add(self.reload_library),
                )
                GLib.idle_add(self.reload_library)
            except Exception as exc:
                GLib.idle_add(self.show_toast, f"Could not launch: {exc}")

        threading.Thread(target=worker, daemon=True).start()

    def _get_thumbnail_size(self) -> int:
        raw = self.cfg.get("thumbnail_size")
        if isinstance(raw, (int, float)) and 120 <= int(raw) <= 360:
            return int(raw)
        return {"compact": 160, "large": 300}.get(self.cfg.get("card_size", "medium"), 220)

    def _on_thumbnail_slider_changed(self, scale: Gtk.Scale, label: Gtk.Label) -> None:
        px = int(round(scale.get_value() / 4.0) * 4)
        px = max(120, min(360, px))
        label.set_label(f"{px} px")
        if self.cfg.get("thumbnail_size") == px:
            return
        self.cfg["thumbnail_size"] = px
        self._resize_grid_cards_in_place(px)
        if self._size_save_timer_id:
            GLib.source_remove(self._size_save_timer_id)
        self._size_save_timer_id = GLib.timeout_add(300, self._flush_thumbnail_config)

    def _resize_grid_cards_in_place(self, art_w: int) -> None:
        mode = self.cfg.get("view_mode", "grid")
        art_h = max(68, int(round(art_w * 9.0 / 16.0)))
        max_chars = max(12, int(art_w / 8))
        if mode == "grid":
            card_w = art_w + 16
            for card, art_box, title in self._grid_card_refs:
                card.set_size_request(card_w, -1)
                art_box.set_size_request(art_w, art_h)
                title.set_max_width_chars(max_chars)
        elif mode == "mosaic":
            for tile, art_box, title in self._mosaic_tile_refs:
                tile.set_size_request(art_w, art_h)
                art_box.set_size_request(art_w, art_h)
                title.set_max_width_chars(max_chars)

    def _flush_thumbnail_config(self) -> bool:
        self._size_save_timer_id = 0
        save_config(self.cfg)
        return False

    def _make_game_card(self, entry: GameEntry) -> Gtk.Widget:
        art_w = self._get_thumbnail_size()
        art_h = max(68, int(round(art_w * 9.0 / 16.0)))
        card_w = art_w + 16
        icon_px = max(24, int(art_h * 0.45))
        max_chars = max(12, int(art_w / 8))

        card = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=6,
            halign=Gtk.Align.FILL,
            overflow=Gtk.Overflow.HIDDEN,
            css_classes=["gog-card"],
        )
        card.set_size_request(card_w, -1)
        art_widget = self._make_art_widget(entry, art_w, art_h, icon_px, "gog-cover")
        card.append(art_widget)

        title = Gtk.Label(
            label=entry.title,
            xalign=0,
            ellipsize=3,  # PANGO_ELLIPSIZE_END
            max_width_chars=max_chars,
            css_classes=["heading"],
        )
        self._grid_card_refs.append((card, art_widget, title))
        card.append(title)

        # Metadata subtitle line (Genre • Playtime • Rating) to differentiate from Mosaic
        meta_parts: list[str] = []
        if entry.category:
            meta_parts.append(entry.category)
        if entry.playtime_seconds > 0:
            meta_parts.append(format_playtime(entry.playtime_seconds))
        if entry.rating > 0:
            meta_parts.append("★" * entry.rating)
        if entry.version and entry.installed:
            meta_parts.append(f"v{entry.version}")
        meta_lbl = Gtk.Label(
            label=" • ".join(meta_parts) if meta_parts else "GOG Library",
            xalign=0,
            ellipsize=3,
            max_width_chars=max_chars,
            css_classes=["caption", "dim-label"],
        )
        card.append(meta_lbl)

        # Bottom row: badges + up to 2 tags on left (clipped so tiles stay uniform), quick Play button on right
        footer = Gtk.Box(
            orientation=Gtk.Orientation.HORIZONTAL,
            spacing=4,
            overflow=Gtk.Overflow.HIDDEN,
            hexpand=True,
        )
        badges = self._make_badges_box(entry)
        max_tags = 1 if (entry.installed and entry.works_on_linux and entry.works_on_windows) else 2
        if badges:
            badges.set_hexpand(True)
            badges.set_overflow(Gtk.Overflow.HIDDEN)
            for t in entry.tags[:max_tags]:
                badges.append(
                    Gtk.Label(
                        label=t,
                        ellipsize=Pango.EllipsizeMode.END,
                        max_width_chars=12,
                        css_classes=["gog-tag-pill"],
                    )
                )
            footer.append(badges)
        elif entry.tags:
            tag_row = Gtk.Box(
                orientation=Gtk.Orientation.HORIZONTAL,
                spacing=4,
                hexpand=True,
                overflow=Gtk.Overflow.HIDDEN,
            )
            for t in entry.tags[:2]:
                tag_row.append(
                    Gtk.Label(
                        label=t,
                        ellipsize=Pango.EllipsizeMode.END,
                        max_width_chars=12,
                        css_classes=["gog-tag-pill"],
                    )
                )
            footer.append(tag_row)

        if entry.installed and entry.install_dir:
            play_btn = Gtk.Button(
                icon_name="media-playback-start-symbolic",
                tooltip_text=f"Play {entry.title}",
                css_classes=["flat", "circular", "suggested-action"],
                valign=Gtk.Align.CENTER,
            )
            play_btn.connect("clicked", lambda *_, g=entry: self._quick_play(g))
            footer.append(play_btn)

        if badges or entry.tags or (entry.installed and entry.install_dir):
            card.append(footer)

        btn = Gtk.Button(
            child=card,
            css_classes=["flat", "gog-card-btn"],
            halign=Gtk.Align.START,
            valign=Gtk.Align.START,
        )
        btn.connect("clicked", lambda *_, g=entry: self._open_detail(g))
        return btn

    def _make_mosaic_tile(self, entry: GameEntry) -> Gtk.Widget:
        art_w = self._get_thumbnail_size()
        art_h = max(68, int(round(art_w * 9.0 / 16.0)))
        icon_px = max(24, int(art_h * 0.45))
        max_chars = max(12, int(art_w / 8))

        tile = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            overflow=Gtk.Overflow.HIDDEN,
            hexpand=False,
            vexpand=False,
            css_classes=["gog-mosaic-tile"],
        )
        tile.set_size_request(art_w, art_h)

        overlay = Gtk.Overlay(hexpand=True, vexpand=True)
        art_widget = self._make_art_widget(entry, art_w, art_h, icon_px, "gog-mosaic-art")
        overlay.set_child(art_widget)

        scrim = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            valign=Gtk.Align.END,
            hexpand=True,
            css_classes=["gog-mosaic-scrim"],
        )
        title = Gtk.Label(
            label=entry.title,
            xalign=0,
            wrap=True,
            wrap_mode=Pango.WrapMode.WORD_CHAR,
            lines=2,
            ellipsize=Pango.EllipsizeMode.END,
            max_width_chars=max_chars,
            css_classes=["gog-mosaic-title"],
        )
        scrim.append(title)
        overlay.add_overlay(scrim)

        if entry.installed and self.cfg.get("show_badges", True):
            dot = Gtk.Label(
                label="Installed",
                halign=Gtk.Align.END,
                valign=Gtk.Align.START,
                css_classes=["gog-mosaic-installed"],
            )
            overlay.add_overlay(dot)

        tile.append(overlay)
        self._mosaic_tile_refs.append((tile, art_widget, title))

        btn = Gtk.Button(
            child=tile,
            css_classes=["flat", "gog-mosaic-btn"],
            halign=Gtk.Align.START,
            valign=Gtk.Align.START,
            tooltip_text=entry.title,
        )
        btn.connect("clicked", lambda *_, g=entry: self._open_detail(g))
        return btn

    def _make_list_row(self, entry: GameEntry) -> Gtk.Widget:
        parts: list[str] = []
        if entry.installed:
            parts.append("Installed")
        if entry.works_on_linux:
            parts.append("Linux")
        if entry.works_on_windows:
            parts.append("Windows")
        if entry.version:
            parts.append(f"v{entry.version}")

        row = Adw.ActionRow(
            title=esc(entry.title),
            subtitle=esc(" • ".join(parts)) if parts else "",
            activatable=True,
        )
        row.add_prefix(self._make_art_widget(entry, 48, 27, 20, "gog-thumb"))
        row.connect("activated", lambda *_, g=entry: self._open_detail(g))

        if entry.installed:
            play_btn = button(
                "Play",
                lambda g=entry: self._quick_play(g),
                icon="media-playback-start-symbolic",
                styles=("suggested-action",),
            )
            play_btn.set_valign(Gtk.Align.CENTER)
            row.add_suffix(play_btn)
        elif entry.local_installers:
            preferred = next(
                (p for p in entry.local_installers if p.lower().endswith(".sh")),
                entry.local_installers[0],
            )
            inst_btn = button(
                "Install…",
                lambda fp=preferred, pid=entry.product_id: self.open_install_wizard(Path(fp), pid),
            )
            inst_btn.set_valign(Gtk.Align.CENTER)
            row.add_suffix(inst_btn)

        row.add_suffix(Gtk.Image.new_from_icon_name("go-next-symbolic"))
        return row

    def _get_details_columns(self) -> set[str]:
        raw = self.cfg.get("details_columns")
        if isinstance(raw, list):
            return {str(c).lower() for c in raw}
        return set(DEFAULT_DETAILS_COLUMNS)

    def _toggle_details_column(self, key: str, visible: bool) -> None:
        cols = self._get_details_columns()
        if visible:
            cols.add(key)
        else:
            cols.discard(key)
        ordered = [k for k, _ in ALL_DETAILS_COLUMNS if k in cols]
        self.cfg["details_columns"] = ordered
        save_config(self.cfg)
        col = self._details_columns.get(key)
        if col is not None:
            col.set_visible(visible)

    def _build_details_column_view(self) -> Gtk.ColumnView:
        cv = Gtk.ColumnView(
            show_row_separators=True,
            show_column_separators=True,
            single_click_activate=True,
        )
        sort_model = Gtk.SortListModel(model=self.details_store, sorter=cv.get_sorter())
        self.details_selection = Gtk.SingleSelection(model=sort_model, autoselect=False)
        cv.set_model(self.details_selection)
        cv.connect("activate", self._on_details_row_activated)

        def _cmp_str(getter):
            def _cmp(a: _GameRow, b: _GameRow, *_args) -> int:
                va = (getter(a) or "").lower()
                vb = (getter(b) or "").lower()
                return -1 if va < vb else (1 if va > vb else 0)
            return Gtk.CustomSorter.new(_cmp)

        def _add_text_col(
            title: str,
            getter,
            *,
            key: str = "",
            expand: bool = False,
            fixed_width: int = -1,
            min_chars: int = -1,
            dim: bool = False,
            bold: bool = False,
        ) -> Gtk.ColumnViewColumn:
            factory = Gtk.SignalListItemFactory()

            def on_setup(_f, item: Gtk.ListItem) -> None:
                lbl = Gtk.Label(
                    xalign=0,
                    ellipsize=3,  # PANGO_ELLIPSIZE_END
                    margin_top=6,
                    margin_bottom=6,
                    margin_start=8,
                    margin_end=8,
                )
                if min_chars > 0:
                    lbl.set_width_chars(min_chars)
                if dim:
                    lbl.add_css_class("dim-label")
                if bold:
                    lbl.add_css_class("heading")
                item.set_child(lbl)

            def on_bind(_f, item: Gtk.ListItem) -> None:
                row_obj = item.get_item()
                if isinstance(row_obj, _GameRow):
                    item.get_child().set_label(getter(row_obj))

            factory.connect("setup", on_setup)
            factory.connect("bind", on_bind)

            col = Gtk.ColumnViewColumn(title=title, factory=factory)
            col.set_resizable(True)
            col.set_expand(expand)
            if fixed_width > 0:
                col.set_fixed_width(fixed_width)
            col.set_sorter(_cmp_str(getter))
            if key:
                self._details_columns[key] = col
                col.set_visible(key in enabled_cols)
            cv.append_column(col)
            return col

        enabled_cols = self._get_details_columns()
        self._details_columns.clear()
        title_col = _add_text_col(
            "Title",
            lambda r: r.entry.title,
            expand=True,
            fixed_width=240,
            min_chars=24,
            bold=True,
        )
        _add_text_col("Genre", lambda r: r.genre_text, key="genre", fixed_width=125)
        _add_text_col("Platform", lambda r: r.platform_text, key="platform", fixed_width=115)
        _add_text_col("Status", lambda r: r.status_text, key="status", fixed_width=115)
        _add_text_col("Rating", lambda r: r.rating_text, key="rating", fixed_width=95)
        _add_text_col("Playtime", lambda r: r.playtime_text, key="playtime", fixed_width=95, dim=True)
        _add_text_col("Tags", lambda r: r.tags_text, key="tags", fixed_width=140)
        _add_text_col("Version", lambda r: r.version_text, key="version", fixed_width=95, dim=True)
        _add_text_col("Location", lambda r: r.location_text, key="location", fixed_width=190, dim=True)

        cv.sort_by_column(title_col, Gtk.SortType.ASCENDING)
        return cv

    def _on_details_row_activated(self, _cv: Gtk.ColumnView, pos: int) -> None:
        item = self.details_selection.get_model().get_item(pos)
        if isinstance(item, _GameRow):
            self._open_detail(item.entry)

    def _open_detail(self, entry: GameEntry) -> None:
        self.detail_title.set_title(entry.title)
        try:
            self.detail_view.show_game(entry)
        except Exception as exc:
            self.show_toast(f"Could not render full game page: {exc}")
        if self.nav_view.get_visible_page() != self.detail_nav_page:
            try:
                self.nav_view.push(self.detail_nav_page)
            except Exception:
                self.nav_view.replace([self.library_nav_page, self.detail_nav_page])

    def _on_game_changed(self) -> None:
        self._texture_cache.clear()
        self.reload_library()
        if self.nav_view.get_visible_page() == self.detail_nav_page and (
            not self.detail_view.entry or not any(g.key == self.detail_view.entry.key for g in self.all_games)
        ):
            self.nav_view.pop()

    def reset_to_fresh_state(self) -> None:
        self._close_docked_chat()
        self._texture_cache.clear()
        self.remote_games = []
        self.selected_tags.clear()
        self.active_saved_view_name = ""
        self.reload_library()
        self.root_stack.set_visible_child_name("welcome")
        self.show_toast("Nebula reset to default settings.")

    # ---- dialogs & actions ----

    def show_toast(self, text: str) -> None:
        self.toast_overlay.add_toast(Adw.Toast.new(text))

    def open_login_dialog(self) -> None:
        def on_success(tokens) -> None:
            self._invalidate_account_detail()
            self._enter_main()
            self._refresh_menu()
            who = f"Signed in as {tokens.username}" if tokens.username else "Signed in to GOG"
            self.show_toast(who)
            self.sync_gog_library(silent=False)
            ensure_comet_ready_async(tokens)

        dlg = LoginDialog(self, on_success=on_success)
        dlg.present()

    def _invalidate_account_detail(self) -> None:
        self.detail_view._load_gen += 1
        self.detail_view.entry = None
        self.detail_view._clear_box(self.detail_view.body)
        if self.nav_view.get_visible_page() == self.detail_nav_page:
            self.nav_view.pop()
        self._close_docked_chat()

    def switch_gog_account(self, user_id: str) -> None:
        try:
            tok = switch_account(user_id)
            self._invalidate_account_detail()
            self.remote_games = load_cached_remote_games()
            self._refresh_menu()
            self.reload_library()
            self.show_toast(f"Switched to {tok.username or tok.user_id}")
            self.sync_gog_library(silent=True)
        except Exception as exc:
            self.show_toast(str(exc))

    def sign_out(self) -> None:
        clear_tokens()
        self._invalidate_account_detail()
        self.remote_games = load_cached_remote_games() if load_tokens() else []
        self._refresh_menu()
        self.reload_library()
        tok = load_tokens()
        if tok:
            self.show_toast(f"Switched to {tok.username or tok.user_id}")
        else:
            self.show_toast("Signed out of GOG")

    def sync_gog_library(self, silent: bool = False) -> None:
        if self._syncing:
            return
        self._syncing = True
        self.sync_btn.set_sensitive(False)
        if not silent:
            self.show_toast("Syncing GOG library…")

        def worker() -> None:
            owner_id = ""
            try:
                tokens = ensure_valid_tokens()
                if not tokens:
                    GLib.idle_add(self._on_sync_done, None, "Sign in to GOG first." if not silent else "", silent)
                    return
                owner_id = tokens.user_id
                games = fetch_owned_games(tokens)
                save_cached_remote_games(games, user_id=owner_id)
                try:
                    merge_cloud_playtime(fetch_cloud_playtime(tokens))
                except Exception:
                    pass
                GLib.idle_add(self._on_sync_done, games, "", silent, owner_id)
            except Exception as exc:
                GLib.idle_add(self._on_sync_done, None, str(exc), silent, owner_id)

        threading.Thread(target=worker, daemon=True).start()

    def _on_sync_done(self, games: list[RemoteGame] | None, err: str, silent: bool = False, owner_id: str | None = None) -> bool:
        self._syncing = False
        self.sync_btn.set_sensitive(True)
        current = load_tokens()
        if owner_id is not None and owner_id != (current.user_id if current else ""):
            if current:
                self.sync_gog_library(silent=True)
            return False
        if games is not None:
            old_sig = [(g.product_id, g.title, g.cover_url, g.category) for g in self.remote_games]
            new_sig = [(g.product_id, g.title, g.cover_url, g.category) for g in games]
            self.remote_games = games
            if old_sig != new_sig:
                self.reload_library()
            if not silent or old_sig != new_sig:
                self.show_toast(f"Loaded {len(games)} games from GOG")
        elif err:
            self.show_toast(err)
        return False

    def pick_installer_file(self) -> None:
        dialog = Gtk.FileDialog(title="Choose a GOG Installer (.sh or .exe)")
        flt = Gtk.FileFilter()
        flt.set_name("GOG Installers (*.sh, *.exe)")
        flt.add_pattern("*.sh")
        flt.add_pattern("*.exe")
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(flt)
        dialog.set_filters(filters)

        dl = default_downloads_dir()
        if dl.is_dir():
            dialog.set_initial_folder(Gio.File.new_for_path(str(dl)))

        def on_done(dlg, res) -> None:
            try:
                f = dlg.open_finish(res)
            except Exception:
                return
            if f and f.get_path():
                self._enter_main()
                self.open_install_wizard(Path(f.get_path()))

        dialog.open(self, None, on_done)

    def open_install_wizard(self, path: Path, product_id: int = 0, game_title: str = "") -> bool:
        wiz = InstallWizard(
            self,
            installer_path=path,
            product_id=product_id,
            on_installed=self.reload_library,
            game_title=game_title,
        )
        wiz.present()
        return False

    def open_friends_dialog(self) -> None:
        dlg = Adw.Dialog(title="GOG Friends & Chat", content_width=520, content_height=600)
        toolbar = Adw.ToolbarView()
        toolbar.add_top_bar(Adw.HeaderBar())
        scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        body = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=14,
            margin_top=14,
            margin_bottom=18,
            margin_start=16,
            margin_end=16,
        )
        loading = Adw.StatusPage(
            icon_name="system-users-symbolic",
            title="Loading Friends…",
            description="Fetching your GOG friends, requests, and online status.",
        )
        body.append(loading)
        scroll.set_child(body)
        toolbar.set_content(scroll)
        dlg.set_child(toolbar)
        dlg.present(self)

        def refresh() -> None:
            def worker() -> None:
                from ..core.galaxy_social import fetch_blocked_users

                friends = fetch_friends_with_presence()
                invites = fetch_friend_invitations()
                blocked = fetch_blocked_users()
                if not hasattr(self, "_presence_notifier"):
                    self._presence_notifier = PresenceNotifier()
                for n_title, n_body in self._presence_notifier.diff_events(friends, invites):
                    GLib.idle_add(
                        send_desktop_notification,
                        n_title,
                        n_body,
                        app=self.get_application(),
                    )
                GLib.idle_add(self._populate_friends_dialog, body, friends, invites, blocked, refresh)

            threading.Thread(target=worker, daemon=True).start()

        refresh()

    def _populate_friends_dialog(
        self,
        body: Gtk.Box,
        friends: list[FriendInfo],
        invites: list[FriendInvitation],
        blocked: list,
        refresh_cb,
    ) -> bool:
        self._clear_container(body)

        # ---- Own Online Status selector ----
        cfg = load_config()
        cur_status = str(cfg.get("user_status", "online"))
        statuses = ["online", "away", "invisible"]
        status_labels = ["Online", "Away", "Invisible"]
        status_row = Adw.ComboRow(
            title="Your Status",
            subtitle="Visible to your GOG Galaxy friends.",
            model=Gtk.StringList.new(status_labels),
            selected=statuses.index(cur_status) if cur_status in statuses else 0,
        )

        def _on_status_changed(row: Adw.ComboRow, _pspec) -> None:
            idx = row.get_selected()
            st = statuses[idx] if 0 <= idx < len(statuses) else "online"
            c = load_config()
            c["user_status"] = st
            save_config(c)
            threading.Thread(target=set_user_status, args=(st,), daemon=True).start()
            self.show_toast(f"GOG status set to {status_labels[idx]}.")

        status_row.connect("notify::selected", _on_status_changed)

        # ---- Add Friend Search ----
        search_entry = Gtk.SearchEntry(placeholder_text="Search GOG username…", hexpand=True)
        search_results_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)

        def _do_search(*_a) -> None:
            q = search_entry.get_text().strip()
            if not q:
                return
            self._clear_container(search_results_box)
            search_results_box.append(Gtk.Label(label="Searching GOG users…", xalign=0, css_classes=["dim-label"]))

            def worker() -> None:
                users = search_gog_users(q)
                GLib.idle_add(_render_search, users)

            def _render_search(users) -> bool:
                self._clear_container(search_results_box)
                if not users:
                    search_results_box.append(Gtk.Label(label="No matching GOG users found.", xalign=0, css_classes=["dim-label"]))
                    return False
                u_rows = []
                for u in users[:6]:
                    def _send(uid=u.user_id, uname=u.username) -> None:
                        def sw() -> None:
                            ok, msg = send_friend_invitation(uid)
                            GLib.idle_add(self.show_toast, f"{uname}: {msg}" if ok else msg)
                            if ok:
                                refresh_cb()
                        threading.Thread(target=sw, daemon=True).start()

                    add_btn = button("Add Friend", _send, styles=("suggested-action",))
                    u_rows.append(action_row(u.username or f"User {u.user_id}", f"ID {u.user_id}", add_btn))
                search_results_box.append(group("Search Results", "", *u_rows))
                return False

            threading.Thread(target=worker, daemon=True).start()

        search_entry.connect("activate", _do_search)
        search_btn = button("Search", _do_search)
        search_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        search_bar.append(search_entry)
        search_bar.append(search_btn)

        body.append(group("Presence", "", status_row))
        add_grp = group("Add GOG Friend", "Search by GOG username to send a friend request.")
        add_grp.add(search_bar)
        add_grp.add(search_results_box)
        body.append(add_grp)

        # ---- Friend Requests ----
        if invites:
            inv_rows = []
            for inv in invites:
                if inv.direction == "incoming":
                    def _respond(uid=inv.user_id, accept=True) -> None:
                        def rw() -> None:
                            ok, msg = respond_friend_invitation(uid, accept=accept)
                            GLib.idle_add(self.show_toast, msg)
                            if ok:
                                refresh_cb()
                        threading.Thread(target=rw, daemon=True).start()

                    acc_btn = button("Accept", lambda u=inv.user_id: _respond(u, True), styles=("suggested-action",))
                    dec_btn = button("Decline", lambda u=inv.user_id: _respond(u, False), styles=("flat",))
                    inv_rows.append(action_row(inv.username, f"Incoming request • {inv.date_created}", acc_btn, dec_btn))
                else:
                    inv_rows.append(action_row(inv.username, f"Sent request • {inv.date_created}"))
            body.append(group("Friend Requests", f"{len(invites)} pending", *inv_rows))

        # ---- Friends List ----
        if not friends:
            body.append(
                Adw.StatusPage(
                    icon_name="system-users-symbolic",
                    title="No Friends Found",
                    description="Your GOG friends list is empty or unavailable right now.",
                )
            )
            return False

        rows = []
        for f in friends:
            if f.game_title:
                sub = f"Playing {f.game_title}"
                if f.presence_text:
                    sub += f" • {f.presence_text}"
                icon = "media-playback-start-symbolic"
            elif f.status == "online":
                sub = f.presence_text or "Online"
                icon = "user-available-symbolic"
            elif f.status == "away":
                sub = f.presence_text or "Away"
                icon = "user-away-symbolic"
            else:
                sub = "Offline"
                icon = "user-offline-symbolic"

            chat_btn = button(
                "Chat",
                lambda fr=f: self._open_friend_chat_dialog(fr),
                icon="mail-unread-symbolic",
                styles=("flat",),
            )

            def _rm_friend(fr=f) -> None:
                def rw() -> None:
                    ok, msg = remove_friend(fr.user_id)
                    GLib.idle_add(self.show_toast, msg)
                    if ok:
                        refresh_cb()
                threading.Thread(target=rw, daemon=True).start()

            rm_btn = button("Remove", _rm_friend, styles=("flat", "destructive-action"))
            r = action_row(f.username, sub, chat_btn, rm_btn)
            r.add_prefix(Gtk.Image.new_from_icon_name(icon))
            rows.append(r)
        online_n = sum(1 for f in friends if f.status == "online" or f.game_title)
        body.append(group("Friends", f"{online_n} online • {len(friends)} total", *rows))

        if blocked:
            blocked_rows = []
            for bu in blocked:
                def _unblock(u=bu) -> None:
                    def uw() -> None:
                        from ..core.galaxy_social import unblock_user

                        ok, msg = unblock_user(u.user_id)
                        GLib.idle_add(self.show_toast, msg)
                        if ok:
                            refresh_cb()

                    threading.Thread(target=uw, daemon=True).start()

                ub_btn = button("Unblock", _unblock, styles=("flat",))
                blocked_rows.append(action_row(bu.username, "Blocked on GOG Galaxy", ub_btn))
            body.append(group("Blocked Users", f"{len(blocked)} blocked", *blocked_rows))
        return False

    def _build_docked_chat_panel(self) -> Gtk.Widget:
        toolbar = Adw.ToolbarView(
            visible=False,
            width_request=290,
            css_classes=["gog-chat-panel"],
        )

        self._chat_win_title = Adw.WindowTitle(title="Chat", subtitle="")
        chat_header = Adw.HeaderBar(
            title_widget=self._chat_win_title,
            show_start_title_buttons=False,
            show_end_title_buttons=False,
        )

        refresh_btn = Gtk.Button(
            icon_name="view-refresh-symbolic",
            tooltip_text="Refresh Messages",
            css_classes=["flat", "circular"],
        )
        refresh_btn.connect("clicked", lambda *_: self._reload_docked_chat())

        chat_more_pop = Gtk.Popover()
        chat_more_box = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=4,
            margin_top=6,
            margin_bottom=6,
            margin_start=6,
            margin_end=6,
        )

        def _on_invite_game() -> None:
            chat_more_pop.popdown()
            f = getattr(self, "_chat_friend", None)
            entry = getattr(self.detail_page, "entry", None)
            if not f:
                return
            if not entry or not entry.product_id:
                self.show_toast("Open a GOG game page first to invite this friend to it.")
                return
            def _w() -> None:
                from ..core.galaxy_social import send_game_invitation
                ok, msg = send_game_invitation(f.user_id, entry.product_id)
                GLib.idle_add(self.show_toast, f"Invited {f.username} to {entry.title}" if ok else msg)
                if ok:
                    GLib.idle_add(self._reload_docked_chat)
            threading.Thread(target=_w, daemon=True).start()

        def _on_block_friend() -> None:
            chat_more_pop.popdown()
            f = getattr(self, "_chat_friend", None)
            if not f:
                return
            dlg = Adw.AlertDialog.new(
                f"Block {f.username}?",
                "They will be removed from your friends list and won't be able to message you on GOG Galaxy.",
            )
            dlg.add_response("cancel", "Cancel")
            dlg.add_response("block", "Block User")
            dlg.set_response_appearance("block", Adw.ResponseAppearance.DESTRUCTIVE)
            dlg.set_default_response("cancel")
            dlg.set_close_response("cancel")

            def _on_resp(_d, resp: str) -> None:
                if resp != "block":
                    return

                def _w() -> None:
                    from ..core.galaxy_social import block_user
                    ok, msg = block_user(f.user_id)
                    GLib.idle_add(self.show_toast, msg)
                    if ok:
                        GLib.idle_add(self._close_docked_chat)
                        GLib.idle_add(self._refresh_sidebar_friends)

                threading.Thread(target=_w, daemon=True).start()

            dlg.connect("response", _on_resp)
            dlg.present(self)

        chat_more_box.append(button("Invite to Current Game", _on_invite_game, styles=("flat",)))
        chat_more_box.append(button("Block User", _on_block_friend, styles=("flat", "destructive-action")))
        chat_more_pop.set_child(chat_more_box)
        chat_more_btn = Gtk.MenuButton(
            icon_name="view-more-symbolic",
            popover=chat_more_pop,
            tooltip_text="Friend Actions",
            css_classes=["flat", "circular"],
        )

        close_btn = Gtk.Button(
            icon_name="window-close-symbolic",
            tooltip_text="Close Chat Panel",
            css_classes=["flat", "circular"],
        )
        close_btn.connect("clicked", lambda *_: self._close_docked_chat())

        chat_header.pack_end(close_btn)
        chat_header.pack_end(chat_more_btn)
        chat_header.pack_end(refresh_btn)
        toolbar.add_top_bar(chat_header)

        # Scrollable messages area
        self._chat_scroll = Gtk.ScrolledWindow(
            hscrollbar_policy=Gtk.PolicyType.NEVER,
            vexpand=True,
        )
        self._chat_msgs_box = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=8,
            margin_top=14,
            margin_bottom=14,
            margin_start=12,
            margin_end=12,
        )
        self._chat_scroll.set_child(self._chat_msgs_box)
        toolbar.set_content(self._chat_scroll)

        # Message composer pinned at bottom
        compose = Gtk.Box(
            orientation=Gtk.Orientation.HORIZONTAL,
            spacing=8,
            css_classes=["gog-chat-composer"],
        )
        self._chat_entry = Gtk.Entry(placeholder_text="Type a message…", hexpand=True)
        self._chat_entry.connect("activate", lambda *_: self._send_docked_chat())
        send_btn = button("Send", self._send_docked_chat, styles=("suggested-action",))
        compose.append(self._chat_entry)
        compose.append(send_btn)
        toolbar.add_bottom_bar(compose)
        return toolbar

    def _close_docked_chat(self) -> None:
        self._active_chat_friend = None
        if self._chat_poll_id:
            GLib.source_remove(self._chat_poll_id)
            self._chat_poll_id = 0
        self._chat_panel.set_visible(False)

    def _poll_docked_chat(self) -> bool:
        if not self._active_chat_friend or not self._chat_panel.get_visible():
            self._chat_poll_id = 0
            return False
        self._reload_docked_chat(silent=True)
        return True

    def _reload_docked_chat(self, silent: bool = False) -> None:
        friend = self._active_chat_friend
        if not friend:
            return
        if not silent:
            self._clear_container(self._chat_msgs_box)
            self._chat_msgs_box.append(Gtk.Label(label="Loading messages…", css_classes=["dim-label"]))

        target_id = friend.user_id

        def worker() -> None:
            msgs = fetch_chat_messages(target_id, friend_name=friend.username)
            GLib.idle_add(self._render_docked_chat_messages, target_id, msgs)

        threading.Thread(target=worker, daemon=True).start()

    def _render_docked_chat_messages(self, friend_id: str, msgs: list[ChatMessage]) -> bool:
        if not self._active_chat_friend or self._active_chat_friend.user_id != friend_id:
            return False
        self._clear_container(self._chat_msgs_box)
        if not msgs:
            empty_chat = Gtk.Box(
                orientation=Gtk.Orientation.VERTICAL,
                spacing=8,
                valign=Gtk.Align.CENTER,
                vexpand=True,
                margin_top=36,
            )
            ico = Gtk.Image.new_from_icon_name("user-available-symbolic")
            ico.set_pixel_size(32)
            ico.add_css_class("dim-label")
            empty_chat.append(ico)
            empty_chat.append(Gtk.Label(label="No messages yet. Say hello!", css_classes=["dim-label"]))
            self._chat_msgs_box.append(empty_chat)
            return False
        for m in msgs:
            box = Gtk.Box(
                orientation=Gtk.Orientation.VERTICAL,
                spacing=2,
                css_classes=["gog-chat-mine" if m.is_mine else "gog-chat-theirs"],
                halign=Gtk.Align.END if m.is_mine else Gtk.Align.START,
            )
            hdr = Gtk.Label(
                label=m.sender_name,
                xalign=1.0 if m.is_mine else 0.0,
                css_classes=["caption", "dim-label"],
            )
            txt = Gtk.Label(
                label=m.body,
                xalign=1.0 if m.is_mine else 0.0,
                wrap=True,
                selectable=True,
                max_width_chars=30,
            )
            box.append(hdr)
            box.append(txt)
            self._chat_msgs_box.append(box)
        adj = self._chat_scroll.get_vadjustment()
        if adj:
            GLib.idle_add(lambda a=adj: a.set_value(a.get_upper()) or False)
        return False

    def _send_docked_chat(self) -> None:
        friend = self._active_chat_friend
        if not friend:
            return
        text = self._chat_entry.get_text().strip()
        if not text:
            return
        self._chat_entry.set_text("")

        def sw() -> None:
            ok, msg = send_chat_message(friend.user_id, text)
            if not ok:
                GLib.idle_add(self.show_toast, msg)
            else:
                GLib.idle_add(self._reload_docked_chat, True)

        threading.Thread(target=sw, daemon=True).start()

    def _open_friend_chat_dialog(self, friend: FriendInfo) -> None:
        """Opens the non-blocking resizable Chat Panel so you can chat while browsing Nebula."""
        was_hidden = not self._chat_panel.get_visible()
        self._active_chat_friend = friend
        self._chat_win_title.set_title(friend.username)
        sub = f"Playing {friend.game_title}" if friend.game_title else (friend.presence_text or friend.status.title())
        self._chat_win_title.set_subtitle(sub)
        self._chat_entry.set_placeholder_text(f"Message {friend.username}…")
        self._chat_panel.set_visible(True)
        if was_hidden:
            total_w = self._content_paned.get_width() or 920
            self._content_paned.set_position(max(380, total_w - 330))
        self._reload_docked_chat()
        if not self._chat_poll_id:
            self._chat_poll_id = GLib.timeout_add_seconds(10, self._poll_docked_chat)
        self._chat_entry.grab_focus()

    def _update_downloads_badge(self) -> bool:
        n = get_download_manager().active_count()
        if hasattr(self, "downloads_btn"):
            if n > 0:
                self.downloads_btn.set_label(f" {n}")
                self.downloads_btn.add_css_class("suggested-action")
                self.downloads_btn.set_tooltip_text(f"Downloads ({n} active)")
            else:
                self.downloads_btn.set_label("")
                self.downloads_btn.set_icon_name("folder-download-symbolic")
                self.downloads_btn.remove_css_class("suggested-action")
                self.downloads_btn.set_tooltip_text("Downloads Manager")
        return False

    def open_downloads_dialog(self) -> None:
        dlg = Adw.Dialog(title="Downloads", content_width=520, content_height=460)
        toolbar = Adw.ToolbarView()
        hdr = Adw.HeaderBar()
        dm = get_download_manager()

        scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        body = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=12,
            margin_top=14,
            margin_bottom=18,
            margin_start=16,
            margin_end=16,
        )

        def render_downloads(_task: DownloadTask | None = None) -> bool:
            self._clear_container(body)
            tasks = dm.list_tasks()
            if not tasks:
                body.append(
                    Adw.StatusPage(
                        icon_name="folder-download-symbolic",
                        title="No Downloads",
                        description="Active, paused, and completed game downloads will appear here.",
                    )
                )
                return False

            active_rows = []
            finished_rows = []
            for t in tasks:
                if t.is_active:
                    card = Gtk.Box(
                        orientation=Gtk.Orientation.VERTICAL,
                        spacing=6,
                        margin_top=10,
                        margin_bottom=10,
                        margin_start=14,
                        margin_end=14,
                    )
                    top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
                    top.append(
                        Gtk.Label(
                            label=t.title,
                            xalign=0,
                            hexpand=True,
                            ellipsize=Pango.EllipsizeMode.END,
                            css_classes=["heading"],
                        )
                    )
                    pause_btn = button(
                        "Resume" if t.status == "paused" else "Pause",
                        lambda tid=t.id, p=(t.status == "paused"): dm.resume(tid) if p else dm.pause(tid),
                        icon="media-playback-start-symbolic" if t.status == "paused" else "media-playback-pause-symbolic",
                        styles=("flat",),
                    )
                    cancel_btn = button(
                        "Cancel",
                        lambda tid=t.id: dm.cancel(tid),
                        icon="process-stop-symbolic",
                        styles=("flat", "destructive-action"),
                    )
                    top.append(pause_btn)
                    top.append(cancel_btn)
                    bar = Gtk.ProgressBar(
                        fraction=t.progress,
                        show_text=True,
                        text=t.status_summary(),
                        ellipsize=Pango.EllipsizeMode.END,
                    )
                    card.append(top)
                    card.append(bar)
                    active_rows.append(Adw.PreferencesRow(activatable=False, child=card))
                else:
                    btns = []
                    if t.status == "completed" and t.dest_path and Path(t.dest_path).is_file():
                        if t.kind in ("installer", "dlc"):
                            btns.append(
                                button(
                                    "Install",
                                    lambda p=Path(t.dest_path), pid=t.product_id: (dlg.close(), self.open_install_wizard(p, pid)),
                                    styles=("suggested-action",),
                                )
                            )
                        else:
                            btns.append(
                                button(
                                    "Open Folder",
                                    lambda p=Path(t.dest_path).parent: open_uri(self, p.as_uri()),
                                    styles=("flat",),
                                )
                            )
                    elif t.status == "failed":
                        btns.append(button("Retry", lambda tid=t.id: dm.resume(tid), styles=("flat",)))
                    finished_rows.append(action_row(t.title, t.status_summary(), *btns))

            if active_rows:
                body.append(group("Active Downloads", "", *active_rows))
            if finished_rows:
                body.append(group("Finished", "", *finished_rows))
            return False

        clear_btn = button("Clear Finished", lambda: (dm.clear_finished(), render_downloads()), styles=("flat",))
        hdr.pack_end(clear_btn)
        toolbar.add_top_bar(hdr)

        listener = lambda t: GLib.idle_add(render_downloads, t)
        dm.add_listener(listener)
        dlg.connect("closed", lambda *_: dm.remove_listener(listener))

        scroll.set_child(body)
        toolbar.set_content(scroll)
        dlg.set_child(toolbar)
        render_downloads()
        dlg.present(self)

    def open_bulk_backup_dialog(self) -> None:
        """Issue #1: Bulk Offline Installer Backup with storage calculator & granular checklist."""
        dlg = Adw.Dialog(title="Bulk Offline Installer Backup", content_width=640, content_height=620)
        toolbar = Adw.ToolbarView()
        hdr = Adw.HeaderBar()
        toolbar.add_top_bar(hdr)

        dest_dir = [Path(self.cfg.get("library_dir") or default_offline_installers_dir())]
        candidates: list[BackupCandidate] = []
        checks: dict[str, Gtk.CheckButton] = {}
        cancel_scan = threading.Event()

        outer = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=10,
            margin_top=12,
            margin_bottom=14,
            margin_start=16,
            margin_end=16,
        )

        # Destination folder + OS / DLC / Extras options
        dest_lbl = Gtk.Label(
            label=str(dest_dir[0]),
            xalign=0,
            hexpand=True,
            ellipsize=Pango.EllipsizeMode.START,
            css_classes=["caption", "dim-label"],
        )

        def _pick_dest() -> None:
            fd = Gtk.FileDialog(title="Choose Backup Destination Folder")
            def _picked(d: Gtk.FileDialog, res) -> None:
                try:
                    f = d.select_folder_finish(res)
                except Exception:
                    return
                if f and f.get_path():
                    dest_dir[0] = Path(f.get_path())
                    dest_lbl.set_label(str(dest_dir[0]))
                    _recalc_space()
            fd.select_folder(self, None, _picked)

        dest_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        dest_row.append(Gtk.Label(label="Backup Folder:", css_classes=["heading"]))
        dest_row.append(dest_lbl)
        dest_row.append(button("Choose…", _pick_dest))
        outer.append(dest_row)

        opts_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        os_keys = ["current", "all", "linux", "windows", "mac"]
        os_dd = Gtk.DropDown.new_from_strings(["Current OS", "All OSes", "Linux", "Windows", "macOS"])
        dlc_chk = Gtk.CheckButton(label="Include DLCs")
        extra_chk = Gtk.CheckButton(label="Include Extras")
        scan_btn = button("Scan Account", lambda: _start_scan(), styles=("suggested-action",))
        opts_row.append(os_dd)
        opts_row.append(dlc_chk)
        opts_row.append(extra_chk)
        opts_row.append(scan_btn)
        outer.append(opts_row)

        scan_prog = Gtk.ProgressBar(show_text=True, ellipsize=Pango.EllipsizeMode.END, visible=False)
        outer.append(scan_prog)

        # Storage space summary + Select All / None
        space_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        space_lbl = Gtk.Label(
            label="Click Scan Account to inspect offline installers and calculate total storage.",
            xalign=0,
            hexpand=True,
            wrap=True,
            css_classes=["caption"],
        )
        sel_all_btn = button("Select All", lambda: _set_all(True), styles=("flat",))
        sel_none_btn = button("Select None", lambda: _set_all(False), styles=("flat",))
        space_bar.append(space_lbl)
        space_bar.append(sel_all_btn)
        space_bar.append(sel_none_btn)
        outer.append(space_bar)

        # Filter & Sort bar
        filter_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        bulk_search = Gtk.SearchEntry(placeholder_text="Filter games…", hexpand=True)
        bulk_sort_dd = Gtk.DropDown.new_from_strings(["Name (A–Z)", "Largest First", "Smallest First"])
        filter_row.append(bulk_search)
        filter_row.append(bulk_sort_dd)
        outer.append(filter_row)
        selected_ids: set[str] = set()

        # Granular checklist
        scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True)
        list_box = Gtk.ListBox(css_classes=["boxed-list"], selection_mode=Gtk.SelectionMode.NONE)
        scroll.set_child(list_box)
        outer.append(scroll)

        # Bottom action button
        dl_btn = button("Download Selected", lambda: _start_downloads(), styles=("suggested-action", "pill"))
        dl_btn.set_sensitive(False)
        outer.append(dl_btn)

        def _selected_candidates() -> list[BackupCandidate]:
            return [c for c in candidates if c.id in selected_ids]

        def _recalc_space() -> None:
            sel = _selected_candidates()
            sp = compute_backup_space(sel, dest_dir[0])
            warn = "" if sp["fits"] else "  ⚠ Exceeds available disk space!"
            space_lbl.set_label(
                f"Selected: {sp['count']} files • {sp['total_human']} required  •  {sp['free_human']} free on drive{warn}"
            )
            if not sp["fits"]:
                space_lbl.add_css_class("error")
            else:
                space_lbl.remove_css_class("error")
            dl_btn.set_sensitive(len(sel) > 0)

        def _render_checklist() -> None:
            checks.clear()
            while True:
                ch = list_box.get_first_child()
                if ch is None:
                    break
                list_box.remove(ch)
            q = bulk_search.get_text().strip().lower()
            sort_idx = bulk_sort_dd.get_selected()
            filtered = [
                c for c in candidates
                if not q or q in c.game_title.lower() or q in c.item_name.lower()
            ]
            if sort_idx == 1:
                filtered.sort(key=lambda c: (-c.size_bytes, c.game_title.lower()))
            elif sort_idx == 2:
                filtered.sort(key=lambda c: (c.size_bytes, c.game_title.lower()))
            else:
                filtered.sort(key=lambda c: (c.game_title.lower(), c.item_name.lower()))
            for c in filtered:
                cb = Gtk.CheckButton(active=(c.id in selected_ids))
                def _on_toggled(btn: Gtk.CheckButton, cid: str = c.id) -> None:
                    if btn.get_active():
                        selected_ids.add(cid)
                    else:
                        selected_ids.discard(cid)
                    _recalc_space()
                cb.connect("toggled", _on_toggled)
                checks[c.id] = cb
                sub = f"{c.item_name} • {c.os_name.title()} • {c.size_text}"
                row = action_row(c.game_title, sub)
                row.add_prefix(cb)
                list_box.append(row)

        bulk_search.connect("search-changed", lambda *_: _render_checklist())
        bulk_sort_dd.connect("notify::selected", lambda *_: _render_checklist())

        def _set_all(val: bool) -> None:
            if val:
                for c in candidates:
                    selected_ids.add(c.id)
            else:
                selected_ids.clear()
            for cb in checks.values():
                cb.set_active(val)
            _recalc_space()

        def _start_scan() -> None:
            cancel_scan.clear()
            scan_btn.set_sensitive(False)
            dl_btn.set_sensitive(False)
            scan_prog.set_visible(True)
            scan_prog.set_fraction(0.0)
            scan_prog.set_text("Scanning owned GOG games…")
            os_f = os_keys[os_dd.get_selected()]
            inc_dlc = dlc_chk.get_active()
            inc_ex = extra_chk.get_active()

            def _on_prog(done: int, total: int, title: str) -> None:
                GLib.idle_add(scan_prog.set_fraction, done / max(1, total))
                GLib.idle_add(scan_prog.set_text, f"Scanning {done}/{total}: {title}")

            def worker() -> None:
                try:
                    items = scan_account_backup_items(
                        os_filter=os_f,
                        include_dlcs=inc_dlc,
                        include_extras=inc_ex,
                        on_progress=_on_prog,
                        cancel_event=cancel_scan,
                    )
                    GLib.idle_add(_populate, items, "")
                except Exception as exc:
                    GLib.idle_add(_populate, [], str(exc))

            threading.Thread(target=worker, daemon=True).start()

        def _populate(items: list[BackupCandidate], err: str) -> bool:
            scan_btn.set_sensitive(True)
            scan_prog.set_visible(False)
            candidates.clear()
            selected_ids.clear()
            if err:
                _render_checklist()
                space_lbl.set_label(f"Scan failed: {err}")
                return False
            candidates.extend(items)
            selected_ids.update(c.id for c in items)
            _render_checklist()
            _recalc_space()
            return False

        def _start_downloads() -> None:
            sel = _selected_candidates()
            if not sel:
                return
            dm = get_download_manager()
            target_root = dest_dir[0]
            target_root.mkdir(parents=True, exist_ok=True)
            for c in sel:
                safe_game = "".join(ch for ch in c.game_title if ch not in '<>:"/\\|?*').strip(" .") or f"game_{c.product_id}"
                dm.enqueue(
                    title=f"{c.game_title} - {c.item_name}",
                    url=c.downlink,
                    dest_dir=target_root / safe_game,
                    product_id=c.product_id,
                    kind=c.kind,
                )
            self.show_toast(f"Queued {len(sel)} offline backup download(s). Click Downloads in the header to view progress.")
            dlg.close()

        dlg.connect("closed", lambda *_: cancel_scan.set())
        toolbar.set_content(outer)
        dlg.set_child(toolbar)
        dlg.present(self)

    def open_preferences(self) -> None:
        dlg = PreferencesDialog(
            self,
            on_sign_in=self.open_login_dialog,
            on_changed=self.reload_library,
        )
        dlg.present(self)

    def check_app_updates(self, manual: bool = False) -> None:
        if manual:
            self.show_toast("Checking GitHub for Nebula updates…")

        def worker() -> None:
            try:
                upd = check_for_update(include_prereleases=True)
                GLib.idle_add(self._on_update_checked, upd, "", manual)
            except Exception as exc:
                GLib.idle_add(self._on_update_checked, None, str(exc), manual)

        threading.Thread(target=worker, daemon=True).start()

    def _on_update_checked(
        self, upd: ReleaseUpdate | None, err: str, manual: bool
    ) -> bool:
        if upd:
            self._pending_update = upd
            self.update_banner.set_title(f"Nebula {upd.tag} is available")
            self.update_banner.set_revealed(True)
            if manual:
                self._open_update_dialog()
        elif manual:
            if err:
                self.show_toast(f"Update check failed: {err}")
            else:
                self.show_toast(f"Nebula {VERSION} is up to date")
        return False

    def _open_update_dialog(self) -> None:
        upd = self._pending_update
        if not upd:
            return
        can_install = can_self_install(upd)
        body = f"A new release ({upd.tag}) is available on GitHub."
        if upd.notes:
            body += "\n\n" + upd.notes[:500]
        dialog = Adw.AlertDialog(heading=f"Update to Nebula {upd.tag}", body=body)
        dialog.add_response("later", "Later")
        if can_install:
            dialog.add_response("update", "Update Now")
            dialog.set_response_appearance("update", Adw.ResponseAppearance.SUGGESTED)
            dialog.set_default_response("update")
        else:
            dialog.add_response("open", "Open Download Page")
            dialog.set_response_appearance("open", Adw.ResponseAppearance.SUGGESTED)
            dialog.set_default_response("open")

        def on_resp(_dlg, resp: str) -> None:
            if resp == "open":
                open_uri(self, upd.html_url)
            elif resp == "update":
                self._run_self_update(upd)

        dialog.connect("response", on_resp)
        dialog.present(self)

    def _run_self_update(self, upd: ReleaseUpdate) -> None:
        self.update_banner.set_button_label("Updating…")
        self.show_toast(f"Downloading Nebula {upd.tag}…")

        def worker() -> None:
            try:
                msg = apply_self_update(upd)
                GLib.idle_add(self._on_self_update_done, msg, True)
            except Exception as exc:
                GLib.idle_add(self._on_self_update_done, str(exc), False)

        threading.Thread(target=worker, daemon=True).start()

    def _on_self_update_done(self, msg: str, ok: bool) -> bool:
        if ok:
            self.update_banner.set_revealed(False)
        else:
            self.update_banner.set_button_label("Update")
        self.show_toast(msg)
        return False

    def open_about(self) -> None:
        about = Adw.AboutDialog(
            application_name=APP_NAME,
            application_icon="io.github.coreydwillis.Nebula",
            version=VERSION,
            developer_name="Corey Willis",
            comments=(
                "A clean GTK4/libadwaita GOG companion and installer wizard for Linux. "
                "Installs GOG Linux .sh scripts cleanly without terminal EULA prompts or GTK2, "
                "and supports Windows games via Proton/Wine."
            ),
            license_type=Gtk.License.GPL_3_0,
            website="https://github.com/coreydwillis/nebula-gog",
            issue_url="https://github.com/coreydwillis/nebula-gog/issues",
        )
        about.add_credit_section(
            "Inspired by & Referencing",
            [
                "frebergguru/gog-manager https://github.com/frebergguru/gog-manager",
                "Sude-/lgogdownloader https://github.com/Sude-/lgogdownloader",
                "GloriousEggroll/proton-ge-custom https://github.com/GloriousEggroll/proton-ge-custom",
            ],
        )
        about.present(self)
