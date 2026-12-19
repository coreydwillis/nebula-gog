import unittest

from nebula_app.core.gog_metadata import _parse_product_payload


class TestGogMetadataTrailers(unittest.TestCase):
    def test_parses_youtube_trailers_and_watch_urls(self):
        payload = {
            "title": "Test Game",
            "videos": [
                {
                    "video_url": "//www.youtube.com/embed/_Drp8UOsIas?wmode=opaque&rel=0",
                    "thumbnail_url": "//img.youtube.com/vi/_Drp8UOsIas/hqdefault.jpg",
                    "provider": "youtube",
                },
                {
                    "video_url": "https://www.youtube.com/embed/dQw4w9WgXcQ",
                    "thumbnail_url": "",
                    "provider": "youtube",
                },
                {
                    "video_url": "javascript:alert(1)",
                    "provider": "youtube",
                },
            ],
        }
        meta = _parse_product_payload(12345, payload)
        self.assertEqual(len(meta.videos), 2)
        self.assertEqual(meta.videos[0].video_url, "https://www.youtube.com/embed/_Drp8UOsIas?wmode=opaque&rel=0")
        self.assertEqual(meta.videos[0].watch_url, "https://www.youtube.com/watch?v=_Drp8UOsIas")
        self.assertEqual(meta.videos[0].thumbnail_url, "https://img.youtube.com/vi/_Drp8UOsIas/hqdefault.jpg")
        self.assertEqual(meta.videos[0].title, "Trailer 1")
        self.assertEqual(meta.videos[1].thumbnail_url, "https://img.youtube.com/vi/dQw4w9WgXcQ/hqdefault.jpg")
        self.assertEqual(meta.videos[1].title, "Trailer 2")


if __name__ == "__main__":
    unittest.main()
