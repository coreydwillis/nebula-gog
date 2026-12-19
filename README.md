<p align="center">
  <img src="packaging/io.github.coreydwillis.Nebula.svg" alt="Nebula logo" width="128" height="128">
</p>

<h1 align="center">Nebula</h1>

<p align="center">
  A native GOG companion and game library for Linux, macOS, and Windows.
</p>

<p align="center">
  <a href="https://github.com/coreydwillis/nebula-gog/releases"><img src="https://img.shields.io/github/v/release/coreydwillis/nebula-gog?include_prereleases&label=release" alt="Latest release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-GPL--3.0--or--later-blue" alt="License: GPL-3.0-or-later"></a>
  <img src="https://img.shields.io/badge/platform-Linux%20%7C%20macOS%20%7C%20Windows-0078d4" alt="Platforms: Linux, macOS, and Windows">
</p>

## What Is Nebula?

Nebula is a lightweight desktop client for your GOG game library. It fills the gap while waiting for an official GOG Galaxy client on Linux, and gives you a clean native app on Linux, macOS, and Windows backed by one shared core.

## Features

- **Clean Linux `.sh` Installer Wizard** - Opens GOG Linux offline installers directly without `chmod +x`, legacy GTK2, or terminal EULA loops. Displays a single scrollable EULA, checks disk space, tracks byte-accurate progress, and reassembles `support/split_files` natively.
- **Bulk Offline Installer Backup** - Scans all owned GOG games for offline installers, calculates total required disk space, and lets you search, sort (Name / Largest / Smallest), and pick exactly which games to back up in a granular checklist queued into the Downloads Manager.
- **Native GOG Account & Multi-Account Support** - Signs in via GOG OAuth2, supports multiple GOG accounts, caches your library locally for instant startup, and fetches high-res cover/hero key art, store descriptions, clickable `ggvgl_2x` screenshot lightboxes, DLCs, bonus content, serial keys, changelogs, reviews, and Galaxy builds with version pinning.
- **GOG Friends, Chat & Comet SDK Bridge** - Includes an inline bottom-left **GOG Friends** drawer with live presence and friend requests, a non-blocking **Chat** side panel (with game invites and user blocking), and built-in **Comet** daemon integration for in-game achievements (including achievement reset), stats, scoped leaderboards (**Global / Around Me / Friends**), cloud playtime sync, and GOG Galaxy multiplayer/matchmaking.
- **Official GOG Cloud Saves** - Auto-syncs saves on game launch and exit through GOG Galaxy Cloud Storage with cloud quota usage display, interactive conflict prompts (Keep Local / Keep Cloud), and automatic local backups before overwriting any file.
- **Flexible Library Views & Themes** - Switch between **Cover Art Grid**, **Art Mosaic**, **Compact List**, and a customizable **Details** table (**Title**, **Genre**, **Rating**, **Playtime**, **Tags**, **Platform**, **Status**, **Version**, **Location**), with a live **Thumbnail Size** slider (`120–360 px`), quick tag filter pills, and **Follow System / Light / Dark** themes.
- **Downloads Manager & Self-Updater** - Pause, resume, or cancel active downloads in the built-in Downloads Manager, and check for/install new Nebula releases directly from the app.
- **Tags, Saved Views, Backup & Cross-Device Sync** - Tag games, save custom filtered views to the sidebar, rate games 1 to 5 stars, keep personal notes, export/restore `.zip` backups, sync GOG tags & hidden state, or reset everything to default.
- **Recommended Enhancements & Mods** - Automatically recommends and installs linked community launchers and official GOG mods (such as [Psychonauts Launcher](https://github.com/coreydwillis/psychonauts-launcher), [Dark Corners of the Earth Launcher](https://github.com/coreydwillis/DCotE-Launcher), and PsyCoopDX), flags out-of-date versions against GitHub, and launches them when you press **Play**.
- **Linux Proton, macOS Metal & DOSBox Staging** - Discovers Steam, Heroic, and system Wine/Proton builds with a built-in **GE-Proton** downloader on Linux; discovers Wine engines and installs open-source **DXVK** (DX8/9 → Metal), **DXMT** (DX10/11 → Metal), and **Kegworks Wine** on macOS while flagging **32-bit** and **Intel-only (macOS 28)** `.app` binaries; and detects classic DOSBox games with a one-click **DOSBox Staging** installer for Apple Silicon, Windows x64, and Linux.
- **Verify, Repair, Steam Shortcuts & Playtime** - Verifies installed files and script permissions, exports installed games to Steam (`shortcuts.vdf` + cover/hero grid art for SteamOS / Bazzite Gaming Mode), supports per-game launch arguments and environment variables, and tracks playtime locally and in GOG Cloud.

See [Features](docs/features.md) for a full walkthrough.

## Install on Linux (Bazzite, SteamOS, and Flatpak Desktops)

Download the latest `.flatpak` bundle from [Releases](https://github.com/coreydwillis/nebula-gog/releases):

```bash
flatpak install --user Nebula_<version>_Linux.flatpak
flatpak run io.github.coreydwillis.Nebula
```

An `.AppImage` is also provided on [Releases](https://github.com/coreydwillis/nebula-gog/releases) for systems without Flatpak.

## Install on macOS

Download `Nebula_<version>_macOS.dmg` from [Releases](https://github.com/coreydwillis/nebula-gog/releases), open it, and drag **Nebula** to **Applications**. Requires macOS 14 or later and Python 3.

## Install on Windows

Download `Nebula_<version>_Windows_Setup.exe` from [Releases](https://github.com/coreydwillis/nebula-gog/releases) and run it. The single-file Fluent installer bundles the self-contained Windows 11 Fluent app and Python runtime with zero extra installs required, creates Start Menu / Desktop shortcuts, and registers a clean uninstaller in Windows Apps & Features.

## Documentation

- [Getting Started](docs/getting-started.md) - Install, sign in to GOG, and install your first game.
- [Features](docs/features.md) - Library views, tags, saved views, cloud saves, achievements, and verify/repair.
- [Recommended Enhancements](docs/companions.md) - Linked game launchers and how to add your own.
- [Development](docs/development.md) - Architecture, running tests, and building packages for Linux, macOS, and Windows.
- [Troubleshooting](docs/troubleshooting.md) - Known issues, Flatpak permissions, and fixes.
- [Roadmap](docs/roadmap.md) - What works today and what is planned.

## Contributing

Bug reports, suggestions, and pull requests are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md).

## About AI

Nebula was written with the help of AI coding assistants under the maintainer's direction, testing, and review.

## Credits

[Corey Willis](https://github.com/coreydwillis) maintains Nebula. See [CREDITS.md](CREDITS.md) for the open-source projects and community references that helped shape it.

## License

Nebula is licensed under **GPL-3.0-or-later**. See [LICENSE](LICENSE).

GOG and GOG Galaxy are trademarks of GOG sp. z o.o. Nebula is an independent community project and is not affiliated with GOG. No game files are included.
