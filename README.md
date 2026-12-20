<p align="center">
  <img src="packaging/io.github.coreydwillis.Nebula.svg" alt="Nebula logo" width="128" height="128">
</p>

<h1 align="center">Nebula</h1>

<p align="center">
  <b>Your GOG game library, everywhere.</b><br>
  A free app for browsing, installing, and playing your GOG games on Linux, Steam Deck, Mac, and Windows.
</p>

<p align="center">
  <a href="https://github.com/coreydwillis/nebula-gog/releases"><img src="https://img.shields.io/github/v/release/coreydwillis/nebula-gog?include_prereleases&label=release" alt="Latest release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-GPL--3.0--or--later-blue" alt="License: GPL-3.0-or-later"></a>
  <img src="https://img.shields.io/badge/platform-Linux%20%7C%20macOS%20%7C%20Windows-0078d4" alt="Platforms: Linux, macOS, and Windows">
</p>

<p align="center">
  <a href="#install">Install</a> ·
  <a href="#getting-started">Getting Started</a> ·
  <a href="#faq">FAQ</a> ·
  <a href="docs/README.md">Full Documentation</a>
</p>

---

## What Is Nebula?

GOG Galaxy doesn't run on Linux or the Steam Deck. **Nebula** fills that gap, and it also works on Mac and Windows if you want something lighter. Sign in with your GOG account and your whole library is there, ready to download, install, and play.

### What it can do

- **Your whole library in one place.** See every game you own with cover art, descriptions, screenshots, and in-app game trailers. Sort, search, tag your favorites, rate games, and make custom lists.
- **One-click installs and Downloads Manager.** Download and install any game straight from your library, or drag in a GOG installer file you already have. Track progress across Linux, macOS, and Windows with resumable downloads, live speed and ETA, grouped cards, Open/Reveal, and Retry/Cancel.
- **Cloud saves.** Sync saves with GOG's cloud across native Windows, macOS, Linux, and Wine/Proton setups. Nebula uses gzipped ETag diffing to skip unchanged files and backs up your local saves before overwriting them.
- **Achievements, friends, and chat.** See your GOG achievements, compare with friends, check leaderboards, and chat with your GOG friends list.
- **Play Windows games on Linux and Mac.** Nebula can set up Proton on Linux, or Wine with Metal graphics on Mac, with one click. It also sets up DOSBox Staging for classic DOS games.
- **Add games to Steam.** Send your GOG games to Steam so they show up in Steam Deck Gaming Mode, complete with artwork.
- **Back up your collection.** Download offline installers for all (or just some) of your games in one go, so you always have a copy.
- **Recommended fixes and mods.** For some older games, Nebula suggests community tools that make them run better, like [Psychonauts Launcher](https://github.com/coreydwillis/psychonauts-launcher), [PsyCoopDX Multiplayer Mod](https://github.com/coreydwillis/psycoopdx), and [Dark Corners of the Earth Launcher](https://github.com/coreydwillis/DCotE-Launcher), and installs and launches them for you on Linux, Mac, and Windows.

> [!NOTE]
> Nebula is an independent community project. It is not made by or affiliated with GOG. It never sees your GOG password: you sign in on GOG's own page.

## Install

Download the right file for your computer from the **[Releases page](https://github.com/coreydwillis/nebula-gog/releases)**.

### Linux and Steam Deck (GTK4 / libadwaita)

- **Ubuntu, Debian, and Linux Mint:** Download **`Nebula_<version>_Linux_all.deb`** and double-click it, or run:
  ```bash
  sudo apt install ./Nebula_<version>_Linux_all.deb
  ```
- **Arch Linux:** Download **`nebula-gog-<version>-1-any.pkg.tar.zst`** and run:
  ```bash
  sudo pacman -U nebula-gog-<version>-1-any.pkg.tar.zst
  ```
- **Steam Deck, Bazzite, and other Flatpak desktops:** Download **`Nebula_<version>_Linux.flatpak`** and double-click it, or run:
  ```bash
  flatpak install --user Nebula_<version>_Linux.flatpak
  ```
- **Universal AppImage:** Download the **`.AppImage`**, make it executable, and run it.

Then open **Nebula** from your app menu.

### macOS (SwiftUI)

1. Download **`Nebula_<version>_macOS.dmg`**, open it, and drag **Nebula** into **Applications**.
2. Requires macOS 14 or later and Python 3.

### Windows (WPF Fluent)

1. Download and run **`Nebula_<version>_Windows_Setup.exe`**.
2. Open **Nebula** from your Start Menu or Desktop. Nothing else to install.

## Getting Started

1. **Sign in.** Open Nebula and click **Sign In to GOG**. Log in on GOG's sign-in page.
2. **Find a game.** Your library loads automatically. Click any game to see its details.
3. **Install it.** Click **Download & Install** and pick where to put it.
4. **Play!** Click **Play**. That's it.

The full walkthrough, with tips for Steam Deck, is in [Getting Started](docs/getting-started.md).

## FAQ

**Is Nebula free?**
Yes. It's free and open source.

**Do I need GOG Galaxy installed?**
No. Nebula talks to GOG directly.

**Is my account safe?**
Nebula never sees your password. You sign in on GOG's own website, and Nebula only keeps the login token GOG gives it, stored privately on your computer.

**Can I use more than one GOG account?**
Yes. Nebula supports multiple accounts.

**Will uninstalling Nebula delete my games?**
No. Your installed games stay where they are.

**A Windows game won't start on Linux or Mac.**
Open **Preferences** and install the compatibility tools (GE-Proton on Linux, or the Metal tools on Mac). See [Troubleshooting](docs/troubleshooting.md) for more help.

## Documentation

- **[Documentation Home](docs/README.md)** has every guide in one place.
- **[Features](docs/features.md)** is a tour of everything Nebula can do.
- **[How Nebula Works](docs/how-it-works.md)** explains the technical details for the curious: architecture, GOG APIs, cloud saves, compatibility layers, and more.
- **[Troubleshooting](docs/troubleshooting.md)** covers known issues and fixes.

## Contributing

Bug reports, suggestions, and pull requests are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md) and the [Development guide](docs/development.md).

## About AI

Nebula was written with the help of AI coding assistants under the maintainer's direction, testing, and review.

## Credits

[Corey Willis](https://github.com/coreydwillis) maintains Nebula. See [CREDITS.md](CREDITS.md) for the open-source projects and community references that helped shape it.

## License

Nebula is licensed under **GPL-3.0-or-later**. See [LICENSE](LICENSE).

GOG and GOG Galaxy are trademarks of GOG sp. z o.o. Nebula is an independent community project and is not affiliated with GOG. No game files are included.
