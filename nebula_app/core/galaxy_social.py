"""Official GOG Galaxy REST integrations:
- User profile & avatar (users.gog.com)
- Friends list & online/in-game presence (chat.gog.com, presence.gog.com)
- Cloud playtime sync (gameplay.gog.com)
- Game stats & leaderboards (gameplay.gog.com)
- Community ratings & verified-owner reviews (reviews.gog.com)

All functions fail gracefully (returning empty defaults on network/404/unsupported
games) so they never block or crash the UI.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Any

from .. import VERSION
from .cloud_saves import _decompress_json, _http_bytes
from .gog_auth import (
    GALAXY_CLIENT_ID,
    GogTokens,
    ensure_valid_tokens,
    fetch_user_info,
    save_tokens,
)

USER_AGENT = f"Nebula/{VERSION}"


def _http_json(
    url: str,
    *,
    token: str = "",
    method: str = "GET",
    body: dict[str, Any] | None = None,
    timeout: int = 12,
) -> Any:
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data: bytes | None = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8", errors="replace").strip()
        return json.loads(raw) if raw else {}


# ---- User Profile & Avatar (users.gog.com) ----

@dataclass
class UserProfile:
    user_id: str
    username: str
    avatar_url: str = ""


def parse_user_profile(data: dict[str, Any]) -> UserProfile:
    avatars = data.get("avatars") or {}
    avatar = ""
    if isinstance(avatars, dict):
        avatar = str(
            avatars.get("medium_2x")
            or avatars.get("medium")
            or avatars.get("menu_small_2")
            or avatars.get("small_2x")
            or avatars.get("small")
            or ""
        )
    elif isinstance(data.get("avatar"), str):
        avatar = str(data["avatar"])
    return UserProfile(
        user_id=str(data.get("id") or data.get("user_id") or ""),
        username=str(data.get("username") or ""),
        avatar_url=avatar,
    )


def fetch_user_profile(tokens: GogTokens | None = None) -> UserProfile | None:
    tok = tokens or ensure_valid_tokens()
    if not tok or not tok.user_id:
        return None
    try:
        data = _http_json(
            f"https://users.gog.com/users/{urllib.parse.quote(tok.user_id)}",
            token=tok.access_token,
        )
        if isinstance(data, dict):
            prof = parse_user_profile(data)
            if not prof.username:
                prof.username = tok.username
            if not prof.user_id:
                prof.user_id = tok.user_id
            return prof
    except Exception:
        pass
    return UserProfile(user_id=tok.user_id, username=tok.username)


# ---- Friends List & Presence (chat.gog.com + presence.gog.com) ----

@dataclass
class FriendInfo:
    user_id: str
    username: str
    avatar_url: str = ""
    status: str = "offline"  # "online" | "away" | "offline"
    game_title: str = ""
    presence_text: str = ""


def parse_friends_and_presence(
    friends_raw: Any,
    users_raw: Any = None,
    presence_raw: Any = None,
) -> list[FriendInfo]:
    """Combines friend IDs, user profiles, and presence statuses into sorted FriendInfo rows."""
    friend_ids: list[str] = []
    if isinstance(friends_raw, dict):
        items = friends_raw.get("items") or friends_raw.get("friends") or []
    elif isinstance(friends_raw, list):
        items = friends_raw
    else:
        items = []

    inline_profiles: dict[str, UserProfile] = {}
    for item in items:
        if isinstance(item, dict):
            fid = str(item.get("friend_id") or item.get("user_id") or item.get("id") or "")
            if fid:
                friend_ids.append(fid)
                if item.get("username"):
                    inline_profiles[fid] = parse_user_profile({**item, "id": fid})
        elif item:
            friend_ids.append(str(item))

    profiles: dict[str, UserProfile] = dict(inline_profiles)
    if isinstance(users_raw, dict):
        u_items = users_raw.get("items") or users_raw.get("users") or []
    elif isinstance(users_raw, list):
        u_items = users_raw
    else:
        u_items = []
    for u in u_items:
        if isinstance(u, dict):
            p = parse_user_profile(u)
            if p.user_id:
                profiles[p.user_id] = p

    presences: dict[str, tuple[str, str, str]] = {}
    if isinstance(presence_raw, dict):
        p_items = presence_raw.get("items") or presence_raw.get("statuses") or []
    elif isinstance(presence_raw, list):
        p_items = presence_raw
    else:
        p_items = []
    for pr in p_items:
        if not isinstance(pr, dict):
            continue
        uid = str(pr.get("user_id") or pr.get("id") or "")
        st = str(pr.get("status") or pr.get("presence") or "offline").lower()
        game = ""
        ptext = ""
        data_blob = pr.get("data") or {}
        if isinstance(data_blob, dict):
            game = str(data_blob.get("game_title") or data_blob.get("title") or "")
            ptext = str(
                data_blob.get("status")
                or data_blob.get("description")
                or data_blob.get("rich_presence")
                or data_blob.get("details")
                or ""
            ).strip()
        elif isinstance(pr.get("game_title"), str):
            game = str(pr["game_title"])
        if uid:
            presences[uid] = (st, game, ptext)

    result: list[FriendInfo] = []
    seen: set[str] = set()
    for fid in friend_ids:
        if fid in seen:
            continue
        seen.add(fid)
        prof = profiles.get(fid)
        st, game, ptext = presences.get(fid, ("offline", "", ""))
        result.append(
            FriendInfo(
                user_id=fid,
                username=prof.username if prof and prof.username else f"User {fid}",
                avatar_url=prof.avatar_url if prof else "",
                status=st,
                game_title=game,
                presence_text=ptext,
            )
        )

    def _sort_key(f: FriendInfo) -> tuple[int, str]:
        if f.game_title:
            rank = 0
        elif f.status == "online":
            rank = 1
        elif f.status == "away":
            rank = 2
        else:
            rank = 3
        return (rank, f.username.lower())

    result.sort(key=_sort_key)
    return result


def _sync_galaxy_user_id(tok: GogTokens) -> bool:
    """Backfills or repairs tok.user_id with galaxyUserId from GOG userData."""
    info = fetch_user_info(tok)
    uid_val = str(info.get("galaxyUserId") or info.get("userId") or "")
    changed = False
    if uid_val and uid_val != tok.user_id:
        tok.user_id = uid_val
        changed = True
    if info.get("username") and str(info["username"]) != tok.username:
        tok.username = str(info["username"])
        changed = True
    if changed:
        save_tokens(tok)
    return changed


def fetch_friends_with_presence(
    tokens: GogTokens | None = None,
    *,
    raise_on_error: bool = False,
) -> list[FriendInfo]:
    tok = tokens or ensure_valid_tokens()
    if not tok:
        return []
    if not tok.user_id:
        try:
            _sync_galaxy_user_id(tok)
        except Exception:
            if raise_on_error:
                raise
            return []
    if not tok.user_id:
        return []
    uid = urllib.parse.quote(tok.user_id)
    try:
        friends_raw = _http_json(
            f"https://chat.gog.com/users/{uid}/friends",
            token=tok.access_token,
        )
    except urllib.error.HTTPError as exc:
        if exc.code == 403:
            try:
                if _sync_galaxy_user_id(tok):
                    uid = urllib.parse.quote(tok.user_id)
                    friends_raw = _http_json(
                        f"https://chat.gog.com/users/{uid}/friends",
                        token=tok.access_token,
                    )
                else:
                    if raise_on_error:
                        raise
                    return []
            except Exception:
                if raise_on_error:
                    raise
                return []
        else:
            if raise_on_error:
                raise
            return []
    except Exception:
        if raise_on_error:
            raise
        return []

    base_friends = parse_friends_and_presence(friends_raw)
    if not base_friends:
        return []
    ids_csv = ",".join(f.user_id for f in base_friends[:100])
    users_raw: Any = None
    presence_raw: Any = None
    try:
        users_raw = _http_json(
            f"https://users.gog.com/users?ids={urllib.parse.quote(ids_csv)}",
            token=tok.access_token,
        )
    except Exception:
        pass
    try:
        presence_raw = _http_json(
            f"https://presence.gog.com/statuses?user_id={urllib.parse.quote(ids_csv)}",
            token=tok.access_token,
        )
    except Exception:
        pass
    return parse_friends_and_presence(friends_raw, users_raw, presence_raw)


def report_playing_presence(
    product_id: int,
    game_title: str,
    *,
    playing: bool = True,
    tokens: GogTokens | None = None,
) -> bool:
    """Best-effort rich presence update to presence.gog.com when launching/exiting a game."""
    tok = tokens or ensure_valid_tokens()
    if not tok or not tok.user_id:
        return False
    uid = urllib.parse.quote(tok.user_id)
    url = f"https://presence.gog.com/users/{uid}/status"
    try:
        if playing:
            _http_json(
                url,
                token=tok.access_token,
                method="POST",
                body={
                    "application_type": "Nebula",
                    "force_update": True,
                    "presence": "online",
                    "data": {"game_id": str(product_id), "game_title": game_title},
                },
                timeout=6,
            )
        else:
            _http_json(
                url,
                token=tok.access_token,
                method="POST",
                body={"application_type": "Nebula", "presence": "online", "data": {}},
                timeout=6,
            )
        return True
    except Exception:
        return False


VALID_PRESENCE_STATUSES = ("online", "away", "offline", "invisible")


def set_user_status(
    status: str,
    *,
    status_text: str = "",
    tokens: GogTokens | None = None,
) -> bool:
    """Sets the signed-in user's GOG Galaxy presence status (online, away, invisible/offline)."""
    st = (status or "online").strip().lower()
    if st not in VALID_PRESENCE_STATUSES:
        return False
    tok = tokens or ensure_valid_tokens()
    if not tok or not tok.user_id:
        return False
    api_presence = "offline" if st == "invisible" else st
    uid = urllib.parse.quote(tok.user_id)
    url = f"https://presence.gog.com/users/{uid}/status"
    data_payload: dict[str, Any] = {}
    if status_text.strip():
        data_payload["status"] = status_text.strip()[:120]
    try:
        _http_json(
            url,
            token=tok.access_token,
            method="POST",
            body={
                "application_type": "Nebula",
                "force_update": True,
                "presence": api_presence,
                "data": data_payload,
            },
            timeout=6,
        )
        return True
    except Exception:
        return False


# ---- Friend Invitations & User Search (IFriends: chat.gog.com + users.gog.com) ----

@dataclass
class FriendInvitation:
    invitation_id: str
    user_id: str
    username: str
    avatar_url: str = ""
    direction: str = "incoming"  # "incoming" | "outgoing"
    date_created: str = ""


def parse_friend_invitations(
    raw: Any,
    direction: str = "incoming",
    users_raw: Any = None,
) -> list[FriendInvitation]:
    """Parses GOG chat.gog.com friend_invitations payload into FriendInvitation entries."""
    items = raw.get("items") if isinstance(raw, dict) else (raw if isinstance(raw, list) else [])
    profiles: dict[str, UserProfile] = {}
    if isinstance(users_raw, dict):
        u_items = users_raw.get("items") or users_raw.get("users") or []
    elif isinstance(users_raw, list):
        u_items = users_raw
    else:
        u_items = []
    for u in u_items:
        if isinstance(u, dict):
            p = parse_user_profile(u)
            if p.user_id:
                profiles[p.user_id] = p

    out: list[FriendInvitation] = []
    seen: set[str] = set()
    for item in items or []:
        if not isinstance(item, dict):
            continue
        uid = str(
            item.get("sender_id")
            if direction == "incoming"
            else item.get("receiver_id")
            or item.get("friend_id")
            or item.get("user_id")
            or item.get("id")
            or ""
        )
        if not uid:
            uid = str(item.get("friend_id") or item.get("user_id") or item.get("id") or "")
        if not uid or uid in seen:
            continue
        seen.add(uid)
        inv_id = str(item.get("invitation_id") or item.get("id") or uid)
        prof = profiles.get(uid)
        uname = str(item.get("username") or (prof.username if prof else "") or f"User {uid}")
        avatar = prof.avatar_url if prof else ""
        created = str(item.get("date_created") or item.get("created_at") or "")
        if "T" in created:
            created = created.split("T", 1)[0]
        out.append(
            FriendInvitation(
                invitation_id=inv_id,
                user_id=uid,
                username=uname,
                avatar_url=avatar,
                direction=direction,
                date_created=created,
            )
        )
    return out


def fetch_friend_invitations(tokens: GogTokens | None = None) -> list[FriendInvitation]:
    """Fetches both incoming and outgoing friend invitations for the signed-in user."""
    tok = tokens or ensure_valid_tokens()
    if not tok or not tok.user_id:
        return []
    uid = urllib.parse.quote(tok.user_id)
    incoming_raw: Any = []
    outgoing_raw: Any = []
    try:
        incoming_raw = _http_json(
            f"https://chat.gog.com/users/{uid}/friend_invitations",
            token=tok.access_token,
        )
    except Exception:
        pass
    try:
        outgoing_raw = _http_json(
            f"https://chat.gog.com/users/{uid}/sent_friend_invitations",
            token=tok.access_token,
        )
    except Exception:
        pass

    base_in = parse_friend_invitations(incoming_raw, "incoming")
    base_out = parse_friend_invitations(outgoing_raw, "outgoing")
    all_ids = list({inv.user_id for inv in base_in + base_out})
    users_raw: Any = None
    if all_ids:
        try:
            users_raw = _http_json(
                f"https://users.gog.com/users?ids={urllib.parse.quote(','.join(all_ids[:100]))}",
                token=tok.access_token,
            )
        except Exception:
            pass
    return (
        parse_friend_invitations(incoming_raw, "incoming", users_raw)
        + parse_friend_invitations(outgoing_raw, "outgoing", users_raw)
    )


def search_gog_users(query: str, tokens: GogTokens | None = None) -> list[UserProfile]:
    """Searches GOG users by username for sending friend invitations."""
    q = (query or "").strip()
    if not q:
        return []
    tok = tokens or ensure_valid_tokens()
    if not tok:
        return []
    encoded = urllib.parse.quote(q)
    for url in (
        f"https://users.gog.com/users?username={encoded}",
        f"https://users.gog.com/users/search?query={encoded}",
    ):
        try:
            data = _http_json(url, token=tok.access_token)
            items = data.get("items") or data.get("users") if isinstance(data, dict) else data
            if isinstance(data, dict) and data.get("id") and not items:
                items = [data]
            if isinstance(items, list) and items:
                out = [parse_user_profile(u) for u in items if isinstance(u, dict)]
                return [u for u in out if u.user_id]
        except Exception:
            continue
    return []


def send_friend_invitation(
    target_user_id: str, tokens: GogTokens | None = None
) -> tuple[bool, str]:
    """Sends a GOG friend invitation to target_user_id."""
    tid = (target_user_id or "").strip()
    if not tid:
        return False, "Missing user ID."
    tok = tokens or ensure_valid_tokens()
    if not tok or not tok.user_id:
        return False, "Not signed in to GOG."
    uid = urllib.parse.quote(tok.user_id)
    try:
        _http_json(
            f"https://chat.gog.com/users/{uid}/friend_invitations",
            token=tok.access_token,
            method="POST",
            body={"friend_id": tid},
        )
        return True, "Friend invitation sent."
    except urllib.error.HTTPError as exc:
        return False, f"GOG rejected invitation (HTTP {exc.code})."
    except Exception as exc:
        return False, str(exc)


def respond_friend_invitation(
    target_user_id: str, accept: bool, tokens: GogTokens | None = None
) -> tuple[bool, str]:
    """Accepts or declines an incoming GOG friend invitation."""
    tid = (target_user_id or "").strip()
    if not tid:
        return False, "Missing user ID."
    tok = tokens or ensure_valid_tokens()
    if not tok or not tok.user_id:
        return False, "Not signed in to GOG."
    uid = urllib.parse.quote(tok.user_id)
    qtid = urllib.parse.quote(tid)
    try:
        if accept:
            _http_json(
                f"https://chat.gog.com/users/{uid}/friends/{qtid}",
                token=tok.access_token,
                method="POST",
                body={},
            )
            return True, "Friend invitation accepted."
        _http_json(
            f"https://chat.gog.com/users/{uid}/friend_invitations/{qtid}",
            token=tok.access_token,
            method="DELETE",
        )
        return True, "Friend invitation declined."
    except urllib.error.HTTPError as exc:
        return False, f"Could not update invitation (HTTP {exc.code})."
    except Exception as exc:
        return False, str(exc)


def remove_friend(
    friend_user_id: str, tokens: GogTokens | None = None
) -> tuple[bool, str]:
    """Removes a friend from the signed-in user's GOG friends list."""
    fid = (friend_user_id or "").strip()
    if not fid:
        return False, "Missing friend ID."
    tok = tokens or ensure_valid_tokens()
    if not tok or not tok.user_id:
        return False, "Not signed in to GOG."
    uid = urllib.parse.quote(tok.user_id)
    qfid = urllib.parse.quote(fid)
    try:
        _http_json(
            f"https://chat.gog.com/users/{uid}/friends/{qfid}",
            token=tok.access_token,
            method="DELETE",
        )
        return True, "Friend removed."
    except urllib.error.HTTPError as exc:
        return False, f"Could not remove friend (HTTP {exc.code})."
    except Exception as exc:
        return False, str(exc)


# ---- Direct Chat with Friends (IChat: chat.gog.com) ----

@dataclass
class ChatMessage:
    message_id: str
    sender_id: str
    sender_name: str
    body: str
    timestamp: str = ""
    is_mine: bool = False


def parse_chat_messages(
    raw: Any,
    *,
    my_user_id: str = "",
    my_username: str = "You",
    friend_name: str = "Friend",
) -> list[ChatMessage]:
    """Parses GOG chat.gog.com messages payload into chronological ChatMessage entries."""
    items = raw.get("items") if isinstance(raw, dict) else (raw if isinstance(raw, list) else [])
    out: list[ChatMessage] = []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        body = str(item.get("body") or item.get("message") or "").strip()
        if not body:
            continue
        sender_id = str(item.get("sender_id") or item.get("user_id") or "")
        is_mine = bool(my_user_id and sender_id == my_user_id)
        sender_name = my_username if is_mine else (str(item.get("sender_name") or "") or friend_name)
        ts = str(item.get("date_created") or item.get("timestamp") or "")
        out.append(
            ChatMessage(
                message_id=str(item.get("id") or item.get("message_id") or ""),
                sender_id=sender_id,
                sender_name=sender_name,
                body=body,
                timestamp=ts,
                is_mine=is_mine,
            )
        )
    out.sort(key=lambda m: (m.timestamp, m.message_id))
    return out


def get_or_create_chat_room(
    friend_user_id: str, tokens: GogTokens | None = None
) -> str:
    """Resolves or opens a direct GOG Galaxy chat room ID with friend_user_id."""
    fid = (friend_user_id or "").strip()
    if not fid:
        return ""
    tok = tokens or ensure_valid_tokens()
    if not tok or not tok.user_id:
        return ""
    uid = urllib.parse.quote(tok.user_id)
    try:
        rooms = _http_json(
            f"https://chat.gog.com/users/{uid}/chat_rooms",
            token=tok.access_token,
        )
        items = rooms.get("items") if isinstance(rooms, dict) else (rooms if isinstance(rooms, list) else [])
        for r in items or []:
            if not isinstance(r, dict):
                continue
            members = [str(m) for m in (r.get("users") or r.get("members") or [])]
            if fid in members and (len(members) <= 2 or r.get("type") == "direct"):
                rid = str(r.get("id") or r.get("chat_room_id") or "")
                if rid:
                    return rid
    except Exception:
        pass
    try:
        created = _http_json(
            f"https://chat.gog.com/users/{uid}/chat_rooms",
            token=tok.access_token,
            method="POST",
            body={"users": [tok.user_id, fid]},
        )
        if isinstance(created, dict):
            return str(created.get("id") or created.get("chat_room_id") or "")
    except Exception:
        pass
    return ""


def fetch_chat_messages(
    friend_user_id: str,
    *,
    limit: int = 40,
    friend_name: str = "Friend",
    tokens: GogTokens | None = None,
) -> list[ChatMessage]:
    """Fetches recent direct chat messages with friend_user_id."""
    tok = tokens or ensure_valid_tokens()
    if not tok or not tok.user_id:
        return []
    room_id = get_or_create_chat_room(friend_user_id, tokens=tok)
    if not room_id:
        return []
    try:
        raw = _http_json(
            f"https://chat.gog.com/chat_rooms/{urllib.parse.quote(room_id)}/messages?limit={int(limit)}",
            token=tok.access_token,
        )
        return parse_chat_messages(
            raw,
            my_user_id=tok.user_id,
            my_username=tok.username or "You",
            friend_name=friend_name,
        )
    except Exception:
        return []


def send_chat_message(
    friend_user_id: str,
    body: str,
    tokens: GogTokens | None = None,
) -> tuple[bool, str]:
    """Sends a direct chat message to friend_user_id via chat.gog.com."""
    text = (body or "").strip()
    if not text:
        return False, "Message cannot be empty."
    text = text[:2000]
    tok = tokens or ensure_valid_tokens()
    if not tok or not tok.user_id:
        return False, "Not signed in to GOG."
    room_id = get_or_create_chat_room(friend_user_id, tokens=tok)
    if not room_id:
        return False, "Could not open chat room with this user."
    try:
        _http_json(
            f"https://chat.gog.com/chat_rooms/{urllib.parse.quote(room_id)}/messages",
            token=tok.access_token,
            method="POST",
            body={"body": text},
        )
        return True, "Message sent."
    except urllib.error.HTTPError as exc:
        return False, f"Could not send message (HTTP {exc.code})."
    except Exception as exc:
        return False, str(exc)


# ---- Cloud Playtime Sync (gameplay.gog.com) ----

def parse_cloud_playtime_minutes(data: Any) -> dict[int, int]:
    """Parses GOG gameplay.gog.com games_time payload into {product_id: total_seconds}."""
    out: dict[int, int] = {}
    items = data.get("items") if isinstance(data, dict) else (data if isinstance(data, list) else [])
    for item in items or []:
        if not isinstance(item, dict):
            continue
        pid_raw = item.get("game_id") or item.get("product_id") or item.get("id")
        mins_raw = item.get("time_sum") if item.get("time_sum") is not None else item.get("minutes")
        try:
            pid = int(pid_raw)
            mins = int(mins_raw or 0)
        except (TypeError, ValueError):
            continue
        if pid > 0 and mins > 0:
            out[pid] = mins * 60
    return out


def fetch_cloud_playtime(tokens: GogTokens | None = None) -> dict[int, int]:
    """Returns {product_id: playtime_seconds} from GOG Galaxy's cloud playtime service."""
    tok = tokens or ensure_valid_tokens()
    if not tok or not tok.user_id:
        return {}
    uid = urllib.parse.quote(tok.user_id)
    url = f"https://gameplay.gog.com/clients/{GALAXY_CLIENT_ID}/users/{uid}/games_time"
    try:
        data = _http_json(url, token=tok.access_token)
        return parse_cloud_playtime_minutes(data)
    except Exception:
        return {}


def push_cloud_playtime_session(
    product_id: int,
    start_iso: str,
    end_iso: str,
    tokens: GogTokens | None = None,
) -> bool:
    """Reports a completed play session to GOG Galaxy gameplay.gog.com."""
    if not product_id:
        return False
    tok = tokens or ensure_valid_tokens()
    if not tok or not tok.user_id:
        return False
    uid = urllib.parse.quote(tok.user_id)
    url = f"https://gameplay.gog.com/clients/{GALAXY_CLIENT_ID}/users/{uid}/sessions"
    try:
        _http_json(
            url,
            token=tok.access_token,
            method="POST",
            body={
                "game_id": str(product_id),
                "session_date": start_iso,
                "end_date": end_iso,
            },
            timeout=8,
        )
        return True
    except Exception:
        return False


VALID_PRESENCE_STATUSES = ("online", "away", "offline", "invisible")


def set_user_status(
    status: str,
    *,
    status_text: str = "",
    tokens: GogTokens | None = None,
) -> bool:
    """Sets the signed-in user's GOG Galaxy presence status (online, away, invisible/offline)."""
    st = (status or "online").strip().lower()
    if st not in VALID_PRESENCE_STATUSES:
        return False
    tok = tokens or ensure_valid_tokens()
    if not tok or not tok.user_id:
        return False
    api_presence = "offline" if st == "invisible" else st
    uid = urllib.parse.quote(tok.user_id)
    url = f"https://presence.gog.com/users/{uid}/status"
    data_payload: dict[str, Any] = {}
    if status_text.strip():
        data_payload["status"] = status_text.strip()[:120]
    try:
        _http_json(
            url,
            token=tok.access_token,
            method="POST",
            body={
                "application_type": "Nebula",
                "force_update": True,
                "presence": api_presence,
                "data": data_payload,
            },
            timeout=6,
        )
        return True
    except Exception:
        return False


# ---- Friend Invitations & User Search (IFriends: chat.gog.com + users.gog.com) ----

@dataclass
class FriendInvitation:
    invitation_id: str
    user_id: str
    username: str
    avatar_url: str = ""
    direction: str = "incoming"  # "incoming" | "outgoing"
    date_created: str = ""


def parse_friend_invitations(
    raw: Any,
    direction: str = "incoming",
    users_raw: Any = None,
) -> list[FriendInvitation]:
    """Parses GOG chat.gog.com friend_invitations payload into FriendInvitation entries."""
    items = raw.get("items") if isinstance(raw, dict) else (raw if isinstance(raw, list) else [])
    profiles: dict[str, UserProfile] = {}
    if isinstance(users_raw, dict):
        u_items = users_raw.get("items") or users_raw.get("users") or []
    elif isinstance(users_raw, list):
        u_items = users_raw
    else:
        u_items = []
    for u in u_items:
        if isinstance(u, dict):
            p = parse_user_profile(u)
            if p.user_id:
                profiles[p.user_id] = p

    out: list[FriendInvitation] = []
    seen: set[str] = set()
    for item in items or []:
        if not isinstance(item, dict):
            continue
        uid = str(
            item.get("sender_id")
            if direction == "incoming"
            else item.get("receiver_id")
            or item.get("friend_id")
            or item.get("user_id")
            or item.get("id")
            or ""
        )
        if not uid:
            uid = str(item.get("friend_id") or item.get("user_id") or item.get("id") or "")
        if not uid or uid in seen:
            continue
        seen.add(uid)
        inv_id = str(item.get("invitation_id") or item.get("id") or uid)
        prof = profiles.get(uid)
        uname = str(item.get("username") or (prof.username if prof else "") or f"User {uid}")
        avatar = prof.avatar_url if prof else ""
        created = str(item.get("date_created") or item.get("created_at") or "")
        if "T" in created:
            created = created.split("T", 1)[0]
        out.append(
            FriendInvitation(
                invitation_id=inv_id,
                user_id=uid,
                username=uname,
                avatar_url=avatar,
                direction=direction,
                date_created=created,
            )
        )
    return out


def fetch_friend_invitations(tokens: GogTokens | None = None) -> list[FriendInvitation]:
    """Fetches both incoming and outgoing friend invitations for the signed-in user."""
    tok = tokens or ensure_valid_tokens()
    if not tok or not tok.user_id:
        return []
    uid = urllib.parse.quote(tok.user_id)
    incoming_raw: Any = []
    outgoing_raw: Any = []
    try:
        incoming_raw = _http_json(
            f"https://chat.gog.com/users/{uid}/friend_invitations",
            token=tok.access_token,
        )
    except Exception:
        pass
    try:
        outgoing_raw = _http_json(
            f"https://chat.gog.com/users/{uid}/sent_friend_invitations",
            token=tok.access_token,
        )
    except Exception:
        pass

    base_in = parse_friend_invitations(incoming_raw, "incoming")
    base_out = parse_friend_invitations(outgoing_raw, "outgoing")
    all_ids = list({inv.user_id for inv in base_in + base_out})
    users_raw: Any = None
    if all_ids:
        try:
            users_raw = _http_json(
                f"https://users.gog.com/users?ids={urllib.parse.quote(','.join(all_ids[:100]))}",
                token=tok.access_token,
            )
        except Exception:
            pass
    return (
        parse_friend_invitations(incoming_raw, "incoming", users_raw)
        + parse_friend_invitations(outgoing_raw, "outgoing", users_raw)
    )


def search_gog_users(query: str, tokens: GogTokens | None = None) -> list[UserProfile]:
    """Searches GOG users by username for sending friend invitations."""
    q = (query or "").strip()
    if not q:
        return []
    tok = tokens or ensure_valid_tokens()
    if not tok:
        return []
    encoded = urllib.parse.quote(q)
    for url in (
        f"https://users.gog.com/users?username={encoded}",
        f"https://users.gog.com/users/search?query={encoded}",
    ):
        try:
            data = _http_json(url, token=tok.access_token)
            items = data.get("items") or data.get("users") if isinstance(data, dict) else data
            if isinstance(data, dict) and data.get("id") and not items:
                items = [data]
            if isinstance(items, list) and items:
                out = [parse_user_profile(u) for u in items if isinstance(u, dict)]
                return [u for u in out if u.user_id]
        except Exception:
            continue
    return []


def send_friend_invitation(
    target_user_id: str, tokens: GogTokens | None = None
) -> tuple[bool, str]:
    """Sends a GOG friend invitation to target_user_id."""
    tid = (target_user_id or "").strip()
    if not tid:
        return False, "Missing user ID."
    tok = tokens or ensure_valid_tokens()
    if not tok or not tok.user_id:
        return False, "Not signed in to GOG."
    uid = urllib.parse.quote(tok.user_id)
    try:
        _http_json(
            f"https://chat.gog.com/users/{uid}/friend_invitations",
            token=tok.access_token,
            method="POST",
            body={"friend_id": tid},
        )
        return True, "Friend invitation sent."
    except urllib.error.HTTPError as exc:
        return False, f"GOG rejected invitation (HTTP {exc.code})."
    except Exception as exc:
        return False, str(exc)


def respond_friend_invitation(
    target_user_id: str, accept: bool, tokens: GogTokens | None = None
) -> tuple[bool, str]:
    """Accepts or declines an incoming GOG friend invitation."""
    tid = (target_user_id or "").strip()
    if not tid:
        return False, "Missing user ID."
    tok = tokens or ensure_valid_tokens()
    if not tok or not tok.user_id:
        return False, "Not signed in to GOG."
    uid = urllib.parse.quote(tok.user_id)
    qtid = urllib.parse.quote(tid)
    try:
        if accept:
            _http_json(
                f"https://chat.gog.com/users/{uid}/friends/{qtid}",
                token=tok.access_token,
                method="POST",
                body={},
            )
            return True, "Friend invitation accepted."
        _http_json(
            f"https://chat.gog.com/users/{uid}/friend_invitations/{qtid}",
            token=tok.access_token,
            method="DELETE",
        )
        return True, "Friend invitation declined."
    except urllib.error.HTTPError as exc:
        return False, f"Could not update invitation (HTTP {exc.code})."
    except Exception as exc:
        return False, str(exc)


def remove_friend(
    friend_user_id: str, tokens: GogTokens | None = None
) -> tuple[bool, str]:
    """Removes a friend from the signed-in user's GOG friends list."""
    fid = (friend_user_id or "").strip()
    if not fid:
        return False, "Missing friend ID."
    tok = tokens or ensure_valid_tokens()
    if not tok or not tok.user_id:
        return False, "Not signed in to GOG."
    uid = urllib.parse.quote(tok.user_id)
    qfid = urllib.parse.quote(fid)
    try:
        _http_json(
            f"https://chat.gog.com/users/{uid}/friends/{qfid}",
            token=tok.access_token,
            method="DELETE",
        )
        return True, "Friend removed."
    except urllib.error.HTTPError as exc:
        return False, f"Could not remove friend (HTTP {exc.code})."
    except Exception as exc:
        return False, str(exc)


# ---- Direct Chat with Friends (IChat: chat.gog.com) ----

@dataclass
class ChatMessage:
    message_id: str
    sender_id: str
    sender_name: str
    body: str
    timestamp: str = ""
    is_mine: bool = False


def parse_chat_messages(
    raw: Any,
    *,
    my_user_id: str = "",
    my_username: str = "You",
    friend_name: str = "Friend",
) -> list[ChatMessage]:
    """Parses GOG chat.gog.com messages payload into chronological ChatMessage entries."""
    items = raw.get("items") if isinstance(raw, dict) else (raw if isinstance(raw, list) else [])
    out: list[ChatMessage] = []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        body = str(item.get("body") or item.get("message") or "").strip()
        if not body:
            continue
        sender_id = str(item.get("sender_id") or item.get("user_id") or "")
        is_mine = bool(my_user_id and sender_id == my_user_id)
        sender_name = my_username if is_mine else (str(item.get("sender_name") or "") or friend_name)
        ts = str(item.get("date_created") or item.get("timestamp") or "")
        out.append(
            ChatMessage(
                message_id=str(item.get("id") or item.get("message_id") or ""),
                sender_id=sender_id,
                sender_name=sender_name,
                body=body,
                timestamp=ts,
                is_mine=is_mine,
            )
        )
    out.sort(key=lambda m: (m.timestamp, m.message_id))
    return out


def get_or_create_chat_room(
    friend_user_id: str, tokens: GogTokens | None = None
) -> str:
    """Resolves or opens a direct GOG Galaxy chat room ID with friend_user_id."""
    fid = (friend_user_id or "").strip()
    if not fid:
        return ""
    tok = tokens or ensure_valid_tokens()
    if not tok or not tok.user_id:
        return ""
    uid = urllib.parse.quote(tok.user_id)
    try:
        rooms = _http_json(
            f"https://chat.gog.com/users/{uid}/chat_rooms",
            token=tok.access_token,
        )
        items = rooms.get("items") if isinstance(rooms, dict) else (rooms if isinstance(rooms, list) else [])
        for r in items or []:
            if not isinstance(r, dict):
                continue
            members = [str(m) for m in (r.get("users") or r.get("members") or [])]
            if fid in members and (len(members) <= 2 or r.get("type") == "direct"):
                rid = str(r.get("id") or r.get("chat_room_id") or "")
                if rid:
                    return rid
    except Exception:
        pass
    try:
        created = _http_json(
            f"https://chat.gog.com/users/{uid}/chat_rooms",
            token=tok.access_token,
            method="POST",
            body={"users": [tok.user_id, fid]},
        )
        if isinstance(created, dict):
            return str(created.get("id") or created.get("chat_room_id") or "")
    except Exception:
        pass
    return ""


def fetch_chat_messages(
    friend_user_id: str,
    *,
    limit: int = 40,
    friend_name: str = "Friend",
    tokens: GogTokens | None = None,
) -> list[ChatMessage]:
    """Fetches recent direct chat messages with friend_user_id."""
    tok = tokens or ensure_valid_tokens()
    if not tok or not tok.user_id:
        return []
    room_id = get_or_create_chat_room(friend_user_id, tokens=tok)
    if not room_id:
        return []
    try:
        raw = _http_json(
            f"https://chat.gog.com/chat_rooms/{urllib.parse.quote(room_id)}/messages?limit={int(limit)}",
            token=tok.access_token,
        )
        return parse_chat_messages(
            raw,
            my_user_id=tok.user_id,
            my_username=tok.username or "You",
            friend_name=friend_name,
        )
    except Exception:
        return []


def send_chat_message(
    friend_user_id: str,
    body: str,
    tokens: GogTokens | None = None,
) -> tuple[bool, str]:
    """Sends a direct chat message to friend_user_id via chat.gog.com."""
    text = (body or "").strip()
    if not text:
        return False, "Message cannot be empty."
    text = text[:2000]
    tok = tokens or ensure_valid_tokens()
    if not tok or not tok.user_id:
        return False, "Not signed in to GOG."
    room_id = get_or_create_chat_room(friend_user_id, tokens=tok)
    if not room_id:
        return False, "Could not open chat room with this user."
    try:
        _http_json(
            f"https://chat.gog.com/chat_rooms/{urllib.parse.quote(room_id)}/messages",
            token=tok.access_token,
            method="POST",
            body={"body": text},
        )
        return True, "Message sent."
    except urllib.error.HTTPError as exc:
        return False, f"Could not send message (HTTP {exc.code})."
    except Exception as exc:
        return False, str(exc)


# ---- Game Stats & Leaderboards (gameplay.gog.com) ----

@dataclass
class GameStat:
    name: str
    stat_type: str  # "int" | "float" | "avgrate"
    value: str


@dataclass
class LeaderboardEntry:
    rank: int
    username: str
    score: int


@dataclass
class LeaderboardInfo:
    leaderboard_id: str
    name: str
    entries: list[LeaderboardEntry] = field(default_factory=list)


def parse_game_stats(data: Any) -> list[GameStat]:
    items = data.get("items") if isinstance(data, dict) else (data if isinstance(data, list) else [])
    out: list[GameStat] = []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or item.get("stat_key") or "").strip()
        if not name:
            continue
        stype = str(item.get("type") or "int").lower()
        val = item.get("value")
        if val is None:
            val = item.get("default_value", 0)
        out.append(GameStat(name=name, stat_type=stype, value=str(val)))
    return out


def parse_leaderboards(data: Any) -> list[LeaderboardInfo]:
    items = data.get("items") if isinstance(data, dict) else (data if isinstance(data, list) else [])
    out: list[LeaderboardInfo] = []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        lid = str(item.get("id") or item.get("leaderboard_id") or "")
        name = str(item.get("display_name") or item.get("name") or item.get("key") or "").strip()
        if not name:
            continue
        entries: list[LeaderboardEntry] = []
        for idx, e in enumerate(item.get("entries") or [], start=1):
            if not isinstance(e, dict):
                continue
            entries.append(
                LeaderboardEntry(
                    rank=int(e.get("rank") or idx),
                    username=str(e.get("username") or e.get("user_id") or "Player"),
                    score=int(e.get("score") or 0),
                )
            )
        out.append(LeaderboardInfo(leaderboard_id=lid, name=name, entries=entries))
    return out


def mint_game_client_token(product_id: int, tok: GogTokens) -> tuple[str, str, str] | None:
    """Resolves (client_id, game_token, user_id) for product_id using without_new_session=1."""
    builds_url = f"https://content-system.gog.com/products/{product_id}/os/windows/builds?generation=2"
    code, _, raw = _http_bytes(builds_url)
    if code != 200:
        return None
    builds = _decompress_json(raw)
    items = builds.get("items") if isinstance(builds, dict) else None
    if not items or not items[0].get("link"):
        return None
    mcode, _, mraw = _http_bytes(str(items[0]["link"]))
    if mcode != 200:
        return None
    manifest = _decompress_json(mraw)
    client_id = str(manifest.get("clientId") or "")
    client_secret = str(manifest.get("clientSecret") or "")
    if not client_id or not client_secret:
        return None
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
        return None
    tdata = _decompress_json(traw)
    game_token = str(tdata.get("access_token") or "")
    user_id = str(tdata.get("user_id") or tok.user_id or "")
    if not game_token or not user_id:
        return None
    return client_id, game_token, user_id


def fetch_game_stats_and_leaderboards(
    product_id: int, tokens: GogTokens | None = None
) -> tuple[list[GameStat], list[LeaderboardInfo]]:
    if not product_id:
        return [], []
    tok = tokens or ensure_valid_tokens()
    if not tok:
        return [], []
    try:
        minted = mint_game_client_token(product_id, tok)
        if not minted:
            return [], []
        client_id, game_tok, user_id = minted
    except Exception:
        return [], []

    uid = urllib.parse.quote(user_id)
    stats: list[GameStat] = []
    leaderboards: list[LeaderboardInfo] = []
    try:
        s_raw = _http_json(
            f"https://gameplay.gog.com/clients/{client_id}/users/{uid}/stats",
            token=game_tok,
        )
        stats = parse_game_stats(s_raw)
    except Exception:
        pass
    try:
        l_raw = _http_json(
            f"https://gameplay.gog.com/clients/{client_id}/leaderboards",
            token=game_tok,
        )
        leaderboards = parse_leaderboards(l_raw)[:5]
        for lb in leaderboards:
            if not lb.leaderboard_id:
                continue
            try:
                e_raw = _http_json(
                    f"https://gameplay.gog.com/clients/{client_id}/leaderboards/{urllib.parse.quote(lb.leaderboard_id)}/entries?count_max=5",
                    token=game_tok,
                )
                parsed_entries = parse_leaderboards([{"id": lb.leaderboard_id, "name": lb.name, "entries": (e_raw.get("items") if isinstance(e_raw, dict) else [])}])
                if parsed_entries:
                    lb.entries = parsed_entries[0].entries
            except Exception:
                pass
    except Exception:
        pass
    return stats, leaderboards


# ---- Community Rating & Verified Reviews (reviews.gog.com) ----

@dataclass
class GameReview:
    author: str
    rating: float  # out of 5.0
    title: str
    body: str
    verified_owner: bool = False
    date: str = ""


@dataclass
class GameReviewsSummary:
    average_rating: float  # out of 5.0
    review_count: int
    reviews: list[GameReview] = field(default_factory=list)


def parse_reviews_summary(rating_raw: Any, reviews_raw: Any) -> GameReviewsSummary | None:
    avg = 0.0
    count = 0
    if isinstance(rating_raw, dict):
        # GOG returns value on a 0..5 scale (or 0..50 in older endpoints)
        val = float(rating_raw.get("value") or 0.0)
        avg = val / 10.0 if val > 5.0 else val
        count = int(rating_raw.get("count") or 0)

    reviews: list[GameReview] = []
    items = (
        reviews_raw.get("items")
        if isinstance(reviews_raw, dict)
        else (reviews_raw if isinstance(reviews_raw, list) else [])
    )
    for item in (items or [])[:5]:
        if not isinstance(item, dict):
            continue
        content = item.get("content") or {}
        reviewer = item.get("reviewer") or {}
        raw_rating = float(item.get("rating") or 0.0)
        stars = raw_rating / 10.0 if raw_rating > 5.0 else raw_rating
        labels = [str(x).lower() for x in (item.get("labels") or [])]
        reviews.append(
            GameReview(
                author=str(reviewer.get("username") or "GOG User"),
                rating=round(stars, 1),
                title=str(content.get("title") or "").strip(),
                body=str(content.get("description") or "").strip(),
                verified_owner=("verified_owner" in labels or bool(item.get("isVerifiedOwner"))),
                date=str(item.get("date") or "")[:10],
            )
        )
    if count == 0 and not reviews and avg <= 0.0:
        return None
    return GameReviewsSummary(
        average_rating=round(avg, 2),
        review_count=count or len(reviews),
        reviews=reviews,
    )


def fetch_game_reviews(product_id: int, limit: int = 5) -> GameReviewsSummary | None:
    """Fetches public GOG community average rating and top reviews (no auth required)."""
    if not product_id:
        return None
    rating_raw: Any = None
    reviews_raw: Any = None
    try:
        rating_raw = _http_json(
            f"https://reviews.gog.com/v1/products/{product_id}/averageRating?reviewer=all"
        )
    except Exception:
        pass
    try:
        reviews_raw = _http_json(
            f"https://reviews.gog.com/v1/products/{product_id}/reviews?limit={limit}&order=desc:votes&language=in:en-US"
        )
    except Exception:
        pass
    return parse_reviews_summary(rating_raw, reviews_raw)
