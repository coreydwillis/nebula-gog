"""Official GOG Galaxy Achievements API client (gameplay.gog.com)."""
from __future__ import annotations

import json
import urllib.parse
from dataclasses import dataclass
from typing import Any

from .cloud_saves import _decompress_json, _http_bytes
from .config import cache_dir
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

    @property
    def rarity_label(self) -> str:
        if self.rarity <= 0:
            return ""
        if self.rarity < 5.0:
            tier = "Ultra Rare"
        elif self.rarity < 15.0:
            tier = "Rare"
        elif self.rarity < 40.0:
            tier = "Uncommon"
        else:
            tier = "Common"
        return f"{tier} ({self.rarity:.1f}%)"


@dataclass
class AchievementComparison:
    key: str
    name: str
    description: str
    rarity: float
    mine_unlocked: bool
    mine_date: str = ""
    friend_unlocked: bool = False
    friend_date: str = ""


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


def clear_game_achievement(
    product_id: int,
    achievement_id: str,
    tokens: GogTokens | None = None,
) -> tuple[bool, str]:
    """Clears a single unlocked GOG Galaxy achievement (IStats::ClearAchievement)."""
    if not product_id or not (achievement_id or "").strip():
        return False, "Missing product ID or achievement ID."
    tok = tokens or ensure_valid_tokens()
    if not tok:
        return False, "Sign in to GOG first."
    minted = mint_game_client_token(product_id, tok)
    if not minted:
        return False, "This game does not support GOG Galaxy achievements."
    client_id, game_token, user_id = minted
    ach_url = (
        f"https://gameplay.gog.com/clients/{client_id}/users/{user_id}/achievements/"
        f"{urllib.parse.quote(achievement_id.strip())}"
    )
    code, _, _ = _http_bytes(
        ach_url,
        method="POST",
        headers={
            "Authorization": f"Bearer {game_token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        body=json.dumps({"date_unlocked": None}).encode("utf-8"),
    )
    if code in (200, 204):
        return True, "Achievement cleared."
    return False, f"GOG rejected ClearAchievement (HTTP {code})."


def fetch_friend_achievements(
    product_id: int, friend_user_id: str, tokens: GogTokens | None = None
) -> list[Achievement]:
    """Fetches a GOG friend's achievements for product_id via gameplay.gog.com."""
    if not product_id or not (friend_user_id or "").strip():
        return []
    tok = tokens or ensure_valid_tokens()
    if not tok:
        return []
    minted = mint_game_client_token(product_id, tok)
    if not minted:
        return []
    client_id, game_token, _ = minted
    fid = urllib.parse.quote(friend_user_id.strip())
    ach_url = (
        f"https://gameplay.gog.com/clients/{client_id}/users/{fid}/achievements"
        "?limit=500"
    )
    acode, _, araw = _http_bytes(
        ach_url,
        headers={"Authorization": f"Bearer {game_token}", "Accept": "application/json"},
    )
    if acode != 200:
        return []
    return parse_achievements(_decompress_json(araw))


def compare_achievement_lists(
    mine: list[Achievement], friend: list[Achievement]
) -> list[AchievementComparison]:
    """Aligns two achievement lists by key for side-by-side friend comparison."""
    friend_map = {a.key: a for a in friend}
    mine_map = {a.key: a for a in mine}
    all_keys = list(dict.fromkeys([a.key for a in mine] + [a.key for a in friend]))
    rows: list[AchievementComparison] = []
    for k in all_keys:
        m = mine_map.get(k)
        f = friend_map.get(k)
        ref = m or f
        if not ref:
            continue
        rows.append(
            AchievementComparison(
                key=k,
                name=ref.name,
                description=ref.description,
                rarity=ref.rarity,
                mine_unlocked=bool(m and m.unlocked),
                mine_date=m.date_unlocked if m else "",
                friend_unlocked=bool(f and f.unlocked),
                friend_date=f.date_unlocked if f else "",
            )
        )
    rows.sort(
        key=lambda r: (
            not (r.mine_unlocked or r.friend_unlocked),
            not r.mine_unlocked,
            not r.friend_unlocked,
            r.name.lower(),
        )
    )
    return rows


def compare_game_achievements_with_friend(
    product_id: int, friend_user_id: str, tokens: GogTokens | None = None
) -> dict[str, Any]:
    """Fetches both users' achievements for a game and returns a comparison summary."""
    mine = fetch_game_achievements(product_id, tokens=tokens)
    friend = fetch_friend_achievements(product_id, friend_user_id, tokens=tokens)
    rows = compare_achievement_lists(mine, friend)
    return {
        "total": len(rows),
        "mine_unlocked": sum(1 for r in rows if r.mine_unlocked),
        "friend_unlocked": sum(1 for r in rows if r.friend_unlocked),
        "items": [
            {
                "key": r.key,
                "name": r.name,
                "description": r.description,
                "rarity": r.rarity,
                "mine_unlocked": r.mine_unlocked,
                "mine_date": r.mine_date,
                "friend_unlocked": r.friend_unlocked,
                "friend_date": r.friend_date,
            }
            for r in rows
        ],
    }
