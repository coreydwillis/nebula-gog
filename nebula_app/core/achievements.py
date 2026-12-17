"""Official GOG Galaxy Achievements API client (gameplay.gog.com)."""
from __future__ import annotations

import json
import urllib.parse
from dataclasses import dataclass
from typing import Any

from .cloud_saves import _decompress_json, _http_bytes
from .config import cache_dir
from .gog_auth import GogTokens, ensure_valid_tokens


@dataclass
class Achievement:
    key: str
    name: str
    description: str
    unlocked: bool
    date_unlocked: str = ""
    rarity: float = 0.0


def parse_achievements(payload: dict[str, Any]) -> list[Achievement]:
    """Parses gameplay.gog.com achievements JSON into Achievement objects."""
    items = payload.get("items") if isinstance(payload, dict) else None
    if not isinstance(items, list):
        return []
    out: list[Achievement] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()
        if not name:
            continue
        date_unlocked = str(item.get("date_unlocked") or "")
        if "T" in date_unlocked:
            date_unlocked = date_unlocked.split("T", 1)[0]
        try:
            rarity = float(item.get("rarity") or 0.0)
        except (TypeError, ValueError):
            rarity = 0.0
        out.append(
            Achievement(
                key=str(item.get("achievement_key") or name),
                name=name,
                description=str(item.get("description") or "").strip(),
                unlocked=bool(date_unlocked),
                date_unlocked=date_unlocked,
                rarity=rarity,
            )
        )
    # Unlocked achievements first, then by rarity descending
    out.sort(key=lambda a: (not a.unlocked, -a.rarity, a.name.lower()))
    return out


def fetch_game_achievements(
    product_id: int, tokens: GogTokens | None = None
) -> list[Achievement]:
    """Fetches GOG Galaxy achievements for product_id using gameplay.gog.com."""
    if not product_id:
        return []
    tok = tokens or ensure_valid_tokens()
    if not tok:
        return []

    # 1. Resolve game's Galaxy client_id from newest build manifest
    builds_url = f"https://content-system.gog.com/products/{product_id}/os/windows/builds?generation=2"
    code, _, raw = _http_bytes(builds_url)
    if code != 200:
        return []
    builds = _decompress_json(raw)
    items = builds.get("items") if isinstance(builds, dict) else None
    if not items or not items[0].get("link"):
        return []
    mcode, _, mraw = _http_bytes(str(items[0]["link"]))
    if mcode != 200:
        return []
    manifest = _decompress_json(mraw)
    client_id = str(manifest.get("clientId") or "")
    client_secret = str(manifest.get("clientSecret") or "")
    if not client_id or not client_secret:
        return []

    # 2. Mint game-scoped token without invalidating main session
    params = urllib.parse.urlencode(
        {
            "client_id": client_id,
            "client_secret": client_secret,
            "grant_type": "refresh_token",
            "refresh_token": tok.refresh_token,
            "without_new_session": "1",
        }
    )
    tcode, _, traw = _http_bytes(f"https://auth.gog.com/token?{params}")
    if tcode != 200:
        return []
    tdata = _decompress_json(traw)
    game_token = str(tdata.get("access_token") or "")
    user_id = str(tdata.get("user_id") or tok.user_id or "")
    if not game_token or not user_id:
        return []

    # 3. Fetch achievements from gameplay.gog.com
    ach_url = (
        f"https://gameplay.gog.com/clients/{client_id}/users/{user_id}/achievements"
        "?limit=500"
    )
    acode, _, araw = _http_bytes(
        ach_url,
        headers={"Authorization": f"Bearer {game_token}", "Accept": "application/json"},
    )
    if acode != 200:
        return []
    data = _decompress_json(araw)
    cache_file = cache_dir() / f"achievements_{product_id}.json"
    try:
        cache_file.write_text(json.dumps(data), encoding="utf-8")
    except OSError:
        pass
    return parse_achievements(data)
