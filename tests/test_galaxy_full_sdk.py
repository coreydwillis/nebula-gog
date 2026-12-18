"""Tests for extended GOG Galaxy SDK features:
- Friend invitations, rich presence, user status, and direct chat (IFriends / IChat)
- Achievement rarity labels & friend comparison (IStats)
- Desktop notification diffing (IUtils)
- DLC & game language management + goggame-*.info sync (IApps)
- Galaxy v2 depot manifest parsing, MD5 delta planning, and path-traversal security
"""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path

from nebula_app.core.achievements import Achievement, compare_achievement_lists
from nebula_app.core.dlc_manager import (
    detect_game_language,
    detect_installed_dlcs,
    language_to_code,
    record_dlc_installed,
    set_game_language,
)
from nebula_app.core.galaxy_depot import (
    DepotChunk,
    DepotFile,
    _build_chunk_url,
    _require_https,
    _safe_depot_target,
    parse_build_depots,
    parse_depot_manifest,
    plan_depot_delta,
)
from nebula_app.core.galaxy_social import (
    FriendInfo,
    FriendInvitation,
    parse_chat_messages,
    parse_friend_invitations,
    parse_friends_and_presence,
)
from nebula_app.core.notifications import PresenceNotifier


class ExtendedGalaxySdkTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self._old_cfg = os.environ.get("XDG_CONFIG_HOME")
        os.environ["XDG_CONFIG_HOME"] = self._tmp.name

    def tearDown(self) -> None:
        if self._old_cfg is None:
            os.environ.pop("XDG_CONFIG_HOME", None)
        else:
            os.environ["XDG_CONFIG_HOME"] = self._old_cfg
        self._tmp.cleanup()

    def test_friends_rich_presence_and_invitations(self) -> None:
        friends = parse_friends_and_presence(
            {"items": [{"friend_id": "10", "username": "Raz"}]},
            presence_raw={
                "items": [
                    {
                        "user_id": "10",
                        "status": "online",
                        "data": {"game_title": "Psychonauts", "status": "Whispering Rock"},
                    }
                ]
            },
        )
        self.assertEqual(len(friends), 1)
        self.assertEqual(friends[0].game_title, "Psychonauts")
        self.assertEqual(friends[0].presence_text, "Whispering Rock")

        invs = parse_friend_invitations(
            {"items": [{"id": "inv1", "sender_id": "22", "date_created": "2026-12-17T10:00:00Z"}]},
            direction="incoming",
            users_raw={"items": [{"id": "22", "username": "Sasha"}]},
        )
        self.assertEqual(len(invs), 1)
        self.assertEqual(invs[0].username, "Sasha")
        self.assertEqual(invs[0].date_created, "2026-12-17")

    def test_chat_messages_ordering(self) -> None:
        msgs = parse_chat_messages(
            {
                "items": [
                    {"id": "2", "sender_id": "99", "body": "Ready?", "date_created": "2026-12-17T12:01:00Z"},
                    {"id": "1", "sender_id": "42", "body": "Hey!", "date_created": "2026-12-17T12:00:00Z"},
                ]
            },
            my_user_id="42",
            my_username="Me",
            friend_name="Milla",
        )
        self.assertEqual([m.body for m in msgs], ["Hey!", "Ready?"])
        self.assertTrue(msgs[0].is_mine)
        self.assertFalse(msgs[1].is_mine)
        self.assertEqual(msgs[1].sender_name, "Milla")

    def test_achievement_rarity_and_friend_comparison(self) -> None:
        a1 = Achievement(key="k1", name="Ultra", description="", unlocked=True, date_unlocked="2026-01-01", rarity=2.3)
        a2 = Achievement(key="k2", name="Common", description="", unlocked=False, rarity=65.0)
        self.assertIn("Ultra Rare", a1.rarity_label)
        self.assertIn("Common", a2.rarity_label)

        friend_a1 = Achievement(key="k1", name="Ultra", description="", unlocked=False, rarity=2.3)
        friend_a2 = Achievement(key="k2", name="Common", description="", unlocked=True, date_unlocked="2026-02-02", rarity=65.0)
        cmp_rows = compare_achievement_lists([a1, a2], [friend_a1, friend_a2])
        self.assertEqual(len(cmp_rows), 2)
        by_key = {r.key: r for r in cmp_rows}
        self.assertTrue(by_key["k1"].mine_unlocked)
        self.assertFalse(by_key["k1"].friend_unlocked)
        self.assertFalse(by_key["k2"].mine_unlocked)
        self.assertTrue(by_key["k2"].friend_unlocked)

    def test_presence_notifier_diffs_events(self) -> None:
        notifier = PresenceNotifier()
        f_off = FriendInfo(user_id="1", username="Ford", status="offline")
        # Initial snapshot emits nothing
        self.assertEqual(notifier.diff_events([f_off], []), [])

        # Friend comes online + new incoming invite
        f_on = FriendInfo(user_id="1", username="Ford", status="online")
        inv = FriendInvitation(invitation_id="i1", user_id="2", username="Lili", direction="incoming")
        events = notifier.diff_events([f_on], [inv])
        self.assertEqual(len(events), 2)
        self.assertIn("online", events[0][1].lower())
        self.assertIn("Lili", events[1][1])

        # Friend starts playing a game
        f_play = FriendInfo(user_id="1", username="Ford", status="online", game_title="Psychonauts")
        events2 = notifier.diff_events([f_play], [inv])
        self.assertEqual(len(events2), 1)
        self.assertIn("Psychonauts", events2[0][1])

    def test_dlc_and_language_sync_with_goggame_info(self) -> None:
        game_dir = Path(self._tmp.name) / "game_install"
        game_dir.mkdir()
        info_path = game_dir / "goggame-1207658924.info"
        info_path.write_text(json.dumps({"gameId": "1207658924", "playTasks": [{"path": "game.exe"}]}), encoding="utf-8")

        ok, msg = set_game_language(game_dir, 1207658924, "French")
        self.assertTrue(ok, msg)
        self.assertEqual(detect_game_language(game_dir, 1207658924), "French")
        updated = json.loads(info_path.read_text(encoding="utf-8"))
        self.assertEqual(updated["languages"], [language_to_code("French")])
        self.assertEqual(updated["playTasks"], [{"path": "game.exe"}])

        record_dlc_installed(1207658924, "Soundtrack Pack", installed=True)
        dlcs = detect_installed_dlcs(game_dir, 1207658924)
        self.assertIn("soundtrack pack", dlcs)

    def test_galaxy_depot_parsing_delta_and_security(self) -> None:
        build_meta = {
            "depots": [
                {"manifest": "aabbccdd", "productId": "100", "languages": ["*"]},
                {"manifest": "11223344", "productId": "100", "languages": ["fr-FR"]},
                {"manifest": "99887766", "productId": "999", "languages": ["*"]},
            ]
        }
        self.assertEqual(parse_build_depots(build_meta, 100, "English"), ["aabbccdd"])
        self.assertEqual(parse_build_depots(build_meta, 100, "French"), ["aabbccdd", "11223344"])

        game_dir = Path(self._tmp.name) / "depot_game"
        game_dir.mkdir()
        unchanged = game_dir / "data.bin"
        unchanged.write_bytes(b"hello world")
        unchanged_md5 = hashlib.md5(b"hello world").hexdigest()

        manifest = {
            "depot": {
                "items": [
                    {
                        "type": "DepotFile",
                        "path": "data.bin",
                        "md5": unchanged_md5,
                        "chunks": [{"compressedMd5": "aaaa", "md5": unchanged_md5, "compressedSize": 10, "size": 11}],
                    },
                    {
                        "type": "DepotFile",
                        "path": "bin/game.x86",
                        "md5": "deadbeef",
                        "flags": ["executable"],
                        "chunks": [{"compressedMd5": "bbbb", "md5": "deadbeef", "compressedSize": 50, "size": 100}],
                    },
                ]
            }
        }
        files = parse_depot_manifest(manifest)
        self.assertEqual(len(files), 2)
        self.assertTrue(files[1].is_executable)

        plan = plan_depot_delta(game_dir, files)
        self.assertEqual(plan.files_skipped, 1)
        self.assertEqual(len(plan.files_to_update), 1)
        self.assertEqual(plan.files_to_update[0].path, "bin/game.x86")
        self.assertEqual(plan.bytes_to_download, 50)

        # Security: reject traversal & non-HTTPS URLs
        for bad_path in ("../escape.txt", "/etc/passwd", "a/../../evil.sh", "C:\\Windows\\win.ini"):
            with self.assertRaises(ValueError):
                _safe_depot_target(game_dir, bad_path)
        with self.assertRaises(ValueError):
            _require_https("http://cdn.gog.com/chunk")

        url = _build_chunk_url(
            {
                "urls": [
                    {
                        "url_format": "https://cdn.gog.com{path}?token={token}",
                        "parameters": {"path": "/content-system/v2/store", "token": "xyz"},
                    }
                ]
            },
            "abcdef1234",
        )
        self.assertEqual(url, "https://cdn.gog.com/content-system/v2/store/ab/cd/abcdef1234?token=xyz")


if __name__ == "__main__":
    unittest.main()
