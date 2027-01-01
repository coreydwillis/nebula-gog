"""Game page hierarchy and dimensions shared with the native UI contracts."""

import json
from pathlib import Path

_catalog = json.loads(Path(__file__).with_name("ui_catalog.json").read_text(encoding="utf-8"))
if _catalog["schemaVersion"] != 1:
    raise ValueError("Unsupported UI catalog version")
_detail = _catalog["gameDetail"]
SECTION_ORDER = tuple(_detail["sections"])
_metrics = _detail["metrics"]
CONTENT_WIDTH = _metrics["contentWidth"]
PAGE_PADDING = _metrics["pagePadding"]
SECTION_SPACING = _metrics["sectionSpacing"]
HERO_HEIGHT = _metrics["heroHeight"]
MEDIA_WIDTH = _metrics["mediaWidth"]
MEDIA_HEIGHT = _metrics["mediaHeight"]
TRAILER_REFERER = "https://io.github.coreydwillis.nebula/"


def section_rank(section: str) -> int:
    return SECTION_ORDER.index(section)
