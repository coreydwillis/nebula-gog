"""Official GOG Galaxy Cloud Saves protocol client with automatic local backups.

Protocol endpoints, without_new_session token exchange, and gzip/ETag conventions
reference frebergguru/gog-manager (GPL-3.0-or-later):
https://github.com/frebergguru/gog-manager
"""
from __future__ import annotations

import datetime
import gzip
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from .network import open_https

from .. import VERSION
from .config import _atomic_write_json, config_dir, data_dir
from .gog_auth import GogTokens, ensure_valid_tokens

COMPONENT_VERSION = "2.0.51"
USER_AGENT = f"Nebula/{VERSION}"
SAME_TIME_TOLERANCE = 2.0  # seconds


class CloudSaveError(RuntimeError):
    """Raised when a GOG Cloud Saves operation fails."""


class CloudNotSupportedError(CloudSaveError):
    """Raised when GOG does not have cloud saves enabled for a game."""


class CloudConflictError(CloudSaveError):
    """Raised before any transfers when a sync needs an explicit conflict choice."""


@dataclass
class CloudLocation:
    name: str
    template: str
    local_dir: Path | None = None


@dataclass
class CloudFileStatus:
    location: str
    rel_path: str
    local_path: Path | None
    cloud_etag: str = ""
    cloud_mtime: float = 0.0
    local_md5: str = ""
    local_mtime: float = 0.0
    action: str = "same"  # "same" | "download" | "upload" | "conflict"
    cloud_exists: bool = False


@dataclass
class CloudSession:
    product_id: int
    client_id: str
    user_id: str
    token: str
    locations: list[CloudLocation] = field(default_factory=list)


# ---- Saved per-game local folder overrides ----


def cloud_folders_path() -> Path:
    return config_dir() / "cloud_folders.json"


def load_cloud_folders() -> dict[str, str]:
    p = cloud_folders_path()
    if not p.is_file():
        return {}
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            return {str(k): str(v) for k, v in raw.items()}
    except (OSError, ValueError):
        pass
    return {}


def set_cloud_folder(game_key: str, folder: Path | str) -> None:
    folders = load_cloud_folders()
    folders[game_key] = str(folder)
    _atomic_write_json(cloud_folders_path(), folders)


def get_cloud_folder(game_key: str) -> Path | None:
    val = load_cloud_folders().get(game_key)
    return Path(val) if val else None


# ---- HTTP helpers ----


def _http_bytes(
    url: str,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    body: bytes | None = None,
    timeout: float = 25.0,
) -> tuple[int, dict[str, str], bytes]:
    req_headers = {"User-Agent": USER_AGENT}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, data=body, headers=req_headers, method=method)
    try:
        with open_https(req, timeout=timeout) as resp:
            raw = resp.read()
            resp_headers = {k.lower(): v for k, v in resp.headers.items()}
            return resp.status, resp_headers, raw
    except urllib.error.HTTPError as exc:
        err_body = b""
        try:
            err_body = exc.read()
        except Exception:
            pass
        return exc.code, {}, err_body
    except urllib.error.URLError as exc:
        raise CloudSaveError(f"Could not reach GOG Cloud Storage: {exc.reason}") from exc


def _decompress_json(raw: bytes) -> Any:
    try:
        return json.loads(raw.decode("utf-8"))
    except Exception:
        pass
    for wbits in (zlib.MAX_WBITS, zlib.MAX_WBITS | 32, -zlib.MAX_WBITS):
        try:
            return json.loads(zlib.decompress(raw, wbits).decode("utf-8"))
        except Exception:
            continue
    raise CloudSaveError("Could not decode GOG build manifest.")


def parse_cloud_locations(
    config_data: dict[str, Any],
    client_id: str,
    runner_kind: str = "native",
) -> list[CloudLocation]:
    """Parses GOG remote-config cloudStorage locations for the active platform."""
    content = config_data.get("content")
    if not isinstance(content, dict):
        return []

    if runner_kind in ("wine", "proton"):
        os_order = ("Windows", "Linux", "OSX", "Mac")
    elif sys.platform == "darwin":
        os_order = ("OSX", "Mac", "Windows", "Linux")
    elif os.name == "nt" or sys.platform.startswith("win"):
        os_order = ("Windows", "Linux", "OSX", "Mac")
    else:
        os_order = ("Linux", "Windows", "OSX", "Mac")

    locations: list[CloudLocation] = []
    for os_key in os_order:
        os_block = content.get(os_key)
        if not isinstance(os_block, dict):
            continue
        cs = os_block.get("cloudStorage")
        if not isinstance(cs, dict) or not cs.get("enabled"):
            continue
        for loc in cs.get("locations") or []:
            if not isinstance(loc, dict):
                continue
            name = str(loc.get("name") or "").strip()
            tmpl = str(loc.get("location") or "").strip()
            if name and not any(x.name == name for x in locations):
                locations.append(CloudLocation(name=name, template=tmpl))
        if locations:
            break
    return locations


def _resolve_location_dir(
    loc: CloudLocation,
    game_key: str,
    install_dir: str = "",
    runner_kind: str = "native",
) -> Path | None:
    override = get_cloud_folder(game_key)
    if override:
        return override
    if "<?INSTALL?>" in loc.template:
        if not install_dir:
            return None
        inst = Path(install_dir)
        rel = loc.template.replace("<?INSTALL?>", "").lstrip("/\\").replace("\\", "/")
        return inst / rel if rel else inst

    if runner_kind in ("wine", "proton"):
        if not install_dir:
            return None
        inst = Path(install_dir)
        pfx = inst / ("proton-prefix/pfx" if runner_kind == "proton" else "prefix")
        user_dir = pfx / "drive_c/users/steamuser"
        if not user_dir.is_dir():
            user_dir = pfx / "drive_c/users" / os.environ.get("USER", "user")
        replacements = {
            "<?APPLICATION_DATA_LOCAL?>": str(user_dir / "AppData/Local"),
            "<?APPLICATION_DATA_LOCAL_LOW?>": str(user_dir / "AppData/LocalLow"),
            "<?APPLICATION_DATA_ROAMING?>": str(user_dir / "AppData/Roaming"),
            "<?DOCUMENTS?>": str(user_dir / "Documents"),
            "<?SAVED_GAMES?>": str(user_dir / "Saved Games"),
            "<?COMMON_APPLICATION_DATA?>": str(pfx / "drive_c/ProgramData"),
        }
    else:
        home = Path.home()
        if sys.platform == "darwin":
            app_support = home / "Library" / "Application Support"
            replacements = {
                "<?APPLICATION_SUPPORT?>": str(app_support),
                "<?APPLICATION_DATA_LOCAL?>": str(app_support),
                "<?APPLICATION_DATA_LOCAL_LOW?>": str(app_support),
                "<?APPLICATION_DATA_ROAMING?>": str(app_support),
                "<?DOCUMENTS?>": str(home / "Documents"),
                "<?SAVED_GAMES?>": str(app_support),
                "<?PREFERENCES?>": str(home / "Library" / "Preferences"),
                "<?HOME?>": str(home),
            }
        elif os.name == "nt" or sys.platform.startswith("win"):
            local_app = Path(os.environ.get("LOCALAPPDATA") or (home / "AppData" / "Local"))
            roaming_app = Path(os.environ.get("APPDATA") or (home / "AppData" / "Roaming"))
            local_low = home / "AppData" / "LocalLow"
            program_data = Path(os.environ.get("PROGRAMDATA") or r"C:\ProgramData")
            replacements = {
                "<?APPLICATION_DATA_LOCAL?>": str(local_app),
                "<?APPLICATION_DATA_LOCAL_LOW?>": str(local_low),
                "<?APPLICATION_DATA_ROAMING?>": str(roaming_app),
                "<?DOCUMENTS?>": str(home / "Documents"),
                "<?SAVED_GAMES?>": str(home / "Saved Games"),
                "<?COMMON_APPLICATION_DATA?>": str(program_data),
                "<?HOME?>": str(home),
            }
        else:
            xdg_data = Path(os.environ.get("XDG_DATA_HOME") or (home / ".local" / "share"))
            xdg_config = Path(os.environ.get("XDG_CONFIG_HOME") or (home / ".config"))
            replacements = {
                "<?XDG_DATA_HOME?>": str(xdg_data),
                "<?XDG_CONFIG_HOME?>": str(xdg_config),
                "<?APPLICATION_DATA_LOCAL?>": str(xdg_data),
                "<?APPLICATION_DATA_LOCAL_LOW?>": str(xdg_data),
                "<?APPLICATION_DATA_ROAMING?>": str(xdg_config),
                "<?DOCUMENTS?>": str(home / "Documents"),
                "<?SAVED_GAMES?>": str(xdg_data),
                "<?HOME?>": str(home),
            }

    resolved = loc.template
    for token, target in replacements.items():
        if token in resolved:
            resolved = resolved.replace(token, target)
            if os.name != "nt":
                resolved = resolved.replace("\\", "/")
            return Path(resolved)

    if resolved.startswith("~/"):
        return Path(resolved).expanduser()
    return None


def open_cloud_session(
    product_id: int,
    game_key: str,
    install_dir: str = "",
    runner_kind: str = "native",
    tokens: GogTokens | None = None,
) -> CloudSession:
    """Authenticates a game-scoped GOG Cloud Saves session and resolves save folders."""
    tok = tokens or ensure_valid_tokens()
    if not tok:
        raise CloudSaveError("Sign in to GOG first to use Cloud Saves.")

    # 1. Fetch newest Galaxy v2 build to get game's clientId & clientSecret
    if runner_kind in ("wine", "proton") or os.name == "nt" or sys.platform.startswith("win"):
        build_os_candidates = ("windows",)
    elif sys.platform == "darwin":
        build_os_candidates = ("osx", "windows")
    else:
        build_os_candidates = ("linux", "windows")

    items = None
    for os_slug in build_os_candidates:
        builds_url = f"https://content-system.gog.com/products/{product_id}/os/{os_slug}/builds?generation=2"
        code, _, raw = _http_bytes(builds_url)
        if code != 200:
            continue
        builds = _decompress_json(raw)
        cand_items = builds.get("items") if isinstance(builds, dict) else None
        if cand_items:
            items = cand_items
            break
    if not items:
        raise CloudNotSupportedError("This game has no GOG Galaxy build with Cloud Saves.")
    manifest_url = str(items[0].get("link") or "")
    if not manifest_url:
        raise CloudNotSupportedError("Could not locate GOG Galaxy build manifest.")

    mcode, _, mraw = _http_bytes(manifest_url)
    if mcode != 200:
        raise CloudSaveError(f"Could not read build manifest (HTTP {mcode}).")
    manifest = _decompress_json(mraw)
    client_id = str(manifest.get("clientId") or "")
    client_secret = str(manifest.get("clientSecret") or "")
    if not client_id or not client_secret:
        raise CloudNotSupportedError("This game does not advertise a GOG Galaxy client ID.")

    # 2. Mint game-scoped access token without invalidating the main session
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
        raise CloudSaveError(f"GOG rejected game cloud-save token request (HTTP {tcode}).")
    tdata = _decompress_json(traw)
    game_token = str(tdata.get("access_token") or "")
    user_id = str(tdata.get("user_id") or tok.user_id or "")
    if not game_token or not user_id:
        raise CloudSaveError("GOG did not return a valid cloud-save token.")

    # 3. Fetch cloudStorage locations from remote-config
    cfg_url = (
        f"https://remote-config.gog.com/components/galaxy_client/clients/{client_id}"
        f"?component_version={COMPONENT_VERSION}"
    )
    ccode, _, craw = _http_bytes(cfg_url)
    if ccode != 200:
        raise CloudNotSupportedError("GOG Cloud Saves are not configured for this game.")
    locations = parse_cloud_locations(_decompress_json(craw), client_id, runner_kind=runner_kind)
    if not locations:
        raise CloudNotSupportedError("GOG Cloud Saves are not enabled for this game.")

    for loc in locations:
        loc.local_dir = _resolve_location_dir(loc, game_key, install_dir, runner_kind)

    return CloudSession(
        product_id=product_id,
        client_id=client_id,
        user_id=user_id,
        token=game_token,
        locations=locations,
    )


def _parse_iso_time(val: str) -> float:
    if not val:
        return 0.0
    try:
        clean = val.strip().replace("Z", "+00:00")
        parsed = datetime.datetime.fromisoformat(clean)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=datetime.timezone.utc)
        return parsed.timestamp()
    except ValueError:
        return 0.0


def _gzip_and_md5(raw: bytes) -> tuple[bytes, str]:
    gz = gzip.compress(raw, mtime=0)
    return gz, hashlib.md5(gz).hexdigest()


def _file_gzip_md5(path: Path) -> str:
    _, gz_md5 = _gzip_and_md5(path.read_bytes())
    return gz_md5


def _file_md5(path: Path) -> str:
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _safe_subpath(root: Path, rel: str) -> Path | None:
    """Resolves rel inside root, returning None if it escapes root (path traversal)."""
    if not rel or "\x00" in rel or rel.startswith("/") or "\\" in rel:
        return None
    if ".." in Path(rel).parts:
        return None
    root_res = root.resolve()
    target = (root_res / rel).resolve()
    if not target.is_relative_to(root_res):
        return None
    return target


def list_cloud_diff(session: CloudSession) -> list[CloudFileStatus]:
    """Compares local save files against GOG Cloud Storage."""
    url = f"https://cloudstorage.gog.com/v1/{session.user_id}/{session.client_id}"
    code, _, raw = _http_bytes(
        url,
        headers={"Authorization": f"Bearer {session.token}", "Accept": "application/json"},
    )
    if code == 404:
        cloud_items = []
    elif code == 200:
        cloud_items = _decompress_json(raw)
        if not isinstance(cloud_items, list):
            raise CloudSaveError("GOG Cloud Storage returned an invalid file listing.")
    else:
        raise CloudSaveError(f"Could not list GOG Cloud Storage (HTTP {code}).")

    loc_map = {loc.name: loc for loc in session.locations}
    by_key: dict[tuple[str, str], CloudFileStatus] = {}

    for item in cloud_items:
        if not isinstance(item, dict):
            continue
        full_name = str(item.get("name") or "").lstrip("/")
        if "/" not in full_name:
            continue
        loc_name, rel = full_name.split("/", 1)
        if loc_name not in loc_map or not rel or rel.endswith("/"):
            continue
        loc = loc_map[loc_name]
        if loc.local_dir:
            local_p = _safe_subpath(loc.local_dir, rel)
            if local_p is None:
                continue
        else:
            local_p = None
        by_key[(loc_name, rel)] = CloudFileStatus(
            location=loc_name,
            rel_path=rel,
            local_path=local_p,
            cloud_etag=str(item.get("hash") or "").strip('"').lower(),
            cloud_mtime=_parse_iso_time(str(item.get("last_modified") or "")),
            action="download",
            cloud_exists=True,
        )

    # Scan local directories
    for loc in session.locations:
        if not loc.local_dir or not loc.local_dir.is_dir():
            continue
        for p in loc.local_dir.rglob("*"):
            if not p.is_file():
                continue
            rel = p.relative_to(loc.local_dir).as_posix()
            if _safe_subpath(loc.local_dir, rel) is None:
                continue
            st = p.stat()
            local_gz_md5 = _file_gzip_md5(p)
            local_raw_md5 = _file_md5(p)
            key = (loc.name, rel)
            if key not in by_key:
                by_key[key] = CloudFileStatus(
                    location=loc.name,
                    rel_path=rel,
                    local_path=p,
                    local_md5=local_gz_md5,
                    local_mtime=st.st_mtime,
                    action="upload",
                )
            else:
                entry = by_key[key]
                entry.local_path = p
                entry.local_md5 = local_gz_md5
                entry.local_mtime = st.st_mtime
                if entry.cloud_etag and entry.cloud_etag in (local_gz_md5, local_raw_md5):
                    entry.action = "same"
                elif entry.cloud_mtime <= 0 or abs(entry.local_mtime - entry.cloud_mtime) <= SAME_TIME_TOLERANCE:
                    entry.action = "conflict"
                elif entry.local_mtime > entry.cloud_mtime:
                    entry.action = "upload"
                else:
                    entry.action = "download"

    return sorted(by_key.values(), key=lambda f: (f.location, f.rel_path))


def _backup_local_file(game_key: str, rel_path: str, local_path: Path) -> None:
    if not local_path.is_file():
        return
    stamp = time.strftime("%Y%m%d-%H%M%S")
    safe_key = re.sub(r"[^A-Za-z0-9._-]+", "_", game_key).strip("._") or "game"
    backup_parent = data_dir() / "cloud_backups" / safe_key
    backup_parent.mkdir(parents=True, exist_ok=True)
    backup_root = Path(tempfile.mkdtemp(prefix=f"{stamp}-", dir=backup_parent))
    dest = _safe_subpath(backup_root, rel_path)
    if dest is None:
        raise CloudSaveError("Could not create a contained cloud save backup.")
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(local_path, dest)


def _is_cloud_conflict(f: CloudFileStatus, window_seconds: float = 120.0) -> bool:
    if f.action == "same" or not f.local_path or not f.local_path.is_file():
        return False
    if not (f.cloud_exists or f.cloud_etag):
        return False
    return f.action == "conflict" or (
        f.cloud_mtime > 0 and abs(f.local_mtime - f.cloud_mtime) <= window_seconds
    )


def _transfer_local_path(session: CloudSession, f: CloudFileStatus) -> Path:
    location = next((loc for loc in session.locations if loc.name == f.location), None)
    target = _safe_subpath(location.local_dir, f.rel_path) if location and location.local_dir else None
    if target is None or f.local_path is None or f.local_path.resolve() != target:
        raise CloudSaveError(f"Save path is outside its configured folder: {f.rel_path}.")
    return target


def sync_cloud_saves(
    session: CloudSession,
    game_key: str,
    mode: str = "sync",  # "sync" | "download" | "upload"
    on_progress: Callable[[float, str], None] | None = None,
) -> tuple[int, int]:
    """Performs cloud save sync. Returns (uploaded_count, downloaded_count)."""
    if mode not in ("sync", "upload", "download"):
        raise ValueError("Cloud sync mode must be sync, upload, or download.")
    files = list_cloud_diff(session)
    if mode == "sync" and any(_is_cloud_conflict(f) for f in files):
        raise CloudConflictError("Local and cloud saves differ with conflicting timestamps. Choose Upload or Download.")
    tasks: list[tuple[str, CloudFileStatus]] = []
    for f in files:
        if mode == "download" and (f.cloud_exists or f.cloud_etag) and f.local_path:
            if f.action != "same":
                tasks.append(("download", f))
        elif mode == "upload" and f.local_path and f.local_path.is_file():
            if f.action != "same":
                tasks.append(("upload", f))
        elif mode == "sync":
            if f.action == "download" and f.local_path:
                tasks.append(("download", f))
            elif f.action == "upload" and f.local_path and f.local_path.is_file():
                tasks.append(("upload", f))

    uploaded = 0
    downloaded = 0
    total = len(tasks)
    for idx, (op, f) in enumerate(tasks, start=1):
        if on_progress:
            on_progress(idx / max(1, total), f"{op.title()}ing {f.rel_path}…")
        f.local_path = _transfer_local_path(session, f)
        encoded_rel = urllib.parse.quote(f"{f.location}/{f.rel_path}", safe="/")
        url = f"https://cloudstorage.gog.com/v1/{session.user_id}/{session.client_id}/{encoded_rel}"

        if op == "download" and f.local_path is not None:
            code, hdrs, raw = _http_bytes(
                url,
                headers={"Authorization": f"Bearer {session.token}", "Accept-Encoding": "gzip"},
            )
            if code != 200:
                raise CloudSaveError(f"Failed to download {f.rel_path} (HTTP {code}).")
            f.local_path = _transfer_local_path(session, f)
            data = raw
            if hdrs.get("content-encoding", "").lower() == "gzip" or raw[:2] == b"\x1f\x8b":
                try:
                    data = gzip.decompress(raw)
                except (OSError, EOFError, zlib.error) as exc:
                    raise CloudSaveError(f"Invalid compressed save: {f.rel_path}.") from exc
            _backup_local_file(game_key, f.rel_path, f.local_path)
            f.local_path.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp_name = tempfile.mkstemp(prefix=".nebula-save-", dir=f.local_path.parent)
            try:
                with os.fdopen(fd, "wb") as handle:
                    handle.write(data)
                if f.cloud_mtime > 0:
                    os.utime(tmp_name, (f.cloud_mtime, f.cloud_mtime))
                os.replace(tmp_name, f.local_path)
            finally:
                Path(tmp_name).unlink(missing_ok=True)
            downloaded += 1

        elif op == "upload" and f.local_path is not None and f.local_path.is_file():
            raw_bytes = f.local_path.read_bytes()
            gz_bytes, etag = _gzip_and_md5(raw_bytes)
            mtime_iso = datetime.datetime.fromtimestamp(
                f.local_mtime or time.time(), tz=datetime.timezone.utc
            ).strftime("%Y-%m-%dT%H:%M:%S+00:00")
            code, _, _ = _http_bytes(
                url,
                method="PUT",
                headers={
                    "Authorization": f"Bearer {session.token}",
                    "Content-Type": "application/octet-stream",
                    "Content-Encoding": "gzip",
                    "Etag": etag,
                    "X-Object-Meta-LocalLastModified": mtime_iso,
                },
                body=gz_bytes,
            )
            if code not in (200, 201, 204):
                raise CloudSaveError(f"Failed to upload {f.rel_path} (HTTP {code}).")
            uploaded += 1

    if on_progress:
        on_progress(1.0, "Cloud saves up to date")
    return uploaded, downloaded


def fetch_cloud_quota(session: CloudSession) -> dict[str, Any]:
    """Returns cloud storage usage and quota info for a game session."""
    url = f"https://cloudstorage.gog.com/v1/{session.user_id}/{session.client_id}"
    code, hdrs, raw = _http_bytes(
        url,
        headers={"Authorization": f"Bearer {session.token}", "Accept": "application/json"},
    )
    used_bytes = int(hdrs.get("x-container-bytes-used") or 0)
    quota_bytes = int(hdrs.get("x-container-meta-quota-bytes") or hdrs.get("x-account-meta-quota-bytes") or 0)
    file_count = int(hdrs.get("x-container-object-count") or 0)
    if code == 200 and raw:
        try:
            items = _decompress_json(raw)
            if isinstance(items, list):
                if not file_count:
                    file_count = len(items)
                if not used_bytes:
                    used_bytes = sum(int(it.get("bytes") or 0) for it in items if isinstance(it, dict))
        except Exception:
            pass
    return {
        "used_bytes": used_bytes,
        "quota_bytes": quota_bytes,
        "file_count": file_count,
    }


def detect_cloud_conflicts(session: CloudSession, *, window_seconds: float = 120.0) -> list[dict[str, Any]]:
    """Detects cloud vs local save files that differ with close modification times."""
    conflicts: list[dict[str, Any]] = []
    for f in list_cloud_diff(session):
        if _is_cloud_conflict(f, window_seconds):
            conflicts.append(
                {
                    "location": f.location,
                    "rel_path": f.rel_path,
                    "local_mtime": f.local_mtime,
                    "cloud_mtime": f.cloud_mtime,
                    "recommended": f.action,
                }
            )
    return conflicts

def is_auto_cloud_sync_enabled(game_key: str) -> bool:
    """Returns True when automatic GOG Cloud Save sync is enabled globally and for game_key."""
    from .config import load_config
    from .user_data import get_user_meta

    if not load_config().get("auto_cloud_sync", True):
        return False
    return bool(get_user_meta(game_key).cloud_sync_enabled)


def auto_sync_cloud_saves(
    product_id: int,
    game_key: str,
    install_dir: str = "",
    *,
    runner_kind: str = "native",
    mode: str = "sync",
) -> tuple[int, int] | None:
    """Best-effort automatic cloud save sync (on install, launch, or game exit).

    Returns (uploaded, downloaded) when a sync ran, or None if disabled,
    unsigned, offline, or the game does not support GOG Cloud Storage.
    """
    if not product_id or not game_key:
        return None
    if not is_auto_cloud_sync_enabled(game_key):
        return None
    try:
        session = open_cloud_session(
            product_id=product_id,
            game_key=game_key,
            install_dir=install_dir,
            runner_kind=runner_kind,
        )
        return sync_cloud_saves(session, game_key, mode=mode)
    except Exception:
        return None
