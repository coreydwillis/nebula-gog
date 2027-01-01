"""Cross-frontend game page contract and native GTK asynchronous layout checks."""
from __future__ import annotations

import os
import json
import re
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest import mock

from nebula_app.core.detail_layout import SECTION_ORDER, TRAILER_REFERER, section_rank, section_expanded

ROOT = Path(__file__).resolve().parents[1]


class TestDetailContract(unittest.TestCase):
    def test_inline_sections_follow_catalog(self):
        for section in ("dlc", "achievements", "stats", "reviews"):
            self.assertTrue(section_expanded(section))
        self.assertFalse(section_expanded("builds"))
        with self.assertRaises(ValueError):
            section_expanded("unknown")

    def test_native_section_order_matches_shared_contract(self):
        import subprocess
        import sys
        subprocess.run([sys.executable, str(ROOT / "scripts/generate_ui_catalog.py"), "--check"], check=True)
        windows = (ROOT / "platforms/windows/GameDetailLayout.cs").read_text(encoding="utf-8")
        self.assertIn("UiCatalog.GameDetailSections", windows)
        mac = (ROOT / "platforms/macos/Sources/NebulaApp.swift").read_text(encoding="utf-8")
        self.assertIn("ForEach(UiCatalog.gameDetailSections", mac)
        self.assertEqual(set(re.findall(r'^        case "([a-z]+)":', mac.split("private func detailSection(", 1)[1].split("var body: some View", 1)[0], re.M)), set(SECTION_ORDER))
        for earlier, later in (("about", "cloud"), ("achievements", "tags"), ("installation", "personal")):
            self.assertLess(section_rank(earlier), section_rank(later))

    def test_each_trailer_webview_supplies_app_identity(self):
        windows = (ROOT / "platforms/windows/MainWindow.xaml.cs").read_text(encoding="utf-8")
        mac = (ROOT / "platforms/macos/Sources/TrailerPlayerView.swift").read_text(encoding="utf-8")
        linux = (ROOT / "nebula_app/ui/game_detail.py").read_text(encoding="utf-8")
        self.assertIn(f"Referer: {TRAILER_REFERER}", windows)
        self.assertIn("NavigateWithWebResourceRequest(request)", windows)
        self.assertIn(f'setValue("{TRAILER_REFERER}", forHTTPHeaderField: "Referer")', mac)
        self.assertIn('replace("Referer", TRAILER_REFERER)', linux)
        self.assertIn("wv.load_request(request)", linux)


@unittest.skipUnless(os.environ.get("NEBULA_TEST_GTK_DETAIL") == "1", "Run in the GTK UI CI environment")
class TestNativeGtkDetail(unittest.TestCase):
    def test_async_sections_keep_order_and_hide_empty_content(self):
        import gi
        gi.require_version("Gtk", "4.0")
        gi.require_version("Adw", "1")
        from gi.repository import Adw, Gtk, GLib
        from nebula_app.ui.game_detail import GameDetailView
        from nebula_app.core.library import GameEntry
        from nebula_app.core.gog_metadata import StoreMetadata
        from nebula_app.core.achievements import Achievement
        from nebula_app.core.galaxy_social import GameStat, GameReviewsSummary

        Adw.init()
        with tempfile.TemporaryDirectory() as folder, ExitStack() as patches:
            patches.enter_context(mock.patch.dict(os.environ, {
                "XDG_CONFIG_HOME": folder, "XDG_DATA_HOME": folder, "XDG_CACHE_HOME": folder,
            }))
            patches.enter_context(mock.patch("nebula_app.ui.game_detail.threading.Thread"))
            for method in ("_load_store_metadata_async", "_load_dlcs_async", "_load_achievements_async",
                           "_load_stats_and_reviews_async", "_load_builds_async"):
                patches.enter_context(mock.patch.object(GameDetailView, method))
            window = Adw.Window(title="Nebula Game Detail Preview", default_width=1040, default_height=900)
            view = GameDetailView(window, lambda *_: None, lambda: None, lambda *_: None)
            window.set_content(view)
            fixture = json.loads((ROOT / "parity/fixtures/game-detail.json").read_text(encoding="utf-8"))
            game_fields = dict(fixture["game"])
            # GTK stores playtime as seconds; native previews also use the display text.
            game_fields.pop("playtime_text")
            view.show_game(GameEntry(**game_fields))

            def children():
                out = []
                child = view.body.get_first_child()
                while child is not None:
                    out.append(child)
                    child = child.get_next_sibling()
                return out

            self.assertFalse(view.store_box.get_visible())
            self.assertFalse(view.achievements_box.get_visible())
            # Complete later sections before earlier ones, just as independent API requests can.
            view._render_reviews(GameReviewsSummary(fixture["details"]["reviews"]["average_rating"], fixture["details"]["reviews"]["review_count"]), view._load_gen)
            view._render_stats_and_leaderboards([GameStat(fixture["details"]["stats"][0]["name"], "int", fixture["details"]["stats"][0]["value"])], [], view._load_gen)
            view._render_achievements(1, [Achievement(**fixture["details"]["achievements"][0])], view._load_gen)
            view._render_dlcs_and_language(view.entry, {
                "available_languages": fixture["dlcs"]["available_languages"], "current_language": fixture["dlcs"]["current_language"],
                "dlcs": fixture["dlcs"]["dlcs"],
            }, view._load_gen)
            view._render_store_metadata(StoreMetadata(1, summary=fixture["details"]["store"]["summary"]), view._load_gen)
            ids = [child._detail_section for child in children()]
            self.assertEqual(ids, sorted(ids, key=section_rank))
            visible = [child._detail_section for child in children() if child.get_visible()]
            self.assertLess(visible.index("about"), visible.index("cloud"))
            self.assertLess(visible.index("achievements"), visible.index("tags"))
            self.assertLess(visible.index("dlc"), visible.index("achievements"))
            self.assertTrue(view.store_box.get_visible())
            self.assertTrue(view.achievements_box.get_visible())
            def descendants(widget):
                child = widget.get_first_child()
                while child is not None:
                    yield child
                    yield from descendants(child)
                    child = child.get_next_sibling()

            for box in (view.achievements_box, view.stats_box, view.reviews_box, view.dlc_box):
                rows = [w for w in descendants(box) if isinstance(w, Adw.ExpanderRow)]
                self.assertTrue(rows)
                self.assertTrue(all(row.get_expanded() for row in rows))

            capture = os.environ.get("NEBULA_TEST_GTK_CAPTURE_DIR")
            if capture:
                import subprocess
                import time
                window.present()
                for theme, scheme in (("light", Adw.ColorScheme.FORCE_LIGHT), ("dark", Adw.ColorScheme.FORCE_DARK)):
                    Adw.StyleManager.get_default().set_color_scheme(scheme)
                    until = time.monotonic() + 0.5
                    while time.monotonic() < until:
                        while GLib.MainContext.default().iteration(False):
                            pass
                        time.sleep(0.01)
                    window_id = subprocess.check_output(["xdotool", "search", "--name", "^Nebula Game Detail Preview$"]).decode().splitlines()[-1]
                    path = Path(capture) / f"linux-detail-{theme}.png"
                    path.parent.mkdir(parents=True, exist_ok=True)
                    subprocess.run(["import", "-window", window_id, str(path)], check=True)
            window.close()
