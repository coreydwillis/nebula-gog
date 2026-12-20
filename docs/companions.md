# Companion Launchers and Mods (Recommended Enhancements)

Nebula links GOG games to community launchers and mods hosted on GitHub Releases, with direct install, update checks, and launch integration across Linux, macOS, and Windows.

## Built-In Enhancements

| Game | Enhancement | Repository |
|---|---|---|
| Psychonauts (2005) | [Psychonauts Launcher](https://github.com/coreydwillis/psychonauts-launcher) | `coreydwillis/psychonauts-launcher` |
| Psychonauts (2005) | [PsyCoopDX Multiplayer Mod](https://github.com/coreydwillis/psycoopdx) | `coreydwillis/psycoopdx` |
| Call of Cthulhu: Dark Corners of the Earth | [Dark Corners of the Earth Launcher](https://github.com/coreydwillis/DCotE-Launcher) | `coreydwillis/DCotE-Launcher` |

## How It Works

1. **Direct install on the game page (Linux, macOS, and Windows):** The **Recommended Enhancements** card lets you **Install**, **Open**, or **Update** the companion app or mod directly from Nebula (`.flatpak` on Linux, `.dmg` into Applications on macOS, or `_Windows_Setup.exe` on Windows).
2. **During installation (Linux):** When you install a linked game in Nebula's installer wizard on Linux, recommended enhancements are selected by default and installed automatically after the game finishes installing.
3. **Automatic update checks:** Nebula compares your installed version against GitHub Releases and shows when a newer version is available.
4. **Launch on Play:** Check **Launch \<Enhancement\> when pressing Play** so clicking **Play** in Nebula opens the companion launcher or mod instead of the raw game binary.

## Adding Your Own Enhancements

You can link additional games without modifying Nebula's source code by creating `companions.json` in Nebula's settings folder (for example, `~/.config/nebula/companions.json` on Linux) or editing `platforms/shared/companions.json` in a pull request:

```json
[
  {
    "id": "my-game-launcher",
    "name": "My Game Launcher",
    "description": "Adds widescreen and controller support.",
    "github_repo": "owner/my-game-launcher",
    "flatpak_app_id": "io.github.owner.MyGameLauncher",
    "asset_suffix": ".flatpak",
    "match_titles": ["my game"],
    "exclude_titles": ["my game 2"],
    "recommended_by_default": true,
    "passes_game_dir_flag": false
  }
]
```
