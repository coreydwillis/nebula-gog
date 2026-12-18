"""Application entrypoint: nebula [installer.sh|.exe] [--theme light|dark]."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import APP_ID, APP_NAME


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="nebula",
        description=f"{APP_NAME} — Clean GOG companion and installer for Linux.",
    )
    parser.add_argument(
        "installer",
        nargs="?",
        help="Optional GOG .sh or .exe installer file to open directly in the Install Wizard.",
    )
    parser.add_argument(
        "--theme",
        choices=("system", "light", "dark"),
        help="Override color scheme.",
    )
    parser.add_argument(
        "--launch",
        metavar="GAME_KEY",
        help="Headlessly launch an installed GOG game by key (used by Steam shortcuts).",
    )
    args, remaining = parser.parse_known_args(argv)

    if args.launch:
        from .core.config import load_config, load_installed_games
        from .core.playtime import track_process
        from .core.runner import discover_runners, launch_game, pick_default_runner
        from .core.user_data import get_user_meta

        installed = load_installed_games()
        rec = installed.get(args.launch)
        if not rec or not rec.get("install_dir"):
            print(f"Nebula: installed game '{args.launch}' not found.", file=sys.stderr)
            return 1
        install_dir = Path(rec["install_dir"])
        title = rec.get("title") or args.launch
        pid = int(rec.get("product_id") or 0)
        um = get_user_meta(args.launch)
        cfg = load_config()
        runners = discover_runners()
        runner = pick_default_runner(runners, cfg.get("default_runner", "newest-proton"))
        proc = launch_game(
            install_dir,
            runner=runner,
            extra_args=um.launch_args,
            env_vars_text=um.env_vars,
            product_id=pid,
            game_key=args.launch,
        )
        track_process(
            args.launch,
            proc,
            product_id=pid,
            game_title=title,
            install_dir=install_dir,
        )
        return int(proc.wait() or 0)

    import gi

    gi.require_version("Gtk", "4.0")
    gi.require_version("Adw", "1")
    from gi.repository import Adw, Gdk, Gio, Gtk  # noqa: E402

    from .core.config import load_config  # noqa: E402
    from .ui.window import LauncherWindow  # noqa: E402

    initial_path = Path(args.installer).expanduser().resolve() if args.installer else None

    class App(Adw.Application):
        def __init__(self) -> None:
            super().__init__(
                application_id=APP_ID,
                flags=Gio.ApplicationFlags.HANDLES_OPEN,
            )
            self.connect("activate", self.on_activate)
            self.connect("open", self.on_open)
            self._pending_file = initial_path

        def _apply_theme_and_css(self) -> None:
            css = Gtk.CssProvider()
            css.load_from_path(str(Path(__file__).parent / "ui" / "style.css"))
            Gtk.StyleContext.add_provider_for_display(
                Gdk.Display.get_default(),
                css,
                Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
            )
            theme = args.theme or load_config().get("theme", "system")
            scheme = {
                "light": Adw.ColorScheme.FORCE_LIGHT,
                "dark": Adw.ColorScheme.FORCE_DARK,
            }.get(theme, Adw.ColorScheme.DEFAULT)
            Adw.StyleManager.get_default().set_color_scheme(scheme)

        def on_activate(self, _app: Adw.Application) -> None:
            win = self.get_active_window()
            if win:
                win.present()
                if self._pending_file and isinstance(win, LauncherWindow):
                    win.open_install_wizard(self._pending_file)
                    self._pending_file = None
                return
            self._apply_theme_and_css()
            win = LauncherWindow(self, initial_installer=self._pending_file)
            self._pending_file = None
            win.present()

        def on_open(self, _app: Adw.Application, files: list[Gio.File], _n: int, _hint: str) -> None:
            for f in files:
                if f.get_path():
                    self._pending_file = Path(f.get_path())
                    break
            self.activate()

    return App().run([sys.argv[0], *remaining])


if __name__ == "__main__":
    raise SystemExit(main())
