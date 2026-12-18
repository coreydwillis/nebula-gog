"""Cross-platform parity guard tests for Linux, macOS, and Windows frontends.

Ensures all three platforms stay in sync on:
- Shared GOG OAuth2 contract (single source of truth in nebula_app.core.gog_auth / cli_bridge)
- Embedded webview sign-in (WebKit on Linux, WKWebView on macOS, WebView2 on Windows)
- Core feature bridge commands used across macOS and Windows
"""
from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class TestPlatformParity(unittest.TestCase):
    def test_embedded_webview_login_on_all_three_platforms(self) -> None:
        linux_login = (ROOT / "nebula_app" / "ui" / "login_dialog.py").read_text(encoding="utf-8")
        macos_login = (ROOT / "platforms" / "macos" / "Sources" / "GogLoginView.swift").read_text(encoding="utf-8")
        windows_login = (ROOT / "platforms" / "windows" / "GogLoginWindow.cs").read_text(encoding="utf-8")

        self.assertIn("WebKit.WebView", linux_login)
        self.assertIn("SUCCESS_PREFIX", linux_login)

        self.assertIn("WKWebView", macos_login)
        self.assertIn("successPrefix", macos_login)

        self.assertIn("WebView2", windows_login)
        self.assertIn("_successPrefix", windows_login)

    def test_native_frontends_do_not_hardcode_gog_api_endpoints(self) -> None:
        native_files = list((ROOT / "platforms" / "macos" / "Sources").glob("*.swift")) + list(
            (ROOT / "platforms" / "windows").glob("*.cs")
        )
        self.assertTrue(native_files)
        for path in native_files:
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("auth.gog.com", text, f"{path.name} must get login URL from cli_bridge")
            self.assertNotIn("token.gog.com", text, f"{path.name} must exchange tokens via cli_bridge")
            self.assertNotIn("api.gog.com", text, f"{path.name} must call GOG API via cli_bridge")

    def test_core_bridge_commands_wired_on_macos_and_windows(self) -> None:
        macos_src = "\n".join(
            p.read_text(encoding="utf-8")
            for p in (ROOT / "platforms" / "macos" / "Sources").glob("*.swift")
        )
        windows_src = "\n".join(
            p.read_text(encoding="utf-8")
            for p in (ROOT / "platforms" / "windows").glob("*.cs")
        )
        required_cmds = [
            "auth-status",
            "login-url",
            "exchange-code",
            "sign-out",
            "library",
            "game-details",
            "resolve-download",
            "cloud-sync",
            "tag",
            "saved-view",
            "set-meta",
            "verify",
            "steam-shortcut",
            "launch",
            "backup-export",
            "backup-import",
            "config-set",
            "check-update",
            "apply-update",
            "friends",
            "pin-build",
            "comet-status",
            "comet-install",
            "account-switch",
            "account-remove",
            "friend-invitations",
            "friend-search",
            "friend-action",
            "set-status",
            "chat-history",
            "chat-send",
            "game-dlcs",
            "set-game-language",
            "download-dlc",
            "compare-achievements",
            "install-galaxy-build",
            "sync-folder",
            "sync-gog-tags",
            "bulk-scan-installers",
            "resolve-download",
            "clear-achievement",
            "leaderboard-entries",
            "cloud-quota",
            "cloud-conflicts",
            "block-user",
            "blocked-users",
            "unblock-user",
            "send-game-invite",
            "install-dosbox-staging",
        ]
        for cmd in required_cmds:
            self.assertIn(f'"{cmd}"', macos_src, f"macOS missing bridge command: {cmd}")
            self.assertIn(f'"{cmd}"', windows_src, f"Windows missing bridge command: {cmd}")

    def test_all_core_relative_and_lazy_imports_resolve(self) -> None:
        import ast
        import importlib

        broken: list[str] = []
        for path in sorted((ROOT / "nebula_app").rglob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            rel_parts = list(path.relative_to(ROOT).with_suffix("").parts[:-1])
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and node.level > 0:
                    base = rel_parts[: len(rel_parts) - (node.level - 1)]
                    mod_name = ".".join(base + ([node.module] if node.module else []))
                    if ".ui." in mod_name or mod_name.endswith(".ui"):
                        continue
                    mod = importlib.import_module(mod_name)
                    for alias in node.names:
                        if alias.name != "*" and not hasattr(mod, alias.name):
                            broken.append(f"{path.name}:{node.lineno} -> {mod_name}.{alias.name}")
        self.assertEqual(broken, [], f"Broken core imports found: {broken}")

    def test_no_em_dashes_in_app_or_docs(self) -> None:
        offenders: list[str] = []
        roots = [ROOT / "nebula_app", ROOT / "platforms", ROOT / "packaging", ROOT / "docs"]
        targets: list[Path] = list(ROOT.glob("*.md"))
        for r in roots:
            if r.is_dir():
                targets.extend(p for p in r.rglob("*") if p.is_file() and "__pycache__" not in p.parts)
        for path in sorted(targets):
            if path.suffix not in (".py", ".swift", ".cs", ".xaml", ".md", ".xml", ".json", ".css", ".sh", ".ps1", ".in", ".desktop"):
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            if "\u2014" in text:
                offenders.append(str(path.relative_to(ROOT)))
        self.assertEqual(offenders, [], f"Em dashes found in: {offenders}")


if __name__ == "__main__":
    unittest.main()
