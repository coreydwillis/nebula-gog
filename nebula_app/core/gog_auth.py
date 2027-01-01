"""Native GOG OAuth2 authentication and library/download API client.

OAuth2 client parameters, token schema compatibility, and GOG API endpoints
reference Sude-/lgogdownloader (WTFPL): https://github.com/Sude-/lgogdownloader
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from .network import open_https, require_https, gog_headers

from .config import _atomic_write_json, config_dir
from .account_lock import serialized_account_update

# GOG Galaxy public OAuth2 client (referenced from Sude-/lgogdownloader).
GALAXY_CLIENT_ID = "46899977096215655"
GALAXY_CLIENT_SECRET = (
    "9d85c43b1482497dbbce61f6e4aa173a433796eeae2ca8c5f6129f2dc4de46d9"
)
REDIRECT_URI = "https://embed.gog.com/on_login_success?origin=client"
SUCCESS_PREFIX = "https://embed.gog.com/on_login_success"
TOKEN_URL = "https://auth.gog.com/token"
USER_AGENT = "Nebula/0.1 (Linux)"


class GogAuthError(RuntimeError):
    """Raised when GOG authentication or an API request fails."""


@dataclass
class GogTokens:
    access_token: str
    refresh_token: str
    expires_at: float
    user_id: str = ""
    username: str = ""

    @property
    def is_expired(self) -> bool:
        return time.time() >= (self.expires_at - 60)

    def to_dict(self) -> dict[str, Any]:
        return {
            "access_token": self.access_token,
            "refresh_token": self.refresh_token,
            "expires_at": self.expires_at,
            "user_id": self.user_id,
            "username": self.username,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "GogTokens | None":
        access = data.get("access_token")
        refresh = data.get("refresh_token")
        if not access or not refresh:
            return None
        expires_at = float(data.get("expires_at") or 0)
        if not expires_at and data.get("expires_in"):
            expires_at = time.time() + float(data["expires_in"])
        return cls(
            access_token=str(access),
            refresh_token=str(refresh),
            expires_at=expires_at,
            user_id=str(data.get("user_id") or ""),
            username=str(data.get("username") or ""),
        )


def build_login_url() -> str:
    params = urllib.parse.urlencode(
        {
            "client_id": GALAXY_CLIENT_ID,
            "redirect_uri": REDIRECT_URI,
            "response_type": "code",
            "layout": "client2",
        }
    )
    return f"https://auth.gog.com/auth?{params}"


def extract_auth_code(url_or_code: str) -> str | None:
    """Extracts the OAuth authorization code from a redirect URL or raw code."""
    text = (url_or_code or "").strip()
    if not text:
        return None
    if "://" in text or "?" in text:
        parsed = urllib.parse.urlparse(text)
        query = urllib.parse.parse_qs(parsed.query)
        codes = query.get("code")
        if codes and codes[0].strip():
            return codes[0].strip()
        return None
    # Bare code fallback (no whitespace, reasonable length)
    if any(ch.isspace() for ch in text) or len(text) < 8:
        return None
    return text


@dataclass
class AccountSummary:
    user_id: str
    username: str
    active: bool = False


def tokens_path() -> Path:
    return config_dir() / "tokens.json"


def accounts_path() -> Path:
    return config_dir() / "accounts.json"


def _account_key(tokens: GogTokens) -> str:
    return (tokens.user_id or tokens.username or "default").strip()


def _load_accounts_store() -> dict[str, Any]:
    p = accounts_path()
    if p.is_file():
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(raw, dict) and isinstance(raw.get("accounts"), dict):
                return raw
        except (OSError, ValueError):
            pass
        return {"active_user_id": "", "accounts": {}}
    # Transparently migrate legacy single-account tokens.json if present
    legacy = _load_single_tokens_file(tokens_path())
    if legacy:
        key = _account_key(legacy)
        return {"active_user_id": key, "accounts": {key: legacy.to_dict()}}
    return {"active_user_id": "", "accounts": {}}


def _save_accounts_store(store: dict[str, Any]) -> None:
    _atomic_write_json(accounts_path(), store, mode=0o600)


def _load_single_tokens_file(path: Path) -> GogTokens | None:
    if not path.is_file():
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if isinstance(raw, dict):
        if GALAXY_CLIENT_ID in raw and isinstance(raw[GALAXY_CLIENT_ID], dict):
            raw = raw[GALAXY_CLIENT_ID]
        return GogTokens.from_dict(raw)
    return None


def lgogdownloader_tokens_path() -> Path:
    base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "lgogdownloader" / "galaxy_tokens.json"


def load_tokens() -> GogTokens | None:
    """Loads the active account's saved tokens, falling back to tokens.json or lgogdownloader."""
    store = _load_accounts_store()
    active_id = str(store.get("active_user_id") or "")
    accounts = store.get("accounts") or {}
    if active_id and active_id in accounts:
        tok = GogTokens.from_dict(accounts[active_id])
        if tok:
            if not accounts_path().exists():
                save_tokens(tok)
            return tok
    if accounts_path().exists():
        # An explicit empty account store records sign-out. Do not silently
        # restore credentials from another application's readonly token file.
        return None
    for path in (tokens_path(), lgogdownloader_tokens_path()):
        tok = _load_single_tokens_file(path)
        if tok:
            save_tokens(tok)
            return tok
    return None


def list_accounts() -> list[AccountSummary]:
    """Returns all connected GOG accounts with the active account marked."""
    store = _load_accounts_store()
    active_id = str(store.get("active_user_id") or "")
    accounts = store.get("accounts") or {}
    out: list[AccountSummary] = []
    for key, raw in accounts.items():
        if not isinstance(raw, dict):
            continue
        out.append(
            AccountSummary(
                user_id=str(raw.get("user_id") or key),
                username=str(raw.get("username") or raw.get("user_id") or key),
                active=(key == active_id),
            )
        )
    out.sort(key=lambda a: (not a.active, a.username.lower()))
    return out


@serialized_account_update
def save_tokens(tokens: GogTokens, *, activate: bool = True, previous_user_id: str | None = None) -> None:
    store = _load_accounts_store()
    key = _account_key(tokens)
    if not activate:
        previous_key = previous_user_id or key
        accounts = store.get("accounts") or {}
        if previous_key not in accounts:
            return  # Sign-out or account removal wins over an in-flight refresh.
        was_active = store.get("active_user_id") == previous_key
        if previous_key != key:
            accounts.pop(previous_key)
            if was_active:
                store["active_user_id"] = key
        accounts[key] = tokens.to_dict()
        store["accounts"] = accounts
        _save_accounts_store(store)
        if was_active:
            _atomic_write_json(tokens_path(), tokens.to_dict(), mode=0o600)
        return
    store.setdefault("accounts", {})[key] = tokens.to_dict()
    store["active_user_id"] = key
    _save_accounts_store(store)
    _atomic_write_json(tokens_path(), tokens.to_dict(), mode=0o600)


@serialized_account_update
def _switch_account_tokens(user_id: str) -> GogTokens:
    """Switches the active GOG account to user_id and updates tokens.json."""
    store = _load_accounts_store()
    accounts = store.get("accounts") or {}
    target_key = ""
    if user_id in accounts:
        target_key = user_id
    else:
        for k, raw in accounts.items():
            if isinstance(raw, dict) and str(raw.get("user_id") or "") == user_id:
                target_key = k
                break
    if not target_key:
        raise GogAuthError(f"Account '{user_id}' is not signed in.")
    tok = GogTokens.from_dict(accounts[target_key])
    if not tok:
        raise GogAuthError(f"Saved session for '{user_id}' is invalid.")
    store["active_user_id"] = target_key
    _save_accounts_store(store)
    _atomic_write_json(tokens_path(), tok.to_dict(), mode=0o600)
    return tok


def switch_account(user_id: str) -> GogTokens:
    tok = _switch_account_tokens(user_id)
    try:
        from .comet import ensure_comet_ready_async, stop_comet

        stop_comet()
        ensure_comet_ready_async(tok)
    except Exception:
        pass
    return tok


@serialized_account_update
def remove_account(user_id: str | None = None) -> GogTokens | None:
    """Signs out user_id (or active account). Returns the newly active account if any remain."""
    store = _load_accounts_store()
    accounts = store.get("accounts") or {}
    active_id = str(store.get("active_user_id") or "")
    target = user_id or active_id
    removed_key = ""
    if target in accounts:
        removed_key = target
    else:
        for k, raw in list(accounts.items()):
            if isinstance(raw, dict) and str(raw.get("user_id") or "") == target:
                removed_key = k
                break
    if removed_key:
        accounts.pop(removed_key, None)

    remaining_keys = list(accounts.keys())
    if not remaining_keys:
        store["active_user_id"] = ""
        store["accounts"] = {}
        _save_accounts_store(store)
        if tokens_path().exists():
            tokens_path().unlink()
        return None

    next_key = active_id if active_id in accounts else remaining_keys[0]
    store["active_user_id"] = next_key
    _save_accounts_store(store)
    next_tok = GogTokens.from_dict(accounts[next_key])
    if next_tok:
        _atomic_write_json(tokens_path(), next_tok.to_dict(), mode=0o600)
    return next_tok


def clear_tokens() -> None:
    """Signs out the active GOG account (switching to another signed-in account if one exists)."""
    remove_account(None)


@serialized_account_update
def clear_all_accounts() -> None:
    """Signs out all connected GOG accounts."""
    _save_accounts_store({"active_user_id": "", "accounts": {}})
    tokens_path().unlink(missing_ok=True)


def _http_json(
    url: str,
    headers: dict[str, str] | None = None,
    timeout: float = 20.0,
) -> Any:
    req_headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, headers=req_headers)
    try:
        with open_https(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = ""
        try:
            body = exc.read().decode("utf-8", "replace")[:300]
        except Exception:
            pass
        raise GogAuthError(f"GOG returned HTTP {exc.code}: {body or exc.reason}") from exc
    except urllib.error.URLError as exc:
        raise GogAuthError(f"Could not reach GOG: {exc.reason}") from exc
    except ValueError as exc:
        raise GogAuthError(f"Invalid response from GOG: {exc}") from exc


def exchange_code(code: str) -> GogTokens:
    """Exchanges an OAuth2 authorization code for access and refresh tokens."""
    params = urllib.parse.urlencode(
        {
            "client_id": GALAXY_CLIENT_ID,
            "client_secret": GALAXY_CLIENT_SECRET,
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": REDIRECT_URI,
        }
    )
    data = _http_json(f"{TOKEN_URL}?{params}")
    tokens = GogTokens.from_dict(data)
    if not tokens:
        raise GogAuthError("GOG did not return an access token.")
    try:
        info = fetch_user_info(tokens)
        tokens.username = info.get("username") or tokens.username
        tokens.user_id = str(info.get("galaxyUserId") or tokens.user_id or info.get("userId") or "")
    except GogAuthError:
        pass
    save_tokens(tokens)
    return tokens


def refresh_tokens(tokens: GogTokens) -> GogTokens:
    """Refreshes an expired access token using the saved refresh token."""
    params = urllib.parse.urlencode(
        {
            "client_id": GALAXY_CLIENT_ID,
            "client_secret": GALAXY_CLIENT_SECRET,
            "grant_type": "refresh_token",
            "refresh_token": tokens.refresh_token,
        }
    )
    data = _http_json(f"{TOKEN_URL}?{params}")
    refreshed = GogTokens.from_dict(data)
    if not refreshed:
        raise GogAuthError("Could not refresh your GOG session. Please sign in again.")
    if not refreshed.username:
        refreshed.username = tokens.username
    if not refreshed.user_id:
        refreshed.user_id = tokens.user_id
    save_tokens(refreshed, activate=False, previous_user_id=_account_key(tokens))
    return refreshed


def ensure_valid_tokens() -> GogTokens | None:
    tokens = load_tokens()
    if not tokens:
        return None
    if tokens.is_expired:
        tokens = refresh_tokens(tokens)
    return tokens


def _auth_headers(tokens: GogTokens) -> dict[str, str]:
    return {"Authorization": f"Bearer {tokens.access_token}"}


def fetch_user_info(tokens: GogTokens) -> dict[str, Any]:
    return _http_json("https://embed.gog.com/userData.json", headers=_auth_headers(tokens))


@dataclass
class RemoteGame:
    product_id: int
    title: str
    slug: str
    cover_url: str
    works_on_linux: bool
    works_on_windows: bool
    works_on_mac: bool
    category: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "product_id": self.product_id,
            "title": self.title,
            "slug": self.slug,
            "cover_url": self.cover_url,
            "works_on_linux": self.works_on_linux,
            "works_on_windows": self.works_on_windows,
            "works_on_mac": self.works_on_mac,
            "category": self.category,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "RemoteGame | None":
        pid = int(data.get("product_id") or 0)
        title = str(data.get("title") or "").strip()
        if not pid or not title:
            return None
        raw_cover = str(data.get("cover_url") or "")
        if raw_cover.endswith(("_product_tile_256_2x.jpg", "_196.jpg")):
            raw_cover = raw_cover.rsplit("_", 4 if "_product_tile_256_2x" in raw_cover else 1)[0] + ".jpg"
        return cls(
            product_id=pid,
            title=title,
            slug=str(data.get("slug") or ""),
            cover_url=raw_cover,
            works_on_linux=bool(data.get("works_on_linux")),
            works_on_windows=bool(data.get("works_on_windows")),
            works_on_mac=bool(data.get("works_on_mac")),
            category=str(data.get("category") or ""),
        )


def fetch_owned_games(
    tokens: GogTokens,
    on_progress: Callable[[int, int], None] | None = None,
) -> list[RemoteGame]:
    """Fetches all owned games from the signed-in GOG account."""
    if tokens.is_expired:
        tokens = refresh_tokens(tokens)

    games: list[RemoteGame] = []
    seen_ids: set[int] = set()
    page = 1
    total_pages = 1
    while page <= total_pages:
        url = (
            "https://embed.gog.com/account/getFilteredProducts"
            f"?mediaType=1&sortBy=title&page={page}"
        )
        data = _http_json(url, headers=_auth_headers(tokens))
        if not isinstance(data, dict) or not isinstance(data.get("products"), list):
            raise GogAuthError("GOG returned an invalid library page. Please refresh again.")
        raw_pages = data.get("totalPages", 1)
        try:
            pages = int(raw_pages)
        except (TypeError, ValueError, OverflowError):
            raise GogAuthError("GOG returned an invalid library page count.") from None
        if isinstance(raw_pages, bool) or pages < 0 or pages > 10000 or (pages == 0 and data["products"]):
            raise GogAuthError("GOG returned an invalid library page count.")
        total_pages = max(total_pages, pages)
        if on_progress:
            on_progress(page, total_pages)
        previous_count = len(games)
        for item in data["products"]:
            if not isinstance(item, dict):
                continue
            try:
                pid = int(item.get("id") or 0)
            except (ValueError, TypeError, OverflowError):
                continue
            title = str(item.get("title") or "").strip()
            if pid <= 0 or not title or pid in seen_ids:
                continue
            seen_ids.add(pid)
            image = str(item.get("image") or "")
            if image.startswith("//"):
                image = "https:" + image
            if image and not image.endswith((".jpg", ".png", ".webp")):
                image = image + ".jpg"
            works = item.get("worksOn") or {}
            if not isinstance(works, dict):
                works = {}
            games.append(
                RemoteGame(
                    product_id=pid,
                    title=title,
                    slug=str(item.get("slug") or ""),
                    cover_url=image,
                    works_on_linux=bool(works.get("Linux")),
                    works_on_windows=bool(works.get("Windows")),
                    works_on_mac=bool(works.get("Mac")),
                    category=str(item.get("category") or ""),
                )
            )
        if (page < total_pages or page > 1) and len(games) == previous_count:
            raise GogAuthError("GOG repeated or returned an empty library page. Please refresh again.")
        page += 1
    return games


@dataclass
class RemoteInstaller:
    os_name: str  # "linux" | "windows" | "mac"
    name: str
    version: str
    language: str
    size_text: str
    downlink: str


def pick_preferred_installer(
    installers: list[RemoteInstaller],
    target_os: str | None = None,
    preferred_lang: str = "english",
) -> RemoteInstaller | None:
    """Picks the best offline installer for the current OS (Linux prefers Linux then Windows)."""
    if not installers:
        return None
    if target_os is None:
        import sys

        if sys.platform == "darwin":
            target_os = "mac"
        elif sys.platform == "win32":
            target_os = "windows"
        else:
            target_os = "linux"

    target_os = {"macos": "mac", "osx": "mac", "darwin": "mac", "win32": "windows"}.get(
        target_os.lower(), target_os.lower()
    )
    if target_os == "mac":
        os_order = {"mac": 0, "windows": 1}
    elif target_os == "windows":
        os_order = {"windows": 0}
    elif target_os == "linux":
        os_order = {"linux": 0, "windows": 1}
    else:
        return None

    installers = [inst for inst in installers if (inst.os_name or "").lower() in os_order]
    if not installers:
        return None

    lang_needle = preferred_lang.lower()

    def sort_key(inst: RemoteInstaller) -> tuple[int, int, str]:
        os_rank = os_order.get((inst.os_name or "").lower(), 9)
        lang_rank = 0 if lang_needle in (inst.language or "").lower() else 1
        return (os_rank, lang_rank, inst.name.lower())

    return sorted(installers, key=sort_key)[0]


@dataclass
class RemoteExtra:
    name: str
    extra_type: str
    size_text: str
    downlink: str


@dataclass
class RemoteDlc:
    title: str
    installers: list[RemoteInstaller]


@dataclass
class GameAccountDetails:
    installers: list[RemoteInstaller]
    extras: list[RemoteExtra]
    dlcs: list[RemoteDlc]
    changelog: str = ""
    cd_key: str = ""


def _installer_base_name(name: str) -> str:
    """Normalizes a GOG installer title by stripping '(Part 1 of 2)' / '(1/2)' suffixes."""
    cleaned = re.sub(r"\s*\((?:part\s+\d+\s+of\s+\d+|\d+\s*/\s*\d+)\)\s*$", "", name or "", flags=re.I)
    return cleaned.strip().lower()


def find_installer_parts(
    installers: list[RemoteInstaller],
    chosen: RemoteInstaller,
) -> list[RemoteInstaller]:
    """Returns all parts belonging to the same GOG offline installer (e.g. .exe + .bin parts).

    GOG's gameDetails API frequently leaves `version` blank on Part 2+ (.bin) entries,
    so we match by (os_name, language) and either matching/empty version or matching base name.
    """
    if chosen.os_name != "windows":
        return [chosen]
    base = _installer_base_name(chosen.name)
    parts: list[RemoteInstaller] = []
    for item in installers:
        if item.os_name != chosen.os_name or item.language != chosen.language:
            continue
        same_ver = (
            not item.version
            or not chosen.version
            or item.version == chosen.version
        )
        same_base = (not base) or (_installer_base_name(item.name) == base)
        if same_ver and same_base:
            parts.append(item)
    return parts if parts else [chosen]


def _parse_installers_block(downloads_raw: Any) -> list[RemoteInstaller]:
    installers: list[RemoteInstaller] = []
    for entry in downloads_raw or []:
        if not isinstance(entry, list) or len(entry) < 2:
            continue
        language = str(entry[0])
        by_os = entry[1]
        if not isinstance(by_os, dict):
            continue
        for os_key in ("linux", "windows", "mac"):
            for item in by_os.get(os_key) or []:
                if not isinstance(item, dict):
                    continue
                manual_url = str(item.get("manualUrl") or "")
                if not manual_url:
                    continue
                if manual_url.startswith("/"):
                    manual_url = "https://www.gog.com" + manual_url
                installers.append(
                    RemoteInstaller(
                        os_name=os_key,
                        name=str(item.get("name") or ""),
                        version=str(item.get("version") or ""),
                        language=language,
                        size_text=str(item.get("size") or ""),
                        downlink=manual_url,
                    )
                )
    return installers


def parse_game_account_details(data: dict[str, Any]) -> GameAccountDetails:
    """Parses embed.gog.com/account/gameDetails/{id}.json into structured details."""
    installers = _parse_installers_block(data.get("downloads"))

    extras: list[RemoteExtra] = []
    for item in data.get("extras") or []:
        if not isinstance(item, dict):
            continue
        manual_url = str(item.get("manualUrl") or "")
        if not manual_url:
            continue
        if manual_url.startswith("/"):
            manual_url = "https://www.gog.com" + manual_url
        extras.append(
            RemoteExtra(
                name=str(item.get("name") or "Bonus Content"),
                extra_type=str(item.get("type") or "extra").replace("_", " ").title(),
                size_text=str(item.get("info") or item.get("size") or ""),
                downlink=manual_url,
            )
        )

    dlcs: list[RemoteDlc] = []
    for dlc_item in data.get("dlcs") or []:
        if not isinstance(dlc_item, dict):
            continue
        dlc_title = str(dlc_item.get("title") or "").strip()
        dlc_insts = _parse_installers_block(dlc_item.get("downloads"))
        if dlc_title and dlc_insts:
            dlcs.append(RemoteDlc(title=dlc_title, installers=dlc_insts))

    changelog = str(data.get("changelog") or "").strip()
    cd_key = str(data.get("cdKey") or "").strip()
    return GameAccountDetails(
        installers=installers,
        extras=extras,
        dlcs=dlcs,
        changelog=changelog,
        cd_key=cd_key,
    )


def fetch_game_account_details(tokens: GogTokens, product_id: int) -> GameAccountDetails:
    """Fetches installers, bonus extras, owned DLCs, changelog, and CD key from GOG."""
    if tokens.is_expired:
        tokens = refresh_tokens(tokens)
    url = f"https://embed.gog.com/account/gameDetails/{product_id}.json"
    data = _http_json(url, headers=_auth_headers(tokens))
    return parse_game_account_details(data if isinstance(data, dict) else {})


def fetch_game_downloads(
    tokens: GogTokens, product_id: int
) -> tuple[list[RemoteInstaller], list[RemoteExtra]]:
    """Returns (offline_installers, bonus_extras) available for a GOG product."""
    details = fetch_game_account_details(tokens, product_id)
    return details.installers, details.extras


def fetch_wishlist_ids(tokens: GogTokens) -> list[int]:
    """Returns product IDs on the signed-in user's GOG wishlist."""
    if tokens.is_expired:
        tokens = refresh_tokens(tokens)
    data = _http_json("https://embed.gog.com/user/wishlist.json", headers=_auth_headers(tokens))
    products = data.get("wishlist") if isinstance(data, dict) else None
    if isinstance(products, dict):
        return [int(k) for k, v in products.items() if v and str(k).isdigit()]
    return []


def fetch_game_installers(tokens: GogTokens, product_id: int) -> list[RemoteInstaller]:
    """Returns offline installers available for a GOG product."""
    installers, _ = fetch_game_downloads(tokens, product_id)
    return installers


def download_installer(
    tokens: GogTokens,
    downlink: str,
    dest_dir: Path,
    on_progress: Callable[[int, int, str], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> Path:
    """Downloads an offline installer from GOG with Bearer auth and progress."""
    require_https(downlink)
    if tokens.is_expired:
        tokens = refresh_tokens(tokens)
    dest_dir.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(
        downlink,
        headers={"User-Agent": USER_AGENT, **gog_headers(downlink, tokens.access_token)},
    )
    with open_https(req, timeout=30) as resp:
        final_url = resp.geturl()
        raw_name = Path(urllib.parse.urlparse(final_url).path).name or "gog_installer.sh"
        filename = urllib.parse.unquote(raw_name).replace("\\", "/").split("/")[-1].strip()
        if not filename or filename in (".", "..") or ".." in Path(filename).parts:
            filename = "gog_installer.sh"
        total = int(resp.headers.get("Content-Length") or 0)
        dest_root = dest_dir.resolve()
        dest_path = (dest_root / filename).resolve()
        if not dest_path.is_relative_to(dest_root):
            filename = "gog_installer.sh"
            dest_path = dest_root / filename
        part_path = dest_root / (filename + ".part")
        downloaded = 0
        with open(part_path, "wb") as out:
            while True:
                if cancel_event and cancel_event.is_set():
                    out.close()
                    part_path.unlink(missing_ok=True)
                    raise GogAuthError("Download cancelled.")
                chunk = resp.read(256 * 1024)
                if not chunk:
                    break
                out.write(chunk)
                downloaded += len(chunk)
                if on_progress:
                    on_progress(downloaded, total, filename)
        if total and downloaded != total:
            raise GogAuthError("Download was interrupted or its size changed. Retry the download.")
        os.replace(part_path, dest_path)
        return dest_path
