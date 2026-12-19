# Getting Started

This guide covers installing Nebula, signing in to GOG, and installing your first game.

## Install Nebula

### Linux (Bazzite, SteamOS, and Flatpak)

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

### macOS

Download `Nebula_<version>_macOS.dmg` from [Releases](https://github.com/coreydwillis/nebula-gog/releases), open it, and drag **Nebula** into **Applications**.

### Windows

Download `Nebula_<version>_Windows_Setup.exe` from [Releases](https://github.com/coreydwillis/nebula-gog/releases) and run it. No separate .NET or Python installation is required.

## Sign In to GOG

1. On first launch, Nebula opens the welcome screen. Click **Sign In to GOG**.
2. If embedded WebKit is available, sign in directly inside the window. Otherwise, click **Open GOG Sign-In in Browser**.
3. After signing in on GOG, copy the full redirect URL starting with `https://embed.gog.com/on_login_success` from your browser address bar, paste it into Nebula, and click **Complete Sign-In**.

Nebula never sees your GOG password. It stores your OAuth2 token locally with `0600` permissions and caches your library so future launches open immediately.

## Install Your First Game

You can install a GOG game in two ways:

- **From your GOG library:** Click any game, then click **Download & Install** under **Download from GOG**.
- **From a local file:** Drag and drop any GOG `.sh` or `.exe` installer onto the Nebula window, or click **Install File...** in the sidebar.

For Linux `.sh` installers, Nebula reads the archive directly (no `chmod +x` needed), shows the EULA in one scrollable view, lets you pick an install folder, and extracts with a live progress bar.

## Update or Uninstall

- **Update (Flatpak):** Run `flatpak install --user --reinstall Nebula_<version>_Linux.flatpak`.
- **Uninstall (Flatpak):** Run `flatpak uninstall --user io.github.coreydwillis.Nebula`. Your installed games in `~/Games/GOG` are not deleted.
