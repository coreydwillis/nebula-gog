import importlib.util
from pathlib import Path
import tempfile
import unittest

spec = importlib.util.spec_from_file_location(
    "check_parity", Path(__file__).resolve().parents[2] / "scripts" / "check_parity.py"
)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class CheckerTests(unittest.TestCase):
    def test_missing_evidence_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "ui.txt").write_text("Open Library", encoding="utf-8")
            manifest = {"features": {"library": {
                "linux": [["ui.txt", "Library"]],
                "macos": [["ui.txt", "Absent"]],
            }}}
            errors, results = module.check(root, manifest)
            self.assertEqual(len(results), 1)
            self.assertEqual(len(errors), 2)

    def test_missing_file_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            manifest = {"features": {"page": {
                platform: [["missing", "page"]] for platform in module.PLATFORMS
            }}}
            errors, _ = module.check(Path(tmp), manifest)
            self.assertEqual(len(errors), 3)

    def test_invalid_evidence_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            manifest = {"features": {"page": {
                platform: [["../outside", "token"], ["file", ""]]
                for platform in module.PLATFORMS
            }}}
            errors, _ = module.check(Path(tmp), manifest)
            self.assertEqual(len(errors), 6)
