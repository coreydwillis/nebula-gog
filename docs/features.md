# Features

## Cloud save conflicts

When local and cloud saves differ but have equal or closely spaced timestamps,
automatic sync defers the transfer. Open **GOG Cloud Saves** and choose **Upload**
to keep the local copy or **Download** to keep the cloud copy. Timestamps alone
cannot establish identical contents. Local backups use separate directories for
each replacement, including multiple replacements within the same second.

## Game pages

Linux, macOS, and Windows follow the same game page hierarchy: artwork and primary
actions, compatibility information where applicable, About This Game with trailers
and screenshots, enhancements, DLC and language, achievements, stats and
leaderboards, community reviews, cloud saves, installation, versions and rollback,
tags, personal settings, and other downloads. Sections without applicable content
stay hidden. Background requests populate reserved positions, so store information
does not appear below cloud saves or personal settings when it finishes loading.

Game pages use a centered content area, consistent spacing, rounded section cards,
and matching media thumbnail sizes. Controls and fonts follow each platform's native
toolkit. Embedded trailers identify Nebula to the video provider; **Open in Browser**
remains available for videos that cannot play in the embedded player.

## Library Views, Sub-Toolbar, and Themes

Switch views from the header bar:

- **Cover Art Grid** - Adaptive grid of game covers with metadata pills (genre, playtime, rating, tags) and one-click **Play** buttons.
- **Art Mosaic** - Clean poster/graphic mosaic with title overlays.
- **Compact List** - Scannable rows with thumbnails and inline **Play** or **Install...** buttons.
- **Details** - Sortable table with user-configurable columns (**Title**, **Genre**, **Rating**, **Playtime**, **Tags**, **Platform**, **Status**, **Version**, **Location**). Click any column header to sort ascending or descending.

The library sub-toolbar adapts to the active view:
- **Quick Tag Filter Pills** (`All`, plus your custom tags) let you filter the library in one click.
- **Thumbnail Size Slider** (`120-360 px`) appears in **Grid** and **Art Mosaic** views for live scaling.
- **Columns** selector appears in **Details** view to show/hide columns.
- **Theme Preference** in **Preferences** supports **Follow System**, **Light**, and **Dark** across Linux, macOS, and Windows.

## Sidebar Filters, Tags, and Saved Views

The sidebar includes built-in views: **All Games**, **Recently Played**, **Installed**, **Linux Native** / **macOS**, **Windows**, and **Hidden**.

- **Tags:** Open any game page and add tags under **Tags** (for example, `Favorites`, `Completed`, or `Cozy`). Existing tags from other games appear as quick-add chips.
- **Saved Views:** Click **Save Current View...** to pin your active filter, selected tags, search query, layout mode, and sort order under **Saved Views** in the sidebar.

## Bulk Offline Installer Backup

Open **Bulk Offline Backup…** from **Preferences** (or the main menu) to archive your GOG library:

1. Scans all owned games on your GOG account for available offline installers (filtered by target OS, with optional DLCs and bonus extras).
2. Calculates the total disk space required and displays per-game installer sizes in a granular checklist with live search filtering and **Name / Largest / Smallest** sorting.
3. Lets you select or deselect individual games, pick a destination folder (defaults to `~/Games/GOG/Offline Installers`), and queue all chosen offline installers into the built-in Downloads Manager so you can keep using Nebula while they download.

## Downloads Manager

Nebula includes a built-in **Downloads Manager** across Linux, macOS, and Windows:

- **Resumable downloads:** Interrupted downloads resume using HTTP range requests and `.part` files.
- **Live progress:** Displays live transfer speed, ETA, and byte progress for active downloads.
- **Grouped cards:** Groups multi-part installers and related downloads cleanly.
- **Quick actions:** Supports **Open** / **Reveal** in your file manager for completed files, plus **Retry**, **Pause/Resume**, and **Cancel**.

## Store Info, Game Trailers, DLCs, Bonus Content, and Achievements

When signed in to GOG, opening a game page loads:

- **About This Game** - Summary, release date, supported languages, GOG store link, and a scrollable **Screenshots** strip.
- **Game Trailers** - Watch official game trailers directly inside the Game Detail page using each platform's native web view (WebKitGTK on Linux, WKWebView on macOS, and WebView2 on Windows).
- **GOG Achievements & Leaderboards** - Progress bar and collapsible list of unlocked and locked achievements with unlock dates, player rarity, friend comparison, and a **Reset** action on unlocked achievements (`IStats::ClearAchievement`), plus game stats and scoped leaderboards (**Global**, **Around Me**, and **Friends**).
- **Serial Key** - Copyable CD key for games that provide one.
- **Download from GOG** - Offline installers with update notices when a newer version is available than your installed copy.
- **Owned DLCs** - One-click download for owned DLC installers.
- **Bonus Content & Extras** - One-click download for owned wallpapers, soundtracks, manuals, and artworks into `~/Games/GOG/Downloads/Extras/<Game>`.
- **Release Notes** - Collapsible official GOG **Version Changelog**.

## GOG Cloud Saves

Under **GOG Cloud Saves** on a game page:

1. **Cross-platform save path resolution:** Nebula automatically resolves GOG save path templates for native Windows (`%LOCALAPPDATA%`, `%APPDATA%`, `LocalLow`, `Documents`, `Saved Games`, `ProgramData`), macOS (`~/Library/Application Support`, `Preferences`, `Documents`), Linux XDG (`XDG_DATA_HOME`, `XDG_CONFIG_HOME`, `~`), and Wine/Proton prefixes. If a game does not specify a matching path for your OS, click **Choose Folder...** once to pick the save directory manually.
2. **Gzipped ETag diffing:** Nebula compares GOG's gzip-compressed cloud ETag against both the gzipped and raw MD5 of local files so unchanged saves are skipped instead of re-uploaded.
3. **Sync and conflict handling:** Click **Sync Now**, **Download**, or **Upload**. If both local and cloud copies changed since your last sync, Nebula prompts you to **Keep Local (Upload)**, **Keep Cloud (Download)**, or **Cancel**.
4. **Quota and local backups:** After syncing, Nebula displays your GOG Cloud Storage usage/quota and writes a timestamped local backup in Nebula's data directory (`cloud_backups/`) before overwriting any file.

## Personalization and Game Maintenance

- **My Rating:** Rate any game from 1 to 5 stars and sort by **My Rating**.
- **Notes:** Save personal reminders, builds, or launch notes on any game page.
- **Custom Cover Art:** Replace a game's cover with any local PNG, JPG, or WebP image, or reset it to the GOG default.
- **Hide from Library:** Move demos or unwanted entries out of **All Games** into **Hidden**.
- **Launch Parameters:** Set per-game **Extra Launch Arguments** and **Environment Variables** (such as `MANGOHUD=1`).
- **Verify & Repair:** Checks installed files, restores executable bits on `start.sh` and support scripts, flags incomplete `.split*` parts, and repairs missing or mismatched files when the original `.sh` installer is present.
- **Steam Library Shortcuts (SteamOS / Bazzite Gaming Mode):** Toggle **Steam Library Shortcut** (Linux) or click **Add to Steam** (macOS / Windows) on any installed game to export it to Steam's `shortcuts.vdf` with cover & hero grid artwork (`config/grid/`), launching through Nebula so playtime, Comet achievements, and cloud saves continue working in Gaming Mode.
- **Playtime:** Automatically records session length and last-played time when you launch a game.
- **Backup, Sync & Reset:** Open **Preferences** -> **Backup & Cross-Device Sync** to export or restore a portable `.zip` backup (tags, saved views, ratings, notes, custom covers, playtime, cloud-save folders, and preferences), sync GOG account tags & hidden state, sync a shared folder across devices, or **Reset Everything to Default** to clear cached data and sign in fresh.
- **GOG Friends, Chat & Comet:** Use the bottom-left **GOG Friends** drawer to view online/in-game status, accept/send friend requests, invite friends to your current game, block users, and chat in the non-blocking **Chat** side panel. **Comet** runs automatically in the background to power achievements (including achievement reset), stats, scoped leaderboards (**Global / Around Me / Friends**), cloud playtime, and GOG Galaxy multiplayer.
- **Companion Launchers & Mods:** Direct install, open, and update for community launchers and mods like Psychonauts Launcher, PsyCoopDX Multiplayer Mod, and Dark Corners of the Earth Launcher across Linux, macOS, and Windows. See [Recommended Enhancements](companions.md).
- **DOSBox Staging (Apple Silicon, Windows & Linux):** Automatically detects installed DOSBox GOG games and offers one-click **DOSBox Staging** installation in Preferences so classic DOS games run natively on Apple Silicon, modern Windows x64, and Linux.
- **High-Res GOG Artwork & Hero Backdrops:** Fetches full-resolution master covers, `ggvgl_2x` screenshots, and widescreen `background_url` hero key-art banners across Linux, macOS, and Windows.
- **macOS Metal Compatibility & 32-bit / macOS 28 Warnings:** On macOS, Nebula discovers Wine engines (Nebula Kegworks Wine, Kegworks, Sikarugir, Wineskin, Whisky, Homebrew, CrossOver) and provides one-click open-source installers for **DXVK** (DX8/9 → Metal) and **DXMT** (DX10/11 → Metal) in **Preferences → Windows Compatibility (Metal)**. Installed macOS `.app` bundles are automatically detected in `/Applications`, `~/Applications`, and `~/Games` and checked for **32-bit** or **Intel-only (macOS 28)** compatibility.
