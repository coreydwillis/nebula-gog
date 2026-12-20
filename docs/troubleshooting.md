# Troubleshooting

## Signing In to GOG

- **Redirect URL rejected:** Make sure you copy the entire address from your browser's address bar after signing in on GOG. It should start with `https://embed.gog.com/on_login_success` and include `code=...`.
- **Session expired or stale account cache:** Open the main menu and click **Sign Out**, then **Sign In to GOG...** again. If library or friends data still looks out of sync, use **Preferences → Reset Everything to Default** to clear all cached auth/library state and sign in fresh.

## Linux `.sh` Installers

- **Installer is not executable:** You do not need to run `chmod +x`. Open or drop the `.sh` file directly into Nebula.
- **Large games (such as Psychonauts 2) need extra disk space:** Games using GOG's `support/split_files` temporarily hold both the split parts and the reassembled file before deleting the parts. Keep about 1.5x the game's uncompressed size free during installation.

## Windows Games on Linux & macOS

- **No Proton or Wine found (Linux):** Open **Preferences** and click **Download Latest GE-Proton** under **Windows Compatibility (Wine & Proton)**.
- **Running Windows games on macOS:** Open **Preferences → Windows Compatibility (Metal)** and click **Install All Open-Source Tools** to install **DXVK** (DX8/9 → Metal), **DXMT** (DX10/11 → Metal), and a **Kegworks Wine** engine.
- **32-bit or Intel (macOS 28) warning on macOS:** Older macOS `.app` games built as 32-bit (`i386`) or Intel-only (`x86_64` without `arm64`) are flagged with compatibility warnings. Use the Windows version via Wine + Metal Compatibility if the macOS build stops running on your macOS version.
- **Classic DOSBox games on Apple Silicon / modern Windows / Linux:** Open **Preferences → DOSBox Staging** and click **Install DOSBox Staging** to automatically launch installed GOG DOSBox games with a modern native build instead of bundled legacy DOSBox.

## GOG Cloud Saves

- **"GOG Cloud Saves are not enabled for this game":** Only games that support GOG Galaxy Cloud Saves on GOG's servers can sync.
- **Save folder not auto-detected:** Nebula resolves native Windows, macOS, Linux XDG, and Wine/Proton save paths automatically when GOG's cloud config defines one for your platform. If an older game only lists paths for another OS, click **Choose Folder...** on the **GOG Cloud Saves** card once to select your local save directory.
- **Cloud save conflict prompt:** When both your local save file and the GOG Cloud copy changed since your last sync, Nebula asks whether to **Keep Local (Upload)** or **Keep Cloud (Download)** so you never lose progress silently.
- **Restoring a backup:** Before overwriting any local save file during download, Nebula saves a timestamped copy in `cloud_backups/<game_key>/` inside Nebula's data directory (for example `~/.local/share/nebula/cloud_backups/` on Linux, `~/Library/Application Support/Nebula/Data/cloud_backups/` on macOS, or `%LOCALAPPDATA%\Nebula\cloud_backups\` on Windows).

## Game Trailers

- **Trailer does not play in-app:** In-app trailer playback uses WebKitGTK on Linux, WKWebView on macOS, and WebView2 on Windows. On Windows, make sure the Microsoft Edge WebView2 Runtime is installed (included by default on Windows 11 and most Windows 10 systems). On Linux outside Flatpak, install the WebKitGTK 6.0 package for your distribution.

## Flatpak Permissions on Bazzite / Bazaar

- Nebula requests read-only access to `~/Downloads` (so you can pick local installers) and read/write access to `~/Games` (where games and Nebula downloads live).
- Nebula uses `org.freedesktop.Flatpak` so it can launch installed games, Wine/Proton, and companion Flatpaks on the host outside the GNOME Platform sandbox.
