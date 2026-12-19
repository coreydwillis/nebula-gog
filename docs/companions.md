# Recommended Enhancements

Nebula can link GOG games to community launchers and enhancement apps hosted on GitHub Releases, similar to GOG Galaxy's one-click mods.

## Built-In Enhancements

| Game | Enhancement | Repository |
|---|---|---|
| Psychonauts (2005) | [Psychonauts Launcher](https://github.com/coreydwillis/psychonauts-launcher) | `coreydwillis/psychonauts-launcher` |
| Psychonauts (2005) | [PsyCoopDX Multiplayer Mod](https://github.com/coreydwillis/psycoopdx) | `coreydwillis/psycoopdx` |
| Call of Cthulhu: Dark Corners of the Earth | [Dark Corners of the Earth Launcher](https://github.com/coreydwillis/DCotE-Launcher) | `coreydwillis/DCotE-Launcher` |

## How It Works

1. **During installation:** When you install a linked game in Nebula's installer wizard on Linux, the **Recommended Enhancement** switch is checked by default. Nebula downloads the latest release from GitHub and installs it right after the game finishes installing.
2. **On the game page (Linux, macOS, and Windows):** The **Recommended Enhancements** card lets you **Install**, **Open**, or **Update** the app directly from Nebula (`.flatpak` on Linux, `.dmg` into Applications on macOS, or `*_Windows_Setup.exe` on Windows).
3. **Automatic update checks:** Nebula compares your installed enhancement version against GitHub Releases and flags when a newer version is available.
4. **Launch on Play:** Check **Launch \<Enhancement\> when pressing Play** so clicking **Play** in Nebula opens the enhancement automatically instead of the raw game binary.

## Adding Your Own Enhancements

You can link additional games without modifying Nebula's source code by creating `~/.config/nebula/companions.json` (or editing `platforms/shared/companions.json` in a pull request):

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
