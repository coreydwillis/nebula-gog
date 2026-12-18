"""Official GOG Galaxy v2 Depot Delta Downloader & Version Rollback engine.

Fetches v2 build metadata and depot manifests from content-system.gog.com /
cdn.gog.com, computes an MD5 file-level delta against an existing install
directory, downloads only changed/missing zlib-compressed chunks via GOG's
secure_link CDN, verifies chunk checksums, and atomically writes updated files.

Supports both delta updates (latest build) and true one-click rollback to any
pinned GalaxyBuild.
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
import urllib.parse
import urllib.request
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from .. import VERSION
from .config import _atomic_write_json
from .dlc_manager import find_goggame_info_files, language_to_code
from .galaxy_builds import GalaxyBuild, set_pinned_build
from .gog_auth import GogTokens, ensure_valid_tokens

USER_AGENT = f"Nebula/{VERSION}"
ProgressCallback = Callable[[float, str], None]


@dataclass
class DepotChunk:
    compressed_md5: str
    md5: str
    compressed_size: int
    size: int


@dataclass
class DepotFile:
    path: str
    chunks: list[DepotChunk] = field(default_factory=list)
    md5: str = ""
    flags: list[str] = field(default_factory=list)

    @property
    def total_size(self) -> int:
        return sum(c.size for c in self.chunks)

    @property
    def compressed_size(self) -> int:
        return sum(c.compressed_size for c in self.chunks)

    @property
    def is_executable(self) -> bool:
        return "executable" in {f.lower() for f in self.flags}


@dataclass
class DeltaPlan:
    files_to_update: list[DepotFile]
    files_skipped: int
    bytes_to_download: int
    total_files: int


def _require_https(url: str) -> str:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or not parsed.netloc:
        raise ValueError(f"Refusing non-HTTPS URL: {url!r}")
    return url


def _fetch_bytes(url: str, *, token: str = "", timeout: int = 30) -> bytes:
    _require_https(url)
    headers = {"User-Agent": USER_AGENT}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _decompress_v2_json(raw: bytes) -> dict[str, Any]:
    """Decompresses GOG Galaxy v2 zlib-compressed (or plain UTF-8) JSON payloads."""
    try:
        data = zlib.decompress(raw)
    except zlib.error:
        data = raw
    parsed = json.loads(data.decode("utf-8", errors="replace"))
    return parsed if isinstance(parsed, dict) else {}


def _galaxy_hash_path(md5_hash: str) -> str:
    h = md5_hash.strip().lower()
    if len(h) < 4:
        raise ValueError(f"Invalid Galaxy hash: {md5_hash!r}")
    return f"{h[0:2]}/{h[2:4]}/{h}"


def _safe_depot_target(install_dir: Path, rel_path: str) -> Path:
    """Validates and resolves a depot-relative file path strictly inside install_dir."""
    norm = (rel_path or "").replace("\\", "/").strip()
    if not norm or norm.startswith("/") or norm.startswith("~"):
        raise ValueError(f"Unsafe absolute depot path: {rel_path!r}")
    parts = [p for p in norm.split("/") if p]
    if not parts or any(p in (".", "..") or ":" in p for p in parts):
        raise ValueError(f"Unsafe traversal depot path: {rel_path!r}")
    root = install_dir.resolve()
    target = (root / Path(*parts)).resolve()
    try:
        target.relative_to(root)
    except ValueError as exc:
        raise ValueError(f"Depot path escapes install directory: {rel_path!r}") from exc
    return target


def parse_build_depots(
    build_meta: dict[str, Any],
    product_id: int,
    language: str = "English",
) -> list[str]:
    """Selects matching depot manifest hashes from a v2 build metadata JSON."""
    lang_code = language_to_code(language).lower()
    lang_short = lang_code.split("-", 1)[0]
    depots = build_meta.get("depots") or []
    hashes: list[str] = []
    seen: set[str] = set()
    for d in depots:
        if not isinstance(d, dict):
            continue
        manifest = str(d.get("manifest") or "").strip()
        if not manifest or manifest in seen:
            continue
        # Filter by productId if present (base game depots match product_id)
        dpid = d.get("productId")
        if dpid is not None and str(dpid) != str(product_id):
            continue
        langs = [str(x).lower() for x in (d.get("languages") or ["*"])]
        if "*" in langs or lang_code in langs or lang_short in langs or "en-us" in langs and lang_short == "en":
            seen.add(manifest)
            hashes.append(manifest)
    return hashes


def parse_depot_manifest(manifest_json: dict[str, Any]) -> list[DepotFile]:
    """Parses a GOG Galaxy v2 depot manifest JSON into DepotFile entries."""
    depot = manifest_json.get("depot") if isinstance(manifest_json.get("depot"), dict) else manifest_json
    items = depot.get("items") or []
    files: list[DepotFile] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        if item.get("type") and item.get("type") != "DepotFile":
            continue
        path = str(item.get("path") or "").strip()
        if not path:
            continue
        chunks: list[DepotChunk] = []
        for ch in item.get("chunks") or []:
            if not isinstance(ch, dict):
                continue
            cmd5 = str(ch.get("compressedMd5") or "").strip()
            md5 = str(ch.get("md5") or "").strip()
            if not cmd5:
                continue
            chunks.append(
                DepotChunk(
                    compressed_md5=cmd5,
                    md5=md5,
                    compressed_size=int(ch.get("compressedSize") or 0),
                    size=int(ch.get("size") or 0),
                )
            )
        file_md5 = str(item.get("md5") or "").strip()
        if not file_md5 and len(chunks) == 1:
            file_md5 = chunks[0].md5
        flags = [str(f) for f in (item.get("flags") or []) if f]
        files.append(DepotFile(path=path, chunks=chunks, md5=file_md5, flags=flags))
    return files


def _file_md5(path: Path) -> str:
    h = hashlib.md5()
    with path.open("rb") as fh:
        while True:
            buf = fh.read(262144)
            if not buf:
                break
            h.update(buf)
    return h.hexdigest()


def plan_depot_delta(install_dir: Path, files: list[DepotFile]) -> DeltaPlan:
    """Compares depot files against install_dir and returns only files needing download."""
    to_update: list[DepotFile] = []
    skipped = 0
    bytes_to_download = 0
    for df in files:
        target = _safe_depot_target(install_dir, df.path)
        if target.is_file() and df.md5:
            try:
                if _file_md5(target).lower() == df.md5.lower():
                    skipped += 1
                    continue
            except OSError:
                pass
        to_update.append(df)
        bytes_to_download += df.compressed_size
    return DeltaPlan(
        files_to_update=to_update,
        files_skipped=skipped,
        bytes_to_download=bytes_to_download,
        total_files=len(files),
    )


def _build_chunk_url(secure_link_data: dict[str, Any], compressed_md5: str) -> str:
    """Formats a GOG CDN secure_link URL for a specific chunk hash."""
    urls = secure_link_data.get("urls") or []
    if not urls or not isinstance(urls[0], dict):
        raise RuntimeError("GOG secure_link returned no CDN URLs.")
    entry = urls[0]
    url_format = str(entry.get("url_format") or "")
    params = dict(entry.get("parameters") or {})
    chunk_path = _galaxy_hash_path(compressed_md5)
    base_path = str(params.get("path") or "").rstrip("/")
    params["path"] = f"{base_path}/{chunk_path}" if base_path else f"/{chunk_path}"
    if url_format:
        formatted = url_format
        for k, v in params.items():
            formatted = formatted.replace("{" + str(k) + "}", str(v))
        return _require_https(formatted)
    endpoint = str(entry.get("endpoint_name") or "")
    raise RuntimeError(f"Unsupported secure_link format from {endpoint}.")


def fetch_secure_link(
    product_id: int, tokens: GogTokens
) -> dict[str, Any]:
    url = (
        f"https://content-system.gog.com/products/{product_id}/secure_link"
        "?generation=2&_version=2&path=/"
    )
    raw = _fetch_bytes(url, token=tokens.access_token, timeout=15)
    parsed = json.loads(raw.decode("utf-8", errors="replace"))
    return parsed if isinstance(parsed, dict) else {}


def _update_goggame_build_info(install_dir: Path, build: GalaxyBuild) -> None:
    """Updates buildId and version in goggame-<id>.info after a depot update/rollback."""
    target = install_dir / f"goggame-{build.product_id}.info"
    for f in find_goggame_info_files(install_dir):
        if f.name == f"goggame-{build.product_id}.info":
            target = f
            break
    payload: dict[str, Any] = {}
    if target.is_file():
        try:
            loaded = json.loads(target.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                payload = loaded
        except (OSError, ValueError):
            payload = {}
    payload.setdefault("gameId", str(build.product_id))
    payload.setdefault("rootGameId", str(build.product_id))
    payload["buildId"] = build.build_id
    if build.version_name:
        payload["version"] = build.version_name
    try:
        _atomic_write_json(target, payload)
    except OSError:
        pass


def apply_galaxy_build(
    build: GalaxyBuild,
    install_dir: str | Path,
    *,
    game_key: str = "",
    language: str = "English",
    pin_after_install: bool = False,
    tokens: GogTokens | None = None,
    progress_cb: ProgressCallback | None = None,
    cancel_event: threading.Event | None = None,
) -> dict[str, Any]:
    """Performs a Galaxy v2 delta update or version rollback into install_dir."""
    def _emit(frac: float, msg: str) -> None:
        if progress_cb:
            progress_cb(max(0.0, min(1.0, frac)), msg)

    if not build.link:
        return {"ok": False, "error": "Selected build has no manifest link."}

    tok = tokens or ensure_valid_tokens()
    if not tok:
        return {"ok": False, "error": "Sign in to GOG to download Galaxy builds."}

    dest_dir = Path(install_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)

    _emit(0.02, f"Fetching build manifest for {build.version_name or build.build_id}...")
    try:
        build_meta = _decompress_v2_json(_fetch_bytes(build.link, token=tok.access_token))
    except Exception as exc:
        return {"ok": False, "error": f"Could not fetch build manifest: {exc}"}

    depot_hashes = parse_build_depots(build_meta, build.product_id, language=language)
    if not depot_hashes:
        return {"ok": False, "error": "No matching Galaxy depots found for this build."}

    all_files: list[DepotFile] = []
    for idx, h in enumerate(depot_hashes):
        if cancel_event and cancel_event.is_set():
            return {"ok": False, "error": "Cancelled."}
        _emit(0.05 + 0.1 * (idx / max(len(depot_hashes), 1)), f"Reading depot manifest {idx + 1}/{len(depot_hashes)}...")
        meta_url = f"https://cdn.gog.com/content-system/v2/meta/{_galaxy_hash_path(h)}"
        try:
            depot_json = _decompress_v2_json(_fetch_bytes(meta_url))
            all_files.extend(parse_depot_manifest(depot_json))
        except Exception as exc:
            return {"ok": False, "error": f"Could not read depot manifest {h}: {exc}"}

    _emit(0.16, f"Checking {len(all_files)} files for changes...")
    try:
        plan = plan_depot_delta(dest_dir, all_files)
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}

    if not plan.files_to_update:
        _update_goggame_build_info(dest_dir, build)
        if game_key:
            set_pinned_build(game_key, build if pin_after_install else None)
        _emit(1.0, f"Already up to date ({plan.files_skipped} files verified).")
        return {
            "ok": True,
            "files_updated": 0,
            "files_skipped": plan.files_skipped,
            "bytes_downloaded": 0,
            "version": build.version_name or build.build_id,
        }

    _emit(0.18, "Requesting GOG CDN download link...")
    try:
        secure_link = fetch_secure_link(build.product_id, tok)
    except Exception as exc:
        return {"ok": False, "error": f"Could not obtain GOG CDN secure link: {exc}"}

    downloaded_bytes = 0
    total_bytes = max(plan.bytes_to_download, 1)
    updated_count = 0

    for f_idx, df in enumerate(plan.files_to_update):
        if cancel_event and cancel_event.is_set():
            return {"ok": False, "error": "Cancelled."}
        target = _safe_depot_target(dest_dir, df.path)
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = target.parent / f".{target.name}.nebula.tmp"
        try:
            with tmp_path.open("wb") as out_fh:
                for ch in df.chunks:
                    if cancel_event and cancel_event.is_set():
                        raise InterruptedError("Cancelled.")
                    chunk_url = _build_chunk_url(secure_link, ch.compressed_md5)
                    raw_chunk = _fetch_bytes(chunk_url, timeout=60)
                    if ch.compressed_md5 and hashlib.md5(raw_chunk).hexdigest().lower() != ch.compressed_md5.lower():
                        raise IOError(f"Checksum mismatch on chunk {ch.compressed_md5}")
                    try:
                        plain = zlib.decompress(raw_chunk)
                    except zlib.error:
                        plain = raw_chunk
                    if ch.md5 and hashlib.md5(plain).hexdigest().lower() != ch.md5.lower():
                        raise IOError(f"Uncompressed checksum mismatch for {df.path}")
                    out_fh.write(plain)
                    downloaded_bytes += len(raw_chunk)
                    frac = 0.2 + 0.78 * min(1.0, downloaded_bytes / total_bytes)
                    _emit(
                        frac,
                        f"Updating {f_idx + 1}/{len(plan.files_to_update)}: {Path(df.path).name}",
                    )
            if df.is_executable and os.name != "nt":
                os.chmod(tmp_path, 0o755)
            os.replace(tmp_path, target)
            updated_count += 1
        except Exception as exc:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass
            return {"ok": False, "error": f"Failed updating {df.path}: {exc}"}

    _update_goggame_build_info(dest_dir, build)
    if game_key:
        set_pinned_build(game_key, build if pin_after_install else None)
    _emit(1.0, f"Updated {updated_count} files ({plan.files_skipped} unchanged).")
    return {
        "ok": True,
        "files_updated": updated_count,
        "files_skipped": plan.files_skipped,
        "bytes_downloaded": downloaded_bytes,
        "version": build.version_name or build.build_id,
    }
