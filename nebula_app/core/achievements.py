"""Official GOG Galaxy Achievements API client (gameplay.gog.com)."""
from __future__ import annotations

import json
import urllib.parse
from dataclasses import dataclass
from typing import Any

from .cloud_saves import _decompress_json, _http_bytes
from .galaxy_social import mint_game_client_token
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

    minted = mint_game_client_token(product_id, tok)
    if not minted:
        return []
    client_id, game_token, user_id = minted

    # Fetch achievements from gameplay.gog.com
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
