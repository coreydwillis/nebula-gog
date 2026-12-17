"""Shared libadwaita widget helpers (modeled on DCotE-Launcher)."""
from __future__ import annotations

from pathlib import Path
from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk  # noqa: E402


def esc(text: str) -> str:
    """Escapes plain text for libadwaita markup titles and subtitles."""
    return GLib.markup_escape_text(text or "")


def group(title: str = "", description: str = "", *rows: Gtk.Widget) -> Adw.PreferencesGroup:
    g = Adw.PreferencesGroup()
    if title:
        g.set_title(esc(title))
    if description:
        g.set_description(esc(description))
    for row in rows:
        g.add(row)
    return g


def action_row(title: str, subtitle: str = "", *suffixes: Gtk.Widget) -> Adw.ActionRow:
    row = Adw.ActionRow()
    row.set_title(esc(title))
    if subtitle:
        row.set_subtitle(esc(subtitle))
    for widget in suffixes:
        widget.set_valign(Gtk.Align.CENTER)
        row.add_suffix(widget)
    return row


def button(
    label: str,
    on_click: Callable[[], None] | None = None,
    icon: str = "",
    styles: tuple[str, ...] = (),
) -> Gtk.Button:
    btn = Gtk.Button()
    if icon:
        btn.set_child(Adw.ButtonContent(icon_name=icon, label=label))
    else:
        btn.set_label(label)
    for style in styles:
        btn.add_css_class(style)
    if on_click:
        btn.connect("clicked", lambda *_: on_click())
    return btn


def open_uri(window: Gtk.Window, uri: str) -> None:
    Gtk.UriLauncher.new(uri).launch(window, None, None, None)


def open_folder(window: Gtk.Window, path: Path | str) -> None:
    Gtk.FileLauncher.new(Gio.File.new_for_path(str(path))).launch(window, None, None, None)


def format_bytes(num_bytes: int) -> str:
    if num_bytes < 0:
        return "Unknown"
    units = ("B", "KiB", "MiB", "GiB", "TiB")
    value = float(num_bytes)
    for unit in units:
        if value < 1024.0 or unit == units[-1]:
            return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"
        value /= 1024.0
    return f"{num_bytes} B"


def texture_from_bytes(raw: bytes | None) -> Gdk.Texture | None:
    if not raw:
        return None
    try:
        return Gdk.Texture.new_from_bytes(GLib.Bytes.new(raw))
    except Exception:
        return None


def texture_from_path(path: Path | str | None) -> Gdk.Texture | None:
    if not path:
        return None
    p = Path(path)
    if not p.is_file():
        return None
    try:
        return Gdk.Texture.new_from_filename(str(p))
    except Exception:
        return None
