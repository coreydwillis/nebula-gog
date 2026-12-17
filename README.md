# Nebula

A clean, resizable **GTK4 / libadwaita** GOG companion and installer wizard for Linux (built with Bazzite and SteamOS in mind) while we wait for an official GOG Galaxy Linux client.

## Highlights

- **Clean GOG Linux `.sh` Installer Wizard** — Open or drag-and-drop any GOG `.sh` offline installer (no `chmod +x`, no legacy GTK2/MojoSetup, no terminal EULA `y` + Enter loop):
  - Reads `gameinfo`, icon/splash art, uncompressed size, and the full EULA directly from the archive.
  - Displays the EULA in a single clean scrollable view with one **Accept & Continue** button.
  - Lets you pick your install folder with live disk-space checks and toggle desktop menu shortcuts.
  - Shows a real, byte-accurate progress bar and handles GOG's `support/split_files` (e.g., 30+ GB games like *Psychonauts 2*) natively without `yad` popups.
- **Native GOG Sign-In & Library** — Prompts you to sign in to GOG on first launch using GOG's OAuth2 flow (embedded WebKit or external browser), browses your owned games, and downloads offline installers directly.
- **Windows Games via Wine & Proton** — Automatically discovers Steam / Heroic / local Proton builds and system Wine, plus a built-in **GE-Proton** downloader in Preferences.
- **Polished, Truly Resizable UI** — Built with `Adw.NavigationSplitView` and `Adw.Breakpoint` so it scales smoothly from desktop monitors down to compact/handheld widths.
- **Flatpak & AppImage Packaging** — Includes [flatpak.sh](packaging/flatpak.sh) for Bazzite/SteamOS and [build-appimage.sh](packaging/build-appimage.sh) for single-file AppImage distribution.

## Running from Source

```bash
./nebula
# Or open a GOG installer directly:
./nebula ~/Downloads/gog_psychonauts_2.0.0.4.sh
```

## Running Tests

```bash
python3 -m unittest discover -s tests -v
```

## Credits

See [CREDITS.md](CREDITS.md) for projects and references that helped shape Nebula.
