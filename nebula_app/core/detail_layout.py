"""Game page hierarchy and dimensions shared with the native UI contracts."""

import json
from pathlib import Path

_catalog = json.loads(Path(__file__).with_name("ui_catalog.json").read_text(encoding="utf-8"))
if _catalog["schemaVersion"] != 1:
    raise ValueError("Unsupported UI catalog version")
_detail = _catalog["gameDetail"]
HERO_ACTIONS = tuple(_catalog["heroActions"])
CLOUD_ACTIONS = tuple(_catalog["cloudActions"])
PREFERENCE_SECTIONS = tuple(_catalog["preferenceSections"])
PREFERENCE_TITLES = {section["id"]: section["label"] for section in PREFERENCE_SECTIONS}
THEME_OPTIONS = tuple(_catalog["themeOptions"])
THEME_IDS = tuple(option["id"] for option in THEME_OPTIONS)
LIBRARY_VIEWS = tuple(_catalog["libraryViews"])
LIBRARY_NAVIGATION = tuple(_catalog["libraryNavigation"])
LIBRARY_VIEW_IDS = tuple(view["id"] for view in LIBRARY_VIEWS)


def visible_hero_actions(*, installed: bool, has_folder: bool, can_install: bool):
    states = {"installed": installed, "installedFolder": installed and has_folder,
              "installable": not installed and can_install}
    return tuple(action for action in HERO_ACTIONS if states.get(action["when"], False))


def valid_library_view(mode: str) -> str:
    """Return the catalog default for unknown or obsolete saved view IDs."""
    return mode if mode in LIBRARY_VIEW_IDS else LIBRARY_VIEW_IDS[0]
SECTION_ORDER = tuple(_detail["sections"])
_metrics = _detail["metrics"]
CONTENT_WIDTH = _metrics["contentWidth"]
PAGE_PADDING = _metrics["pagePadding"]
SECTION_SPACING = _metrics["sectionSpacing"]
HERO_HEIGHT = _metrics["heroHeight"]
MEDIA_WIDTH = _metrics["mediaWidth"]
MEDIA_HEIGHT = _metrics["mediaHeight"]
INLINE_SECTIONS = frozenset(_detail["inlineSections"])


def section_expanded(section: str) -> bool:
    """Native disclosure rows start open when the shared page shows content inline."""
    if section not in SECTION_ORDER:
        raise ValueError(f"Unknown game detail section: {section}")
    return section in INLINE_SECTIONS
TRAILER_REFERER = "https://io.github.coreydwillis.nebula/"


def section_rank(section: str) -> int:
    return SECTION_ORDER.index(section)
