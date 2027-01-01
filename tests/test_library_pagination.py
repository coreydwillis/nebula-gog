"""GOG library refresh must not cache incomplete or endlessly repeating pages."""
import unittest
from unittest.mock import patch

from nebula_app.core.gog_auth import GogAuthError, GogTokens, fetch_owned_games


class LibraryPaginationTests(unittest.TestCase):
    def setUp(self):
        self.tokens = GogTokens("test", "refresh", 9999999999.0)

    def fetch(self, pages):
        with patch("nebula_app.core.gog_auth._http_json", side_effect=pages) as request:
            result = fetch_owned_games(self.tokens)
            return result, request.call_count

    def test_deduplicates_overlapping_pages(self):
        games, calls = self.fetch([
            {"totalPages": 2, "products": [{"id": 1, "title": "A"}, {"id": 2, "title": "B"}]},
            {"totalPages": 2, "products": [{"id": 2, "title": "B"}, {"id": 3, "title": "C"}]},
        ])
        self.assertEqual([g.product_id for g in games], [1, 2, 3])
        self.assertEqual(calls, 2)

    def test_repeated_or_empty_later_page_fails_entire_refresh(self):
        first = {"totalPages": 2, "products": [{"id": 1, "title": "A"}]}
        for second in (first, {"totalPages": 2, "products": []}):
            with self.subTest(second=second), self.assertRaises(GogAuthError):
                self.fetch([first, second])

    def test_invalid_page_or_count_fails_before_more_requests(self):
        for page in (None, {}, {"products": {}}, {"products": [], "totalPages": "bad"},
                     {"products": [], "totalPages": 10001}, {"products": [], "totalPages": -1}):
            with self.subTest(page=page), self.assertRaises(GogAuthError):
                self.fetch([page])

    def test_empty_library_and_missing_count_are_supported(self):
        games, calls = self.fetch([{"totalPages": 0, "products": []}])
        self.assertEqual((games, calls), ([], 1))
        games, calls = self.fetch([{"products": [{"id": 1, "title": "A"}]}])
        self.assertEqual((len(games), calls), (1, 1))

    def test_invalid_product_fields_do_not_crash(self):
        games, _ = self.fetch([{"products": [{"id": "bad", "title": "Bad"},
                                            {"id": 1, "title": "A", "worksOn": "bad"}]}])
        self.assertEqual([g.product_id for g in games], [1])


if __name__ == "__main__":
    unittest.main()
