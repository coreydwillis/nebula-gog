# Nebula

A clean, native GOG companion and game library for **Linux**, **macOS**, and **Windows** — built with native UIs per platform and a shared GOG core backend.

## Platforms & Architecture

Modeled on [DCotE-Launcher](https://github.com/coreydwillis/DCotE-Launcher), Nebula shares its entire GOG protocol, caching, Cloud Saves, Achievements, Tags, Saved Views, Playtime, and Companions logic in [`nebula_app/core/`](nebula_app/core/) and [`platforms/shared/`](platforms/shared/), paired with a native UI on each OS:

- **Linux** — Native **GTK4 / libadwaita** ([`nebula_app/ui/`](nebula_app/ui/)), packaged as a **Flatpak** ([`packaging/flatpak.sh`](packaging/flatpak.sh)) and **AppImage** ([`packaging/build-appimage.sh`](packaging/build-appimage.sh)).
- **macOS** — Native **SwiftUI** ([`platforms/macos/`](platforms/macos/)), packaged as `Nebula.app` / `.dmg` ([`platforms/macos/build.sh`](platforms/macos/build.sh)).
- **Windows** — Native **C# / WPF (.NET 8)** ([`platforms/windows/`](platforms/windows/)), packaged via [`platforms/windows/build.ps1`](platforms/windows/build.ps1).

## Highlights

- **Clean GOG Linux `.sh` Installer Wizard** — Reads `gameinfo`, EULA, icon/splash, and `support/split_files` directly from the archive with a byte-accurate progress bar (no `chmod +x`, no GTK2/MojoSetup, no terminal EULA loop).
- **Full Official GOG API Integration** — OAuth2 sign-in, cached library sync, store descriptions & screenshots gallery, offline installers, Owned DLCs, Bonus Content & Extras, Serial Keys, Version Changelogs, GOG Achievements, and official GOG Galaxy Cloud Saves with automatic local backups.
- **GOG Galaxy-Style Organization** — Cover Art Grid, Compact List, and sortable Details Table (`Gtk.ColumnView` / SwiftUI `Table` / WPF `DataGrid`), User Tags, Saved Custom Views, 1–5 Star Ratings, Personal Notes, Custom Cover Art, Recently Played & Hidden views, Playtime tracking, Launch Parameters, and Verify & Repair.
- **Recommended Enhancements** — Automatically recommends and installs linked community launchers (such as [Psychonauts Launcher](https://github.com/coreydwillis/psychonauts-launcher) and [DCotE-Launcher](https://github.com/coreydwillis/DCotE-Launcher)), flags out-of-date versions vs. GitHub, and launches them on Play.

## Running Tests

```bash
python3 -m unittest discover -s tests -v
```

## Credits

See [CREDITS.md](CREDITS.md) for projects and references that helped shape Nebula.
