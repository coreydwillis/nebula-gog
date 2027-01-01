"""Preferences dialog: GOG account, folders, Wine/Proton runners, GE-Proton downloader."""
from __future__ import annotations

import threading
from pathlib import Path
from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Gtk, Pango  # noqa: E402

from ..core.backup import default_backup_filename, export_backup, import_backup  # noqa: E402
from ..core.library_sync import pull_gog_tags_and_hidden, sync_with_folder  # noqa: E402
from ..core.comet import (  # noqa: E402
    comet_status,
    download_comet,
    ensure_comet_ready_async,
    ensure_comet_running,
    stop_comet,
)
from ..core.detail_layout import PREFERENCE_SECTIONS, PREFERENCE_TITLES, THEME_IDS, THEME_OPTIONS  # noqa: E402
from ..core.config import load_config, nebula_downloads_dir, reset_all_data, save_config  # noqa: E402
from ..core.gog_auth import (  # noqa: E402
    clear_tokens,
    ensure_valid_tokens,
    fetch_wishlist_ids,
    list_accounts,
    load_tokens,
    remove_account,
    switch_account,
)
from ..core.runner import discover_runners, download_ge_proton  # noqa: E402
from .widgets import action_row, button, esc, group  # noqa: E402


class PreferencesDialog(Adw.PreferencesDialog):
    def __init__(
        self,
        parent: Gtk.Window,
        on_sign_in: Callable[[], None],
        on_changed: Callable[[], None],
    ):
        super().__init__(title="Preferences", content_width=580, content_height=620)
        self.parent_window = parent
        self.on_sign_in = on_sign_in
        self.on_changed = on_changed
        self.cfg = load_config()

        page = Adw.PreferencesPage(title="General", icon_name="preferences-system-symbolic")
        self.add(page)
        sections = {}

        def add_section(section_id, widget):
            sections[section_id] = widget

        # ---- GOG Accounts (multi-account support) ----
        self.accounts_group = group(
            PREFERENCE_TITLES["accounts"],
            "Connect one or more GOG accounts and switch between libraries anytime.",
        )
        self._account_rows: list[Gtk.Widget] = []
        self._rebuild_accounts_group()
        add_section("accounts", self.accounts_group)

        # ---- Folders ----
        self.install_row = action_row(
            "Default Install Folder",
            self.cfg.get("install_root", ""),
            button("Choose…", lambda: self._pick_folder("install_root", self.install_row)),
        )
        self.library_row = action_row(
            "Offline Installers Folder",
            self.cfg.get("library_dir") or "Not set (optional)",
            button("Choose…", lambda: self._pick_folder("library_dir", self.library_row)),
        )
        shortcut_row = Adw.SwitchRow(
            title="Create Application Shortcuts",
            subtitle="Automatically create desktop menu entries when installing games.",
            active=bool(self.cfg.get("create_desktop_shortcut", True)),
        )
        shortcut_row.connect("notify::active", self._on_shortcut_default_changed)
        auto_bonus_row = Adw.SwitchRow(
            title="Always Download Bonus Content",
            subtitle="Automatically load and download bonus extras (wallpapers, soundtracks, manuals) with games.",
            active=bool(self.cfg.get("auto_fetch_bonus_content", False)),
        )
        auto_bonus_row.connect("notify::active", self._on_auto_bonus_changed)
        add_section("folders",
            group(
                PREFERENCE_TITLES["folders"],
                "",
                self.install_row,
                self.library_row,
                shortcut_row,
            )
        )
        add_section("downloads", group(PREFERENCE_TITLES["downloads"], "", auto_bonus_row))

        # ---- Runners & GE-Proton ----
        runners = discover_runners()
        runner_summary = ", ".join(r.name for r in runners[:4]) if runners else "None found"
        if len(runners) > 4:
            runner_summary += f" (+{len(runners) - 4} more)"

        self.ge_btn = button(
            "Download Latest GE-Proton",
            self._on_download_ge,
            icon="folder-download-symbolic",
            styles=("suggested-action",),
        )
        self.runners_row = action_row("Detected Runners", runner_summary, self.ge_btn)
        self.ge_progress = Gtk.ProgressBar(
            show_text=True,
            ellipsize=Pango.EllipsizeMode.END,
            visible=False,
            margin_top=6,
        )
        self.ge_error_lbl = Gtk.Label(
            label="",
            xalign=0,
            wrap=True,
            css_classes=["error", "caption"],
            visible=False,
            margin_top=6,
        )
        runners_group = group(
            PREFERENCE_TITLES["compatibility"],
            "Used when installing or playing Windows GOG games.",
            self.runners_row,
        )
        runners_group.add(self.ge_progress)
        runners_group.add(self.ge_error_lbl)
        add_section("compatibility", runners_group)

        # ---- DOSBox Staging ----
        from ..core.dosbox import dosbox_staging_status, install_dosbox_staging

        db_st = dosbox_staging_status()
        self.dosbox_switch = Adw.SwitchRow(
            title="Use Modern DOSBox Staging",
            subtitle="Run DOSBox GOG games using up-to-date DOSBox Staging when installed.",
            active=bool(db_st.get("enabled", True)),
        )
        def _on_dosbox_toggle(sw, _param) -> None:
            self.cfg["use_modern_dosbox"] = bool(sw.get_active())
            save_config(self.cfg)
        self.dosbox_switch.connect("notify::active", _on_dosbox_toggle)

        self.dosbox_btn = button(
            "Update DOSBox Staging" if db_st.get("installed") else "Install DOSBox Staging",
            lambda: None,
            icon="folder-download-symbolic",
        )
        self.dosbox_row = action_row(
            "DOSBox Staging",
            f"Installed ({db_st.get('version')})" if db_st.get("installed") else "Not installed",
            self.dosbox_btn,
        )
        def _on_install_dosbox(_btn=None) -> None:
            self.dosbox_btn.set_sensitive(False)
            self.dosbox_row.set_subtitle("Downloading DOSBox Staging…")
            def _worker() -> None:
                try:
                    st = install_dosbox_staging()
                    GLib.idle_add(self.dosbox_row.set_subtitle, f"Installed ({st.get('version')})")
                    GLib.idle_add(self.dosbox_btn.set_label, "Update DOSBox Staging")
                except Exception as exc:
                    GLib.idle_add(self.dosbox_row.set_subtitle, f"Install failed: {exc}")
                finally:
                    GLib.idle_add(self.dosbox_btn.set_sensitive, True)
            threading.Thread(target=_worker, daemon=True).start()
        self.dosbox_btn.connect("clicked", _on_install_dosbox)
        add_section("dosbox",
            group(
                PREFERENCE_TITLES["dosbox"],
                "Up-to-date DOSBox with modern scaling, audio, and controller support.",
                self.dosbox_switch,
                self.dosbox_row,
            )
        )

        # ---- In-Game GOG Galaxy SDK (Comet) ----
        cs = comet_status()
        self.comet_switch = Adw.SwitchRow(
            title="Enable Comet Galaxy SDK Bridge",
            subtitle="Lets games unlock GOG achievements, record stats, and use Galaxy multiplayer while running.",
            active=bool(cs.get("enabled")),
        )
        self.comet_switch.connect("notify::active", self._on_comet_toggled)

        self.notif_switch = Adw.SwitchRow(
            title="Desktop Notifications",
            subtitle="Show notifications when GOG friends come online, send requests, or start playing.",
            active=bool(self.cfg.get("enable_notifications", True)),
        )
        self.notif_switch.connect("notify::active", self._on_notifications_toggled)

        self.auto_cloud_switch = Adw.SwitchRow(
            title="Automatic Cloud Save Sync",
            subtitle="Sync GOG Cloud Saves automatically on install, launch, and when games close.",
            active=bool(self.cfg.get("auto_cloud_sync", True)),
        )
        self.auto_cloud_switch.connect("notify::active", self._on_auto_cloud_toggled)

        if cs.get("installed"):
            mp_tag = " • Multiplayer Ready" if cs.get("dummy_service_installed") else ""
            comet_sub = f"Installed ({cs['version']}){mp_tag}" if cs.get("version") else f"Installed{mp_tag}"
        else:
            comet_sub = "Not installed"
        self.comet_btn = button(
            "Update Comet" if cs.get("installed") else "Download Comet",
            self._on_download_comet,
            icon="folder-download-symbolic",
            styles=("suggested-action",),
        )
        self.comet_row = action_row("Comet Daemon (imLinguin/comet)", comet_sub, self.comet_btn)
        self.comet_progress = Gtk.ProgressBar(
            show_text=True,
            ellipsize=Pango.EllipsizeMode.END,
            visible=False,
            margin_top=6,
        )
        self.comet_error_lbl = Gtk.Label(
            label="",
            xalign=0,
            wrap=True,
            css_classes=["error", "caption"],
            visible=False,
            margin_top=6,
        )
        comet_group = group(
            PREFERENCE_TITLES["galaxy"],
            "Open-source GOG Galaxy Communication Service daemon.",
            self.comet_switch,
            self.comet_row,
            self.auto_cloud_switch,
            self.notif_switch,
        )
        comet_group.add(self.comet_progress)
        comet_group.add(self.comet_error_lbl)
        add_section("galaxy", comet_group)
        if cs.get("enabled") and not cs.get("installed"):
            self.comet_row.set_subtitle("Downloading automatically in background…")
            ensure_comet_ready_async(on_done=lambda ok, msg: GLib.idle_add(self._refresh_comet_row, ok, msg))

        # ---- Appearance ----
        theme_row = Adw.ComboRow(
            title="Theme",
            model=Gtk.StringList.new([option["label"] for option in THEME_OPTIONS]),
        )
        current_theme = self.cfg.get("theme", "system")
        theme_row.set_selected(THEME_IDS.index(current_theme) if current_theme in THEME_IDS else THEME_IDS.index("system"))
        theme_row.connect("notify::selected", self._on_theme_changed)
        add_section("appearance", group(PREFERENCE_TITLES["appearance"], "", theme_row))

        # ---- Backup & Restore ----
        backup_btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6, valign=Gtk.Align.CENTER)
        backup_btns.append(
            button(
                "Export Backup…",
                self._on_export_backup,
                icon="document-save-symbolic",
                styles=("suggested-action",),
            )
        )
        backup_btns.append(
            button(
                "Restore Backup…",
                self._on_import_backup,
                icon="document-open-symbolic",
            )
        )
        self.backup_row = action_row(
            "Local Library Database",
            "Backs up tags, saved views, ratings, notes, custom covers, playtime, and settings (excludes GOG login tokens).",
            backup_btns,
        )

        # Cross-device Sync Folder & GOG account tag sync
        sync_btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6, valign=Gtk.Align.CENTER)
        sync_btns.append(button("Choose…", self._on_pick_sync_folder))
        sync_btns.append(button("Sync Now", self._on_sync_folder_now, styles=("suggested-action",)))
        sync_folder_sub = self.cfg.get("sync_folder") or "Not set (use Syncthing, Nextcloud, Dropbox, etc.)"
        self.sync_folder_row = action_row("Cross-Device Sync Folder", sync_folder_sub, sync_btns)

        gog_sync_btn = button("Sync GOG Tags", self._on_sync_gog_tags)
        self.gog_tags_row = action_row(
            "GOG Account Tags & Hidden Games",
            "Pulls tags and hidden states from your GOG account.",
            gog_sync_btn,
        )
        add_section("backup", group(PREFERENCE_TITLES["backup"], "", self.backup_row, self.sync_folder_row, self.gog_tags_row))

        # ---- Reset ----
        reset_btn = button(
            "Reset Everything to Default…",
            self._confirm_reset_all,
            icon="edit-clear-all-symbolic",
            styles=("destructive-action",),
        )
        reset_row = action_row(
            "Reset Nebula to Default Settings",
            "Clears all GOG accounts, tokens, settings, tags, saved views, and caches. Installed game files are kept.",
            reset_btn,
        )
        add_section("reset", group(PREFERENCE_TITLES["reset"], "", reset_row))
        for section in PREFERENCE_SECTIONS:
            if "linux" in section["platforms"]:
                page.add(sections[section["id"]])

    def _load_wishlist_count(self, who: str) -> None:
        def worker() -> None:
            try:
                tok = ensure_valid_tokens()
                if not tok:
                    return
                wl = fetch_wishlist_ids(tok)
                if wl:
                    GLib.idle_add(
                        self.account_row.set_subtitle,
                        esc(f"Signed in as {who} • {len(wl)} games on GOG Wishlist"),
                    )
            except Exception:
                pass

        threading.Thread(target=worker, daemon=True).start()


    def _rebuild_accounts_group(self) -> None:
        for row in self._account_rows:
            self.accounts_group.remove(row)
        self._account_rows.clear()
        self.account_row = None

        accounts = list_accounts()
        for acc in accounts:
            btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6, valign=Gtk.Align.CENTER)
            if acc.active:
                btns.append(
                    button(
                        "Sign Out",
                        lambda uid=acc.user_id: self._on_remove_account(uid),
                        styles=("destructive-action",),
                    )
                )
                row = action_row(acc.username, "Active GOG account", btns)
                self.account_row = row
                self._load_wishlist_count(acc.username)
            else:
                btns.append(
                    button(
                        "Switch",
                        lambda uid=acc.user_id: self._on_switch_account(uid),
                        styles=("suggested-action",),
                    )
                )
                btns.append(
                    button(
                        "Remove",
                        lambda uid=acc.user_id: self._on_remove_account(uid),
                        styles=("flat",),
                    )
                )
                row = action_row(acc.username, "Signed in", btns)
            self.accounts_group.add(row)
            self._account_rows.append(row)

        add_btn = button(
            "Add Another Account…" if accounts else "Sign In to GOG…",
            self._on_sign_in_clicked,
            icon="list-add-symbolic",
            styles=("flat",) if accounts else ("suggested-action",),
        )
        add_row = action_row(
            "Add GOG Account" if accounts else "GOG Account",
            "Sign in with another GOG account to switch libraries." if accounts else "Not signed in",
            add_btn,
        )
        self.accounts_group.add(add_row)
        self._account_rows.append(add_row)

    def _on_switch_account(self, user_id: str) -> None:
        try:
            switch_account(user_id)
            self._rebuild_accounts_group()
            self.on_changed()
        except Exception:
            pass

    def _on_remove_account(self, user_id: str) -> None:
        remove_account(user_id)
        self._rebuild_accounts_group()
        self.on_changed()

    def _on_sign_in_clicked(self) -> None:
        self.close()
        self.on_sign_in()

    def _on_sign_out(self) -> None:
        clear_tokens()
        self._rebuild_accounts_group()
        self.on_changed()

    def _pick_folder(self, key: str, row: Adw.ActionRow) -> None:
        dialog = Gtk.FileDialog(title="Choose Folder")
        cur = self.cfg.get(key)
        if cur and Path(cur).is_dir():
            dialog.set_initial_folder(Gio.File.new_for_path(cur))

        def on_done(dlg, res) -> None:
            try:
                folder = dlg.select_folder_finish(res)
            except Exception:
                return
            if folder and folder.get_path():
                self.cfg[key] = folder.get_path()
                save_config(self.cfg)
                row.set_subtitle(esc(folder.get_path()))
                self.on_changed()

        dialog.select_folder(self.parent_window, None, on_done)

    def _on_shortcut_default_changed(self, row: Adw.SwitchRow, _param) -> None:
        self.cfg["create_desktop_shortcut"] = row.get_active()
        save_config(self.cfg)

    def _on_auto_bonus_changed(self, row: Adw.SwitchRow, _param) -> None:
        self.cfg["auto_fetch_bonus_content"] = row.get_active()
        save_config(self.cfg)

    def _on_theme_changed(self, row: Adw.ComboRow, _param) -> None:
        index = row.get_selected()
        if index >= len(THEME_IDS):
            return
        choice = THEME_IDS[index]
        self.cfg["theme"] = choice
        save_config(self.cfg)
        sm = Adw.StyleManager.get_default()
        sm.set_color_scheme(
            {
                "system": Adw.ColorScheme.DEFAULT,
                "light": Adw.ColorScheme.FORCE_LIGHT,
                "dark": Adw.ColorScheme.FORCE_DARK,
            }[choice]
        )

    def _on_export_backup(self) -> None:
        dialog = Gtk.FileDialog(title="Export Nebula Backup")
        dialog.set_initial_name(default_backup_filename())
        dl = nebula_downloads_dir()
        if dl.is_dir():
            dialog.set_initial_folder(Gio.File.new_for_path(str(dl)))

        def on_done(dlg, res) -> None:
            try:
                f = dlg.save_finish(res)
            except Exception:
                return
            if f and f.get_path():
                try:
                    summary = export_backup(Path(f.get_path()))
                    self.backup_row.set_subtitle(
                        esc(f"Exported {summary.files_count} databases and {summary.covers_count} covers to {summary.path.name}")
                    )
                except Exception as exc:
                    self.backup_row.set_subtitle(esc(f"Export failed: {exc}"))

        dialog.save(self.parent_window, None, on_done)

    def _on_import_backup(self) -> None:
        dialog = Gtk.FileDialog(title="Restore Nebula Backup")
        flt = Gtk.FileFilter()
        flt.set_name("Nebula Backups (*.zip)")
        flt.add_pattern("*.zip")
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(flt)
        dialog.set_filters(filters)

        def on_done(dlg, res) -> None:
            try:
                f = dlg.open_finish(res)
            except Exception:
                return
            if f and f.get_path():
                try:
                    summary = import_backup(Path(f.get_path()))
                    self.backup_row.set_subtitle(
                        esc(f"Restored {summary.files_count} databases and {summary.covers_count} covers.")
                    )
                    self.on_changed()
                except Exception as exc:
                    self.backup_row.set_subtitle(esc(f"Restore failed: {exc}"))

        dialog.open(self.parent_window, None, on_done)

    def _on_download_ge(self) -> None:
        self.ge_btn.set_sensitive(False)
        self.ge_error_lbl.set_visible(False)
        self.ge_progress.set_visible(True)
        self.ge_progress.set_fraction(0.0)
        self.ge_progress.set_text("Checking GitHub releases…")

        def on_prog(frac: float, msg: str) -> None:
            GLib.idle_add(self._set_ge_prog, frac, msg)

        def worker() -> None:
            try:
                installed = download_ge_proton(on_progress=on_prog)
                GLib.idle_add(self._on_ge_done, installed.name, "")
            except Exception as exc:
                GLib.idle_add(self._on_ge_done, "", str(exc))

        threading.Thread(target=worker, daemon=True).start()


    def _set_ge_prog(self, frac: float, msg: str) -> bool:
        self.ge_progress.set_fraction(max(0.0, min(1.0, frac)))
        self.ge_progress.set_text(msg)
        return False

    def _on_ge_done(self, name: str, err: str) -> bool:
        self.ge_btn.set_sensitive(True)
        if err:
            self.ge_progress.set_visible(False)
            self.ge_error_lbl.set_label(f"Download failed: {err}")
            self.ge_error_lbl.set_visible(True)
        else:
            self.ge_error_lbl.set_visible(False)
            self.ge_progress.set_text(f"Installed {name}")
            runners = discover_runners()
            self.runners_row.set_subtitle(esc(", ".join(r.name for r in runners[:4])))
        return False

    def _refresh_comet_row(self, ok: bool, msg: str) -> bool:
        cs = comet_status()
        if cs.get("installed"):
            sub = f"Installed ({cs['version']})" if cs.get("version") else "Installed"
            self.comet_row.set_subtitle(sub)
            self.comet_btn.set_label("Update Comet")
        elif not ok and msg:
            self.comet_row.set_subtitle(f"Not installed ({msg})")
        return False

    def _on_comet_toggled(self, row: Adw.SwitchRow, _param) -> None:
        enabled = row.get_active()
        self.cfg["enable_comet"] = enabled
        self.cfg["comet_user_configured"] = True
        save_config(self.cfg)
        if enabled:
            if not comet_status().get("installed"):
                self.comet_row.set_subtitle("Downloading automatically in background…")
            ensure_comet_ready_async(on_done=lambda ok, msg: GLib.idle_add(self._refresh_comet_row, ok, msg))
        else:
            stop_comet()

    def _on_notifications_toggled(self, row: Adw.SwitchRow, _param) -> None:
        self.cfg["enable_notifications"] = bool(row.get_active())
        save_config(self.cfg)

    def _on_auto_cloud_toggled(self, row: Adw.SwitchRow, _param) -> None:
        self.cfg["auto_cloud_sync"] = bool(row.get_active())
        save_config(self.cfg)

    def _on_pick_sync_folder(self) -> None:
        dlg = Gtk.FileDialog(title="Select Cross-Device Sync Folder")
        cur = self.cfg.get("sync_folder")
        if cur and Path(cur).is_dir():
            dlg.set_initial_folder(Gio.File.new_for_path(cur))

        def done(d: Gtk.FileDialog, res) -> None:
            try:
                folder = d.select_folder_finish(res)
            except Exception:
                return
            if folder and folder.get_path():
                self.cfg["sync_folder"] = folder.get_path()
                save_config(self.cfg)
                self.sync_folder_row.set_subtitle(esc(folder.get_path()))
                self._on_sync_folder_now()

        dlg.select_folder(self.parent_window, None, done)

    def _on_sync_folder_now(self) -> None:
        if not self.cfg.get("sync_folder"):
            self.sync_folder_row.set_subtitle("Choose a sync folder first.")
            return
        self.sync_folder_row.set_subtitle("Syncing library metadata…")

        def worker() -> None:
            res = sync_with_folder(self.cfg.get("sync_folder"))
            def _done() -> bool:
                if res.get("ok"):
                    self.sync_folder_row.set_subtitle(
                        esc(f"Synced ({res.get('games_with_tags', 0)} tagged games, {res.get('saved_views', 0)} views)")
                    )
                    self.on_changed()
                else:
                    self.sync_folder_row.set_subtitle(esc(res.get("error", "Sync failed.")))
                return False
            GLib.idle_add(_done)

        threading.Thread(target=worker, daemon=True).start()


    def _on_sync_gog_tags(self) -> None:
        self.gog_tags_row.set_subtitle("Syncing tags & hidden games from GOG…")

        def worker() -> None:
            res = pull_gog_tags_and_hidden()
            def _done() -> bool:
                self.gog_tags_row.set_subtitle(
                    esc(f"Merged {res.get('tags_merged', 0)} tags & {res.get('hidden_merged', 0)} hidden games.")
                )
                self.on_changed()
                return False
            GLib.idle_add(_done)

        threading.Thread(target=worker, daemon=True).start()


    def _on_download_comet(self) -> None:
        self.comet_btn.set_sensitive(False)
        self.comet_error_lbl.set_visible(False)
        self.comet_progress.set_visible(True)
        self.comet_progress.set_fraction(0.0)
        self.comet_progress.set_text("Checking latest Comet release…")

        def on_prog(frac: float, msg: str) -> None:
            GLib.idle_add(self._set_comet_prog, frac, msg)

        def worker() -> None:
            try:
                tag, _path = download_comet(on_progress=on_prog)
                if self.cfg.get("enable_comet"):
                    ensure_comet_running()
                GLib.idle_add(self._on_comet_done, tag, "")
            except Exception as exc:
                GLib.idle_add(self._on_comet_done, "", str(exc))

        threading.Thread(target=worker, daemon=True).start()

    def _confirm_reset_all(self) -> None:
        dlg = Adw.AlertDialog(
            heading="Reset Everything to Default?",
            body=(
                "This signs out of all GOG accounts and deletes your Nebula settings, "
                "tags, saved views, playtime history, and cached images so you can start fresh.\n\n"
                "Your installed game files on disk will not be deleted."
            ),
        )
        dlg.add_response("cancel", "Cancel")
        dlg.add_response("reset", "Reset Everything")
        dlg.set_response_appearance("reset", Adw.ResponseAppearance.DESTRUCTIVE)
        dlg.set_default_response("cancel")
        dlg.set_close_response("cancel")

        def on_resp(_d: Adw.AlertDialog, resp: str) -> None:
            if resp != "reset":
                return
            stop_comet()
            reset_all_data()
            Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.DEFAULT)
            self.close()
            if hasattr(self.parent_window, "reset_to_fresh_state"):
                self.parent_window.reset_to_fresh_state()
            else:
                self.on_changed()

        dlg.connect("response", on_resp)
        dlg.present(self)

    def _set_comet_prog(self, frac: float, msg: str) -> bool:
        self.comet_progress.set_fraction(max(0.0, min(1.0, frac)))
        self.comet_progress.set_text(msg)
        return False

    def _on_comet_done(self, tag: str, err: str) -> bool:
        self.comet_btn.set_sensitive(True)
        if err:
            self.comet_progress.set_visible(False)
            self.comet_error_lbl.set_label(f"Download failed: {err}")
            self.comet_error_lbl.set_visible(True)
        else:
            self.comet_error_lbl.set_visible(False)
            self.comet_progress.set_text(f"Installed Comet {tag}")
            self.comet_row.set_subtitle(esc(f"Installed ({tag})"))
        return False
