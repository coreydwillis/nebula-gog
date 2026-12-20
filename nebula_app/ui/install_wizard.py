"""Multi-step GTK4/libadwaita installer wizard for GOG Linux .sh and Windows .exe files."""
from __future__ import annotations

import threading
from pathlib import Path
from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Gtk, Pango  # noqa: E402

from ..core.companions import (  # noqa: E402
    CompanionSpec,
    download_and_install_companion,
    find_companions_for_game,
    launch_companion,
)
from ..core.config import load_config  # noqa: E402
from ..core.library import _pretty_title, save_install_record  # noqa: E402
from ..core.runner import (  # noqa: E402
    RunnerInfo,
    discover_runners,
    discover_windows_game_exe,
    launch_installed_game,
    pick_default_runner,
    run_windows_installer,
)
from ..core.sh_installer import (  # noqa: E402
    ShInstallerInfo,
    free_space_bytes,
    inspect_sh_installer,
    install_sh_game,
)
from ..core.shortcut import create_shortcut  # noqa: E402
from .widgets import (  # noqa: E402
    action_row,
    button,
    esc,
    format_bytes,
    group,
    open_folder,
    texture_from_bytes,
)


class InstallWizard(Adw.Window):
    """Clean, resizable wizard to install a GOG .sh or .exe installer."""

    def __init__(
        self,
        parent: Gtk.Window,
        installer_path: Path,
        product_id: int = 0,
        on_installed: Callable[[], None] | None = None,
        game_title: str = "",
    ):
        super().__init__(
            transient_for=parent,
            modal=True,
            title="Install Game",
        )
        self.set_default_size(620, 560)
        self.set_size_request(360, 420)

        self.installer_path = Path(installer_path)
        self.is_linux_sh = self.installer_path.suffix.lower() == ".sh"
        self.product_id = product_id
        self.game_title_hint = (game_title or "").strip()
        self.on_installed = on_installed
        self.cfg = load_config()

        self.info: ShInstallerInfo | None = None
        self.runners: list[RunnerInfo] = []
        self.companion: CompanionSpec | None = None
        self.companion_installed = False
        clean_title = self.game_title_hint or _pretty_title(self.installer_path.stem)
        safe_leaf = "".join(c for c in clean_title if c not in '<>:"/\\|?*').strip(" .") or self.installer_path.stem
        self.install_dir: Path = Path(self.cfg["install_root"]) / safe_leaf
        self._exe_relpath: str = ""
        self.cancel_event = threading.Event()
        self.installing = False
        self.installed_key = ""

        self.connect("close-request", self._on_close_request)

        toolbar = Adw.ToolbarView()
        self.header_title = Adw.WindowTitle(title="Install Game", subtitle=self.installer_path.name)
        header = Adw.HeaderBar(title_widget=self.header_title)
        toolbar.add_top_bar(header)

        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.SLIDE_LEFT_RIGHT)
        toolbar.set_content(self.stack)
        self.set_content(toolbar)

        self._build_loading_page()
        self._build_eula_page()
        self._build_options_page()
        self._build_progress_page()
        self._build_done_page()
        self._build_error_page()

        self.stack.set_visible_child_name("loading")
        self._start_inspect()

    def _on_close_request(self, *_args) -> bool:
        if self.installing:
            self.cancel_event.set()
            return True
        return False

    # ---- pages ----

    def _build_loading_page(self) -> None:
        page = Adw.StatusPage(
            icon_name="package-x-generic-symbolic",
            title="Inspecting Installer…",
            description=esc(self.installer_path.name),
        )
        page.set_child(Adw.Spinner())
        self.stack.add_named(page, "loading")

    def _build_eula_page(self) -> None:
        box = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=12,
            margin_top=16,
            margin_bottom=16,
            margin_start=18,
            margin_end=18,
        )
        self.eula_heading = Gtk.Label(
            label="End User License Agreement",
            css_classes=["title-3"],
            xalign=0,
        )
        box.append(self.eula_heading)
        box.append(
            Gtk.Label(
                label="Review the license agreement below and accept it once to continue.",
                css_classes=["dim-label"],
                xalign=0,
                wrap=True,
            )
        )

        self.eula_view = Gtk.TextView(
            editable=False,
            cursor_visible=False,
            wrap_mode=Gtk.WrapMode.WORD_CHAR,
            css_classes=["gog-eula-text"],
        )
        scroll = Gtk.ScrolledWindow(
            vexpand=True,
            hexpand=True,
            hscrollbar_policy=Gtk.PolicyType.NEVER,
            child=self.eula_view,
        )
        frame = Gtk.Frame(child=scroll, vexpand=True)
        box.append(frame)

        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        actions.append(button("Decline", self.close))
        spacer = Gtk.Box(hexpand=True)
        actions.append(spacer)
        actions.append(
            button(
                "Accept & Continue",
                lambda: self.stack.set_visible_child_name("options"),
                styles=("suggested-action",),
            )
        )
        box.append(actions)
        self.stack.add_named(box, "eula")

    def _build_options_page(self) -> None:
        scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        clamp = Adw.Clamp(
            maximum_size=560,
            margin_top=18,
            margin_bottom=18,
            margin_start=18,
            margin_end=18,
        )
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)

        # Header card with icon + metadata
        hero = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        self.icon_picture = Gtk.Picture(
            content_fit=Gtk.ContentFit.CONTAIN,
            can_shrink=True,
            css_classes=["gog-cover"],
        )
        self.icon_picture.set_size_request(64, 64)
        self.icon_fallback = Gtk.Image.new_from_icon_name("applications-games-symbolic")
        self.icon_fallback.set_pixel_size(56)
        self.icon_stack = Gtk.Stack()
        self.icon_stack.add_named(self.icon_fallback, "fallback")
        self.icon_stack.add_named(self.icon_picture, "image")
        hero.append(self.icon_stack)

        meta_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, valign=Gtk.Align.CENTER)
        self.title_label = Gtk.Label(label="", css_classes=["title-2"], xalign=0, wrap=True)
        self.meta_label = Gtk.Label(label="", css_classes=["dim-label"], xalign=0, wrap=True)
        meta_box.append(self.title_label)
        meta_box.append(self.meta_label)
        hero.append(meta_box)
        box.append(hero)

        # Destination + space row
        choose_btn = button("Choose…", self._choose_folder)
        self.dest_row = action_row("Install Folder", str(self.install_dir), choose_btn)
        self.space_row = action_row("Disk Space", "Checking…")

        self.shortcut_row = Adw.SwitchRow(
            title="Create Application Shortcut",
            subtitle="Adds the game to your desktop application launcher.",
            active=bool(self.cfg.get("create_desktop_shortcut", True)),
        )

        self.runner_row = Adw.ComboRow(
            title="Compatibility Runner",
            subtitle="Proton or Wine used to install and launch this Windows game.",
            visible=not self.is_linux_sh,
        )

        self.silent_row = Adw.SwitchRow(
            title="Unattended Install (skip Windows wizard)",
            subtitle="Installs automatically via Inno Setup without Wine popup windows.",
            active=True,
            visible=not self.is_linux_sh,
        )

        self.options_group = group(
            "Installation Options",
            "",
            self.dest_row,
            self.space_row,
            self.runner_row,
            self.silent_row,
            self.shortcut_row,
        )
        box.append(self.options_group)

        self.companion_rows: list[tuple[CompanionSpec, Adw.SwitchRow]] = []
        self.companion_group = group(
            "Recommended Enhancements",
            "Optional community launchers and mods for this game.",
        )
        self.companion_group.set_visible(False)
        box.append(self.companion_group)

        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.back_eula_btn = button(
            "Back to EULA",
            lambda: self.stack.set_visible_child_name("eula"),
        )
        self.back_eula_btn.set_visible(False)
        actions.append(self.back_eula_btn)
        actions.append(Gtk.Box(hexpand=True))
        actions.append(button("Cancel", self.close))
        self.install_btn = button(
            "Install",
            self._start_install,
            icon="document-save-symbolic",
            styles=("suggested-action",),
        )
        actions.append(self.install_btn)
        box.append(actions)

        clamp.set_child(box)
        scroll.set_child(clamp)
        self.stack.add_named(scroll, "options")

    def _build_progress_page(self) -> None:
        box = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=14,
            margin_top=24,
            margin_bottom=18,
            margin_start=20,
            margin_end=20,
        )
        self.prog_title = Gtk.Label(label="Installing…", css_classes=["title-2"], xalign=0, wrap=True)
        box.append(self.prog_title)

        self.prog_bar = Gtk.ProgressBar(
            show_text=True,
            text="Preparing…",
            ellipsize=Pango.EllipsizeMode.END,
        )
        box.append(self.prog_bar)

        self.prog_detail = Gtk.Label(
            label="This may take a few minutes for large games.",
            css_classes=["dim-label", "caption"],
            xalign=0,
            wrap=True,
        )
        box.append(self.prog_detail)

        self.log_view = Gtk.TextView(
            editable=False,
            cursor_visible=False,
            wrap_mode=Gtk.WrapMode.WORD_CHAR,
            css_classes=["gog-log-view"],
        )
        log_scroll = Gtk.ScrolledWindow(
            min_content_height=180,
            vexpand=True,
            child=self.log_view,
        )
        expander = Gtk.Expander(label="Installation Details", child=Gtk.Frame(child=log_scroll))
        expander.set_vexpand(True)
        box.append(expander)

        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8, halign=Gtk.Align.END)
        self.cancel_install_btn = button(
            "Cancel Install",
            self._cancel_install,
            styles=("destructive-action",),
        )
        actions.append(self.cancel_install_btn)
        box.append(actions)

        self.stack.add_named(box, "progress")

    def _build_done_page(self) -> None:
        self.done_page = Adw.StatusPage(
            icon_name="object-select-symbolic",
            title="Installation Complete",
        )
        btn_box = Gtk.Box(
            orientation=Gtk.Orientation.HORIZONTAL,
            spacing=10,
            halign=Gtk.Align.CENTER,
        )
        btn_box.append(
            button(
                "Play Now",
                self._play_now,
                icon="media-playback-start-symbolic",
                styles=("suggested-action", "pill"),
            )
        )
        btn_box.append(
            button(
                "Open Folder",
                lambda: open_folder(self, self.install_dir),
                styles=("pill",),
            )
        )
        btn_box.append(button("Done", self.close, styles=("pill",)))
        self.done_page.set_child(btn_box)
        self.stack.add_named(self.done_page, "done")

    def _build_error_page(self) -> None:
        self.error_page = Adw.StatusPage(
            icon_name="dialog-error-symbolic",
            title="Installation Failed",
        )
        close_btn = button("Close", self.close, styles=("pill",))
        close_btn.set_halign(Gtk.Align.CENTER)
        self.error_page.set_child(close_btn)
        self.stack.add_named(self.error_page, "error")

    # ---- inspection ----

    def _start_inspect(self) -> None:
        def worker() -> None:
            try:
                if self.is_linux_sh:
                    info = inspect_sh_installer(self.installer_path)
                    GLib.idle_add(self._on_inspect_ready, info, [])
                else:
                    runners = discover_runners()
                    GLib.idle_add(self._on_inspect_ready, None, runners)
            except Exception as exc:
                GLib.idle_add(self._show_error, "Could Not Read Installer", str(exc))

        threading.Thread(target=worker, daemon=True).start()

    def _on_inspect_ready(
        self, info: ShInstallerInfo | None, runners: list[RunnerInfo]
    ) -> bool:
        self.info = info
        self.runners = runners
        root = Path(self.cfg.get("install_root") or (Path.home() / "Games" / "GOG"))

        if info:
            self.header_title.set_title(info.title)
            self.header_title.set_subtitle(
                f"Linux Native • {format_bytes(info.total_bytes)}"
            )
            self.title_label.set_text(info.title)
            parts = ["Linux Native"]
            if info.version:
                parts.append(f"Version {info.version}")
            parts.append(f"{info.file_count:,} files")
            parts.append(format_bytes(info.total_bytes))
            if info.has_split_files:
                parts.append("Split-file reassembly included")
            self.meta_label.set_text(" • ".join(parts))

            tex = texture_from_bytes(info.icon_bytes) or texture_from_bytes(info.splash_bytes)
            if tex:
                self.icon_picture.set_paintable(tex)
                self.icon_stack.set_visible_child_name("image")

            self.install_dir = root / info.suggested_folder_name
            self._refresh_dest_info()
            self._configure_companion(info.title)

            if info.eula_text:
                self.eula_heading.set_text(f"{info.title} - License Agreement")
                self.eula_view.get_buffer().set_text(info.eula_text)
                self.back_eula_btn.set_visible(True)
                self.stack.set_visible_child_name("eula")
            else:
                self.stack.set_visible_child_name("options")
        else:
            title = self.game_title_hint or _pretty_title(self.installer_path.stem)
            self.header_title.set_title(title)
            self.header_title.set_subtitle("Windows Installer (Proton / Wine)")
            self.title_label.set_text(title)
            bin_parts = sorted(self.installer_path.parent.glob(f"{self.installer_path.stem}*.bin"))
            size = self.installer_path.stat().st_size if self.installer_path.is_file() else 0
            for bp in bin_parts:
                try:
                    size += bp.stat().st_size
                except OSError:
                    pass
            parts_note = f" • {1 + len(bin_parts)} parts" if bin_parts else ""
            self.meta_label.set_text(f"Windows Installer{parts_note} • {format_bytes(size)}")
            safe_leaf = "".join(c for c in title if c not in '<>:"/\\|?*').strip(" .") or self.installer_path.stem
            self.install_dir = root / safe_leaf
            self._refresh_dest_info()
            self._configure_companion(title)

            if runners:
                self.runner_row.set_model(Gtk.StringList.new([r.name for r in runners]))
                default_r = pick_default_runner(self.cfg.get("default_runner", "newest-proton"))
                if default_r:
                    for idx, r in enumerate(runners):
                        if r.bin_path == default_r.bin_path:
                            self.runner_row.set_selected(idx)
                            break
            else:
                self.runner_row.set_model(Gtk.StringList.new(["No Proton or Wine found"]))
                self.runner_row.set_subtitle(
                    "Open Preferences → Runners to download GE-Proton."
                )
                self.install_btn.set_sensitive(False)

            self.stack.set_visible_child_name("options")
        return False

    def _configure_companion(self, title: str) -> None:
        pid = self.product_id or (
            int(self.info.gog_id) if (self.info and self.info.gog_id.isdigit()) else 0
        )
        for _spec, row in self.companion_rows:
            self.companion_group.remove(row)
        self.companion_rows.clear()

        specs = [s for s in find_companions_for_game(title, pid) if not s.is_gog_mod]
        self.companion = specs[0] if specs else None
        if specs:
            for spec in specs:
                tag = spec.badge or ("Recommended" if spec.recommended_by_default else "Optional")
                row = Adw.SwitchRow(
                    title=esc(f"Install {spec.name} ({tag})"),
                    subtitle=esc(spec.description),
                    active=spec.recommended_by_default,
                )
                self.companion_group.add(row)
                self.companion_rows.append((spec, row))
            self.companion_group.set_visible(True)
        else:
            self.companion_group.set_visible(False)

    def _refresh_dest_info(self) -> None:
        self.dest_row.set_subtitle(esc(str(self.install_dir)))
        free = free_space_bytes(self.install_dir)
        needed = self.info.total_bytes if self.info else 0
        if free is None:
            self.space_row.set_subtitle("Could not check available disk space")
            return
        if needed > 0:
            # Split-file installers briefly need extra space during reassembly.
            required = int(needed * (1.5 if (self.info and self.info.has_split_files) else 1.05))
            summary = f"{format_bytes(free)} available • {format_bytes(needed)} required"
            if free < required:
                summary += " (Low disk space!)"
            self.space_row.set_subtitle(esc(summary))
        else:
            self.space_row.set_subtitle(esc(f"{format_bytes(free)} available"))

    def _choose_folder(self) -> None:
        dialog = Gtk.FileDialog(title="Choose Install Folder")
        parent_dir = self.install_dir.parent
        if parent_dir.is_dir():
            dialog.set_initial_folder(Gio.File.new_for_path(str(parent_dir)))

        def on_done(dlg, res) -> None:
            try:
                folder = dlg.select_folder_finish(res)
            except Exception:
                return
            if folder and folder.get_path():
                chosen = Path(folder.get_path())
                leaf = self.info.suggested_folder_name if self.info else self.installer_path.stem
                if chosen.name != leaf:
                    chosen = chosen / leaf
                self.install_dir = chosen
                self._refresh_dest_info()

        dialog.select_folder(self, None, on_done)

    # ---- installation ----

    def _start_install(self) -> None:
        self.installing = True
        self.cancel_event.clear()
        title = self.info.title if self.info else (self.game_title_hint or _pretty_title(self.installer_path.stem))
        self.prog_title.set_text(f"Installing {title}…")
        self.prog_bar.set_fraction(0.0)
        self.prog_bar.set_text("Starting…")
        self.log_view.get_buffer().set_text("")
        self.cancel_install_btn.set_sensitive(True)
        self.stack.set_visible_child_name("progress")

        create_menu_entry = self.shortcut_row.get_active()
        silent_install = bool(self.silent_row.get_active()) if not self.is_linux_sh else False
        wanted_companions = [
            spec for spec, row in self.companion_rows if row.get_active()
        ]
        chosen_runner: RunnerInfo | None = None
        if not self.is_linux_sh and self.runners:
            idx = self.runner_row.get_selected()
            if 0 <= idx < len(self.runners):
                chosen_runner = self.runners[idx]

        if not self.is_linux_sh:
            def _pulse_while_running() -> bool:
                if not self.installing:
                    return False
                self.prog_bar.pulse()
                return True

            GLib.timeout_add(160, _pulse_while_running)

        def on_progress(frac: float, msg: str) -> None:
            GLib.idle_add(self._update_progress, frac, msg)

        def on_log(line: str) -> None:
            GLib.idle_add(self._append_log, line)

        def worker() -> None:
            try:
                exe_relpath = ""
                if self.is_linux_sh:
                    installed_info = install_sh_game(
                        self.installer_path,
                        self.install_dir,
                        on_progress=on_progress,
                        on_log=on_log,
                        cancel_event=self.cancel_event,
                    )
                    game_title = installed_info.title
                    version = installed_info.version
                    pid = self.product_id or (
                        int(installed_info.gog_id) if installed_info.gog_id.isdigit() else 0
                    )
                    runner_kind, runner_path = "native", ""
                else:
                    if not chosen_runner:
                        raise RuntimeError("No Proton or Wine runner selected.")
                    run_windows_installer(
                        chosen_runner,
                        self.installer_path,
                        self.install_dir,
                        on_progress=on_progress,
                        on_log=on_log,
                        cancel_event=self.cancel_event,
                        silent=silent_install,
                    )
                    exe_path, effective_dir = discover_windows_game_exe(self.install_dir)
                    self.install_dir = effective_dir
                    if exe_path:
                        try:
                            exe_relpath = str(exe_path.relative_to(effective_dir))
                        except ValueError:
                            exe_relpath = exe_path.name
                        on_log(f"Detected game executable: {exe_relpath}")
                    game_title = self.game_title_hint or _pretty_title(self.installer_path.stem)
                    version = ""
                    pid = self.product_id
                    runner_kind, runner_path = chosen_runner.kind, chosen_runner.bin_path

                self._exe_relpath = exe_relpath
                key = save_install_record(
                    title=game_title,
                    install_dir=self.install_dir,
                    version=version,
                    product_id=pid,
                    runner_kind=runner_kind,
                    runner_path=runner_path,
                    exe_relpath=exe_relpath,
                )
                if create_menu_entry:
                    create_shortcut(key, game_title, self.install_dir)

                companion_ok = False
                for comp in wanted_companions:
                    if self.cancel_event.is_set():
                        break
                    try:
                        download_and_install_companion(
                            comp,
                            on_progress=on_progress,
                            on_log=on_log,
                            cancel_event=self.cancel_event,
                        )
                        companion_ok = True
                    except Exception as comp_exc:
                        on_log(
                            f"Could not install {comp.name} ({comp_exc}). "
                            "You can install it later from the game's page."
                        )

                if self.product_id:
                    try:
                        from ..core.cloud_saves import auto_sync_cloud_saves

                        on_log("Checking GOG Cloud Saves…")
                        res = auto_sync_cloud_saves(
                            self.product_id,
                            key,
                            str(self.install_dir),
                            runner_kind=runner_kind,
                            mode="download",
                        )
                        if res and res[1] > 0:
                            on_log(f"Downloaded {res[1]} cloud save file(s) from GOG Cloud.")
                    except Exception:
                        pass

                GLib.idle_add(
                    self._on_install_success,
                    key,
                    game_title,
                    runner_kind,
                    runner_path,
                    companion_ok,
                )
            except Exception as exc:
                GLib.idle_add(self._on_install_failed, str(exc))

        threading.Thread(target=worker, daemon=True).start()

    def _update_progress(self, frac: float, msg: str) -> bool:
        if frac < 0:
            self.prog_bar.pulse()
        else:
            self.prog_bar.set_fraction(max(0.0, min(1.0, frac)))
        if msg:
            self.prog_bar.set_text(msg)
            self.prog_detail.set_text(msg)
        return False

    def _append_log(self, line: str) -> bool:
        buf = self.log_view.get_buffer()
        end = buf.get_end_iter()
        buf.insert(end, line + "\n")
        return False

    def _cancel_install(self) -> None:
        self.cancel_install_btn.set_sensitive(False)
        self.prog_detail.set_text("Cancelling and cleaning up…")
        self.cancel_event.set()

    def _on_install_success(
        self,
        key: str,
        title: str,
        runner_kind: str,
        runner_path: str,
        companion_ok: bool = False,
    ) -> bool:
        self.installing = False
        self.installed_key = key
        self.companion_installed = companion_ok
        self._installed_runner = (runner_kind, runner_path)
        self.done_page.set_title(f"{title} Installed")
        desc = f"Installed to {self.install_dir}"
        if companion_ok and self.companion:
            desc += f"\n{self.companion.name} is also installed and ready."
        self.done_page.set_description(esc(desc))
        self.stack.set_visible_child_name("done")
        if self.on_installed:
            self.on_installed()
        return False

    def _on_install_failed(self, message: str) -> bool:
        self.installing = False
        self._show_error("Installation Stopped", message)
        return False

    def _show_error(self, title: str, message: str) -> bool:
        self.error_page.set_title(title)
        self.error_page.set_description(esc(message))
        self.stack.set_visible_child_name("error")
        return False

    def _play_now(self) -> None:
        if self.companion_installed and self.companion:
            try:
                launch_companion(self.companion, self.install_dir)
                self.close()
                return
            except Exception:
                pass
        kind, path = getattr(self, "_installed_runner", ("native", ""))
        try:
            launch_installed_game(
                self.install_dir,
                runner_kind=kind,
                runner_path=path,
                exe_relpath=self._exe_relpath,
            )
            self.close()
        except Exception as exc:
            self._show_error("Could Not Launch Game", str(exc))
