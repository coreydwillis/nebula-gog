"""Validate catalog changes before native renderers are generated."""
import copy
import json
import unittest
from pathlib import Path

from scripts.generate_ui_catalog import validate_renderer_ids

CATALOG = Path(__file__).resolve().parents[1] / "nebula_app/core/ui_catalog.json"


class TestCatalogRenderers(unittest.TestCase):
    def setUp(self):
        self.catalog = json.loads(CATALOG.read_text(encoding="utf-8"))

    def test_reordering_is_supported(self):
        self.catalog["gameDetail"]["sections"].reverse()
        self.catalog["preferenceSections"].reverse()
        validate_renderer_ids(self.catalog)

    def test_unknown_missing_and_duplicate_sections_are_rejected(self):
        for change in (lambda s: s.append("unknown"), lambda s: s.pop(),
                       lambda s: s.append(s[0])):
            with self.subTest(change=change):
                catalog = copy.deepcopy(self.catalog)
                change(catalog["gameDetail"]["sections"])
                with self.assertRaises(ValueError):
                    validate_renderer_ids(catalog)

    def test_unsupported_preference_platform_and_missing_metric_are_rejected(self):
        self.catalog["preferenceSections"][0]["platforms"].append("unknown")
        with self.assertRaises(ValueError):
            validate_renderer_ids(self.catalog)
        self.catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
        del self.catalog["gameDetail"]["metrics"]["heroHeight"]
        with self.assertRaises(ValueError):
            validate_renderer_ids(self.catalog)

    def test_unknown_preference_is_rejected(self):
        self.catalog["preferenceSections"].append(
            {"id": "unknown", "label": "Unknown", "platforms": ["linux"]})
        with self.assertRaises(ValueError):
            validate_renderer_ids(self.catalog)
