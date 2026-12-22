"""Game page hierarchy and dimensions shared with the native UI contracts."""

SECTION_ORDER = (
    "hero", "compatibility", "about", "enhancements", "dlc", "achievements",
    "stats", "reviews", "cloud", "installation", "builds", "tags", "personal", "downloads",
)
CONTENT_WIDTH = 960
PAGE_PADDING = 24
SECTION_SPACING = 20
HERO_HEIGHT = 190
MEDIA_WIDTH = 210
MEDIA_HEIGHT = 118
TRAILER_REFERER = "https://io.github.coreydwillis.nebula/"


def section_rank(section: str) -> int:
    return SECTION_ORDER.index(section)
