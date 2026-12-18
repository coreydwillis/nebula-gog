"""Cross-platform native desktop notifications (GOG Galaxy IUtils equivalent).

Sends OS-native notifications when friends come online / start playing,
friend invitations arrive, or achievements unlock. Respects the user's
`enable_notifications` preference.
"""
from __future__ import annotations

import os
import shutil
import subprocess
from typing import Any

from .config import current_os, load_config
from .galaxy_social import FriendInfo, FriendInvitation


def send_desktop_notification(
    title: str,
    body: str,
    *,
    app: Any = None,
    notification_id: str = "nebula-event",
) -> bool:
    """Sends a native OS desktop notification if enabled in settings."""
    settings = load_config()
    if not settings.get("enable_notifications", True):
        return False

    clean_title = (title or "Nebula").strip()[:120]
    clean_body = (body or "").strip()[:300]
    if not clean_body:
        return False

    os_name = current_os()

    # 1. Prefer Gio.Notification when running inside GTK4/Adw on Linux
    if app is not None and os_name == "linux":
        try:
            from gi.repository import Gio  # type: ignore

            notif = Gio.Notification.new(clean_title)
            notif.set_body(clean_body)
            app.send_notification(notification_id, notif)
            return True
        except Exception:
            pass

    # 2. Linux fallback: notify-send
    if os_name == "linux":
        ns = shutil.which("notify-send")
        if ns:
            try:
                subprocess.Popen(
                    [ns, "--app-name=Nebula", clean_title, clean_body],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                return True
            except OSError:
                return False
        return False

    # 3. macOS: osascript with argv passing (no AppleScript string injection)
    if os_name == "macos":
        osa = shutil.which("osascript")
        if osa:
            try:
                subprocess.Popen(
                    [
                        osa,
                        "-e",
                        "on run argv",
                        "-e",
                        "display notification (item 2 of argv) with title (item 1 of argv)",
                        "-e",
                        "end run",
                        "--",
                        clean_title,
                        clean_body,
                    ],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                return True
            except OSError:
                return False
        return False

    # 4. Windows: PowerShell balloon notification using env vars (no injection)
    if os_name == "windows":
        ps = shutil.which("powershell") or shutil.which("pwsh")
        if ps:
            env = dict(os.environ)
            env["NEBULA_NOTIF_TITLE"] = clean_title
            env["NEBULA_NOTIF_BODY"] = clean_body
            script = (
                "Add-Type -AssemblyName System.Windows.Forms;"
                "$n = New-Object System.Windows.Forms.NotifyIcon;"
                "$n.Icon = [System.Drawing.SystemIcons]::Information;"
                "$n.BalloonTipTitle = $env:NEBULA_NOTIF_TITLE;"
                "$n.BalloonTipText = $env:NEBULA_NOTIF_BODY;"
                "$n.Visible = $true; $n.ShowBalloonTip(4000);"
                "Start-Sleep -Milliseconds 4200; $n.Dispose()"
            )
            try:
                subprocess.Popen(
                    [ps, "-NoProfile", "-WindowStyle", "Hidden", "-Command", script],
                    env=env,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                return True
            except OSError:
                return False
    return False


class PresenceNotifier:
    """Tracks friend presence & invitations across polls and emits change events."""

    def __init__(self) -> None:
        self._friends: dict[str, tuple[str, str]] = {}
        self._incoming_invites: set[str] = set()
        self._initialized = False

    def diff_events(
        self,
        friends: list[FriendInfo],
        invitations: list[FriendInvitation] | None = None,
    ) -> list[tuple[str, str]]:
        """Returns list of (title, body) notifications for newly observed events."""
        events: list[tuple[str, str]] = []
        new_friends = {f.user_id: (f.status, f.game_title) for f in friends}
        new_invites = {
            inv.user_id for inv in (invitations or []) if inv.direction == "incoming"
        }

        if self._initialized:
            for f in friends:
                prev_status, prev_game = self._friends.get(f.user_id, ("offline", ""))
                if f.game_title and f.game_title != prev_game:
                    events.append((f.username, f"Started playing {f.game_title}"))
                elif f.status == "online" and prev_status == "offline":
                    events.append((f.username, "Is now online on GOG"))
            for inv in invitations or []:
                if inv.direction == "incoming" and inv.user_id not in self._incoming_invites:
                    events.append(("GOG Friend Request", f"{inv.username} sent you a friend request"))

        self._friends = new_friends
        self._incoming_invites = new_invites
        self._initialized = True
        return events
