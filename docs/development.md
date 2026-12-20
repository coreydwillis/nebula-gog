# Development

## Architecture

Nebula separates shared GOG logic from each operating system's native UI:

```text
nebula-gog/
├── nebula                      # Linux direct launcher script
├── nebula_app/
│   ├── core/                   # Shared Python backend (Linux, macOS, Windows)
│   │   ├── config.py           # Cross-platform config/data/cache paths & Reset All
│   │   ├── gog_auth.py         # Multi-account GOG OAuth2, library, downloads, DLCs, extras
│   │   ├── gog_metadata.py     # High-res covers, hero art, store descriptions, screenshots & trailers
│   │   ├── cloud_saves.py      # Official GOG Galaxy Cloud Saves, cross-OS paths, gzipped ETag diffing & backups
│   │   ├── achievements.py     # GOG Achievements, rarity, comparison & ClearAchievement
│   │   ├── galaxy_social.py    # Friends, presence, invitations, chat, stats, leaderboards, block
│   │   ├── galaxy_builds.py    # GOG Galaxy build listing & version pinning
│   │   ├── galaxy_depot.py     # GOG Galaxy V2 depot manifest & delta download engine
│   │   ├── comet.py            # Embedded Comet SDK bridge for achievements & multiplayer
│   │   ├── bulk_backup.py      # Bulk Offline Installer Backup scanner & space calculator
│   │   ├── downloads.py        # Resumable Downloads Manager (pause/resume/cancel)
│   │   ├── sh_installer.py     # Linux .sh MojoSetup/ZIP inspector & split_files extractor
│   │   ├── runner.py           # Native launch, Wine/Proton discovery, GE-Proton downloader
│   │   ├── metal_compat.py     # macOS Wine, DXVK (DX9→Metal), DXMT (DX11→Metal) & Mach-O check
│   │   ├── dosbox.py           # DOSBox game detection & DOSBox Staging installer
│   │   ├── dlc_manager.py      # Owned DLC status & per-game language switcher
│   │   ├── companions.py       # Extensible recommended launchers & GitHub update checks
│   │   ├── tags.py             # User tags & saved custom views
│   │   ├── user_data.py        # Ratings, notes, custom covers, hidden flag, launch args
│   │   ├── library_sync.py     # Cross-device shared folder sync & GOG tag/hidden sync
│   │   ├── backup.py           # Portable .zip backup export & restore
│   │   ├── playtime.py         # Local & GOG Cloud playtime + last-played tracking
│   │   ├── verify.py           # Verify & Repair engine
│   │   ├── steam_shortcuts.py  # Steam binary shortcuts.vdf & grid artwork exporter
│   │   ├── notifications.py    # Desktop notifications for friend presence & events
│   │   ├── selfupdate.py       # GitHub Releases update checker & self-updater
│   │   └── cli_bridge.py       # JSON CLI bridge for macOS SwiftUI and Windows WPF
│   └── ui/                     # Native Linux GTK4 / libadwaita UI
├── platforms/
│   ├── shared/                 # Shared product.json and companions.json
│   ├── macos/                  # Native SwiftUI app (Package.swift, build.sh)
│   └── windows/                # Native .NET 10 Fluent WPF app & single-file Setup installer (Nebula.csproj, build.ps1)
├── packaging/                  # Linux Flatpak, AppImage, .deb, and Arch .pkg.tar.zst build scripts & AppStream files
└── tests/                      # Unit test suite (including cross-OS parity enforcement)
```

## Running from Source (Linux)

Requires Python 3, PyGObject, GTK4 (`>= 4.10`), and libadwaita (`>= 1.6`):

```bash
./nebula
# Open a GOG installer directly in the Install Wizard:
./nebula ~/Downloads/gog_psychonauts_2.0.0.4.sh
```

## Running Tests

```bash
python3 -m unittest discover -s tests -v
python3 scripts/check_parity.py
```

## Building Packages

### Linux `.deb` (Ubuntu, Debian, and Linux Mint)

```bash
./packaging/deb.sh
```

Builds `out/Nebula_<version>_Linux_all.deb`.

### Arch Linux (`.pkg.tar.zst`)

Runs `makepkg` natively on Arch, or inside the `archlinux:base-devel` Docker image:

```bash
./packaging/arch.sh
```

Builds `out/nebula-gog-<version>-1-any.pkg.tar.zst`.

### Linux Flatpak

```bash
./packaging/flatpak.sh
```

Runs `desktop-file-validate`, `appstreamcli validate --no-net`, and builds `out/Nebula_<version>_Linux.flatpak`.

### Linux AppImage

Requires `appimagetool` on `PATH`:

```bash
./packaging/build-appimage.sh
```

### macOS `.dmg`

Requires macOS 14+ and Swift 5.9+:

```bash
./platforms/macos/build.sh
```

### Windows Installer (`_Windows_Setup.exe`)

Requires .NET 10 SDK:

```powershell
.\platforms\windows\build.ps1
```
