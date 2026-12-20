# Roadmap

## Working Today

- Native Linux GTK4 / libadwaita (Flatpak, AppImage, `.deb` for Ubuntu/Debian/Mint, Arch `.pkg.tar.zst`), macOS SwiftUI (`.dmg`), and Windows .NET 10 WPF Fluent (Setup `.exe`) apps backed by one shared Python core
- Clean GOG Linux `.sh` installer wizard with scrollable EULA, disk-space check, byte-accurate progress, and native `support/split_files` reassembly
- Built-in Downloads Manager across Linux, macOS, and Windows with resumable HTTP range downloads, live speed and ETA, byte progress, grouped cards, Open/Reveal, and Retry/Cancel
- Bulk Offline Installer Backup with total space calculation, search/sort (Name / Largest / Smallest), and granular per-game checklist queued in the Downloads Manager
- Multi-account GOG OAuth2 sign-in, cached library startup, high-res cover & hero key-art backdrops, store descriptions, `ggvgl_2x` screenshot lightbox, in-app Game Trailers playback (WebKitGTK, WKWebView, WebView2), offline installers, owned DLCs, bonus content, serial keys, changelogs, reviews, and Galaxy build pinning
- Official GOG Galaxy Cloud Saves (cross-platform native Windows, macOS, Linux XDG, and Wine/Proton path resolution, gzipped ETag diffing, auto-sync on launch/exit, cloud quota display, interactive conflict prompts, and automatic local backups) and Cloud Playtime sync
- Official GOG Achievements (including achievement reset & friend comparison), Stats, Scoped Leaderboards (**Global / Around Me / Friends**), and GOG Galaxy Multiplayer via Comet
- Inline GOG Friends drawer (presence, invitations, search) and non-blocking Chat side panel (with game invites and user blocking)
- Cover Art Grid, Art Mosaic, Compact List, and customizable Details table with live thumbnail size slider and Follow System / Light / Dark themes
- User tags, saved custom views, 1 to 5 star ratings, personal notes, custom cover art, hidden games, and recently played view
- Linux Wine/Proton discovery + GE-Proton downloader; macOS Wine + open-source DXVK (DX9→Metal) & DXMT (DX11→Metal) compatibility + 32-bit / macOS 28 `.app` detection; and **DOSBox Staging** detection & one-click installer for Apple Silicon, Windows x64, and Linux
- Portable `.zip` Backup/Restore and automatic self-updater
- Companion Launchers & Mods (Recommended Enhancements) with direct install for Psychonauts Launcher, PsyCoopDX Multiplayer Mod, and Dark Corners of the Earth Launcher, GitHub update checks, and Launch-on-Play
- Steam non-Steam shortcut export (`shortcuts.vdf` + `config/grid/` cover & hero art) with headless `--launch` support for SteamOS / Bazzite Gaming Mode, macOS, and Windows

## Planned

- Automated release screenshots in light and dark themes
- Multi-language UI translations
