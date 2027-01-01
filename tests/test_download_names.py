"""Remote filenames must be safe on every supported filesystem."""
import unittest

from nebula_app.core.download_names import safe_download_name


class DownloadNameTests(unittest.TestCase):
    def test_portable_names_and_path_components(self):
        cases = {
            "setup_game.exe": "setup_game.exe",
            "folder%2Fsetup_game.exe": "setup_game.exe",
            "folder\\setup.sh": "setup.sh",
            "my%20game.bin": "my game.bin",
            "café.dmg": "café.dmg",
            "../CON.txt": "fallback.bin",
            "LPT¹.zip": "fallback.bin",
            "game.exe:stream": "fallback.bin",
            "D:escape.exe": "fallback.bin",
            "bad%00name.exe": "fallback.bin",
            "bad%7fname": "fallback.bin",
            "file.": "fallback.bin",
            "..": "fallback.bin",
            "": "fallback.bin",
            "a" * 201: "fallback.bin",
        }
        for raw, expected in cases.items():
            with self.subTest(raw=raw):
                self.assertEqual(safe_download_name(raw, "fallback.bin"), expected)
