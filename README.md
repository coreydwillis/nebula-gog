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
- **Native GOG Account Integration** - Signs in via GOG OAuth2, caches your library locally for instant startup, and fetches store descriptions, screenshots, offline installers, owned DLCs, bonus content, serial keys, changelogs, and GOG Achievements.
- **Official GOG Cloud Saves** - Syncs, downloads, and uploads saves through GOG Galaxy Cloud Storage with automatic local backups before overwriting any file.
- **Flexible Library Views** - Switch between **Cover Art Grid**, **Compact List**, and a sortable **Details** table (**Title**, **Genre**, **Rating**, **Playtime**, **Tags**, **Platform**, **Status**, **Version**, **Location**).
- **Tags, Saved Views, and Personalization** - Tag games, save custom filtered views to the sidebar, rate games 1 to 5 stars, keep personal notes, set custom cover art, and hide or unhide games.
- **Recommended Enhancements** - Automatically recommends and installs linked community launchers (such as [Psychonauts Launcher](https://github.com/coreydwillis/psychonauts-launcher) and [Dark Corners of the Earth Launcher](https://github.com/coreydwillis/DCotE-Launcher)), flags out-of-date versions against GitHub, and launches them when you press **Play**.
- **Wine, Proton, and GE-Proton** - Discovers Steam, Heroic, and system Wine/Proton builds on Linux, and includes a built-in latest **GE-Proton** downloader.
- **Verify, Repair, and Playtime** - Verifies installed files and script permissions, supports per-game launch arguments and environment variables, and tracks playtime automatically.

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

Download `Nebula_<version>_Windows.zip` from [Releases](https://github.com/coreydwillis/nebula-gog/releases), extract it, and run `Nebula.exe`. Requires .NET 8 Desktop Runtime and Python 3.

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
