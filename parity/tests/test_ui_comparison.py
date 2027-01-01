"""Check capture validation and equal-scale comparison output."""
import importlib.util
from pathlib import Path
import tempfile
import unittest

HAS_PILLOW = importlib.util.find_spec("PIL") is not None


@unittest.skipUnless(HAS_PILLOW, "Pillow is required for screenshot comparisons")
class ComparisonTests(unittest.TestCase):
    def make_captures(self, root):
        from PIL import Image, ImageDraw
        from scripts.compare_ui_captures import CAPTURES, THEMES
        for _, pattern in CAPTURES:
            for theme in THEMES:
                image = Image.new("RGB", (1040, 900), "white")
                ImageDraw.Draw(image).rectangle((0, 0, 200, 100), fill="black")
                image.save(root / pattern.format(theme=theme))

    def test_comparison_and_invalid_inputs(self):
        from PIL import Image
        from scripts.compare_ui_captures import compare
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.make_captures(root)
            output = root / "sheet.png"
            compare(root, output)
            with Image.open(output) as sheet:
                self.assertGreater(sheet.width, 1400)
            path = root / "linux-detail-light.png"
            Image.new("RGB", (1040, 900), "white").save(path)
            with self.assertRaisesRegex(ValueError, "Blank capture"):
                compare(root, output)
            Image.new("RGB", (100, 100), "white").save(path)
            with self.assertRaisesRegex(ValueError, "Undersized"):
                compare(root, output)
            path.unlink()
            with self.assertRaisesRegex(ValueError, "Expected one capture"):
                compare(root, output)
