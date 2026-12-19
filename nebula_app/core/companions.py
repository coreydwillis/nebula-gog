"""Extensible registry of recommended game launchers, mods, and enhancements.

Links GOG games (such as Psychonauts and Call of Cthulhu: Dark Corners of the Earth)
to companion Flatpak launchers/enhancers hosted on GitHub Releases. Users can also
extend this list via ~/.config/nebula/companions.json.
"""
from __future__ import annotations

import json
import os
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .config import _atomic_write_json, config_dir, data_dir, nebula_downloads_dir
from .runner import wrap_host_command

USER_AGENT = "Nebula/0.1 (Linux)"


@dataclass
class CompanionSpec:
    id: str
    name: str
    description: str
    github_repo: str
    flatpak_app_id: str
    asset_suffix: str = ".flatpak"
    match_titles: tuple[str, ...] = ()
    exclude_titles: tuple[str, ...] = ()
    match_product_ids: tuple[int, ...] = ()
    recommended_by_default: bool = True
    passes_game_dir_flag: bool = False
    website: str = ""
    badge: str = ""
    gog_product_id: int = 0
    macos_asset_suffix: str = ""
    macos_app_name: str = ""
    windows_asset_suffix: str = ""
    windows_exe_name: str = ""
    windows_install_subdir: str = ""
    windows_uninstall_key: str = ""
    windows_install_into_game_dir: bool = False

    def asset_suffix_for_platform(self, platform_name: str | None = None) -> str:
        plat = (platform_name or sys.platform).lower()
        if plat == "darwin" and self.macos_asset_suffix:
            return self.macos_asset_suffix
        if plat.startswith("win") and self.windows_asset_suffix:
            return self.windows_asset_suffix
        return self.asset_suffix

    @property
    def is_gog_mod(self) -> bool:
        return bool(self.gog_product_id and not self.flatpak_app_id)

    @property
    def repo_url(self) -> str:
        if self.website:
            return self.website
        if self.github_repo:
            return f"https://github.com/{self.github_repo}"
        return "https://www.gog.com/en/games/tags/mod"


BUILTIN_COMPANIONS: tuple[CompanionSpec, ...] = (
    CompanionSpec(
        id="psychonauts-launcher",
        name="Psychonauts Launcher",
        description=(
            "Configure display resolution, fullscreen, VSync, graphics quality, camera and "
            "controller remapping, and modern compatibility fixes before launching Psychonauts (2005)."
        ),
        github_repo="coreydwillis/psychonauts-launcher",
        flatpak_app_id="io.github.coreydwillis.PsychonautsLauncher",
        asset_suffix=".flatpak",
        match_titles=("psychonauts",),
        exclude_titles=("psychonauts 2", "psychonauts in the rhombus"),
        recommended_by_default=True,
        passes_game_dir_flag=True,
        macos_asset_suffix=".dmg",
        macos_app_name="Psychonauts Launcher.app",
        windows_asset_suffix=".exe",
        windows_exe_name="PsychonautsLauncher.exe",
        windows_install_subdir="Psychonauts Launcher",
        windows_uninstall_key=r"Software\Microsoft\Windows\CurrentVersion\Uninstall\PsychonautsLauncher",
    ),
    CompanionSpec(
        id="psycoopdx",
        name="PsyCoopDX Multiplayer Mod",
        description=(
            "Online cooperative and multiplayer mod for Psychonauts (2005) with shared campaign "
            "progression, 60 playable characters, 15 game modes (Co-op, Hide & Seek, Tag, Races, "
            "and more), and LAN or PsyNet Relay lobbies."
        ),
        github_repo="coreydwillis/psycoopdx",
        flatpak_app_id="io.github.coreydwillis.PsyCoopDX",
        asset_suffix=".flatpak",
        match_titles=("psychonauts",),
        exclude_titles=("psychonauts 2", "psychonauts in the rhombus"),
        recommended_by_default=False,
        passes_game_dir_flag=True,
        badge="",
        macos_asset_suffix=".dmg",
        macos_app_name="psycoopdx.app",
        windows_asset_suffix=".exe",
        windows_exe_name="PsyCoopDX.exe",
        windows_install_subdir="PsyCoopDX",
        windows_uninstall_key=r"Software\Microsoft\Windows\CurrentVersion\Uninstall\PsyCoopDX",
    ),
    CompanionSpec(
        id="dcote-launcher",
        name="Dark Corners of the Earth Launcher",
        description=(
            "Enhanced launcher with widescreen, modern controller support, graphics fixes, "
            "multiplayer, and mod packs for Call of Cthulhu: Dark Corners of the Earth."
        ),
        github_repo="coreydwillis/DCotE-Launcher",
        flatpak_app_id="io.github.coreydwillis.DCoTELauncher",
        asset_suffix=".flatpak",
        match_titles=(
            "call of cthulhu dark corners of the earth",
            "dark corners of the earth",
            "dcote",
        ),
        recommended_by_default=True,
        passes_game_dir_flag=False,
        macos_asset_suffix=".dmg",
        macos_app_name="Dark Corners of the Earth Launcher.app",
        windows_asset_suffix=".exe",
        windows_exe_name="Engine/DCotELauncher.exe",
        windows_install_into_game_dir=True,
    ),
    # ---- Official GOG Mods (https://www.gog.com/en/games/tags/mod) ----
    CompanionSpec(
        id="gog-mod-fallout-london",
        name="Fallout: London One-click Edition",
        description="Official GOG One-Click total conversion mod set in post-apocalyptic London for Fallout 4.",
        github_repo="",
        flatpak_app_id="",
        match_titles=("fallout 4",),
        recommended_by_default=False,
        website="https://www.gog.com/en/game/fallout_london_oneclick_edition",
        badge="GOG Mod",
        gog_product_id=1897848199,
    ),
    CompanionSpec(
        id="gog-mod-america-rising-2",
        name="America Rising 2 - Legacy of the Enclave",
        description="Official GOG story mod adding a full Enclave main questline to Fallout 4.",
        github_repo="",
        flatpak_app_id="",
        match_titles=("fallout 4",),
        recommended_by_default=False,
        website="https://www.gog.com/en/game/america_rising_2_legacy_of_the_enclave",
        badge="GOG Mod",
        gog_product_id=2096457918,
    ),
    CompanionSpec(
        id="gog-mod-fallout-new-california",
        name="Fallout - New California",
        description="Official GOG prequel total conversion mod for Fallout: New Vegas.",
        github_repo="",
        flatpak_app_id="",
        match_titles=("fallout new vegas",),
        recommended_by_default=False,
        website="https://www.gog.com/en/game/fallout_new_california",
        badge="GOG Mod",
        gog_product_id=1168267909,
    ),
    CompanionSpec(
        id="gog-mod-openmw",
        name="OpenMW",
        description="Official GOG open-source engine recreation for The Elder Scrolls III: Morrowind.",
        github_repo="",
        flatpak_app_id="",
        match_titles=("morrowind",),
        recommended_by_default=False,
        website="https://www.gog.com/en/game/openmw",
        badge="GOG Mod",
        gog_product_id=1632787758,
    ),
    CompanionSpec(
        id="gog-mod-tamriel-rebuilt",
        name="Tamriel Rebuilt",
        description="Official GOG massive mainland Morrowind expansion mod for The Elder Scrolls III: Morrowind.",
        github_repo="",
        flatpak_app_id="",
        match_titles=("morrowind",),
        recommended_by_default=False,
        website="https://www.gog.com/en/game/tamriel_rebuilt",
        badge="GOG Mod",
        gog_product_id=1080870817,
    ),
    CompanionSpec(
        id="gog-mod-nehrim",
        name="Nehrim: At Fate's Edge",
        description="Official GOG total conversion RPG mod for The Elder Scrolls IV: Oblivion.",
        github_repo="",
        flatpak_app_id="",
        match_titles=("oblivion",),
        recommended_by_default=False,
        website="https://www.gog.com/en/game/nehrim_at_fates_edge",
        badge="GOG Mod",
        gog_product_id=1497007810,
    ),
    CompanionSpec(
        id="gog-mod-skyblivion",
        name="The Elder Scrolls: Skyblivion",
        description="Official GOG total remake of Oblivion in the Skyrim engine.",
        github_repo="",
        flatpak_app_id="",
        match_titles=("skyrim", "oblivion"),
        recommended_by_default=False,
        website="https://www.gog.com/en/game/the_elder_scrolls_skyblivion",
        badge="GOG Mod",
        gog_product_id=1602576946,
    ),
    CompanionSpec(
        id="gog-mod-enderal",
        name="Enderal: Forgotten Stories",
        description="Official GOG total conversion RPG set in its own world for Skyrim Special Edition.",
        github_repo="",
        flatpak_app_id="",
        match_titles=("skyrim",),
        recommended_by_default=False,
        website="https://www.gog.com/en/game/enderal_forgotten_stories",
        badge="GOG Mod",
        gog_product_id=1708684988,
    ),
    CompanionSpec(
        id="gog-mod-vtmb-unofficial-patch",
        name="Vampire: The Masquerade - Bloodlines Unofficial Patch",
        description="Official GOG community bugfix and restored content patch for Vampire: The Masquerade - Bloodlines.",
        github_repo="",
        flatpak_app_id="",
        match_titles=("vampire the masquerade bloodlines",),
        recommended_by_default=False,
        website="https://www.gog.com/en/game/vampire_the_masquerade_bloodlines_unofficial_patch",
        badge="GOG Mod",
        gog_product_id=1265943179,
    ),
    CompanionSpec(
        id="gog-mod-devilutionx",
        name="DevilutionX",
        description="Official GOG modern open-source engine port with widescreen and QoL fixes for Diablo.",
        github_repo="",
        flatpak_app_id="",
        match_titles=("diablo",),
        exclude_titles=("diablo ii", "diablo 2", "diablo iii", "diablo 3", "diablo iv"),
        recommended_by_default=False,
        website="https://www.gog.com/en/game/devilutionx",
        badge="GOG Mod",
        gog_product_id=1308742792,
    ),
    CompanionSpec(
        id="gog-mod-diablo-belzebub",
        name="Diablo 1 HD Mod (Belzebub)",
        description="Official GOG HD mod restoring cut quests, classes, and high-res support for Diablo.",
        github_repo="",
        flatpak_app_id="",
        match_titles=("diablo",),
        exclude_titles=("diablo ii", "diablo 2", "diablo iii", "diablo 3", "diablo iv"),
        recommended_by_default=False,
        website="https://www.gog.com/en/game/diablo_1_hd_mod_belzebub",
        badge="GOG Mod",
        gog_product_id=1158113613,
    ),
    CompanionSpec(
        id="gog-mod-homm3-hota",
        name="Heroes of Might and Magic III: Horn of the Abyss",
        description="Official GOG fan-made expansion adding new towns, campaigns, and HD features to Heroes III.",
        github_repo="",
        flatpak_app_id="",
        match_titles=("heroes of might and magic 3", "heroes of might and magic iii"),
        recommended_by_default=False,
        website="https://www.gog.com/en/game/heroes_of_might_and_magic_iii_horn_of_the_abyss",
        badge="GOG Mod",
        gog_product_id=1718139055,
    ),
    CompanionSpec(
        id="gog-mod-archolos",
        name="The Chronicles of Myrtana: Archolos",
        description="Official GOG full-length total conversion prequel mod for Gothic II: Gold Edition.",
        github_repo="",
        flatpak_app_id="",
        match_titles=("gothic 2", "gothic ii"),
        recommended_by_default=False,
        website="https://www.gog.com/en/game/the_chronicles_of_myrtana_archolos",
        badge="GOG Mod",
        gog_product_id=1565201708,
    ),
    CompanionSpec(
        id="gog-mod-golden-gate",
        name="Golden Gate",
        description="Official GOG story modification for Gothic II: Night of the Raven.",
        github_repo="",
        flatpak_app_id="",
        match_titles=("gothic 2", "gothic ii"),
        recommended_by_default=False,
        website="https://www.gog.com/en/game/golden_gate",
        badge="GOG Mod",
        gog_product_id=1858002538,
    ),
    CompanionSpec(
        id="gog-mod-golden-gate-2",
        name="Golden Gate 2: Goddess Heart",
        description="Official GOG sequel story modification for Gothic II: Night of the Raven.",
        github_repo="",
        flatpak_app_id="",
        match_titles=("gothic 2", "gothic ii"),
        recommended_by_default=False,
        website="https://www.gog.com/en/game/golden_gate_2_goddess_heart",
        badge="GOG Mod",
        gog_product_id=1535217367,
    ),
    CompanionSpec(
        id="gog-mod-stalker-anomaly",
        name="S.T.A.L.K.E.R. Anomaly",
        description="Official GOG standalone open-world sandbox mod based on S.T.A.L.K.E.R.: Call of Pripyat.",
        github_repo="",
        flatpak_app_id="",
        match_titles=("s t a l k e r call of pripyat", "stalker call of pripyat"),
        recommended_by_default=False,
        website="https://www.gog.com/en/game/stalker_anomaly",
        badge="GOG Mod",
        gog_product_id=1700809445,
    ),
    CompanionSpec(
        id="gog-mod-stalker-gamma",
        name="S.T.A.L.K.E.R. G.A.M.M.A.",
        description="Official GOG curated hardcore survival modpack for S.T.A.L.K.E.R. Anomaly / Call of Pripyat.",
        github_repo="",
        flatpak_app_id="",
        match_titles=("s t a l k e r call of pripyat", "stalker call of pripyat"),
        recommended_by_default=False,
        website="https://www.gog.com/en/game/stalker_gamma",
        badge="GOG Mod",
        gog_product_id=1595922314,
    ),
    CompanionSpec(
        id="gog-mod-doom3-phobos",
        name="DOOM 3: Phobos",
        description="Official GOG episodic story campaign mod for DOOM 3.",
        github_repo="",
        flatpak_app_id="",
        match_titles=("doom 3",),
        recommended_by_default=False,
        website="https://www.gog.com/en/game/doom_3_phobos",
        badge="GOG Mod",
        gog_product_id=2040766783,
    ),
    CompanionSpec(
        id="gog-mod-ashes-2063",
        name="Ashes 2063",
        description="Official GOG post-apocalyptic total conversion FPS mod for DOOM II.",
        github_repo="",
        flatpak_app_id="",
        match_titles=("doom ii", "doom 2"),
        recommended_by_default=False,
        website="https://www.gog.com/en/game/ashes_2063",
        badge="GOG Mod",
        gog_product_id=1326875752,
    ),
    CompanionSpec(
        id="gog-mod-total-chaos",
        name="Total Chaos Mod",
        description="Official GOG survival horror total conversion mod for DOOM II.",
        github_repo="",
        flatpak_app_id="",
        match_titles=("doom ii", "doom 2"),
        recommended_by_default=False,
        website="https://www.gog.com/en/game/total_chaos_mod",
        badge="GOG Mod",
        gog_product_id=1578019325,
    ),
    CompanionSpec(
        id="gog-mod-gmdx",
        name="GMDX",
        description="Official GOG Give Me Deus Ex gameplay, AI, and visual overhaul mod for Deus Ex.",
        github_repo="",
        flatpak_app_id="",
        match_titles=("deus ex",),
        exclude_titles=("invisible war", "human revolution", "mankind divided"),
        recommended_by_default=False,
        website="https://www.gog.com/en/game/gmdx",
        badge="GOG Mod",
        gog_product_id=1553376539,
    ),
    CompanionSpec(
        id="gog-mod-keeperfx",
        name="KeeperFX",
        description="Official GOG open-source remake and bugfix expansion for Dungeon Keeper.",
        github_repo="",
        flatpak_app_id="",
        match_titles=("dungeon keeper",),
        exclude_titles=("dungeon keeper 2",),
        recommended_by_default=False,
        website="https://www.gog.com/en/game/keeperfx",
        badge="GOG Mod",
        gog_product_id=1188533399,
    ),
    CompanionSpec(
        id="gog-mod-realrtcw",
        name="RealRTCW",
        description="Official GOG visual, audio, and gameplay overhaul mod for Return to Castle Wolfenstein.",
        github_repo="",
        flatpak_app_id="",
        match_titles=("return to castle wolfenstein",),
        recommended_by_default=False,
        website="https://www.gog.com/en/game/realrtcw",
        badge="GOG Mod",
        gog_product_id=1598952307,
    ),
    CompanionSpec(
        id="gog-mod-swat-elite-force",
        name="SWAT: Elite Force",
        description="Official GOG tactical overhaul and restored content mod for SWAT 4.",
        github_repo="",
        flatpak_app_id="",
        match_titles=("swat 4",),
        recommended_by_default=False,
        website="https://www.gog.com/en/game/swat_elite_force",
        badge="GOG Mod",
        gog_product_id=1833635705,
    ),
    CompanionSpec(
        id="gog-mod-jazz-jackrabbit-2-plus",
        name="Jazz Jackrabbit 2 Plus",
        description="Official GOG widescreen, multiplayer, and bugfix enhancement for Jazz Jackrabbit 2.",
        github_repo="",
        flatpak_app_id="",
        match_titles=("jazz jackrabbit 2",),
        recommended_by_default=False,
        website="https://www.gog.com/en/game/jazz_jackrabbit_2_plus",
        badge="GOG Mod",
        gog_product_id=1443424837,
    ),
    CompanionSpec(
        id="gog-mod-dusk-hd",
        name="DUSK HD",
        description="Official GOG high-definition remaster mod for DUSK.",
        github_repo="",
        flatpak_app_id="",
        match_titles=("dusk",),
        recommended_by_default=False,
        website="https://www.gog.com/en/game/dusk_hd",
        badge="GOG Mod",
        gog_product_id=1985013742,
    ),
    CompanionSpec(
        id="gog-mod-undying-renewal",
        name="Undying Renewal",
        description="Official GOG modern resolution and visual restoration mod for Clive Barker's Undying.",
        github_repo="",
        flatpak_app_id="",
        match_titles=("clive barker s undying", "undying"),
        recommended_by_default=False,
        website="https://www.gog.com/en/game/undying_renewal",
        badge="GOG Mod",
        gog_product_id=1170860011,
    ),
    CompanionSpec(
        id="gog-mod-painkiller-rtx",
        name="Painkiller RTX",
        description="Official GOG RTX Remix ray-tracing mod for Painkiller: Black Edition.",
        github_repo="",
        flatpak_app_id="",
        match_titles=("painkiller",),
        recommended_by_default=False,
        website="https://www.gog.com/en/game/painkiller_rtx",
        badge="GOG Mod",
        gog_product_id=2052407773,
    ),
    CompanionSpec(
        id="gog-mod-kao-volcano",
        name="Kao the Kangaroo: Resurgence of the Volcano",
        description="Official GOG community expansion mod for Kao the Kangaroo: Round 2.",
        github_repo="",
        flatpak_app_id="",
        match_titles=("kao the kangaroo round 2", "kao the kangaroo"),
        recommended_by_default=False,
        website="https://www.gog.com/en/game/kao_the_kangaroo_resurgence_of_the_volcano",
        badge="GOG Mod",
        gog_product_id=1518334805,
    ),
    CompanionSpec(
        id="gog-mod-call-of-the-void",
        name="Call of the Void",
        description="Official GOG campaign expansion mod for Quake II.",
        github_repo="",
        flatpak_app_id="",
        match_titles=("quake ii", "quake 2"),
        recommended_by_default=False,
        website="https://www.gog.com/en/game/call_of_the_void",
        badge="GOG Mod",
        gog_product_id=1342076291,
    ),
)


def _normalize_title(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (title or "").lower()).strip()


def custom_companions_path() -> Path:
    return config_dir() / "companions.json"


def all_companions() -> list[CompanionSpec]:
    """Returns built-in companions plus any user-defined entries in companions.json."""
    items = list(BUILTIN_COMPANIONS)
    custom_file = custom_companions_path()
    if custom_file.is_file():
        try:
            raw = json.loads(custom_file.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                for entry in raw:
                    if not isinstance(entry, dict) or not (entry.get("github_repo") or entry.get("gog_product_id")):
                        continue
                    items.append(
                        CompanionSpec(
                            id=str(entry.get("id") or entry.get("github_repo") or entry.get("gog_product_id")),
                            name=str(entry.get("name") or entry.get("github_repo") or "Mod"),
                            description=str(entry.get("description") or ""),
                            github_repo=str(entry.get("github_repo") or ""),
                            flatpak_app_id=str(entry.get("flatpak_app_id") or ""),
                            asset_suffix=str(entry.get("asset_suffix") or ".flatpak"),
                            match_titles=tuple(entry.get("match_titles") or ()),
                            exclude_titles=tuple(entry.get("exclude_titles") or ()),
                            match_product_ids=tuple(int(x) for x in (entry.get("match_product_ids") or ())),
                            recommended_by_default=bool(entry.get("recommended_by_default", True)),
                            passes_game_dir_flag=bool(entry.get("passes_game_dir_flag", False)),
                            website=str(entry.get("website") or ""),
                            badge=str(entry.get("badge") or ""),
                            gog_product_id=int(entry.get("gog_product_id") or 0),
                            macos_asset_suffix=str(entry.get("macos_asset_suffix") or ""),
                            macos_app_name=str(entry.get("macos_app_name") or ""),
                            windows_asset_suffix=str(entry.get("windows_asset_suffix") or ""),
                            windows_exe_name=str(entry.get("windows_exe_name") or ""),
                            windows_install_subdir=str(entry.get("windows_install_subdir") or ""),
                            windows_uninstall_key=str(entry.get("windows_uninstall_key") or ""),
                            windows_install_into_game_dir=bool(entry.get("windows_install_into_game_dir", False)),
                        )
                    )
        except (OSError, ValueError):
            pass
    return items


def find_companions_for_game(title: str, product_id: int = 0) -> list[CompanionSpec]:
    """Returns all matching recommended launchers/mods for a game."""
    norm = _normalize_title(title)
    matches: list[CompanionSpec] = []
    seen: set[str] = set()
    for spec in all_companions():
        if spec.id in seen:
            continue
        if product_id and product_id in spec.match_product_ids:
            matches.append(spec)
            seen.add(spec.id)
            continue
        if any(_normalize_title(ex) in norm for ex in spec.exclude_titles):
            continue
        for pat in spec.match_titles:
            norm_pat = _normalize_title(pat)
            if not norm_pat:
                continue
            if norm == norm_pat or norm_pat in norm:
                matches.append(spec)
                seen.add(spec.id)
                break
    return matches


def find_companion_for_game(title: str, product_id: int = 0) -> CompanionSpec | None:
    """Finds the primary matching recommended launcher/mod companion for a game."""
    matches = find_companions_for_game(title, product_id)
    return matches[0] if matches else None


def companion_versions_path() -> Path:
    return data_dir() / "companion_versions.json"


def _load_companion_versions() -> dict[str, str]:
    p = companion_versions_path()
    if not p.is_file():
        return {}
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            return {str(k): str(v) for k, v in raw.items()}
    except (OSError, ValueError):
        pass
    return {}


def record_companion_version(spec_id: str, tag: str) -> None:
    if not tag:
        return
    versions = _load_companion_versions()
    versions[spec_id] = tag
    _atomic_write_json(companion_versions_path(), versions)


def find_companion_by_id(spec_id: str) -> CompanionSpec | None:
    """Finds a companion spec by its unique id."""
    for spec in all_companions():
        if spec.id == spec_id:
            return spec
    return None


def _windows_reg_value(subkey: str, value_name: str) -> str:
    if not sys.platform.startswith("win") or not subkey:
        return ""
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, subkey) as key:
            val, _ = winreg.QueryValueEx(key, value_name)
            return str(val or "").strip()
    except OSError:
        return ""


def _rel_subpath(rel: str) -> Path:
    parts = [p for p in rel.replace("\\", "/").split("/") if p]
    return Path(*parts) if parts else Path(rel)


def find_companion_binary(spec: CompanionSpec, game_dir: Path | None = None) -> Path | None:
    """Locates the installed Windows executable or macOS .app bundle for a companion."""
    if spec.is_gog_mod:
        return None
    if sys.platform.startswith("win"):
        rel_exe = _rel_subpath(spec.windows_exe_name) if spec.windows_exe_name else None
        if spec.windows_install_into_game_dir and rel_exe is not None:
            if game_dir:
                candidate = Path(game_dir) / rel_exe
                if candidate.is_file():
                    return candidate
        if spec.windows_uninstall_key and rel_exe is not None:
            loc = _windows_reg_value(spec.windows_uninstall_key, "InstallLocation")
            if loc:
                candidate = Path(loc) / rel_exe
                if candidate.is_file():
                    return candidate
        if spec.windows_install_subdir and rel_exe is not None:
            local_app = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
            candidate = Path(local_app) / "Programs" / spec.windows_install_subdir / rel_exe
            if candidate.is_file():
                return candidate
        return None
    if sys.platform == "darwin":
        if spec.macos_app_name:
            for root in (Path("/Applications"), Path.home() / "Applications"):
                candidate = root / spec.macos_app_name
                if candidate.is_dir():
                    return candidate
        return None
    return None


def get_installed_companion_version(spec: CompanionSpec, game_dir: Path | None = None) -> str:
    """Returns the installed tag/version for a companion, or empty string if unknown."""
    saved = _load_companion_versions().get(spec.id, "")
    if saved:
        return saved
    if sys.platform.startswith("win"):
        if spec.windows_uninstall_key:
            ver = _windows_reg_value(spec.windows_uninstall_key, "DisplayVersion")
            if ver:
                return ver
        return ""
    if sys.platform == "darwin":
        app_path = find_companion_binary(spec, game_dir)
        if app_path:
            plist_path = app_path / "Contents" / "Info.plist"
            if plist_path.is_file():
                try:
                    with open(plist_path, "rb") as fp:
                        info = plistlib.load(fp)
                    ver = str(info.get("CFBundleShortVersionString") or info.get("CFBundleVersion") or "").strip()
                    if ver:
                        return ver
                except Exception:
                    pass
        return ""
    if not spec.flatpak_app_id:
        return ""
    cmd = wrap_host_command(["flatpak", "info", "--show-version", spec.flatpak_app_id])
    try:
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, check=False)
        if res.returncode == 0 and res.stdout.strip():
            return res.stdout.strip()
    except OSError:
        pass
    return ""


def _version_tuple(tag: str) -> tuple[tuple[int, ...], int, str]:
    """Parses tags like 'v0.1.0-alpha.1' or '0.1.1' for reliable comparison."""
    clean = (tag or "").strip().lstrip("vV")
    if "-" in clean:
        base, pre = clean.split("-", 1)
        is_final = 0
    else:
        base, pre = clean, ""
        is_final = 1
    nums = tuple(int(p) for p in re.findall(r"[0-9]+", base)) or (0,)
    return (nums, is_final, pre.lower())


def is_version_outdated(installed: str, latest: str) -> bool:
    """Returns True when latest GitHub tag is newer than installed version."""
    if not latest:
        return False
    if not installed:
        return True
    if installed.strip().lstrip("vV").lower() == latest.strip().lstrip("vV").lower():
        return False
    inst_t = _version_tuple(installed)
    lat_t = _version_tuple(latest)
    # If base versions match and installed came from flatpak (no prerelease suffix),
    # treat equal base versions as up to date unless latest has a newer base version.
    if inst_t[0] == lat_t[0] and inst_t[1] == 1 and lat_t[1] == 0:
        return False
    return lat_t > inst_t


def check_companion_update(spec: CompanionSpec, game_dir: Path | None = None) -> tuple[bool, str, str]:
    """Returns (update_available, installed_version, latest_tag)."""
    installed = get_installed_companion_version(spec, game_dir=game_dir)
    latest_tag, _, _ = fetch_latest_companion_asset(spec)
    return is_version_outdated(installed, latest_tag), installed, latest_tag


_INSTALL_CACHE: dict[str, tuple[float, bool]] = {}
_INSTALL_CACHE_TTL = 30.0  # seconds


def invalidate_companion_cache(spec_id: str | None = None) -> None:
    if spec_id:
        _INSTALL_CACHE.pop(spec_id, None)
    else:
        _INSTALL_CACHE.clear()


def is_companion_installed(
    spec: CompanionSpec, force_refresh: bool = False, game_dir: Path | None = None
) -> bool:
    if spec.is_gog_mod:
        return False
    if sys.platform.startswith("win") or sys.platform == "darwin":
        return find_companion_binary(spec, game_dir) is not None
    if not spec.flatpak_app_id:
        return False
    now = time.monotonic()
    if not force_refresh and spec.id in _INSTALL_CACHE:
        ts, val = _INSTALL_CACHE[spec.id]
        if now - ts < _INSTALL_CACHE_TTL:
            return val
    cmd = wrap_host_command(["flatpak", "info", spec.flatpak_app_id])
    try:
        res = subprocess.run(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        found = res.returncode == 0
    except OSError:
        found = False
    _INSTALL_CACHE[spec.id] = (now, found)
    return found


def fetch_latest_companion_asset(spec: CompanionSpec) -> tuple[str, str, str]:
    """Returns (tag, filename, download_url) from the companion's GitHub Releases."""
    url = f"https://api.github.com/repos/{spec.github_repo}/releases?per_page=10"
    req = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"},
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        releases = json.loads(resp.read().decode("utf-8"))

    suffix = spec.asset_suffix_for_platform().lower()
    for rel in releases:
        if rel.get("draft"):
            continue
        tag = str(rel.get("tag_name") or "")
        for asset in rel.get("assets") or []:
            name = str(asset.get("name") or "")
            dl = str(asset.get("browser_download_url") or "")
            if name.lower().endswith(suffix) and dl:
                return tag, name, dl

    raise RuntimeError(
        f"No downloadable '{suffix}' release asset found in {spec.github_repo}."
    )


def download_and_install_companion(
    spec: CompanionSpec,
    on_progress: Callable[[float, str], None] | None = None,
    on_log: Callable[[str], None] | None = None,
    cancel_event: threading.Event | None = None,
    game_dir: Path | None = None,
) -> str:
    """Downloads the latest release of a companion and installs it natively for the current OS."""
    if on_progress:
        on_progress(0.0, f"Checking latest {spec.name} release…")
    tag, filename, dl_url = fetch_latest_companion_asset(spec)
    if not dl_url.startswith("https://"):
        raise RuntimeError(f"Refusing to download {spec.name} over non-HTTPS URL.")
    if on_log:
        on_log(f"Downloading {spec.name} ({tag}): {filename}")

    # Download into ~/Games/GOG/Downloads (host-visible and writable under ~/Games:create,
    # avoiding rw permission on xdg-download).
    stage_parent = nebula_downloads_dir()
    stage_parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".nebula-companion-", dir=str(stage_parent)) as tmp:
        bundle_path = Path(tmp) / filename
        req = urllib.request.Request(dl_url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=30) as resp:
            total = int(resp.headers.get("Content-Length") or 0)
            done = 0
            with open(bundle_path, "wb") as out:
                while True:
                    if cancel_event and cancel_event.is_set():
                        raise RuntimeError("Companion install cancelled.")
                    chunk = resp.read(128 * 1024)
                    if not chunk:
                        break
                    out.write(chunk)
                    done += len(chunk)
                    if on_progress and total > 0:
                        on_progress(0.65 * (done / total), f"Downloading {spec.name}…")

        if on_progress:
            on_progress(0.75, f"Installing {spec.name}…")

        lower_name = filename.lower()
        if sys.platform.startswith("win") and lower_name.endswith(".exe"):
            if on_log:
                on_log(f"Running Windows Setup installer {filename}…")
            cmd = [str(bundle_path), "/install", "/silent"]
            if spec.windows_install_into_game_dir and game_dir:
                cmd.append(f"/dir={game_dir}")
            proc = subprocess.run(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                check=False,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            if proc.stdout and on_log:
                for line in proc.stdout.splitlines():
                    on_log(line)
            if proc.returncode != 0:
                if spec.windows_install_into_game_dir and not game_dir:
                    # Fall back to interactive Setup window if game directory was not auto-detected.
                    setup_copy = stage_parent / filename
                    shutil.copy2(bundle_path, setup_copy)
                    subprocess.Popen([str(setup_copy)])
                    if on_progress:
                        on_progress(1.0, f"Opened {spec.name} Setup")
                    return tag
                detail = (proc.stdout or "").strip().splitlines()
                reason = detail[-1] if detail else f"installer exited {proc.returncode}"
                raise RuntimeError(f"Failed to install {spec.name}: {reason}")
        elif sys.platform == "darwin" and lower_name.endswith(".dmg"):
            if on_log:
                on_log(f"Mounting macOS disk image {filename}…")
            mnt = Path(tmp) / "mnt"
            mnt.mkdir(parents=True, exist_ok=True)
            attach = subprocess.run(
                ["hdiutil", "attach", "-nobrowse", "-quiet", "-mountpoint", str(mnt), str(bundle_path)],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                check=False,
            )
            if attach.returncode != 0:
                raise RuntimeError(f"Could not mount {filename}: {(attach.stdout or '').strip()}")
            try:
                src_app = mnt / spec.macos_app_name if spec.macos_app_name else None
                if not src_app or not src_app.is_dir():
                    apps = list(mnt.glob("*.app"))
                    if not apps:
                        raise RuntimeError(f"{filename} did not contain a macOS .app bundle.")
                    src_app = apps[0]
                apps_root = Path("/Applications") if os.access("/Applications", os.W_OK) else (Path.home() / "Applications")
                apps_root.mkdir(parents=True, exist_ok=True)
                target_app = apps_root / src_app.name
                staged_app = apps_root / f".{src_app.name}.new"
                backup_app = apps_root / f".{src_app.name}.old"
                if staged_app.exists():
                    subprocess.run(["rm", "-rf", str(staged_app)], check=False)
                cp = subprocess.run(
                    ["ditto", str(src_app), str(staged_app)],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    check=False,
                )
                if cp.returncode != 0:
                    raise RuntimeError(f"Could not copy {src_app.name}: {(cp.stdout or '').strip()}")
                if backup_app.exists():
                    subprocess.run(["rm", "-rf", str(backup_app)], check=False)
                if target_app.exists():
                    target_app.rename(backup_app)
                staged_app.rename(target_app)
                if backup_app.exists():
                    subprocess.run(["rm", "-rf", str(backup_app)], check=False)
            finally:
                subprocess.run(["hdiutil", "detach", "-quiet", str(mnt)], check=False)
        else:
            if on_log:
                on_log(f"Installing Flatpak bundle {filename}…")
            install_args = ["flatpak", "install", "--user", "-y", "--noninteractive"]
            if is_companion_installed(spec):
                install_args.append("--reinstall")
            install_args.append(str(bundle_path))
            cmd = wrap_host_command(install_args)
            proc = subprocess.run(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                check=False,
            )
            if proc.stdout and on_log:
                for line in proc.stdout.splitlines():
                    on_log(line)
            if proc.returncode != 0:
                detail = (proc.stdout or "").strip().splitlines()
                reason = detail[-1] if detail else f"flatpak exited {proc.returncode}"
                raise RuntimeError(f"Failed to install {spec.name}: {reason}")

    record_companion_version(spec.id, tag)
    invalidate_companion_cache(spec.id)
    if on_progress:
        on_progress(1.0, f"{spec.name} installed")
    return tag


def companion_prefs_path() -> Path:
    return config_dir() / "companion_prefs.json"


def _load_companion_prefs() -> dict[str, bool | str]:
    p = companion_prefs_path()
    if not p.is_file():
        return {}
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            out: dict[str, bool | str] = {}
            for k, v in raw.items():
                out[str(k)] = v if isinstance(v, (bool, str)) else bool(v)
            return out
    except (OSError, ValueError):
        pass
    return {}


def get_use_companion_on_play(
    game_key: str, default: bool = True, spec_id: str | None = None
) -> bool:
    prefs = _load_companion_prefs()
    val = prefs.get(game_key, default)
    if isinstance(val, str):
        if not val:
            return False
        return True if spec_id is None else (val == spec_id)
    return bool(val)


def set_use_companion_on_play(
    game_key: str, enabled: bool, spec_id: str | None = None
) -> None:
    prefs = _load_companion_prefs()
    if enabled and spec_id:
        prefs[game_key] = spec_id
    elif enabled:
        prefs[game_key] = True
    else:
        prefs[game_key] = False
    _atomic_write_json(companion_prefs_path(), prefs)


def should_launch_with_companion(
    title: str, game_key: str, product_id: int = 0, game_dir: Path | None = None
) -> CompanionSpec | None:
    """Returns the CompanionSpec if Play should launch it instead of the raw game."""
    specs = find_companions_for_game(title, product_id)
    if not specs:
        return None
    prefs = _load_companion_prefs()
    pref = prefs.get(game_key, True)
    if pref is False or pref == "":
        return None
    if isinstance(pref, str):
        for spec in specs:
            if spec.id == pref and is_companion_installed(spec, game_dir=game_dir):
                return spec
        return None
    for spec in specs:
        if spec.recommended_by_default and is_companion_installed(spec, game_dir=game_dir):
            return spec
    for spec in specs:
        if is_companion_installed(spec, game_dir=game_dir):
            return spec
    return None


def launch_companion(spec: CompanionSpec, game_dir: Path | None = None) -> subprocess.Popen:
    """Launches an installed companion app natively on Windows, macOS, or Linux."""
    if sys.platform.startswith("win"):
        exe = find_companion_binary(spec, game_dir)
        if not exe:
            raise RuntimeError(f"{spec.name} is not installed.")
        cmd = [str(exe)]
        if spec.passes_game_dir_flag and game_dir:
            cmd.extend(["--game-dir", str(game_dir)])
        return subprocess.Popen(cmd, cwd=str(exe.parent))
    if sys.platform == "darwin":
        app_path = find_companion_binary(spec, game_dir)
        if not app_path:
            raise RuntimeError(f"{spec.name} is not installed.")
        cmd = ["open", "-a", str(app_path)]
        if spec.passes_game_dir_flag and game_dir:
            cmd.extend(["--args", "--game-dir", str(game_dir)])
        return subprocess.Popen(cmd)
    raw = ["flatpak", "run", spec.flatpak_app_id]
    if spec.passes_game_dir_flag and game_dir:
        raw.extend(["--game-dir", str(game_dir)])
    cmd = wrap_host_command(raw)
    return subprocess.Popen(cmd)
