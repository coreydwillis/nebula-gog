"""GOG OAuth2 login dialog with embedded WebKit (if available) and browser fallback."""
from __future__ import annotations

import threading
from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk  # noqa: E402

try:
    gi.require_version("WebKit", "6.0")
    from gi.repository import WebKit

    HAS_WEBKIT = True
except (ImportError, ValueError):
    WebKit = None
    HAS_WEBKIT = False

from ..core.gog_auth import (  # noqa: E402
    SUCCESS_PREFIX,
    GogAuthError,
    GogTokens,
    build_login_url,
    exchange_code,
    extract_auth_code,
)
from .widgets import button, esc, group, open_uri  # noqa: E402


class LoginDialog(Adw.Window):
    """Clean, resizable GOG OAuth2 sign-in window."""

    def __init__(
        self,
        parent: Gtk.Window,
        on_success: Callable[[GogTokens], None] | None = None,
    ):
        super().__init__(
            transient_for=parent,
            modal=True,
            title="Sign In to GOG",
        )
        self.set_default_size(520, 620 if HAS_WEBKIT else 440)
        self.set_size_request(340, 380)
        self.on_success = on_success
        self._submitted = False
        self._login_url = build_login_url()

        toolbar = Adw.ToolbarView()
        header = Adw.HeaderBar()
        toolbar.add_top_bar(header)

        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)
        toolbar.set_content(self.stack)
        self.set_content(toolbar)

        if HAS_WEBKIT:
            self._build_webkit_page()
        self._build_browser_page()
        self._build_status_page()

        self.stack.set_visible_child_name("webkit" if HAS_WEBKIT else "browser")

    def _build_webkit_page(self) -> None:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)

        if hasattr(WebKit, "NetworkSession") and hasattr(WebKit.NetworkSession, "new_ephemeral"):
            self.web_view = WebKit.WebView(network_session=WebKit.NetworkSession.new_ephemeral())
        else:
            self.web_view = WebKit.WebView()
        self.web_view.set_vexpand(True)
        self.web_view.set_hexpand(True)
        self.web_view.connect("notify::uri", self._on_web_uri_changed)
        self.web_view.load_uri(self._login_url)
        box.append(self.web_view)

        footer = Gtk.Box(
            orientation=Gtk.Orientation.HORIZONTAL,
            spacing=8,
            margin_top=8,
            margin_bottom=8,
            margin_start=12,
            margin_end=12,
        )
        footer.append(
            Gtk.Label(
                label="Having trouble? Sign in using your web browser instead.",
                css_classes=["dim-label", "caption"],
                hexpand=True,
                xalign=0,
                wrap=True,
            )
        )
        footer.append(
            button(
                "Use Browser",
                lambda: self.stack.set_visible_child_name("browser"),
                styles=("flat",),
            )
        )
        box.append(Gtk.Separator())
        box.append(footer)
        self.stack.add_named(box, "webkit")

    def _on_web_uri_changed(self, web_view, _param) -> None:
        uri = web_view.get_uri() or ""
        if uri.startswith(SUCCESS_PREFIX) and not self._submitted:
            code = extract_auth_code(uri)
            if code:
                self._exchange(code)

    def _build_browser_page(self) -> None:
        scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        clamp = Adw.Clamp(maximum_size=480, margin_top=20, margin_bottom=20, margin_start=16, margin_end=16)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)

        hero = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, halign=Gtk.Align.CENTER)
        icon = Gtk.Image.new_from_icon_name("avatar-default-symbolic")
        icon.set_pixel_size(48)
        hero.append(icon)
        hero.append(Gtk.Label(label="Sign In to GOG", css_classes=["title-2"]))
        hero.append(
            Gtk.Label(
                label=(
                    "Sign in to browse your GOG library, download offline installers, "
                    "and keep your games up to date. Your password is never seen by Nebula."
                ),
                wrap=True,
                justify=Gtk.Justification.CENTER,
                css_classes=["dim-label"],
            )
        )
        box.append(hero)

        open_btn = button(
            "Open GOG Sign-In in Browser",
            lambda: open_uri(self, self._login_url),
            icon="external-link-symbolic",
            styles=("suggested-action", "pill"),
        )
        open_btn.set_halign(Gtk.Align.CENTER)
        box.append(open_btn)

        self.code_entry = Adw.EntryRow(title="Paste redirect URL after signing in")
        self.code_entry.connect("entry-activated", lambda *_: self._on_manual_submit())

        self.error_label = Gtk.Label(
            label="",
            wrap=True,
            xalign=0,
            css_classes=["error", "caption"],
            visible=False,
        )

        step2 = group(
            "Finish Signing In",
            "After signing in on GOG, your browser will land on a blank page starting with "
            "embed.gog.com/on_login_success. Copy the full address from your browser's "
            "address bar and paste it below.",
            self.code_entry,
        )
        box.append(step2)
        box.append(self.error_label)

        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8, halign=Gtk.Align.END)
        actions.append(button("Cancel", self.close))
        actions.append(
            button("Complete Sign-In", self._on_manual_submit, styles=("suggested-action",))
        )
        box.append(actions)

        clamp.set_child(box)
        scroll.set_child(clamp)
        self.stack.add_named(scroll, "browser")

    def _build_status_page(self) -> None:
        self.status_page = Adw.StatusPage()
        self.stack.add_named(self.status_page, "status")

    def _on_manual_submit(self) -> None:
        code = extract_auth_code(self.code_entry.get_text())
        if not code:
            self.error_label.set_text(
                "Could not find a login code in that URL. Copy the full address from your browser."
            )
            self.error_label.set_visible(True)
            return
        self.error_label.set_visible(False)
        self._exchange(code)

    def _exchange(self, code: str) -> None:
        self._submitted = True
        self.status_page.set_icon_name("emblem-synchronizing-symbolic")
        self.status_page.set_title("Signing In to GOG…")
        self.status_page.set_description("Exchanging your authorization code.")
        self.status_page.set_child(Adw.Spinner())
        self.stack.set_visible_child_name("status")

        def worker() -> None:
            try:
                tokens = exchange_code(code)
            except GogAuthError as exc:
                GLib.idle_add(self._on_exchange_failed, str(exc))
                return
            GLib.idle_add(self._on_exchange_done, tokens)

        threading.Thread(target=worker, daemon=True).start()

    def _on_exchange_failed(self, message: str) -> bool:
        self._submitted = False
        self.status_page.set_icon_name("dialog-warning-symbolic")
        self.status_page.set_title("Sign-In Failed")
        self.status_page.set_description(esc(message))
        retry = button(
            "Try Again",
            lambda: self.stack.set_visible_child_name("browser"),
            styles=("suggested-action", "pill"),
        )
        retry.set_halign(Gtk.Align.CENTER)
        self.status_page.set_child(retry)
        return False

    def _on_exchange_done(self, tokens: GogTokens) -> bool:
        who = f"Signed in as {tokens.username}." if tokens.username else "Your GOG account is connected."
        self.status_page.set_icon_name("object-select-symbolic")
        self.status_page.set_title("You’re Signed In")
        self.status_page.set_description(esc(who))
        done_btn = button("Continue", self.close, styles=("suggested-action", "pill"))
        done_btn.set_halign(Gtk.Align.CENTER)
        self.status_page.set_child(done_btn)
        if self.on_success:
            self.on_success(tokens)
        return False
