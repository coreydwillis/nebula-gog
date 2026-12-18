"""GOG Galaxy IApps equivalent: DLC ownership/installation and game language management.

Reads owned DLCs and available languages from GOG account gameDetails,
detects locally installed DLCs and configured language from goggame-*.info,
and keeps goggame-<id>.info synchronized so games calling IApps::IsDlcInstalled
and IApps::GetCurrentGameLanguage see the user's choices.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from .config import _atomic_write_json, config_dir, current_os
from .gog_auth import (
    GogTokens,
    RemoteInstaller,
    ensure_valid_tokens,
    fetch_game_account_details,
    pick_preferred_installer,
)

LANGUAGE_CODES: dict[str, str] = {
    "English": "en-US",
    "French": "fr-FR",
    "German": "de-DE",
    "Spanish": "es-ES",
    "Italian": "it-IT",
    "Polish": "pl-PL",
    "Russian": "ru-RU",
    "Japanese": "ja-JP",
    "Korean": "ko-KR",
    "Chinese": "zh-Hans",
    "Simplified Chinese": "zh-Hans",
    "Traditional Chinese": "zh-Hant",
    "Portuguese": "pt-PT",
    "Brazilian-Portuguese": "pt-BR",
    "Czech": "cs-CZ",
    "Turkish": "tr-TR",
    "Dutch": "nl-NL",
    "Hungarian": "hu-HU",
    "Ukrainian": "uk-UA",
}

CODE_TO_LANGUAGE: dict[str, str] = {v.lower(): k for k, v in LANGUAGE_CODES.items()}


def language_to_code(language: str) -> str:
    lang = (language or "English").strip()
    if lang in LANGUAGE_CODES:
        return LANGUAGE_CODES[lang]
    for name, code in LANGUAGE_CODES.items():
        if name.lower() == lang.lower():
            return code
    return "en-US"


def code_to_language(code_or_name: str) -> str:
    raw = (code_or_name or "").strip()
    if not raw:
        return "English"
    if raw in LANGUAGE_CODES:
        return raw
    return CODE_TO_LANGUAGE.get(raw.lower(), raw)


def _dlc_state_path() -> Path:
    return config_dir() / "dlc_state.json"


def _load_dlc_state() -> dict[str, Any]:
    p = _dlc_state_path()
    if not p.is_file():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    except (OSError, ValueError):
        pass
    return {}


def _save_dlc_state(state: dict[str, Any]) -> None:
    _atomic_write_json(_dlc_state_path(), state)


def record_dlc_installed(product_id: int, dlc_title: str, installed: bool = True) -> None:
    state = _load_dlc_state()
    key = str(product_id)
    entry = state.get(key) if isinstance(state.get(key), dict) else {}
    dlcs = set(entry.get("installed_dlcs") or [])
    if installed:
        dlcs.add(dlc_title.strip())
    else:
        dlcs.discard(dlc_title.strip())
    entry["installed_dlcs"] = sorted(dlcs)
    state[key] = entry
    _save_dlc_state(state)


def find_goggame_info_files(install_dir: str | Path) -> list[Path]:
    """Finds goggame-*.info metadata files in a game's install directory."""
    if not install_dir:
        return []
    root = Path(install_dir)
    if not root.is_dir():
        return []
    found: list[Path] = []
    for candidate_dir in (root, root / "game"):
        if candidate_dir.is_dir():
            for p in sorted(candidate_dir.glob("goggame-*.info")):
                if p.is_file():
                    found.append(p)
    return found


def detect_installed_dlcs(install_dir: str | Path, product_id: int) -> set[str]:
    """Detects installed DLC titles/IDs from goggame-*.info files and local DLC state."""
    installed: set[str] = set()
    state = _load_dlc_state().get(str(product_id)) or {}
    for title in state.get("installed_dlcs") or []:
        if isinstance(title, str) and title.strip():
            installed.add(title.strip().lower())

    for info_file in find_goggame_info_files(install_dir):
        try:
            data = json.loads(info_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        gid = str(data.get("gameId") or "")
        name = str(data.get("name") or "").strip()
        if gid and gid != str(product_id) and name:
            installed.add(name.lower())
        for d in data.get("dlcs") or []:
            if isinstance(d, dict) and d.get("name"):
                installed.add(str(d["name"]).strip().lower())
            elif isinstance(d, str) and d.strip():
                installed.add(d.strip().lower())
    return installed


def detect_game_language(install_dir: str | Path, product_id: int) -> str:
    """Reads the currently configured game language from goggame-<id>.info or Nebula state."""
    for info_file in find_goggame_info_files(install_dir):
        try:
            data = json.loads(info_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        gid = str(data.get("gameId") or "")
        if gid and gid != str(product_id) and info_file.name != f"goggame-{product_id}.info":
            continue
        if data.get("language"):
            return code_to_language(str(data["language"]))
        langs = data.get("languages")
        if isinstance(langs, list) and langs:
            return code_to_language(str(langs[0]))

    state = _load_dlc_state().get(str(product_id)) or {}
    if state.get("language"):
        return code_to_language(str(state["language"]))
    return "English"


def set_game_language(
    install_dir: str | Path, product_id: int, language: str
) -> tuple[bool, str]:
    """Updates goggame-<id>.info and Nebula's DLC/language state for the chosen language."""
    clean_lang = code_to_language(language)
    lang_code = language_to_code(clean_lang)

    # Persist in Nebula state
    state = _load_dlc_state()
    key = str(product_id)
    entry = state.get(key) if isinstance(state.get(key), dict) else {}
    entry["language"] = clean_lang
    state[key] = entry
    _save_dlc_state(state)

    if install_dir and Path(install_dir).is_dir():
        root = Path(install_dir)
        target = root / f"goggame-{product_id}.info"
        for f in find_goggame_info_files(root):
            if f.name == f"goggame-{product_id}.info":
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
        payload.setdefault("gameId", str(product_id))
        payload.setdefault("rootGameId", str(product_id))
        payload["language"] = clean_lang
        payload["languages"] = [lang_code]
        try:
            _atomic_write_json(target, payload)
        except OSError as exc:
            return False, f"Saved language preference, but could not update {target.name}: {exc}"
    return True, f"Game language set to {clean_lang} ({lang_code})."


@dataclass
class DlcItem:
    title: str
    installed: bool
    installer_name: str
    os_name: str
    language: str
    size_text: str
    downlink: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _extract_languages(installers: list[RemoteInstaller]) -> list[str]:
    seen: list[str] = []
    for inst in installers:
        lang = (inst.language or "").strip()
        if lang and lang not in seen:
            seen.append(lang)
    if not seen:
        return ["English"]
    seen.sort(key=lambda l: (0 if l.lower() == "english" else 1, l.lower()))
    return seen


def fetch_game_dlcs_and_languages(
    product_id: int,
    install_dir: str = "",
    tokens: GogTokens | None = None,
) -> dict[str, Any]:
    """Returns owned DLCs (with installed status) and available/current languages for a game."""
    current_lang = detect_game_language(install_dir, product_id)
    installed_dlcs = detect_installed_dlcs(install_dir, product_id)

    tok = tokens or ensure_valid_tokens()
    if not tok or not product_id:
        return {
            "product_id": product_id,
            "current_language": current_lang,
            "available_languages": [current_lang],
            "dlcs": [],
        }

    try:
        details = fetch_game_account_details(tok, product_id)
    except Exception:
        return {
            "product_id": product_id,
            "current_language": current_lang,
            "available_languages": [current_lang],
            "dlcs": [],
        }

    available_languages = _extract_languages(details.installers)
    if current_lang not in available_languages:
        available_languages.insert(0, current_lang)

    target_os = current_os()
    dlc_items: list[DlcItem] = []
    for dlc in details.dlcs:
        chosen = pick_preferred_installer(dlc.installers, target_os=target_os)
        if not chosen and dlc.installers:
            chosen = dlc.installers[0]
        if not chosen:
            continue
        dlc_items.append(
            DlcItem(
                title=dlc.title,
                installed=dlc.title.strip().lower() in installed_dlcs,
                installer_name=chosen.name,
                os_name=chosen.os_name,
                language=chosen.language,
                size_text=chosen.size_text,
                downlink=chosen.downlink,
            )
        )

    return {
        "product_id": product_id,
        "current_language": current_lang,
        "available_languages": available_languages,
        "dlcs": [d.to_dict() for d in dlc_items],
    }
