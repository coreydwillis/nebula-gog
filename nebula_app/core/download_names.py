"""Portable filenames for downloads received from remote servers."""
from __future__ import annotations

import re
import unicodedata
import urllib.parse

_RESERVED = re.compile(r"^(CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])$", re.IGNORECASE)
_INVALID = re.compile(r'[<>:"|?*\x00-\x1f\x7f]')


def safe_download_name(raw: str, fallback: str = "download.bin") -> str:
    """Return a single portable path component, or a trusted fallback."""
    name = urllib.parse.unquote(raw or "").replace("\\", "/").rsplit("/", 1)[-1].strip(" ")
    if (not name or name in (".", "..") or name.endswith((".", " "))
            or _INVALID.search(name) or any(unicodedata.category(c) in ("Cc", "Cs") for c in name)
            or _RESERVED.fullmatch(name.split(".", 1)[0].rstrip(" "))
            or len(name.encode("utf-8")) > 200):
        return fallback
    return name
