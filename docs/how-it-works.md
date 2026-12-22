# How Nebula Works

This page is for the curious. It explains what Nebula does behind the scenes: how it talks to GOG, where it keeps your data, how installs and cloud saves work, and how it runs Windows games on Linux and Mac. If you just want to use Nebula, the [main README](../README.md) and [Getting Started](getting-started.md) are all you need.

## Contents

- [Architecture](#architecture)
- [Where Nebula Keeps Your Data](#where-nebula-keeps-your-data)
- [Signing In](#signing-in)
- [Game Trailers](#game-trailers)
- [Downloading and Installing Games](#downloading-and-installing-games)
- [Cloud Saves](#cloud-saves)
- [Achievements, Friends, and Multiplayer (Comet)](#achievements-friends-and-multiplayer-comet)
- [Launching Games](#launching-games)
- [Windows Games on Linux and Mac](#windows-games-on-linux-and-mac)
- [Steam Shortcuts](#steam-shortcuts)
- [Recommended Enhancements](#recommended-enhancements)
- [Library Sync and Backups](#library-sync-and-backups)
- [Self-Updates](#self-updates)
- [Flatpak Sandbox](#flatpak-sandbox)

---

## Architecture

Nebula has **one shared Python core** and **three native user interfaces**:

```mermaid
flowchart LR
    GTK["Linux: GTK4 / libadwaita"] -->|"direct import"| Core["Python core (nebula_app/core)"]
    Swift["macOS: SwiftUI"] -->|"JSON CLI bridge"| Core
    WPF["Windows: .NET 10 WPF"] -->|"JSON CLI bridge"| Core
    Core --> GOG["GOG APIs"]
    Core --> Tools["Proton, Wine, DOSBox, Comet"]
```

- **Linux** imports the core directly in the same process.
- **macOS and Windows** call the core through `nebula_app/core/cli_bridge.py`. Each action runs `python -m nebula_app.core.cli_bridge <command> [args]` as a short-lived subprocess, which prints a single JSON line: `{"ok": true, "data": ...}` or `{"ok": false, "error": "..."}`. There are about 70 commands, covering everything from `library` and `cloud-sync` to `launch` and `steam-shortcut`.
- **Windows** bundles an official embedded Python 3.12 (pinned and verified by SHA-256 at build time), so nothing else needs to be installed.
- **macOS** uses the system `python3`, which is why Python 3 is listed as a requirement.

A cross-platform parity test (`tests/test_platform_parity.py`) checks that the macOS and Windows apps use the same bridge commands and the same embedded login flow, so features stay in step across platforms.

See [Development](development.md) for a module-by-module map of the core.

## Where Nebula Keeps Your Data

| | Settings | Data | Cache |
| :--- | :--- | :--- | :--- |
| **Linux** | `~/.config/nebula` | `~/.local/share/nebula` | `~/.cache/nebula` |
| **Linux (Flatpak)** | `~/.var/app/io.github.coreydwillis.Nebula/config/nebula` | `.../data/nebula` | `.../cache/nebula` |
| **macOS** | `~/Library/Application Support/Nebula` | `~/Library/Application Support/Nebula/Data` | `~/Library/Caches/Nebula` |
| **Windows** | `%APPDATA%\Nebula` | `%LOCALAPPDATA%\Nebula` | `%LOCALAPPDATA%\Nebula\Cache` |

- **Settings** holds `config.json`, your sign-in tokens (`tokens.json`, `accounts.json`), saved views, pinned builds, and custom enhancement definitions.
- **Data** holds installed game records (`installed.json`), tags, ratings, notes, playtime, custom covers, cloud save backups, and downloaded tools (Proton, Wine, DXVK, DXMT, DOSBox Staging, Comet).
- **Cache** holds your cached library and downloaded artwork, so Nebula opens instantly.
- **Games** install to `~/Games/GOG` by default, with `Downloads`, `Offline Installers`, `Proton`, and `Tools` subfolders.

Sign-in files are written atomically with owner-only (`0600`) permissions on Linux and macOS.

## Signing In

Nebula signs in with GOG's standard **OAuth2** flow, the same one used by GOG Galaxy and tools like lgogdownloader:

1. Nebula opens GOG's own sign-in page (`auth.gog.com`) in an embedded web view: WebKitGTK on Linux, WKWebView on macOS, or WebView2 on Windows.
2. You log in on GOG's page. Nebula never sees your password.
3. When GOG redirects to `https://embed.gog.com/on_login_success`, Nebula captures the one-time code and exchanges it for an access token and refresh token.
4. Tokens are refreshed automatically shortly before they expire.

If an embedded web view isn't available, Nebula falls back to opening your browser and asking you to paste the redirect URL.

**Multiple accounts** are stored in `accounts.json`, and the active account is mirrored to `tokens.json`. If you already use lgogdownloader, Nebula can pick up its existing Galaxy tokens.

## Game Trailers

When you open a game's detail page, Nebula fetches official trailer metadata from GOG alongside cover art and screenshots. Trailers play directly inside the Game Detail page using each platform's native web view:

- **Linux:** WebKitGTK
- **macOS:** WKWebView
- **Windows:** WebView2

## Downloading and Installing Games

Nebula supports two kinds of GOG downloads.

### Offline installers and Downloads Manager

These are the classic `.sh`, `.exe`, and `.pkg` installers from your GOG account page. Nebula reads the game's details from GOG, including installers, extras, DLCs, changelog, and serial keys. It prefers the installer for your OS and language. Multi-part Windows installers (`.exe` plus `.bin` files) are grouped automatically.

Across Linux, macOS, and Windows, the built-in **Downloads Manager** resumes interrupted downloads using HTTP range requests and `.part` files, tracks live speed, ETA, and byte progress in grouped cards, and provides **Open / Reveal**, **Retry**, and **Cancel** actions. Your GOG login token is only ever sent to GOG's own servers.

### Linux `.sh` installers

GOG's Linux installers are a shell script with a ZIP archive attached to the end. Nebula opens the `.sh` file **directly as a ZIP**, so it never runs the script and doesn't need `chmod +x`. It:

- Reads the game's name, version, and EULA from inside the archive.
- Checks free disk space before starting.
- Extracts only the game data, guarding against path-traversal tricks, and restores file permissions and symlinks.
- Reassembles large games that GOG ships in `support/split_files` parts natively, then deletes the parts.

### Windows `.exe` installers on Linux and Mac

GOG's Windows installers are Inno Setup programs. On Linux and macOS, Nebula runs them under Proton or Wine with the install folder pre-filled (and optionally silently). Afterwards it finds the game's executable from GOG's `goggame-*.info` file.

### Galaxy builds and version pinning

For games with GOG Galaxy builds, Nebula can download through GOG's **content system v2**, the same system Galaxy uses:

1. Fetch the build list and the compressed build manifest.
2. Pick the depots for your language.
3. Compare each local file's MD5 to the manifest and **skip files you already have** (delta updates).
4. Download chunks from GOG's CDN and verify both the compressed and uncompressed MD5 of each chunk.
5. Write each file atomically and update `goggame-<id>.info` with the new build.

Choosing an older build and pinning it is how rollback works.

### Verify and repair

**Verify** checks for leftover split parts and restores the executable bit on `start.sh` and other scripts. On Linux, if you supply the original `.sh` installer, it also compares file sizes against the archive and re-extracts anything missing or mismatched.

## Cloud Saves

Nebula uses GOG Galaxy's **cloud storage** service directly:

1. Nebula gets a game-specific token and asks GOG where that game keeps its saves, selecting the right platform build order (native Windows, macOS, Linux, or Windows when running under Wine/Proton).
2. It maps GOG's save path templates (such as `<?INSTALL?>`, `<?APPLICATION_DATA_LOCAL?>`, `<?APPLICATION_DATA_ROAMING?>`, `<?APPLICATION_SUPPORT?>`, `<?DOCUMENTS?>`, `<?SAVED_GAMES?>`, and `<?HOME?>`) to real folders: native Windows directories, macOS `~/Library` paths, Linux XDG (`XDG_DATA_HOME` / `XDG_CONFIG_HOME`) paths, or the game's Wine/Proton prefix. You can also choose a save folder manually for any game.
3. It compares local files to the cloud copy using **gzipped ETag diffing** (comparing GOG's gzip-compressed cloud ETag against both the gzipped and raw local MD5 hash) and modified times. Matching files are skipped instead of re-uploaded. Otherwise the newer side wins: newer local files are uploaded (gzip-compressed), and newer cloud files are downloaded.
4. **Before any local file is overwritten**, a timestamped copy is saved in `cloud_backups/<game>/` in Nebula's data folder.
5. If both copies changed at nearly the same time, Nebula asks you whether to **Keep Local** or **Keep Cloud** instead of guessing.

With auto-sync on, this runs automatically before a game launches and after it exits. Your cloud quota usage is shown from GOG's storage headers.

## Achievements, Friends, and Multiplayer (Comet)

Games built with the GOG Galaxy SDK expect a local Galaxy service to be running. Nebula uses **[Comet](https://github.com/imLinguin/comet)**, an open-source replacement for that service, so these games can unlock achievements, record stats, post to leaderboards, and use Galaxy multiplayer without GOG Galaxy installed.

- Nebula downloads the right Comet build for your OS from its GitHub releases and starts it with your account when you launch a game.
- For Wine and Proton games, Nebula also installs Comet's small `GalaxyCommunication.exe` stand-in into the prefix and registers it as a service.

The **Friends** drawer, **Chat** panel, achievement comparisons, and leaderboards (**Global**, **Around Me**, **Friends**) use GOG's social and gameplay APIs directly.

## Launching Games

When you press **Play**, Nebula picks the right way to start the game:

1. **DOSBox Staging**, if it's a DOS game and you've enabled modern DOSBox.
2. **Windows:** the game's `.exe` directly.
3. **macOS:** the game's `.app` bundle.
4. **Linux:** the game's `start.sh`.
5. **Windows game on Linux or Mac:** `proton run` or `wine`, using a per-game prefix in the install folder.

Nebula also applies any per-game launch arguments and environment variables you set. If a **Recommended Enhancement** is set to launch on Play, it opens that instead. Playtime is tracked locally and synced to GOG.

## Windows Games on Linux and Mac

### Linux: Proton and Wine

Nebula looks for Proton in its own `~/Games/GOG/Proton` folder, Steam's `compatibilitytools.d` (native and Flatpak Steam), and Heroic's Proton folder. It also checks for system Wine. GE-Proton builds are preferred. The **Download Latest GE-Proton** button fetches the newest release from [GloriousEggroll/proton-ge-custom](https://github.com/GloriousEggroll/proton-ge-custom).

### macOS: Wine with Metal

Nebula can install:

- A **Wine engine** from [Gcenx/macOS_Wine_builds](https://github.com/Gcenx/macOS_Wine_builds).
- **[DXVK](https://github.com/doitsujin/dxvk)** for DirectX 8 and 9 games, running on Metal through MoltenVK.
- **[DXMT](https://github.com/3Shain/dxmt)** for DirectX 10 and 11 games, translating straight to Metal.

It also detects Wine engines you already have from Kegworks, Sikarugir, Wineskin, Whisky, CrossOver, or Homebrew. At launch, it copies the right DLLs into the game's prefix and sets the needed `WINEDLLOVERRIDES`.

Nebula also checks native Mac `.app` games and flags 32-bit and Intel-only builds that may not run on newer macOS versions.

### DOSBox Staging

Nebula detects GOG's DOSBox-based games from their `dosbox*.conf` files. With one click it installs [DOSBox Staging](https://www.dosbox-staging.org/) for your platform, then launches those games with it instead of the older bundled DOSBox.

## Steam Shortcuts

Nebula can add installed games to Steam as non-Steam shortcuts, which is great for Steam Deck Gaming Mode:

- It reads and writes Steam's binary `shortcuts.vdf` directly, and backs it up to `shortcuts.vdf.nebula.bak` first.
- It copies the game's cover and hero art into Steam's `config/grid/` folder so the game looks right in your Steam library.
- On Linux, the shortcut runs `nebula --launch "<game>"` (or the Flatpak equivalent). This headless mode syncs cloud saves, launches the game, tracks playtime, and syncs again when you quit, all without opening the Nebula window.

## Recommended Enhancements

Nebula keeps a list of community tools and official GOG mods that improve specific games, such as [Psychonauts Launcher](https://github.com/coreydwillis/psychonauts-launcher), [PsyCoopDX Multiplayer Mod](https://github.com/coreydwillis/psycoopdx), and the [Dark Corners of the Earth Launcher](https://github.com/coreydwillis/DCotE-Launcher).

- **Matching:** each entry matches games by GOG product ID or by title, with exclusions (so Psychonauts tools don't show up for *Psychonauts 2*).
- **Install and update:** Nebula downloads the latest release from the tool's GitHub repository, installs it, and shows an **Update** badge when a newer version is out.
- **Launch on Play:** the enhancement can open instead of the raw game when you press **Play**, optionally receiving the game folder.

You can add your own entries in `companions.json` in Nebula's settings folder. See [Recommended Enhancements](companions.md) for the format.

## Library Sync and Backups

- **GOG account sync:** tags and hidden games sync both ways with your GOG account.
- **Shared folder sync:** point Nebula at a synced folder (like Dropbox or Syncthing) to share tags, saved views, ratings, notes, and custom covers between computers. Sign-in credentials are never synced.
- **Backup and restore:** export a portable `.zip` of your settings, tags, ratings, notes, playtime, and custom covers. Sign-in tokens and installed game records are left out on purpose. Restoring on another machine remaps cover paths automatically.

## Authenticated requests and sign-out

GOG API requests and shared downloads require HTTPS. Redirects cannot downgrade to
HTTP, and credentials are removed when a request moves to a different origin.
Requests containing private bodies or OAuth parameters cannot redirect off-origin.
Native multipart downloaders receive credentials separately for each GOG file URL.

On first use, Nebula can import an existing `lgogdownloader` session. It records that
account in its own private account store. Signing out records an empty account
store so the imported session stays signed out, while the other application's
credentials remain untouched. A new GOG sign-in reconnects the account normally.

Account-store updates are serialized across UI threads and bridge processes.
Background refreshes update their original account without making it active, and
discard updates for accounts removed while the request was running. Library cache
writes retain the account that started the request. Private UI caches and pending
native responses are invalidated or isolated when the account changes.

## Self-Updates

Nebula checks this repository's GitHub Releases for new versions and downloads the right file for your install:

| Install type | How it updates |
| :--- | :--- |
| Flatpak | Runs `flatpak install --user --reinstall` on the host |
| AppImage | Replaces the AppImage file in place |
| macOS | Mounts the `.dmg`, copies the new app over the old one, and relaunches |
| Windows | Runs the new Setup in update mode, keeping your shortcuts |

## Flatpak Sandbox

The Flatpak runs on `org.gnome.Platform` and asks for:

- **Display, sound, GPU, and network** access.
- **`~/Games`** (read and write), where games, downloads, and tools live.
- **`~/Downloads`** (read-only), so you can pick installers you downloaded in your browser.
- **Steam `userdata`** (read and write), to add Steam shortcuts.
- **Steam `compatibilitytools.d`** (read-only), to find Proton.
- **`~/.config/lgogdownloader`** (read-only), to reuse existing GOG tokens.
- **`org.freedesktop.Flatpak`**, so Nebula can launch games, Wine/Proton, and enhancement Flatpaks on the host with `flatpak-spawn --host`. Old 32-bit and native games need the host's libraries to run.

---

Want to build Nebula yourself? See [Development](development.md).
