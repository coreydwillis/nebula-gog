# Development

## Architecture

Nebula separates shared GOG logic from each operating system's native UI:

```text
nebula-gog/
├── nebula                      # Linux direct launcher script
├── nebula_app/
│   ├── core/                   # Shared Python backend (Linux, macOS, Windows)
│   │   ├── config.py           # Cross-platform config/data/cache paths
│   │   ├── gog_auth.py         # GOG OAuth2, library, downloads, DLCs, extras, wishlist
│   │   ├── gog_metadata.py     # Store descriptions and screenshots cache
│   │   ├── cloud_saves.py      # Official GOG Galaxy Cloud Saves + local backups
│   │   ├── achievements.py     # Official GOG Galaxy Achievements (gameplay.gog.com)
│   │   ├── sh_installer.py     # Linux .sh MojoSetup/ZIP inspector & split_files extractor
│   │   ├── runner.py           # Native launch, Wine/Proton discovery, GE-Proton downloader
│   │   ├── companions.py       # Extensible recommended launchers & GitHub update checks
│   │   ├── tags.py             # User tags & saved custom views
│   │   ├── user_data.py        # Ratings, notes, custom covers, hidden flag, launch args
│   │   ├── playtime.py         # Playtime & last-played tracking
│   │   ├── verify.py           # Verify & Repair engine
│   │   └── cli_bridge.py       # JSON CLI bridge for macOS SwiftUI and Windows WPF
│   └── ui/                     # Native Linux GTK4 / libadwaita UI
├── platforms/
│   ├── shared/                 # Shared product.json and companions.json
│   ├── macos/                  # Native SwiftUI app (Package.swift, build.sh)
│   └── windows/                # Native C# WPF .NET 8 app (Nebula.csproj, build.ps1)
├── packaging/                  # Linux Flatpak & AppImage build scripts and AppStream files
└── tests/                      # Unit test suite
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
```

## Building Packages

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

### Windows `.zip`

Requires .NET 8 SDK:

```powershell
.\platforms\windows\build.ps1
```
