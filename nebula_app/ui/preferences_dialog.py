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
from ..core.config import load_config, nebula_downloads_dir, save_config  # noqa: E402
from ..core.gog_auth import clear_tokens, ensure_valid_tokens, fetch_wishlist_ids, load_tokens  # noqa: E402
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

        # ---- GOG Account ----
        tokens = load_tokens()
        if tokens:
            who = tokens.username or "Connected"
            acc_btn = button("Sign Out", self._on_sign_out, styles=("destructive-action",))
            self.account_row = action_row("GOG Account", f"Signed in as {who}", acc_btn)
            self._load_wishlist_count(who)
        else:
            acc_btn = button("Sign In…", self._on_sign_in_clicked, styles=("suggested-action",))
            self.account_row = action_row("GOG Account", "Not signed in", acc_btn)
        page.add(group("Account", "Connect your GOG account to browse and download games.", self.account_row))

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
            title="Auto-Fetch Installers &amp; Bonus Content",
            subtitle="Automatically load GOG installers, DLCs, and bonus extras when opening a game page.",
            active=bool(self.cfg.get("auto_fetch_bonus_content", False)),
        )
        auto_bonus_row.connect("notify::active", self._on_auto_bonus_changed)
        page.add(
            group(
                "Folders &amp; Installs",
                "",
                self.install_row,
                self.library_row,
                shortcut_row,
                auto_bonus_row,
            )
        )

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
            "Windows Compatibility (Wine &amp; Proton)",
            "Used when installing or playing Windows GOG games.",
            self.runners_row,
        )
        runners_group.add(self.ge_progress)
        runners_group.add(self.ge_error_lbl)
        page.add(runners_group)

        # ---- Appearance ----
        theme_row = Adw.ComboRow(
            title="Theme",
            model=Gtk.StringList.new(["Follow System", "Light", "Dark"]),
        )
        current_theme = self.cfg.get("theme", "system")
        theme_row.set_selected({"system": 0, "light": 1, "dark": 2}.get(current_theme, 0))
        theme_row.connect("notify::selected", self._on_theme_changed)
        page.add(group("Appearance", "", theme_row))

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
        page.add(group("Backup & Restore", "", self.backup_row))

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

    def _on_sign_in_clicked(self) -> None:
        self.close()
        self.on_sign_in()

    def _on_sign_out(self) -> None:
        clear_tokens()
        self.account_row.set_subtitle("Signed out")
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
        choice = ("system", "light", "dark")[row.get_selected()]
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
