"""Unit tests for GOG Galaxy social, presence, cloud playtime, stats, leaderboards, and reviews."""
from __future__ import annotations

import unittest

from nebula_app.core.galaxy_social import (
    parse_cloud_playtime_minutes,
    parse_friends_and_presence,
    parse_game_stats,
    parse_leaderboards,
    parse_reviews_summary,
    parse_user_profile,
)


class TestGalaxySocial(unittest.TestCase):
    def test_parse_user_profile_picks_avatar(self) -> None:
        p = parse_user_profile(
            {
                "id": "42",
                "username": "razputin",
                "avatars": {"small": "https://img/s.jpg", "medium_2x": "https://img/m2x.jpg"},
            }
        )
        self.assertEqual(p.user_id, "42")
        self.assertEqual(p.username, "razputin")
        self.assertEqual(p.avatar_url, "https://img/m2x.jpg")

    def test_parse_friends_and_presence_sorts_ingame_then_online_then_offline(self) -> None:
        friends_raw = {"items": [{"friend_id": "1"}, {"friend_id": "2"}, {"friend_id": "3"}]}
        users_raw = {
            "items": [
                {"id": "1", "username": "Zed"},
                {"id": "2", "username": "Alice"},
                {"id": "3", "username": "Bob"},
            ]
        }
        presence_raw = {
            "items": [
                {"user_id": "1", "status": "offline"},
                {"user_id": "2", "status": "online"},
                {"user_id": "3", "status": "online", "data": {"game_title": "Psychonauts"}},
            ]
        }
        friends = parse_friends_and_presence(friends_raw, users_raw, presence_raw)
        self.assertEqual([f.username for f in friends], ["Bob", "Alice", "Zed"])
        self.assertEqual(friends[0].game_title, "Psychonauts")
        self.assertEqual(friends[1].status, "online")
        self.assertEqual(friends[2].status, "offline")

    def test_parse_cloud_playtime_converts_minutes_to_seconds(self) -> None:
        raw = {"items": [{"game_id": "1207658929", "time_sum": 125}, {"game_id": "99", "time_sum": 0}]}
        pt = parse_cloud_playtime_minutes(raw)
        self.assertEqual(pt, {1207658929: 7500})

    def test_parse_stats_and_leaderboards(self) -> None:
        stats = parse_game_stats({"items": [{"name": "Figments Collected", "type": "int", "value": 42}]})
        self.assertEqual(len(stats), 1)
        self.assertEqual(stats[0].name, "Figments Collected")
        self.assertEqual(stats[0].value, "42")

        lbs = parse_leaderboards(
            {
                "items": [
                    {
                        "id": "lb1",
                        "display_name": "Fastest Run",
                        "entries": [{"rank": 1, "username": "Raz", "score": 9001}],
                    }
                ]
            }
        )
        self.assertEqual(len(lbs), 1)
        self.assertEqual(lbs[0].entries[0].username, "Raz")
        self.assertEqual(lbs[0].entries[0].score, 9001)

    def test_parse_reviews_summary_normalizes_scale(self) -> None:
        rating_raw = {"value": 46, "count": 312}
        reviews_raw = {
            "items": [
                {
                    "rating": 50,
                    "reviewer": {"username": "Sasha"},
                    "content": {"title": "Classic!", "description": "Timeless platformer."},
                    "labels": ["verified_owner"],
                    "date": "2026-01-15T12:00:00Z",
                }
            ]
        }
        summary = parse_reviews_summary(rating_raw, reviews_raw)
        self.assertIsNotNone(summary)
        assert summary is not None
        self.assertAlmostEqual(summary.average_rating, 4.6)
        self.assertEqual(summary.review_count, 312)
        self.assertTrue(summary.reviews[0].verified_owner)
        self.assertEqual(summary.reviews[0].rating, 5.0)

    def test_parse_blocked_users_handles_dicts_and_ids(self) -> None:
        from nebula_app.core.galaxy_social import parse_blocked_users

        raw = {
            "items": [
                {"user_id": "101", "username": "Griefer", "avatars": {"medium": "https://img.gog.com/a.jpg"}},
                "202",
            ]
        }
        users = parse_blocked_users(raw)
        self.assertEqual(len(users), 2)
        self.assertEqual(users[0].user_id, "101")
        self.assertEqual(users[0].username, "Griefer")
        self.assertEqual(users[0].avatar_url, "https://img.gog.com/a.jpg")
        self.assertEqual(users[1].user_id, "202")


if __name__ == "__main__":
    unittest.main()
