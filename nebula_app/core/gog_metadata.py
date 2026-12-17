"""GOG store product metadata fetcher and disk cache."""
from __future__ import annotations

import html
import json
import re
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .config import cache_dir

USER_AGENT = "Nebula/0.1 (Linux)"


@dataclass
class StoreMetadata:
    product_id: int
    title: str = ""
    summary: str = ""
    release_date: str = ""
    store_url: str = ""
    languages: list[str] = field(default_factory=list)
    background_url: str = ""
    screenshot_urls: list[str] = field(default_factory=list)


def _strip_html(raw: str) -> str:
    if not raw:
        return ""
    text = re.sub(r"<\s*br\s*/?\s*>", "\n", raw, flags=re.IGNORECASE)
    text = re.sub(r"</\s*(p|div|li|h[1-6])\s*>", "\n\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text)
    lines = [line.strip() for line in text.splitlines()]
    cleaned = "\n".join(lines)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()
    return cleaned


def _metadata_cache_path(product_id: int) -> Path:
    d = cache_dir() / "metadata"
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{product_id}.json"


def _parse_product_payload(product_id: int, data: dict[str, Any]) -> StoreMetadata:
    desc = data.get("description") or {}
    lead = str(desc.get("lead") or "")
    full = str(desc.get("full") or "")
    summary = _strip_html(lead) or _strip_html(full)
    if len(summary) > 1200:
        summary = summary[:1200].rsplit(" ", 1)[0] + "…"

    rel = str(data.get("release_date") or "")
    if "T" in rel:
        rel = rel.split("T", 1)[0]

    links = data.get("links") or {}
    store_url = str(links.get("product_card") or "")

    langs_dict = data.get("languages") or {}
    languages = sorted(str(v) for v in langs_dict.values()) if isinstance(langs_dict, dict) else []

    images = data.get("images") or {}
    bg = str(images.get("background") or "")
    if bg.startswith("//"):
        bg = "https:" + bg

    screenshot_urls: list[str] = []
    for shot in (data.get("screenshots") or [])[:6]:
        if not isinstance(shot, dict):
            continue
        url = ""
        for fm in shot.get("formatted_images") or []:
            if isinstance(fm, dict) and fm.get("image_url"):
                url = str(fm["image_url"])
                if "ggvgm" in str(fm.get("formatter_name") or "") or "_600" in url:
                    break
        if not url and shot.get("formatter_template_url"):
            url = str(shot["formatter_template_url"]).replace("{formatter}", "ggvgm")
        if url.startswith("//"):
            url = "https:" + url
        if url:
            screenshot_urls.append(url)

    return StoreMetadata(
        product_id=product_id,
        title=str(data.get("title") or ""),
        summary=summary,
        release_date=rel,
        store_url=store_url,
        languages=languages,
        background_url=bg,
        screenshot_urls=screenshot_urls,
    )


def fetch_store_metadata(product_id: int, force_refresh: bool = False) -> StoreMetadata | None:
    """Fetches and caches GOG public store metadata for product_id."""
    if not product_id:
        return None
    cache_file = _metadata_cache_path(product_id)
    if not force_refresh and cache_file.is_file():
        try:
            cached = json.loads(cache_file.read_text(encoding="utf-8"))
            if isinstance(cached, dict):
                return _parse_product_payload(product_id, cached)
        except (OSError, ValueError):
            pass

    url = f"https://api.gog.com/products/{product_id}?expand=description,screenshots"
    req = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        if isinstance(data, dict):
            cache_file.write_text(json.dumps(data), encoding="utf-8")
            return _parse_product_payload(product_id, data)
    except Exception:
        return None
    return None


def fetch_cached_screenshot(product_id: int, index: int, url: str) -> Path | None:
    """Downloads and caches a GOG store screenshot thumbnail."""
    if not url:
        return None
    d = cache_dir() / "screenshots"
    d.mkdir(parents=True, exist_ok=True)
    dest = d / f"{product_id}_{index}.jpg"
    if dest.is_file():
        return dest
    try:
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=12) as resp:
            dest.write_bytes(resp.read())
        return dest
    except Exception:
        return None
