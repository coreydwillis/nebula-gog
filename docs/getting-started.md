# Getting Started

This guide covers installing Nebula, signing in to GOG, and installing your first game.

## Install Nebula

### Linux (Ubuntu, Debian, and Linux Mint `.deb`)

Download `Nebula_<version>_Linux_all.deb` from [Releases](https://github.com/coreydwillis/nebula-gog/releases) and double-click it, or install from the terminal:

```bash
sudo apt install ./Nebula_<version>_Linux_all.deb
```

### Linux (Arch Linux `.pkg.tar.zst`)

Download `nebula-gog-<version>-1-any.pkg.tar.zst` from [Releases](https://github.com/coreydwillis/nebula-gog/releases) and install it with `pacman`:

```bash
sudo pacman -U nebula-gog-<version>-1-any.pkg.tar.zst
```

### Linux (Steam Deck, Bazzite, and Flatpak)

Download `Nebula_<version>_Linux.flatpak` from [Releases](https://github.com/coreydwillis/nebula-gog/releases) and install it for your user:

```bash
flatpak install --user Nebula_<version>_Linux.flatpak
```

Launch **Nebula** from your application menu or run:

```bash
flatpak run io.github.coreydwillis.Nebula
```

### Linux (AppImage)

Download `Nebula-<version>-x86_64.AppImage` from [Releases](https://github.com/coreydwillis/nebula-gog/releases), mark it executable, and run it:

```bash
chmod +x Nebula-*.AppImage
./Nebula-*.AppImage
```

### macOS (SwiftUI)

Download `Nebula_<version>_macOS.dmg` from [Releases](https://github.com/coreydwillis/nebula-gog/releases), open it, and drag **Nebula** into **Applications**. Requires macOS 14 or later and Python 3.

### Windows (WPF Fluent)

Download `Nebula_<version>_Windows_Setup.exe` from [Releases](https://github.com/coreydwillis/nebula-gog/releases) and run it. No separate .NET or Python installation is required.

## Sign In to GOG

1. On first launch, Nebula opens the welcome screen. Click **Sign In to GOG**.
2. Sign in directly inside Nebula's embedded web view (WebKitGTK on Linux, WKWebView on macOS, or WebView2 on Windows). If an embedded web view is unavailable, click **Open GOG Sign-In in Browser**.
3. If using an external browser, copy the full redirect URL starting with `https://embed.gog.com/on_login_success` from your browser address bar, paste it into Nebula, and click **Complete Sign-In**.

Nebula never sees your GOG password. It stores your OAuth2 token locally with `0600` permissions and caches your library so future launches open immediately.

## Install Your First Game

You can install a GOG game in two ways:

- **From your GOG library:** Click any game, then click **Download & Install** under **Download from GOG**.
- **From a local file:** Drag and drop any GOG `.sh` or `.exe` installer onto the Nebula window, or click **Install File...** in the sidebar.

For Linux `.sh` installers, Nebula reads the archive directly (no `chmod +x` needed), shows the EULA in one scrollable view, lets you pick an install folder, and extracts with a live progress bar.

## Update or Uninstall

- **Built-in updates:** Nebula checks GitHub Releases for new versions and updates Flatpak, AppImage, macOS, and Windows installs in place.
- **Update (Flatpak):** Run `flatpak install --user --reinstall Nebula_<version>_Linux.flatpak`.
- **Update (Debian/Ubuntu/Mint):** Run `sudo apt install ./Nebula_<version>_Linux_all.deb`.
- **Update (Arch Linux):** Run `sudo pacman -U nebula-gog-<version>-1-any.pkg.tar.zst`.
- **Uninstall:** Remove the package using your system package manager (`flatpak uninstall --user io.github.coreydwillis.Nebula`, `sudo apt remove nebula-gog`, `sudo pacman -R nebula-gog`), drag Nebula to Trash on macOS, or uninstall via Windows Settings. Your installed games in `~/Games/GOG` are not deleted.
